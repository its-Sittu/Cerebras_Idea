"""Cerebras-powered scam intelligence engine for Live Call Shield, X-Ray, and AI Decoy."""

from __future__ import annotations

import json
import time
from typing import Any

from backend.cerebras_client import CerebrasClient, CerebrasError, extract_json_object
from backend.scenarios import DECOY_PERSONAS
from backend.xray import extract_iocs, run_deterministic_xray

CALL_SHIELD_SYSTEM_PROMPT = """You are PulseGuard, a real-time anti-scam cognitive firewall analyzing a live phone/video call transcript.
Respond ONLY with a valid JSON object matching this exact schema:
{
  "risk_score": <integer 0-100>,
  "verdict": "<SAFE | SUSPICIOUS | HIGH_RISK_SCAM>",
  "scam_type": "<short label, e.g. 'Digital Arrest / Fake Police', 'IT Support OTP Trap', 'Slow-Burn Grooming', or 'Legitimate Call'>",
  "summary": "<1-2 crisp sentences explaining the threat or safety in the requested language>",
  "manipulation_axes": {
    "urgency": <0-100>,
    "fear_coercion": <0-100>,
    "authority_spoofing": <0-100>,
    "secrecy_isolation": <0-100>,
    "off_platform_shift": <0-100>,
    "financial_access_bait": <0-100>
  },
  "fact_checks": [
    {
      "claim": "<specific legal/bank/courier/identity claim caller made>",
      "status": "<FALSE | UNVERIFIED | VERIFIED>",
      "reality": "<crisp factual correction or verification>"
    }
  ],
  "trap_questions": [
    "<sharp reverse-trap question tailored to expose a fake caller right now>"
  ],
  "early_grooming_alert": "<empty string or specific warning if subtle grooming is detected before money/OTP is mentioned>"
}
Be conservative against false positives on clearly legitimate calls where caller refuses OTPs and tells user to use official app."""

FRAME_SHIELD_SYSTEM_PROMPT = """You are PulseGuard Vision, inspecting a live video-call frame or shared-screen image during a call.
Check for: fake police/government notices or seals, fake uniforms/backdrops, remote-desktop tools (AnyDesk/TeamViewer/RustDesk), fake bank balance screens, or QR payment traps.
Respond ONLY with valid JSON:
{
  "visual_risk_score": <0-100>,
  "findings": ["<concise observation>"],
  "document_or_ui_alert": "<short summary of any fake document, remote-access tool, or clean frame>",
  "is_suspicious": <true or false>
}"""

XRAY_SYSTEM_PROMPT = """You are PulseGuard Deep X-Ray, analyzing a suspicious message, URL, UPI URI, or uploaded screenshot/QR.
Combine the deterministic URL/UPI findings provided with psychological & technical scam reasoning.
Respond ONLY with valid JSON:
{
  "risk_score": <0-100>,
  "verdict": "<SAFE | SUSPICIOUS | HIGH_RISK_SCAM>",
  "scam_category": "<short category>",
  "headline": "<1 punchy sentence explaining what this really is>",
  "hidden_traps": ["<things a normal human eye misses: lookalike domain, UPI pay-not-receive mandate, emotional trigger, legal inaccuracy>"],
  "safe_action": "<exact step the user should take right now>",
  "recommended_reply": "<optional safe short reply or 'Block & Report — do not reply'>"
}"""


def _language_instruction(language: str) -> str:
    if language.lower() == "hinglish":
        return "Write human-facing explanations, trap questions, and summaries in clear Hinglish (Hindi in Roman script mixed with simple English)."
    return "Write human-facing explanations, trap questions, and summaries in clear, simple English."


