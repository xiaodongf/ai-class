from __future__ import annotations

import json
from pathlib import Path

from sync.content_metadata import extract_html_metadata, extract_notebook_metadata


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
