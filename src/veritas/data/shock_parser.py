"""Safe parser for user-supplied Market Shock links, documents, and text prompts."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import re
import socket
import zlib
from pathlib import Path
from typing import Literal
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from veritas.schemas.evidence import SourceTier

_MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
_MAX_FETCH_BYTES = 2 * 1024 * 1024
_MAX_PASSAGE_CHARS = 3500
_MAX_HEADLINE_CHARS = 180

_TIER_1_DOMAINS = (
    "nseindia.com",
    "bseindia.com",
    "sebi.gov.in",
    "rbi.org.in",
    "pib.gov.in",
    "mca.gov.in",
    "ril.com",
    "hdfcbank.com",
    "icicibank.com",
    "tcs.com",
    "infosys.com",
    "itcportal.com",
    "airtel.in",
    "larsentoubro.com",
    "sunpharma.com",
    "hul.co.in",
)
_TIER_2_DOMAINS = (
    "economictimes.indiatimes.com",
    "economictimes.com",
    "livemint.com",
    "moneycontrol.com",
    "business-standard.com",
    "reuters.com",
    "bloomberg.com",
    "cnbctv18.com",
    "cnbc.com",
    "ndtvprofit.com",
    "bqprime.com",
    "thehindubusinessline.com",
    "thehindu.com",
    "indianexpress.com",
    "financialexpress.com",
    "businesstoday.in",
    "zeebiz.com",
    "bbc.com",
    "ft.com",
    "wsj.com",
    "forbesindia.com",
    "timesofindia.indiatimes.com",
)
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".arpa", ".onion")


class ShockParseResult(BaseModel):
    """Normalized draft shock payload produced from a URL, document, or prompt."""

    headline: str
    source_name: str
    source_tier: SourceTier
    url: str | None = None
    passage_text: str
    detected_format: Literal["url", "txt", "md", "csv", "json", "html", "pdf", "text"]
    warnings: list[str] = Field(default_factory=list)


def _collapse_whitespace(text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    non_empty = [line for line in lines if line]
    return "\n".join(non_empty)


def _truncate_clean(text: str, limit: int) -> tuple[str, bool]:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned, False
    sliced = cleaned[:limit].rsplit(" ", 1)[0].strip()
    return (sliced or cleaned[:limit]), True


def _derive_headline(text: str, fallback: str) -> str:
    for line in text.splitlines():
        candidate = line.strip(" -#*>\t")
        if len(candidate) >= 6:
            headline, _ = _truncate_clean(candidate, _MAX_HEADLINE_CHARS)
            return headline
    return fallback[:_MAX_HEADLINE_CHARS]


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == dom or host.endswith(f".{dom}") for dom in domains)


def _infer_source_tier_for_host(host: str) -> SourceTier:
    lowered = host.lower().strip(".")
    if _host_matches(lowered, _TIER_1_DOMAINS):
        return "tier_1_verified"
    if _host_matches(lowered, _TIER_2_DOMAINS):
        return "tier_2_media"
    return "tier_3_unverified"


def _is_disallowed_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_http_url(raw_url: str) -> str:
    """Validate an http(s) URL and block loopback, private, and link-local hosts."""
    trimmed = raw_url.strip()
    parsed = urlparse(trimmed)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http:// or https:// links are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Links with embedded credentials are not allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Please enter a valid web link with a hostname.")
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise ValueError("Local or internal hostnames cannot be fetched.")

    try:
        # Direct IP literal check before DNS lookup.
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            raise ValueError("Private or local network IP addresses are blocked.")
        return trimmed
    except ValueError as exc:
        if "blocked" in str(exc):
            raise

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        addrinfo = socket.getaddrinfo(host, port)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname '{host}'.") from exc

    resolved_ips = {info[4][0] for info in addrinfo if info[4]}
    if not resolved_ips:
        raise ValueError(f"Could not resolve IP address for '{host}'.")
    for ip_str in resolved_ips:
        clean_ip = ip_str.split("%", 1)[0]
        if _is_disallowed_ip(clean_ip):
            raise ValueError("Links pointing to private or local networks are blocked.")
    return trimmed


def _extract_from_html(html_text: str, fallback_title: str) -> tuple[str, str | None, str]:
    soup = BeautifulSoup(html_text, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript", "svg", "aside"]):
        tag.decompose()

    og_title = soup.find("meta", attrs={"property": "og:title"})
    title_tag = soup.title.string if soup.title and soup.title.string else None
    raw_title = (
        (og_title.get("content") if og_title else None)
        or (soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else None)
        or title_tag
        or fallback_title
    )
    headline, _ = _truncate_clean(str(raw_title).strip(), _MAX_HEADLINE_CHARS)

    site_meta = soup.find("meta", attrs={"property": "og:site_name"})
    raw_site = site_meta.get("content") if site_meta else None
    site_name = str(raw_site).strip() if raw_site else None

    main_container = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs = [
        p.get_text(" ", strip=True)
        for p in main_container.find_all(["p", "li", "h2", "h3"])
        if len(p.get_text(" ", strip=True)) >= 20
    ]
    if paragraphs:
        body = "\n".join(paragraphs)
    else:
        body = main_container.get_text("\n", strip=True)
    return headline or fallback_title, site_name, _collapse_whitespace(body)


def _decode_bytes_text(raw_bytes: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _extract_pdf_text_fallback(raw_bytes: bytes) -> str:
    """Extract readable text operators from digital PDFs using pypdf if present or zlib fallback."""
    try:
        import io

        import pypdf  # type: ignore[import-not-found]

        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages[:25]]
        combined = _collapse_whitespace("\n".join(pages))
        if combined:
            return combined
    except ImportError:
        pass
    except Exception:
        pass

    chunks: list[str] = []
    # Check both compressed FlateDecode streams and uncompressed PDF text streams.
    stream_pattern = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
    for match in stream_pattern.finditer(raw_bytes):
        payload = match.group(1)
        decoded_stream = payload
        try:
            decoded_stream = zlib.decompress(payload)
        except zlib.error:
            pass
        text_str = decoded_stream.decode("latin-1", errors="ignore")
        # Extract literal strings inside PDF text-show operators (...) Tj / [...] TJ
        for lit in re.findall(r"\(([^()\\]{3,}(?:\\.[^()\\]*)*)\)", text_str):
            cleaned = (
                lit.replace(r"\(", "(")
                .replace(r"\)", ")")
                .replace(r"\n", " ")
                .replace(r"\r", " ")
                .replace(r"\t", " ")
                .replace(r"\\", "\\")
            )
            if any(ch.isalpha() for ch in cleaned):
                chunks.append(cleaned)
    return _collapse_whitespace(" ".join(chunks))


def _fetch_url_article(raw_url: str) -> ShockParseResult:
    warnings: list[str] = []
    current_url = validate_public_http_url(raw_url)

    headers = {
        "User-Agent": "VERITAS-ResearchDesk/1.0 (+educational-nse-research)",
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
    }
    response: httpx.Response | None = None
    with httpx.Client(timeout=10.0, follow_redirects=False, headers=headers) as client:
        for _ in range(4):
            resp = client.get(current_url)
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    break
                next_url = urljoin(current_url, location)
                current_url = validate_public_http_url(next_url)
                continue
            response = resp
            break

    if response is None:
        raise ValueError("Too many redirects while fetching the link.")
    if response.status_code >= 400:
        raise ValueError(f"Could not fetch link (HTTP {response.status_code}).")

    raw_bytes = response.content[:_MAX_FETCH_BYTES]
    if len(response.content) > _MAX_FETCH_BYTES:
        warnings.append("Web page was large; only the leading 2 MB was scanned.")

    final_host = (urlparse(current_url).hostname or "").lower()
    content_type = (response.headers.get("content-type") or "").lower()
    text_body = _decode_bytes_text(raw_bytes)

    if "pdf" in content_type or current_url.lower().endswith(".pdf"):
        extracted = _extract_pdf_text_fallback(raw_bytes)
        if not extracted:
            raise ValueError("PDF link contains no readable digital text (it may be scanned).")
        headline = _derive_headline(extracted, f"PDF Article from {final_host}")
        site_name = final_host or "Web Document"
    elif "html" in content_type or "<html" in text_body[:500].lower():
        headline, site_name, extracted = _extract_from_html(
            text_body, fallback_title=f"Article from {final_host}"
        )
    else:
        extracted = _collapse_whitespace(text_body)
        headline = _derive_headline(extracted, f"Text Note from {final_host}")
        site_name = final_host or "Web Link"

    if len(extracted) < 20:
        raise ValueError(
            "No readable article text found at that link. Try copying the passage directly."
        )

    passage_text, truncated = _truncate_clean(extracted, _MAX_PASSAGE_CHARS)
    if truncated:
        warnings.append(f"Excerpt trimmed cleanly to {_MAX_PASSAGE_CHARS} characters for analysis.")

    source_tier = _infer_source_tier_for_host(final_host)
    return ShockParseResult(
        headline=headline,
        source_name=site_name or final_host or "Web Article",
        source_tier=source_tier,
        url=current_url,
        passage_text=passage_text,
        detected_format="url",
        warnings=warnings,
    )


def _parse_uploaded_document(filename: str, content_base64: str) -> ShockParseResult:
    warnings: list[str] = []
    safe_name = Path(filename.strip() or "uploaded-document.txt").name
    ext = Path(safe_name).suffix.lower()

    payload_b64 = content_base64.split(",", 1)[-1].strip()
    try:
        raw_bytes = base64.b64decode(payload_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid uploaded file encoding.") from exc

    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")
    if len(raw_bytes) > _MAX_DOCUMENT_BYTES:
        raise ValueError("Uploaded file exceeds the 5 MB size limit.")

    detected_format: Literal["txt", "md", "csv", "json", "html", "pdf"] = "txt"
    fallback_headline = (
        Path(safe_name).stem.replace("_", " ").replace("-", " ").strip() or "Uploaded Document"
    )
    headline: str | None = None

    if ext == ".pdf":
        detected_format = "pdf"
        extracted = _extract_pdf_text_fallback(raw_bytes)
        if not extracted:
            raise ValueError(
                "Could not extract readable text from this PDF. Export text or paste the passage."
            )
    elif ext in (".html", ".htm"):
        detected_format = "html"
        raw_html = _decode_bytes_text(raw_bytes)
        headline, _, extracted = _extract_from_html(raw_html, fallback_headline)
    elif ext == ".json":
        detected_format = "json"
        raw_text = _decode_bytes_text(raw_bytes)
        try:
            parsed_json = json.loads(raw_text)
            if isinstance(parsed_json, dict):
                explicit_title = parsed_json.get("title") or parsed_json.get("headline")
                if explicit_title:
                    headline = str(explicit_title).strip()[:_MAX_HEADLINE_CHARS]
                text_field = (
                    parsed_json.get("passage_text")
                    or parsed_json.get("body")
                    or parsed_json.get("text")
                    or parsed_json.get("content")
                )
                extracted = (
                    _collapse_whitespace(str(text_field))
                    if text_field
                    else _collapse_whitespace(json.dumps(parsed_json, indent=2))
                )
            else:
                extracted = _collapse_whitespace(json.dumps(parsed_json, indent=2))
        except json.JSONDecodeError:
            extracted = _collapse_whitespace(raw_text)
    else:
        if ext == ".md":
            detected_format = "md"
        elif ext == ".csv":
            detected_format = "csv"
        extracted = _collapse_whitespace(_decode_bytes_text(raw_bytes))

    if len(extracted) < 10:
        raise ValueError("Document does not contain enough readable text.")

    resolved_headline = headline or _derive_headline(extracted, fallback_headline)
    passage_text, truncated = _truncate_clean(extracted, _MAX_PASSAGE_CHARS)
    if truncated:
        warnings.append(
            f"Document trimmed cleanly to {_MAX_PASSAGE_CHARS} characters for analysis."
        )

    return ShockParseResult(
        headline=resolved_headline,
        source_name=f"Uploaded File ({safe_name})",
        source_tier="tier_2_media",
        url=None,
        passage_text=passage_text,
        detected_format=detected_format,
        warnings=warnings,
    )


def parse_shock_source(
    *,
    mode: Literal["url", "document", "text"],
    url: str | None = None,
    filename: str | None = None,
    content_base64: str | None = None,
    text: str | None = None,
) -> ShockParseResult:
    """Parse a user-supplied link, uploaded document, or free-form prompt into a draft Shock."""
    if mode == "url":
        if not url or not url.strip():
            raise ValueError("Please provide a web URL to parse.")
        return _fetch_url_article(url)

    if mode == "document":
        if not content_base64:
            raise ValueError("Please select a file to upload.")
        return _parse_uploaded_document(filename or "document.txt", content_base64)

    if mode == "text":
        cleaned = _collapse_whitespace(text or "")
        if len(cleaned) < 10:
            raise ValueError("Please enter at least 10 characters describing the news or rumour.")
        passage_text, truncated = _truncate_clean(cleaned, _MAX_PASSAGE_CHARS)
        warnings = (
            [f"Text trimmed cleanly to {_MAX_PASSAGE_CHARS} characters for analysis."]
            if truncated
            else []
        )
        return ShockParseResult(
            headline=_derive_headline(passage_text, "Custom News Event"),
            source_name="User Text Input",
            source_tier="tier_3_unverified",
            url=None,
            passage_text=passage_text,
            detected_format="text",
            warnings=warnings,
        )

    raise ValueError(f"Unsupported shock parse mode: {mode}")
