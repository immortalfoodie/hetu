"""Gemini (LLM) and Gnani (voice) integrations, tested with the network replaced by recorders."""
import io
import json
import struct
import urllib.error

import pytest

from app import config, llm, voice
from app.security.pii import find_pii
from app.validators import verhoeff_digit
from test_e2e import Client

AADHAAR = "23456789012" + verhoeff_digit("23456789012")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["venture", "reason"],
          "properties": {"venture": {"type": "string", "enum": ["dairy", "ecommerce", "other"]}, "reason": {"type": "string"}}}


@pytest.fixture(autouse=True)
def approved_mock_provider_calls():
    from app.security.cloud import AI_ALLOWED, VOICE_ALLOWED
    ai = AI_ALLOWED.set(True)
    speech = VOICE_ALLOWED.set(True)
    yield
    AI_ALLOWED.reset(ai)
    VOICE_ALLOWED.reset(speech)


def _wav(seconds=0.2, rate=16000):
    n = int(seconds * rate)
    return (b"RIFF" + struct.pack("<I", 36 + n * 2) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", n * 2) + b"\x00\x00" * n)


# ---------------------------------------------------------------- Gemini
def test_provider_auto_selection(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "auto"); monkeypatch.setattr(config, "LLM_PROVIDER", "auto")
    for k in ["GEMINI_API_KEY", "GEMINI_API_KEYS"] + [f"GEMINI_API_KEY_{i}" for i in range(1, 21)]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert llm.provider() == "off"                                                   # Claude is no longer used
    monkeypatch.setenv("GEMINI_API_KEY", "y"); assert llm.provider() == "gemini"


def test_gemini_request_is_pii_free_and_validated(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "auto"); monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key"); monkeypatch.setattr(llm, "_disabled_reason", None)
    sent = []

    def fake(url, headers, body, timeout=30.0):
        sent.append((url, headers, json.dumps(body)))
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"venture": "dairy", "reason": "cows"})}]}, "finishReason": "STOP"}]}
    monkeypatch.setattr(llm, "_http_post", fake)
    out = llm.structured_call("sys", f"I am Ramesh Kumar, aadhaar {AADHAAR}, pan ABCPK1234F, want cows", SCHEMA, ["Ramesh Kumar"])
    assert out == {"venture": "dairy", "reason": "cows"}
    url, headers, body = sent[0]
    assert ":generateContent" in url and config.GEMINI_MODEL in url and headers["x-goog-api-key"] == "test-key"
    assert find_pii(body) == [] and "Ramesh" not in body and "test-key" not in body
    assert '"responseJsonSchema"' in body


def test_gemini_rejects_off_schema_answers_and_falls_back_on_400(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "auto"); monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.setattr(llm, "_disabled_reason", None)
    monkeypatch.setattr(llm, "_http_post", lambda *a, **k: {"candidates": [{"content": {"parts": [{"text": '{"venture": "rocket", "reason": "x"}'}]}}]})
    assert llm.structured_call("s", "u", SCHEMA) is None                                   # enum violated -> discarded
    calls = []

    def flaky(url, headers, body, timeout=30.0):
        calls.append(body)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 400, "bad", {}, io.BytesIO(b"{}"))
        return {"candidates": [{"content": {"parts": [{"text": '{"venture": "other", "reason": "y"}'}]}}]}
    monkeypatch.setattr(llm, "_http_post", flaky)
    assert llm.structured_call("s", "u", SCHEMA) == {"venture": "other", "reason": "y"}
    assert "responseJsonSchema" not in calls[1]["generationConfig"]


def test_gemini_bad_key_disables_cleanly(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "auto"); monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "wrong"); monkeypatch.setattr(llm, "_disabled_reason", None)

    def denied(url, headers, body, timeout=30.0):
        raise urllib.error.HTTPError(url, 403, "forbidden", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr(llm, "_http_post", denied)
    assert llm.structured_call("s", "u", SCHEMA) is None and llm.status()["enabled"] is False
    monkeypatch.setattr(llm, "_disabled_reason", None)


def _ok(text='{"venture": "dairy", "reason": "r"}'):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}


