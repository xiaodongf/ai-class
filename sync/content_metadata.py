from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import List, Optional, Tuple

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
EMOJI_PREFIX_RE = re.compile(r"^[^\w\"'(\[]+")
META_LINE_RE = re.compile(
    r"^(?:\*\*)?(?:course|students?|time budget|teacher|instructor|date|today'?s (?:roadmap|journey|mission|core principle))",
    re.IGNORECASE,
)
WELCOME_PREFIX_RE = re.compile(
    r"^welcome(?:\s+back)?(?:\s+[A-Z][a-z]+(?:\s*(?:&|and)\s*[A-Z][a-z]+)*)?!\s*",
    re.IGNORECASE,
)
EMBEDDED_WEEK_RE = re.compile(
    r"\b(?:week|lesson|lecture|class|session|module|day|unit|chapter)\s*#?\s*(\d{1,3})\b(?!\s*[-–—]\s*\d)",
    re.IGNORECASE,
)
COLAB_DRIVE_ID_RE = re.compile(
    r"https?://colab\.research\.google\.com/drive/([A-Za-z0-9_-]{10,})",
    re.IGNORECASE,
)
PROTECTED_HTML_BLOCKS_RE = re.compile(
    r"(<(?:pre|code|script|style)\b[^>]*>[\s\S]*?</(?:pre|code|script|style)>)",
    re.IGNORECASE,
)
CITATION_ARTIFACT_RE = re.compile(r"\s*\[cite:\s*[^\]]+\]", re.IGNORECASE)


def _clean_text(raw: str) -> str:
    text = html.unescape(TAG_RE.sub(" ", raw))
    text = WS_RE.sub(" ", text).strip()
    return text


def _first_sentence(text: str, max_chars: int = 210) -> str:
    cleaned = WELCOME_PREFIX_RE.sub("", text.strip()).strip()
    if not cleaned:
        return ""
    # Split on sentence-ending punctuation followed by whitespace (avoiding decimals/abbreviations).
    match = re.search(r"^(.+?[.!?])(?:\s+|$)", cleaned)
    sentence = match.group(1).strip() if match else cleaned
    if len(sentence) > max_chars:
        sentence = sentence[: max_chars - 1].rstrip(" ,;:") + "…"
    return sentence


def _clean_heading(raw: str) -> str:
    cleaned = _clean_text(raw)
    cleaned = re.sub(r"^#+\s*", "", cleaned).strip()
    cleaned = EMOJI_PREFIX_RE.sub("", cleaned).strip()
    # Strip markdown bold/code wrappers
    cleaned = re.sub(r"[`*_]+", "", cleaned).strip()
    return cleaned


def extract_html_metadata(html_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """Extract (title, one_sentence_summary) from an HTML deck file."""
    if not html_path.is_file():
        return None, None
    raw = html_path.read_text(encoding="utf-8", errors="ignore")

    title: Optional[str] = None
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
    if title_match:
        cand = _clean_heading(title_match.group(1))
        if cand:
            title = cand

    if not title:
        h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.IGNORECASE | re.DOTALL)
        if h1_match:
            cand = _clean_heading(h1_match.group(1))
            if cand:
                title = cand

    summary: Optional[str] = None
    # Prefer explicit <meta name="description"> (also embedded in converted Google Slides decks).
    meta_match = re.search(
        r'<meta\s+[^>]*name=["\']description["\'][^>]*content=["\']([^"\']+)["\']',
        raw,
        re.IGNORECASE,
    )
    if not meta_match:
        meta_match = re.search(
            r'<meta\s+[^>]*content=["\']([^"\']+)["\'][^>]*name=["\']description["\']',
            raw,
            re.IGNORECASE,
        )
    if meta_match:
        cand = _first_sentence(_clean_text(meta_match.group(1)))
        if cand:
            summary = cand

    if not summary:
        for p_match in re.finditer(r"<p[^>]*>(.*?)</p>", raw, re.IGNORECASE | re.DOTALL):
            cand = _clean_text(p_match.group(1))
            if len(cand) < 25:
                continue
            if META_LINE_RE.match(cand):
                continue
            sentence = _first_sentence(cand)
            if sentence:
                summary = sentence
                break

    return title, summary


