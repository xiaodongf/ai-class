from __future__ import annotations

import json
from pathlib import Path

from sync.content_metadata import (
    extract_colab_drive_ids,
    extract_embedded_week_number,
    extract_html_metadata,
    extract_notebook_metadata,
    strip_citation_artifacts,
)


def test_extract_html_metadata_from_title_and_paragraph(tmp_path: Path):
    deck = tmp_path / "week3-final.html"
    deck.write_text(
        """<!doctype html><html><head>
        <title>Week 3: Data as Numbers &amp; Visual Intuition</title>
        </head><body>
        <h1>Data as Numbers</h1>
        <p>Level up from static game inventories to AI vector math with NumPy. Second sentence ignored.</p>
        </body></html>""",
        encoding="utf-8",
    )
    title, summary = extract_html_metadata(deck)
    assert title == "Week 3: Data as Numbers & Visual Intuition"
    assert summary == "Level up from static game inventories to AI vector math with NumPy."


def test_extract_html_metadata_prefers_meta_description(tmp_path: Path):
    deck = tmp_path / "index.html"
    deck.write_text(
        """<!doctype html><html><head>
        <title>Python Foundations</title>
        <meta name="description" content="Master Google Colab, variables, and lists. Extra details.">
        </head><body><p>Body paragraph.</p></body></html>""",
        encoding="utf-8",
    )
    title, summary = extract_html_metadata(deck)
    assert title == "Python Foundations"
    assert summary == "Master Google Colab, variables, and lists."


def test_extract_notebook_metadata_strips_emojis_and_greeting(tmp_path: Path):
    nb = tmp_path / "week2.ipynb"
    nb.write_text(
        json.dumps(
            {
                "cells": [
                    {
                        "cell_type": "markdown",
                        "source": [
                            "# 🚀 Week 2 Quests\n",
                            "**Students:** William & Lucy\n",
                            "Welcome back William & Lucy! Tackle 3 core coding quests using list slicing and dictionaries. Extra note.\n",
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    title, summary = extract_notebook_metadata(nb)
    assert title == "Week 2 Quests"
    assert summary == "Tackle 3 core coding quests using list slicing and dictionaries."


def test_extract_embedded_week_number_ignores_ranges():
    assert extract_embedded_week_number("Week 6: Decision Trees") == 6
    assert extract_embedded_week_number("Lesson 4 Lab") == 4
    assert extract_embedded_week_number("Module 10 Transformers") == 10
    assert extract_embedded_week_number("5-Week Python Masterclass Review") is None
    assert extract_embedded_week_number("Weeks 1–5 Summary") is None
    assert extract_embedded_week_number("Weeks 1-3 Homework") is None
    assert extract_embedded_week_number("Linear Regression Playground") is None


def test_extract_colab_drive_ids():
    html_text = (
        '<a href="https://colab.research.google.com/drive/1poZhI4HcTbBy03GSttC1KWs1MWI3d4fh">Lab</a>'
        '<a href="https://colab.research.google.com/drive/1poZhI4HcTbBy03GSttC1KWs1MWI3d4fh?usp=sharing">Again</a>'
        '<a href="https://colab.research.google.com/drive/1Bl3yoKycws3GcWkGbPxVBdDOwJtTGy9f">Lab 2</a>'
    )
    assert extract_colab_drive_ids(html_text) == [
        "1poZhI4HcTbBy03GSttC1KWs1MWI3d4fh",
        "1Bl3yoKycws3GcWkGbPxVBdDOwJtTGy9f",
    ]


def test_strip_citation_artifacts_preserves_code_blocks():
    html_text = (
        "<p>Stop is exclusive[cite: 1]!</p>"
        "<pre><code>items = arr[cite: 1]</code></pre>"
        "<code>x = [cite: 2]</code>"
        "<script>var s = '[cite: 3]';</script>"
        "<p>Check None [cite: 2].</p>"
    )
    cleaned, count = strip_citation_artifacts(html_text)
    assert count == 2
    assert "<p>Stop is exclusive!</p>" in cleaned
    assert "<p>Check None.</p>" in cleaned
    assert "<pre><code>items = arr[cite: 1]</code></pre>" in cleaned
    assert "<code>x = [cite: 2]</code>" in cleaned
    assert "<script>var s = '[cite: 3]';</script>" in cleaned