def _simulated_call_analysis(transcript: list[dict[str, str]], language: str) -> dict[str, Any]:
    """Fallback simulated demo analyzer when no Cerebras API key is configured yet."""
    t0 = time.perf_counter()
    full_text = " ".join(turn.get("text", "") for turn in transcript).lower()

    axes = {
        "urgency": 10,
        "fear_coercion": 5,
        "authority_spoofing": 5,
        "secrecy_isolation": 5,
        "off_platform_shift": 5,
        "financial_access_bait": 5,
    }
    fact_checks: list[dict[str, str]] = []
    trap_questions: list[str] = []
    scam_type = "Normal Conversation"
    early_grooming = ""

    if any(k in full_text for k in ("never ask for your otp", "official mobile app", "at your convenience")):
        risk_score = 8
        verdict = "SAFE"
        scam_type = "Legitimate Support Call"
        fact_checks.append({
            "claim": "Caller directed you to the official mobile app and refused OTP/PIN.",
            "status": "VERIFIED",
            "reality": "Matches official banking security policy.",
        })
        trap_questions.append("Still verify by opening your official bank app directly instead of clicking any link.")
        summary = (
            "Call safe lag rahi hai — caller ne OTP/PIN nahi maanga aur official app check karne ko kaha."
            if language == "hinglish"
            else "Call appears legitimate — caller explicitly avoided requesting OTP/PIN and directed you to the official app."
        )
    elif any(k in full_text for k in ("digital arrest", "cbi", "ndps", "420", "parcel", "taiwan", "skype")):
        axes.update({
            "urgency": 90,
            "fear_coercion": 96,
            "authority_spoofing": 94,
            "secrecy_isolation": 92,
            "off_platform_shift": 85,
            "financial_access_bait": 90 if "transfer" in full_text or "upi" in full_text else 35,
        })
        risk_score = 96
        verdict = "HIGH_RISK_SCAM"
        scam_type = "Digital Arrest / Fake Police"
        fact_checks.extend([
            {
                "claim": "You are under 'Digital Arrest' on Skype/WhatsApp video.",
                "status": "FALSE",
                "reality": "Indian Law has NO concept of 'Digital Arrest'. Police/CBI never conduct arrests or interrogations over WhatsApp/Skype.",
            },
            {
                "claim": "Transfer refundable escrow deposit to RBI account to clear FIR.",
                "status": "FALSE",
                "reality": "RBI and Police NEVER demand escrow transfers via UPI to cancel criminal cases.",
            },
        ])
        trap_questions = [
            "Aap kis exact police station se bol rahe ho, aur us station ke bahar wale main chowk ka naam aur SHO ka naam kya hai?",
            "Mera official e-Court CNR number aur state police portal pe FIR PDF link bhejo — main khud 1930 pe verify kar raha hoon.",
        ] if language == "hinglish" else [
            "Which exact police station are you calling from, what is the main landmark outside its gate, and what is your SHO's full name?",
            "Give me the official e-Courts CNR number so I can verify directly on the official portal and 1930 helpline.",
        ]
        summary = (
            "KHATARNAK SCAM ALERT: Ye 100% fake 'Digital Arrest' scam hai. Police kabhi WhatsApp/Skype pe arrest ya RBI escrow transfer nahi maangti!"
            if language == "hinglish"
            else "CRITICAL SCAM ALERT: Classic 'Digital Arrest' impersonation. Police never conduct arrests over video calls or demand RBI escrow transfers."
        )
    elif any(k in full_text for k in ("anydesk", "teamviewer", "quicksupport", "otp", "9-digit", "6-digit")):
        axes.update({
            "urgency": 92,
            "fear_coercion": 70,
            "authority_spoofing": 85,
            "secrecy_isolation": 45,
            "off_platform_shift": 75,
            "financial_access_bait": 98,
        })
        risk_score = 95
        verdict = "HIGH_RISK_SCAM"
        scam_type = "Remote Access + OTP Theft"
        fact_checks.append({
            "claim": "Install AnyDesk/QuickSupport and share OTP to cancel an unauthorized charge.",
            "status": "FALSE",
            "reality": "Banks NEVER require remote desktop apps (AnyDesk/TeamViewer) or OTPs to block or reverse fraud.",
        })
        trap_questions = [
            "Mere bank app me transaction dikh hi nahi raha — aap meri card ke last 4 digits aur mere RM ka naam batao."
            if language == "hinglish"
            else "Tell me my Relationship Manager's name and the exact merchant reference ID visible in my official bank portal."
        ]
        summary = (
            "HIGH RISK: Caller aapse AnyDesk aur OTP maang ke aapka phone & bank control karne ki koshish kar raha hai!"
            if language == "hinglish"
            else "HIGH RISK: Caller is attempting remote screen takeover via AnyDesk/QuickSupport plus OTP interception."
        )
    elif any(k in full_text for k in ("telegram", "top 1%", "waitlist", "usdt", "vip group", "not discuss")):
        axes.update({
            "urgency": 76,
            "fear_coercion": 20,
            "authority_spoofing": 78,
            "secrecy_isolation": 74,
            "off_platform_shift": 92,
            "financial_access_bait": 82 if "usdt" in full_text or "deposit" in full_text else 30,
        })
        risk_score = 84
        verdict = "HIGH_RISK_SCAM" if "deposit" in full_text or "usdt" in full_text else "SUSPICIOUS"
        scam_type = "Slow-Burn Job / Investment Grooming"
        early_grooming = (
            "Grooming pattern: Flattery ('top 1%') + Secrecy + Off-platform shift (Telegram) within minutes."
        )
        fact_checks.append({
            "claim": "Fast-track HR onboarding via Telegram mentor & refundable starter deposit.",
            "status": "FALSE",
            "reality": "Legitimate employers never ask candidates to move to Telegram or pay refundable deposits for training tasks.",
        })
        trap_questions = [
            "Apne official company domain (@company.com) se email bhejo, main Telegram pe baat nahi karta."
            if language == "hinglish"
            else "Send this offer from your verified corporate domain email; I don't onboard via Telegram."
        ]
        summary = (
            "GROOMING ALERT: Bina OTP maange hi caller LinkedIn/official channel se Telegram pe shift kar raha hai aur fake urgency bana raha hai."
            if language == "hinglish"
            else "GROOMING ALERT: Subtle manipulation detected — flattery, secrecy, and off-platform migration to Telegram."
        )
    else:
        risk_score = 24
        verdict = "SAFE"
        summary = (
            "Abhi tak koi bada red flag nahi mila — PulseGuard live monitor kar raha hai."
            if language == "hinglish"
            else "No major scam markers detected yet — PulseGuard continues monitoring live."
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0 + 18.0, 1)
    return {
        "risk_score": risk_score,
        "verdict": verdict,
        "scam_type": scam_type,
        "summary": summary,
        "manipulation_axes": axes,
        "fact_checks": fact_checks,
        "trap_questions": trap_questions,
        "early_grooming_alert": early_grooming,
        "telemetry": {
            "mode": "simulated_demo",
            "model": "demo-heuristic-fallback (add Cerebras API key for live AI)",
            "latency_ms": elapsed_ms,
            "tokens_per_sec": 0.0,
            "completion_tokens": 0,
        },
    }


