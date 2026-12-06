"""Deterministic security X-Ray helpers: URL heuristics, safe redirect tracing, UPI parsing, and IOC extraction."""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

URL_REGEX = re.compile(r"(?:https?://|upi://)[^\s<>\"'()]+", re.IGNORECASE)
DOMAIN_LIKE_REGEX = re.compile(
    r"\b(?:[a-z0-9-]+\.)+(?:com|in|co\.in|org|net|xyz|top|click|site|online|info|tk|ml|biz|vip|icu|app|io)\b",
    re.IGNORECASE,
)
UPI_ID_REGEX = re.compile(r"\b[a-zA-Z0-9._-]{2,48}@[a-zA-Z]{2,24}\b")
PHONE_REGEX = re.compile(r"(?:\+91[\s-]?|0)?[6-9]\d{9}\b|\+\d{1,3}[\s-]?\d{7,12}")
EMAIL_REGEX = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
IFSC_REGEX = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")

SUSPICIOUS_TLDS = {
    "xyz", "top", "click", "loan", "buzz", "tk", "ml", "ga", "cf", "gq",
    "icu", "vip", "work", "support", "verify", "rest", "cam", "cfd",
}

URL_SHORTENERS = {
    "bit.ly", "tinyurl.com", "t.co", "rb.gy", "cutt.ly", "is.gd", "ow.ly",
    "shorturl.at", "tiny.cc", "rebrand.ly", "goo.su",
}

BRAND_DOMAINS: dict[str, set[str]] = {
    "hdfc": {"hdfcbank.com", "hdfc.com"},
    "sbi": {"onlinesbi.sbi", "sbi.co.in", "statebankofindia.com"},
    "icici": {"icicibank.com"},
    "axis": {"axisbank.com"},
    "kotak": {"kotak.com"},
    "paytm": {"paytm.com"},
    "phonepe": {"phonepe.com"},
    "gpay": {"pay.google.com"},
    "rbi": {"rbi.org.in"},
    "uidai": {"uidai.gov.in"},
    "aadhaar": {"uidai.gov.in"},
    "npci": {"npci.org.in"},
    "amazon": {"amazon.in", "amazon.com"},
    "paypal": {"paypal.com"},
    "microsoft": {"microsoft.com", "login.microsoftonline.com"},
    "google": {"google.com", "accounts.google.com"},
    "apple": {"apple.com", "icloud.com"},
    "fedex": {"fedex.com"},
    "dhl": {"dhl.com"},
    "bluedart": {"bluedart.com"},
    "cybercrime": {"cybercrime.gov.in"},
}

SENSITIVE_KEYWORDS_IN_HOST = {
    "kyc", "verify", "reward", "refund", "claim", "urgent", "blocked",
    "update", "secure", "login", "support", "helpdesk", "win", "prize", "parcel",
}


def _is_public_ip(ip_str: str) -> bool:
    """Return True only if ip_str is a globally routable public IP."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
        return not (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )
    except ValueError:
        return False


def _hostname_is_safe_to_probe(hostname: str) -> bool:
    """Validate that hostname resolves exclusively to public IP addresses (SSRF guard)."""
    if not hostname or hostname.lower() in {"localhost", "localhost.localdomain"}:
        return False
    try:
        ipaddress.ip_address(hostname)
        return _is_public_ip(hostname)
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False

    resolved = [info[4][0] for info in infos if info and info[4]]
    return bool(resolved) and all(_is_public_ip(addr) for addr in resolved)


def extract_urls(text: str) -> list[str]:
    """Extract unique HTTP(S) and UPI URLs or bare suspicious domains from text."""
    seen: list[str] = []
    for match in URL_REGEX.findall(text):
        cleaned = match.rstrip(".,;:!?")
        if cleaned not in seen:
            seen.append(cleaned)

    for match in DOMAIN_LIKE_REGEX.findall(text):
        candidate = f"https://{match}"
        if not any(match.lower() in u.lower() for u in seen):
            seen.append(candidate)
    return seen[:8]


def parse_upi_uri(uri: str) -> dict[str, Any]:
    """Parse a upi:// URI and explain its real payment action."""
    parsed = urlparse(uri)
    params = {k.lower(): v[0] for k, v in parse_qs(parsed.query).items() if v}
    payee_vpa = params.get("pa", "")
    payee_name = params.get("pn", "")
    amount = params.get("am", "")
    currency = params.get("cu", "INR")
    note = params.get("tn", "")
    mode = params.get("mode", "")
    action_path = (parsed.netloc or parsed.path or "pay").lower()

    warnings: list[str] = []
    risk_points = 0

    if "pay" in action_path or "mandate" in action_path:
        warnings.append(
            "This UPI URI initiates an OUTGOING PAYMENT or MANDATE from your account — scanning/approving it sends money, never receives it."
        )
        risk_points += 55

    if amount:
        warnings.append(f"Pre-filled debit amount detected: {currency} {amount}.")
        risk_points += 20

    if mode in {"02", "04", "05"} or "mandate" in action_path:
        warnings.append(f"UPI intent mode '{mode or action_path}' can trigger an immediate scan-and-pay or recurring auto-debit.")
        risk_points += 20

    return {
        "raw_uri": uri,
        "action": action_path,
        "payee_vpa": payee_vpa,
        "payee_name": payee_name,
        "amount": amount,
        "currency": currency,
        "note": note,
        "mode": mode,
        "warnings": warnings,
        "risk_score": min(risk_points, 98),
    }


