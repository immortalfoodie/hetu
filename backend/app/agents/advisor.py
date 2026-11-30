"""Advisor + intake helpers that may use the LLM, always grounded and always explainable."""
from .. import llm
from ..i18n import mr
from ..rules import regulatory_corpus
from ..rules.catalog import SRC, VENTURES
from ..rules.engine import insights
from ..xai.decision import DecisionRecord


def suggest_venture_llm(goal_text: str, known_values: list[str]) -> tuple[str | None, DecisionRecord | None]:
    """Only called when keyword rules found nothing. The LLM maps text to a fixed enum; the user confirms."""
    options = list(VENTURES.keys()) + ["other"]
    schema = {"type": "object", "additionalProperties": False, "required": ["venture", "reason"],
              "properties": {"venture": {"type": "string", "enum": options}, "reason": {"type": "string"}}}
    system = ("You classify a person's business goal into one category. Categories: "
              + "; ".join(f"{k} = {v['en']}" for k, v in VENTURES.items())
              + "; other = none of these. Reply with the category and a one-sentence reason.")
    out = llm.structured_call(system, f"Goal: {goal_text}", schema, known_values)
    if not out or out.get("venture") not in VENTURES:
        return None, None
    v = VENTURES[out["venture"]]
    rec = DecisionRecord(
        agent="intake", decision=f"venture suggestion = {out['venture']}", inputs_used=["goal_text (redacted)"],
        rule_or_method="llm_suggestion (keyword rules found no match; user must confirm)",
        explanation_en=f"I think you mean: {v['en']}. {out.get('reason', '')} Please confirm.",
        explanation_hi=f"मुझे लगता है आपका मतलब है: {v['hi']}। कृपया पुष्टि करें।",
        explanation_mr=f"मला वाटते तुम्हाला {mr(v['en']) or v['en']} म्हणायचे आहे. कृपया पुष्टी करा.",
        confidence=0.6, user_can_override=True)
    return out["venture"], rec


