from __future__ import annotations

import html
import json
from pathlib import Path
from typing import List


from sync.content_metadata import extract_pdf_first_slide_summary


def render_slides_deck_html(
    title: str,
    slide_rel_paths: List[str],
    description: str = "",
) -> str:
    """Build a standalone, keyboard-navigable HTML slide deck from slide image paths."""
    safe_title = html.escape(title)
    meta_desc = (
        f'\n  <meta name="description" content="{html.escape(description)}">'
        if description
        else ""
    )
    slides_json = json.dumps(slide_rel_paths)
    total = len(slide_rel_paths)

    thumb_items = "\n".join(
        f'      <button type="button" class="thumb-btn" data-index="{idx}" aria-label="Go to slide {idx + 1}">'
        f'<img src="{html.escape(src)}" alt="Slide {idx + 1} thumbnail" loading="lazy">'
        f'<span>{idx + 1}</span></button>'
        for idx, src in enumerate(slide_rel_paths)
    )

    first_src = html.escape(slide_rel_paths[0]) if slide_rel_paths else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>{meta_desc}
  <style>
    :root {{
      --bg: #0f172a;
      --bar: #111a2e;
      --border: #1e293b;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #3b82f6;
      --accent-hover: #2563eb;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0;
      padding: 0;
      width: 100%;
      height: 100%;
      overflow: hidden;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    }}
    .deck-shell {{
      display: flex;
      flex-direction: column;
      height: 100%;
      width: 100%;
    }}
    .stage {{
      position: relative;
      flex: 1 1 auto;
      min-height: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1rem 3.5rem;
      user-select: none;
    }}
    .slide-img {{
      max-width: 100%;
      max-height: 100%;
      width: auto;
      height: auto;
      object-fit: contain;
      border-radius: 0.5rem;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
      background: #ffffff;
    }}
    .nav-arrow {{
      position: absolute;
      top: 50%;
      transform: translateY(-50%);
      width: 2.75rem;
      height: 2.75rem;
      border-radius: 999px;
      border: 1px solid rgba(255, 255, 255, 0.16);
      background: rgba(15, 23, 42, 0.72);
      color: var(--text);
      font-size: 1.25rem;
      cursor: pointer;
      display: grid;
      place-items: center;
      transition: background-color 0.15s ease, opacity 0.15s ease;
    }}
    .nav-arrow:hover:not(:disabled) {{
      background: var(--accent);
      border-color: var(--accent);
    }}
    .nav-arrow:disabled {{
      opacity: 0.25;
      cursor: default;
    }}
    .nav-prev {{ left: 0.75rem; }}
    .nav-next {{ right: 0.75rem; }}
    .progress-track {{
      height: 3px;
      width: 100%;
      background: var(--border);
    }}
    .progress-fill {{
      height: 100%;
      width: 0%;
      background: var(--accent);
      transition: width 0.2s ease;
    }}
    .controls {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      padding: 0.55rem 1rem;
      background: var(--bar);
      border-top: 1px solid var(--border);
      font-size: 0.85rem;
    }}
    .deck-name {{
      font-weight: 600;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      max-width: 45vw;
    }}
    .ctrl-group {{
      display: flex;
      align-items: center;
      gap: 0.45rem;
    }}
    .ctrl-btn {{
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.05);
      color: var(--text);
      border-radius: 0.45rem;
      padding: 0.35rem 0.7rem;
      font: inherit;
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .ctrl-btn:hover:not(:disabled) {{
      background: var(--accent-hover);
      border-color: var(--accent-hover);
    }}
    .ctrl-btn:disabled {{
      opacity: 0.35;
      cursor: default;
    }}
    .counter {{
      min-width: 4.5rem;
      text-align: center;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      font-weight: 600;
    }}
    .thumb-strip {{
      display: flex;
      gap: 0.6rem;
      padding: 0.65rem 1rem;
      background: #090e1a;
      border-top: 1px solid var(--border);
      overflow-x: auto;
    }}
    .thumb-strip[hidden] {{
      display: none;
    }}
    .thumb-btn {{
      flex: 0 0 auto;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 0.25rem;
      padding: 0.25rem;
      border-radius: 0.4rem;
      border: 2px solid transparent;
      background: transparent;
      color: var(--muted);
      font: inherit;
      font-size: 0.72rem;
      cursor: pointer;
    }}
    .thumb-btn img {{
      height: 54px;
      width: auto;
      border-radius: 0.25rem;
      display: block;
      background: #ffffff;
    }}
    .thumb-btn.is-active {{
      border-color: var(--accent);
      color: var(--text);
    }}
    @media (max-width: 640px) {{
      .stage {{ padding: 0.5rem; }}
      .nav-arrow {{ width: 2.2rem; height: 2.2rem; font-size: 1rem; }}
      .deck-name {{ display: none; }}
    }}
  </style>
</head>
<body>
  <div class="deck-shell" id="deck-shell">
    <main class="stage" id="stage">
      <button type="button" class="nav-arrow nav-prev" id="prev-arrow" aria-label="Previous slide">&#8592;</button>
      <img id="slide-img" class="slide-img" src="{first_src}" alt="{safe_title} — Slide 1 of {total}">
      <button type="button" class="nav-arrow nav-next" id="next-arrow" aria-label="Next slide">&#8594;</button>
    </main>

    <div class="progress-track" aria-hidden="true"><div class="progress-fill" id="progress-fill"></div></div>

    <div class="thumb-strip" id="thumb-strip" hidden aria-label="Slide thumbnails">
{thumb_items}
    </div>

    <footer class="controls">
      <span class="deck-name" title="{safe_title}">{safe_title}</span>
      <div class="ctrl-group">
        <button type="button" class="ctrl-btn" id="prev-btn">Prev</button>
        <span class="counter" id="counter">1 / {total}</span>
        <button type="button" class="ctrl-btn" id="next-btn">Next</button>
      </div>
      <div class="ctrl-group">
        <button type="button" class="ctrl-btn" id="thumbs-btn" aria-expanded="false">Slides</button>
        <button type="button" class="ctrl-btn" id="fs-btn">Fullscreen</button>
      </div>
    </footer>
  </div>

  <script>
    (() => {{
      const slides = {slides_json};
      const total = slides.length;
      let current = 0;

      const img = document.getElementById("slide-img");
      const counter = document.getElementById("counter");
      const progress = document.getElementById("progress-fill");
      const prevBtn = document.getElementById("prev-btn");
      const nextBtn = document.getElementById("next-btn");
      const prevArrow = document.getElementById("prev-arrow");
      const nextArrow = document.getElementById("next-arrow");
      const thumbsBtn = document.getElementById("thumbs-btn");
      const thumbStrip = document.getElementById("thumb-strip");
      const fsBtn = document.getElementById("fs-btn");
      const shell = document.getElementById("deck-shell");
      const stage = document.getElementById("stage");

      function preload(idx) {{
        if (idx >= 0 && idx < total) {{
          const pre = new Image();
          pre.src = slides[idx];
        }}
      }}

      function go(idx) {{
        if (total === 0) return;
        current = Math.max(0, Math.min(total - 1, idx));
        img.src = slides[current];
        img.alt = `{safe_title} — Slide ${{current + 1}} of ${{total}}`;
        counter.textContent = `${{current + 1}} / ${{total}}`;
        progress.style.width = `${{((current + 1) / total) * 100}}%`;
        prevBtn.disabled = prevArrow.disabled = current === 0;
        nextBtn.disabled = nextArrow.disabled = current === total - 1;
        window.history.replaceState(null, "", `#slide-${{current + 1}}`);

        for (const btn of thumbStrip.querySelectorAll(".thumb-btn")) {{
          const active = Number(btn.dataset.index) === current;
          btn.classList.toggle("is-active", active);
          if (active && !thumbStrip.hidden) {{
            btn.scrollIntoView({{ block: "nearest", inline: "center", behavior: "smooth" }});
          }}
        }}
        preload(current + 1);
        preload(current - 1);
      }}

      prevBtn.addEventListener("click", () => go(current - 1));
      nextBtn.addEventListener("click", () => go(current + 1));
      prevArrow.addEventListener("click", () => go(current - 1));
      nextArrow.addEventListener("click", () => go(current + 1));

      thumbsBtn.addEventListener("click", () => {{
        thumbStrip.hidden = !thumbStrip.hidden;
        thumbsBtn.setAttribute("aria-expanded", String(!thumbStrip.hidden));
      }});

      for (const btn of thumbStrip.querySelectorAll(".thumb-btn")) {{
        btn.addEventListener("click", () => go(Number(btn.dataset.index)));
      }}

      fsBtn.addEventListener("click", () => {{
        if (document.fullscreenElement) {{
          document.exitFullscreen().catch(() => {{}});
        }} else if (shell.requestFullscreen) {{
          shell.requestFullscreen().catch(() => {{}});
        }}
      }});

      document.addEventListener("keydown", (ev) => {{
        if (ev.key === "ArrowRight" || ev.key === "PageDown" || ev.key === " ") {{
          ev.preventDefault();
          go(current + 1);
        }} else if (ev.key === "ArrowLeft" || ev.key === "PageUp") {{
          ev.preventDefault();
          go(current - 1);
        }} else if (ev.key === "Home") {{
          ev.preventDefault();
          go(0);
        }} else if (ev.key === "End") {{
          ev.preventDefault();
          go(total - 1);
        }} else if (ev.key === "f" || ev.key === "F") {{
          fsBtn.click();
        }}
      }});

      let touchStartX = null;
      stage.addEventListener("touchstart", (ev) => {{
        if (ev.touches.length === 1) touchStartX = ev.touches[0].clientX;
      }}, {{ passive: true }});
      stage.addEventListener("touchend", (ev) => {{
        if (touchStartX === null || ev.changedTouches.length !== 1) return;
        const dx = ev.changedTouches[0].clientX - touchStartX;
        touchStartX = null;
        if (Math.abs(dx) > 45) go(dx < 0 ? current + 1 : current - 1);
      }}, {{ passive: true }});

      const hashMatch = window.location.hash.match(/^#slide-(\d+)$/);
      go(hashMatch ? Number(hashMatch[1]) - 1 : 0);
    }})();
  </script>
</body>
</html>
"""


def render_slides_pdf_to_html_deck(
    pdf_path: Path,
    output_dir: Path,
    title: str,
    scale: float = 2.0,
) -> List[str]:
    """Render each page of a Slides-exported PDF to crisp WebP images + interactive index.html.

    Returns POSIX relative paths created inside output_dir (e.g. ["index.html", "slides/slide-01.webp", ...]).
    """
    import pypdfium2 as pdfium

    slides_dir = output_dir / "slides"
    slides_dir.mkdir(parents=True, exist_ok=True)

    # Remove stale slide images if the updated deck has fewer pages.
    for old_img in slides_dir.glob("slide-*.*"):
        old_img.unlink()

    doc = pdfium.PdfDocument(str(pdf_path))
    slide_rel_paths: List[str] = []
    try:
        page_count = len(doc)
        for idx in range(page_count):
            page = doc[idx]
            bitmap = page.render(scale=scale)
            pil_image = bitmap.to_pil()
            filename = f"slide-{idx + 1:02d}.webp"
            out_img = slides_dir / filename
            pil_image.save(str(out_img), format="WEBP", quality=86, method=4)
            slide_rel_paths.append(f"slides/{filename}")
            page.close()
    finally:
        doc.close()

    description = extract_pdf_first_slide_summary(pdf_path, deck_title=title)
    index_html = render_slides_deck_html(
        title=title,
        slide_rel_paths=slide_rel_paths,
        description=description,
    )
    (output_dir / "index.html").write_text(index_html, encoding="utf-8")

    return ["index.html", *slide_rel_paths]
