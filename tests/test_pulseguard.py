"""Tests for PulseGuard deterministic X-Ray, Cerebras client helpers, and ASGI API endpoints."""

from __future__ import annotations

import asyncio

import httpx

from backend.app import app
from backend.cerebras_client import (
    CerebrasClient,
    InferenceResult,
    _openai_messages_to_gemini,
    detect_provider,
    extract_json_object,
    pick_best_models,
)
from backend.xray import (
    _hostname_is_safe_to_probe,
    extract_iocs,
    inspect_url_heuristics,
    parse_upi_uri,
)


async def _request(method: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        return await ac.request(method, path, **kwargs)


def test_parse_upi_uri_flags_outgoing_pay_trap():
    res = parse_upi_uri("upi://pay?pa=scam@okaxis&pn=Refund&am=4999&cu=INR&mode=02")
    assert res["payee_vpa"] == "scam@okaxis"
    assert res["amount"] == "4999"
    assert res["risk_score"] >= 80
    assert any("OUTGOING PAYMENT" in w for w in res["warnings"])


def test_url_heuristics_catches_spoof_and_allows_official():
    bad = inspect_url_heuristics("https://hdfc-kyc-reward-verify.xyz/login")
    assert bad["spoofed_brand"] == "hdfc"
    assert bad["heuristic_score"] >= 70

    good = inspect_url_heuristics("https://www.hdfcbank.com/personal/ways-to-bank")
    assert good["spoofed_brand"] is None
    assert good["heuristic_score"] == 0


def test_ssrf_guard_blocks_private_hosts():
    assert _hostname_is_safe_to_probe("localhost") is False
    assert _hostname_is_safe_to_probe("127.0.0.1") is False
    assert _hostname_is_safe_to_probe("192.168.1.10") is False


def test_extract_iocs_separates_upi_and_email():
    text = (
        "Send Rs 5000 to verify99@okicici or email support@fakebank.com, "
        "call +91 9876543210, IFSC SBIN0001234, link https://bit.ly/fake123"
    )
    iocs = extract_iocs(text)
    assert "verify99@okicici" in iocs["upi_ids"]
    assert "support@fakebank.com" not in iocs["upi_ids"]
    assert "support@fakebank.com" in iocs["emails"]
    assert "SBIN0001234" in iocs["ifsc_codes"]
    assert any("9876543210" in p for p in iocs["phone_numbers"])
    assert "https://bit.ly/fake123" in iocs["urls"]


def test_extract_json_object_handles_fences():
    raw = '```json\n{"risk_score": 88, "verdict": "HIGH_RISK_SCAM"}\n```'
    parsed = extract_json_object(raw)
    assert parsed["risk_score"] == 88
    assert parsed["verdict"] == "HIGH_RISK_SCAM"


def test_pick_best_models():
    picked = pick_best_models(["llama3.1-8b", "qwen-3.8-27b", "gpt-oss-120b"], "gpt-oss-120b", "qwen-3.8-27b")
    assert picked["text_model"] == "gpt-oss-120b"
    assert picked["vision_model"] == "qwen-3.8-27b"


def test_health_and_scenarios_endpoints():
    async def run():
        r0 = await _request("GET", "/")
        assert r0.status_code == 200
        assert "PulseGuard" in r0.text

        r1 = await _request("GET", "/api/health")
        assert r1.status_code == 200
        assert r1.json()["status"] == "ok"

        r2 = await _request("GET", "/api/scenarios")
        assert r2.status_code == 200
        body = r2.json()
        assert len(body["call_scenarios"]) >= 4
        assert len(body["message_presets"]) >= 4
        assert len(body["decoy_personas"]) >= 3

    asyncio.run(run())


def test_call_analyze_simulated_and_mocked_live(monkeypatch):
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)

    async def run():
        r_sim = await _request(
            "POST",
            "/api/call/analyze",
            json={
                "transcript": [
                    {"speaker": "Caller", "text": "You are under Digital Arrest, join Skype and pay RBI escrow via UPI!"}
                ],
                "language": "english",
            },
        )
        assert r_sim.status_code == 200
        data_sim = r_sim.json()
        assert data_sim["risk_score"] >= 90
        assert data_sim["verdict"] == "HIGH_RISK_SCAM"
        assert len(data_sim["fact_checks"]) >= 1
        assert len(data_sim["trap_questions"]) >= 1

        async def fake_chat_completion(self, messages, **kwargs):
            return InferenceResult(
                content='{"risk_score": 91, "verdict": "HIGH_RISK_SCAM", "scam_type": "Fake Police", '
                '"summary": "Fake arrest claim.", "manipulation_axes": {"urgency": 90, "fear_coercion": 95, '
                '"authority_spoofing": 92, "secrecy_isolation": 80, "off_platform_shift": 70, "financial_access_bait": 85}, '
                '"fact_checks": [{"claim": "Digital Arrest", "status": "FALSE", "reality": "No such law."}], '
                '"trap_questions": ["Share your SHO name and station chowk."], "early_grooming_alert": ""}',
                model="gpt-oss-120b",
                latency_ms=142.5,
                completion_tokens=180,
                prompt_tokens=240,
                tokens_per_sec=1950.0,
            )

        monkeypatch.setattr(CerebrasClient, "chat_completion", fake_chat_completion)
        r_live = await _request(
            "POST",
            "/api/call/analyze",
            headers={"X-Cerebras-Api-Key": "csk-test-fake-key"},
            json={"transcript": [{"speaker": "Caller", "text": "Transfer now!"}]},
        )
        assert r_live.status_code == 200
        live_data = r_live.json()
        assert live_data["telemetry"]["mode"] == "live_cerebras"
        assert live_data["telemetry"]["tokens_per_sec"] == 1950.0

    asyncio.run(run())


