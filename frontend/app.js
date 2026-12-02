// Hetu web app. Vanilla JS, no build step. All DOM is built with el() (textContent only) — no innerHTML with data.
(function () {
  "use strict";
  const S = { lang: "en", catalog: null, venture: null, questions: [], qi: 0, answers: {}, assess: null, tab: "road", llm: null, doneTasks: {}, consents: {} };
  const $app = document.getElementById("app");
  const JOURNEY_KEY = "hetu_journey_v1";
  let saveQueue = Promise.resolve(), activeView = null, goingBack = false;
  const backStack = [];

  function viewSnapshot() {
    const draw = S.rerender, qi = S.qi, tab = S.tab;
    return { draw: draw, qi: qi, tab: tab, restore: function () { S.qi = qi; S.tab = tab; draw ? draw() : goHome(); } };
  }
  function back() {
    if (!document.getElementById("modal").classList.contains("hidden")) { closeModal(); return; }
    if (S.offline) { renderOffline(false); return; }
    const previous = backStack.pop();
    goingBack = true;
    // No history (e.g. after a reload): dashboard -> idea page -> home page, never a loop between the first two.
    if (previous) previous.restore();
    else if (S.rerender === renderHome) renderLanding();
    else if (S.assess && S.rerender !== renderDashboard) renderDashboard();
    else renderHome();
  }
  function journeyData() {
    return { v: 1, lang: S.lang, venture: S.venture, profile: S.businessProfile || null,
      answers: S.answers, qi: S.qi, tab: S.tab, assessed: !!S.assess, doneTasks: S.doneTasks || {},
      tools: S.savedTools || {}, exports: S.savedExports || {}, snapshot: S.assess, ventureInfo: S.ventureInfo,
      screen: S.rerender === renderQuestion ? "questions" : "dashboard", savedAt: new Date().toISOString() };
  }
  function saveJourney() {
    if (!S.ready || !S.venture || S.deleting || S.restoring || S.offline) return;
    const data = JSON.stringify(journeyData());
    saveQueue = saveQueue.catch(function () {}).then(async function () {
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, await deviceKey("journey"), new TextEncoder().encode(data));
      localStorage.setItem(JOURNEY_KEY, JSON.stringify({ v: 1, iv: b64big(iv), ct: b64big(new Uint8Array(ct)) }));
    }).catch(function () { toast(t("Could not save on this phone.", "इस फ़ोन पर सहेजा नहीं जा सका।")); });
  }
  async function loadJourney() {
    const raw = JSON.parse(localStorage.getItem(JOURNEY_KEY) || "null");
    if (!raw) return null;
    const bytes = function (s) { return Uint8Array.from(atob(s), function (c) { return c.charCodeAt(0); }); };
    const data = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(raw.iv) }, await deviceKey("journey"), bytes(raw.ct))));
    return data.v === 1 ? data : null;
  }
  // Clear the plan saved on this device and pick a business again. Server-side personal data is untouched
  // (Privacy -> Delete everything covers that).
  function startNewPlan() {
    openModal(el("h2", null, t("Start a new plan?", "नई योजना शुरू करें?")),
      el("p", null, t("Your current plan saved on this device will be cleared. To also erase personal details, use Privacy → Delete everything.",
        "इस डिवाइस पर सहेजी आपकी मौजूदा योजना मिट जाएगी। निजी जानकारी भी मिटाने के लिए गोपनीयता → सब कुछ मिटाएँ चुनें।")),
      el("button", { class: "primary", id: "confirmNewPlan", onclick: async function () {
          closeModal();
          await forgetJourney();
          S.venture = null; S.ventureInfo = null; S.questions = []; S.answers = {}; S.assess = null; S.qi = 0; S.tab = "road"; S.doneTasks = {};
          S.deleting = false;
          renderHome();
        } }, t("Start a new plan", "नई योजना शुरू करें")),
      el("button", { class: "secondary", onclick: closeModal }, t("Cancel", "रद्द करें")));
  }
  async function forgetJourney() {
    S.deleting = true;
    await saveQueue;
    localStorage.removeItem(JOURNEY_KEY);
    const db = await idbOpen();
    await idbReq(db, "readwrite", function (s) { return s.delete("journey"); });
    delete deviceKeys.journey; db.close();
    S.savedTools = {}; S.savedExports = {}; S.businessProfile = null;
    backStack.length = 0; activeView = null;
  }

  // ------------------------------------------------------------ helpers
  // Marathi strings live in /i18n/mr.json keyed by the English text; missing ones fall back to Hindi, then English.
  function t(en, hi) {
    if (S.lang === "mr") return (S.MR && S.MR[en]) || hi || en;
    return S.lang === "hi" ? (hi || en) : en;
  }
  function L(o, k) {
    if (!o) return "";
    k = k || "";
    if (S.lang === "mr") return o[k + "mr"] || (S.MR && S.MR[o[k + "en"]]) || o[k + "hi"] || o[k + "en"] || "";
    return S.lang === "hi" ? (o[k + "hi"] || o[k + "en"] || "") : (o[k + "en"] || "");
  }
  const SPEECH = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };
  function el(tag, attrs) {
    const e = document.createElement(tag);
    if (attrs) for (const k in attrs) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), v);
      else if (k === "style") e.setAttribute("style", v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (let i = 2; i < arguments.length; i++) add(e, arguments[i]);
    return e;
  }
  function add(p, c) {
    if (c === null || c === undefined || c === false) return;
    if (Array.isArray(c)) { c.forEach(function (x) { add(p, x); }); return; }
    p.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
  }
  function mount() {
    const nextView = viewSnapshot();
    if (!goingBack && activeView && (activeView.draw !== nextView.draw || activeView.qi !== nextView.qi || activeView.tab !== nextView.tab)) {
      backStack.push(activeView); if (backStack.length > 30) backStack.shift();
    }
    goingBack = false; activeView = nextView;
    if (S.slideTimer) { clearInterval(S.slideTimer); S.slideTimer = null; }
    document.body.dataset.mode = "app";
    if (typeof closeMenu === "function") { closeMenu(); renderNav("app", S.page || null); }
    S.page = null;
    $app.textContent = ""; $app.className = "fade"; void $app.offsetWidth;
    add($app, el("div", { class: "journey-nav" }, el("button", { class: "ghost", id: "backBtn", onclick: back }, "← ", t("Back", "पीछे")),
      S.venture && S.assess ? el("button", { class: "ghost", onclick: downloadJourney }, t("Download my journey", "मेरी यात्रा डाउनलोड करें")) : null));
    for (let i = 0; i < arguments.length; i++) add($app, arguments[i]); window.scrollTo(0, 0);
    saveJourney();
  }
  const ALIAS = { mic: "microphone", speaker: "speaker-high", arrow: "arrow-right", lock: "lock-simple" };
  function icon(name) {
    const NS = "http://www.w3.org/2000/svg";
    const paths = (window.PH || {})[ALIAS[name] || name] || [];
    const sv = document.createElementNS(NS, "svg"); sv.setAttribute("viewBox", "0 0 256 256"); sv.setAttribute("class", "i"); sv.setAttribute("aria-hidden", "true");
    paths.forEach(function (d) { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); sv.appendChild(p); });
    return sv;
  }

  function toast(msg) {
    const tt = document.getElementById("toast"); tt.textContent = msg; tt.classList.remove("hidden");
    clearTimeout(toast._t); toast._t = setTimeout(function () { tt.classList.add("hidden"); }, 3500);
  }
  function errText(d) { if (!d) return t("Something went wrong", "कुछ गड़बड़ हुई"); if (typeof d === "string") return d; if (d.en) return L(d); return JSON.stringify(d); }
  async function api(method, path, body) {
    if (method === "POST" && S.llm && S.llm.enabled && /^\/api\/(intake|ask|copilot|tools\/launch|starter\/(kit|menu)|generic\/discover)$/.test(path)) {
      await cloudConsent("cloud_ai"); // declining keeps the deterministic fallback
    }
    const r = await fetch(path, { method: method, credentials: "same-origin", headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
    let data = null; try { data = await r.json(); } catch (e) { data = null; }
    if (r.status === 401) { S.consents = {}; toast(t("Session expired — starting again", "सत्र समाप्त — फिर से शुरू")); await api("POST", "/api/session"); }
    if (!r.ok) { const err = new Error(errText(data && data.detail)); err.status = r.status; err.data = data; throw err; }
    rememberTranslations(data);
    if (method === "POST" && path === "/api/consent" && body && body.purpose) S.consents[body.purpose] = true;
    if (method === "POST" && path === "/api/consent/withdraw" && body && body.purpose) delete S.consents[body.purpose];
    if (method === "POST" && path === "/api/delete-all") S.consents = {};
    if (method === "GET" && path === "/api/privacy" && data && Array.isArray(data.consents)) {
      S.consents = {};
      data.consents.forEach(function (c) { if (c.active) S.consents[c.purpose] = true; });
    }
    if (method === "POST" && path === "/api/profile") S.businessProfile = body;
    if (method === "POST" && path === "/api/venture") S.businessProfile = null;
    if (method === "POST" && /^\/api\/(tools\/|starter\/|generate\/|ask$|copilot$)/.test(path)) {
      S.savedTools = S.savedTools || {}; S.savedTools[path] = { input: body || {}, output: data }; saveJourney();
    }
    return data;
  }
  async function cloudConsent(purpose) {
    if (S.consents && S.consents[purpose]) return true;
    const privacy = await api("GET", "/api/privacy");
    if (privacy.consents.some(function (c) { return c.purpose === purpose && c.active; })) return true;
    const message = purpose === "cloud_ai"
      ? t("Allow Google Gemini to process your entered text and business context for this session? Redaction can miss personal information. Do not include identity or bank details. Provider terms apply; withdrawal cannot recall data already sent. Cancel keeps local guidance.", "इस सत्र में Google Gemini को आपका लिखा पाठ और व्यवसाय की जानकारी भेजने दें? निजी जानकारी छिपाने में चूक हो सकती है। पहचान या बैंक विवरण न लिखें। प्रदाता की शर्तें लागू हैं; भेजा डेटा वापस नहीं आता। रद्द करने पर स्थानीय मार्गदर्शन मिलेगा।")
      : t("Allow speech services for this session? Gnani or your browser's provider may receive audio or read-aloud text. Do not speak identity or bank details. Provider terms apply; withdrawal cannot recall data already sent. Cancel to use typing.", "इस सत्र में वाणी सेवाएँ इस्तेमाल करने दें? Gnani या ब्राउज़र का प्रदाता ऑडियो या पढ़ा जाने वाला पाठ पा सकता है। पहचान या बैंक विवरण न बोलें। प्रदाता की शर्तें लागू हैं; भेजा डेटा वापस नहीं आता। टाइप करने के लिए रद्द करें।");
    if (!window.confirm(message)) return false;
    await api("POST", "/api/consent", { purpose: purpose });
    return true;
  }
  // Read aloud: Gnani voice through our server when configured, otherwise the browser's built-in voice.
  function speakLocal(text) {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text); u.lang = SPEECH[S.lang] || "en-IN"; u.rate = 0.95;
    window.speechSynthesis.speak(u);
  }
  async function speak(text) {
    try { if (!(await cloudConsent("cloud_voice"))) return; } catch (e) { toast(e.message); return; }
    if (S.audio) { S.audio.pause(); S.audio = null; }
    if (!S.voice || !text) return speakLocal(text);
    try {
      const r = await fetch("/api/voice/tts", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: String(text).slice(0, 600) }) });
      if (!r.ok) throw new Error("tts");
      const url = URL.createObjectURL(await r.blob());
      S.audio = new Audio(url);
      S.audio.onended = function () { URL.revokeObjectURL(url); };
      await S.audio.play();
    } catch (e) { speakLocal(text); }
  }
  function speakBtn(textFn) { return el("button", { class: "speak", "aria-label": t("Read aloud", "पढ़कर सुनाएँ"), onclick: function () { speak(typeof textFn === "function" ? textFn() : textFn); } }, icon("speaker")); }
  function openModal() { const b = document.getElementById("modalBody"); b.textContent = ""; add(b, el("button", { class: "ghost", onclick: closeModal }, "← ", t("Back", "पीछे"))); for (let i = 0; i < arguments.length; i++) add(b, arguments[i]); document.getElementById("modal").classList.remove("hidden"); }
  function closeModal() { document.getElementById("modal").classList.add("hidden"); }

  // Explainability widget: shows any DecisionRecord.
  function why(d, label) {
    if (!d) return null;
    const pct = Math.round((d.confidence || 0) * 100);
    return el("details", { class: "why" },
      el("summary", null, label || t("Why? (explanation)", "क्यों? (कारण)")),
      el("p", null, L(d, "explanation_")),
      d.counterfactual_en ? el("p", null, el("b", null, t("What would change it: ", "क्या बदलने से बदलेगा: ")), L(d, "counterfactual_")) : null,
      el("p", { class: "mut" }, t("Rule used: ", "इस्तेमाल हुआ नियम: "), d.rule_or_method),
      d.inputs_used && d.inputs_used.length ? el("p", { class: "mut" }, t("Based on: ", "आधार: "), d.inputs_used.join(" · ")) : null,
      el("p", { class: "mut" }, t("Confidence: ", "भरोसा: "), el("span", { class: "conf" }, el("div", { style: "width:" + pct + "%" })), " " + pct + "%"),
      sourcesList(d.sources));
  }
  function sourcesList(src) {
    if (!src || !src.length) return null;
    return el("p", { class: "mut" }, t("Sources: ", "स्रोत: "), src.map(function (s, i) {
      return [i ? " · " : "", el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title)];
    }));
  }
  function stageBar(stage) {
    const sp = [];
    for (let i = 0; i <= 4; i++) sp.push(el("div", { class: "s" + (i < stage ? " done" : i === stage ? " cur" : "") },
      el("span", { class: "dot" }, i < stage ? "✓" : String(i)), L(S.catalog.stages[i])));
    return el("div", { class: "stepper", "aria-label": "stage " + stage }, sp);
  }
  const VICON = { dairy: "cow", ecommerce: "package", food: "cooking-pot", creator: "paint-brush", kirana: "storefront", tailoring: "sparkle", salon: "sparkle", repair: "phone", coaching: "users" };
  const QICON = { capital: "currency-inr", operating: "seal-check", research: "magnifying-glass", land: "house", animals: "cow",
    buyer: "drop", product: "package", supply: "factory", bank_pan: "bank", premises: "cooking-pot", trial: "bowl-food",
    created: "pen-nib", original: "users", copies: "floppy-disk", offer: "package", location: "map-pin",
    billing: "currency-inr", machines: "sparkle", equipment: "sparkle", material: "clipboard-text" };
  function natureLabel(n) {
    return n === "digital" ? t("Mostly online — Hetu can do most of it", "ज़्यादातर ऑनलाइन — हेतु ज़्यादातर काम करेगा")
      : t("Part online, part done by you", "कुछ ऑनलाइन, कुछ आप खुद");
  }
  function ventureTile(v, onclick, extra) {
    const ph = PHOTOS[v.id];
    return el("button", { class: "big", onclick: onclick }, el("span", { class: "ic" + (ph ? " thumb" : "") },
        ph ? el("img", { src: ph.src, alt: "", loading: "lazy", width: 96, height: 96 }) : icon(VICON[v.id] || "storefront")),
      el("span", { class: "tx" }, L(v), el("span", { class: "sub" }, natureLabel(v.nature))), extra || null, el("span", { class: "go" }, icon("arrow")));
  }
  function regChip(st) {
    const m = { required: ["Required", "ज़रूरी"], check: ["Check with your local office", "स्थानीय कार्यालय से पूछें"], recommended: ["Recommended", "सुझाया गया"],
      optional: ["Optional", "वैकल्पिक"], not_needed: ["Not needed", "ज़रूरी नहीं"] }[st] || [st, st];
    return el("span", { class: "chip reg reg-" + st }, t(m[0], m[1]));
  }
  function tagChip(tag) {
    const m = { auto: ["Hetu does it", "हेतु करेगा"], approve: ["Needs your approval", "आपकी अनुमति"], offline: ["You do it yourself", "आप खुद करेंगे"] }[tag];
    return el("span", { class: "chip tag-" + tag }, t(m[0], m[1]));
  }

  // ------------------------------------------------------------ boot
  async function boot() {
    S.offline = false;
    // Capture a language choice made while the page is still loading (it is applied once loading finishes).
    document.getElementById("langSel").onchange = function () { S.lang = this.value; S.langTouched = true; if (S.ready) toggleLang(); };
    const s = await api("POST", "/api/session");
    S.llm = s.llm; S.voice = !!s.voice; S.dev = !!s.dev;
    S.catalog = await api("GET", "/api/catalog");
    try { S.MR = await (await fetch("/i18n/mr.json", { credentials: "same-origin" })).json(); } catch (e) { S.MR = {}; }
    try { S.exportLocales = await (await fetch("/i18n/downloads.json")).json(); } catch (e) { S.exportLocales = {}; }
    let saved = null;
    try { saved = await loadJourney(); } catch (e) { toast(t("Saved journey could not be opened.", "सहेजी यात्रा नहीं खुल सकी।")); }
    if (saved) {
      S.restoring = true;
      try {
        if (!S.langTouched) S.lang = saved.lang || "en";
        await api("POST", "/api/lang", { lang: S.lang });
        const v = await api("POST", saved.venture === "custom" ? "/api/profile" : "/api/venture", saved.venture === "custom" ? saved.profile : { venture: saved.venture });
        S.venture = saved.venture; S.ventureInfo = v.venture; S.questions = v.questions; S.answers = saved.answers || {};
        S.qi = Math.min(saved.qi || 0, Math.max(0, S.questions.length - 1)); S.tab = saved.tab || "road"; S.savedTools = saved.tools || {}; S.savedExports = saved.exports || {}; S.doneTasks = saved.doneTasks || {};
        if (S.savedTools["/api/tools/plan"]) await api("POST", "/api/tools/plan", S.savedTools["/api/tools/plan"].input);
        if (saved.assessed) S.assess = await api("POST", "/api/assess", { answers: S.answers });
        s.lang = S.lang; s.venture = S.venture; s.stage = S.assess ? S.assess.stage : null;
      } finally { S.restoring = false; }
    }
    if (s.lang && !S.langTouched) S.lang = s.lang;   // a language picked while the page was loading wins
    if (S.langTouched) api("POST", "/api/lang", { lang: S.lang }).catch(function () {});
    S.ready = true;
    document.getElementById("homeBtn").onclick = function () { renderLanding(); };
    document.getElementById("menuBtn").onclick = toggleMenu;
    document.getElementById("modalClose").appendChild(icon("x"));
    document.getElementById("modalClose").onclick = closeModal;
    applyLang();
    if (s.venture && s.stage !== null && s.stage !== undefined) {
      const st = await api("GET", "/api/state");
      S.venture = s.venture; S.ventureInfo = st.venture_info;
      S.questions = st.questions || S.questions; S.answers = st.answers || S.answers;
      S.assess = S.assess || { stage: st.stage, tasks: st.tasks, insights: st.insights, stage_name: S.catalog.stages[st.stage], forms_unlocked: st.stage >= 3 };
      if (saved && saved.screen === "questions" && S.questions.length) renderQuestion(); else renderDashboard();
    } else if (saved && S.questions.length) renderQuestion();
    else renderLanding();
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(function () {});
  }
  function applyLang() {
    document.documentElement.lang = S.lang;
    document.getElementById("langSel").value = S.lang;
    document.getElementById("brandName").textContent = t("Hetu", "हेतु");
    document.querySelector(".skip").textContent = t("Skip to content", "सामग्री पर जाएँ");
  }
  async function toggleLang() {
    S.lang = document.getElementById("langSel").value; S.langTouched = true; applyLang();
    api("POST", "/api/lang", { lang: S.lang }).catch(function () {});
    if (S.rerender) S.rerender();
    saveJourney();
  }

  // ------------------------------------------------------------ home: describe your goal
  // ------------------------------------------------------------ navigation (floating bar + full height mobile menu)
  function navItems(mode) {
    if (S.offline) return [];
    if (mode === "landing") return [
      { id: "features", label: t("Features", "सुविधाएँ"), href: "#features" },
      { id: "how", label: t("How it works", "यह कैसे काम करता है"), href: "#how" },
      { id: "faq", label: t("Questions", "सवाल"), href: "#faq" },
      { id: "desk", label: t("Filing desk", "फ़ाइलिंग डेस्क"), icon: "certificate", onclick: renderDesk },
      { id: "privacy", label: t("Privacy", "गोपनीयता"), icon: "shield-check", onclick: renderPrivacy },
      { id: "start", label: S.assess ? t("Continue my plan", "मेरी योजना जारी रखें") : t("Start my free plan", "मेरी मुफ़्त योजना शुरू करें"), cta: true, onclick: S.assess ? renderDashboard : renderHome },
    ];
    return [
      { id: "about", label: t("Home", "होम"), icon: "house", onclick: renderLanding },
      { id: "desk", label: t("Filing desk", "फ़ाइलिंग डेस्क"), icon: "certificate", onclick: renderDesk },
      { id: "why", label: t("Why?", "क्यों?"), icon: "clipboard-text", onclick: renderTimeline },
      { id: "privacy", label: t("Privacy", "गोपनीयता"), icon: "shield-check", onclick: renderPrivacy },
      { id: "bug", label: t("Report a bug or issue", "बग या समस्या बताएँ"), icon: "warning", onclick: function () { window.location.href = bugMailHref(); } },
    ];
  }
  function renderNav(mode, current) {
    S.navMode = mode; S.navCurrent = current;
    const bar = document.getElementById("navlinks"), menu = document.getElementById("mobilemenu");
    bar.textContent = ""; menu.textContent = "";
    navItems(mode).forEach(function (it, i) {
      const act = function (e) { if (!it.href) { e.preventDefault(); closeMenu(); it.onclick(); } else closeMenu(); };
      const cur = it.id === current ? "page" : null;
      add(bar, it.href ? el("a", { class: "navlink", href: it.href, onclick: act }, it.label)
        : el("button", { class: it.cta ? "navcta" : "navlink", "aria-current": cur, onclick: act }, it.icon ? icon(it.icon) : null, it.label));
      const m = it.href ? el("a", { class: "mlink", href: it.href, onclick: act }, it.label)
        : el("button", { class: "mlink", "aria-current": cur, onclick: act }, it.icon ? icon(it.icon) : null, it.label);
      m.style.transitionDelay = Math.min(i * 60, 400) + "ms";
      add(menu, m);
    });
  }
  function closeMenu() {
    const b = document.getElementById("menuBtn"), m = document.getElementById("mobilemenu");
    b.setAttribute("aria-expanded", "false"); m.classList.remove("open"); m.setAttribute("aria-hidden", "true"); document.body.classList.remove("menu-open");
  }
  function toggleMenu() {
    const b = document.getElementById("menuBtn"), m = document.getElementById("mobilemenu");
    const open = b.getAttribute("aria-expanded") !== "true";
    b.setAttribute("aria-expanded", String(open)); m.classList.toggle("open", open); m.setAttribute("aria-hidden", String(!open)); document.body.classList.toggle("menu-open", open);
  }

  // ------------------------------------------------------------ landing page (editorial, split hero)
  function renderLanding() {
    S.rerender = renderLanding;
    const vById = {}; S.catalog.ventures.forEach(function (v) { vById[v.id] = v; });
    const slides = [
      { id: "dairy", color: "var(--label-1)" },
      { id: "ecommerce", color: "var(--label-2)" },
      { id: "creator", color: "var(--label-3)" },
    ].filter(function (s) { return vById[s.id]; });   // never crash if the server's catalog differs (e.g. an older server)
    const ctaLabel = t("Start my free plan", "मेरी मुफ़्त योजना शुरू करें");

    // Example plan card for the hero slideshow: real steps and counts from the rules engine.
    function exampleCard(v, color) {
      const c = v.counts, total = c ? c.auto + c.approve + c.offline : 0;
      const tagTxt = { auto: t("Hetu does it", "हेतु करेगा"), approve: t("Hetu fills, you approve", "हेतु भरेगा, आप मंज़ूर करेंगे"), offline: t("You do it yourself", "आप खुद करेंगे") };
      return el("div", { class: "lp-label", style: "background:" + color },
        el("div", { class: "top" }, el("span", { class: "wm-s" }, t("Hetu", "हेतु")), el("span", { class: "ex" }, t("(Example) plan", "(उदाहरण) योजना"))),
        el("div", { class: "vt" }, el("span", { class: "serif-i" }, t("for a", "किसके लिए:")), " ", L(v)),
        el("div", { class: "prev" }, (v.preview || []).map(function (p) {
          return el("div", { class: "pr" }, el("span", { class: "pd pd-" + p.tag, "aria-hidden": "true" }),
            el("span", null, el("span", { class: "pt" }, L(p, "title_")), el("span", { class: "pg" }, tagTxt[p.tag])));
        })),
        total ? el("div", { class: "bot" }, total + t(" steps · ", " कदम · ") + c.auto + t(" by Hetu · ", " हेतु · ") + c.approve + t(" need your OK · ", " आपकी मंज़ूरी · ") + c.offline + t(" by you", " आप खुद")) : null,
        el("div", { class: "why-line" }, t("Every step says who does it, and why.", "हर कदम बताता है कि उसे कौन करेगा, और क्यों।")));
    }

    // Dictionary style entry for the name; shown in the hero when the screen is too short for the plan card.
    function wordEntry() {
      return el("div", { class: "lp-word" },
        el("div", { class: "dev", lang: "sa" }, "हेतु"),
        el("div", { class: "meta" }, el("span", { class: "rom" }, "hetu"), el("span", null, "·"), el("span", null, t("Sanskrit, noun", "संस्कृत, संज्ञा"))),
        el("ol", { class: "defs" },
          el("li", null, t("the reason; the cause.", "कारण; वजह।")),
          el("li", null, t("in Nyāya logic, the ground that makes a conclusion valid.", "न्याय दर्शन में, वह आधार जो निष्कर्ष को सही ठहराता है।"))));
    }

    function planCard() {
      const row = function (a, b) { return el("div", { class: "row" }, el("span", null, a), el("b", null, b)); };
      return el("div", { class: "plan3d", role: "img", "aria-label": t("Example Hetu plan for a dairy farm", "डेयरी फ़ार्म के लिए हेतु योजना का उदाहरण") },
        el("div", { class: "wm" }, t("Hetu", "हेतु")),
        el("div", { class: "pl" }, t("Your plan · Dairy farm", "आपकी योजना · डेयरी फ़ार्म")),
        row(t("Stage", "चरण"), t("3 · Ready to register", "3 · पंजीकरण के लिए तैयार")),
        row(t("Udyam registration", "उद्यम पंजीकरण"), t("Your approval", "आपकी अनुमति")),
        row(t("Buy animals, vet check", "पशु ख़रीदें, जाँच"), t("In person", "खुद जाकर")),
        row(t("Budget and cash plan", "बजट और नकदी योजना"), t("Hetu does it", "हेतु करेगा")),
        row(t("Verifier", "जाँचकर्ता"), t("19 of 19 match", "19 में 19 मेल")),
        el("div", { class: "foot" }, t("Explained, step by step", "हर कदम, कारण सहित")));
    }

    // ---- split hero
    const left = el("div", { class: "lp-left" },
      el("div", { class: "lp-object" }, planCard(), wordEntry()),
      el("div", { class: "lp-meta" }, el("span", { class: "paren" }, t("(For)", "(किसके लिए)")),
        el("span", { class: "label", style: "color:inherit" }, t("First time business owners in India", "भारत में पहली बार व्यवसाय शुरू करने वाले"))),
      el("h1", { class: "lp-h1", id: "lpTitle" },
        el("span", { class: "l1" }, t("Start your business,", "अपना व्यवसाय शुरू करें,")),
        el("span", { class: "l2" }, t("with a helper who explains every step", "हर कदम समझते हुए"))),
      el("p", { class: "lp-sub" }, t("Hetu checks how ready you are, gives you a clear plan, and fills forms like Udyam, GST and FSSAI for you. You enter the OTP and you press submit.",
        "हेतु देखता है कि आप कितने तैयार हैं, साफ़ योजना देता है, और उद्यम, GST और FSSAI जैसे फ़ॉर्म आपके लिए भरता है। OTP आप डालते हैं और सबमिट आप दबाते हैं।")),
      el("div", { class: "lp-actions" },
        el("button", { class: "lp-cta", id: "startCta", onclick: S.assess ? renderDashboard : renderHome }, S.assess ? t("Continue my plan", "मेरी योजना जारी रखें") : ctaLabel, icon("arrow-right")),
        el("a", { class: "lp-under", href: "#how" }, t("Free · Hindi, Marathi and English", "मुफ़्त · हिंदी, मराठी और अंग्रेज़ी"))),
      el("p", { class: "lp-sub", style: "margin-top:12px;font-size:13px;opacity:.85" },
        t("Practice form filling runs on safe sandbox replicas today. Use Hetu's Copy-paste guide to file directly on the real Udyam, GST and FSSAI portals.",
          "स्वचालित फ़ॉर्म भरना अभी सुरक्षित अभ्यास (सैंडबॉक्स) प्रतियों पर चलता है। असली उद्यम, GST और FSSAI पोर्टल पर भरने के लिए हेतु की कॉपी-पेस्ट गाइड इस्तेमाल करें।")));

    const slideEls = slides.map(function (s, i) {
      const v = vById[s.id], ph = PHOTOS[s.id];
      return el("div", { class: "lp-slide" + (i === 0 ? " on" : ""), "aria-hidden": i === 0 ? "false" : "true" },
        el("div", { class: "bg", style: "background-image:url(" + ph.src + ")" }),
        exampleCard(v, s.color));
    });
    const dots = slides.map(function (s, i) {
      return el("button", { class: "d" + (i === 0 ? " on" : ""), "aria-label": t("Show ", "दिखाएँ ") + L(vById[s.id]), onclick: function () { go(i); stop(); } });
    });
    const pauseBtn = el("button", { class: "pause", "aria-label": t("Pause slideshow", "स्लाइडशो रोकें"), onclick: function () { S.slideTimer ? stop() : start(); } }, "❚❚");
    let cur = 0;
    function go(i) {
      slideEls[cur].classList.remove("on"); slideEls[cur].setAttribute("aria-hidden", "true"); dots[cur].classList.remove("on");
      cur = i;
      slideEls[cur].classList.add("on"); slideEls[cur].setAttribute("aria-hidden", "false"); dots[cur].classList.add("on");
    }
    function start() { stop(); S.slideTimer = setInterval(function () { go((cur + 1) % slides.length); }, 5000); pauseBtn.textContent = "❚❚"; pauseBtn.setAttribute("aria-label", t("Pause slideshow", "स्लाइडशो रोकें")); }
    function stop() { if (S.slideTimer) clearInterval(S.slideTimer); S.slideTimer = null; pauseBtn.textContent = "▶"; pauseBtn.setAttribute("aria-label", t("Play slideshow", "स्लाइडशो चलाएँ")); }
    const right = el("div", { class: "lp-right", "aria-roledescription": "carousel", "aria-label": t("Businesses Hetu supports", "हेतु किन व्यवसायों में मदद करता है") },
      slideEls, el("div", { class: "lp-dots" }, el("span", null, "01"), dots, el("span", null, "0" + slides.length), pauseBtn));
    const hero = el("section", { class: "lp-split", "aria-labelledby": "lpTitle" }, left, right);

    // ---- who it is for (photo cards with label overlays and real step counts)
    const desc = {
      dairy: t("From visiting dairies and arranging fodder to Udyam and FSSAI registration. Most of the work happens on the ground, so Hetu guides and reminds you.",
        "डेयरी देखने और चारे की व्यवस्था से लेकर उद्यम और FSSAI पंजीकरण तक। ज़्यादातर काम ज़मीन पर होता है, इसलिए हेतु मार्गदर्शन देता है और याद दिलाता है।"),
      ecommerce: t("Choosing a product, checking a domain name, drafting store policies and registering for GST. Almost everything is digital, so Hetu does most of it.",
        "उत्पाद चुनना, डोमेन नाम जाँचना, दुकान की नीतियाँ बनाना और GST पंजीकरण। लगभग सब डिजिटल है, इसलिए ज़्यादातर काम हेतु करता है।"),
      creator: t("A book, song, painting or app you made. Hetu checks authorship, explains copyright, and fills the Form XIV application. You sign, pay and submit.",
        "आपकी बनाई किताब, गाना, पेंटिंग या ऐप। हेतु लेखक की जाँच करता है, कॉपीराइट समझाता है, और फ़ॉर्म XIV भरता है। हस्ताक्षर, भुगतान और सबमिट आप करते हैं।"),
    };
    const who = el("section", { class: "lp-section reveal", id: "who", "aria-labelledby": "wTitle" },
      el("div", { class: "lp-headrow" },
        el("div", null, el("div", { class: "label" }, el("span", { class: "paren" }, t("(Who)", "(किसके)")), t("It is for", "लिए")),
          el("h2", { id: "wTitle" }, (function () {
            const n = slides.length, en = ["", "One", "Two", "Three", "Four", "Five"][n] || String(n), hi = ["", "एक", "दो", "तीन", "चार", "पाँच"][n] || String(n);
            if (S.lang === "mr") return n === 1 ? "एक प्रकारचा व्यवसाय, एक प्रामाणिक योजना" : (["", "एक", "दोन", "तीन", "चार", "पाच"][n] || n) + " प्रकारचे व्यवसाय, प्रत्येकासाठी एक प्रामाणिक योजना";
            return n === 1 ? t("One kind of business, one honest plan", "एक तरह का व्यवसाय, एक सच्ची योजना")
              : t(en + " kinds of business, one honest plan for each", hi + " तरह के व्यवसाय, हर एक के लिए सच्ची योजना");
          })())),
        el("p", null, t("Every plan is built from rules you can read. A dairy farm and an online store get very different steps, and Hetu tells you which ones it can do for you.",
          "हर योजना पढ़े जा सकने वाले नियमों से बनती है। डेयरी फ़ार्म और ऑनलाइन दुकान के कदम बहुत अलग होते हैं, और हेतु बताता है कि कौन से कदम वह आपके लिए कर सकता है।"))),
      el("div", { class: "pcards", style: "--cols:" + Math.max(1, slides.length) }, slides.map(function (s) {
        const v = vById[s.id], ph = PHOTOS[s.id], c = v.counts || { auto: 0, approve: 0, offline: 0 };
        const total = c.auto + c.approve + c.offline;
        return el("button", { class: "pcard", onclick: function () { chooseVenture(v.id); } },
          el("div", { class: "ph" }, el("img", { src: ph.src, alt: t(ph.en, ph.hi), loading: "lazy", width: 800, height: 1000 }),
            el("div", { class: "mini", style: "background:" + s.color, "aria-hidden": "true" },
              el("div", { class: "wm" }, t("Hetu", "हेतु")),
              el("div", null, el("span", { class: "serif-i" }, t("Planning", "योजना")), el("span", { class: "caps" }, L(v))),
              el("div", { class: "caps" }, v.nature === "digital" ? t("Mostly online", "ज़्यादातर ऑनलाइन") : t("Partly by you", "कुछ आप खुद")))),
          el("p", null, desc[s.id]),
          total === 0 ? null : el("div", { class: "data" }, el("span", null, total + t(" steps", " कदम")),
            el("span", null, c.auto + t(" by Hetu · ", " हेतु · ") + c.offline + t(" by you", " आप खुद"))));
      })));

    // ---- tagline reveal
    const tagWords = ({ hi: "काग़ज़ी काम हेतु करेगा। फ़ैसले हमेशा आपके।", mr: "कागदपत्रांचे काम हेतु करेल. निर्णय नेहमी तुमचे." }[S.lang] || "Hetu does the paperwork. You make every decision.").split(" ");
    const tagline = el("section", { class: "tagline", "aria-label": tagWords.join(" ") },
      tagWords.map(function (w, i) { return [el("span", { class: "w" + (i >= Math.ceil(tagWords.length / 2) ? " accent" : ""), "aria-hidden": "true" }, w), " "]; }));

    // ---- dark rules section
    const rules = [
      [t("Explains", "समझाता"), t("Every decision shows its rule", "हर फ़ैसले के साथ उसका नियम")],
      [t("Protects", "बचाता"), t("The AI never sees your ID numbers", "AI आपके पहचान नंबर नहीं देखता")],
      [t("Waits", "रुकता"), t("You enter the OTP and submit", "OTP और सबमिट आपके हाथ में")],
    ];
    const facts = [
      [t("Readiness", "तैयारी"), t("Five stages, from idea to running business", "पाँच चरण, विचार से चालू व्यवसाय तक")],
      [t("Verifier", "जाँचकर्ता"), t("Four copies of every value must match before submit", "सबमिट से पहले हर मान की चार प्रतियाँ मेल खानी चाहिए")],
      [t("Your data", "आपका डेटा"), t("Deleted after you submit, with a receipt", "सबमिट के बाद मिटाया जाता है, रसीद के साथ")],
      [t("Language", "भाषा"), t("Hindi, Marathi and English, by voice or text", "हिंदी, मराठी और अंग्रेज़ी, बोलकर या लिखकर")],
    ];
    const dark = el("div", { class: "lp-dark" }, el("section", { class: "lp-section reveal", "aria-labelledby": "rTitle" },
      el("div", null,
        el("div", { class: "label", id: "rTitle" }, el("span", { class: "paren" }, t("(Our)", "(हमारे)")), t("Rules", "नियम")),
        el("p", { class: "serif-i", style: "font-size:20px;line-height:28px;color:var(--copper-hi);margin:var(--s-200) 0 0;max-width:460px" },
          t("हेतु, hetu: Sanskrit for “the reason”. A word two thousand years old, naming an AI that must show its reasoning.",
            "हेतु: संस्कृत में “कारण”। दो हज़ार साल पुराना शब्द, एक ऐसे AI का नाम जिसे अपना तर्क दिखाना ही होगा।")),
        el("div", { class: "rules" }, rules.map(function (r) { return el("div", { class: "r" }, el("span", { class: "w" }, r[0]), el("span", { class: "k" }, r[1])); })),
        el("div", { class: "facts" }, facts.map(function (f) { return el("div", null, el("span", { class: "label" }, f[0]), el("p", null, f[1])); }))),
      el("div", { class: "lp-photo" }, el("img", { src: "/img/hero-field.jpg", alt: t("A farmer ploughing a wet field with a bullock", "बैल के साथ गीले खेत में हल चलाता किसान"), loading: "lazy", width: 1600, height: 1067 }),
        el("span", { class: "tag" }, el("span", { class: "serif-i" }, t("Built for", "किसके लिए")), t("Bharat, village to city", "भारत, गाँव से शहर तक")))));

    // ---- how it works
    const steps = [
      [t("Tell us your idea", "अपना विचार बताइए"), t("Speak or type in Hindi, Marathi or English. For example: I want to start a dairy farm.", "हिंदी, मराठी या अंग्रेज़ी में बोलिए या लिखिए। जैसे: मुझे डेयरी फ़ार्म शुरू करना है।")],
      [t("Answer six quick questions", "छह छोटे सवालों के जवाब दें"), t("Tap simple answers about money, space and buyers. Hetu shows your stage and what to do next.", "पैसे, जगह और खरीदारों के बारे में आसान जवाब चुनें। हेतु आपका चरण और अगला कदम दिखाता है।")],
      [t("Follow your plan", "अपनी योजना पर चलें"), t("Do the steps in person, and when you are ready, let Hetu fill the forms. You check the review and press submit.", "बाहर के काम खुद करें, और तैयार होने पर हेतु से फ़ॉर्म भरवाएँ। आप समीक्षा जाँचें और सबमिट दबाएँ।")],
    ];
    const how = el("section", { class: "lp-section reveal", id: "how", "aria-labelledby": "hTitle" },
      el("div", { class: "lp-headrow" },
        el("div", null, el("div", { class: "label" }, el("span", { class: "paren" }, t("(How)", "(कैसे)")), t("It works", "काम करता है")),
          el("h2", { id: "hTitle" }, t("Three steps, about five minutes to your plan", "तीन कदम, लगभग पाँच मिनट में आपकी योजना"))),
        el("p", null, t("No sign up and no documents needed to get your plan. Documents are only asked for when you choose to let Hetu fill a form.",
          "योजना पाने के लिए न साइन अप, न दस्तावेज़। दस्तावेज़ तभी माँगे जाते हैं जब आप हेतु से फ़ॉर्म भरवाना चुनें।"))),
      el("div", { class: "steps" }, steps.map(function (s, i) { return el("article", null, el("div", { class: "num" }, "0" + (i + 1)), el("h3", null, s[0]), el("p", null, s[1])); })));

    // ---- FAQ
    const qa = [
      [t("Is Hetu free?", "क्या हेतु मुफ़्त है?"), t("Yes. There is no fee and no sign up. Government portals may charge their own fees for some registrations, and Hetu tells you before that step.", "हाँ। कोई शुल्क नहीं और साइन अप नहीं। कुछ पंजीकरणों के लिए सरकारी पोर्टल अपना शुल्क ले सकते हैं, और हेतु उस कदम से पहले बताता है।")],
      [t("Is this a government website?", "क्या यह सरकारी वेबसाइट है?"), t("No. Hetu is an independent helper. In this demo the forms are practice copies of Udyam, GST and FSSAI, clearly marked, and nothing is sent to any government office.", "नहीं। हेतु एक स्वतंत्र सहायक है। इस डेमो में उद्यम, GST और FSSAI के फ़ॉर्म अभ्यास प्रतियाँ हैं, साफ़ चिह्नित, और किसी सरकारी दफ़्तर को कुछ नहीं भेजा जाता।")],
      [t("Do you store my Aadhaar number?", "क्या आप मेरा आधार नंबर रखते हैं?"), t("No. It is kept encrypted in memory only while the form is filled, never written to disk, and deleted right after you submit. Only the last four digits are ever shown.", "नहीं। यह केवल फ़ॉर्म भरते समय मेमोरी में एन्क्रिप्टेड रहता है, कभी डिस्क पर नहीं लिखा जाता, और सबमिट के तुरंत बाद मिटा दिया जाता है। केवल आख़िरी चार अंक दिखाए जाते हैं।")],
      [t("Will the AI submit forms without me?", "क्या AI मेरे बिना फ़ॉर्म जमा कर देगा?"), t("Never. Hetu has no way to press submit, pay, or enter an OTP. You check the review, enter the OTP yourself and press submit.", "कभी नहीं। हेतु के पास सबमिट, भुगतान या OTP डालने का कोई तरीका नहीं है। आप समीक्षा जाँचते हैं, OTP खुद डालते हैं और सबमिट दबाते हैं।")],
      [t("I only have an idea. Can Hetu still help?", "मेरे पास सिर्फ़ विचार है। क्या हेतु मदद कर सकता है?"), t("Yes. At the idea stage you get practical advice with sources and the steps to do first. Forms stay locked until you are ready, so you do not waste money.", "हाँ। विचार के चरण में आपको स्रोत सहित व्यावहारिक सलाह और पहले करने वाले कदम मिलते हैं। तैयार होने तक फ़ॉर्म बंद रहते हैं, ताकि पैसा बर्बाद न हो।")],
      [t("Which businesses are supported?", "कौन से व्यवसाय शामिल हैं?"), t("Dairy farms, online stores, food businesses such as tiffin, sweets and bakery, and creative works that need copyright registration. More are being added.", "डेयरी फ़ार्म, ऑनलाइन दुकान, टिफ़िन, मिठाई, बेकरी जैसे खाने के व्यवसाय, और कॉपीराइट पंजीकरण वाले रचनात्मक काम। और जोड़े जा रहे हैं।")],
      [t("Can Hetu file trademarks and patents too?", "क्या हेतु ट्रेडमार्क और पेटेंट भी दाखिल कर सकता है?"), t("Copyright, yes: the law asks the applicant to sign, so Hetu fills Form XIV and you sign, pay and submit. Trademark and patent filings made for someone else must go through a registered agent or an advocate, so for those Hetu explains the steps and helps you prepare, but does not file.", "कॉपीराइट, हाँ: क़ानून के अनुसार आवेदक हस्ताक्षर करता है, इसलिए हेतु फ़ॉर्म XIV भरता है और आप हस्ताक्षर, भुगतान और सबमिट करते हैं। किसी और के लिए ट्रेडमार्क और पेटेंट दाखिल करना पंजीकृत एजेंट या वकील के ज़रिए होना चाहिए, इसलिए वहाँ हेतु कदम समझाता है और तैयारी में मदद करता है, पर दाखिल नहीं करता।")],
      [t("Do I need to install an app?", "क्या ऐप इंस्टॉल करना होगा?"), t("No. Hetu opens in your phone browser from a link. You can add it to your home screen if you like.", "नहीं। हेतु एक लिंक से आपके फ़ोन के ब्राउज़र में खुलता है। चाहें तो इसे होम स्क्रीन पर जोड़ सकते हैं।")],
      [t("What if Hetu gets something wrong?", "अगर हेतु से कोई गलती हो जाए तो?"), t("Every value shows where it came from and how sure Hetu is. Anything uncertain asks you to confirm, and the verifier blocks submission if anything does not match.", "हर मान के साथ दिखता है कि वह कहाँ से आया और हेतु कितना निश्चित है। अनिश्चित चीज़ों पर आपसे पुष्टि माँगी जाती है, और कुछ भी मेल न खाए तो जाँचकर्ता सबमिट रोक देता है।")],
      [t("Found a bug or something not working?", "कोई बग या कुछ काम नहीं कर रहा?"), t("Please email mefoodie1000@gmail.com using 'Report a bug or issue' at the bottom of the page. Describe what happened, but never include Aadhaar, PAN or bank numbers.", "पेज के नीचे 'बग या समस्या बताएँ' से mefoodie1000@gmail.com पर ईमेल करें। बताइए क्या हुआ, पर आधार, PAN या बैंक नंबर कभी न लिखें।")],
      [t("Can I delete my data?", "क्या मैं अपना डेटा मिटा सकता हूँ?"), t("Yes, at any time from the privacy page. Hetu destroys the encryption key and gives you a deletion receipt. Idle sessions are deleted automatically after 30 minutes.", "हाँ, कभी भी गोपनीयता पेज से। हेतु एन्क्रिप्शन कुंजी नष्ट करता है और आपको मिटाने की रसीद देता है। निष्क्रिय सत्र 30 मिनट बाद अपने आप मिट जाते हैं।")],
    ];
    const faq = el("section", { class: "lp-section reveal faq", id: "faq", "aria-labelledby": "fTitle" }, el("div", { class: "faq-wrap" },
      el("div", null, el("div", { class: "label" }, el("span", { class: "paren" }, t("(Your)", "(आपके)")), t("Questions", "सवाल")),
        el("h2", { id: "fTitle", style: "font-size:48px;line-height:56px" }, t("Answers before you start", "शुरू करने से पहले जवाब"))),
      el("div", null, qa.map(function (q) { return el("details", null, el("summary", null, q[0], icon("plus")), el("p", null, q[1])); }))));

    // ---- final, "choose and start" panel
    let picked = null;
    const optBtns = slides.map(function (s) {
      const v = vById[s.id];
      const b = el("button", { "aria-pressed": "false", onclick: function () {
        picked = picked === v.id ? null : v.id;
        optBtns.forEach(function (x) { x.setAttribute("aria-pressed", String(x === b && picked === v.id)); });
      } }, el("span", { class: "label" }, v.nature === "digital" ? t("Mostly online", "ज़्यादातर ऑनलाइन") : t("Partly by you", "कुछ आप खुद")),
        el("span", { class: "v" }, L(v)));
      return b;
    });
    const final = el("div", { class: "final" }, el("section", { class: "lp-section reveal", "aria-labelledby": "finTitle" },
      el("div", null, (function () { const c = planCard(); c.classList.add("static"); return c; })()),
      el("div", null,
        el("h2", { class: "big-wm", id: "finTitle" }, t("Hetu", "हेतु")),
        el("div", { class: "sub-wm" }, el("span", { class: "serif-i" }, t("Your ", "आपकी ")), t("free business plan", "मुफ़्त व्यवसाय योजना")),
        el("p", null, t("Pick your business to jump straight to the six questions, or just start and tell us in your own words.", "सीधे छह सवालों पर जाने के लिए अपना व्यवसाय चुनें, या बस शुरू करें और अपने शब्दों में बताएँ।")),
        el("div", { class: "label" }, t("Choose your business", "अपना व्यवसाय चुनें")),
        el("div", { class: "opts" }, optBtns),
        el("button", { class: "lp-cta", id: "startCta2", onclick: function () { picked ? chooseVenture(picked) : renderHome(); } }, ctaLabel, icon("arrow-right")),
        el("div", { class: "small" }, el("span", null, t("Free", "मुफ़्त")), el("span", null, t("No sign up", "साइन अप नहीं")), el("span", null, t("Delete any time", "कभी भी मिटाएँ"))))));

    // ---- footer
    const foot = el("div", { class: "lp-foot-wrap" }, el("footer", { class: "lp-foot" },
      el("div", { class: "top" },
        el("div", null, el("div", { class: "wm" }, t("Hetu", "हेतु")),
          el("p", { class: "about" }, t("Hetu (हेतु) is Sanskrit for “the reason”. In classical Indian logic, the hetu is what makes a conclusion valid. Every decision here shows its hetu.",
            "हेतु संस्कृत में “कारण” है। भारतीय न्याय दर्शन में हेतु वह है जो किसी निष्कर्ष को सही ठहराता है। यहाँ हर फ़ैसला अपना हेतु दिखाता है।"))),
        el("nav", { class: "col", "aria-label": t("Product", "उत्पाद") }, el("span", { class: "label" }, t("Product", "उत्पाद")),
          el("a", { href: "#features" }, t("Features", "सुविधाएँ")),
          el("a", { href: "#how" }, t("How it works", "यह कैसे काम करता है")), el("a", { href: "#faq" }, t("Questions", "सवाल")),
          el("button", { onclick: renderHome }, ctaLabel)),
        el("nav", { class: "col", "aria-label": t("Trust", "भरोसा") }, el("span", { class: "label" }, t("Trust", "भरोसा")),
          el("button", { onclick: renderPrivacy }, t("Privacy", "गोपनीयता")), el("button", { onclick: renderTimeline }, t("Decision log", "फ़ैसलों का लॉग")),
          el("button", { onclick: showTerms }, t("Terms of use", "उपयोग की शर्तें"))),
        el("div", { class: "col" }, el("span", { class: "label" }, t("Contact", "संपर्क")),
          bugLink("foot-bug"),
          el("a", { href: "mailto:" + CONTACT_EMAIL }, CONTACT_EMAIL),
          el("span", { style: "display:block;font-size:13px;line-height:20px;color:rgba(245,234,217,.6);padding-top:4px" },
            t("Please never email Aadhaar, PAN or bank numbers.", "कृपया आधार, PAN या बैंक नंबर कभी ईमेल न करें।")))),
      el("div", { class: "bottom" },
        el("span", null, "© 2026 Hetu · ", t("Created by", "निर्माता:"), " ", el("b", { class: "maker" }, "Yash Naik")),
        el("span", null, t("Not a government website", "सरकारी वेबसाइट नहीं")))));

    mount(hero, who, tagline, dark, how, featuresSection(), faq, final, foot);
    // Home is the first screen: nothing to go back to and nothing to download yet.
    const jn = $app.querySelector(".journey-nav"); if (jn) jn.remove();
    $app.classList.add("landing");
    document.body.dataset.mode = "landing";
    renderNav("landing", "home");   // after mount(), which resets the nav to app mode
    observeReveals();
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) start(); else stop();
  }

  // Free photos under the Unsplash License, stored locally (no third party requests from the user's phone).
  const PHOTOS = {
    dairy: { src: "/img/dairy.jpg", en: "White cows eating fodder from a trough at a dairy farm", hi: "डेयरी फ़ार्म पर नाँद से चारा खाती सफ़ेद गायें" },
    ecommerce: { src: "/img/store.jpg", en: "A seller packing a parcel for an online order", hi: "ऑनलाइन ऑर्डर के लिए पार्सल पैक करता विक्रेता" },
    creator: { src: "/img/creator.jpg", en: "An artist painting a folk art mural of an elephant", hi: "हाथी का लोक कला भित्ति चित्र बनाती एक कलाकार" },
    food: { src: "/img/food.jpg", en: "Jars of roasted namkeen stacked on a sweet shop counter", hi: "मिठाई की दुकान के काउंटर पर रखे भुने नमकीन के डिब्बे" },
  };

  // ------------------------------------------------------------ contact: bug reports go to the site owner's mailbox
  const CONTACT_EMAIL = "mefoodie1000@gmail.com";
  function bugMailHref() {
    const body = [
      t("What happened:", "क्या हुआ:"), "", "",
      t("What you expected:", "आप क्या उम्मीद कर रहे थे:"), "", "",
      "---",
      "Screen: " + (S.page || (document.body.dataset.mode === "landing" ? "landing" : "app")),
      "Language: " + S.lang,
      "Browser: " + navigator.userAgent,
      "",
      t("Please do not include Aadhaar, PAN or bank numbers in this email.", "कृपया इस ईमेल में आधार, PAN या बैंक नंबर न लिखें।"),
    ].join("\n");
    return "mailto:" + CONTACT_EMAIL + "?subject=" + encodeURIComponent("Hetu — bug or issue report") + "&body=" + encodeURIComponent(body);
  }
  function bugLink(cls) {
    return el("a", { class: cls || "", href: bugMailHref() }, t("Report a bug or issue", "बग या समस्या बताएँ"));
  }

  // ------------------------------------------------------------ "What Hetu can do" (every feature, grouped)
  function featuresSection() {
    const G = [
      ["map-trifold", t("Plan your start", "शुरुआत की योजना"), [
        ["seal-check", t("Readiness check", "तैयारी की जाँच"), t("Six questions place you on a stage from idea to running business, with the reason shown.", "छह सवाल आपको विचार से चालू व्यवसाय तक के किसी चरण पर रखते हैं, कारण के साथ।")],
        ["clipboard-text", t("Step-by-step plan", "कदम-दर-कदम योजना"), t("Every step is tagged: Hetu does it, needs your approval, or you do it yourself.", "हर कदम पर निशान: हेतु करेगा, आपकी अनुमति चाहिए, या आप खुद करेंगे।")],
        ["lightbulb", t("Advice with sources", "स्रोत सहित सलाह"), t("Practical tips from official sources. Ask your own questions in your language.", "आधिकारिक स्रोतों से व्यावहारिक सलाह। अपनी भाषा में अपने सवाल पूछें।")],
        ["bank", t("Loan and subsidy check", "लोन और सब्सिडी जाँच"), t("See which schemes may fit you, condition by condition, and what would change the result.", "देखें कौन सी योजनाएँ आपके लिए हो सकती हैं, हर शर्त के साथ, और क्या बदलने से नतीजा बदलेगा।")],
        ["sparkle", t("Done-for-you tools", "आपके लिए तैयार औज़ार"), t("Budget sheet, domain name check, store policy drafts and copyright basics.", "बजट शीट, डोमेन नाम जाँच, दुकान नीतियों के ड्राफ़्ट और कॉपीराइट की बुनियादी बातें।")],
      ]],
      ["robot", t("File with confidence", "भरोसे के साथ फ़ाइल करें"), [
        ["robot", t("Forms filled for you", "आपके लिए फ़ॉर्म भरना"), t("Udyam, GST registration, FSSAI and copyright (Form XIV). You enter the OTP and press submit.", "उद्यम, GST पंजीकरण, FSSAI और कॉपीराइट (फ़ॉर्म XIV)। OTP आप डालते हैं और सबमिट आप दबाते हैं।")],
        ["certificate", t("Filing desk for running businesses", "चल रहे व्यवसायों के लिए फ़ाइलिंग डेस्क"), t("Say what you need to file. Hetu tells you if you can file it yourself and why.", "बताइए आपको क्या फ़ाइल करना है। हेतु बताता है कि आप इसे खुद फ़ाइल कर सकते हैं या नहीं, और क्यों।")],
        ["scan", t("Fill any form", "कोई भी फ़ॉर्म भरें"), t("Hetu reads a new form, matches each field by its name, and you confirm every match.", "हेतु नया फ़ॉर्म पढ़ता है, हर फ़ील्ड को उसके नाम से मिलाता है, और आप हर मिलान की पुष्टि करते हैं।")],
        ["user-check", t("Ready for your professional", "आपके पेशेवर के लिए तैयारी"), t("For trademarks, patents and company filings, Hetu prepares your document checklist for a licensed professional.", "ट्रेडमार्क, पेटेंट और कंपनी फ़ाइलिंग के लिए हेतु लाइसेंसधारी पेशेवर के लिए दस्तावेज़ सूची तैयार करता है।")],
        ["calendar", t("Compliance calendar", "अनुपालन कैलेंडर"), t("GST, income tax, TDS and FSSAI deadlines, added to your phone calendar with reminders.", "GST, आयकर, TDS और FSSAI की समय-सीमाएँ, याद दिलाने के साथ फ़ोन कैलेंडर में।")],
      ]],
      ["shield-check", t("Your data stays safe", "आपका डेटा सुरक्षित रहता है"), [
        ["camera", t("Documents read on your phone", "दस्तावेज़ आपके फ़ोन पर पढ़े जाते हैं"), t("Aadhaar QR, PAN card and cheque are read on your phone and never uploaded.", "आधार QR, पैन कार्ड और चेक आपके फ़ोन पर पढ़े जाते हैं और कभी अपलोड नहीं होते।")],
        ["eye", t("AI never sees your ID numbers", "AI आपके पहचान नंबर नहीं देखता"), t("Only placeholders like {{PAN}} reach the AI. Real values are typed only in the secure browser.", "AI तक केवल {{PAN}} जैसे संकेत पहुँचते हैं। असली मान केवल सुरक्षित ब्राउज़र में टाइप होते हैं।")],
        ["seal-check", t("Four-way verifier", "चार-तरफ़ा जाँचकर्ता"), t("Every value is checked four ways before you can submit. Any tampering blocks submission.", "सबमिट से पहले हर मान चार तरह से जाँचा जाता है। कोई भी छेड़छाड़ सबमिट रोक देती है।")],
        ["trash", t("Delete any time", "कभी भी मिटाएँ"), t("Personal data is deleted after you submit, with a receipt. Delete everything with one tap.", "सबमिट के बाद व्यक्तिगत डेटा रसीद के साथ मिटाया जाता है। एक टैप में सब मिटाएँ।")],
        ["lock-key", t("Saved on your phone, if you want", "चाहें तो आपके फ़ोन पर सहेजा"), t("Your business details can be kept on your phone, encrypted with your passcode. Aadhaar is never saved.", "आपके व्यवसाय का विवरण आपके फ़ोन पर, आपके पासकोड से एन्क्रिप्ट करके रखा जा सकता है। आधार कभी सहेजा नहीं जाता।")],
      ]],
      ["chat-circle-text", t("Made for everyone", "सबके लिए बना"), [
        ["clipboard-text", t("Every decision explained", "हर फ़ैसला समझाया गया"), t("See the rule, inputs, confidence and sources behind every result.", "हर नतीजे के पीछे का नियम, इनपुट, भरोसा और स्रोत देखें।")],
        ["microphone", t("Hindi, Marathi and English", "हिंदी, मराठी और अंग्रेज़ी"), t("Speak or type in your language, and listen to any screen read aloud.", "अपनी भाषा में बोलें या लिखें, और कोई भी स्क्रीन पढ़कर सुनें।")],
        ["phone", t("No app to install", "कोई ऐप इंस्टॉल नहीं"), t("Opens in your phone browser from a link. Add it to your home screen if you like.", "एक लिंक से फ़ोन के ब्राउज़र में खुलता है। चाहें तो होम स्क्रीन पर जोड़ें।")],
        ["hand-palm", t("You stay in control", "नियंत्रण आपके पास"), t("Hetu never presses submit, pays or enters an OTP. Those steps are always yours.", "हेतु कभी सबमिट नहीं दबाता, भुगतान नहीं करता और OTP नहीं डालता। ये कदम हमेशा आपके हैं।")],
      ]],
    ];
    return el("section", { class: "lp-section reveal", id: "features", "aria-labelledby": "ftTitle" },
      el("div", { class: "lp-headrow" },
        el("div", null, el("div", { class: "label" }, el("span", { class: "paren" }, t("(What)", "(क्या)")), t("Hetu can do", "हेतु कर सकता है")),
          el("h2", { id: "ftTitle" }, t("Everything Hetu does for you", "हेतु आपके लिए क्या-क्या करता है"))),
        el("p", null, t("From your first idea to filing on time every year: planning, filing, protecting your data and explaining every step.",
          "पहले विचार से लेकर हर साल समय पर फ़ाइलिंग तक: योजना, फ़ाइलिंग, आपके डेटा की सुरक्षा और हर कदम की व्याख्या।"))),
      el("div", { class: "feat-groups" }, G.map(function (g) {
        return el("div", { class: "fgroup" },
          el("h3", { class: "ib" }, icon(g[0]), g[1]),
          el("ul", null, g[2].map(function (it) {
            return el("li", null, el("span", { class: "fi-s" }, icon(it[0])), el("div", null, el("b", null, it[1]), el("p", null, it[2])));
          })));
      })));
  }

  function showTerms() {
    openModal(el("h2", null, t("Terms of use", "उपयोग की शर्तें")),
      el("p", null, t("Hetu is a guidance tool. It does not give legal or financial advice, and scheme results are simplified rules. The bank or government agency always makes the final decision.",
        "हेतु एक मार्गदर्शन उपकरण है। यह कानूनी या वित्तीय सलाह नहीं देता, और योजना के नतीजे सरल नियम हैं। अंतिम फ़ैसला हमेशा बैंक या सरकारी एजेंसी करती है।")),
      el("p", null, t("In this demo, all forms are practice copies. Nothing is filed with any government office.", "इस डेमो में सभी फ़ॉर्म अभ्यास प्रतियाँ हैं। किसी सरकारी दफ़्तर में कुछ दर्ज नहीं होता।")),
      el("p", null, t("You are responsible for checking every value before you submit. Hetu will never submit, pay or enter an OTP for you.", "सबमिट से पहले हर मान जाँचना आपकी ज़िम्मेदारी है। हेतु कभी आपके लिए सबमिट, भुगतान या OTP नहीं करेगा।")));
  }

  // Scroll reveals and the word by word tagline, both via IntersectionObserver (never a raw scroll listener).
  function observeReveals() {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const words = Array.prototype.slice.call(document.querySelectorAll(".tagline .w"));
    const blocks = Array.prototype.slice.call(document.querySelectorAll(".reveal"));
    if (reduce || !("IntersectionObserver" in window)) {
      words.concat(blocks).forEach(function (n) { n.classList.add(n.classList.contains("w") ? "on" : "in"); });
      return;
    }
    const io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
    }, { rootMargin: "0px 0px 120px 0px", threshold: 0.01 });
    blocks.forEach(function (b) { io.observe(b); });
    // Trigger line at 55% of the viewport: words light up one at a time in reading order as they cross it.
    const wio = new IntersectionObserver(function (es) {
      // Words on the same line cross the trigger together, so stagger them in reading order.
      es.filter(function (e) { return e.isIntersecting; })
        .sort(function (x, y) { return words.indexOf(x.target) - words.indexOf(y.target); })
        .forEach(function (e, k) { e.target.style.transitionDelay = (k * 90) + "ms"; e.target.classList.add("on"); wio.unobserve(e.target); });
    }, { rootMargin: "0px 0px -45% 0px", threshold: 1 });
    words.forEach(function (w) { wio.observe(w); });
  }

  function renderHome() {
    S.rerender = renderHome;
    const ta = el("textarea", { rows: 1, maxlength: 500, "aria-label": t("Describe your idea", "अपना विचार लिखें"), placeholder: t("e.g. I want to start a dairy farm", "जैसे: मुझे डेयरी फ़ार्म शुरू करना है") });
    const mic = el("button", { class: "mic", "aria-label": t("Speak", "बोलें") }, icon("mic"));
    const micLbl = el("span", { class: "lbl" }, t("Tap and speak", "दबाएँ और बोलें"));
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    let recording = false;
    async function stopGnani() {
      if (!recording) return;
      recording = false; mic.classList.remove("listening"); micLbl.textContent = t("Understanding…", "समझ रहा हूँ…");
      try {
        const blob = await window.HetuVoice.stop();
        const r = await fetch("/api/voice/stt", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "audio/wav" }, body: blob });
        const d = await r.json().catch(function () { return {}; });
        if (!r.ok || !d.text) throw new Error(errText(d.detail));
        ta.value = d.text; go();
      } catch (e) { toast(e.message && e.message !== "Something went wrong" ? e.message : t("Didn't catch that — try again", "सुनाई नहीं दिया — फिर कोशिश करें")); }
      finally { micLbl.textContent = t("Tap and speak", "दबाएँ और बोलें"); }
    }
    mic.onclick = async function () {
      try { if (!(await cloudConsent("cloud_voice"))) return; } catch (e) { toast(e.message); return; }
      if (S.voice && window.HetuVoice && window.HetuVoice.supported()) {        // Gnani: tap to start, tap again to send
        if (recording) return stopGnani();
        try {
          await window.HetuVoice.start(stopGnani);
          recording = true; mic.classList.add("listening"); micLbl.textContent = t("Listening… tap again to finish", "सुन रहा हूँ… पूरा होने पर फिर दबाएँ");
        } catch (e) { toast(t("Please allow the microphone, or type instead.", "कृपया माइक की अनुमति दें, या लिखें।")); }
        return;
      }
      if (!Rec) { toast(t("Voice not supported in this browser — please type", "इस ब्राउज़र में आवाज़ नहीं चलती — कृपया लिखें")); return; }
      const r = new Rec(); r.lang = SPEECH[S.lang] || "en-IN"; r.interimResults = false;
      mic.classList.add("listening"); micLbl.textContent = t("Listening…", "सुन रहा हूँ…");
      r.onresult = function (e) { ta.value = e.results[0][0].transcript; go(); };
      r.onend = function () { mic.classList.remove("listening"); micLbl.textContent = t("Tap and speak", "दबाएँ और बोलें"); };
      r.onerror = function () { mic.classList.remove("listening"); toast(t("Didn't catch that — try again", "सुनाई नहीं दिया — फिर कोशिश करें")); };
      r.start();
    };
    ta.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } });
    async function go() {
      if (!ta.value.trim()) { ta.focus(); return; }
      try {
        const res = await api("POST", "/api/intake", { text: ta.value.trim() });
        if (res.suggest === "profile") renderProfile(res.profile, res.profile_decision, res.redacted, res.venture);
        else renderConfirm(res.venture, res.decision, res.redacted, res.profile);
      } catch (e) { toast(e.message); }
    }
    const hero = el("section", { class: "hero" },
      el("div", { class: "eyebrow" }, t("Namaste", "नमस्ते")),
      el("h1", null, t("What business do you want to start?", "आप कौन सा व्यवसाय शुरू करना चाहते हैं?"),
        speakBtn(function () { return t("What business do you want to start? Tap the mic and speak.", "आप कौन सा व्यवसाय शुरू करना चाहते हैं? माइक दबाकर बोलिए।"); })),
      el("p", null, t("Hetu checks how ready you are, makes your plan, and fills forms for you.", "हेतु देखेगा कि आप कितने तैयार हैं, आपकी योजना बनाएगा, और फ़ॉर्म भरेगा।")),
      el("div", { class: "voice" }, mic, micLbl),
      el("div", { class: "composer" }, ta, el("button", { class: "send", id: "sendBtn", "aria-label": t("Continue", "आगे बढ़ें"), onclick: go }, icon("arrow"))),
      el("p", { class: "hint" }, icon("lock-simple"), " " + t("Only describe your idea — never say Aadhaar or bank numbers aloud.", "केवल अपना विचार बताइए — आधार या बैंक नंबर कभी बोलकर न बताएँ।")));
    const side = el("div", null,
      el("h2", { style: "margin-top:4px" }, t("Or choose directly", "या सीधे चुनें")),
      el("div", { class: "tiles" }, S.catalog.ventures.map(function (v) { return ventureTile(v, function () { chooseVenture(v.id); }); }), otherBizTile()),
      el("div", { class: "trust" },
        el("div", null, icon("lock-simple"), t("Documents stay on your phone", "दस्तावेज़ फ़ोन पर ही")),
        el("div", null, icon("lightbulb"), t("Every step explained", "हर कदम का कारण")),
        el("div", null, icon("hand-palm"), t("You press submit, not the AI", "सबमिट आप दबाएँगे, AI नहीं"))));
    add(side, el("button", { class: "big", id: "deskEntry", onclick: renderDesk }, el("span", { class: "ic" }, icon("certificate")),
      el("span", { class: "tx" }, t("Already running a business?", "पहले से व्यवसाय चला रहे हैं?"),
        el("span", { class: "sub" }, t("Open the filing desk", "फ़ाइलिंग डेस्क खोलें"))), el("span", { class: "go" }, icon("arrow-right"))));
    mount(el("div", { class: "home-grid" }, hero, side));
    $app.classList.add("wide");
  }

  function otherBizTile(draft) {
    return el("button", { class: "big", id: "otherBiz", onclick: function () { renderProfile(draft || {}, null, false, null); } }, el("span", { class: "ic" }, icon("storefront")),
      el("span", { class: "tx" }, t("Any other business", "कोई और व्यवसाय"), el("span", { class: "sub" }, t("Bookstore, stationery, pharmacy, clothing shop, handmade…", "किताबों की दुकान, स्टेशनरी, मेडिकल स्टोर, कपड़े की दुकान, हस्तशिल्प…"))),
      el("span", { class: "go" }, icon("arrow")));
  }
  function renderConfirm(vid, decision, redacted, draft) {
    S.rerender = function () { renderConfirm(vid, decision, redacted, draft); };
    const v = S.catalog.ventures.find(function (x) { return x.id === vid; });
    mount(
      redacted ? el("div", { class: "banner amb" }, icon("shield-check"), el("span", null, t("We removed personal numbers from what you said before processing it.", "आपकी बात में से निजी नंबर हटा दिए गए।"))) : null,
      v ? [el("div", { class: "eyebrow" }, t("Step 1 of 3", "चरण 1 / 3")),
        el("h1", null, t("Did you mean this?", "क्या आपका मतलब यह है?")),
        el("div", { class: "card" }, ventureTile(v, function () { chooseVenture(vid); }), why(decision))]
        : el("div", { class: "card" }, el("p", null, L(decision, "explanation_"))),
      el("h2", null, v ? t("Or pick another", "या कोई और चुनें") : t("Choose your business", "अपना व्यवसाय चुनें")),
      el("div", { class: "tiles" }, S.catalog.ventures.filter(function (x) { return x.id !== vid; }).map(function (x) {
        return ventureTile(x, function () { chooseVenture(x.id); });
      }), otherBizTile(draft))
    );
  }


  // ---- business profile: Hetu's draft from what you said; you confirm every field (rules then build the plan)
  function renderProfile(draft, decision, redacted, altVenture) {
    draft = draft || {};
    S.rerender = function () { renderProfile(draft, decision, redacted, altVenture); };
    const po = S.catalog.profile_options;
    const SECT = { retail: t("Shops selling goods", "सामान बेचने वाली दुकानें"), food: t("Food", "खाना"), service: t("Services", "सेवाएँ"),
      manufacturing: t("Making products", "सामान बनाना"), agri: t("Farm and animals", "खेती और पशु") };
    const cat = el("select", { id: "pfCat" });
    Object.keys(SECT).forEach(function (sec) {
      const g = el("optgroup", { label: SECT[sec] });
      po.categories.filter(function (c) { return c.sector === sec; }).forEach(function (c) { const o = el("option", { value: c.id }, L(c)); if (c.id === draft.category) o.selected = true; add(g, o); });
      add(cat, g);
    });
    if (!draft.category) cat.value = "general_retail";
    const pick = function (id, opts, val) { const s = el("select", { id: id }); opts.forEach(function (o) { const op = el("option", { value: o.id }, L(o)); if (o.id === val) op.selected = true; add(s, op); }); return s; };
    const channel = pick("pfCh", po.channels, draft.channel || "shop");
    const state = el("select", { id: "pfSt" }, el("option", { value: "" }, t("Not sure / skip", "पता नहीं / छोड़ें")), po.states.map(function (x) { const o = el("option", { value: x }, x); if (x === draft.state) o.selected = true; return o; }));
    const city = el("input", { type: "text", id: "pfCity", maxlength: 40, autocomplete: "address-level2", value: draft.city || "", placeholder: t("e.g. Pune", "जैसे: पुणे") });
    const staff = pick("pfStaff", po.staff, draft.staff || "0");
    const turnover = pick("pfTo", po.turnover, draft.turnover || "lt20");
    const label = el("input", { type: "text", id: "pfLabel", maxlength: 40, value: draft.label || "", placeholder: t("e.g. Bookstore", "जैसे: किताबों की दुकान") });
    const extras = el("input", { type: "checkbox", id: "pfEx" });
    const exWrap = el("label", { class: "chkline", for: "pfEx" }, extras, el("span", null, t("I will also sell taxed items such as stationery, gifts or toys", "मैं टैक्स वाला सामान भी बेचूँगा, जैसे स्टेशनरी, गिफ़्ट या खिलौने")));
    const syncEx = function () { const c = po.categories.find(function (x) { return x.id === cat.value; }); exWrap.hidden = !(c && c.exempt); if (!label.value || label.dataset.auto) { label.value = c ? c.en : ""; label.dataset.auto = "1"; } };
    cat.onchange = syncEx; label.oninput = function () { delete label.dataset.auto; };
    if (!draft.label) label.dataset.auto = "1";
    syncEx();
    async function go() {
      try {
        const oldProfile = JSON.stringify(S.businessProfile);
        const res = await api("POST", "/api/profile", { category: cat.value, channel: channel.value, state: state.value || null, city: city.value.trim() || null,
          staff: staff.value, turnover: turnover.value, extras_taxable: extras.checked && !exWrap.hidden, label: label.value.trim() || null });
        if (S.venture !== "custom" || oldProfile !== JSON.stringify(S.businessProfile)) { S.savedTools = {}; S.savedExports = {}; }
        S.venture = "custom"; S.ventureInfo = res.venture; S.questions = res.questions; S.qi = 0; S.answers = {}; S.assess = null;
        backStack.length = 0; activeView = null;
        renderQuestion();
      } catch (e) { toast(e.message); }
    }
    const f = function (id, en, hi, ctl, help) { return [el("label", { class: "f", for: id }, t(en, hi)), ctl, help ? el("p", { class: "mut" }, help) : null]; };
    const alt = altVenture ? S.catalog.ventures.find(function (x) { return x.id === altVenture; }) : null;
    mount(
      redacted ? el("div", { class: "banner amb" }, icon("shield-check"), el("span", null, t("We removed personal numbers from what you said before processing it.", "आपकी बात में से निजी नंबर हटा दिए गए।"))) : null,
      el("div", { class: "eyebrow" }, t("Step 1 of 3", "चरण 1 / 3")),
      el("h1", null, t("Tell us about your business", "अपने व्यवसाय के बारे में बताइए")),
      el("p", { class: "mut" }, t("Hetu uses these answers to decide which licences you need and to build your plan. Fix anything that is wrong.", "हेतु इन जवाबों से तय करता है कि आपको कौन से लाइसेंस चाहिए और आपकी योजना बनाता है। जो गलत हो उसे ठीक करें।")),
      decision ? el("div", { class: "card" }, el("p", null, L(decision, "explanation_")), why(decision)) : null,
      el("div", { class: "card pfgrid" },
        el("div", null, f("pfCat", "Type of business", "व्यवसाय का प्रकार", cat), exWrap),
        el("div", null, f("pfLabel", "What do you call it?", "आप इसे क्या कहेंगे?", label)),
        el("div", null, f("pfCh", "How will you sell?", "आप कैसे बेचेंगे?", channel)),
        el("div", null, f("pfSt", "State", "राज्य", state, t("Licence rules differ by state.", "लाइसेंस के नियम राज्य के अनुसार अलग हैं।"))),
        el("div", null, f("pfCity", "City or town (optional)", "शहर या कस्बा (वैकल्पिक)", city, t("Used only to find nearby suppliers and shops on the map.", "केवल मैप पर आस-पास के सप्लायर और दुकानें खोजने के लिए।"))),
        el("div", null, f("pfStaff", "Workers you will hire", "आप कितने कर्मचारी रखेंगे", staff)),
        el("div", null, f("pfTo", "Expected yearly sales", "अनुमानित सालाना बिक्री", turnover)),
        el("div", { class: "pfgo" }, el("button", { class: "primary", type: "button", onclick: go }, t("Build my plan", "मेरी योजना बनाएँ"), icon("arrow-right")))),
      alt ? [el("h2", null, t("Or did you mean", "या आपका मतलब था")), el("div", { class: "tiles" }, ventureTile(alt, function () { chooseVenture(alt.id); }))] : null);
    $app.classList.add("wide", "mid");
  }

  async function chooseVenture(vid) {
    const res = await api("POST", "/api/venture", { venture: vid });
    if (S.venture !== vid) { S.savedTools = {}; S.savedExports = {}; }
    S.venture = vid; S.ventureInfo = res.venture; S.questions = res.questions; S.qi = 0; S.answers = {}; S.assess = null;
    backStack.length = 0; activeView = null;
    renderQuestion();
  }

  function renderQuestion() {
    S.rerender = renderQuestion;
    const q = S.questions[S.qi];
    const pct = Math.round(100 * (S.qi + 1) / S.questions.length);
    // Visual cue per option position (low-literacy support): red = not yet, amber = partly, green = yes.
    const cues = q.options.length === 2 ? [["✕", 0], ["✓", 2]] : [["○", 0], ["◐", 1], ["●", 2]];
    mount(
      el("div", { class: "eyebrow" }, t("Step 2 of 3 · Question ", "चरण 2 / 3 · प्रश्न ") + (S.qi + 1) + " / " + S.questions.length),
      el("div", { class: "progress" }, el("div", { style: "transform:scaleX(" + (pct / 100) + ")" })),
      el("div", { class: "qicon" }, icon(QICON[q.id] || "question")),
      el("h1", null, L(q), speakBtn(function () { return L(q) + ". " + q.options.map(function (o) { return L(o); }).join(", "); })),
      el("div", { class: "tiles", style: "margin-top:18px" }, q.options.map(function (o, i) {
        const c = cues[Math.min(i, cues.length - 1)];
        return el("button", { class: "big" + (S.answers[q.id] === o.value ? " sel" : ""), onclick: function () { S.answers[q.id] = o.value; next(); } },
          el("span", { class: "cue c" + c[1] }, c[0]), el("span", { class: "tx" }, L(o)), S.answers[q.id] === o.value ? el("span", { class: "ok" }, "✓") : null);
      }))
    );
    async function next() {
      if (S.qi < S.questions.length - 1) { S.qi++; renderQuestion(); return; }
      S.assess = await api("POST", "/api/assess", { answers: S.answers });
      if (S.assess.venture) S.ventureInfo = S.assess.venture;
      S.tab = "road"; renderDashboard();
    }
  }

  // ------------------------------------------------------------ dashboard
  function taskCounts(tasks) {
    const c = { auto: 0, approve: 0, offline: 0 };
    tasks.forEach(function (x) { c[x.tag]++; });
    return c;
  }
  function renderDashboard() {
    S.rerender = renderDashboard;
    const a = S.assess;
    const v = S.catalog.ventures.find(function (x) { return x.id === S.venture; }) || S.ventureInfo || { en: "", hi: "" };
    const cnt = taskCounts(a.tasks.filter(function (x) { return x.status !== "notneeded"; }));
    if (S.venture === "creator" && S.tab === "pack") S.tab = "road";
    const tabs = [["road", "map-trifold", t("Roadmap", "रोडमैप")], ["pack", "package", t("Starter pack", "स्टार्टर पैक")], ["tips", "lightbulb", t("Advice", "सलाह")], ["schemes", "bank", t("Schemes", "योजनाएँ")], ["ask", "chat-circle-text", t("Ask", "पूछें")]].filter(function (tab) { return S.venture !== "creator" || tab[0] !== "pack"; });
    let body;
    if (S.tab === "road") body = roadmapView(a);
    else if (S.tab === "pack") { body = el("div"); starterView().then(function (n) { add(body, n); }); }
    else if (S.tab === "tips") body = tipsView(a);
    else if (S.tab === "schemes") body = schemesView();
    else body = askView();
    mount(el("div", { class: "dash" }, el("aside", { class: "dash-side" },
      el("section", { class: "hero" },
        el("div", { class: "eyebrow" }, L(v)),
        el("h1", null, t("Your stage: ", "आपका चरण: "), a.stage + " – " + L(a.stage_name || S.catalog.stages[a.stage]),
          speakBtn(function () { return a.decision ? L(a.decision, "explanation_") : ""; })),
        stageBar(a.stage),
        a.decision ? el("p", { style: "margin-top:12px" }, L(a.decision, "explanation_")) : null,
        a.decision && a.decision.counterfactual_en ? el("div", { class: "banner" }, icon("arrow-right"), el("span", null, L(a.decision, "counterfactual_"))) : null,
        el("div", { class: "statbar" },
          el("div", { class: "stat s-auto" }, el("b", null, String(cnt.auto)), "" + t("Hetu does", "हेतु करेगा")),
          el("div", { class: "stat s-approve" }, el("b", null, String(cnt.approve)), "" + t("Your approval", "आपकी अनुमति")),
          el("div", { class: "stat s-offline" }, el("b", null, String(cnt.offline)), "" + t("By you", "आप खुद"))),
        why(a.decision),
        el("button", { class: "secondary", style: "margin-top:12px", onclick: function () { S.qi = 0; S.questions.length ? renderQuestion() : chooseVenture(S.venture); } }, t("Update my answers", "अपने जवाब बदलें")),
        el("button", { class: "secondary", id: "newPlanBtn", style: "margin-top:12px", onclick: startNewPlan }, t("Start a new plan", "नई योजना शुरू करें")))),
      el("div", { class: "dash-main" },
        el("p", { class: "mut" }, t("Your journey is saved encrypted on this device until you delete it. Identity documents and form sessions are not saved.", "आपकी यात्रा मिटाने तक इसी डिवाइस पर एन्क्रिप्ट होकर सहेजी जाती है। पहचान दस्तावेज़ और फ़ॉर्म सत्र नहीं सहेजे जाते।")),
        el("button", { class: "secondary", onclick: function () { openModal(el("h2", null, t("Saved information", "सहेजी जानकारी")), savedInformation()); } }, t("Saved information", "सहेजी जानकारी")),
        el("div", { class: "tabs", role: "tablist" }, tabs.map(function (tb) {
          return el("button", { class: S.tab === tb[0] ? "on" : "", role: "tab", "aria-selected": String(S.tab === tb[0]), onclick: function () { S.tab = tb[0]; renderDashboard(); } }, icon(tb[1]), tb[2]);
        })),
        body)));
    $app.classList.add("wide");
  }

  function roadmapView(a) {
    S.doneTasks = S.doneTasks || {};
    const groups = [["now", "lightning", t("Do now", "अभी करें")], ["later", "calendar", t("Later", "बाद में")], ["earlier", "check-circle", t("Earlier steps (check they're done)", "पिछले कदम (जाँचें कि हो गए)")],
      ["notneeded", "seal-check", t("Not needed for you — and why", "आपके लिए ज़रूरी नहीं — और क्यों")]];
    const trackable = a.tasks.filter(function (x) { return x.status !== "notneeded"; });
    const doneCount = trackable.filter(function (x) { return !!S.doneTasks[x.id]; }).length;
    const pct = trackable.length ? Math.round((doneCount * 100) / trackable.length) : 0;
    const progressEl = trackable.length ? el("div", { class: "card road-progress" },
      el("div", { class: "rp-top" },
        el("span", null, t("Your progress", "आपकी प्रगति")),
        el("b", null, doneCount + " / " + trackable.length + " " + t("steps done", "कदम पूरे"))),
      el("div", { class: "rp-bar", role: "progressbar", "aria-valuenow": String(doneCount), "aria-valuemin": "0", "aria-valuemax": String(trackable.length) },
        el("div", { class: "rp-fill", style: "width:" + pct + "%" }))) : null;
    return [
      S.venture !== "creator" ? el("button", { class: "big spcta", type: "button", onclick: function () { S.tab = "pack"; renderDashboard(); } }, el("span", { class: "ic" }, icon("package")),
        el("span", { class: "tx" }, t("Your starter pack", "आपका स्टार्टर पैक"), el("span", { class: "sub" }, t("Money needed, shopping list with prices, and the documents your business needs", "ज़रूरी पैसा, दाम सहित ख़रीदारी सूची, और आपके व्यवसाय के दस्तावेज़"))),
        el("span", { class: "go" }, icon("arrow"))) : null,
      progressEl,
      a.task_decision ? el("div", { class: "banner" }, icon("compass"), el("span", null, L(a.task_decision, "explanation_"))) : null,
      groups.map(function (g) {
        const ts = a.tasks.filter(function (x) { return x.status === g[0]; });
        if (!ts.length) return null;
        return [el("div", { class: "section-h" }, icon(g[1]), g[2], el("span", { class: "n" }, String(ts.length))), ts.map(taskCard)];
      })
    ];
  }

  function taskCard(task) {
    S.doneTasks = S.doneTasks || {};
    const isDone = !!S.doneTasks[task.id];
    let action = null;
    if (task.form_id) {
      action = task.locked ? el("p", { class: "lock" }, icon("lock"), L(task, "lock_reason_"))
        : el("button", { class: "primary", style: "margin-bottom:0", onclick: function () { startForm(task.form_id); } }, icon("robot"), t("Let Hetu fill this form", "हेतु से फ़ॉर्म भरवाएँ"));
    } else if (task.status === "notneeded") {
      action = null;
    } else if (task.generator === "schemes") {
      action = el("button", { class: "secondary", onclick: function () { S.tab = "schemes"; renderDashboard(); } }, icon("bank"), t("Check schemes", "योजनाएँ जाँचें"));
    } else if (task.generator) {
      const g = GEN_UI[task.generator] || ["sparkle", "", "", "Do it for me", "मेरे लिए करें"];
      action = el("button", { class: "secondary", onclick: function () { runGenerator(task.generator, null, task.kit); } }, icon(g[0]), t(g[3], g[4]));
    }
    const canCheck = task.status !== "notneeded" && !task.locked;
    const doneToggle = canCheck ? el("button", {
      type: "button",
      class: "task-done-btn" + (isDone ? " on" : ""),
      "aria-pressed": String(isDone),
      onclick: function () {
        if (S.doneTasks[task.id]) delete S.doneTasks[task.id];
        else S.doneTasks[task.id] = true;
        saveJourney();
        renderDashboard();
      }
    }, icon("check-circle"), isDone ? t("Done", "हो गया") : t("Mark step as done", "कदम पूरा चिह्नित करें")) : null;
    const stIcon = isDone ? "check-circle" : { auto: "robot", approve: "user-check", offline: "map-trifold" }[task.tag];
    return el("div", { class: "card task t-" + task.tag + (isDone ? " is-done" : "") }, el("span", { class: "st", "aria-hidden": "true" }, icon(stIcon)), el("div", null,
      el("div", { class: "tt" }, L(task, "title_")),
      task.reg ? regChip(task.reg) : null, task.status === "notneeded" ? null : tagChip(task.tag),
      task.reg ? el("div", { class: "regwhy" }, el("p", null, L(task, "reg_why_")),
        task.reg_cf_en ? el("p", { class: "mut" }, el("b", null, t("What would change it: ", "क्या बदलने से बदलेगा: ")), L(task, "reg_cf_")) : null,
        el("p", { class: "law" }, t("Rule: ", "नियम: "), task.reg_rule), sourcesList(task.reg_sources)) : null,
      el("details", { class: "why" }, el("summary", null, t("Why this label?", "यह लेबल क्यों?")),
        el("p", null, L(task, "tag_reason_")), el("p", { class: "mut" }, t("Rule: ", "नियम: "), task.tag_rule), sourcesList(task.sources)),
      el("div", { class: "task-actions" }, action, doneToggle)));
  }

  function tipsView(a) {
    return a.insights.map(function (i) {
      return el("div", { class: "card" }, el("p", null, icon("lightbulb"), " ", L(i)),
        i.source ? sourcesList([i.source]) : el("p", { class: "mut" }, t("General guidance (no specific source)", "सामान्य सलाह (कोई विशेष स्रोत नहीं)")));
    });
  }

  // ------------------------------------------------------------ schemes
  function schemesView() {
    const box = el("div");
    const consentGiven = { v: false };
    const p = S.catalog.purposes.scheme_eligibility;
    function sel(name, opts, labelEn, labelHi) {
      return [el("label", { class: "f", for: "sc_" + name }, t(labelEn, labelHi)),
        el("select", { id: "sc_" + name }, el("option", { value: "" }, t("Prefer not to say", "नहीं बताना")), opts.map(function (o) { return el("option", { value: o[0] }, t(o[1], o[2] || o[1])); }))];
    }
    const consentBox = el("label", { class: "banner", style: "display:flex;gap:10px;align-items:flex-start" },
      el("input", { type: "checkbox", id: "scConsent", style: "width:28px;height:28px", onchange: function (e) { consentGiven.v = e.target.checked; } }),
      el("span", null, el("b", null, L(p, "title_")), el("br"), t("Uses: age group, gender, category, area. ", "उपयोग: आयु वर्ग, लिंग, वर्ग, क्षेत्र। "), L(p, "retention_")));
    box.appendChild(el("div", { class: "card" },
      el("h3", null, t("Check loan & subsidy schemes", "लोन और सब्सिडी योजनाएँ जाँचें")),
      el("p", { class: "mut" }, t("All questions are optional. Anything not answered is marked as unknown.", "सभी सवाल वैकल्पिक हैं। जिनका जवाब नहीं दिया, उन्हें अज्ञात दिखाया जाएगा।")),
      sel("loan_band", [["<50k", "Up to ₹50,000", "₹50,000 तक"], ["50k-5L", "₹50k – ₹5 lakh", "₹50 हज़ार – ₹5 लाख"], ["5L-10L", "₹5 – 10 lakh", "₹5 – 10 लाख"], ["10L-20L", "₹10 – 20 lakh", "₹10 – 20 लाख"], ["20L+", "Above ₹20 lakh", "₹20 लाख से अधिक"]], "How much loan do you need?", "आपको कितना लोन चाहिए?"),
      sel("age_band", [["18-25", "18–25"], ["26-35", "26–35"], ["36-45", "36–45"], ["46-60", "46–60"], ["60+", "60+"]], "Age group", "आयु वर्ग"),
      sel("gender", [["Female", "Female", "महिला"], ["Male", "Male", "पुरुष"], ["Transgender", "Transgender", "ट्रांसजेंडर"]], "Gender", "लिंग"),
      sel("social_category", [["General", "General", "सामान्य"], ["OBC", "OBC"], ["SC", "SC"], ["ST", "ST"]], "Category", "वर्ग"),
      sel("area_type", [["Rural", "Rural", "ग्रामीण"], ["Urban", "Urban", "शहरी"]], "Area", "क्षेत्र"),
      consentBox,
      el("button", { class: "primary", onclick: run }, t("Check eligibility", "पात्रता जाँचें"))));
    const out = el("div"); box.appendChild(out);
    async function run() {
      const body = {};
      ["loan_band", "age_band", "gender", "social_category", "area_type"].forEach(function (k) { const v = document.getElementById("sc_" + k).value; if (v) body[k] = v; });
      const personal = ["age_band", "gender", "social_category", "area_type"].some(function (k) { return body[k]; });
      if (personal && !consentGiven.v) { toast(t("Please tick the consent box to use personal answers", "निजी जवाबों के उपयोग के लिए सहमति पर टिक करें")); return; }
      out.textContent = ""; add(out, [0, 1].map(function () { return el("div", { class: "card", "aria-busy": "true" }, el("div", { class: "skel w60 h40" }), el("div", { class: "skel" }), el("div", { class: "skel w80" })); }));
      try {
        if (personal) await api("POST", "/api/consent", { purpose: "scheme_eligibility" });
        const r = await api("POST", "/api/schemes", body);
        out.textContent = "";
        add(out, [why(r.decision, t("How were these decided?", "ये कैसे तय हुए?")), r.schemes.map(schemeCard)]);
      } catch (e) { toast(e.message); }
    }
    return box;
  }
  function schemeCard(s) {
    const badge = { likely: ["Likely eligible", "संभवतः पात्र", "ok", "check-circle"], maybe: ["Maybe — need more info", "शायद — और जानकारी चाहिए", "warn", "question"], not_eligible: ["Not eligible now", "अभी पात्र नहीं", "bad", "x-circle"] }[s.status];
    return el("div", { class: "card" },
      el("h3", null, L(s, "name_")), el("p", { class: badge[2] }, el("b", { class: "ib" }, icon(badge[3]), t(badge[0], badge[1]))),
      el("p", null, L(s, "benefit_")),
      el("ul", null, s.criteria.map(function (c) { return el("li", { class: "crit " + c.result }, icon({ met: "check-circle", not_met: "x-circle", unknown: "question" }[c.result]), L(c)); })),
      s.counterfactual_en ? el("p", { class: "mut" }, L(s, "counterfactual_")) : null,
      el("p", { class: "mut" }, L(s, "note_")), sourcesList([s.source]));
  }

  // ------------------------------------------------------------ ask the neuro-symbolic copilot
  function askView() {
    const q = el("input", { type: "text", maxlength: 400, placeholder: t("e.g. Which breed is good for my area?", "जैसे: मेरे इलाके के लिए कौन सी नस्ल अच्छी है?") });
    const out = el("div");
    const samples = [
      t("If my rent is ₹12k instead of ₹15k and I sell notebooks too, do I need GST and what is my new break-even?",
        "अगर किराया ₹15k की जगह ₹12k हो और मैं नोटबुक भी बेचूँ, तो क्या GST लगेगा और नया ब्रेक-ईवन क्या होगा?"),
      t("Do I need FSSAI and what loan schemes fit a ₹3 lakh dairy?",
        "क्या मुझे FSSAI चाहिए और ₹3 लाख की डेयरी के लिए कौन सी लोन योजनाएँ सही हैं?"),
      t("What if I hire 12 workers and sell online?",
        "अगर मैं 12 कर्मचारी रखूँ और ऑनलाइन बेचूँ तो क्या नियम लगेंगे?"),
    ];
    function renderResult(r) {
      out.textContent = "";
      const toolBadges = (r.tools_used && r.tools_used.length) ? el("div", { style: "display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px" },
        el("span", { class: "mut" }, t("Tools run:", "चलाए गए टूल:")),
        r.tools_used.map(function (tn) { return el("span", { class: "chip tag-auto" }, tn); })) : null;
      const summaries = (r.tool_summaries && r.tool_summaries.length) ? el("ul", { class: "mut", style: "margin:8px 0;padding-left:18px" },
        r.tool_summaries.map(function (s) { return el("li", null, el("b", null, s.tool + ": "), L(s, "summary_")); })) : null;
      const clauseBox = (r.clauses && r.clauses.length) ? el("p", { class: "mut" }, el("b", null, t("Legal clauses cited:", "कानूनी प्रावधान:")), " ",
        r.clauses.map(function (c, i) { return (i ? " · " : "") + c.act + " (" + c.clause + ")"; }).join("")) : null;
      add(out, el("div", { class: "card" },
        r.grounded ? null : el("div", { class: "banner amb" }, t("Not covered by verified sources — general guidance only.", "प्रमाणित स्रोतों में नहीं — केवल सामान्य सलाह।")),
        toolBadges,
        el("p", { style: "white-space:pre-wrap" }, r.answer),
        summaries,
        clauseBox,
        speakBtn(r.answer), sourcesList(r.sources), why(r.decision)));
    }
    const saved = (S.savedTools || {})["/api/copilot"] || (S.savedTools || {})["/api/ask"];
    if (saved && saved.output) {
      q.value = (saved.input && saved.input.question) || "";
      renderResult(saved.output);
    }
    async function go() {
      if (!q.value.trim()) return;
      out.textContent = ""; add(out, el("div", { class: "card", "aria-busy": "true" }, el("div", { class: "skel w80" }), el("div", { class: "skel" }), el("div", { class: "skel w60" })));
      try {
        const r = await api("POST", "/api/copilot", { question: q.value.trim() });
        renderResult(r);
      } catch (e) { out.textContent = e.message; }
    }
    q.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
    return el("div", { class: "card" }, el("h3", null, t("Ask Hetu (What-if Copilot)", "हेतु से पूछें (नियम व गणना सहपायलट)")),
      el("p", { class: "mut" }, S.llm && S.llm.enabled
        ? t("Ask what-if questions — Hetu runs your real plan maths, GST/licence rules, schemes and statutory RAG with citations.",
            "क्या-होगा-अगर सवाल पूछें — हेतु असली योजना गणित, GST/लाइसेंस नियम, योजनाएँ और कानूनी संदर्भ चलाता है।")
        : t("Offline mode: answers come from the built-in verified tips.", "ऑफ़लाइन मोड: जवाब पहले से दी गई प्रमाणित सलाह से।")),
      el("div", { style: "display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px" }, samples.map(function (s) {
        return el("button", { class: "ghost", type: "button", style: "font-size:12px;text-align:left", onclick: function () { q.value = s; go(); } }, s);
      })),
      q, el("button", { class: "primary", onclick: go }, t("Ask", "पूछें")), out);
  }

  // ------------------------------------------------------------ generators -> working tools
  // [icon, modal title en, hi, button en, hi]
  const GEN_UI = {
    budget: ["currency-inr", "Business plan calculator", "व्यवसाय योजना कैलकुलेटर", "Open plan calculator", "योजना कैलकुलेटर खोलें"],
    niche: ["users", "Demand test", "माँग जाँच", "Score my demand test", "मेरी माँग जाँच का आकलन करें"],
    platform: ["storefront", "Where to sell", "कहाँ बेचें", "Rank the options for me", "मेरे लिए विकल्प क्रम में रखें"],
    research_kit: ["magnifying-glass", "Competitor research kit", "प्रतिस्पर्धी जाँच किट", "Prepare my research kit", "मेरी जाँच किट बनाएँ"],
    location_kit: ["map-pin", "Shop place and rent checklist", "दुकान की जगह और किराया चेकलिस्ट", "Open the checklist", "चेकलिस्ट खोलें"],
    suppliers: ["package", "Supplier enquiry and comparison", "सप्लायर पूछताछ और तुलना", "Write enquiry and compare quotes", "पूछताछ लिखें और दाम की तुलना करें"],
    kit: ["clipboard-text", "Application kit", "आवेदन किट", "Prepare my application kit", "मेरी आवेदन किट बनाएँ"],
    launch_kit: ["sparkle", "Launch kit", "शुरुआत किट", "Write my launch kit", "मेरी शुरुआत किट लिखें"],
    ledger: ["receipt", "Records book", "हिसाब की किताब", "Open my records book", "मेरा हिसाब खोलें"],
    policies: ["file-text", "Store policies", "दुकान की नीतियाँ", "Draft my store policies", "मेरी दुकान की नीतियाँ बनाएँ"],
    domain: ["magnifying-glass", "Name and website check", "नाम और वेबसाइट जाँच", "Check my name", "मेरा नाम जाँचें"],
    copyright_basics: ["lightbulb", "Copyright basics", "कॉपीराइट की मूल बातें", "Explain it to me", "मुझे समझाएँ"],
  };
  const inr = function (n) { const v = Math.round(Number(n) || 0); return (v < 0 ? "-₹" : "₹") + Math.abs(v).toLocaleString("en-IN"); };
  function numIn(v, label, attrs) { return el("input", Object.assign({ type: "number", min: 0, step: "any", inputmode: "decimal", value: v, "aria-label": label }, attrs || {})); }
  function copyBtn(getText) {
    return el("button", { class: "ghost", type: "button", onclick: function () {
      const txt = typeof getText === "function" ? getText() : getText;
      (navigator.clipboard ? navigator.clipboard.writeText(txt) : Promise.reject()).then(function () { toast(t("Copied", "कॉपी हो गया")); },
        function () { toast(t("Could not copy — select the text and copy it", "कॉपी नहीं हुआ — टेक्स्ट चुनकर कॉपी करें")); });
    } }, t("Copy", "कॉपी करें"));
  }
  function linkBtn(href, label, ic) { return el("a", { class: "secondary", href: href, target: "_blank", rel: "noopener noreferrer" }, icon(ic || "map-pin"), label); }
  function addAll(p) { for (let i = 1; i < arguments.length; i++) add(p, arguments[i]); }
  function checklist(items) { return el("ul", { class: "chk-list" }, items.map(function (x) { return el("li", null, el("label", null, el("input", { type: "checkbox" }), el("span", null, x))); })); }
  function simpleDoc(title, parts) {   // parts: [[heading, [lines]]] -> printable HTML
    let h = "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + escHtml(title) + "</title><style>" +
      "body{font:15px/1.6 system-ui,sans-serif;max-width:780px;margin:32px auto;padding:0 20px;color:#1c100b}h1{font-size:24px}h2{font-size:17px;margin-top:24px}" +
      "table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:8px;height:28px;text-align:left}li{margin:4px 0}</style></head><body><h1>" + escHtml(title) + "</h1>";
    parts.forEach(function (p) {
      h += "<h2>" + escHtml(p[0]) + "</h2>";
      if (p[2] === "table") {
        h += "<table><tr>" + p[1].map(function (c) { return "<th>" + escHtml(c) + "</th>"; }).join("") + "</tr>";
        for (let i = 0; i < 5; i++) h += "<tr>" + p[1].map(function () { return "<td></td>"; }).join("") + "</tr>";
        h += "</table>";
      } else h += "<ul>" + p[1].map(function (x) { return "<li>&#9744; " + escHtml(x) + "</li>"; }).join("") + "</ul>";
    });
    return h + "<p style=\"color:#777;font-size:12px\">Prepared by Hetu. Check details with the official office before acting.</p></body></html>";
  }

  async function runGenerator(gen, nameArg, key) {
    if ((gen === "domain" || gen === "policies") && !nameArg) {
      const inp = el("input", { type: "text", maxlength: 60, id: "bizName", autocomplete: "off" });
      const err = el("p", { class: "note bad", role: "alert" });
      const submit = function () {
        if (!inp.value.trim()) { err.textContent = t("Enter a name to continue.", "आगे बढ़ने के लिए नाम लिखें।"); inp.focus(); return; }
        closeModal(); runGenerator(gen, inp.value.trim(), key);
      };
      inp.addEventListener("keydown", function (e) { if (e.key === "Enter") submit(); });
      openModal(el("h2", null, t("Your store or business name", "आपकी दुकान या व्यवसाय का नाम")),
        el("label", { class: "f", for: "bizName" }, t("Name", "नाम")), inp, err,
        el("button", { class: "primary", onclick: submit }, t("Continue", "आगे बढ़ें")));
      setTimeout(function () { inp.focus(); }, 50);
      return;
    }
    try {
      const r = await api("POST", "/api/generate/" + gen, { name: nameArg || "", key: key || null });
      const res = r.result, g = GEN_UI[gen] || ["sparkle", "Done by Hetu", "हेतु ने किया"];
      let view;
      if (res.kind === "plan") view = planView(res);
      else if (res.kind === "demand") view = demandView(res);
      else if (res.kind === "platforms") view = platformsView(res);
      else if (res.kind === "research") view = researchView(res);
      else if (res.kind === "location") view = locationView(res);
      else if (res.kind === "suppliers") view = suppliersView(res);
      else if (res.kind === "kit") view = res.error ? el("p", null, res.error) : kitView(res);
      else if (res.kind === "launch") view = launchView();
      else if (res.kind === "ledger") view = ledgerView();
      else if (res.kind === "domain") {
        view = res.error ? el("p", null, res.error) : el("ul", null, res.results.map(function (d) {
          return el("li", null, d.domain + " — ", { taken: t("taken", "लिया जा चुका"), probably_available: t("probably available", "शायद उपलब्ध"), unknown: t("could not check", "जाँच नहीं हो सकी") }[d.status]);
        }));
      } else if (res.kind === "policies" && res.doc) view = policyView(res);
      else if (res.kind === "checklist") view = el("ol", null, res.items.map(function (i) { return el("li", null, i); }));
      if (!view) {
        view = el("div", { class: "banner amb", role: "alert" }, icon("warning"), el("span", null,
          t("The server is running an older version of Hetu. Restart it and reload this page.", "सर्वर पर हेतु का पुराना संस्करण चल रहा है। इसे फिर से शुरू करें और यह पेज रीलोड करें।")));
      }
      const title = res.kind === "kit" && res.title ? res.title : t(g[1], g[2]);
      // Interactive tools show the "Why?" of their own result; the "tool opened" record stays in the decision log only.
      const interactive = { plan: 1, demand: 1, suppliers: 1, launch: 1, ledger: 1 }[res.kind];
      openModal(el("h2", null, icon(g[0]), " ", title), view, interactive ? null : why(r.decision));
    } catch (e) { toast(e.message); }
  }

  // ---- business plan calculator (maths on the server: plan_v1)
  function planView(res) {
    const heads = res.heads.map(function (h) { return { h: h, inp: numIn(h.sample, L(h)) }; });
    const mon = res.monthly.map(function (m) { return { m: m, inp: numIn(m.sample, L(m)) }; });
    const avg = numIn(res.avg_sale, L(res, "unit_")), per = numIn(res.sales_per_day, L(res, "count_")),
      days = numIn(res.days, t("Working days a month", "महीने में काम के दिन"), { max: 31, min: 1 }),
      margin = numIn(res.margin, t("Gross margin %", "सकल मार्जिन %"), { max: 95, min: 1 });
    const own = numIn(0, t("Your own money", "आपका अपना पैसा")), loan = numIn(0, t("Loan amount", "लोन राशि")),
      rate = numIn(11, t("Interest % a year", "ब्याज % सालाना"), { max: 60 }), tenure = numIn(36, t("Loan months", "लोन के महीने"), { max: 240 });
    const out = el("div", { "aria-live": "polite" });
    let last = null;
    const row = function (label, inp) { return [el("label", { class: "f" }, label), inp]; };
    async function calc() {
      const body = { one_time: heads.map(function (x) { return Number(x.inp.value) || 0; }), monthly: {},
        avg_sale: Number(avg.value) || 0, sales_per_day: Number(per.value) || 0, days: Math.round(Number(days.value) || 0),
        margin: Number(margin.value) || 0, own_funds: Number(own.value) || 0, loan: Number(loan.value) || 0,
        rate: Number(rate.value) || 0, tenure: Math.round(Number(tenure.value) || 0) };
      mon.forEach(function (x) { body.monthly[x.m.id] = Number(x.inp.value) || 0; });
      if (!body.avg_sale || !body.days || !body.margin) { toast(t("Fill the average sale, working days and margin.", "औसत बिक्री, काम के दिन और मार्जिन भरें।")); return; }
      try {
        const r = await api("POST", "/api/tools/plan", body);
        last = { body: body, plan: r.plan };
        renderPlan(r.plan, r.decision);
      } catch (e) { toast(e.message); }
    }
    function renderPlan(p, d) {
      out.textContent = "";
      const cls = { viable: "", needs_funds: "amb", not_viable: "red" }[p.verdict];
      const stat = function (label, val) { return el("div", { class: "pstat" }, el("span", null, label), el("b", null, val)); };
      addAll(out, el("div", { class: "banner " + cls, role: "status" }, icon(p.verdict === "viable" ? "check-circle" : "warning"), el("span", null, L(p, "summary_"))),
        el("div", { class: "pstats" },
          stat(t("Money needed to start (+10% buffer)", "शुरू करने के लिए पैसा (+10% बफ़र)"), inr(p.setup)),
          stat(t("Sales a month (full)", "महीने की बिक्री (पूरी)"), inr(p.revenue)),
          stat(t("Profit a month (full)", "महीने का मुनाफ़ा (पूरा)"), inr(p.net)),
          stat(t("Break-even sales a day", "बराबरी के लिए रोज़ की बिक्री"), p.breakeven_per_day === null ? "—" : String(p.breakeven_per_day)),
          stat(t("Extra money needed", "और कितना पैसा चाहिए"), inr(p.funding_gap)),
          stat(t("Setup cost recovered by", "लागत वापस आएगी"), p.payback_month ? t("Month ", "महीना ") + p.payback_month : t("After 12 months", "12 महीने के बाद"))),
        p.mudra ? el("p", { class: "note" }, icon("bank"), " ", t("Fits MUDRA loan category: ", "MUDRA लोन श्रेणी: "), p.mudra) : null,
        el("details", { class: "pol" }, el("summary", null, t("12-month cash flow", "12 महीने का नकदी प्रवाह")),
          el("table", { class: "rep" }, el("thead", null, el("tr", null, [t("Month", "महीना"), t("Sales", "बिक्री"), t("Gross profit", "सकल लाभ"), t("Costs", "खर्च"), t("Net", "शुद्ध"), t("Cash in hand", "हाथ में नकदी")].map(function (h) { return el("th", null, h); }))),
            el("tbody", null, p.flow.map(function (f) { return el("tr", { class: f.cash < 0 ? "neg" : "" }, el("td", null, String(f.month)), el("td", null, inr(f.sales)), el("td", null, inr(f.gross)), el("td", null, inr(f.costs)), el("td", null, inr(f.net)), el("td", null, inr(f.cash))); })))),
        why(d, t("Why this result?", "यह नतीजा क्यों?")),
        el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-business-plan.html", "text/html;charset=utf-8", planHtml()); } }, icon("file-text"), t("Download my plan", "मेरी योजना डाउनलोड करें")));
    }
    function planHtml() {
      if (!last) return "";
      const p = last.plan, b = last.body;
      const tr = function (a, v) { return "<tr><td>" + escHtml(a) + "</td><td style=\"text-align:right\">" + escHtml(v) + "</td></tr>"; };
      let h = "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Business plan</title><style>body{font:15px/1.6 system-ui,sans-serif;max-width:780px;margin:32px auto;padding:0 20px}" +
        "table{border-collapse:collapse;width:100%;margin:8px 0 20px}td,th{border:1px solid #ccc;padding:6px 8px;text-align:left}.v{background:#f6e3c2;padding:12px;border-radius:8px}</style></head><body>";
      h += "<h1>" + escHtml((S.ventureInfo && S.ventureInfo.en) || "Business") + " — business plan</h1><p class=\"v\">" + escHtml(p.summary_en) + "</p>";
      h += "<h2>One-time setup costs</h2><table>" + heads.map(function (x, i) { return tr(x.h.en, inr(b.one_time[i])); }).join("") + tr("Contingency (10%)", inr(p.setup - p.setup_raw)) + tr("Total", inr(p.setup)) + "</table>";
      h += "<h2>Monthly fixed costs</h2><table>" + mon.map(function (x) { return tr(x.m.en, inr(b.monthly[x.m.id])); }).join("") + (p.emi ? tr("Loan EMI", inr(p.emi)) : "") + tr("Total", inr(p.fixed + p.emi)) + "</table>";
      h += "<h2>Sales assumptions</h2><table>" + tr(res.unit_en, inr(b.avg_sale)) + tr(res.count_en, String(b.sales_per_day)) + tr("Working days a month", String(b.days)) + tr("Gross margin", b.margin + "%") + "</table>";
      h += "<h2>Results</h2><table>" + tr("Monthly sales (full)", inr(p.revenue)) + tr("Monthly profit (full)", inr(p.net)) + tr("Break-even sales a day", String(p.breakeven_per_day)) +
        tr("Own money", inr(b.own_funds)) + tr("Loan", inr(b.loan) + (b.loan ? " @ " + b.rate + "% for " + b.tenure + " months" : "")) + tr("Extra money needed", inr(p.funding_gap)) + (p.mudra ? tr("MUDRA category", p.mudra) : "") + "</table>";
      h += "<h2>12-month cash flow</h2><table><tr><th>Month</th><th>Sales</th><th>Gross profit</th><th>Costs</th><th>Net</th><th>Cash</th></tr>" +
        p.flow.map(function (f) { return "<tr><td>" + f.month + "</td><td>" + inr(f.sales) + "</td><td>" + inr(f.gross) + "</td><td>" + inr(f.costs) + "</td><td>" + inr(f.net) + "</td><td>" + inr(f.cash) + "</td></tr>"; }).join("") + "</table>";
      return h + "<p style=\"color:#777;font-size:12px\">Method: net = sales × margin − fixed costs − EMI; sales ramp up to full over the first 6 months (40%, 55%, 70%, 80%, 90%, 100%). Prepared by Hetu from your numbers — estimates, not financial advice.</p></body></html>";
    }
    setTimeout(calc, 0);
    return [
      el("div", { class: "banner amb", role: "note" }, icon("info"), el("span", null, t("Sample numbers are filled in. Replace them with your real prices, then press Calculate.", "नमूना संख्याएँ भरी हैं। इन्हें अपने असली दामों से बदलें, फिर 'हिसाब लगाएँ' दबाएँ।"))),
      el("h3", null, t("One-time setup costs", "एक बार के शुरुआती खर्च")), heads.map(function (x) { return row(L(x.h), x.inp); }),
      el("h3", null, t("Monthly fixed costs", "हर महीने के तय खर्च")), mon.map(function (x) { return row(L(x.m), x.inp); }),
      el("h3", null, t("Sales", "बिक्री")), row(L(res, "unit_"), avg), row(L(res, "count_"), per), row(t("Working days a month", "महीने में काम के दिन"), days),
      row(t("Gross margin % (what you keep from each sale after the cost of goods)", "सकल मार्जिन % (हर बिक्री में माल की लागत के बाद जो बचता है)"), margin),
      el("h3", null, t("Money", "पैसा")), row(t("Your own money", "आपका अपना पैसा"), own), row(t("Loan amount", "लोन राशि"), loan),
      row(t("Interest % a year", "ब्याज % सालाना"), rate), row(t("Loan months", "लोन के महीने"), tenure),
      el("button", { class: "primary", type: "button", onclick: calc }, icon("currency-inr"), t("Calculate", "हिसाब लगाएँ")), out];
  }

  // ---- demand test (demand_rules_v1)
  function demandView(res) {
    const asked = numIn(20, t("People asked", "जिनसे पूछा")), interested = numIn(0, t("Said they would buy", "जिन्होंने कहा खरीदेंगे")),
      paid = numIn(0, t("Paid an advance or pre-ordered", "जिन्होंने अग्रिम दिया या प्री-ऑर्डर किया"));
    const out = el("div", { "aria-live": "polite" });
    async function score() {
      try {
        const r = await api("POST", "/api/tools/demand", { asked: Math.round(Number(asked.value) || 0), interested: Math.round(Number(interested.value) || 0), paid: Math.round(Number(paid.value) || 0) });
        const res2 = r.result, cls = { strong: "", promising: "amb", weak: "red", too_few: "amb" }[res2.verdict];
        const meter = function (label, pct, target) {
          return el("div", { class: "meter" }, el("div", { class: "mh" }, el("span", null, label), el("b", null, pct + "%")),
            el("div", { class: "mbar" }, el("div", { class: "mfill" + (pct >= target ? " ok" : ""), style: "width:" + Math.min(100, pct) + "%" }),
              el("div", { class: "mtarget", style: "left:" + target + "%", title: t("Target ", "लक्ष्य ") + target + "%" })),
            el("div", { class: "law" }, t("Target: ", "लक्ष्य: ") + target + "%"));
        };
        const next = S.lang === "en" ? res2.next_en : res2.next_hi.map(function (h, i) { return S.lang === "mr" ? ((S.MR && S.MR[res2.next_en[i]]) || h) : h; });
        out.textContent = "";
        addAll(out,
          el("div", { class: "banner " + cls, role: "status" }, icon(res2.verdict === "strong" ? "check-circle" : "warning"),
            el("span", null, el("b", null, L(res2, "title_")), el("br"), L(res2, "summary_"))),
          el("div", { class: "meters" }, meter(t("Interested", "इच्छुक"), res2.interest_pct, 40), meter(t("Paid or pre-ordered", "भुगतान या प्री-ऑर्डर"), res2.paid_pct, 10)),
          el("h3", null, t("How Hetu scored it", "हेतु ने कैसे आकलन किया")),
          el("table", { class: "rep" }, el("tbody", null, res2.checks.map(function (c) {
            return el("tr", null, el("td", { class: c.ok ? "ok" : "bad" }, icon(c.ok ? "check-circle" : "x-circle")), el("td", null, L(c)), el("td", null, el("b", null, c.value)));
          }))),
          el("h3", null, t("What to do next", "आगे क्या करें")),
          el("ol", null, next.map(function (x) { return el("li", null, x); })),
          res2.verdict === "strong" ? el("button", { class: "secondary", type: "button", onclick: function () { closeModal(); runGenerator("budget"); } }, icon("currency-inr"), t("Open plan calculator", "योजना कैलकुलेटर खोलें")) : null,
          why(r.decision, t("Why this result?", "यह नतीजा क्यों?")));
      } catch (e) { toast(e.message); }
    }
    return [el("p", null, t("Ask at least 20 people who could be your customers. Use these questions:", "कम से कम 20 ऐसे लोगों से पूछें जो आपके ग्राहक हो सकते हैं। ये सवाल पूछें:")),
      el("ol", null, res.questions.map(function (q) { return el("li", null, q); })), copyBtn(res.questions.join("\n")),
      el("h3", null, t("Your results", "आपके नतीजे")),
      el("label", { class: "f" }, t("People asked", "जिनसे पूछा")), asked,
      el("label", { class: "f" }, t("Said they would buy", "जिन्होंने कहा खरीदेंगे")), interested,
      el("label", { class: "f" }, t("Paid an advance or pre-ordered", "जिन्होंने अग्रिम दिया या प्री-ऑर्डर किया")), paid,
      el("button", { class: "primary", type: "button", onclick: score }, t("Score my results", "मेरे नतीजों का आकलन करें")), out];
  }

  // ---- where to sell (channel_rules_v1)
  function platformsView(res) {
    return res.options.map(function (o, i) {
      return el("div", { class: "card plat" }, el("h3", null, (i + 1) + ". " + o.name, o.score ? el("span", { class: "chip score" }, o.score + "/10") : null),
        o.why ? el("p", { class: "note" }, icon("lightbulb"), " ", o.why) : null,
        el("ul", { class: "pc" },
          el("li", { class: "pro" }, icon("thumbs-up"), el("span", null, el("span", { class: "sr" }, t("Pros: ", "फ़ायदे: ")), o.pros)),
          el("li", { class: "con" }, icon("thumbs-down"), el("span", null, el("span", { class: "sr" }, t("Cons: ", "नुकसान: ")), o.cons))),
        o.cost ? el("p", { class: "law" }, t("Cost: ", "लागत: "), o.cost) : null);
    });
  }

  // ---- research kit (printable)
  function researchView(res) {
    const doc = function () { return simpleDoc("Competitor research sheet", [["When you visit each competitor, note", res.visit], ["Ask possible customers", res.ask], ["Comparison table", res.table, "table"]]); };
    return [el("div", { class: "bactions" }, res.maps.map(function (m) { return linkBtn(m.url, m.label); })),
      el("h3", null, t("At each competitor, note", "हर प्रतिस्पर्धी के पास लिखें")), checklist(res.visit),
      el("h3", null, t("Ask possible customers", "संभावित ग्राहकों से पूछें")), el("ol", null, res.ask.map(function (q) { return el("li", null, q); })),
      el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-research-sheet.html", "text/html;charset=utf-8", doc()); } }, icon("file-text"), t("Download printable sheet", "छापने लायक शीट डाउनलोड करें"))];
  }

  // ---- shop place and rent agreement
  function locationView(res) {
    const sales = numIn("", t("Expected sales a month", "महीने की अनुमानित बिक्री"));
    const hint = el("p", { class: "note", "aria-live": "polite" });
    sales.oninput = function () { const s = Number(sales.value) || 0; hint.textContent = s ? t("Keep rent between ", "किराया इतने के बीच रखें: ") + inr(s * 0.1) + " – " + inr(s * 0.15) + t(" a month (10–15% of sales).", " महीना (बिक्री का 10–15%)।") : ""; };
    const doc = function () { return simpleDoc("Shop place and rent agreement checklist", [["Choosing the place", res.place], ["Before signing the agreement", res.agreement], ["Documents to collect", res.docs]]); };
    return [el("div", { class: "bactions" }, res.maps.map(function (m) { return linkBtn(m.url, m.label); })),
      el("label", { class: "f" }, t("Expected sales a month (₹) — to check rent", "महीने की अनुमानित बिक्री (₹) — किराया जाँचने के लिए")), sales, hint,
      el("h3", null, t("Choosing the place", "जगह चुनना")), checklist(res.place),
      el("h3", null, t("Before signing the agreement", "अनुबंध पर साइन करने से पहले")), checklist(res.agreement),
      el("h3", null, t("Documents to collect", "जुटाने वाले दस्तावेज़")), checklist(res.docs),
      el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-location-checklist.html", "text/html;charset=utf-8", doc()); } }, icon("file-text"), t("Download checklist", "चेकलिस्ट डाउनलोड करें"))];
  }

  // ---- suppliers: enquiry message + quote comparison (quotes_v1)
  function suppliersView(res) {
    const msg = el("textarea", { rows: 6, maxlength: 800, "aria-label": t("Enquiry message", "पूछताछ संदेश") });
    msg.value = res.message;
    const rows = [];
    const tbody = el("tbody");
    function addRow() {
      if (rows.length >= 6) return;
      const r = { name: el("input", { type: "text", maxlength: 40, "aria-label": t("Supplier", "सप्लायर"), placeholder: t("Supplier ", "सप्लायर ") + (rows.length + 1) }),
        price: numIn("", t("Price for the same order (₹)", "एक ही ऑर्डर का दाम (₹)")), credit: numIn("", t("Credit days", "उधार के दिन")),
        delivery: numIn("", t("Delivery days", "डिलीवरी के दिन")), returns: el("input", { type: "checkbox", "aria-label": t("Takes back unsold / damaged", "न बिका / खराब माल वापस लेता है") }) };
      rows.push(r);
      add(tbody, el("tr", null, el("td", null, r.name), el("td", null, r.price), el("td", null, r.credit), el("td", null, r.delivery), el("td", { class: "c" }, r.returns)));
    }
    addRow(); addRow(); addRow();
    const out = el("div", { "aria-live": "polite" });
    async function compare() {
      const quotes = rows.filter(function (r) { return r.name.value.trim() && Number(r.price.value) > 0; }).map(function (r) {
        return { name: r.name.value.trim(), price: Number(r.price.value), credit_days: Math.round(Number(r.credit.value) || 0), delivery_days: Math.round(Number(r.delivery.value) || 0), returns: r.returns.checked };
      });
      if (quotes.length < 2) { toast(t("Enter at least 2 suppliers with a price.", "कम से कम 2 सप्लायर और उनका दाम लिखें।")); return; }
      try {
        const r = await api("POST", "/api/tools/quotes", { quotes: quotes });
        out.textContent = "";
        addAll(out, el("div", { class: "banner", role: "status" }, icon("check-circle"), el("span", null, L(r.result, "summary_"))),
          el("table", { class: "rep" }, el("thead", null, el("tr", null, [t("Supplier", "सप्लायर"), t("Score", "अंक"), t("Price", "दाम"), t("Credit", "उधार"), t("Returns", "वापसी"), t("Delivery", "डिलीवरी")].map(function (h) { return el("th", null, h); }))),
            el("tbody", null, r.result.rows.map(function (q) { return el("tr", null, el("td", null, q.name), el("td", null, el("b", null, String(q.score))), el("td", null, String(q.parts.price)), el("td", null, String(q.parts.credit)), el("td", null, String(q.parts.returns)), el("td", null, String(q.parts.delivery))); }))),
          el("p", { class: "law" }, t("Points out of 50 for price, 20 for credit, 15 for returns and 15 for delivery.", "दाम के 50, उधार के 20, वापसी के 15 और डिलीवरी के 15 अंक।")), why(r.decision));
      } catch (e) { toast(e.message); }
    }
    return [el("p", null, t("Who to contact: ", "किससे संपर्क करें: "), res.who),
      el("div", { class: "bactions" }, res.maps.map(function (m) { return linkBtn(m.url, m.label); })),
      el("h3", null, t("Enquiry message", "पूछताछ संदेश")), msg,
      el("div", { class: "bactions" }, copyBtn(function () { return msg.value; }),
        el("a", { class: "secondary", href: "#", onclick: function (e) { e.preventDefault(); window.open("https://wa.me/?text=" + encodeURIComponent(msg.value), "_blank", "noopener"); } }, icon("chat-circle-text"), t("Send on WhatsApp", "व्हाट्सऐप पर भेजें"))),
      el("h3", null, t("Compare the quotes you receive", "मिले हुए दामों की तुलना करें")),
      el("p", { class: "mut" }, t("Ask every supplier to price the same list, so the prices can be compared.", "हर सप्लायर से एक ही सूची का दाम पूछें, ताकि तुलना हो सके।")),
      el("div", { class: "tablewrap" }, el("table", { class: "rep quotes" }, el("thead", null, el("tr", null, [t("Supplier", "सप्लायर"), t("Price (₹)", "दाम (₹)"), t("Credit days", "उधार के दिन"), t("Delivery days", "डिलीवरी के दिन"), t("Returns?", "वापसी?")].map(function (h) { return el("th", null, h); }))), tbody)),
      el("div", { class: "bactions" }, el("button", { class: "ghost", type: "button", onclick: addRow }, icon("plus"), t("Add supplier", "सप्लायर जोड़ें"))),
      el("button", { class: "primary", type: "button", onclick: compare }, t("Compare quotes", "दामों की तुलना करें")), out];
  }

  // ---- registration / application kit
  function kitView(res) {
    const doc = function () { return simpleDoc(res.title, [["Documents to keep ready", res.docs], ["Steps", res.steps]]); };
    return [el("p", null, el("b", null, t("Who issues it: ", "कौन देता है: ")), res.who),
      el("p", null, el("b", null, t("Usual time: ", "आमतौर पर समय: ")), res.time),
      el("h3", null, t("Documents to keep ready", "तैयार रखने वाले दस्तावेज़")), checklist(res.docs),
      el("h3", null, t("Steps", "कदम")), el("ol", null, res.steps.map(function (x) { return el("li", null, x); })),
      el("div", { class: "bactions" },
        res.search_url ? linkBtn(res.search_url, t("Find the official portal for your area", "अपने इलाके का सरकारी पोर्टल खोजें"), "magnifying-glass") : null,
        res.source ? linkBtn(res.source.url, res.source.title, "certificate") : null,
        el("button", { class: "ghost", type: "button", onclick: function () { downloadFile("hetu-" + (res.key || "kit") + "-checklist.html", "text/html;charset=utf-8", doc()); } }, icon("file-text"), t("Download checklist", "चेकलिस्ट डाउनलोड करें"))),
      el("p", { class: "mut" }, icon("shield-check"), " ", t("Use only official .gov.in websites. Hetu never pays fees or submits for you.", "केवल सरकारी .gov.in वेबसाइट इस्तेमाल करें। हेतु कभी आपके लिए शुल्क नहीं भरता या सबमिट नहीं करता।"))];
  }

  // ---- launch kit (AI writes copy from redacted inputs; template fallback)
  function launchView() {
    const store = el("input", { type: "text", maxlength: 60, id: "lkStore", autocomplete: "off" });
    const hl = el("textarea", { rows: 2, maxlength: 200, id: "lkHl", placeholder: t("e.g. new and second-hand books, kids corner, school books", "जैसे: नई और पुरानी किताबें, बच्चों का कोना, स्कूल की किताबें") });
    const out = el("div", { "aria-live": "polite" });
    const LABELS = [["google_description", "Google Business Profile description", "Google बिज़नेस प्रोफ़ाइल विवरण"], ["whatsapp_greeting", "WhatsApp greeting message", "व्हाट्सऐप स्वागत संदेश"],
      ["whatsapp_away", "WhatsApp away message", "व्हाट्सऐप दूर होने का संदेश"], ["catalogue_intro", "WhatsApp catalogue intro", "व्हाट्सऐप कैटलॉग परिचय"],
      ["instagram_bio", "Instagram bio", "इंस्टाग्राम बायो"], ["flyer_headline", "Flyer headline", "पर्चे का शीर्षक"], ["flyer_body", "Flyer text", "पर्चे का टेक्स्ट"]];
    async function write(btn) {
      btn.disabled = true; btn.textContent = t("Writing…", "लिख रहा है…");
      try {
        const r = await api("POST", "/api/tools/launch", { store: store.value.trim(), highlights: hl.value.trim() });
        const c = r.result.copy;
        out.textContent = "";
        const all = LABELS.map(function (l) { return l[1] + ":\n" + c[l[0]]; }).join("\n\n") + "\n\nLaunch ideas:\n" + c.launch_ideas.map(function (x, i) { return (i + 1) + ". " + x; }).join("\n");
        addAll(out, el("div", { class: "banner amb", role: "note" }, icon("info"), el("span", null, r.result.ai ? t("Written by AI from your inputs. Check every line is true before posting.", "आपकी जानकारी से AI ने लिखा। पोस्ट करने से पहले हर पंक्ति सही है जाँचें।") : t("Template text (AI unavailable). Edit it to sound like you.", "टेम्पलेट टेक्स्ट (AI उपलब्ध नहीं)। इसे अपने अंदाज़ में बदलें।"))),
          LABELS.map(function (l) { return el("div", { class: "copyblk" }, el("div", { class: "cbh" }, el("b", null, t(l[1], l[2])), copyBtn(c[l[0]])), el("p", null, c[l[0]])); }),
          el("h3", null, t("5 low-cost launch ideas", "शुरुआत के 5 कम ख़र्च वाले तरीके")), el("ol", null, c.launch_ideas.map(function (x) { return el("li", null, x); })),
          el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-launch-kit.txt", "text/plain;charset=utf-8", all); } }, icon("file-text"), t("Download all", "सब डाउनलोड करें")),
          why(r.decision));
      } catch (e) { toast(e.message); }
      btn.disabled = false; btn.textContent = t("Write it again", "फिर से लिखें");
    }
    const btn = el("button", { class: "primary", type: "button", onclick: function () { write(btn); } }, icon("sparkle"), t("Write my launch kit", "मेरी शुरुआत किट लिखें"));
    return [el("label", { class: "f", for: "lkStore" }, t("Shop name", "दुकान का नाम")), store,
      el("label", { class: "f", for: "lkHl" }, t("What makes you special (optional)", "आपकी ख़ासियत (वैकल्पिक)")), hl,
      el("p", { class: "mut" }, icon("lock-simple"), " ", t("Don't type phone numbers or addresses — Hetu leaves [placeholders] for them.", "फ़ोन नंबर या पता न लिखें — हेतु उनके लिए [खाली जगह] छोड़ता है।")), btn, out];
  }

  // ---- records book: encrypted on this device (AES-GCM, non-extractable key in IndexedDB); nothing is sent to the server
  const LEDGER_KEY = "hetu_ledger_v1";
  function idbOpen() { return new Promise(function (res, rej) { const r = indexedDB.open("hetu", 1); r.onupgradeneeded = function () { r.result.createObjectStore("keys"); }; r.onsuccess = function () { res(r.result); }; r.onerror = function () { rej(r.error); }; }); }
  function idbReq(db, mode, fn) { return new Promise(function (res, rej) { const q = fn(db.transaction("keys", mode).objectStore("keys")); q.onsuccess = function () { res(q.result); }; q.onerror = function () { rej(q.error); }; }); }
  async function ledgerKey() {
    return deviceKey("ledger");
  }
  const deviceKeys = {};
  async function deviceKey(name) {
    if (deviceKeys[name]) return deviceKeys[name];
    deviceKeys[name] = (async function () {
    const db = await idbOpen();
    let k = await idbReq(db, "readonly", function (s) { return s.get(name); });
    if (!k) { k = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]); await idbReq(db, "readwrite", function (s) { return s.put(k, name); }); }
    db.close();
    return k;
    })();
    return deviceKeys[name];
  }
  function b64big(u8) { let s = ""; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, Array.from(u8.subarray(i, i + 0x8000))); return btoa(s); }
  async function ledgerLoad() {
    const raw = JSON.parse(localStorage.getItem(LEDGER_KEY) || "null");
    if (!raw) return [];
    const ivb = Uint8Array.from(atob(raw.iv), function (c) { return c.charCodeAt(0); }), ctb = Uint8Array.from(atob(raw.ct), function (c) { return c.charCodeAt(0); });
    const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: ivb }, await ledgerKey(), ctb);
    return JSON.parse(new TextDecoder().decode(pt));
  }
  async function ledgerSave(rows) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, await ledgerKey(), new TextEncoder().encode(JSON.stringify(rows)));
    localStorage.setItem(LEDGER_KEY, JSON.stringify({ v: 1, iv: b64big(iv), ct: b64big(new Uint8Array(ct)) }));
  }
  function ledgerExists() { return !!localStorage.getItem(LEDGER_KEY); }
  async function ledgerForget() {
    localStorage.removeItem(LEDGER_KEY);
    delete deviceKeys.ledger;
    try { const db = await idbOpen(); await idbReq(db, "readwrite", function (s) { return s.delete("ledger"); }); } catch (e) { /* nothing stored */ }
  }
  function ledgerView() {
    const today = new Date().toISOString().slice(0, 10);
    const TYPES = [["sale", t("Sale", "बिक्री")], ["expense", t("Expense (rent, salary, bills)", "खर्च (किराया, वेतन, बिल)")], ["stock", t("Stock purchase", "माल की खरीद")]];
    const date = el("input", { type: "date", value: today, max: today, "aria-label": t("Date", "तारीख") });
    const type = el("select", { "aria-label": t("Type", "प्रकार") }, TYPES.map(function (x) { return el("option", { value: x[0] }, x[1]); }));
    const amt = numIn("", t("Amount (₹)", "राशि (₹)"));
    const note = el("input", { type: "text", maxlength: 40, placeholder: t("Short note, e.g. 3 novels, electricity bill", "छोटा नोट, जैसे: 3 उपन्यास, बिजली का बिल"), "aria-label": t("Note", "नोट") });
    const box = el("div", { "aria-live": "polite" });
    let rows = [];
    function sum(list, ty) { return list.filter(function (r) { return r.ty === ty; }).reduce(function (a, r) { return a + r.a; }, 0); }
    function render() {
      box.textContent = "";
      const month = today.slice(0, 7);
      const td = rows.filter(function (r) { return r.d === today; }), mo = rows.filter(function (r) { return r.d.slice(0, 7) === month; });
      const card = function (label, list) {
        const s = sum(list, "sale"), e = sum(list, "expense"), st = sum(list, "stock");
        return el("div", { class: "card lsum" }, el("h3", null, label),
          el("div", { class: "pstats" }, el("div", { class: "pstat" }, el("span", null, t("Sales", "बिक्री")), el("b", null, inr(s))),
            el("div", { class: "pstat" }, el("span", null, t("Expenses", "खर्च")), el("b", null, inr(e))),
            el("div", { class: "pstat" }, el("span", null, t("Stock bought", "खरीदा माल")), el("b", null, inr(st))),
            el("div", { class: "pstat" }, el("span", null, t("Cash profit", "नकद मुनाफ़ा")), el("b", { class: s - e - st < 0 ? "bad" : "ok" }, inr(s - e - st)))));
      };
      addAll(box, card(t("Today", "आज"), td), card(t("This month", "इस महीने"), mo));
      const recent = rows.slice().sort(function (a, b) { return a.d < b.d ? 1 : -1; }).slice(0, 15);
      add(box, recent.length ? el("table", { class: "rep" }, el("tbody", null, recent.map(function (r) {
        return el("tr", null, el("td", null, r.d), el("td", null, { sale: t("Sale", "बिक्री"), expense: t("Expense", "खर्च"), stock: t("Stock", "माल") }[r.ty]), el("td", null, r.n || ""),
          el("td", { class: r.ty === "sale" ? "ok" : "" }, inr(r.a)),
          el("td", null, el("button", { class: "ghost", type: "button", "aria-label": t("Delete entry", "प्रविष्टि मिटाएँ"), onclick: async function () { rows.splice(rows.indexOf(r), 1); await ledgerSave(rows); render(); } }, icon("trash"))));
      }))) : el("p", { class: "mut" }, t("No entries yet. Add your first sale or expense above.", "अभी कोई प्रविष्टि नहीं। ऊपर पहली बिक्री या खर्च जोड़ें।")));
      if (rows.length) add(box, el("div", { class: "bactions" },
        el("button", { class: "secondary", type: "button", onclick: function () {
          const cell = function (v) { let x = String(v); if (/^[=+@-]/.test(x)) x = "'" + x; return '"' + x.replace(/"/g, '""') + '"'; };
          const csv = "\ufeff" + [t("Date", "तारीख"), t("Type", "प्रकार"), t("Amount (₹)", "राशि (₹)"), t("Note", "नोट")].map(cell).join(",") + "\n" + rows.map(function (r) {
            const type = { sale: t("Sale", "बिक्री"), expense: t("Expense", "खर्च"), stock: t("Stock", "माल") }[r.ty] || r.ty;
            return [r.d, type, r.a, r.n || ""].map(cell).join(",");
          }).join("\n");
          downloadFile("hetu-records.csv", "text/csv;charset=utf-8", csv);
        } }, icon("file-text"), t("Download as spreadsheet (CSV)", "स्प्रेडशीट (CSV) में डाउनलोड करें")),
        el("button", { class: "ghost", type: "button", onclick: async function () { if (!window.confirm(t("Delete all records from this phone?", "इस फ़ोन से सारा हिसाब मिटाएँ?"))) return; rows = []; await ledgerForget(); render(); } }, icon("trash"), t("Delete all records", "सारा हिसाब मिटाएँ"))));
    }
    async function addEntry() {
      const a = Number(amt.value);
      if (!(a > 0) || !date.value) { toast(t("Enter an amount.", "राशि लिखें।")); amt.focus(); return; }
      rows.push({ d: date.value, ty: type.value, a: Math.round(a * 100) / 100, n: note.value.trim().slice(0, 40) });
      try { await ledgerSave(rows); } catch (e) { toast(t("Could not save on this phone.", "इस फ़ोन पर सहेजा नहीं जा सका।")); return; }
      amt.value = ""; note.value = ""; amt.focus(); render();
    }
    amt.addEventListener("keydown", function (e) { if (e.key === "Enter") addEntry(); });
    ledgerLoad().then(function (r) { rows = r; render(); }, function () { rows = []; render(); toast(t("Old records could not be opened on this browser.", "पुराना हिसाब इस ब्राउज़र पर नहीं खुला।")); });
    return [el("p", { class: "mut" }, icon("lock-simple"), " ", t("Saved encrypted on this phone only — never sent to Hetu. Don't write customer names or phone numbers.", "केवल इसी फ़ोन पर एन्क्रिप्ट करके सहेजा जाता है — हेतु को कभी नहीं भेजा जाता। ग्राहकों के नाम या फ़ोन नंबर न लिखें।")),
      el("div", { class: "lform" }, date, type, amt, note), el("button", { class: "primary", type: "button", onclick: addEntry }, icon("plus"), t("Add entry", "प्रविष्टि जोड़ें")), box];
  }

  // ------------------------------------------------------------ starter pack: reality lens, starter kit, menu, catalogue, rate card, terms
  function docShell(title, body) {
    return "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + escHtml(title) + "</title><style>" +
      "body{font:15px/1.55 system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1c100b}h1{font-size:26px;margin-bottom:4px}" +
      "h2{font-size:18px;margin-top:28px;border-bottom:1px solid #d9c9b8;padding-bottom:4px}table{border-collapse:collapse;width:100%;margin:8px 0}" +
      "td,th{border:1px solid #d9c9b8;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f3eadf}.r{text-align:right}" +
      ".big{display:flex;gap:12px;flex-wrap:wrap}.big div{flex:1;min-width:150px;background:#f6efe6;border-radius:10px;padding:10px 14px}" +
      ".big b{display:block;font-size:20px}.mut{color:#7a5a46;font-size:12px}@media print{a{color:inherit;text-decoration:none}}</style></head><body>" +
      body + "<p class=\"mut\">Prepared by Hetu. Costs are estimates for a small town/city — confirm with real quotes.</p></body></html>";
  }

  async function starterView() {
    const box = el("div", { "aria-busy": "true" }, el("div", { class: "card" }, el("div", { class: "skel w80" }), el("div", { class: "skel" })));
    let ov;
    try { ov = await api("GET", "/api/starter"); } catch (e) { box.textContent = e.message; return box; }
    box.removeAttribute("aria-busy"); box.textContent = "";
    if (!ov.tools.kit) {
      add(box, el("div", { class: "card" }, el("p", null, t("A starter pack is not available for this kind of work yet.", "इस तरह के काम के लिए अभी स्टार्टर पैक उपलब्ध नहीं है।"))));
      return box;
    }
    const lensBox = el("div");
    add(box, lensBox);
    renderLens(lensBox);
    const card = function (ic, title, desc, label, fn) {
      return el("div", { class: "card spk" }, el("h3", { class: "ib" }, icon(ic), title), el("p", { class: "mut" }, desc),
        el("button", { class: "secondary", type: "button", onclick: fn }, icon(ic), label));
    };
    add(box, el("div", { class: "spgrid" },
      card("package", t("Starter kit", "स्टार्टर किट"), t("Everything to buy before opening, with cost ranges and where to buy each item.", "खोलने से पहले ख़रीदने की हर चीज़, लागत और कहाँ से ख़रीदें सहित।"), t("Open starter kit", "स्टार्टर किट खोलें"), openKit),
      ov.tools.menu ? card("bowl-food", t("Menu builder", "मेन्यू बनाएँ"), t("A full multi-page menu: the dishes every menu of your cuisine has, plus house specials; prices from ingredient cost.", "पूरा कई पेज का मेन्यू: आपकी शैली के हर मेन्यू वाले व्यंजन, साथ में हाउस स्पेशल; दाम सामग्री की लागत से।"), t("Build my menu", "मेरा मेन्यू बनाएँ"), function () { openMenu(ov); }) : null,
      ov.tools.catalogue ? card("list", t("Opening catalogue", "शुरुआती किताब सूची"), t("How many titles and copies your stock budget buys, by section, with titles to ask for.", "आपके बजट में कितने शीर्षक और प्रतियाँ आएँगी, विभाग अनुसार, उदाहरण शीर्षकों सहित।"), t("Plan my catalogue", "मेरी सूची बनाएँ"), openCatalogue) : null,
      ov.tools.rates ? card("receipt", t("Rate card", "रेट कार्ड"), t("Your services, time taken and prices, ready to print.", "आपकी सेवाएँ, लगने वाला समय और दाम, छापने के लिए तैयार।"), t("Make my rate card", "मेरा रेट कार्ड बनाएँ"), openRates) : null,
      ov.tools.terms ? card("file-text", t("Shop terms and conditions", "दुकान के नियम और शर्तें"), t("Exchange, refund, billing and complaint terms for your counter, based on consumer law.", "काउंटर के लिए बदली, रिफ़ंड, बिल और शिकायत की शर्तें, उपभोक्ता कानून के आधार पर।"), t("Draft my shop terms", "मेरी दुकान की शर्तें बनाएँ"), openTerms) : null,
      ov.tools.policies ? card("shield-check", t("Online store policies", "ऑनलाइन दुकान की नीतियाँ"), t("Returns, refunds, privacy and grievance officer for your online store.", "ऑनलाइन दुकान के लिए वापसी, रिफ़ंड, गोपनीयता और शिकायत अधिकारी।"), t("Draft my store policies", "मेरी दुकान की नीतियाँ बनाएँ"), function () { runGenerator("policies"); }) : null));
    return box;
  }

  // ---- reality lens
  async function renderLens(boxEl) {
    let r;
    try { r = await api("POST", "/api/starter/lens"); } catch (e) { boxEl.textContent = e.message; return; }
    const L2 = r.result, m = L2.money, w = L2.time.weeks;
    const STATUS = { required: t("Required", "ज़रूरी"), check: t("Check with your local office", "स्थानीय कार्यालय से पूछें"), recommended: t("Recommended", "सुझाया गया"), optional: t("Optional", "वैकल्पिक"), not_needed: t("Not needed", "ज़रूरी नहीं") };
    const phases = [["validate", t("Test demand", "माँग जाँचें")], ["plan_and_money", t("Plan and arrange money", "योजना और पैसा")],
      ["place_and_fitout", t("Place and fit-out", "जगह और साज-सज्जा")], ["licences", t("Licences (in parallel)", "लाइसेंस (साथ-साथ)")], ["stock_and_launch", t("Stock and launch", "माल और शुरुआत")]];
    const maxW = Math.max.apply(null, phases.map(function (p) { return w[p[0]]; }));
    function lensHtml() {
      return docShell(L2.label + " — reality lens", "<h1>" + escHtml(L2.label) + " — reality lens</h1><p>" + escHtml(r.decision.explanation_en) + "</p>" +
        "<div class=\"big\"><div>Money needed<b>" + inr(m.need_low) + " – " + inr(m.need_high) + "</b><span class=\"mut\">setup + 4 months' cushion</span></div>" +
        "<div>Monthly fixed costs<b>" + inr(m.monthly_fixed) + "</b></div><div>Break-even<b>" + m.breakeven_customers_per_day + " customers/day</b><span class=\"mut\">at " + inr(m.avg_bill) + " average bill, " + m.margin_pct + "% margin</span></div>" +
        "<div>Time to open<b>~" + L2.time.total_weeks + " weeks</b></div></div>" +
        "<h2>Setup cost by area</h2><table><tr><th>Area</th><th class=\"r\">Low</th><th class=\"r\">High</th></tr>" +
        L2.sections.map(function (s) { return "<tr><td>" + escHtml(s.en) + "</td><td class=\"r\">" + inr(s.low) + "</td><td class=\"r\">" + inr(s.high) + "</td></tr>"; }).join("") + "</table>" +
        "<h2>Licences</h2><table>" + L2.licences.map(function (x) { return "<tr><td>" + escHtml(x.en) + "</td><td>" + escHtml(x.status.replace("_", " ")) + "</td><td>" + escHtml(x.why) + "</td></tr>"; }).join("") + "</table>" +
        "<h2>Real risks and what to do</h2><table><tr><th>Risk</th><th>Why it matters</th><th>What to do</th></tr>" +
        L2.risks.map(function (x) { return "<tr><td>" + escHtml(x.title) + "</td><td>" + escHtml(x.why) + "</td><td>" + escHtml(x.do) + "</td></tr>"; }).join("") + "</table>" +
        "<h2>A normal day</h2><p>" + escHtml(L2.daily) + "</p>");
    }
    boxEl.textContent = "";
    add(boxEl, el("div", { class: "card lens" },
      el("div", { class: "eyebrow" }, t("Reality lens", "हकीकत का आईना")),
      el("h2", null, L2.label),
      el("p", null, L(r.decision, "explanation_")),
      el("div", { class: "pstats" },
        el("div", { class: "pstat" }, el("span", null, t("Money needed (incl. 4-month cushion)", "ज़रूरी पैसा (4 महीने की बचत सहित)")), el("b", null, inr(m.need_low) + " – " + inr(m.need_high))),
        el("div", { class: "pstat" }, el("span", null, t("Monthly fixed costs", "हर महीने के तय खर्च")), el("b", null, inr(m.monthly_fixed))),
        el("div", { class: "pstat" }, el("span", null, t("Customers a day to break even", "बराबरी के लिए रोज़ के ग्राहक")), el("b", null, String(m.breakeven_customers_per_day))),
        el("div", { class: "pstat" }, el("span", null, t("Time to open", "खुलने में समय")), el("b", null, "~" + L2.time.total_weeks + t(" weeks", " हफ़्ते")))),
      r.result.from_plan ? null : el("p", { class: "law" }, t("Based on typical costs. Use the plan calculator with your real rent and prices to sharpen this.", "सामान्य लागत पर आधारित। इसे सटीक बनाने के लिए अपने असली किराए और दामों के साथ योजना कैलकुलेटर इस्तेमाल करें।")),
      el("h3", null, t("Timeline", "समय-रेखा")),
      el("div", { class: "tl" }, phases.map(function (p) {
        return el("div", { class: "tlr" }, el("span", null, p[1]), el("div", { class: "tlb" }, el("div", { style: "width:" + Math.max(6, 100 * w[p[0]] / maxW) + "%" })), el("b", null, w[p[0]] + t(" wk", " ह.")));
      })),
      el("h3", null, t("Licences for you", "आपके लिए लाइसेंस")),
      el("ul", { class: "pc" }, L2.licences.map(function (x) { return el("li", null, regChip(x.status), el("span", null, x.en)); })),
      el("h3", null, t("Real risks and what to do", "असली जोखिम और क्या करें")),
      el("div", null, L2.risks.map(function (x) { return el("div", { class: "risk" }, el("b", null, x.title), el("p", null, x.why), el("p", { class: "note" }, icon("lightbulb"), " ", x.do)); })),
      el("h3", null, t("A normal day", "एक आम दिन")), el("p", null, L2.daily),
      el("div", { class: "bactions" },
        el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-reality-lens.html", "text/html;charset=utf-8", lensHtml()); } }, icon("file-text"), t("Download report", "रिपोर्ट डाउनलोड करें")),
        el("button", { class: "ghost", type: "button", onclick: function () { runGenerator("budget"); } }, icon("currency-inr"), t("Refine with plan calculator", "योजना कैलकुलेटर से सटीक करें"))),
      why(r.decision, t("Why these numbers?", "ये आँकड़े क्यों?"))));
  }

  // ---- starter kit: editable priced shopping list with supplier links
  async function openKit() {
    let r;
    try { r = await api("POST", "/api/starter/kit", { ai: false }); } catch (e) { toast(e.message); return; }
    const res = r.result, rows = [];
    const totalEl = el("div", { class: "pstats" });
    const body = el("div");
    function recalc() {
      let lo = 0, hi = 0, mine = 0;
      rows.forEach(function (x) {
        if (!x.on.checked) return;
        const q = Number(x.qty.value) || 0;
        lo += q * x.it.low; hi += q * x.it.high; mine += q * (Number(x.price.value) || 0);
        x.line.textContent = inr(q * (Number(x.price.value) || 0));
      });
      totalEl.textContent = "";
      addAll(totalEl, el("div", { class: "pstat" }, el("span", null, t("Estimate range", "अनुमानित दायरा")), el("b", null, inr(lo) + " – " + inr(hi))),
        el("div", { class: "pstat" }, el("span", null, t("Your total (your prices)", "आपका कुल (आपके दाम)")), el("b", null, inr(mine))),
        el("div", { class: "pstat" }, el("span", null, t("Items selected", "चुनी चीज़ें")), el("b", null, String(rows.filter(function (x) { return x.on.checked; }).length))));
    }
    function addItems(items) {
      const bySec = {};
      items.forEach(function (it) { (bySec[it.section] = bySec[it.section] || []).push(it); });
      Object.keys(bySec).forEach(function (sec) {
        add(body, el("h3", null, L(res.sections[sec] || { en: sec, hi: sec })));
        bySec[sec].forEach(function (it) {
          const x = { it: it, on: el("input", { type: "checkbox", "aria-label": t("Include", "शामिल करें") }),
            qty: numIn(it.qty, t("Quantity", "मात्रा"), { min: 0 }), price: numIn(Math.round((it.low + it.high) / 2), t("Your price per unit (₹)", "आपका प्रति इकाई दाम (₹)")), line: el("b") };
          x.on.checked = !!it.must;
          [x.on, x.qty, x.price].forEach(function (i) { i.addEventListener("input", recalc); i.addEventListener("change", recalc); });
          rows.push(x);
          add(body, el("div", { class: "kitrow" + (it.must ? "" : " opt") },
            el("label", { class: "kn" }, x.on, el("span", null, it.name, it.must ? null : el("span", { class: "chip" }, t("Optional", "वैकल्पिक")),
              it.source !== "Hetu estimate" ? el("span", { class: "chip ai" }, t("AI suggestion", "AI सुझाव")) : null)),
            el("div", { class: "kq" }, x.qty, el("span", { class: "law" }, it.unit)),
            el("div", { class: "kp" }, x.price, el("span", { class: "law" }, inr(it.low) + " – " + inr(it.high))),
            el("div", { class: "kt" }, x.line),
            el("div", { class: "kw" }, it.where ? el("span", { class: "law" }, it.where) : null,
              (it.links || []).map(function (l) { return el("a", { href: l.url, target: "_blank", rel: "noopener noreferrer", class: "klink" }, l.site); }))));
        });
      });
      recalc();
    }
    addItems(res.items);
    function listHtml() {
      const sel = rows.filter(function (x) { return x.on.checked; });
      let tot = 0;
      const tr = sel.map(function (x) {
        const q = Number(x.qty.value) || 0, p = Number(x.price.value) || 0; tot += q * p;
        return "<tr><td>" + escHtml(x.it.name) + "</td><td class=\"r\">" + q + " " + escHtml(x.it.unit) + "</td><td class=\"r\">" + inr(p) + "</td><td class=\"r\">" + inr(q * p) +
          "</td><td>" + escHtml(x.it.where || "") + (x.it.links || []).map(function (l) { return " <a href=\"" + escHtml(l.url) + "\">" + escHtml(l.site) + "</a>"; }).join("") + "</td><td>&#9744;</td></tr>";
      }).join("");
      return docShell("Starter kit shopping list", "<h1>Starter kit — shopping list</h1><table><tr><th>Item</th><th class=\"r\">Qty</th><th class=\"r\">Price</th><th class=\"r\">Total</th><th>Where to buy</th><th>Bought</th></tr>" +
        tr + "<tr><th colspan=\"3\">Total</th><th class=\"r\">" + inr(tot) + "</th><th colspan=\"2\"></th></tr></table>");
    }
    const aiBtn = el("button", { class: "ghost", type: "button", onclick: async function () {
      aiBtn.disabled = true; aiBtn.textContent = t("Thinking…", "सोच रहा है…");
      try {
        const a = await api("POST", "/api/starter/kit", { ai: true });
        const known = {}; rows.forEach(function (x) { known[x.it.name.toLowerCase()] = 1; });
        const fresh = (a.result.ai_items || []).filter(function (x) { return !known[x.name.toLowerCase()]; });
        if (fresh.length) addItems(fresh); else toast(t("No extra items suggested.", "कोई और चीज़ नहीं सुझाई गई।"));
        aiBtn.remove();
      } catch (e) { toast(e.message); aiBtn.disabled = false; aiBtn.textContent = t("Ask AI what else I need", "AI से पूछें और क्या चाहिए"); }
    } }, icon("sparkle"), t("Ask AI what else I need", "AI से पूछें और क्या चाहिए"));
    openModal(el("h2", null, icon("package"), " ", t("Starter kit", "स्टार्टर किट")),
      el("div", { class: "banner amb", role: "note" }, icon("info"), el("span", null, t("Prices are Hetu's estimates for a small town or city. Put in the quotes you get — the totals update.", "दाम छोटे शहर के लिए हेतु के अनुमान हैं। मिले हुए कोटेशन डालें — कुल अपने-आप बदलेगा।"))),
      totalEl, body,
      el("div", { class: "bactions" }, aiBtn,
        el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-starter-kit.html", "text/html;charset=utf-8", listHtml()); } }, icon("file-text"), t("Download shopping list", "ख़रीदारी सूची डाउनलोड करें"))),
      why(r.decision, t("Why these items and costs?", "ये चीज़ें और लागत क्यों?")));
  }

  // ---- menu builder: cuisine staples (what most menus of that cuisine carry) + AI house specials; price = cost ÷ food-cost %
  function openMenu(ov) {
    ov = ov || { cuisines: [], suggested_cuisines: [] };
    const picked = {};
    (ov.suggested_cuisines || []).forEach(function (c) { picked[c] = true; });
    const chips = el("div", { class: "cuischips" }, (ov.cuisines || []).map(function (c) {
      const cb = el("input", { type: "checkbox", value: c.id });
      cb.checked = !!picked[c.id];
      cb.onchange = function () {
        const on = chips.querySelectorAll("input:checked");
        if (on.length > 4) { cb.checked = false; toast(t("Pick up to 4 cuisines.", "अधिकतम 4 व्यंजन-शैलियाँ चुनें।")); }
      };
      return el("label", { class: "cchip" }, cb, el("span", null, L(c)));
    }));
    const spec = el("input", { type: "text", id: "mnSpec", maxlength: 60, placeholder: t("e.g. Kolhapuri thali, Puneri misal, homemade sweets (optional)", "जैसे: कोल्हापुरी थाली, पुणेरी मिसळ, घर की मिठाई (वैकल्पिक)") });
    const name = el("input", { type: "text", id: "mnName", maxlength: 60, placeholder: t("Shop name for the menu card", "मेन्यू कार्ड पर दुकान का नाम") });
    const tag = el("input", { type: "text", id: "mnTag", maxlength: 80, placeholder: t("Tagline, e.g. Fresh. Homemade. Every day.", "टैगलाइन, जैसे: ताज़ा. घर जैसा. रोज़.") });
    const vegOnly = el("input", { type: "checkbox", id: "mnVeg" });
    const out = el("div", { "aria-live": "polite" });
    async function build(btn) {
      const cs = Array.from(chips.querySelectorAll("input:checked")).map(function (i) { return i.value; });
      if (!cs.length) { toast(t("Pick at least one cuisine.", "कम से कम एक व्यंजन-शैली चुनें।")); return; }
      btn.disabled = true; btn.textContent = t("Building the menu…", "मेन्यू बन रहा है…");
      try {
        const r = await api("POST", "/api/starter/menu", { cuisines: cs, speciality: spec.value.trim() || null, veg_only: vegOnly.checked });
        renderMenu(r.result, r.decision);
      } catch (e) { toast(e.message); }
      btn.disabled = false; btn.textContent = t("Build the menu again", "फिर से मेन्यू बनाएँ");
    }
    function renderMenu(m, d) {
      const pct = numIn(m.food_cost_pct, t("Target food cost %", "लक्ष्य खाद्य लागत %"), { min: 15, max: 60 });
      const rows = [];
      const price = function (cost) { const p = Number(pct.value) || 35; return cost > 0 ? Math.ceil(cost / (p / 100) / 5) * 5 : 0; };
      const count = el("b");
      const recount = function () { count.textContent = String(rows.filter(function (r) { return r.on.checked; }).length); };
      const list = el("div");
      m.sections.forEach(function (sec) {
        const box = el("details", { class: "msec", open: true }, el("summary", null, sec.name, el("span", { class: "law" }, " · " + sec.dishes.length)));
        sec.dishes.forEach(function (dsh) {
          const x = { d: dsh, sec: sec.name, on: el("input", { type: "checkbox", "aria-label": t("Include", "शामिल करें") }),
            name: el("input", { type: "text", value: dsh.name, maxlength: 60, "aria-label": t("Dish", "व्यंजन") }),
            desc: el("textarea", { rows: 2, maxlength: 160, "aria-label": t("Description", "विवरण") }), cost: numIn(dsh.cost, t("Ingredient cost per plate (₹)", "प्रति प्लेट सामग्री लागत (₹)")), p: el("b") };
          x.on.checked = true; x.desc.value = dsh.desc;
          const upd = function () { x.p.textContent = inr(price(Number(x.cost.value) || 0)); };
          x.cost.addEventListener("input", upd); x.on.addEventListener("change", function () { row.classList.toggle("off", !x.on.checked); recount(); }); upd();
          rows.push({ on: x.on, x: x, upd: upd });
          const row = el("div", { class: "dish" }, el("label", { class: "dk" }, x.on, el("span", { class: "vd " + (dsh.veg ? "veg" : "nonveg"), title: dsh.veg ? "Veg" : "Non-veg" })),
            el("div", { class: "dm" }, x.name, x.desc, el("span", { class: "chip " + (dsh.kind === "special" ? "ai" : "staple") }, dsh.kind === "special" ? t("AI house special", "AI हाउस स्पेशल") : t("Staple", "आम व्यंजन"))),
            el("div", { class: "dc" }, el("span", { class: "law" }, t("Cost", "लागत")), x.cost), el("div", { class: "dp" }, el("span", { class: "law" }, t("Price", "दाम")), x.p));
          add(box, row);
        });
        add(list, box);
      });
      recount();
      pct.addEventListener("input", function () { rows.forEach(function (r) { r.upd(); }); });

      function cardHtml() {
        const shop = name.value.trim() || "Our Menu", tagline = tag.value.trim();
        const secs = [];
        rows.forEach(function (r) {
          if (!r.on.checked) return;
          let s = secs[secs.length - 1];
          if (!s || s.name !== r.x.sec) { s = { name: r.x.sec, items: [] }; secs.push(s); }
          s.items.push(r.x);
        });
        // Pages: fill each page up to ~40 dish lines (2 columns); a section heading counts as 2 lines and never sits alone at a page bottom.
        const pages = []; let cur = [], used = 0; const CAP = 40;   // two balanced columns of ~20 dish lines
        secs.forEach(function (s) {
          let i = 0;
          while (i < s.items.length) {
            if (used + 2 + Math.min(2, s.items.length - i) > CAP && cur.length) { pages.push(cur); cur = []; used = 0; }
            const take = Math.max(1, Math.min(s.items.length - i, CAP - used - 2));
            cur.push({ name: s.name + (i ? " (contd.)" : ""), items: s.items.slice(i, i + take) });
            used += 2 + take; i += take;
          }
        });
        if (cur.length) pages.push(cur);
        const total = pages.length + 1;
        const dishHtml = function (x) {
          return "<div class=\"dsh\"><div><b>" + (x.d.veg ? "<span class=\"v\">&#9679;</span> " : "<span class=\"nv\">&#9650;</span> ") + escHtml(x.name.value) +
            "</b><span class=\"ds\">" + escHtml(x.desc.value) + "</span></div><b class=\"pr\">" + inr(price(Number(x.cost.value) || 0)) + "</b></div>";
        };
        const foot = function (n) { return "<div class=\"ft\"><span>&#9679; Veg &nbsp; &#9650; Non-veg &nbsp;·&nbsp; Prices include taxes &nbsp;·&nbsp; No service charge &nbsp;·&nbsp; FSSAI No. [your number]</span><span>" + escHtml(shop) + " · " + n + " / " + total + "</span></div>"; };
        const css = "@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;background:#e9e1d6;font:13px/1.45 system-ui,sans-serif;color:#2a1a12}" +
          ".pg{width:210mm;height:297mm;margin:10mm auto;background:#fffaf2;padding:16mm 15mm 14mm;position:relative;page-break-after:always;break-after:page;overflow:hidden;border:1px solid #d9c9b8}" +
          ".cv{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;background:#2a1a12;color:#fbe9d0}" +
          ".cv .fr{position:absolute;inset:10mm;border:1.5px solid #c98b4a;border-radius:4px}.cv h1{font:700 46px/1.1 Georgia,serif;margin:0 0 10px;letter-spacing:.02em}" +
          ".cv p{font:italic 18px Georgia,serif;color:#e8b97f;margin:0}.cv .cu{margin-top:28px;font-size:12px;letter-spacing:.25em;text-transform:uppercase;color:#d9b48a}" +
          ".cols{column-count:2;column-gap:12mm;max-height:250mm;column-fill:balance}" +
          "h2{font:700 19px Georgia,serif;color:#8a3d12;margin:0 0 6px;padding-bottom:4px;border-bottom:1.5px solid #c98b4a;break-after:avoid;break-inside:avoid}" +
          ".sc{break-inside:avoid-column;margin-bottom:14px}.dsh{display:flex;justify-content:space-between;gap:10px;margin:7px 0;break-inside:avoid}" +
          ".dsh b{font-size:13.5px}.ds{display:block;color:#7a5a46;font-size:11.5px;margin-top:1px}.pr{white-space:nowrap}.v{color:#2f6b3b}.nv{color:#a5341f}" +
          ".ft{position:absolute;left:15mm;right:15mm;bottom:8mm;display:flex;justify-content:space-between;font-size:10px;color:#7a5a46;border-top:1px solid #e2d3c2;padding-top:4px}" +
          "@media print{body{background:none}.pg{margin:0;border:0}}";
        let h = "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + escHtml(shop) + " — Menu</title><style>" + css + "</style></head><body>";
        h += "<section class=\"pg cv\"><div class=\"fr\"></div><h1>" + escHtml(shop) + "</h1>" + (tagline ? "<p>" + escHtml(tagline) + "</p>" : "<p>Menu</p>") +
          "<div class=\"cu\">" + escHtml(m.cuisines.map(function (c) { const f = (ov.cuisines || []).find(function (x) { return x.id === c; }); return f ? f.en : c; }).join(" · ")) + "</div></section>";
        pages.forEach(function (pg, i) {
          h += "<section class=\"pg\"><div class=\"cols\">" + pg.map(function (s) { return "<div class=\"sc\"><h2>" + escHtml(s.name) + "</h2>" + s.items.map(dishHtml).join("") + "</div>"; }).join("") + "</div>" + foot(i + 2) + "</section>";
        });
        return h + "</body></html>";
      }
      out.textContent = "";
      addAll(out, el("div", { class: "banner amb", role: "note" }, icon("info"), el("span", null,
          t("Staples are the dishes most menus of this cuisine carry. ", "आम व्यंजन वे हैं जो इस शैली के ज़्यादातर मेन्यू में होते हैं। ") +
          (m.ai ? t("House specials and their costs were written by AI — check them. ", "हाउस स्पेशल और उनकी लागत AI ने लिखी — जाँचें। ") : "") +
          t("Untick what you won't make; put in your real ingredient costs.", "जो नहीं बनाएँगे उसे हटाएँ; सामग्री की असली लागत डालें।"))),
        el("div", { class: "bactions" },
          el("button", { class: "primary inline", type: "button", onclick: function () { downloadFile("hetu-menu-card.html", "text/html;charset=utf-8", cardHtml()); } }, icon("file-text"), t("Download menu card (multi-page)", "मेन्यू कार्ड डाउनलोड करें (कई पेज)"))),
        el("p", { class: "law" }, t("Open the file and print it, or save it as PDF — each page is A4.", "फ़ाइल खोलकर प्रिंट करें या PDF के रूप में सेव करें — हर पेज A4 है।")),
        el("div", { class: "mtop" },
          el("div", null, el("label", { class: "f" }, t("Target food cost % (ingredients as a share of the price)", "लक्ष्य खाद्य लागत % (दाम में सामग्री का हिस्सा)")), pct),
          el("div", { class: "pstat" }, el("span", null, t("Dishes on the menu", "मेन्यू में व्यंजन")), count)),
        list,
        why(d, t("How was this menu made?", "यह मेन्यू कैसे बना?")));
    }
    const btn = el("button", { class: "primary", type: "button", onclick: function () { build(btn); } }, icon("bowl-food"), t("Build my menu", "मेरा मेन्यू बनाएँ"));
    openModal(el("h2", null, icon("bowl-food"), " ", t("Menu builder", "मेन्यू बनाएँ")),
      el("label", { class: "f" }, t("Cuisines (pick up to 4)", "व्यंजन-शैलियाँ (अधिकतम 4)")), chips,
      el("label", { class: "f", for: "mnSpec" }, t("Your speciality", "आपकी ख़ासियत")), spec,
      el("div", { class: "pfgrid2" },
        el("div", null, el("label", { class: "f", for: "mnName" }, t("Shop name", "दुकान का नाम")), name),
        el("div", null, el("label", { class: "f", for: "mnTag" }, t("Tagline (optional)", "टैगलाइन (वैकल्पिक)")), tag)),
      el("label", { class: "chkline", for: "mnVeg" }, vegOnly, el("span", null, t("Pure vegetarian menu", "पूरी तरह शाकाहारी मेन्यू"))),
      btn, out);
  }

  // ---- bookstore catalogue planner
  function openCatalogue() {
    const budget = numIn(200000, t("Book stock budget (₹)", "किताबों के माल का बजट (₹)"), { min: 10000 });
    const disc = numIn(30, t("Trade discount from distributors (%)", "वितरकों से मिलने वाली छूट (%)"), { max: 60 });
    const out = el("div", { "aria-live": "polite" });
    async function plan() {
      try {
        const r = await api("POST", "/api/starter/catalogue", { budget: Number(budget.value) || 0, discount: Number(disc.value) || 0 });
        const c = r.result;
        out.textContent = "";
        function sheet() {
          return docShell("Opening book order sheet", "<h1>Opening book order sheet</h1><p>Budget " + inr(c.budget) + " at " + c.discount_pct + "% trade discount → about " + c.copies + " books (" + c.titles + " titles), " + inr(c.mrp_value) + " at printed price. Shelves needed: about " + c.shelves_needed + ".</p>" +
            c.rows.map(function (x) {
              return "<h2>" + escHtml(x.name) + " — " + x.titles + " titles × " + x.copies_per_title + " copies (" + inr(x.budget) + ")</h2><p class=\"mut\">Ask for: " + escHtml(x.examples.join("; ")) + "</p>" +
                "<table><tr><th>Title / ISBN</th><th>Publisher</th><th class=\"r\">MRP</th><th class=\"r\">Copies</th><th>Ordered</th></tr>" + Array(6).join("<tr><td></td><td></td><td></td><td></td><td>&#9744;</td></tr>") + "</table>";
            }).join(""));
        }
        addAll(out, el("div", { class: "pstats" },
            el("div", { class: "pstat" }, el("span", null, t("Books", "किताबें")), el("b", null, c.copies.toLocaleString("en-IN"))),
            el("div", { class: "pstat" }, el("span", null, t("Titles", "शीर्षक")), el("b", null, String(c.titles))),
            el("div", { class: "pstat" }, el("span", null, t("Value at printed price", "छपी कीमत पर मूल्य")), el("b", null, inr(c.mrp_value))),
            el("div", { class: "pstat" }, el("span", null, t("Shelves needed (6 ft)", "ज़रूरी शेल्फ़ (6 फ़ुट)")), el("b", null, String(c.shelves_needed)))),
          el("table", { class: "rep" }, el("thead", null, el("tr", null, [t("Section", "विभाग"), t("Budget", "बजट"), t("Titles", "शीर्षक"), t("Copies each", "प्रति शीर्षक प्रतियाँ")].map(function (h) { return el("th", null, h); }))),
            el("tbody", null, c.rows.map(function (x) {
              return [el("tr", null, el("td", null, el("b", null, x.name)), el("td", null, inr(x.budget) + " (" + x.share + "%)"), el("td", null, String(x.titles)), el("td", null, String(x.copies_per_title))),
                el("tr", { class: "ex" }, el("td", { colspan: 4 }, el("span", { class: "law" }, t("Ask your distributor for: ", "वितरक से माँगें: ") + x.examples.join(" · "))))];
            }))),
          el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-book-order-sheet.html", "text/html;charset=utf-8", sheet()); } }, icon("file-text"), t("Download order sheet", "ऑर्डर शीट डाउनलोड करें")),
          why(r.decision, t("How was this worked out?", "यह कैसे निकाला गया?")));
      } catch (e) { toast(e.message); }
    }
    setTimeout(plan, 0);
    openModal(el("h2", null, icon("list"), " ", t("Opening catalogue", "शुरुआती किताब सूची")),
      el("label", { class: "f" }, t("Book stock budget (₹)", "किताबों के माल का बजट (₹)")), budget,
      el("label", { class: "f" }, t("Trade discount from distributors (%)", "वितरकों से मिलने वाली छूट (%)")), disc,
      el("button", { class: "primary", type: "button", onclick: plan }, t("Plan my catalogue", "मेरी सूची बनाएँ")), out);
  }

  // ---- rate card (services)
  async function openRates() {
    let r;
    try { r = await api("POST", "/api/starter/rates"); } catch (e) { toast(e.message); return; }
    const name = el("input", { type: "text", maxlength: 60, placeholder: t("Shop name for the rate card", "रेट कार्ड पर दुकान का नाम") });
    const rows = r.result.rows.map(function (x) { return { x: x, svc: el("input", { type: "text", value: x.service, maxlength: 60, "aria-label": t("Service", "सेवा") }), price: numIn(x.price, t("Your price (₹)", "आपका दाम (₹)")) }; });
    function cardHtml() {
      return docShell("Rate card", "<div style=\"text-align:center\"><h1 style=\"font-family:Georgia,serif\">" + escHtml(name.value.trim() || "Rate card") + "</h1></div><table><tr><th>Service</th><th class=\"r\">Price</th></tr>" +
        rows.map(function (o) { return "<tr><td>" + escHtml(o.svc.value) + (o.x.minutes ? " <span class=\"mut\">(~" + o.x.minutes + " min)</span>" : "") + "</td><td class=\"r\">" + inr(o.price.value) + "</td></tr>"; }).join("") +
        "</table><p class=\"mut\" style=\"text-align:center\">Prices include taxes. Please ask for a bill.</p>");
    }
    openModal(el("h2", null, icon("receipt"), " ", t("Rate card", "रेट कार्ड")), name,
      el("table", { class: "rep" }, el("thead", null, el("tr", null, [t("Service", "सेवा"), t("Usual range", "आम दायरा"), t("Your price", "आपका दाम")].map(function (h) { return el("th", null, h); }))),
        el("tbody", null, rows.map(function (o) { return el("tr", null, el("td", null, o.svc, o.x.minutes ? el("span", { class: "law" }, "~" + o.x.minutes + t(" min", " मिनट")) : null), el("td", null, inr(o.x.low) + " – " + inr(o.x.high)), el("td", null, o.price)); }))),
      el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-rate-card.html", "text/html;charset=utf-8", cardHtml()); } }, icon("file-text"), t("Download rate card", "रेट कार्ड डाउनलोड करें")),
      why(r.decision, t("Where do these prices come from?", "ये दाम कहाँ से आए?")));
  }

  // ---- shop terms and conditions (same document viewer/downloads as the online store policies)
  function openTerms() {
    const inp = el("input", { type: "text", maxlength: 60, id: "stName", autocomplete: "off" });
    const go = async function () {
      try {
        const r = await api("POST", "/api/starter/terms", { store: inp.value.trim() || null });
        closeModal();
        openModal(el("h2", null, icon("file-text"), " ", t("Shop terms and conditions", "दुकान के नियम और शर्तें")), policyView(r.result), why(r.decision));
      } catch (e) { toast(e.message); }
    };
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
    openModal(el("h2", null, t("Your shop name", "आपकी दुकान का नाम")), el("label", { class: "f", for: "stName" }, t("Name", "नाम")), inp,
      el("button", { class: "primary", onclick: go }, t("Continue", "आगे बढ़ें")));
    setTimeout(function () { inp.focus(); }, 50);
  }

  // ------------------------------------------------------------ store policy document (download)
  function escHtml(x) { return String(x).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function markPh(x) { return escHtml(x).replace(/\[[^\]]+\]/g, function (m) { return "<mark>" + m + "</mark>"; }); }
  function policyHtml(d) {
    const css = "body{font:16px/1.6 Georgia,serif;max-width:760px;margin:40px auto;padding:0 20px;color:#1c100b}" +
      "h1{font-size:28px}h2{font-size:20px;margin-top:32px}.law{font:12px/1.4 sans-serif;color:#7a5a46;margin:-8px 0 8px}" +
      ".disc{background:#f6e3c2;padding:12px 16px;border-radius:8px;font:14px/1.5 sans-serif}mark{background:#fff1a8}" +
      "table{border-collapse:collapse;width:100%;font:14px/1.4 sans-serif}th,td{border:1px solid #d9c9b8;padding:8px;text-align:left;vertical-align:top}" +
      "@media print{.disc{border:1px solid #999}}";
    let h = "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + escHtml(d.title) + "</title><style>" + css + "</style></head><body>";
    h += "<h1>" + markPh(d.title) + "</h1><p class=\"disc\">" + escHtml(d.disclaimer) + "</p>";
    d.sections.forEach(function (sec) {
      h += "<h2>" + escHtml(sec.heading) + "</h2>" + (sec.law ? "<p class=\"law\">Legal basis: " + escHtml(sec.law) + "</p>" : "");
      sec.paras.forEach(function (p) { h += "<p>" + markPh(p) + "</p>"; });
    });
    h += "<h2>Appendix A — Legal requirements checklist (for the seller, do not publish)</h2><table><tr><th>Requirement</th><th>Law</th><th>Where covered</th><th>Done?</th></tr>";
    d.checklist.forEach(function (c) { h += "<tr><td>" + escHtml(c.requirement) + "</td><td>" + escHtml(c.law) + "</td><td>" + escHtml(c.where) + "</td><td>&#9744;</td></tr>"; });
    h += "</table><h2>Appendix B — Sources</h2><ul>";
    d.sources.forEach(function (x) { h += "<li>" + escHtml(x.title) + " — " + escHtml(x.url) + "</li>"; });
    return h + "</ul></body></html>";
  }
  function policyText(d) {
    const out = [d.title, "", "NOTE: " + d.disclaimer, ""];
    d.sections.forEach(function (sec) { out.push(sec.heading.toUpperCase()); if (sec.law) out.push("(Legal basis: " + sec.law + ")"); sec.paras.forEach(function (p) { out.push(p); }); out.push(""); });
    out.push("APPENDIX A — LEGAL REQUIREMENTS CHECKLIST (for the seller, do not publish)");
    d.checklist.forEach(function (c) { out.push("[ ] " + c.requirement + " — " + c.law + " — " + c.where); });
    out.push("", "APPENDIX B — SOURCES");
    d.sources.forEach(function (x) { out.push("- " + x.title + " — " + x.url); });
    return out.join("\n");
  }
  function rememberTranslations(value) {
    if (!value || typeof value !== "object") return;
    S.exportTerms = S.exportTerms || {};
    Object.keys(value).forEach(function (key) {
      if (key === "en" || key.endsWith("_en")) {
        const prefix = key.slice(0, -2), en = value[key];
        if (typeof en === "string") S.exportTerms[en] = { hi: value[prefix + "hi"], mr: value[prefix + "mr"] || (S.MR && S.MR[en]) };
      }
      rememberTranslations(value[key]);
    });
  }
  function exportWord(text) {
    let key = text.trim();
    const original = key;
    for (const lang of ["hi", "mr"]) {
      const words = (S.exportLocales || {})[lang] || {};
      const match = Object.keys(words).find(function (word) { return words[word] === key; });
      if (match) { key = match; break; }
    }
    if (S.lang === "en") return key !== original ? text.replace(original, key) : null;
    const term = (S.exportTerms || {})[key] || {};
    const translated = term[S.lang] || ((S.exportLocales || {})[S.lang] || {})[key] || (S.lang === "mr" && S.MR && S.MR[key]);
    return translated ? text.replace(original, translated) : null;
  }
  // ---- journey report: readable headings and tables (shared by the "Saved information" panel and the download)
  const REPORT_SKIP = /^(id|category|kind|basis|icon|from_plan|mid|source|label|agent|decision|decision_id|timestamp|fingerprint|rule_or_method|inputs_used|confidence|detail|user_can_override|tag_rule|reg_rule)$|(^|_)(hi|mr)$/;
  // Friendly names for known fields (same wording as the app's own screens); anything else is humanised.
  function reportLabel(key, parent) {
    const k = String(key).replace(/_en$/, "");
    if (k === "en" || k === "name" || k === "title") return t("Item", "आइटम");
    if (/weeks/.test(parent || "")) {
      const phase = { validate: t("Test demand", "माँग जाँचें"), plan_and_money: t("Plan and arrange money", "योजना और पैसा"), place_and_fitout: t("Place and fit-out", "जगह और साज-सज्जा"),
        licences: t("Licences (in parallel)", "लाइसेंस (साथ-साथ)"), stock_and_launch: t("Stock and launch", "माल और शुरुआत") }[k];
      if (phase) return phase;
    }
    const known = { need: t("Money needed (incl. 4-month cushion)", "ज़रूरी पैसा (4 महीने की बचत सहित)"), setup: t("Setup cost", "शुरुआती लागत"),
      must: t("Must-have", "ज़रूरी"), reserve: t("4-month cushion", "4 महीने की बचत"), monthly_fixed: t("Monthly fixed costs", "हर महीने के तय खर्च"),
      breakeven_customers_per_day: t("Customers a day to break even", "बराबरी के लिए रोज़ के ग्राहक"), avg_bill: t("Average bill", "औसत बिल"),
      margin_pct: t("Margin", "मार्जिन"), total_weeks: t("Time to open", "खुलने में समय"), weeks: t("Timeline", "समय-रेखा"), daily: t("A normal day", "एक आम दिन"),
      risks: t("Real risks and what to do", "असली जोखिम और क्या करें"), sections: t("Setup cost by area", "हिस्से के हिसाब से लागत"), section: t("Section", "विभाग"),
      qty: t("Quantity", "मात्रा"), where: t("Where to buy", "कहाँ से ख़रीदें"), why: t("Why?", "क्यों?"), do: t("What to do", "क्या करें"), price: t("Price", "दाम") };
    if (known[k]) return known[k];
    const s = k.replace(/_/g, " ").replace(/\bpct\b/, "%").replace(/\bavg\b/, "average");
    const label = s.charAt(0).toUpperCase() + s.slice(1);
    return exportWord(label) || label;
  }
  function isLocalized(v) { return !!v && typeof v === "object" && !Array.isArray(v) && "en" in v && Object.keys(v).every(function (k) { return /^(en|hi|mr)$/.test(k); }); }
  function isNameLookup(v) { return !!v && typeof v === "object" && !Array.isArray(v) && Object.keys(v).length > 0 && Object.keys(v).every(function (k) { return isLocalized(v[k]); }); }
  function isEmpty(v) { return v == null || v === "" || (Array.isArray(v) && !v.length); }
  // A display value for a simple field, or null when the value needs its own table/section.
  // `names` maps internal ids (e.g. "fitout") to their localized names found next to the data.
  function reportValue(key, v, parent, names) {
    if (isEmpty(v)) return "—";
    if (typeof v === "boolean") return v ? "✓" : "—";
    if (typeof v === "number") {
      if (/(pct|percent|margin)/.test(key)) return v + "%";
      if (/weeks?/.test(key) || /weeks/.test(parent || "")) return v + t(" weeks", " हफ़्ते");
      if (/(^|_)(low|high|cost|price|need|must|setup|fixed|reserve|budget|amount|bill|sale|sample|rent|one_time|revenue|profit|investment)(_|$)/.test(key)) return inr(v);
      return v.toLocaleString("en-IN");
    }
    if (typeof v === "string") {
      if (/^https?:\/\//.test(v)) return el("a", { href: v, target: "_blank", rel: "noopener noreferrer" }, v.replace(/^https?:\/\/(www\.)?/, "").split("/")[0]);
      if (names && names[v]) return L(names[v]);
      if (key === "status") {
        const st = { required: t("Required", "ज़रूरी"), check: t("Check with your local office", "स्थानीय कार्यालय से पूछें"), recommended: t("Recommended", "सुझाया गया"), optional: t("Optional", "वैकल्पिक"), not_needed: t("Not needed", "ज़रूरी नहीं") }[v];
        if (st) return st;
      }
      return v;
    }
    if (Array.isArray(v)) {
      if (v.every(function (x) { return x && typeof x === "object" && x.url; })) return v.map(function (x, i) { return [i ? ", " : "", el("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, x.site || x.title || x.url)]; });
      if (v.every(function (x) { return typeof x !== "object"; })) return v.join(", ");
    }
    if (isLocalized(v)) return L(v);
    return null;
  }
  // Display fields of one object: "x_en" collapses to "x"; "x_low"/"x_high" (or "low"/"high") merge into one range.
  function reportFields(o, parent) {
    const out = [], used = {};
    Object.keys(o).filter(function (k) { return !REPORT_SKIP.test(k); }).forEach(function (k) {
      if (used[k]) return;
      const m = /^(.*?)_?low$/.exec(k), hiKey = m && (m[1] ? m[1] + "_high" : "high");
      if (m && hiKey in o && typeof o[k] === "number") {
        used[hiKey] = true;
        out.push({ key: m[1] || "cost", label: m[1] ? reportLabel(m[1], parent) : t("Cost", "लागत"), get: function (x) { return inr(x[k]) + " – " + inr(x[hiKey]); } });
      } else {
        const base = k.replace(/_en$/, "");
        out.push({ key: k, label: reportLabel(k, parent), get: function (x) { return /_en$/.test(k) ? L(x, base + "_") : (k === "en" ? L(x) : x[k]); } });
      }
    });
    return out;
  }
  function reportData(v, parent, depth, names) {
    depth = depth || 0;
    if (v == null || depth > 4) return null;
    if (typeof v !== "object" || isLocalized(v)) return el("p", null, reportValue(parent || "", v, parent, names));
    if (Array.isArray(v)) {
      if (!v.length) return null;
      if (v.every(function (x) { return x && typeof x === "object" && !Array.isArray(x) && !isLocalized(x); })) {
        const cols = reportFields(v[0], parent).filter(function (c) { return v.every(function (x) { return reportValue(c.key, c.get(x), parent, names) !== null; }); });
        return el("table", { class: "rep" }, el("tr", null, cols.map(function (c) { return el("th", null, c.label); })),
          v.map(function (x) { return el("tr", null, cols.map(function (c) { return el("td", null, reportValue(c.key, c.get(x), parent, names)); })); }));
      }
      return el("ul", null, v.map(function (x) { const s = reportValue(parent || "", x, parent, names); return el("li", null, s !== null ? s : reportData(x, parent, depth + 1, names)); }));
    }
    // A lookup of names only (e.g. section id -> name) is not shown itself; it is used to name ids elsewhere.
    if (isNameLookup(v)) return null;
    names = Object.assign({}, names);
    Object.keys(v).forEach(function (k) { if (isNameLookup(v[k])) Object.assign(names, v[k]); });
    const flat = [], nested = [];
    reportFields(v, parent).forEach(function (c) {
      const raw = c.get(v);
      if (isEmpty(raw)) return;
      const shown = reportValue(c.key, raw, parent, names);
      if (shown !== null) flat.push(el("tr", null, el("th", null, c.label), el("td", null, shown)));
      else { const sub = reportData(raw, c.key, depth + 1, names); if (sub) nested.push(el("h4", null, c.label), sub); }
    });
    return [flat.length ? el("table", { class: "rep kv" }, flat) : null, nested];
  }
  function toolTitle(path) {
    const k = path.split("/").pop();
    const names = { lens: t("Reality lens", "हकीकत का आईना"), kit: t("Starter kit", "स्टार्टर किट"), menu: t("Menu builder", "मेन्यू बनाएँ"),
      catalogue: t("Opening catalogue", "शुरुआती किताब सूची"), rates: t("Rate card", "रेट कार्ड"), terms: t("Shop terms and conditions", "दुकान के नियम और शर्तें"),
      policies: t("Online store policies", "ऑनलाइन दुकान की नीतियाँ"), demand: t("Demand test", "माँग जाँच"), launch: t("Launch kit", "शुरुआत किट"),
      ask: t("Ask", "पूछें"), plan: t("Business plan", "व्यवसाय योजना"), budget: t("Business plan", "व्यवसाय योजना"), quotes: t("Supplier quotes", "सप्लायर के कोटेशन") };
    return names[k] || reportLabel(k);
  }
  function savedInformation(forExport) {
    const result = el("div", { class: "journey" });
    const a = S.assess, d = (a && a.decision) || {};
    const why = function (dec) {
      return dec ? [L(dec, "explanation_") ? el("p", null, L(dec, "explanation_")) : null,
        dec.counterfactual_en ? el("p", null, el("b", null, t("What would change it: ", "क्या बदलने से बदलेगा: ")), L(dec, "counterfactual_")) : null,
        sourcesList(dec.sources)] : null;
    };
    const answers = (S.questions || []).filter(function (q) { return S.answers && S.answers[q.id] != null; }).map(function (q) {
      const opt = (q.options || []).find(function (o) { return o.value === S.answers[q.id]; });
      return el("tr", null, el("th", null, L(q)), el("td", null, opt ? L(opt) : String(S.answers[q.id])));
    });
    const groups = [["now", t("Do now", "अभी करें")], ["later", t("Later", "बाद में")], ["earlier", t("Earlier steps (check they're done)", "पिछले कदम (जाँचें कि हो गए)")],
      ["notneeded", t("Not needed for you — and why", "आपके लिए ज़रूरी नहीं — और क्यों")]];
    add(result, [
      el("p", { class: "eyebrow" }, L(S.ventureInfo)),
      S.businessProfile ? reportData(S.businessProfile) : null,
      a ? [el("h3", null, t("Your stage: ", "आपका चरण: "), a.stage + " – " + L(a.stage_name || {})), why(d)] : null,
      answers.length ? [el("h3", null, t("Your answers", "आपके जवाब")), el("table", { class: "rep kv" }, answers)] : null,
      a && (a.tasks || []).length ? [el("h3", null, t("Roadmap", "रोडमैप")), groups.map(function (g) {
        const tasks = a.tasks.filter(function (task) { return task.status === g[0]; });
        return tasks.length ? [el("h4", null, g[1]), el("ul", null, tasks.map(function (task) {
          const note = g[0] === "notneeded" ? L(task, "reg_why_") : (task.locked ? L(task, "lock_reason_") : "");
          return el("li", null, el("b", null, L(task, "title_")), g[0] === "notneeded" ? null : [" · ", tagChip(task.tag)],
            note ? el("div", null, note) : null, sourcesList(task.sources));
        }))] : null;
      })] : null]);
    Object.keys(S.savedTools || {}).forEach(function (path) {
      const out = S.savedTools[path].output || {};
      const body = reportData(out.result !== undefined ? out.result : out);
      if (!body && !out.decision) return;
      add(result, [el("h3", null, toolTitle(path)), why(out.decision), body]);
    });
    // Files already downloaded: re-download from the panel; not repeated inside the journey file.
    const files = Object.keys(S.savedExports || {});
    if (!forExport && files.length) add(result, [el("h3", null, t("Your downloads", "आपके डाउनलोड")), el("ul", null, files.map(function (name) {
      const file = S.savedExports[name];
      return el("li", null, name, " ", el("button", { class: "ghost", onclick: function () { downloadFile(name, file.mime, file.body, file.lang); } }, t("Download", "डाउनलोड")));
    }))]);
    return result;
  }
  function downloadJourney() {
    if (!S.venture || !S.assess) return;   // no roadmap yet: an empty report is worse than none
    const info = savedInformation(true);
    const css = "<style>.journey .eyebrow{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#7a5a46;margin:0}" +
      ".journey h3{font-size:19px;margin-top:30px;border-bottom:1px solid #d9c9b8;padding-bottom:4px}.journey h4{font-size:15px;margin:18px 0 6px}" +
      ".journey table.kv th{width:38%;background:#f8f2ea;font-weight:500}.journey li{margin:6px 0}.journey .chip{font-size:12px;color:#7a5a46}" +
      ".journey .mut{color:#7a5a46;font-size:12px}</style>";
    downloadFile("hetu-journey.html", "text/html;charset=utf-8", docShell(t("My business journey", "मेरी व्यवसाय यात्रा"), css + "<h1>" + escHtml(t("My business journey", "मेरी व्यवसाय यात्रा")) + "</h1>" + info.outerHTML));
  }
  async function localizeDownload(body, mime, sourceLang) {
    sourceLang = sourceLang || S.lang;
    if ((S.lang === "en" && sourceLang === "en") || mime.startsWith("text/csv")) return body;
    let doc = null, nodes = [], texts;
    if (mime.startsWith("text/html")) {
      doc = new DOMParser().parseFromString(body, "text/html");
      doc.documentElement.lang = S.lang;
      const walker = doc.createTreeWalker(doc.documentElement, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const node = walker.currentNode;
        if (!node.parentElement.closest("style,script") && node.textContent.trim()) nodes.push(node);
      }
      texts = nodes.map(function (n) { return n.textContent; });
    } else texts = String(body).split("\n");
    const missing = [];
    let output = texts.map(function (text, i) {
      const local = exportWord(text);
      if (local != null) return local;
      // Identifiers and user-authored names stay as entered.
      if ((!/[a-zA-Z]{3}/.test(text) && (sourceLang === S.lang || sourceLang === "en")) || /^\s*(https?:\/\/\S+|[A-Z0-9₹.,% /:-]+)\s*$/.test(text)) return text;
      missing.push(i); return text;
    });
    if (missing.length) {
      if (!(await cloudConsent("cloud_ai"))) throw new Error(t("Translation is unavailable. No English file was downloaded. Please retry or explicitly select English.", "अनुवाद उपलब्ध नहीं है। अंग्रेज़ी फ़ाइल डाउनलोड नहीं की गई। फिर कोशिश करें या स्वयं अंग्रेज़ी चुनें।"));
      let privateValues = Array.from(document.querySelectorAll('input[type="text"],textarea')).filter(function (e) { return e.value !== e.defaultValue; }).map(function (e) { return e.value; }).filter(Boolean);
      function protectInputs(value) {
        if (typeof value === "string" && value.length >= 3) privateValues.push(value);
        else if (value && typeof value === "object") Object.values(value).forEach(protectInputs);
      }
      protectInputs(S.businessProfile);
      Object.values(S.savedTools || {}).forEach(function (tool) { protectInputs(tool.input); });
      privateValues = Array.from(new Set(privateValues));
      if (privateValues.length > 100) throw new Error("Too many private values for a safe translation batch");
      for (let cursor = 0; cursor < missing.length;) {
        const batch = []; let size = 0;
        while (cursor < missing.length && batch.length < 60 && size + texts[missing[cursor]].length <= 15000) {
          const index = missing[cursor++]; batch.push(index); size += texts[index].length;
        }
        if (!batch.length) throw new Error(t("Translation is unavailable. No English file was downloaded. Please retry or explicitly select English.", "अनुवाद उपलब्ध नहीं है। अंग्रेज़ी फ़ाइल डाउनलोड नहीं की गई। फिर कोशिश करें या स्वयं अंग्रेज़ी चुनें।"));
        const response = await api("POST", "/api/translate", { lang: S.lang, texts: batch.map(function (i) { return texts[i]; }), private_values: privateValues });
        batch.forEach(function (i, j) { output[i] = response.texts[j]; });
      }
    }
    if (doc) { nodes.forEach(function (n, i) { n.textContent = output[i]; }); return "<!doctype html>\n" + doc.documentElement.outerHTML; }
    return output.join("\n");
  }
  async function downloadFile(name, mime, body, sourceLang) {
    try { body = await localizeDownload(body, mime, sourceLang); }
    catch (e) { toast(t("Download could not be translated. Please retry or select English.", "डाउनलोड का अनुवाद नहीं हो सका। फिर कोशिश करें या अंग्रेज़ी चुनें।")); return; }
    if (S.venture && !/filing-guide|journey|records/.test(name)) {
      S.savedExports = S.savedExports || {};
      S.savedExports[name] = { body: body, mime: mime, lang: S.lang }; saveJourney();
    }
    name = name.replace(/(\.[^.]+)$/, "-" + S.lang + "$1");
    const a = el("a", { href: URL.createObjectURL(new Blob([body], { type: mime })), download: name });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  }
  function policyView(res) {
    const d = res.doc;
    const slug = (res.store || "store").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "store";
    return [
      el("div", { class: "banner amb", role: "note" }, icon("warning"), el("span", null,
        t("Draft, not legal advice. Fill every [placeholder] and get it checked before publishing.", "यह ड्राफ़्ट है, कानूनी सलाह नहीं। हर [खाली जगह] भरें और प्रकाशित करने से पहले जाँच करवाएँ।"))),
      el("div", { class: "bactions" },
        el("button", { class: "primary", type: "button", onclick: function () { downloadFile(slug + "-store-policies.html", "text/html;charset=utf-8", policyHtml(d)); } },
          icon("file-text"), t("Download policy", "नीति डाउनलोड करें")),
        el("button", { class: "ghost", type: "button", onclick: function () { downloadFile(slug + "-store-policies.txt", "text/plain;charset=utf-8", policyText(d)); } },
          t("Download as text", "टेक्स्ट में डाउनलोड करें"))),
      el("p", { class: "mut" }, t("Open the downloaded file in a browser and use Print → Save as PDF.", "डाउनलोड की गई फ़ाइल ब्राउज़र में खोलें और प्रिंट → PDF के रूप में सेव करें।")),
      el("h3", null, t("What's inside", "इसमें क्या है")),
      d.sections.map(function (sec) {
        return el("details", { class: "pol" }, el("summary", null, sec.heading),
          sec.law ? el("p", { class: "law" }, t("Legal basis: ", "कानूनी आधार: "), sec.law) : null,
          sec.paras.map(function (p) { return el("p", null, p); }));
      }),
      el("h3", null, t("Legal requirements checklist", "कानूनी ज़रूरतों की सूची")),
      el("ul", { class: "pc chk" }, d.checklist.map(function (c) {
        return el("li", null, icon("check-circle"), el("span", null, c.requirement, el("span", { class: "law" }, " — " + c.law)));
      }))];
  }

  // ------------------------------------------------------------ form flow
  const FIELD_META = {
    aadhaar: { en: "Aadhaar number (12 digits)", hi: "आधार नंबर (12 अंक)", type: "text", inputmode: "numeric", group: "id" },
    aadhaar_last4_qr: { en: "Aadhaar last 4 digits (from QR)", hi: "आधार के अंतिम 4 अंक (QR से)", type: "text", group: "id" },
    name: { en: "Full name (as on Aadhaar)", hi: "पूरा नाम (आधार के अनुसार)", type: "text", group: "id" },
    dob: { en: "Date of birth", hi: "जन्म तिथि", type: "date", group: "id" },
    gender: { en: "Gender", hi: "लिंग", type: "select", opts: [["Male", "पुरुष"], ["Female", "महिला"], ["Transgender", "ट्रांसजेंडर"]], group: "id" },
    social_category: { en: "Social category", hi: "सामाजिक वर्ग", type: "select", opts: [["General", "सामान्य"], ["OBC", "OBC"], ["SC", "SC"], ["ST", "ST"]], group: "id" },
    pan: { en: "PAN number", hi: "पैन नंबर", type: "text", group: "pan" },
    pan_name: { en: "Name printed on PAN", hi: "पैन पर छपा नाम", type: "text", group: "pan" },
    mobile: { en: "Mobile number", hi: "मोबाइल नंबर", type: "tel", inputmode: "numeric", group: "contact" },
    email: { en: "Email", hi: "ईमेल", type: "email", group: "contact" },
    address_line: { en: "Business address", hi: "व्यवसाय का पता", type: "text", group: "addr" },
    pincode: { en: "Pincode", hi: "पिनकोड", type: "text", inputmode: "numeric", group: "addr" },
    district: { en: "District", hi: "ज़िला", type: "text", group: "addr" },
    state: { en: "State", hi: "राज्य", type: "select", opts: ["Madhya Pradesh", "Maharashtra", "Gujarat", "Rajasthan", "Uttar Pradesh", "Bihar", "Karnataka", "Tamil Nadu", "Delhi", "West Bengal", "Telangana", "Andhra Pradesh", "Kerala", "Punjab", "Haryana", "Chhattisgarh", "Odisha", "Jharkhand", "Assam", "Other"].map(function (x) { return [x, x]; }), group: "addr" },
    ifsc: { en: "Bank IFSC code", hi: "बैंक IFSC कोड", type: "text", group: "bank" },
    account_number: { en: "Bank account number", hi: "बैंक खाता संख्या", type: "text", inputmode: "numeric", group: "bank" },
    enterprise_name: { en: "Business name", hi: "व्यवसाय का नाम", type: "text", group: "biz" },
    activity: { en: "Main activity", hi: "मुख्य गतिविधि", type: "text", group: "biz" },
    start_date: { en: "Start date", hi: "शुरू होने की तारीख", type: "date", group: "biz" },
    employees: { en: "Number of workers", hi: "कर्मचारियों की संख्या", type: "number", group: "biz" },
    entity_type: { en: "Type of business entity", hi: "व्यवसाय इकाई का प्रकार", type: "select", opts: [["Proprietorship", "स्वामित्व"], ["Partnership", "साझेदारी"], ["Registered Partnership", "पंजीकृत साझेदारी"], ["LLP", "LLP"], ["Private Limited Company", "प्राइवेट लिमिटेड कंपनी"], ["One Person Company", "एक व्यक्ति कंपनी"]], group: "biz" },
    registration_no: { en: "Registration number (CIN / LLPIN)", hi: "पंजीकरण संख्या (CIN / LLPIN)", type: "text", group: "biz" },
    investment: { en: "Investment in machinery/equipment (₹)", hi: "मशीन/उपकरण में निवेश (₹)", type: "number", group: "biz" },
    turnover: { en: "Expected yearly sales (₹)", hi: "अनुमानित सालाना बिक्री (₹)", type: "number", group: "biz" },
    work_title: { en: "Title of your work", hi: "आपके काम का शीर्षक", type: "text", group: "work" },
    work_class: { en: "Type of work", hi: "काम का प्रकार", type: "select", opts: [["Literary/Dramatic", "साहित्यिक/नाटक (किताब, कविता, लेख)"], ["Musical", "संगीत"], ["Artistic", "कलात्मक (पेंटिंग, चित्र, फ़ोटो)"], ["Computer Software", "कंप्यूटर सॉफ़्टवेयर"], ["Cinematograph Film", "फ़िल्म"], ["Sound Recording", "ध्वनि रिकॉर्डिंग"]], group: "work" },
    work_language: { en: "Language of the work", hi: "काम की भाषा", type: "text", group: "work" },
    applicant_interest: { en: "You are the", hi: "आप हैं", type: "select", opts: [["Author", "लेखक / रचनाकार"], ["Owner of the copyright", "कॉपीराइट के मालिक"], ["Legal heir of the author", "लेखक के कानूनी वारिस"]], group: "work" },
    published: { en: "Is it published?", hi: "क्या यह प्रकाशित है?", type: "select", opts: [["Unpublished", "अप्रकाशित"], ["Published", "प्रकाशित"]], group: "work" },
    pub_year: { en: "Year created or first published", hi: "बनाने या पहली बार प्रकाशन का वर्ष", type: "number", group: "work" },
  };
  const AUTO = function (en, hi, opts) { return opts ? { en: en, hi: hi, type: "select", opts: opts.map(function (o) { return [o, o]; }), group: "auto" } : { en: en, hi: hi, type: "text", group: "auto" }; };
  Object.assign(FIELD_META, {
    org_type: AUTO("Type of organisation", "संगठन का प्रकार", ["Proprietary", "Hindu Undivided Family", "Partnership Firm", "Co-Operative", "Private Limited Company", "Public Limited Company", "Self Help Group", "Limited Liability Partnership", "Society", "Trust", "Others"]),
    itr_filed: AUTO("ITR filed for the previous year?", "पिछले वर्ष का ITR भरा?", ["Yes", "No"]),
    has_gstin: AUTO("Do you have a GSTIN?", "क्या आपके पास GSTIN है?", ["Yes", "No", "Exempted"]),
    prev_registration: AUTO("Previous registration (EM-II / UAM)", "पिछला पंजीकरण (EM-II / UAM)", ["Not having", "EM-II", "Previous UAM"]),
    major_activity: AUTO("Major activity", "मुख्य गतिविधि", ["Manufacturing", "Services", "Trading"]),
    nic_code: AUTO("NIC activity code", "NIC गतिविधि कोड"),
    dic: AUTO("District Industries Centre", "ज़िला उद्योग केंद्र"),
    constitution: AUTO("Constitution of business", "व्यवसाय का गठन", ["Proprietorship", "Partnership", "Hindu Undivided Family", "Private Limited Company", "Public Limited Company", "Society/Club/Trust/Association of Persons", "Limited Liability Partnership", "Others"]),
    composition: AUTO("Opt for composition scheme?", "कंपोज़िशन योजना चुनें?", ["Yes", "No"]),
    gst_reason: AUTO("Reason to obtain GST registration", "GST पंजीकरण का कारण", ["Crossing the threshold", "Inter-State supply", "Taxable person supplying through e-Commerce portal", "Voluntary Basis", "Others"]),
    premises_nature: AUTO("Nature of premises", "परिसर का प्रकार", ["Own", "Leased", "Rented", "Consent", "Shared", "Others"]),
    business_nature: AUTO("Nature of business at the premises", "परिसर पर व्यवसाय का प्रकार", ["Factory / Manufacturing", "Wholesale Business", "Retail Business", "Warehouse/Depot", "Supplier of services", "Office/Sale Office", "Works Contract", "Export", "Import", "Others"]),
    hsn_code: AUTO("HSN / SAC code", "HSN / SAC कोड"),
    fssai_type: AUTO("FSSAI registration or licence", "FSSAI पंजीकरण या लाइसेंस", ["Registration (Form A)", "State Licence (Form B)", "Central Licence (Form B)"]),
    fssai_kind: AUTO("FSSAI kind of business", "FSSAI व्यवसाय का प्रकार"),
    food_category: AUTO("FSSAI food category", "FSSAI खाद्य श्रेणी"),
    fssai_products: AUTO("Food products", "खाद्य उत्पाद"),
    fssai_years: AUTO("Registration for (years)", "पंजीकरण (वर्ष)", ["1", "2", "3", "4", "5"]),
  });
  const ACTIVITY_DEFAULT = {
    dairy: "Dairy farming - production of raw milk", ecommerce: "Online retail trade (e-commerce)", food: "Preparation and sale of food items",
    kirana: "Retail sale of groceries and household provisions", tailoring: "Custom tailoring and garment stitching",
    salon: "Hairdressing and beauty parlour services", repair: "Repair of mobile phones and electronics", coaching: "Coaching and academic tuition classes",
  };
  const GROUPS = [["auto", "Filled by Hetu — please check", "हेतु ने भरा — कृपया जाँचें", "sparkle"], ["id", "Identity", "पहचान", "identification-card"], ["pan", "PAN", "पैन", "credit-card"], ["contact", "Contact", "संपर्क", "phone"], ["addr", "Address", "पता", "map-pin"], ["bank", "Bank", "बैंक", "bank"], ["biz", "Business", "व्यवसाय", "storefront"], ["work", "Your work", "आपका काम", "paint-brush"]];

  function startForm(formId) {
    const f = S.catalog.forms[formId], p = S.catalog.purposes[f.purpose];
    S.rerender = function () { startForm(formId); };
    let ok = false;
    mount(
      el("h1", null, icon("robot"), L(f, "title_")),
      el("div", { class: "card" },
        el("h3", null, t("Before we start — your consent", "शुरू करने से पहले — आपकी सहमति")),
        el("p", null, el("b", null, L(p, "title_"))),
        el("p", null, t("Information used: ", "उपयोग होने वाली जानकारी: "), p.fields.map(function (x) { return FIELD_META[x] ? L(FIELD_META[x]) : x; }).join(", ")),
        el("p", null, icon("trash"), " ", L(p, "retention_")),
        el("ul", null,
          el("li", null, t("Your document photos are read on this phone and never uploaded.", "आपके दस्तावेज़ों की फ़ोटो इसी फ़ोन पर पढ़ी जाती हैं, अपलोड नहीं होतीं।")),
          el("li", null, t("The AI never sees your ID numbers — only placeholders like {{PAN}}.", "AI आपके पहचान नंबर कभी नहीं देखता — केवल {{PAN}} जैसे संकेत।")),
          el("li", null, t("Hetu will never press Submit or enter your OTP. You do that.", "हेतु कभी सबमिट नहीं दबाएगा या आपका OTP नहीं डालेगा। वह आप करेंगे।")),
          el("li", null, t("Automated filling runs on a safe practice (sandbox) replica today. To file on the real government portal, use the Copy-paste guide on the next screen.", "स्वचालित भरना अभी सुरक्षित अभ्यास (सैंडबॉक्स) प्रति पर चलता है। असली सरकारी पोर्टल पर भरने के लिए अगली स्क्रीन पर कॉपी-पेस्ट गाइड इस्तेमाल करें।"))),
        el("label", { style: "display:flex;gap:10px;align-items:center;margin-top:10px" },
          el("input", { type: "checkbox", style: "width:28px;height:28px", onchange: function (e) { ok = e.target.checked; btn.disabled = !ok; } }),
          t("I agree", "मैं सहमत हूँ"))),
      (function () { var b = el("button", { class: "primary", disabled: true, onclick: async function () { await api("POST", "/api/consent", { purpose: f.purpose }); collect(formId); } }, t("Continue", "आगे बढ़ें")); btn = b; return b; })(),
      el("button", { class: "secondary", onclick: goHome }, t("Cancel", "रद्द करें"))
    );
    var btn;
  }

  async function openGuide(formId) {
    let g;
    try { g = await api("GET", "/api/forms/" + formId + "/guide"); } catch (e) { toast(e.message); return; }
    const sheet = function () {
      return docShell(g.title_en + " — filing guide", "<h1>" + escHtml(g.title_en) + " — filing guide</h1><p>Portal: " + escHtml(g.portal || "") +
        "</p><table><tr><th>Item</th><th>Field</th><th>What to enter</th><th>Source</th></tr>" + g.rows.map(function (r) {
          return "<tr><td>" + escHtml(r.item) + "</td><td>" + escHtml(r.label_en) + "</td><td>" + escHtml(r.value == null ? "—" : (r.personal ? "Your own (" + r.value + ")" : r.value)) + "</td><td>" + escHtml(r.source || "") + "</td></tr>";
        }).join("") + "</table>");
    };
    openModal(el("h2", null, icon("clipboard-text"), " ", t("Copy-paste guide", "कॉपी-पेस्ट गाइड")),
      el("p", { class: "mut" }, t("Every item in the same order as the real portal. Copy Hetu's answers straight in; personal details stay hidden — type those yourself.", "असली पोर्टल के क्रम में हर आइटम। हेतु के जवाब सीधे कॉपी करें; निजी जानकारी छिपी रहती है — उसे खुद टाइप करें।")),
      g.portal ? el("div", { class: "bactions" }, linkBtn(g.portal, t("Open the official portal", "आधिकारिक पोर्टल खोलें"), "certificate")) : null,
      el("table", { class: "rep guide" }, el("thead", null, el("tr", null, [t("Item", "आइटम"), t("Field", "फ़ील्ड"), t("What to enter", "क्या भरें"), ""].map(function (h) { return el("th", null, h); }))),
        el("tbody", null, g.rows.map(function (r) {
          return el("tr", null, el("td", null, r.item), el("td", null, L(r, "label_"), el("span", { class: "law" }, r.source || "")),
            el("td", null, r.value == null ? el("span", { class: "mut" }, t("Not given yet", "अभी नहीं दिया")) : r.personal ? el("span", { class: "mut" }, t("Your own: ", "आपका: ") + r.value) : el("b", null, r.value)),
            el("td", null, r.copy ? copyBtn(String(r.value)) : null));
        }))),
      el("button", { class: "secondary", type: "button", onclick: function () { downloadFile("hetu-" + formId + "-filing-guide.html", "text/html;charset=utf-8", sheet()); } }, icon("file-text"), t("Download guide", "गाइड डाउनलोड करें")));
  }

  async function collect(formId) {
    S.rerender = function () { collect(formId); };
    const f = S.catalog.forms[formId];
    const need = f.required.slice();
    if (need.indexOf("pan") >= 0 && need.indexOf("pan_name") < 0 && S.catalog.purposes[f.purpose].fields.indexOf("pan_name") >= 0) need.push("pan_name");
    let vault = (await api("GET", "/api/vault")).data;
    let derived = null;
    try { derived = await api("POST", "/api/forms/" + formId + "/derive"); vault = derived.data; } catch (e) { /* forms not unlocked yet etc. */ }
    const have = {}; vault.forEach(function (d) { have[d.field] = d; });
    const collectToken = (S._collectToken = (S._collectToken || 0) + 1);
    const isAlive = function () { return S._collectToken === collectToken && status.isConnected; };
    collect.rederive = async function () {
      try {
        const r = await api("POST", "/api/forms/" + formId + "/derive");
        if (!isAlive() || !r.derived.length) return;
        r.data.forEach(function (d) { have[d.field] = d; });
        const keys = r.derived.map(function (x) { return x.field; });
        rows.forEach(function (x) { if (keys.indexOf(x.key) >= 0) x.render(); }); refreshStatus();
      } catch (e) { /* ignore */ }
    };
    const status = el("p", { class: "mut" });
    const fillBtn = el("button", { class: "primary", onclick: function () { doFill(formId); } }, icon("robot"), t("Fill the form now", "अब फ़ॉर्म भरें"));
    function refreshStatus() {
      const left = f.required.filter(function (k) { return !have[k]; });
      fillBtn.disabled = left.length > 0;
      status.textContent = left.length ? t("Still needed: ", "अभी चाहिए: ") + left.map(function (k) { return L(FIELD_META[k]); }).join(", ") : t("All details ready ✓", "सारी जानकारी तैयार ✓");
    }
    function fieldRow(k) {
      const m = FIELD_META[k];
      const wrap = el("div");
      function render() {
        wrap.textContent = "";
        const d = have[k];
        if (d) {
          add(wrap, [el("label", { class: "f" }, L(m)),
            el("div", { class: "masked" }, el("span", null, d.display),
              el("button", { class: "secondary", onclick: function () { delete have[k]; render(); refreshStatus(); } }, t("Edit", "बदलें"))),
            el("p", { class: "note " + (d.confidence >= 0.85 || d.user_confirmed ? "ok" : "bad") }, "✓ " + d.validation_note + " · " + t("Source: ", "स्रोत: ") + d.source + (d.user_confirmed ? "" : (d.confidence < 0.85 ? t(" · please confirm", " · कृपया पुष्टि करें") : ""))),
            (!d.user_confirmed && d.confidence < 0.85) ? el("button", { class: "secondary", onclick: async function () { await api("POST", "/api/vault/confirm/" + k); d.user_confirmed = true; render(); } }, t("Yes, this is correct", "हाँ, यह सही है")) : null]);
          return;
        }
        let input;
        if (m.type === "select") input = el("select", { id: "fv_" + k }, el("option", { value: "" }, "—"), m.opts.map(function (o) { return el("option", { value: o[0] }, t(o[0], o[1])); }));
        else input = el("input", { id: "fv_" + k, type: m.type === "number" ? "text" : m.type, inputmode: m.inputmode || (m.type === "number" ? "numeric" : null), autocomplete: "off", spellcheck: "false" });
        if (k === "activity") input.value = ACTIVITY_DEFAULT[S.venture] || (S.ventureInfo && S.ventureInfo.en) || "";
        const note = el("p", { class: "note" });
        // Saves itself: when you pick an option, press Enter, or move to the next field.
        let lastSaved = "";
        const autosave = async function () {
          const v = input.value;
          if (!String(v).trim() || v === lastSaved) return;
          lastSaved = v; note.className = "note"; note.textContent = t("Saving…", "सहेज रहे हैं…");
          const ok = await saveField(k, v, "manual", "Typed by you", note);
          if (!ok) lastSaved = "";
        };
        if (m.type === "select") input.addEventListener("change", autosave);
        else { input.addEventListener("blur", autosave); input.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); autosave(); } }); }
        add(wrap, [el("label", { class: "f", for: "fv_" + k }, L(m)), input, note]);
      }
      async function saveField(key, value, method, source, noteEl) {
        if (!String(value).trim()) return;
        try {
          const r = await api("POST", "/api/vault/field", { field: key, value: String(value), method: method, source: source });
          if (!r.ok) { if (noteEl) { noteEl.className = "note bad"; noteEl.textContent = "✗ " + r.note; } return false; }
          if (method === "manual") await api("POST", "/api/vault/confirm/" + key);
          if (S.remember && method === "manual" && !PROFILE_EXCLUDE[key]) {
            S.profileDraft = S.profileDraft || {}; S.profileDraft[key] = String(value);
            // Serialise saves so an older snapshot can never overwrite a newer one.
            S.profileChain = (S.profileChain || Promise.resolve()).then(function () { return profileSave(S.remember, S.profileDraft); }).catch(function () {});
          }
          have[key] = { field: key, display: r.display, validation_note: r.note, source: source, confidence: r.confidence, user_confirmed: method === "manual" };
          const changed = [key];
          if (r.suggest_district && !have.district) { await saveFieldSilent("district", r.suggest_district); changed.push("district"); }
          if (r.suggest_state && !have.state && FIELD_META.state.opts.some(function (o) { return o[0] === r.suggest_state; })) { await saveFieldSilent("state", r.suggest_state); changed.push("state"); }
          // Re-render only changed rows if this screen is still mounted (prevents overwriting navigation).
          if (!isAlive()) return true;
          rows.forEach(function (x) { if (changed.indexOf(x.key) >= 0) x.render(); }); refreshStatus();
          if (method === "manual" && collect.rederive) collect.rederive();
          return true;
        } catch (e) { toast(e.message); return false; }
      }
      async function saveFieldSilent(key, value) {
        const r = await api("POST", "/api/vault/field", { field: key, value: value, method: "derived", source: "India Post pincode directory" });
        if (r.ok) have[key] = { field: key, display: r.display, validation_note: r.note, source: "India Post pincode directory", confidence: r.confidence, user_confirmed: false };
      }
      render();
      collect.saveField = saveField;
      return { el: wrap, render: render, key: k };
    }
    const rows = need.filter(function (k) { return FIELD_META[k]; }).map(fieldRow);

    // On-device document helpers
    function docHelper(kind) {
      // Aadhaar: no "capture" so a saved photo / scan can be chosen; front and back can be picked together.
      const inp = kind === "qr" ? el("input", { type: "file", accept: "image/*", multiple: true, style: "display:none" })
        : el("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
      const msg = el("p", { class: "mut", "aria-live": "polite" });
      inp.onchange = async function () {
        const files = Array.from(inp.files || []).slice(0, 2); inp.value = "";
        const file = files[0];
        if (!file) return;
        msg.textContent = t("Reading on your phone… (the photo is not uploaded)", "आपके फ़ोन पर पढ़ रहे हैं… (फ़ोटो अपलोड नहीं होती)");
        try {
          if (kind === "qr") {
            // 1) Secure QR (signed by UIDAI — best). Try every photo picked and verify each decoded QR against the backend.
            let qrNote = t("No QR code could be read in the photo.", "फ़ोटो में कोई QR कोड नहीं पढ़ा जा सका।");
            let qrReason = null;
            for (const f of files) {
              const txt = await window.HetuOCR.readQR(f, function (i, n) { msg.textContent = t("Looking for the QR code… ", "QR कोड खोज रहे हैं… ") + Math.round(100 * i / n) + "%"; });
              if (!txt) continue;
              const r = await api("POST", "/api/vault/aadhaar-qr", { qr_text: txt });
              if (r.ok) {
                r.data.forEach(function (d) { have[d.field] = d; });
                msg.textContent = "✓ " + r.source + " — " + L(r.decision, "explanation_");
                rows.forEach(function (x) { x.render(); }); refreshStatus();
                return;
              }
              qrReason = r.reason;
              qrNote = S.lang === "en" ? r.note : (r.note_hi || r.note);   // keep the real reason visible
            }
            // 2) No usable UIDAI QR: read the printed card text on this phone; every value needs the user's confirmation.
            if (!window.HetuOCR.parseAadhaar) {   // stale cached ocr.js after an update
              msg.textContent = t("Hetu was updated — please reload this page (Ctrl+Shift+R) and try again.", "हेतु अपडेट हुआ है — कृपया यह पेज रीलोड करें (Ctrl+Shift+R) और फिर कोशिश करें।");
              return;
            }
            msg.textContent = qrReason === "digilocker_qr"
              ? t("DigiLocker QR detected (encrypted) — checking for printed name/address on the image…", "DigiLocker QR मिला (एन्क्रिप्टेड) — इमेज पर छपा नाम/पता खोज रहे हैं…")
              : qrReason === "signature_invalid"
                ? t("QR read, but UIDAI signature did not match — checking printed text…", "QR पढ़ा गया, पर UIDAI हस्ताक्षर मेल नहीं खाया — छपा टेक्स्ट जाँच रहे हैं…")
                : t("QR not readable — reading the printed text on the card instead…", "QR नहीं पढ़ा गया — कार्ड पर छपा टेक्स्ट पढ़ रहे हैं…");
            const got = { name: "", gender: "", address_line: "", pincode: "", last4: "" };
            let textChars = 0;
            for (const f of files) {
              let text = await window.HetuOCR.readText(f);
              textChars += (text || "").replace(/\s/g, "").length;
              const p = window.HetuOCR.parseAadhaar(text);
              text = null;   // drop the raw text (it may contain the full number) as soon as it is parsed
              Object.keys(got).forEach(function (k) { if (!got[k] && p[k]) got[k] = p[k]; });
            }
            const keys = ["name", "gender", "address_line", "pincode"].filter(function (k) { return got[k] && need.indexOf(k) >= 0; });
            if (!keys.length) {
              msg.textContent = qrReason === "digilocker_qr"
                ? qrNote
                : "QR: " + qrNote + " " + (textChars < 20
                  ? t("Text: no readable text found. Take the photo in good light, flat, with the whole card filling the frame — or type the details.", "टेक्स्ट: कोई पढ़ने लायक टेक्स्ट नहीं मिला। अच्छी रोशनी में, कार्ड सीधा रखकर, पूरा कार्ड फ़्रेम में लेकर फ़ोटो लें — या जानकारी टाइप करें।")
                  : t("Text: some text was read, but not a name, gender or address. Please type the details.", "टेक्स्ट: कुछ टेक्स्ट पढ़ा गया, पर नाम, लिंग या पता नहीं मिला। कृपया जानकारी टाइप करें।"));
              return;
            }
            for (const k of keys) await collect.saveField(k, got[k], "ocr_on_device", "Aadhaar card photo (printed text, read on phone)", null);
            const aadhaarHint = need.indexOf("aadhaar") >= 0
              ? " " + (got.last4 ? t("Aadhaar ending ", "आधार के आख़िरी अंक ") + got.last4 + t(": type the full number yourself — Hetu never reads it from a photo.", ": पूरा नंबर खुद टाइप करें — हेतु इसे फ़ोटो से कभी नहीं पढ़ता।")
                : t("Type your Aadhaar number yourself.", "अपना आधार नंबर खुद टाइप करें।"))
              : "";
            msg.textContent = t("Found ", "मिला: ") + keys.map(function (k) { return L(FIELD_META[k]); }).join(", ") +
              t(" — please check each value below and confirm.", " — नीचे हर मान जाँचें और पुष्टि करें।") +
              aadhaarHint +
              (got.address_line ? "" : t(" Address is on the back of the card — add a photo of the back too.", " पता कार्ड के पीछे होता है — पीछे की फ़ोटो भी जोड़ें।")) +
              " (QR: " + qrNote + ")";
          } else {
            const text = await window.HetuOCR.readText(file);
            const parsed = kind === "pan" ? window.HetuOCR.parsePAN(text) : window.HetuOCR.parseCheque(text);
            const keys = Object.keys(parsed).filter(function (k) { return parsed[k]; });
            if (!keys.length) { msg.textContent = t("Could not find the details. Please type them.", "जानकारी नहीं मिली। कृपया टाइप करें।"); return; }
            // Show what was read; user must confirm each (OCR can be wrong).
            msg.textContent = t("Found — please check each value below and confirm.", "मिल गया — नीचे हर मान जाँचें और पुष्टि करें।");
            for (const k of keys) await collect.saveField(k, parsed[k], "ocr_on_device", kind === "pan" ? "PAN card photo (read on phone)" : "Cheque/passbook photo (read on phone)", null);
          }
          rows.forEach(function (x) { x.render(); }); refreshStatus();
        } catch (e) { msg.textContent = t("Could not read: ", "पढ़ नहीं पाए: ") + e.message; }
      };
      const label = { qr: t("Photo of Aadhaar card — front and back (fills name, address)", "आधार कार्ड की फ़ोटो — आगे और पीछे (नाम, पता भरेगा)"), pan: t("Photo of PAN card", "पैन कार्ड की फ़ोटो"), cheque: t("Photo of cheque / passbook", "चेक / पासबुक की फ़ोटो") }[kind];
      return el("div", { class: "doc-helper" }, inp, el("button", { class: "secondary", onclick: function () { inp.click(); } }, icon("camera"), label), msg);
    }

    const groupCards = GROUPS.map(function (g) {
      const gr = rows.filter(function (r) { return FIELD_META[r.key].group === g[0]; });
      if (!gr.length) return null;
      const needConfirm = g[0] === "auto" ? rows.filter(function (r) { const d = have[r.key]; return d && !d.user_confirmed && d.confidence < 0.85; }) : [];
      const confirmAllBtn = needConfirm.length > 1 ? el("button", { class: "secondary confirm-all", style: "margin-bottom:10px", onclick: async function () {
        const targets = rows.filter(function (r) { const d = have[r.key]; return d && !d.user_confirmed && d.confidence < 0.85; });
        for (const r of targets) {
          await api("POST", "/api/vault/confirm/" + r.key); have[r.key].user_confirmed = true; r.render();
        }
        confirmAllBtn.remove();
        toast(t("All pre-filled details confirmed.", "सभी पहले से भरे विवरण की पुष्टि हो गई।"));
      } }, icon("check-circle"), t("Confirm all pre-filled details", "सभी पहले से भरे विवरण की पुष्टि करें")) : null;
      const helper = g[0] === "id" && (need.indexOf("name") >= 0) ? docHelper("qr")
        : g[0] === "pan" ? docHelper("pan")
          : g[0] === "bank" ? docHelper("cheque") : null;
      return el("div", { class: "card fcard" + (gr.length === 1 ? " single" : "") },
        el("h3", { class: "ib" }, icon(g[3]), t(g[1], g[2])),
        confirmAllBtn, helper, gr.map(function (r) { return r.el; }));
    }).filter(Boolean);

    mount(
      el("h1", null, L(f, "title_")),
      el("p", { class: "mut" }, t("Give each detail once. We check every value and show where it came from.", "हर जानकारी एक बार दें। हम हर मान जाँचते हैं और बताते हैं कि वह कहाँ से आया।")),
      derived && derived.derived.length ? el("div", { class: "banner", role: "status" }, icon("sparkle"), el("span", null,
        t("Hetu filled ", "हेतु ने ") + derived.derived.length + t(" fields from what it already knows — check the ones marked 'please confirm'. Each value saves by itself when you move on.", " फ़ील्ड पहले से मौजूद जानकारी से भरे — 'कृपया पुष्टि करें' वाले जाँचें। हर मान आगे बढ़ते ही अपने-आप सहेजा जाता है।"))) : null,
      el("div", { class: "fgrid" }, groupCards),
      profileCard(),
      status, fillBtn,
      el("button", { class: "secondary", type: "button", onclick: function () { openGuide(formId); } }, icon("clipboard-text"), t("Filing on the real portal? Copy-paste guide", "असली पोर्टल पर भर रहे हैं? कॉपी-पेस्ट गाइड")),
      el("button", { class: "secondary", onclick: function () { S.desk ? renderDesk() : renderDashboard(); } }, t("Back", "पीछे"))
    );
    refreshStatus();
    $app.classList.add("wide", "mid");

    function profileCard() {
      const pass = el("input", { type: "password", autocomplete: "new-password", minlength: 6, placeholder: t("Passcode (at least 6 characters)", "पासकोड (कम से कम 6 अक्षर)") });
      const msg = el("p", { class: "note" });
      const box = el("div", { class: "card" }, el("h3", { class: "ib" }, icon("lock-key"), t("Details saved on this phone", "इस फ़ोन पर सहेजी जानकारी")),
        el("p", { class: "mut" }, t("Optional. Saved only on this phone, encrypted with your passcode. Hetu's server never sees the passcode. Aadhaar is never saved.",
          "वैकल्पिक। केवल इसी फ़ोन पर, आपके पासकोड से एन्क्रिप्ट करके सहेजी जाती है। हेतु का सर्वर पासकोड कभी नहीं देखता। आधार कभी सहेजा नहीं जाता।")), pass, msg);
      if (profileExists()) add(box, el("button", { class: "secondary", onclick: async function () {
        let data;
        try { data = await profileLoad(pass.value); }
        catch (e) { msg.className = "note bad"; msg.textContent = t("Wrong passcode, or the saved data is damaged.", "पासकोड गलत है, या सहेजा डेटा खराब है।"); return; }
        let n = 0;
        for (const k of Object.keys(data)) {
          if (need.indexOf(k) >= 0 && !have[k] && FIELD_META[k]) { if (await collect.saveField(k, data[k], "device_profile", "Saved on this phone", null)) n++; }
        }
        msg.className = "note ok"; msg.textContent = t("Filled from this phone: ", "इस फ़ोन से भरा गया: ") + n;
      } }, t("Fill from this phone", "इस फ़ोन से भरें")));
      add(box, el("button", { class: "secondary", onclick: async function () {
        if ((pass.value || "").length < 6) { msg.className = "note bad"; msg.textContent = t("Use at least 6 characters.", "कम से कम 6 अक्षर रखें।"); return; }
        try { S.profileDraft = profileExists() ? await profileLoad(pass.value) : {}; }
        catch (e) { msg.className = "note bad"; msg.textContent = t("Wrong passcode, or the saved data is damaged.", "पासकोड गलत है, या सहेजा डेटा खराब है।"); return; }
        S.remember = pass.value;
        msg.className = "note ok"; msg.textContent = t("New details you type will also be saved on this phone.", "आप जो नई जानकारी लिखेंगे, वह भी इस फ़ोन पर सहेजी जाएगी।");
      } }, t("Remember what I type", "जो मैं लिखूँ उसे याद रखें")));
      return box;
    }
  }

  async function doFill(formId) {
    S.rerender = null;
    try { await api("POST", "/api/forms/" + formId + "/fill"); }
    catch (e) { if (e.data && e.data.missing) toast(t("Missing: ", "छूटा: ") + e.data.missing.join(", ")); else toast(e.message); return; }
    const trace = el("div", { class: "trace" });
    const shot = el("div");
    const head = el("h2", null, icon("robot"), t("Hetu is filling the form…", "हेतु फ़ॉर्म भर रहा है…"));
    mount(head, el("p", { class: "mut" }, t("Watch every step. Hetu uses placeholders like {{PAN}} — real values are typed only inside the secure browser.", "हर कदम देखें। हेतु {{PAN}} जैसे संकेत इस्तेमाल करता है — असली मान केवल सुरक्षित ब्राउज़र में टाइप होते हैं।")), trace, shot);
    const poll = async function () {
      if (!trace.isConnected) return;
      let r;
      try { r = await api("GET", "/api/forms/" + formId); }
      catch (e) { if (trace.isConnected) toast(e.message); return; }
      if (!trace.isConnected) return;
      trace.textContent = "";
      (r.trace || []).forEach(function (s) {
        add(trace, el("div", { class: s.outcome }, "#" + s.step + " " + s.action + " · " + s.target + (s.token ? " ← " + s.token : "") + (s.outcome !== "ok" ? " · " + s.outcome : "")));
      });
      trace.scrollTop = trace.scrollHeight;
      if (r.status === "filling" || r.status === "filled" || r.status === "verifying") { setTimeout(poll, 500); return; }
      if (r.status === "error") { head.textContent = t("Stopped", "रुका"); add(shot, el("div", { class: "banner red" }, r.error)); return; }
      renderReview(formId, r);
    };
    poll();
  }

  function renderReview(formId, r) {
    S.rerender = function () { api("GET", "/api/forms/" + formId).then(function (x) { renderReview(formId, x); }); };
    const v = r.verification || { passed: false, fields: [], problems: [] };
    const vmap = {}; (v.fields || []).forEach(function (x) { vmap[x.field] = x; });
    const rep = r.report || { rows: [], cross_checks: [] };
    const otp = el("input", { type: "text", inputmode: "numeric", maxlength: 8, autocomplete: "one-time-code", placeholder: "OTP" });
    const declBoxes = (r.declarations || []).map(function () { return el("input", { type: "checkbox", style: "width:22px;height:22px;flex:none" }); });
    const declCard = declBoxes.length ? el("div", { class: "card" }, el("h3", null, t("Declarations: read and confirm", "घोषणाएँ: पढ़ें और पुष्टि करें")),
      el("p", { class: "mut" }, t("These are your legal statements. Hetu never ticks them for you.", "ये आपके कानूनी कथन हैं। हेतु इन्हें कभी आपके लिए टिक नहीं करता।")),
      r.declarations.map(function (d, i) { return el("label", { style: "display:flex;gap:var(--s-100);align-items:flex-start;margin:var(--s-100) 0" }, declBoxes[i], el("span", null, d)); })) : null;
    const conf = el("input", { type: "text", maxlength: 20, placeholder: t("Type SUBMIT", "'जमा' लिखें") });
    const problemsCross = rep.cross_checks.filter(function (c) { return !c.ok; });
    mount(
      el("h1", null, t("Review before you submit", "जमा करने से पहले जाँचें")),
      v.passed ? el("div", { class: "banner" }, icon("check-circle"), t("Verifier: every value below exactly matches what is in the form and on screen.", "जाँचकर्ता: नीचे का हर मान फ़ॉर्म और स्क्रीन से बिल्कुल मेल खाता है।"))
        : el("div", { class: "banner red" }, icon("x-circle"), t("Verifier BLOCKED submission: ", "जाँचकर्ता ने जमा करना रोका: "), (v.problems || []).map(function (p) { return L(p, "label_"); }).join(", ")),
      problemsCross.map(function (c) { return el("div", { class: "banner amb" }, icon("warning"), L(c)); }),
      rep.cross_checks.filter(function (c) { return c.ok; }).map(function (c) { return el("div", { class: "banner" }, icon("check-circle"), L(c)); }),
      el("div", { class: "card" }, el("table", { class: "rep" },
        el("thead", null, el("tr", null, el("th", null, t("Field", "फ़ील्ड")), el("th", null, t("Value", "मान")), el("th", null, t("From", "स्रोत")), el("th", null, "✓"))),
        el("tbody", null, rep.rows.map(function (row) {
          const key = row.field || row.label_en;
          const vf = vmap[key];
          return el("tr", null,
            el("td", null, L(row, "label_")),
            el("td", null, row.display || "—", row.needs_attention ? el("button", { class: "secondary", onclick: async function () {
              await api("POST", "/api/vault/confirm/" + row.field);
              renderReview(formId, await api("POST", "/api/forms/" + formId + "/verify"));
            } }, t("Yes, this is correct", "हाँ, यह सही है")) : null),
            el("td", { class: "mut" }, row.source || "—", el("br"), row.method ? row.method + " · " + Math.round(row.confidence * 100) + "%" : ""),
            el("td", { class: vf && vf.ok ? "ok" : "bad", title: vf ? JSON.stringify(vf.checks) : "" }, vf && vf.ok ? "✓" : "✗"));
        })))),
      el("details", { class: "why" }, el("summary", null, t("How the verifier checks", "जाँचकर्ता कैसे जाँचता है")),
        el("p", null, t("For every field it compares 4 copies: this report, the secure vault, the value inside the web form, and what is visibly shown on screen. It also checks nothing is hidden or covered. Any difference blocks Submit.",
          "हर फ़ील्ड की 4 प्रतियाँ मिलाई जाती हैं: यह रिपोर्ट, सुरक्षित तिजोरी, वेब फ़ॉर्म के अंदर का मान, और स्क्रीन पर दिखने वाला मान। यह भी जाँचा जाता है कि कुछ छिपा या ढका न हो। कोई भी अंतर सबमिट रोक देता है।"))),
      r.screenshot ? el("details", { class: "why" }, el("summary", null, t("See the filled form", "भरा हुआ फ़ॉर्म देखें")), el("img", { class: "shot", alt: "form screenshot", src: "data:image/png;base64," + r.screenshot })) : null,
      el("div", { class: "card" },
        el("h3", null, t("Your final step", "आपका आख़िरी कदम")),
        el("p", { class: "mut" }, t("Enter the OTP you received (sandbox OTP: 123456) and type SUBMIT. Only you can do this.", "आपको मिला OTP डालें (सैंडबॉक्स OTP: 123456) और 'जमा' लिखें। यह केवल आप कर सकते हैं।")),
        declCard, otp, el("div", { style: "height:8px" }), conf,
        (function () {
          const submitBtn = el("button", { class: "primary", disabled: true, onclick: async function () {
            try {
              if (declBoxes.some(function (b) { return !b.checked; })) { toast(t("Please read and tick every declaration first.", "कृपया पहले हर घोषणा पढ़कर टिक करें।")); return; }
              const res = await api("POST", "/api/forms/" + formId + "/submit", { otp: otp.value.trim(), confirmation: conf.value.trim(), accept_declarations: declBoxes.length > 0 });
              renderDone(formId, res);
            } catch (e) {
              toast(e.message);
              if (e.data && e.data.verification) renderReview(formId, e.data);
            }
          } }, t("Submit (I have checked everything)", "जमा करें (मैंने सब जाँच लिया)"));
          function syncSubmit() {
            const c = conf.value.trim().toUpperCase();
            const phraseOk = c === "SUBMIT" || c === "जमा" || c === "सबमिट";
            const otpOk = /^\d{4,8}$/.test(otp.value.trim());
            submitBtn.disabled = !(v.passed && otpOk && phraseOk);
          }
          otp.addEventListener("input", syncSubmit);
          conf.addEventListener("input", syncSubmit);
          declBoxes.forEach(function (b) { b.addEventListener("change", syncSubmit); });
          syncSubmit();
          return submitBtn;
        })(),
        el("button", { class: "secondary", onclick: async function () { const x = await api("POST", "/api/forms/" + formId + "/verify"); renderReview(formId, x); } }, t("Re-check", "फिर से जाँचें")),
        el("button", { class: "secondary", onclick: function () { collect(formId); } }, t("Change details", "जानकारी बदलें")),
        S.dev ? el("button", { class: "secondary danger", title: "demo", onclick: async function () { const x = await api("POST", "/api/dev/tamper/" + formId); renderReview(formId, x); } }, icon("flask"), t("Demo: simulate tampering", "डेमो: छेड़छाड़ का अनुकरण")) : null)
    );
  }

  function renderDone(formId, res) {
    S.rerender = null;
    mount(
      el("h1", null, t("Form submitted", "फ़ॉर्म जमा हो गया")),
      el("div", { class: "card" }, el("p", null, t("Acknowledgment number: ", "पावती संख्या: "), el("b", null, res.ack)),
        res.screenshot ? el("p", { class: "mut mask-note" }, icon("shield-check"), " ", t("Sensitive IDs (Aadhaar, PAN, mobile, bank account and OTP) are masked in this preview.", "इस प्रीव्यू में संवेदनशील जानकारी (आधार, पैन, मोबाइल, बैंक खाता और OTP) छिपाई गई है।")) : null,
        res.screenshot ? el("img", { class: "shot", alt: "acknowledgment", src: "data:image/png;base64," + res.screenshot }) : null),
      receiptCard(res.receipt),
      el("button", { class: "primary", onclick: goHome }, t("Back to my roadmap", "मेरे रोडमैप पर वापस")));
  }

  function receiptCard(r) {
    if (!r) return null;
    return el("div", { class: "card" }, el("h3", null, icon("trash"), " " + t("Deletion receipt", "डेटा मिटाने की रसीद")),
      el("p", { class: "mut" }, r.receipt_id + " · " + new Date(r.at).toLocaleString()),
      el("p", null, t("Deleted: ", "मिटाया गया: "), (r.deleted_fields.length ? r.deleted_fields.map(function (k) { return FIELD_META[k] ? L(FIELD_META[k]) : k; }).join(", ") : t("nothing", "कुछ नहीं"))),
      el("p", null, t("Secure browser closed: ", "सुरक्षित ब्राउज़र बंद: "), String(r.browser_contexts_closed)),
      r.vault_key_destroyed ? el("p", null, icon("key"), " " + t("Encryption key destroyed — remaining data is unrecoverable.", "एन्क्रिप्शन कुंजी नष्ट — बचा डेटा वापस नहीं पाया जा सकता।")) : null);
  }

  // Where "Back" goes: the plan dashboard if there is one, otherwise the Filing Desk.
  function goHome() { (S.assess ? renderDashboard : (S.desk ? renderDesk : renderHome))(); }

  // ------------------------------------------------------------ Filing Desk (existing businesses)
  async function renderDesk() {
    S.rerender = renderDesk; S.page = "desk";
    try { await api("POST", "/api/desk/start"); } catch (e) { toast(e.message); return; }
    S.desk = true;
    const data = await api("GET", "/api/desk/filings");
    S.deskFilings = data.filings;
    const q = el("input", { type: "text", maxlength: 300, id: "deskQ", placeholder: t("e.g. I need to file my GST return", "जैसे: मुझे GST रिटर्न भरना है") });
    const out = el("div");
    async function go() {
      if (!q.value.trim()) { q.focus(); return; }
      try {
        const r = await api("POST", "/api/desk/route", { text: q.value.trim() });
        out.textContent = "";
        add(out, [el("div", { class: "card" }, el("p", null, L(r.decision, "explanation_")), why(r.decision)), r.filings.map(filingCard)]);
      } catch (e) { toast(e.message); }
    }
    q.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
    const groups = [
      ["fill", t("Hetu can fill these", "हेतु ये भर सकता है"), function (f) { return f.action === "fill_spec" || f.action === "fill_generic"; }],
      ["guide", t("Hetu guides you through these", "इनमें हेतु मार्गदर्शन करता है"), function (f) { return f.action === "guide"; }],
      ["handoff", t("These need a licensed professional", "इनके लिए लाइसेंसधारी पेशेवर ज़रूरी"), function (f) { return f.action === "handoff"; }],
    ];
    mount(
      el("section", { class: "hero" },
        el("div", { class: "eyebrow" }, t("For businesses that already exist", "पहले से चल रहे व्यवसायों के लिए")),
        el("h1", null, t("Filing desk", "फ़ाइलिंग डेस्क")),
        el("p", null, t("Tell Hetu what you need to file. It checks whether you can file it yourself, fills what it safely can, and tells you when a professional is required.",
          "हेतु को बताइए कि आपको क्या फ़ाइल करना है। वह जाँचता है कि आप इसे स्वयं फ़ाइल कर सकते हैं या नहीं, जो सुरक्षित रूप से भर सकता है वह भरता है, और बताता है कि कब पेशेवर ज़रूरी है।")),
        el("div", { class: "composer" }, q, el("button", { class: "send", "aria-label": t("Continue", "आगे बढ़ें"), onclick: go }, icon("arrow-right")))),
      out,
      el("div", { class: "banner" }, icon("shield-check"), el("span", null,
        t("Practice mode: automated form filling runs on safe sandbox replicas today. Use the Copy-paste guide inside any form to file directly on real Udyam, GST and FSSAI portals.",
          "अभ्यास मोड: स्वचालित फ़ॉर्म भरना अभी सुरक्षित सैंडबॉक्स प्रतियों पर चलता है। असली उद्यम, GST और FSSAI पोर्टल पर सीधे भरने के लिए किसी भी फ़ॉर्म में कॉपी-पेस्ट गाइड खोलें।"))),
      el("div", { class: "card ib", style: "display:flex;gap:var(--s-200);align-items:center" }, icon("calendar"),
        el("div", { style: "flex:1" }, el("b", null, t("Compliance calendar", "अनुपालन कैलेंडर")),
          el("p", { class: "mut", style: "margin:0" }, t("Get your recurring deadlines and add them to your phone calendar.", "अपनी बार-बार आने वाली समय-सीमाएँ पाएँ और फ़ोन कैलेंडर में जोड़ें।"))),
        el("button", { class: "secondary", onclick: renderCalendar }, t("Open", "खोलें"))),
      groups.map(function (g) {
        const fs = S.deskFilings.filter(g[2]);
        return [el("div", { class: "section-h" }, g[1], el("span", { class: "n" }, String(fs.length))), fs.map(filingCard)];
      })
    );
  }

  function filingCard(f) {
    const cls = { self_file: "tag-auto", handoff: "tag-offline", not_allowed: "tag-offline" }[f.class] || "";
    let action;
    if (f.action === "fill_spec") action = el("button", { class: "primary", style: "margin-bottom:0", onclick: function () { startForm(f.form_id); } }, icon("robot"), t("Let Hetu fill this form", "हेतु से फ़ॉर्म भरवाएँ"));
    else if (f.action === "fill_generic") action = el("button", { class: "primary", style: "margin-bottom:0", onclick: function () { renderMapping(f); } }, icon("robot"), t("Let Hetu read and fill this form", "हेतु से यह फ़ॉर्म पढ़वाकर भरवाएँ"));
    else if (f.action === "guide") action = el("button", { class: "secondary", onclick: function () { renderGuide(f); } }, icon("clipboard-text"), t("Show me the steps", "मुझे कदम दिखाएँ"));
    else action = el("button", { class: "secondary", onclick: function () { renderHandoff(f); } }, icon("user-check"), t("Prepare for a professional", "पेशेवर के लिए तैयारी करें"));
    return el("div", { class: "card" },
      el("div", { style: "font-family:var(--display);font-size:20px;line-height:28px" }, L(f)),
      el("span", { class: "chip " + cls }, L(f, "class_")), f.caution ? el("span", { class: "chip tag-approve" }, t("Check carefully: penalties apply", "ध्यान से जाँचें: जुर्माना लग सकता है")) : null,
      el("p", { class: "mut", style: "margin-top:var(--s-100)" }, L(f, "basis_")), sourcesList([f.source]), action);
  }

  function renderGuide(f) {
    S.rerender = function () { renderGuide(f); };
    const steps = (S.lang === "en" ? f.steps_en : (S.lang === "mr" ? f.steps_en.map(function (x, i) { return (S.MR && S.MR[x]) || f.steps_hi[i]; }) : f.steps_hi)) || [];
    mount(el("div", { class: "eyebrow" }, L(f, "class_")), el("h1", null, L(f)),
      el("div", { class: "banner" }, icon("info"), el("span", null, L(f, "basis_"))),
      el("div", { class: "card" }, el("h3", null, t("Steps", "कदम")), el("ol", null, steps.map(function (s) { return el("li", null, s); }))),
      sourcesList([f.source]),
      el("button", { class: "primary", onclick: renderCalendar }, icon("calendar"), t("Add the deadlines to my calendar", "समय-सीमाएँ मेरे कैलेंडर में जोड़ें")),
      el("button", { class: "ghost", onclick: renderDesk }, "← " + t("Back to the filing desk", "फ़ाइलिंग डेस्क पर वापस")));
  }

  function renderHandoff(f) {
    S.rerender = function () { renderHandoff(f); };
    const docs = (S.lang === "en" ? f.docs_en : (S.lang === "mr" ? f.docs_en.map(function (x, i) { return (S.MR && S.MR[x]) || f.docs_hi[i]; }) : f.docs_hi)) || [];
    mount(el("div", { class: "eyebrow" }, L(f, "class_")), el("h1", null, L(f)),
      el("div", { class: "banner amb" }, icon("warning"), el("span", null, L(f, "basis_"))),
      el("div", { class: "card" }, el("h3", null, t("Who can file this", "इसे कौन फ़ाइल कर सकता है")), el("p", null, L(f, "pro_")),
        el("p", { class: "mut" }, t("Hetu does not recommend or sell any provider. Check the professional's registration with their official body.", "हेतु किसी प्रदाता की सिफ़ारिश या बिक्री नहीं करता। पेशेवर का पंजीकरण उनकी आधिकारिक संस्था से जाँचें।"))),
      el("div", { class: "card" }, el("h3", null, t("Your dossier: collect these first", "आपका दस्तावेज़-संग्रह: पहले ये इकट्ठा करें")),
        docs.map(function (d) { return el("label", { style: "display:flex;gap:var(--s-100);align-items:center;margin:var(--s-75) 0" }, el("input", { type: "checkbox", style: "width:22px;height:22px" }), d); })),
      sourcesList([f.source]),
      el("button", { class: "primary", onclick: function () { window.print(); } }, t("Print or save as PDF", "प्रिंट करें या PDF सहेजें")),
      el("button", { class: "ghost", onclick: renderDesk }, "← " + t("Back to the filing desk", "फ़ाइलिंग डेस्क पर वापस")));
  }

  // ---- generic form: discover, confirm mapping, then reuse the normal consent -> details -> fill -> review flow
  async function renderMapping(f) {
    S.rerender = null;
    mount(el("h1", null, L(f)), el("div", { class: "card", "aria-busy": "true" }, el("p", null, t("Hetu is reading the form…", "हेतु फ़ॉर्म पढ़ रहा है…")), el("div", { class: "skel w80" }), el("div", { class: "skel" }), el("div", { class: "skel w60" })));
    let d;
    try { d = await api("POST", "/api/generic/discover", { filing_id: f.id }); } catch (e) { toast(e.message); renderDesk(); return; }
    const selects = {};
    const opts = [["skip", t("Skip — I will fill it myself", "छोड़ें — मैं खुद भरूँगा")]].concat(d.fields.map(function (k) { return [k, FIELD_META[k] ? L(FIELD_META[k]) : k]; }));
    mount(
      el("div", { class: "eyebrow" }, t("Check how Hetu will fill this form", "जाँचें कि हेतु यह फ़ॉर्म कैसे भरेगा")),
      el("h1", null, d.title),
      el("div", { class: "banner" }, icon("shield-check"), el("span", null, t("Hetu read only the field names on this page. Your details have not been used yet.", "हेतु ने इस पेज के केवल फ़ील्ड के नाम पढ़े हैं। आपकी जानकारी अभी इस्तेमाल नहीं हुई।"))),
      el("p", null, L(d.decision, "explanation_")), why(d.decision),
      el("div", { class: "card" }, el("table", { class: "rep" },
        el("thead", null, el("tr", null, el("th", null, t("Field on the form", "फ़ॉर्म का फ़ील्ड")), el("th", null, t("Fill with", "किससे भरें")))),
        el("tbody", null, d.rows.map(function (r) {
          const s = el("select", { "aria-label": r.label }, opts.map(function (o) { return el("option", { value: o[0] }, o[1]); }));
          s.value = r.field || "skip";
          selects[r.selector] = s;
          return el("tr", null, el("td", null, r.label, r.method === "llm_suggestion" ? el("div", { class: "warn" }, t("AI suggestion: please check", "AI सुझाव: कृपया जाँचें")) : null), el("td", null, s));
        })))),
      d.declarations.length ? el("div", { class: "card" }, el("h3", null, t("Declarations you will confirm yourself", "घोषणाएँ जिनकी पुष्टि आप स्वयं करेंगे")),
        d.declarations.map(function (x) { return el("p", { class: "mut" }, "“" + x + "”"); })) : null,
      el("button", { class: "primary", onclick: async function () {
        const mapping = {}; Object.keys(selects).forEach(function (k) { mapping[k] = selects[k].value; });
        try {
          const r = await api("POST", "/api/generic/confirm", { mapping: mapping });
          S.catalog.forms.generic = { title_en: r.title_en, title_hi: r.title_hi, purpose: r.purpose, required: r.required };
          startForm("generic");
        } catch (e) { toast(e.message); }
      } }, t("These matches are correct", "ये मिलान सही हैं")),
      el("button", { class: "ghost", onclick: renderDesk }, "← " + t("Back to the filing desk", "फ़ाइलिंग डेस्क पर वापस")));
  }

  // ---- compliance calendar (rules on the server; .ics built on the device)
  async function renderCalendar() {
    S.rerender = renderCalendar;
    const data = S.deskFilings ? null : await api("GET", "/api/desk/filings");
    const rules = (data || {}).calendar_rules || S.calRules || (await api("GET", "/api/desk/filings")).calendar_rules;
    S.calRules = rules;
    const boxes = {};
    const exp = el("input", { type: "date", id: "fssaiExp" });
    const out = el("div");
    mount(el("h1", null, t("Compliance calendar", "अनुपालन कैलेंडर")),
      el("p", { class: "mut" }, t("Tick what applies to your business.", "जो आपके व्यवसाय पर लागू हो, उस पर टिक करें।")),
      el("div", { class: "card" }, Object.keys(rules).map(function (k) {
        boxes[k] = el("input", { type: "checkbox", style: "width:22px;height:22px;flex:none" });
        return el("label", { style: "display:flex;gap:var(--s-100);align-items:flex-start;margin:var(--s-100) 0" }, boxes[k], el("span", null, L(rules[k])));
      }), el("label", { class: "f", for: "fssaiExp" }, t("FSSAI licence expiry date (if any)", "FSSAI लाइसेंस समाप्ति तिथि (यदि हो)")), exp),
      el("button", { class: "primary", onclick: async function () {
        const items = Object.keys(boxes).filter(function (k) { return boxes[k].checked; });
        try {
          const r = await api("POST", "/api/calendar", { items: items, fssai_expiry: exp.value || null });
          out.textContent = "";
          add(out, [el("div", { class: "card" }, el("p", null, L(r.decision, "explanation_")), why(r.decision)),
            el("div", { class: "card" }, el("table", { class: "rep" }, el("tbody", null, r.events.map(function (ev) {
              return el("tr", null, el("td", null, new Date(ev.date + "T00:00:00").toLocaleDateString()), el("td", null, el("b", null, ev.title), el("div", { class: "mut" }, L(ev, "rule_"))));
            })))),
            r.events.length ? el("button", { class: "primary", onclick: function () { downloadIcs(r.events); } }, icon("calendar"), t("Add to my phone calendar (.ics)", "मेरे फ़ोन कैलेंडर में जोड़ें (.ics)")) : null]);
        } catch (e) { toast(e.message); }
      } }, t("Show my deadlines", "मेरी समय-सीमाएँ दिखाएँ")), out,
      el("button", { class: "ghost", onclick: renderDesk }, "← " + t("Back to the filing desk", "फ़ाइलिंग डेस्क पर वापस")));
  }

  function downloadIcs(events) {
    const esc = function (s) { return String(s).replace(/[\\,;]/g, function (c) { return "\\" + c; }).replace(/\n/g, "\\n"); };
    const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
    const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hetu//Compliance calendar//EN", "CALSCALE:GREGORIAN"];
    events.forEach(function (ev, i) {
      const d = ev.date.replace(/-/g, "");
      lines.push("BEGIN:VEVENT", "UID:hetu-" + d + "-" + i + "@hetu", "DTSTAMP:" + stamp, "DTSTART;VALUE=DATE:" + d,
        "SUMMARY;LANGUAGE=" + S.lang + ":" + esc(exportWord(ev.title) || ev.title), "DESCRIPTION;LANGUAGE=" + S.lang + ":" + esc((exportWord(ev.rule_en) || L(ev, "rule_")) + " " + t("Check the portal for extensions.", "समय बढ़ने की जानकारी पोर्टल पर जाँचें।") + " " + ev.source.url),
        "BEGIN:VALARM", "TRIGGER:-P3D", "ACTION:DISPLAY", "DESCRIPTION:" + esc(exportWord(ev.title) || ev.title), "END:VALARM", "END:VEVENT");
    });
    lines.push("END:VCALENDAR");
    const url = URL.createObjectURL(new Blob([lines.join("\r\n")], { type: "text/calendar" }));
    const a = el("a", { href: url, download: "hetu-deadlines-" + S.lang + ".ics" }); document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 0);
  }

  // ---- business profile saved on THIS device only, encrypted with the user's passcode (PBKDF2 + AES-GCM)
  const PROFILE_KEY = "hetu_profile_v1";
  const PROFILE_EXCLUDE = { aadhaar: true, aadhaar_last4_qr: true };
  async function profileKey(pass, salt) {
    const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pass), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey({ name: "PBKDF2", salt: salt, iterations: 310000, hash: "SHA-256" }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  }
  const b64 = function (u8) { return btoa(String.fromCharCode.apply(null, Array.from(u8))); };
  const unb64 = function (s) { return Uint8Array.from(atob(s), function (c) { return c.charCodeAt(0); }); };
  async function profileSave(pass, data) {
    const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, await profileKey(pass, salt), new TextEncoder().encode(JSON.stringify(data)));
    localStorage.setItem(PROFILE_KEY, JSON.stringify({ v: 1, salt: b64(salt), iv: b64(iv), ct: b64(new Uint8Array(ct)) }));
  }
  async function profileLoad(pass) {
    const raw = JSON.parse(localStorage.getItem(PROFILE_KEY) || "null");
    if (!raw) return {};
    const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(raw.iv) }, await profileKey(pass, unb64(raw.salt)), unb64(raw.ct));
    return JSON.parse(new TextDecoder().decode(pt));
  }
  function profileExists() { return !!localStorage.getItem(PROFILE_KEY); }
  function profileForget() { localStorage.removeItem(PROFILE_KEY); S.profile = null; }

  // ------------------------------------------------------------ privacy & decision log
  async function renderPrivacy() {
    S.rerender = renderPrivacy; S.page = "privacy";
    let p;
    try { p = await api("GET", "/api/privacy"); } catch (e) { toast(e.message); return; }
    mount(
      el("h1", null, t("Your data", "आपका डेटा")),
      el("div", { class: "card ib", style: "display:flex;gap:var(--s-200);align-items:center" }, icon("warning"),
        el("div", { style: "flex:1" }, el("b", null, t("Something wrong?", "कुछ गड़बड़ है?")),
          el("p", { class: "mut", style: "margin:0" }, t("Send a report to the maker of Hetu. Never include ID or bank numbers.", "हेतु के निर्माता को रिपोर्ट भेजें। पहचान या बैंक नंबर कभी न लिखें।"))),
        bugLink("secondary")),
      el("div", { class: "card" }, el("h3", null, t("What we hold right now (masked)", "अभी हमारे पास क्या है (छिपा हुआ)")),
        p.data.length ? el("table", { class: "rep" }, el("tbody", null, p.data.map(function (d) {
          return el("tr", null, el("td", null, FIELD_META[d.field] ? L(FIELD_META[d.field]) : d.field), el("td", null, d.display), el("td", { class: "mut" }, d.source));
        }))) : el("p", null, t("Nothing personal is stored.", "कोई निजी जानकारी नहीं रखी गई है।"))),
      el("div", { class: "card" }, el("h3", null, t("Your consents", "आपकी सहमतियाँ")),
        p.consents.length ? p.consents.map(function (c) {
          return el("div", null, el("p", null, icon(c.active ? "check-circle" : "x-circle"), " ", L(S.catalog.purposes[c.purpose], "title_")),
            c.active ? el("button", { class: "secondary danger", onclick: async function () { const r = await api("POST", "/api/consent/withdraw", { purpose: c.purpose }); toast(t("Withdrawn. Deleted: ", "वापस ली। मिटाया: ") + (r.receipt.deleted_fields.join(", ") || "-")); renderPrivacy(); } }, t("Withdraw", "वापस लें")) : null);
        }) : el("p", null, t("No consents given.", "कोई सहमति नहीं दी गई।"))),
      el("div", { class: "card" }, el("h3", null, t("Saved on this phone", "इस फ़ोन पर सहेजा गया")),
        profileExists() ? el("p", null, t("An encrypted business profile is saved on this phone.", "इस फ़ोन पर एक एन्क्रिप्टेड व्यवसाय प्रोफ़ाइल सहेजी है।")) : null,
        localStorage.getItem(JOURNEY_KEY) ? el("p", null, t("Your journey is saved encrypted on this device until you delete it. Identity documents and form sessions are not saved.", "आपकी यात्रा मिटाने तक इसी डिवाइस पर एन्क्रिप्ट होकर सहेजी जाती है। पहचान दस्तावेज़ और फ़ॉर्म सत्र नहीं सहेजे जाते।")) : null,
        !profileExists() && !ledgerExists() && !localStorage.getItem(JOURNEY_KEY) ? el("p", null, t("Nothing is saved on this phone.", "इस फ़ोन पर कुछ भी सहेजा नहीं है।")) : null,
        profileExists() ? el("button", { class: "secondary danger", onclick: function () { profileForget(); renderPrivacy(); } }, t("Forget it", "इसे भूल जाएँ")) : null,
        ledgerExists() ? el("p", null, t("Your records book (sales and expenses) is saved encrypted on this phone.", "आपका हिसाब (बिक्री और खर्च) इस फ़ोन पर एन्क्रिप्ट करके सहेजा है।")) : null,
        ledgerExists() ? el("button", { class: "secondary danger", onclick: async function () { await ledgerForget(); renderPrivacy(); } }, t("Delete my records book", "मेरा हिसाब मिटाएँ")) : null),
      el("div", { class: "card" }, el("h3", null, t("When data is deleted", "डेटा कब मिटाया जाता है")),
        el("table", { class: "rep" }, el("tbody", null, p.retention.map(function (r) { return el("tr", null, el("td", null, L(r, "data_")), el("td", null, L(r, "rule_"))); })))),
      p.receipts.map(receiptCard),
      el("div", { class: "card" }, el("p", { class: "mut" }, t("Audit log integrity: ", "ऑडिट लॉग की अखंडता: "), p.audit_chain.ok ? t("intact", "सुरक्षित") : t("TAMPERED", "छेड़छाड़"), " (" + p.audit_chain.entries + ")")),
      el("button", { class: "primary", style: "background:#b3261e", onclick: async function () {
        const go = await new Promise(function (resolve) {
          openModal(el("h2", null, t("Delete everything now?", "अभी सब कुछ मिटाएँ?")),
            el("p", null, t("Your answers, details and plan will be erased and the encryption key destroyed. This cannot be undone.", "आपके जवाब, जानकारी और योजना मिट जाएगी और एन्क्रिप्शन कुंजी नष्ट हो जाएगी। यह वापस नहीं होगा।")),
            el("button", { class: "primary danger-solid", id: "confirmDelete", onclick: function () { closeModal(); resolve(true); } }, t("Delete everything", "सब कुछ मिटाएँ")),
            el("button", { class: "secondary", onclick: function () { closeModal(); resolve(false); } }, t("Keep my data", "मेरा डेटा रखें")));
        });
        if (!go) return;
        const r = await api("POST", "/api/delete-all");
        await forgetJourney();
        profileForget();
        await ledgerForget();
        S.answers = {}; S.questions = []; S.profile = null; S.doneTasks = {};
        S.venture = null; S.assess = null; S.ventureInfo = null;
        mount(el("h1", null, icon("trash"), " " + t("Everything deleted", "सब कुछ मिटा दिया गया")), receiptCard(r.receipt),
          el("button", { class: "primary", onclick: function () { S.deleting = false; api("POST", "/api/session").then(renderHome); } }, t("Start again", "फिर से शुरू करें")));
      } }, icon("trash"), " " + t("Delete everything now", "अभी सब कुछ मिटाएँ")));
  }

  function humanAgent(a) {
    const m = {
      form_agent: ["Form filler", "फ़ॉर्म भरने वाला"],
      form_deriver: ["Auto-fill helper", "ऑटो-फ़िल सहायक"],
      verifier: ["Verification check", "जाँचकर्ता"],
      readiness: ["Readiness check", "तैयारी जाँच"],
      readiness_assessor: ["Readiness check", "तैयारी जाँच"],
      task_classifier: ["Plan builder", "योजना निर्माता"],
      schemes: ["Scheme finder", "योजना खोजक"],
      scheme_checker: ["Scheme finder", "योजना खोजक"],
      reality_lens: ["Starter pack estimate", "स्टार्टर पैक अनुमान"],
      starter_kit: ["Shopping list", "ख़रीदारी सूची"],
      registration_rules: ["Licence rules", "लाइसेंस नियम"],
      filing_router: ["Filing checker", "फ़ाइलिंग जाँचकर्ता"],
      compliance_calendar: ["Compliance calendar", "अनुपालन कैलेंडर"],
      generic_form_mapper: ["Form field mapper", "फ़ॉर्म फ़ील्ड मिलान"],
      document_agent: ["Document reader", "दस्तावेज़ वाचक"],
      demand_test: ["Demand test", "माँग जाँच"],
      catalogue_planner: ["Catalogue planner", "किताब सूची नियोजक"],
      rate_card: ["Rate card", "रेट कार्ड"],
      writer: ["Launch writer", "शुरुआत लेखन"],
      copilot_orchestrator: ["Copilot", "सहपायलट"],
      planner: ["Business plan calculator", "व्यापार योजना कैलकुलेटर"],
      generator: ["Plan tool", "योजना उपकरण"],
      advisor: ["Advisor", "सलाहकार"],
      intake: ["Business idea check", "व्यवसाय विचार जाँच"],
      user: ["You", "आप"],
    }[a];
    return m ? t(m[0], m[1]) : a;
  }
  function humanDecision(text) {
    if (!text) return "";
    return String(text)
      .replace(/\bpre_submit verification:\s*PASS\b/gi, t("Final check before submit: Passed", "जमा करने से पहले अंतिम जाँच: पास"))
      .replace(/\bpre_submit verification:\s*BLOCK(?:ED)?\b/gi, t("Final check before submit: Blocked", "जमा करने से पहले अंतिम जाँच: रोका गया"))
      .replace(/\bafter_fill verification:\s*PASS\b/gi, t("Check after filling: Passed", "भरने के बाद जाँच: पास"))
      .replace(/\bafter_fill verification:\s*BLOCK(?:ED)?\b/gi, t("Check after filling: Blocked", "भरने के बाद जाँच: रोका गया"))
      .replace(/\bmanual_recheck verification:\s*PASS\b/gi, t("Manual re-check: Passed", "मैनुअल पुनः जाँच: पास"))
      .replace(/\bmanual_recheck verification:\s*BLOCK(?:ED)?\b/gi, t("Manual re-check: Blocked", "मैनुअल पुनः जाँच: रोका गया"))
      .replace(/\bpre_submit\b/g, t("Final check before submit", "जमा करने से पहले अंतिम जाँच"))
      .replace(/\bafter_fill\b/g, t("Check after filling", "भरने के बाद जाँच"))
      .replace(/\bmanual_recheck\b/g, t("Manual re-check", "मैनुअल पुनः जाँच"))
      .replace(/\budyam\b/g, "Udyam")
      .replace(/\bfssai\b/g, "FSSAI")
      .replace(/\bgst\b/g, "GST")
      .replace(/\bdpiit\b/g, "DPIIT")
      .replace(/\bcopyright\b/g, "Copyright");
  }
  function isRoutineDerive(x) {
    return x.agent === "form_deriver" && /:\s*0 fields worked out by Hetu\b/i.test(x.decision || "");
  }

  async function renderTimeline() {
    S.rerender = renderTimeline; S.page = "why";
    const all = (await api("GET", "/api/decisions")).decisions;
    const meaningful = all.filter(function (x) { return !isRoutineDerive(x); });
    const hiddenCount = all.length - meaningful.length;
    const shown = S.showAllDecisions ? all : meaningful;
    const toggleBtn = hiddenCount > 0 ? el("button", { class: "secondary", style: "margin-bottom:12px", onclick: function () { S.showAllDecisions = !S.showAllDecisions; renderTimeline(); } },
      S.showAllDecisions ? t("Hide routine checks", "सामान्य जाँचें छिपाएँ") : (t("Show all raw entries", "सभी एंट्री दिखाएँ") + " (+" + hiddenCount + ")")) : null;
    mount(el("h1", null, t("Every decision, explained", "हर फ़ैसला, कारण सहित")),
      el("p", { class: "mut" }, t("Everything Hetu decided or did, in order. Tap any item to see why.", "हेतु ने जो भी तय किया या किया, क्रम से। कारण देखने के लिए टैप करें।")),
      toggleBtn,
      shown.length ? shown.slice().reverse().map(function (x) {
        return el("div", { class: "card" }, el("p", { class: "mut" }, new Date(x.timestamp).toLocaleTimeString() + " · " + humanAgent(x.agent)), el("b", null, humanDecision(x.decision)), why(x));
      }) : el("div", { class: "card empty" }, icon("clipboard-text"),
        el("h2", null, t("Nothing decided yet", "अभी कोई फ़ैसला नहीं")),
        el("p", { class: "mut" }, t("Start your plan and every decision Hetu makes will appear here with its reason.", "अपनी योजना शुरू करें, और हेतु का हर फ़ैसला कारण सहित यहाँ दिखेगा।")),
        el("button", { class: "primary inline", onclick: renderHome }, t("Start my free plan", "मेरी मुफ़्त योजना शुरू करें"))));
  }

  async function renderOffline(showRecords) {
    S.offline = true;
    S.rerender = function () { renderOffline(showRecords); };
    try { S.MR = await (await fetch("/i18n/mr.json")).json(); } catch (e) { S.MR = S.MR || {}; }
    try { S.exportLocales = await (await fetch("/i18n/downloads.json")).json(); } catch (e) { S.exportLocales = S.exportLocales || {}; }
    try {
      const saved = await loadJourney();
      if (saved) { S.assess = saved.snapshot; S.venture = saved.venture; S.ventureInfo = saved.ventureInfo; S.savedTools = saved.tools || {}; S.savedExports = saved.exports || {}; if (!S.langTouched) document.getElementById("langSel").value = saved.lang || "en"; }
    } catch (e) { /* keep the offline records book available if the saved journey is damaged */ }
    S.lang = document.getElementById("langSel").value;
    applyLang();
    document.getElementById("langSel").onchange = function () { S.langTouched = true; renderOffline(showRecords); };
    document.getElementById("homeBtn").onclick = function () { renderOffline(false); };
    mount(el("h1", null, t("Offline access", "ऑफ़लाइन उपयोग")),
      el("p", null, t("Hetu cannot reach the server. You can still use the records book saved on this device. Forms and online advice need a connection.", "हेतु सर्वर से जुड़ नहीं पा रहा। इस डिवाइस पर सहेजा हिसाब इस्तेमाल कर सकते हैं। फ़ॉर्म और ऑनलाइन सलाह के लिए कनेक्शन चाहिए।")),
      el("button", { class: "primary", onclick: function () { location.reload(); } }, t("Reconnect", "फिर जुड़ें")),
      el("button", { class: "secondary", onclick: function () { renderOffline(true); } }, t("Open local records", "स्थानीय हिसाब खोलें")),
      S.assess ? el("details", null, el("summary", null, t("Saved information", "सहेजी जानकारी")), savedInformation()) : null,
      showRecords ? ledgerView() : null);
  }
  boot().catch(function () { renderOffline(false); });
})();