def _simulated_xray_analysis(text: str, det: dict[str, Any], has_image: bool, language: str) -> dict[str, Any]:
    """Fallback simulated X-Ray analysis combining deterministic checks when no API key is set."""
    score = det["deterministic_risk_score"]
    lower = text.lower()
    traps: list[str] = []

    for u in det["upi_findings"]:
        traps.extend(u["warnings"])
    for url_info in det["url_findings"]:
        traps.extend(url_info["flags"])

    if any(k in lower for k in ("setapprovalforall", "airdrop", "connect wallet", "gasless")):
        score = max(score, 94)
        traps.append("Smart-contract permission 'setApprovalForAll' gives the attacker full control to drain all tokens/NFTs.")

    if any(k in lower for k in ("customs", "seized", "police notice", "suspended", "2 hours", "kyc expires")):
        score = max(score, 88)
        traps.append("Artificial countdown timer + fear trigger designed to stop you from verifying via the official app.")

    if has_image and score < 55:
        score = 68
        traps.append("Screenshot/Image attached: add your Cerebras API key to run live Vision OCR & seal/QR inspection.")

    verdict = "HIGH_RISK_SCAM" if score >= 70 else ("SUSPICIOUS" if score >= 35 else "SAFE")
    headline = (
        "Ye ek khatarnak phishing / payment trap hai — link ya QR pe bilkul approve mat karo!"
        if language == "hinglish" and verdict == "HIGH_RISK_SCAM"
        else ("High-risk phishing or deceptive payment trap detected." if verdict == "HIGH_RISK_SCAM" else "Check completed with deterministic X-Ray.")
    )
    return {
        "risk_score": score,
        "verdict": verdict,
        "scam_category": "UPI / Phishing / Contract Trap" if score >= 70 else "Unverified Message",
        "headline": headline,
        "hidden_traps": traps or ["No explicit phishing URL or UPI payment trap detected in text."],
        "safe_action": "Do NOT click the link or enter your UPI PIN. Verify independently on the official app or report at 1930.",
        "recommended_reply": "Block & Report — do not reply.",
        "deterministic": det,
        "telemetry": {
            "mode": "simulated_demo",
            "model": "deterministic-xray + demo-fallback",
            "latency_ms": 14.0,
            "tokens_per_sec": 0.0,
            "completion_tokens": 0,
        },
    }


