# 🛡️ PulseGuard — Real-Time Cognitive & Scam Firewall (Cerebras)

PulseGuard is a real-time anti-scam defense suite powered by **Cerebras Wafer-Scale Inference**. Instead of warning users *after* a scam happens, PulseGuard leverages sub-second inference speeds (**1,500–2,000+ tok/s**) to intervene mid-call, expose hidden payment/link traps, and deploy an active AI Decoy to extract cybercrime evidence.

## ✨ Core Features

1. **Tab 1 — Live Call Shield**
   - **Real-Time Cognitive Analysis:** Streams live mic speech (Chrome/Edge Web Speech API) or 1-click stage scenarios (`Digital Arrest`, `AnyDesk + OTP`, `Slow-Burn Job Grooming`, `Safe Control`).
   - **6-Axis Manipulation & Grooming Radar:** Detects subtle psychological grooming (*Urgency, Fear, Authority Spoofing, Secrecy, Off-Platform Shift, Financial Bait*) **before** money or OTPs are even requested.
   - **Live Claim Fact-Checker:** Verifies legal/banking/courier claims in `<1s` (e.g., debunking fake "Digital Arrest" or "RBI escrow" threats).
   - **Reverse-Trap Question Generator:** Surfaces sharp counter-questions tailored to trip up fake callers on the spot.
   - **Vision Frame Check:** Inspects live webcam/shared-screen frames via Cerebras Vision (`qwen-3.8-27b`).

2. **Tab 2 — Message, Link & QR Deep X-Ray**
   - Combines deterministic URL/UPI inspection with Cerebras Text & Vision reasoning.
   - Detects **disguised UPI payment/mandate links** (`upi://pay?...&mode=02`), **brand-spoofed lookalike domains**, Punycode homoglyphs, URL shorteners, and decodes uploaded **QR codes / fake warrant screenshots**.

3. **Tab 3 — AI Decoy & Evidence Vault**
   - **1-Click Scammer Handover:** Cerebras adopts realistic stalling personas (*Sharma Ji Uncle*, *Busy Intern*, *Kirana Shopkeeper*) replying in sub-second latency (with optional voice output).
   - **Intelligence Vault:** Automatically captures scammer **UPI IDs, Phone Numbers, URLs, IFSC Codes, and Emails** across the conversation.
   - **1-Click 1930 Cybercrime Dossier:** Exports a formatted HTML/printable evidence report for `1930` / `cybercrime.gov.in`.

---

## 🚀 Quick Start

1. **(Optional) Configure `.env`** (or connect your key directly inside the UI via **⚡ Connect Cerebras API**):
   ```powershell
   copy .env.example .env
   # Add CEREBRAS_API_KEY=csk-...
   ```

2. **Install dependencies** (if not already installed):
   ```powershell
   pip install -r requirements.txt
   ```

3. **Run PulseGuard**:
   ```powershell
   python -m backend.app
   ```
   Open **http://127.0.0.1:8000** in Chrome or Edge.

4. **Run Tests**:
   ```powershell
   pytest -v
   ```
