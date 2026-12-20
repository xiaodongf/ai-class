from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import markdown as md_lib
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound

ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
MATH_BLOCK_RE = re.compile(
    r"(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\$)\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\$))"
)
SCRIPT_TAG_RE = re.compile(r"<(script|iframe|object|embed)\b[^>]*>[\s\S]*?</\1>", re.IGNORECASE)
INLINE_EVENT_RE = re.compile(r"\son[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
JS_HREF_RE = re.compile(r"(href|src)\s*=\s*([\"'])\s*javascript:[^\"']*\2", re.IGNORECASE)

LIGHT_FORMATTER = HtmlFormatter(style="default", nowrap=False, cssclass="nb-highlight")
DARK_FORMATTER = HtmlFormatter(style="monokai", nowrap=False, cssclass="nb-highlight")


def _join_source(source: Any) -> str:
    if isinstance(source, list):
        return "".join(str(part) for part in source)
    if source is None:
        return ""
    return str(source)


def _strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)


def _sanitize_html_fragment(raw_html: str) -> str:
    cleaned = SCRIPT_TAG_RE.sub("", raw_html)
    cleaned = INLINE_EVENT_RE.sub("", cleaned)
    cleaned = JS_HREF_RE.sub(r'\1=\2#\2', cleaned)
    return cleaned


def _render_markdown_with_math(source: str) -> str:
    """Render Markdown to HTML while preserving LaTeX math delimiters for KaTeX."""
    placeholders: Dict[str, str] = {}

    def _stash(match: re.Match) -> str:
        token = f"@@MATH_TOKEN_{len(placeholders)}@@"
        placeholders[token] = html.escape(match.group(0), quote=False)
        return token

    protected = MATH_BLOCK_RE.sub(_stash, source)
    rendered = md_lib.markdown(
        protected,
        extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
    )
    rendered = _sanitize_html_fragment(rendered)
    for token, math_text in placeholders.items():
        rendered = rendered.replace(token, math_text)
    return rendered


def _highlight_code(code: str, language: str) -> str:
    try:
        lexer = get_lexer_by_name(language or "python")
    except ClassNotFound:
        lexer = TextLexer()
    return highlight(code, lexer, LIGHT_FORMATTER)


def _render_output(output: Dict[str, Any]) -> str:
    out_type = output.get("output_type", "")

    if out_type == "stream":
        text = _strip_ansi(_join_source(output.get("text", "")))
        name = output.get("name", "stdout")
        cls = "nb-stream-err" if name == "stderr" else "nb-stream-out"
        return f'<pre class="nb-output-pre {cls}">{html.escape(text)}</pre>'

    if out_type == "error":
        tb = output.get("traceback")
        if isinstance(tb, list) and tb:
            text = _strip_ansi("\n".join(str(line) for line in tb))
        else:
            ename = str(output.get("ename", "Error"))
            evalue = str(output.get("evalue", ""))
            text = f"{ename}: {evalue}"
        return f'<pre class="nb-output-pre nb-error">{html.escape(text)}</pre>'

    if out_type in {"execute_result", "display_data"}:
        data = output.get("data") or {}
        if not isinstance(data, dict):
            return ""
        parts: List[str] = []

        if "image/png" in data:
            b64 = _join_source(data["image/png"]).strip().replace("\n", "")
            parts.append(
                f'<div class="nb-output-img"><img src="data:image/png;base64,{html.escape(b64)}" alt="Notebook output image" loading="lazy"></div>'
            )
        elif "image/jpeg" in data:
            b64 = _join_source(data["image/jpeg"]).strip().replace("\n", "")
            parts.append(
                f'<div class="nb-output-img"><img src="data:image/jpeg;base64,{html.escape(b64)}" alt="Notebook output image" loading="lazy"></div>'
            )
        elif "image/svg+xml" in data:
            svg = _sanitize_html_fragment(_join_source(data["image/svg+xml"]))
            parts.append(f'<div class="nb-output-svg">{svg}</div>')
        elif "text/html" in data:
            frag = _sanitize_html_fragment(_join_source(data["text/html"]))
            parts.append(f'<div class="nb-output-html">{frag}</div>')
        elif "text/markdown" in data:
            parts.append(
                f'<div class="nb-output-md">{_render_markdown_with_math(_join_source(data["text/markdown"]))}</div>'
            )
        elif "text/plain" in data:
            text = _strip_ansi(_join_source(data["text/plain"]))
            parts.append(f'<pre class="nb-output-pre">{html.escape(text)}</pre>')

        return "".join(parts)

    return ""


def _scoped_pygments_css() -> str:
    light_css = LIGHT_FORMATTER.get_style_defs('[data-theme="light"] .nb-highlight')
    dark_css = DARK_FORMATTER.get_style_defs('[data-theme="dark"] .nb-highlight')
    return f"{light_css}\n{dark_css}"