def _simulated_decoy_reply(persona_id: str, history: list[dict[str, str]], language: str) -> str:
    """Fallback simulated decoy reply when no API key is configured."""
    step = len([m for m in history if m.get("role") == "assistant"])
    if persona_id == "sharma_uncle":
        lines = [
            "Haan beta ek minute... mera chashma kitchen me reh gaya hai, aap apna poora naam aur badge number phir se bolo?",
            "Arre beta net slow chal raha hai, mera beta kehta hai pehle aapka exact UPI ID ya bank account likh ke bhejo taaki main diary me note kar loon.",
            "Ek second, PhonePe khol raha hoon... par isme 'payee verify' maang raha hai. Aap apna mobile number aur official email bhejo na?",
        ]
    elif persona_id == "busy_intern":
        lines = [
            "Sir I'm opening the portal right now, just give me your official employee ID and supervisor email so my audit sheet doesn't reject it.",
            "Got it, it's asking for the exact destination UPI ID or IFSC + account number to generate the ticket—please share both clearly.",
        ]
    else:
        lines = [
            "Haan bhaiya ek minute dukan pe customer aa gaya... aapka QR blur dikh raha hai, UPI ID type karke bhejo na.",
            "Server buffering dikha raha hai bhaiya, doosra UPI ID ya bank account number bhejo abhi try karta hoon.",
        ]
    if language == "english" and persona_id == "sharma_uncle":
        lines = [
            "Hold on dear, let me grab my reading glasses from the other room—could you repeat your full badge ID and station address?",
            "My banking app is loading slowly; could you send your exact UPI ID or account number so I can double-check the spelling?",
        ]
    return lines[step % len(lines)]