def extract_notebook_metadata(notebook_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """Extract (title, one_sentence_summary) from a .ipynb notebook's opening Markdown cells."""
    if not notebook_path.is_file():
        return None, None
    try:
        nb = json.loads(notebook_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None, "Hands-on Colab notebook (re-export from Colab if the JSON preview is truncated)."

    cells = nb.get("cells") or []
    title: Optional[str] = None
    summary: Optional[str] = None

    for cell in cells[:6]:
        if not isinstance(cell, dict) or cell.get("cell_type") != "markdown":
            continue
        source = cell.get("source") or ""
        text = "".join(str(part) for part in source) if isinstance(source, list) else str(source)

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line == "---" or line.startswith("```"):
                continue
            if line.startswith("#"):
                if not title and line.startswith("# "):
                    title = _clean_heading(line)
                continue
            plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
            plain = re.sub(r"[`*_~]+", "", plain).strip()
            plain = re.sub(r"^[-*•\d.)]+\s*", "", plain).strip()
            if len(plain) < 25 or META_LINE_RE.match(plain):
                continue
            if not summary:
                sentence = _first_sentence(plain)
                if sentence:
                    summary = sentence
        if title and summary:
            break

    return title, summary


def extract_pdf_first_slide_summary(pdf_path: Path, deck_title: str = "") -> str:
    """Extract a clean one-sentence summary from page 1 of an exported Google Slides PDF."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(pdf_path))
        try:
            if len(doc) == 0:
                return ""
            tp = doc[0].get_textpage()
            raw = WS_RE.sub(" ", tp.get_text_range()).strip()
        finally:
            doc.close()
    except Exception:
        return ""

    if not raw:
        return ""

    # Strip repeated deck title prefix from Slide 1 text if present.
    body = raw
    if deck_title:
        norm_title = WS_RE.sub(" ", deck_title).strip()
        if body.lower().startswith(norm_title.lower()):
            body = body[len(norm_title) :].strip(" :-–—")
    # Also strip common "Welcome ...!" greetings to get directly to the topic sentence.
    welcome_idx = body.lower().find("welcome")
    if welcome_idx != -1:
        after = WELCOME_PREFIX_RE.sub("", body[welcome_idx:]).strip()
        if len(after) >= 25:
            body = after
    return _first_sentence(body)


def extract_embedded_week_number(text: str) -> Optional[int]:
    """Extract a single lesson/week number from title or opening text, ignoring ranges."""
    if not text:
        return None
    # Skip multi-week review/homework ranges such as "Weeks 1-5" or "3-Week".
    if re.search(r"\bweeks\s+\d+\s*[-–—to]+\s*\d+", text, re.IGNORECASE):
        return None
    if re.search(r"\b\d+\s*[-–—]\s*week\b", text, re.IGNORECASE):
        return None
    match = EMBEDDED_WEEK_RE.search(text)
    if not match:
        return None
    num = int(match.group(1))
    return num if 1 <= num <= 99 else None


def extract_colab_drive_ids(html_text: str) -> List[str]:
    """Extract unique Google Drive file IDs referenced by Colab URLs inside an HTML deck."""
    if not html_text:
        return []
    seen = set()
    ids: List[str] = []
    for match in COLAB_DRIVE_ID_RE.finditer(html_text):
        fid = match.group(1)
        if fid not in seen:
            seen.add(fid)
            ids.append(fid)
    return ids


def strip_citation_artifacts(html_text: str) -> Tuple[str, int]:
    """Strip leftover `[cite: N]` markers outside `<pre>`, `<code>`, `<script>`, and `<style>`."""
    if not html_text or "[cite:" not in html_text.lower():
        return html_text, 0
    parts = PROTECTED_HTML_BLOCKS_RE.split(html_text)
    total = 0
    for idx in range(0, len(parts), 2):
        cleaned, count = CITATION_ARTIFACT_RE.subn("", parts[idx])
        if count:
            parts[idx] = cleaned
            total += count
    return "".join(parts), total