def render_notebook_html(
    notebook_data: Dict[str, Any],
    title: str,
    colab_url: Optional[str] = None,
    download_url: Optional[str] = None,
) -> str:
    """Render a parsed .ipynb JSON dictionary into a standalone HTML preview page."""
    metadata = notebook_data.get("metadata") or {}
    lang_info = metadata.get("language_info") or {}
    kernelspec = metadata.get("kernelspec") or {}
    language = str(lang_info.get("name") or kernelspec.get("language") or "python").lower()

    cells = notebook_data.get("cells") or []
    rendered_cells: List[str] = []

    for idx, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict):
            continue
        cell_type = cell.get("cell_type", "")
        source = _join_source(cell.get("source", ""))

        if cell_type == "markdown":
            if not source.strip():
                continue
            rendered_cells.append(
                f'<section class="nb-cell nb-markdown" data-cell="{idx}">'
                f"{_render_markdown_with_math(source)}"
                "</section>"
            )
        elif cell_type == "code":
            exec_count = cell.get("execution_count")
            prompt_label = f"In [{exec_count}]:" if exec_count is not None else "In [ ]:"
            code_html = _highlight_code(source, language)
            outputs_html = "".join(
                _render_output(out)
                for out in (cell.get("outputs") or [])
                if isinstance(out, dict)
            )
            outputs_block = (
                f'<div class="nb-outputs">{outputs_html}</div>' if outputs_html.strip() else ""
            )
            rendered_cells.append(
                f'<section class="nb-cell nb-code" data-cell="{idx}">'
                f'<div class="nb-code-row">'
                f'<span class="nb-prompt">{html.escape(prompt_label)}</span>'
                f'<div class="nb-code-body">{code_html}</div>'
                f"</div>"
                f"{outputs_block}"
                "</section>"
            )
        elif cell_type == "raw":
            if source.strip():
                rendered_cells.append(
                    f'<section class="nb-cell nb-raw" data-cell="{idx}">'
                    f"<pre>{html.escape(source)}</pre>"
                    "</section>"
                )

    if not rendered_cells:
        rendered_cells.append('<p class="nb-empty">This notebook has no cells yet.</p>')

    action_links: List[str] = []
    if colab_url:
        action_links.append(
            f'<a class="nb-btn nb-btn-primary" href="{html.escape(colab_url)}" '
            'target="_blank" rel="noopener noreferrer">Open in Colab</a>'
        )
    if download_url:
        action_links.append(
            f'<a class="nb-btn" href="{html.escape(download_url)}" download>Download .ipynb</a>'
        )

    pygments_css = _scoped_pygments_css()
    safe_title = html.escape(title)

    return f"""<!doctype html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title} · Notebook Preview</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css" crossorigin="anonymous">
  <style>
    :root, [data-theme="light"] {{
      --bg: #ffffff;
      --surface: #f8fafc;
      --border: #e2e8f0;
      --text: #0f172a;
      --muted: #475569;
      --accent: #2563eb;
      --accent-hover: #1d4ed8;
      --code-bg: #f8fafc;
      --err-bg: #fef2f2;
      --err-text: #991b1b;
    }}
    [data-theme="dark"] {{
      --bg: #0f172a;
      --surface: #1e293b;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #60a5fa;
      --accent-hover: #3b82f6;
      --code-bg: #1e293b;
      --err-bg: #3b1219;
      --err-text: #fecaca;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.65;
    }}
    .nb-header {{
      position: sticky;
      top: 0;
      z-index: 10;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      padding: 0.85rem 1.5rem;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }}
    .nb-title {{
      margin: 0;
      font-size: 1rem;
      font-weight: 600;
    }}
    .nb-actions {{
      display: flex;
      gap: 0.5rem;
      align-items: center;
    }}
    .nb-btn {{
      display: inline-flex;
      align-items: center;
      padding: 0.4rem 0.85rem;
      border-radius: 0.5rem;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      text-decoration: none;
      font-size: 0.85rem;
      font-weight: 500;
    }}
    .nb-btn:hover {{ border-color: var(--accent); }}
    .nb-btn-primary {{
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }}
    .nb-btn-primary:hover {{ background: var(--accent-hover); }}
    .nb-container {{
      max-width: 920px;
      margin: 0 auto;
      padding: 1.5rem 1.25rem 3rem;
    }}
    .nb-cell {{ margin-bottom: 1.25rem; }}
    .nb-markdown h1, .nb-markdown h2, .nb-markdown h3 {{ margin-top: 1.25rem; margin-bottom: 0.5rem; line-height: 1.3; }}
    .nb-markdown pre {{
      padding: 0.85rem 1rem;
      background: var(--code-bg);
      border: 1px solid var(--border);
      border-radius: 0.5rem;
      overflow-x: auto;
    }}
    .nb-markdown code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.9em;
    }}
    .nb-markdown table {{
      border-collapse: collapse;
      width: 100%;
      margin: 0.75rem 0;
      font-size: 0.92rem;
    }}
    .nb-markdown th, .nb-markdown td {{
      border: 1px solid var(--border);
      padding: 0.45rem 0.7rem;
      text-align: left;
    }}
    .nb-code-row {{
      display: grid;
      grid-template-columns: 76px minmax(0, 1fr);
      gap: 0.65rem;
      align-items: start;
    }}
    .nb-prompt {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.78rem;
      color: var(--muted);
      padding-top: 0.65rem;
      text-align: right;
      user-select: none;
    }}
    .nb-code-body .nb-highlight {{
      margin: 0;
      border-radius: 0.55rem;
      border: 1px solid var(--border);
      background: var(--code-bg);
      overflow-x: auto;
    }}
    .nb-code-body .nb-highlight pre {{
      margin: 0;
      padding: 0.75rem 1rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.86rem;
      line-height: 1.5;
      background: transparent;
    }}
    .nb-outputs {{
      margin-left: 86px;
      margin-top: 0.5rem;
      padding: 0.65rem 0.9rem;
      border-left: 3px solid var(--border);
      background: var(--surface);
      border-radius: 0 0.45rem 0.45rem 0;
      overflow-x: auto;
    }}
    .nb-output-pre {{
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.84rem;
    }}
    .nb-stream-err, .nb-error {{
      background: var(--err-bg);
      color: var(--err-text);
      padding: 0.6rem 0.75rem;
      border-radius: 0.4rem;
    }}
    .nb-output-img img {{
      max-width: 100%;
      height: auto;
      border-radius: 0.35rem;
      background: #ffffff;
    }}
    .nb-output-html table {{
      border-collapse: collapse;
      font-size: 0.85rem;
    }}
    .nb-output-html th, .nb-output-html td {{
      border: 1px solid var(--border);
      padding: 0.3rem 0.55rem;
    }}
    @media (max-width: 640px) {{
      .nb-code-row {{ grid-template-columns: 1fr; gap: 0.25rem; }}
      .nb-prompt {{ text-align: left; padding-top: 0; }}
      .nb-outputs {{ margin-left: 0; }}
    }}
    {pygments_css}
  </style>
</head>
<body>
  <header class="nb-header">
    <h1 class="nb-title">{safe_title}</h1>
    <div class="nb-actions">{"".join(action_links)}</div>
  </header>
  <main class="nb-container">
    {"".join(rendered_cells)}
  </main>
  <script>
    (function() {{
      function applyTheme(t) {{
        if (t === "dark" || t === "light") {{
          document.documentElement.setAttribute("data-theme", t);
        }}
      }}
      var params = new URLSearchParams(window.location.search);
      applyTheme(params.get("theme"));
      window.addEventListener("message", function(ev) {{
        if (ev.data && ev.data.type === "aiclass-theme") {{
          applyTheme(ev.data.theme);
        }}
      }});
    }})();
  </script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js" crossorigin="anonymous"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js" crossorigin="anonymous"
    onload="if (window.renderMathInElement) renderMathInElement(document.body, {{delimiters: [{{left: '$$', right: '$$', display: true}}, {{left: '$', right: '$', display: false}}, {{left: '\\\\[', right: '\\\\]', display: true}}, {{left: '\\\\(', right: '\\\\)', display: false}}]}});"></script>
</body>
</html>
"""


def render_notebook_file(
    notebook_path: Path,
    output_html_path: Path,
    title: str,
    colab_url: Optional[str] = None,
    download_url: Optional[str] = None,
) -> Optional[str]:
    """Render notebook_path to output_html_path. Returns an optional warning on malformed JSON."""
    warning: Optional[str] = None
    try:
        raw = json.loads(notebook_path.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(raw, dict):
            raise ValueError("Top-level notebook JSON is not an object")
    except Exception as exc:
        warning = f"Notebook '{notebook_path.name}' has invalid JSON ({exc}); generated fallback preview."
        raw = {
            "metadata": {},
            "cells": [
                {
                    "cell_type": "markdown",
                    "source": [
                        f"### Preview unavailable for `{notebook_path.name}`\n\n",
                        f"This notebook file could not be parsed as valid `.ipynb` JSON (`{exc}`). ",
                        "You can still download the raw file or re-export it from Colab/Jupyter.",
                    ],
                }
            ],
        }

    rendered = render_notebook_html(
        notebook_data=raw,
        title=title,
        colab_url=colab_url,
        download_url=download_url,
    )
    output_html_path.parent.mkdir(parents=True, exist_ok=True)
    output_html_path.write_text(rendered, encoding="utf-8")
    return warning