class PulseGuardAnalyzer:
    """Coordinates live Cerebras inference with deterministic security X-Ray checks."""

    def __init__(self, client: CerebrasClient | None = None) -> None:
        self.client = client or CerebrasClient()

    async def analyze_call(
        self,
        transcript: list[dict[str, str]],
        *,
        api_key: str | None = None,
        model: str | None = None,
        language: str = "english",
    ) -> dict[str, Any]:
        """Analyze live call transcript for manipulation, false claims, and trap questions."""
        resolved_key = self.client.resolve_key(api_key)
        if not resolved_key:
            return _simulated_call_analysis(transcript, language)

        formatted_lines = [f"{t.get('speaker', 'Speaker')}: {t.get('text', '')}" for t in transcript[-16:]]
        messages = [
            {"role": "system", "content": f"{CALL_SHIELD_SYSTEM_PROMPT}\n{_language_instruction(language)}"},
            {
                "role": "user",
                "content": "Analyze this live call transcript up to the current moment:\n\n" + "\n".join(formatted_lines),
            },
        ]

        res = await self.client.chat_completion(
            messages, api_key=resolved_key, model=model, temperature=0.15, max_tokens=900, json_mode=True
        )
        parsed = extract_json_object(res.content)
        parsed["telemetry"] = {
            "mode": res.mode,
            "model": res.model,
            "latency_ms": res.latency_ms,
            "tokens_per_sec": res.tokens_per_sec,
            "completion_tokens": res.completion_tokens,
        }
        return parsed

    async def analyze_frame(
        self,
        image_data_url: str,
        context_text: str = "",
        *,
        api_key: str | None = None,
        vision_model: str | None = None,
        language: str = "english",
    ) -> dict[str, Any]:
        """Analyze a live video frame or shared screen image using Cerebras Vision."""
        resolved_key = self.client.resolve_key(api_key)
        if not resolved_key:
            return {
                "visual_risk_score": 25,
                "findings": ["Vision demo mode: connect your Cerebras API key to inspect live camera/screen frames with qwen-3.8-27b."],
                "document_or_ui_alert": "Waiting for Cerebras API key for live multimodal frame inspection.",
                "is_suspicious": False,
                "telemetry": {"mode": "simulated_demo", "model": "demo-vision-placeholder", "latency_ms": 12.0, "tokens_per_sec": 0.0},
            }

        from backend.config import get_settings
        chosen_model = (vision_model or get_settings().default_vision_model).strip()
        messages = [
            {"role": "system", "content": f"{FRAME_SHIELD_SYSTEM_PROMPT}\n{_language_instruction(language)}"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Inspect this call video frame / shared screen. Recent transcript context: {context_text[:500]}"},
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                ],
            },
        ]
        res = await self.client.chat_completion(
            messages, api_key=resolved_key, model=chosen_model, temperature=0.15, max_tokens=500, json_mode=True
        )
        parsed = extract_json_object(res.content)
        parsed["telemetry"] = {
            "mode": res.mode,
            "model": res.model,
            "latency_ms": res.latency_ms,
            "tokens_per_sec": res.tokens_per_sec,
            "completion_tokens": res.completion_tokens,
        }
        return parsed

    async def transcribe_audio(
        self,
        audio_data_url: str,
        *,
        api_key: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Transcribe a short microphone audio clip when Gemini multimodal is active."""
        resolved_key, provider = self.client.resolve_key_and_provider(api_key)
        if not resolved_key or provider != "gemini":
            return {
                "transcript": "",
                "unsupported": True,
                "telemetry": {"mode": "simulated_demo", "model": "browser-stt-only", "latency_ms": 0.0, "tokens_per_sec": 0.0},
            }

        messages = [
            {
                "role": "system",
                "content": (
                    "You are an accurate speech-to-text transcriber for English and Hindi/Hinglish phone calls. "
                    "Respond ONLY with JSON: {\"transcript\": \"...\"}. "
                    "Transcribe only clear spoken words verbatim. If there is only silence or background noise, return {\"transcript\": \"\"}."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Transcribe the spoken words in this audio clip accurately."},
                    {"type": "image_url", "image_url": {"url": audio_data_url}},
                ],
            },
        ]
        res = await self.client.chat_completion(
            messages, api_key=resolved_key, model=model, temperature=0.0, max_tokens=220, json_mode=True
        )
        parsed = extract_json_object(res.content)
        return {
            "transcript": str(parsed.get("transcript", "")).strip(),
            "unsupported": False,
            "telemetry": {
                "mode": res.mode,
                "model": res.model,
                "latency_ms": res.latency_ms,
                "tokens_per_sec": res.tokens_per_sec,
                "completion_tokens": res.completion_tokens,
            },
        }

    async def analyze_xray(
        self,
        text: str,
        *,
        image_data_url: str | None = None,
        trace_network: bool = False,
        api_key: str | None = None,
        text_model: str | None = None,
        vision_model: str | None = None,
        language: str = "english",
    ) -> dict[str, Any]:
        """Run deterministic URL/UPI/IOC inspection plus Cerebras Text/Vision analysis."""
        det = await run_deterministic_xray(text, trace_network=trace_network)
        resolved_key = self.client.resolve_key(api_key)
        if not resolved_key:
            return _simulated_xray_analysis(text, det, bool(image_data_url), language)

        from backend.config import get_settings
        chosen_model = (
            (vision_model or get_settings().default_vision_model).strip()
            if image_data_url
            else (text_model or get_settings().default_text_model).strip()
        )

        prompt_body = (
            f"Analyze this message/link/screenshot.\n"
            f"Message text:\n{text or '(no text provided, inspect image)'}\n\n"
            f"Deterministic X-Ray Findings:\n{json.dumps(det, indent=2)}"
        )

        user_content: Any = (
            [
                {"type": "text", "text": prompt_body},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ]
            if image_data_url
            else prompt_body
        )

        messages = [
            {"role": "system", "content": f"{XRAY_SYSTEM_PROMPT}\n{_language_instruction(language)}"},
            {"role": "user", "content": user_content},
        ]

        res = await self.client.chat_completion(
            messages, api_key=resolved_key, model=chosen_model, temperature=0.15, max_tokens=800, json_mode=True
        )
        parsed = extract_json_object(res.content)
        # Ensure deterministic score acts as a floor when explicit UPI/URL traps are found
        parsed["risk_score"] = max(int(parsed.get("risk_score", 0)), det["deterministic_risk_score"])
        parsed["deterministic"] = det
        parsed["telemetry"] = {
            "mode": res.mode,
            "model": res.model,
            "latency_ms": res.latency_ms,
            "tokens_per_sec": res.tokens_per_sec,
            "completion_tokens": res.completion_tokens,
        }
        return parsed

    async def decoy_respond(
        self,
        persona_id: str,
        history: list[dict[str, str]],
        *,
        api_key: str | None = None,
        model: str | None = None,
        language: str = "english",
    ) -> dict[str, Any]:
        """Generate an ultra-fast AI Decoy response and extract scammer IOCs."""
        persona = DECOY_PERSONAS.get(persona_id, DECOY_PERSONAS["sharma_uncle"])
        scammer_text = "\n".join(m.get("content", "") for m in history if m.get("role") == "user")
        iocs = extract_iocs(scammer_text)

        resolved_key = self.client.resolve_key(api_key)
        if not resolved_key:
            reply = _simulated_decoy_reply(persona_id, history, language)
            return {
                "reply": reply,
                "persona": persona["name"],
                "iocs": iocs,
                "telemetry": {"mode": "simulated_demo", "model": "demo-decoy-fallback", "latency_ms": 19.0, "tokens_per_sec": 0.0, "completion_tokens": 0},
            }

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": f"{persona['system_prompt']}\n{_language_instruction(language)}"},
        ]
        for msg in history[-14:]:
            role = "assistant" if msg.get("role") == "assistant" else "user"
            messages.append({"role": role, "content": msg.get("content", "")})

        res = await self.client.chat_completion(
            messages, api_key=resolved_key, model=model, temperature=0.55, max_tokens=180, json_mode=False
        )
        return {
            "reply": res.content.strip(),
            "persona": persona["name"],
            "iocs": iocs,
            "telemetry": {
                "mode": res.mode,
                "model": res.model,
                "latency_ms": res.latency_ms,
                "tokens_per_sec": res.tokens_per_sec,
                "completion_tokens": res.completion_tokens,
            },
        }
