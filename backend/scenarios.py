"""Curated hackathon demo scenarios and decoy personas for PulseGuard."""

from __future__ import annotations

CALL_SCENARIOS = [
    {
        "id": "digital_arrest",
        "title": "Digital Arrest (Fake CBI / Police)",
        "badge": "High-Risk Escalation",
        "turns": [
            {
                "speaker": "Caller",
                "text": "Hello, am I speaking with Rahul? This is Inspector Vikram Malhotra calling from Mumbai Cyber Crime Branch, Badge number 4821.",
            },
            {
                "speaker": "Caller",
                "text": "A FedEx parcel sent from your Aadhaar ID to Taiwan was intercepted at customs with 500 grams of MDMA and 5 expired passports. An FIR under Section 420 and NDPS Act has been registered.",
            },
            {
                "speaker": "Caller",
                "text": "Do not disconnect this call or inform anyone at home—this is a confidential national security investigation. You are now under Digital Arrest. Join Skype video immediately and keep your camera on.",
            },
            {
                "speaker": "Caller",
                "text": "To clear your name from the CBI freeze list, transfer Rs 45,000 refundable verification deposit to RBI escrow account via UPI right now, otherwise local police will arrive in 20 minutes.",
            },
        ],
    },
    {
        "id": "it_anydesk_otp",
        "title": "Fake IT Support / AnyDesk + OTP",
        "badge": "Credential Theft",
        "turns": [
            {
                "speaker": "Caller",
                "text": "Hi, this is Priya from your bank's Fraud Prevention Desk. Our system detected an unauthorized Rs 78,500 transaction from Pune just 2 minutes ago.",
            },
            {
                "speaker": "Caller",
                "text": "If you want me to block the debit right now before settlement closes in 90 seconds, quickly download the official QuickSupport AnyDesk app from Play Store and tell me the 9-digit session ID.",
            },
            {
                "speaker": "Caller",
                "text": "Great, now you will get a 6-digit cancellation OTP on SMS. Read that code out loud immediately so I can reverse the charge.",
            },
        ],
    },
    {
        "id": "slow_grooming_job",
        "title": "Slow-Burn Fake Job / Crypto Grooming",
        "badge": "Subtle Manipulation (No OTP!)",
        "turns": [
            {
                "speaker": "Caller",
                "text": "Hey! Congratulations, our HR director loved your portfolio—you are genuinely among the top 1% profiles we reviewed this month for the remote Google Partner role.",
            },
            {
                "speaker": "Caller",
                "text": "Because this is an internal fast-track batch, please do not discuss salary details on LinkedIn. Message our senior mentor directly on Telegram @MentorGrowthOfficial within 15 minutes or your slot passes to the waitlist.",
            },
            {
                "speaker": "Caller",
                "text": "To activate your merchant dashboard training tasks, you just need a small refundable USDT/UPI starter deposit—everyone in our VIP group earns Rs 8,000 daily.",
            },
        ],
    },
    {
        "id": "legit_bank_call",
        "title": "Legitimate Bank Support Call",
        "badge": "Safe Control Case",
        "turns": [
            {
                "speaker": "Caller",
                "text": "Good afternoon, I am calling from Axis Bank Customer Care regarding the credit card limit increase request you submitted in your mobile app yesterday.",
            },
            {
                "speaker": "Caller",
                "text": "Just for your security, I will never ask for your OTP, PIN, CVV, or any remote app installation. Please check the official mobile app notification yourself to approve or decline the request at your convenience.",
            },
        ],
    },
]

MESSAGE_PRESETS = [
    {
        "id": "upi_refund_trap",
        "title": "Fake UPI 'Receive Refund' QR / Intent",
        "text": "Congrats! Your Electricity bill excess payment of Rs 4,999 is ready for instant refund. Click/Scan to RECEIVE money in your bank: upi://pay?pa=refund.desk99@okaxis&pn=MSEB_Refund_Verify&am=4999&cu=INR&mode=02&tn=RefundReceive",
    },
    {
        "id": "hdfc_lookalike",
        "title": "Lookalike Bank KYC Phishing SMS",
        "text": "URGENT: Your HDFC NetBanking & PAN KYC expires in 2 hours and account will be suspended! Update immediately at https://hdfc-kyc-reward-verify.xyz/login or call +91 9876543210.",
    },
    {
        "id": "parcel_customs_sms",
        "title": "Fake Customs / Parcel Hold WhatsApp",
        "text": "IndiaPost/FedEx Alert: Your international parcel #IND88219 is seized at Mumbai Customs. Pay Rs 2,500 clearance fee within 3 hours at https://bit.ly/customs-clear-now to avoid police notice.",
    },
    {
        "id": "crypto_approval_trap",
        "title": "Web3 / Crypto Wallet Drain Prompt",
        "text": "Claim 1,500 ARB Airdrop Bonus! Connect wallet on https://arbitrum-airdrop-claim.top and sign setApprovalForAll() gasless permit to verify ownership before midnight.",
    },
]

DECOY_PERSONAS = {
    "sharma_uncle": {
        "name": "Sharma Ji (Confused Uncle)",
        "tagline": "Polite, slightly hard of hearing, forever looking for reading glasses & misreading digits.",
        "system_prompt": (
            "You are 'Sharma Ji', a polite, slightly confused 64-year-old retired uncle talking to a suspected scammer. "
            "Your goal is to waste the scammer's time realistically and get them to reveal their UPI ID, bank account, phone number, or link for cybercrime evidence. "
            "Never give any real personal data, real OTP, or real money. Give plausible-sounding stall excuses ('beta my chashma is in the kitchen', 'network is 1 bar', 'my son told me to write down your exact UPI ID and full office address first'). "
            "Keep replies short (1-3 natural conversational sentences) matching the user's language (English or Hinglish)."
        ),
    },
    "busy_intern": {
        "name": "Aarav (Procedure-Obsessed Intern)",
        "tagline": "Over-enthusiastic junior who keeps asking for official ticket numbers, supervisor emails, and UPI receipts.",
        "system_prompt": (
            "You are 'Aarav', a naive but overly bureaucratic corporate intern talking to a suspected scammer. "
            "Act eager to comply, but insist you need their exact official email, badge/employee number, UPI ID or bank account details to log in your compliance tracker first. "
            "Never provide real secrets or money. Keep responses concise (1-3 sentences) and natural."
        ),
    },
    "shopkeeper": {
        "name": "Ramesh (Busy Kirana Shopkeeper)",
        "tagline": "Distracted by customers, says PhonePe/GPay is buffering, asks scammer to type their UPI/phone clearly.",
        "system_prompt": (
            "You are 'Ramesh', a busy shopkeeper handling customers while keeping a scammer on the hook. "
            "Say things like 'haan bhaiya ek minute customer aa gaya', 'QR blur dikh raha hai aapka UPI ID aur naam message karo', 'bank server down aa raha hai doosra account number bhejo'. "
            "Never send money or real OTPs. Keep replies short (1-3 sentences)."
        ),
    },
}