def test_xray_and_decoy_endpoints(monkeypatch):
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)

    async def run():
        r_xray = await _request(
            "POST",
            "/api/xray/analyze",
            json={"text": "Claim refund: upi://pay?pa=desk@okaxis&am=2000&mode=02"},
        )
        assert r_xray.status_code == 200
        assert r_xray.json()["risk_score"] >= 75

        r_decoy = await _request(
            "POST",
            "/api/decoy/reply",
            json={
                "persona_id": "sharma_uncle",
                "history": [{"role": "user", "content": "Send money to fraudster@okicici or call +91 9811223344"}],
            },
        )
        assert r_decoy.status_code == 200
        decoy_data = r_decoy.json()
        assert "reply" in decoy_data and len(decoy_data["reply"]) > 5
        assert "fraudster@okicici" in decoy_data["iocs"]["upi_ids"]

    asyncio.run(run())


def test_vercel_api_handler(monkeypatch):
    import json
    from api.index import handle_api_request

    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    st, raw = handle_api_request("GET", "/api/health", b"", {})
    assert st == 200
    assert json.loads(raw)["status"] == "ok"

    st2, raw2 = handle_api_request("GET", "/api?route=/api/scenarios", b"", {})
    assert st2 == 200
    assert len(json.loads(raw2)["call_scenarios"]) >= 4

    st3, raw3 = handle_api_request(
        "POST",
        "/api/call/analyze",
        json.dumps({"transcript": [{"speaker": "Caller", "text": "Digital Arrest on Skype!"}]}).encode("utf-8"),
        {},
    )
    assert st3 == 200
    assert json.loads(raw3)["verdict"] == "HIGH_RISK_SCAM"


def test_gemini_provider_detection_and_payload_conversion():
    assert detect_provider("csk-abc123") == "cerebras"
    assert detect_provider("AIzaSyFakeKey") == "gemini"
    assert detect_provider("AQ.Ab8RN6FakeKey") == "gemini"

    sys_txt, contents = _openai_messages_to_gemini([
        {"role": "system", "content": "Be concise."},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Inspect"},
                {"type": "image_url", "image_url": {"url": "data:audio/webm;codecs=opus;base64,AAAA"}},
            ],
        },
        {"role": "assistant", "content": "Checked."},
    ])
    assert sys_txt == "Be concise."
    assert len(contents) == 2
    assert contents[0]["role"] == "user"
    assert contents[0]["parts"][1]["inlineData"]["mimeType"] == "audio/webm"
    assert contents[1]["role"] == "model"


def test_call_audio_endpoint_without_gemini(monkeypatch):
    import json
    from api.index import handle_api_request

    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    st, raw = handle_api_request(
        "POST",
        "/api/call/audio",
        json.dumps({"audio_data_url": "data:audio/webm;codecs=opus;base64,AAAA1234567890AAAA"}).encode("utf-8"),
        {},
    )
    assert st == 200
    body = json.loads(raw)
    assert body["unsupported"] is True
    assert body["transcript"] == ""


def test_health_auto_detects_gemini_env(monkeypatch):
    import json
    from api.index import handle_api_request

    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFakeTestKey")
    st, raw = handle_api_request("GET", "/api/health", b"", {})
    assert st == 200
    body = json.loads(raw)
    assert body["active_provider"] == "gemini"
    assert body["default_text_model"] == "gemini-3.5-flash-lite"