def test_gemini_rotates_keys_on_rate_limit_and_skips_bad_keys(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "auto"); monkeypatch.setattr(config, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm, "_disabled_reason", None); monkeypatch.setattr(llm, "_key_state", {})
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEYS", "k-limited, k-bad ,k-good")
    monkeypatch.setenv("GEMINI_API_KEY_2", "k-good")                                # duplicates are ignored
    assert llm.gemini_keys() == ["k-limited", "k-bad", "k-good"]
    used = []

    def post(url, headers, body, timeout=30.0):
        k = headers["x-goog-api-key"]; used.append(k)
        if k == "k-limited":
            raise urllib.error.HTTPError(url, 429, "quota", {}, io.BytesIO(b"{}"))
        if k == "k-bad":
            raise urllib.error.HTTPError(url, 400, "bad", {}, io.BytesIO(b'{"error":{"details":[{"reason":"API_KEY_INVALID"}]}}'))
        return _ok()
    monkeypatch.setattr(llm, "_http_post", post)
    assert llm.structured_call("s", "u", SCHEMA) == {"venture": "dairy", "reason": "r"}
    assert used == ["k-limited", "k-bad", "k-good"]
    used.clear()
    assert llm.structured_call("s", "u", SCHEMA) is not None
    assert used == ["k-good"]                                                        # resting / rejected keys are skipped
    st = llm.status()
    assert st["enabled"] and st["keys"] == 3 and st["keys_ready"] == 1 and "k-good" not in json.dumps(st)


def test_gemini_falls_back_to_lighter_model_when_all_keys_rate_limited(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "auto"); monkeypatch.setattr(config, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm, "_disabled_reason", None); monkeypatch.setattr(llm, "_key_state", {})
    monkeypatch.setenv("GEMINI_API_KEYS", "a,b"); monkeypatch.delenv("HETU_GEMINI_FALLBACK_MODELS", raising=False)
    urls = []

    def post(url, headers, body, timeout=30.0):
        urls.append(url)
        if config.GEMINI_MODEL + ":" in url:
            raise urllib.error.HTTPError(url, 429, "quota", {}, io.BytesIO(b"{}"))
        return _ok()
    monkeypatch.setattr(llm, "_http_post", post)
    assert llm.structured_call("s", "u", SCHEMA) is not None
    assert sum(config.GEMINI_MODEL + ":" in u for u in urls) == 2 and llm.DEFAULT_FALLBACK_MODELS[0] + ":" in urls[-1]


# ---------------------------------------------------------------- Gnani
def test_gnani_stt_request_shape(monkeypatch):
    monkeypatch.setenv("GNANI_API_KEY", "gk")
    seen = {}

    def fake(req, timeout=30.0):
        seen["url"], seen["headers"], seen["data"] = req.full_url, dict(req.headers), req.data
        return "application/json", json.dumps({"transcript": "मला डेअरी सुरू करायची आहे"}).encode()
    monkeypatch.setattr(voice, "_send", fake)
    assert voice.transcribe(_wav(), "mr") == "मला डेअरी सुरू करायची आहे"
    assert seen["url"].endswith("/stt/v3") and seen["headers"]["X-api-key-id"] == "gk"
    assert b'name="language_code"\r\n\r\nmr-IN' in seen["data"] and b'name="audio_file"' in seen["data"]
    with pytest.raises(voice.VoiceError):
        voice.transcribe(b"not a wav file", "hi")


def test_gnani_tts_redacts_before_sending(monkeypatch):
    monkeypatch.setenv("GNANI_API_KEY", "gk")
    seen = {}
    monkeypatch.setattr(voice, "_send", lambda req, timeout=30.0: (seen.setdefault("body", req.data), ("audio/wav", _wav()))[1])
    audio = voice.synthesize(f"Your PAN ABCPK1234F and aadhaar {AADHAAR} are saved", "hi")
    body = seen["body"].decode()
    assert audio.startswith(b"RIFF") and "ABCPK1234F" not in body and AADHAAR not in body and '"hi-IN"' in body


def test_voice_api_endpoints(server, monkeypatch):
    c = Client(); c.call("POST", "/api/session")
    c.call("POST", "/api/consent", {"purpose": "cloud_voice"})
    monkeypatch.delenv("GNANI_API_KEY", raising=False)
    assert c.call("POST", "/api/voice/tts", {"text": "hello"})[0] == 503                 # not configured -> browser voice
    monkeypatch.setenv("GNANI_API_KEY", "gk")
    monkeypatch.setattr(voice, "_send", lambda req, timeout=30.0: ("application/json", b'{"transcript": "dairy farm"}'))
    import urllib.request
    def post(body, ctype):
        req = urllib.request.Request(config.BASE_URL + "/api/voice/stt", data=body, method="POST", headers={"Content-Type": ctype})
        try:
            with c.opener.open(req, timeout=15) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, None
    assert post(_wav(), "audio/wav") == (200, {"text": "dairy farm"})
    assert post(_wav(), "audio/webm")[0] == 415
    try:
        assert post(_wav(seconds=40), "audio/wav")[0] == 413                             # over the 30 s limit
    except (ConnectionResetError, ConnectionAbortedError, urllib.error.URLError):
        pass
    _, sess = c.call("POST", "/api/session")
    assert sess["voice"] is True