def inspect_url_heuristics(url: str) -> dict[str, Any]:
    """Analyze a URL statically for phishing, lookalike brands, punycode, and suspicious TLDs."""
    parsed = urlparse(url if "://" in url else f"https://{url}")
    host = (parsed.hostname or "").lower().rstrip(".")
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    flags: list[str] = []
    score = 0

    if parsed.scheme == "http":
        flags.append("Unencrypted HTTP link (official banking/govt portals use HTTPS).")
        score += 20

    if "xn--" in host:
        flags.append("Punycode/homoglyph domain detected (lookalike Unicode characters).")
        score += 45

    try:
        ipaddress.ip_address(host)
        flags.append("Direct IP address URL instead of a verified domain name.")
        score += 45
    except ValueError:
        pass

    if host in URL_SHORTENERS:
        flags.append(f"URL shortener ({host}) hides the true destination domain.")
        score += 30

    if tld in SUSPICIOUS_TLDS:
        flags.append(f"High-risk/cheap disposable TLD '.{tld}' commonly abused in phishing.")
        score += 28

    if host.count(".") >= 3:
        flags.append("Excessive subdomains used to mimic legitimate paths.")
        score += 18

    if "@" in parsed.netloc:
        flags.append("'@' credential trick in URL authority hides the real destination host.")
        score += 45

    matched_keywords = [kw for kw in SENSITIVE_KEYWORDS_IN_HOST if kw in host]
    if matched_keywords:
        flags.append(f"Urgency/bait keywords inside domain name: {', '.join(matched_keywords)}.")
        score += 22

    spoofed_brand = None
    for brand, official_domains in BRAND_DOMAINS.items():
        if brand in host:
            is_official = any(host == dom or host.endswith(f".{dom}") for dom in official_domains)
            if not is_official:
                spoofed_brand = brand
                flags.append(
                    f"Brand impersonation: mentions '{brand.upper()}' but domain '{host}' is NOT an official domain ({', '.join(sorted(official_domains))})."
                )
                score += 50
                break

    return {
        "url": url,
        "host": host,
        "tld": tld,
        "spoofed_brand": spoofed_brand,
        "flags": flags,
        "heuristic_score": min(score, 99),
    }


async def trace_redirects_safe(url: str, max_hops: int = 4) -> list[dict[str, Any]]:
    """Safely inspect HTTP redirect hops for public URLs without executing page content."""
    current = url
    hops: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=2.5, follow_redirects=False) as client:
        for _ in range(max_hops):
            parsed = urlparse(current)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                break
            if not _hostname_is_safe_to_probe(parsed.hostname):
                hops.append({"url": current, "status": "blocked_non_public_host"})
                break
            try:
                resp = await client.head(current, headers={"User-Agent": "PulseGuard-XRay/1.0"})
                location = resp.headers.get("location")
                hops.append({"url": current, "status": resp.status_code, "location": location})
                if resp.status_code in {301, 302, 303, 307, 308} and location:
                    next_url = location if "://" in location else f"{parsed.scheme}://{parsed.netloc}{location}"
                    current = next_url
                else:
                    break
            except Exception as exc:
                hops.append({"url": current, "status": f"unreachable ({type(exc).__name__})"})
                break

    return hops


def extract_iocs(text: str) -> dict[str, list[str]]:
    """Extract scammer Indicators of Compromise (UPI IDs, phones, URLs, IFSC, emails)."""
    emails = sorted(set(EMAIL_REGEX.findall(text)))
    raw_upis = set(UPI_ID_REGEX.findall(text))
    # Filter out email addresses that match xxx@domain.tld from UPI list
    upi_ids = sorted(u for u in raw_upis if "." not in u.split("@", 1)[1] and u not in emails)
    phones = sorted({p.strip() for p in PHONE_REGEX.findall(text)})
    urls = extract_urls(text)
    ifscs = sorted(set(IFSC_REGEX.findall(text.upper())))

    return {
        "upi_ids": upi_ids,
        "phone_numbers": phones,
        "urls": urls,
        "emails": emails,
        "ifsc_codes": ifscs,
    }


async def run_deterministic_xray(text: str, trace_network: bool = False) -> dict[str, Any]:
    """Run deterministic URL, UPI, and IOC checks on message/link text."""
    urls = extract_urls(text)
    upi_findings: list[dict[str, Any]] = []
    url_findings: list[dict[str, Any]] = []

    for item in urls:
        if item.lower().startswith("upi://"):
            upi_findings.append(parse_upi_uri(item))
        else:
            heuristic = inspect_url_heuristics(item)
            if trace_network:
                heuristic["redirect_chain"] = await trace_redirects_safe(item)
            url_findings.append(heuristic)

    iocs = extract_iocs(text)
    max_det_score = max(
        [0]
        + [u["risk_score"] for u in upi_findings]
        + [u["heuristic_score"] for u in url_findings]
    )

    return {
        "upi_findings": upi_findings,
        "url_findings": url_findings,
        "iocs": iocs,
        "deterministic_risk_score": max_det_score,
    }