def answer_question(venture_id: str, question: str, lang: str, known_values: list[str], v: dict | None = None) -> dict:
    """Answer using hybrid regulatory RAG + curated venture insights/tasks. Claims must cite an id or be flagged."""
    v = v or VENTURES[venture_id]
    src = v.get("src", SRC)
    prof = v.get("profile")
    rag_hits = regulatory_corpus.retrieve(question, venture=venture_id, profile=prof, top_k=6)

    kb = []
    reg_by_id = {}
    for idx, ch in enumerate(rag_hits):
        kid = f"C{idx}"
        kb.append({"id": kid, "text": f"[{ch['act']} · {ch['clause']}] {ch['text_en']}", "source": ch["source"], "clause": ch})
        reg_by_id[kid] = ch
    for i, ins in enumerate(insights(venture_id, v)):
        kb.append({"id": f"I{i}", "text": ins["en"], "source": ins["source"]})
    for t in v["tasks"]:
        for s in t.get("sources", []):
            kb.append({"id": f"T{t['id']}", "text": t["en"], "source": src.get(s)})
        if t.get("reg_why_en"):
            kb.append({"id": f"R{t['id']}", "text": f"{t['en']}: {t['reg_why_en']}", "source": (t.get("reg_sources") or [None])[0]})

    schema = {"type": "object", "additionalProperties": False, "required": ["answer", "cited_ids", "grounded"],
              "properties": {"answer": {"type": "string"}, "cited_ids": {"type": "array", "items": {"type": "string"}},
                             "grounded": {"type": "boolean"}}}
    system = ("You advise a first-time entrepreneur in India in simple words"
              + {"hi": " in Hindi (Devanagari).", "mr": " in Marathi (Devanagari)."}.get(lang, ".")
              + " Use ONLY the knowledge base entries provided. Cite the ids you used in cited_ids. "
              "If the knowledge base does not cover the question, say so briefly, give only general common-sense "
              "guidance, and set grounded=false. Never ask for or mention personal identity numbers. "
              "Keep the answer under 140 words.")
    user = "Knowledge base:\n" + "\n".join(f"[{k['id']}] {k['text']}" for k in kb) + f"\n\nQuestion: {question}"
    out = llm.structured_call(system, user, schema, known_values)
    if out:
        valid_ids = {k["id"] for k in kb}
        cited = [k for k in kb if k["id"] in set(out.get("cited_ids", [])) & valid_ids]
        grounded = bool(out.get("grounded")) and bool(cited)
        sources, clauses = [], []
        for k in cited:
            if k["source"] and k["source"] not in sources:
                sources.append(k["source"])
            if "clause" in k:
                ch = k["clause"]
                clauses.append({"id": ch["id"], "act": ch["act"], "clause": ch["clause"], "source": ch["source"]})
        rec = DecisionRecord(
            agent="advisor", decision="answered question",
            inputs_used=["question (redacted)", f"rag_clauses: {len(rag_hits)}", f"kb entries: {len(kb)}"],
            rule_or_method="hybrid_rag_v1 (BM25 + char-ngram cosine) + llm_grounded_answer; citations validated",
            explanation_en="Answer based on the cited regulatory clauses and curated sources." if grounded else
            "No curated source covers this — treat it as general guidance only.",
            explanation_hi="उत्तर दिए गए कानूनी प्रावधानों और प्रमाणित स्रोतों पर आधारित है।" if grounded else
            "इस पर कोई प्रमाणित स्रोत नहीं — इसे केवल सामान्य सलाह मानें।",
            explanation_mr="उत्तर दिलेले कायदेशीर संदर्भ आणि प्रमाणित स्रोतांवर आधारित आहे." if grounded else
            "यावर कोणताही प्रमाणित स्रोत उपलब्ध नाही — हा केवळ सामान्य सल्ला समजा.",
            confidence=0.85 if grounded else 0.4, sources=sources,
            detail={"rag_hits": [h["id"] for h in rag_hits[:3]], "cited_clauses": [c["id"] for c in clauses]})
        return {"answer": out["answer"], "grounded": grounded, "sources": sources, "clauses": clauses, "decision": rec}

    # Offline / no-LLM fallback: multilingual hybrid RAG clauses first, then closest venture insights.
    top_clauses = [h for h in rag_hits if h["score"] >= 0.28][:2]
    sources, parts, clauses = [], [], []
    text_key = "text_mr" if lang == "mr" else ("text_hi" if lang == "hi" else "text_en")
    for ch in top_clauses:
        parts.append(f"{ch['act']} ({ch['clause']}): {ch[text_key]}")
        clauses.append({"id": ch["id"], "act": ch["act"], "clause": ch["clause"], "source": ch["source"]})
        if ch["source"] and ch["source"] not in sources:
            sources.append(ch["source"])
    if len(parts) < 2:
        words = {w for w in question.lower().split() if len(w) > 3}
        best = sorted(insights(venture_id, v), key=lambda i: -len(words & set(i["en"].lower().split())))[:2 - len(parts)]
        for b in best:
            parts.append((mr(b["en"]) or b["hi"]) if lang == "mr" else b["hi" if lang == "hi" else "en"])
            if b["source"] and b["source"] not in sources:
                sources.append(b["source"])
    rec = DecisionRecord(
        agent="advisor", decision="answered from regulatory RAG + knowledge base (offline mode)",
        inputs_used=["question (redacted)", f"rag_clauses: {len(top_clauses)}"],
        rule_or_method="hybrid_rag_v1 (BM25 + char-ngram cosine over statutory corpus) + curated insights",
        explanation_en="Matched the closest statutory clauses and curated tips to your question.",
        explanation_hi="आपके सवाल से सबसे मिलते-जुलते कानूनी नियम और प्रमाणित सलाह दिखाए गए हैं।",
        explanation_mr="तुमच्या प्रश्नाशी जुळणारे कायदेशीर संदर्भ आणि प्रमाणित सल्ला दाखवला आहे.",
        confidence=0.65 if top_clauses else 0.5, sources=sources,
        detail={"rag_hits": [c["id"] for c in clauses]})
    return {"answer": "\n\n".join(parts), "grounded": bool(sources), "sources": sources, "clauses": clauses, "decision": rec}
