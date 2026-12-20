from __future__ import annotations

from sync.slides_renderer import render_slides_deck_html


def test_render_slides_deck_html_includes_meta_controls_and_navigation():
    out = render_slides_deck_html(
        title="Week 1 & Data Structures",
        slide_rel_paths=["slides/slide-01.webp", "slides/slide-02.webp"],
        description="Learn Python lists, dicts, and Colab fundamentals.",
    )
    assert "<title>Week 1 &amp; Data Structures</title>" in out
    assert (
        '<meta name="description" content="Learn Python lists, dicts, and Colab fundamentals.">'
        in out
    )
    assert 'slides/slide-01.webp' in out
    assert 'slides/slide-02.webp' in out
    assert "1 / 2" in out
    assert "ArrowRight" in out
    assert "Fullscreen" in out
