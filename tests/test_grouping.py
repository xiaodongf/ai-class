from __future__ import annotations

from sync.config import GitHubConfig, LessonOverride
from sync.drive_source import SourceFile
from sync.grouping import (
    extract_readme_summary,
    humanize_title,
    parse_lesson_key,
    plan_sync_layout,
)


def _sf(rel_path: str, size: int = 100) -> SourceFile:
    return SourceFile(
        source_id=f"id-{rel_path}",
        rel_path=rel_path,
        size=size,
        modified_time="2026-12-06T12:00:00Z",
        md5_checksum="abc123",
    )


def test_parse_lesson_key_variants():
    assert parse_lesson_key("01_intro_to_ai").lesson_id == "01"
    assert parse_lesson_key("01_intro_to_ai").lesson_number == 1
    assert parse_lesson_key("Week 1 - Intro").lesson_id == "01"
    assert parse_lesson_key("Lesson02_NeuralNets").lesson_id == "02"
    assert parse_lesson_key("Module 10 Transformers").lesson_id == "10"
    assert parse_lesson_key("bonus_prompting").lesson_id == "bonus-prompting"
    assert parse_lesson_key("bonus_prompting").lesson_number is None


def test_humanize_title_preserves_ai_acronyms():
    assert humanize_title("intro_to_ai_and_llm") == "Intro to AI and LLM"
    assert humanize_title("cnn_with_pytorch_api") == "CNN with PyTorch API"
    assert humanize_title("NeuralNets") == "Neural Nets"


def test_flat_and_multifile_subfolder_grouping():
    gh = GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True)
    files = [
        _sf("01_intro_to_ai.html", 2048),
        _sf("01_intro_lab.ipynb", 4096),
        _sf("shared_logo.png", 512),
        _sf("Week 2 - Neural Networks/index.html", 3072),
        _sf("Week 2 - Neural Networks/deck.css", 500),
        _sf("Week 2 - Neural Networks/assets/diagram.svg", 900),
        _sf("Week 2 - Neural Networks/lab_nn.ipynb", 8192),
        _sf("Week 2 - Neural Networks/README.md", 200),
        _sf("10_final_project.html", 1500),
    ]
    readmes = {
        "Week 2 - Neural Networks/README.md": "Build your first neural network from scratch.",
    }

    copies, lessons = plan_sync_layout(files, gh, overrides={}, readme_texts=readmes)

    # Numeric natural order: 01, 02, 10 (not lexicographical 01, 10, 02)
    assert [l.id for l in lessons] == ["01", "02", "10"]

    # Lesson 01 pairs flat deck + flat notebook
    l1 = lessons[0]
    assert l1.title == "Intro to AI"
    assert len(l1.decks) == 1
    assert l1.decks[0].url == "/content/decks/01_intro_to_ai.html"
    assert l1.decks[0].multi_file is False
    assert len(l1.notebooks) == 1
    assert (
        l1.notebooks[0].colab_url
        == "https://colab.research.google.com/github/xiaodongf/ai-class/blob/main/site/content/notebooks/01_intro_lab.ipynb"
    )
    assert l1.notebooks[0].download_url == "/download/notebooks/01_intro_lab.ipynb"

    # Lesson 02 pairs multi-file folder deck (index.html) + nested notebook + README description
    l2 = lessons[1]
    assert l2.title == "Neural Networks"
    assert l2.description == "Build your first neural network from scratch."
    assert len(l2.decks) == 1
    assert l2.decks[0].multi_file is True
    assert l2.decks[0].url == "/content/decks/Week%202%20-%20Neural%20Networks/index.html"
    assert len(l2.notebooks) == 1
    assert (
        l2.notebooks[0].colab_url
        == "https://colab.research.google.com/github/xiaodongf/ai-class/blob/main/site/content/notebooks/Week%202%20-%20Neural%20Networks/lab_nn.ipynb"
    )

    # Root asset copied alongside flat decks, not turned into a lesson
    asset_copies = {c.content_rel_path for c in copies if c.kind == "asset"}
    assert "decks/shared_logo.png" in asset_copies
    assert "decks/Week 2 - Neural Networks/deck.css" in asset_copies
    assert "decks/Week 2 - Neural Networks/assets/diagram.svg" in asset_copies


def test_overrides_and_hidden_lessons():
    gh = GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=False)
    files = [_sf("01_basics.html"), _sf("02_secret.html")]
    overrides = {
        "01": LessonOverride(title="Custom Kickoff", description="Welcome!", date="2026-12-10"),
        "02": LessonOverride(hidden=True),
    }

    copies, lessons = plan_sync_layout(files, gh, overrides=overrides)
    assert [l.id for l in lessons] == ["01"]
    assert lessons[0].title == "Custom Kickoff"
    assert lessons[0].description == "Welcome!"
    assert lessons[0].date == "2026-12-10"
    assert all(c.lesson_id != "02" for c in copies)


def test_extract_readme_summary():
    md = "# Week 2\n\nLearn **gradient descent** and [PyTorch](https://pytorch.org) basics.\n\nSecond paragraph."
    assert extract_readme_summary(md) == "Learn gradient descent and PyTorch basics."


def test_google_slides_embedded_week_and_github_notebook_links():
    from sync.drive_source import SLIDES_MIME_TYPE

    gh = GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True)
    files = [
        SourceFile(
            source_id="slides-w1",
            rel_path="Python Foundations: Week 1 & Data Structures",
            size=3464621,
            modified_time="2026-08-30T21:31:01Z",
            mime_type=SLIDES_MIME_TYPE,
        ),
        _sf("chap1.ipynb", 26298),
    ]
    copies, lessons = plan_sync_layout(files, gh, overrides={})
    assert len(lessons) == 1
    l1 = lessons[0]
    assert l1.id == "01"
    assert l1.title == "Python Foundations: Week 1 & Data Structures"
    assert l1.decks[0].url == "/content/decks/python-foundations-week-1-data-structures/index.html"
    assert l1.decks[0].multi_file is True
    assert (
        l1.notebooks[0].github_url
        == "https://github.com/xiaodongf/ai-class/blob/main/site/content/notebooks/chap1.ipynb"
    )
    assert any(c.kind == "slides_pdf" for c in copies)


def test_auto_organize_lessons_smart_hybrid_tiers():
    from sync.grouping import auto_organize_lessons

    gh = GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True)
    files = [
        SourceFile(
            source_id="deck-embedded",
            rel_path="decision_trees_deck.html",
            size=100,
            modified_time="2026-12-13T18:00:00Z",
        ),
        SourceFile(
            source_id="deck-ml",
            rel_path="ml_intro.html",
            size=100,
            modified_time="2026-12-06T20:00:00Z",
        ),
        SourceFile(
            source_id="nb-ml-id-123456",
            rel_path="regression_playground.ipynb",
            size=200,
            modified_time="2026-12-06T21:00:00Z",
        ),
        SourceFile(
            source_id="deck-bonus-a",
            rel_path="alpha_topic.html",
            size=100,
            modified_time="2026-12-20T18:00:00Z",
        ),
        SourceFile(
            source_id="nb-bonus-b",
            rel_path="beta_exercise.ipynb",
            size=100,
            modified_time="2026-12-20T19:00:00Z",
        ),
    ]
    _, lessons = plan_sync_layout(files, gh, overrides={}, notebooks_mode="colab_drive_link")
    organized = auto_organize_lessons(
        lessons=lessons,
        lesson_overrides={},
        explicit_keys=set(),
        deck_colab_ids={"ml_intro.html": ["nb-ml-id-123456"]},
        notebook_source_ids={"regression_playground.ipynb": "nb-ml-id-123456"},
        embedded_weeks={("deck", "decision_trees_deck.html"): 6},
        item_dates={
            ("deck", "decision_trees_deck.html"): "2026-12-13T18:00:00Z",
            ("deck", "ml_intro.html"): "2026-12-06T20:00:00Z",
            ("notebook", "regression_playground.ipynb"): "2026-12-06T21:00:00Z",
            ("deck", "alpha_topic.html"): "2026-12-20T18:00:00Z",
            ("notebook", "beta_exercise.ipynb"): "2026-12-20T19:00:00Z",
        },
    )

    by_id = {l.id: l for l in organized}
    # Tier 3: embedded Week 6 attaches to lesson 06 and sorts first
    assert organized[0].id == "06"
    assert [d.filename for d in by_id["06"].decks] == ["decision_trees_deck.html"]

    # Tier 4: Colab cross-link pairs unrelated filenames together
    assert "ml-intro" in by_id
    assert [d.filename for d in by_id["ml-intro"].decks] == ["ml_intro.html"]
    assert [n.filename for n in by_id["ml-intro"].notebooks] == ["regression_playground.ipynb"]

    # Tier 5: Two unnumbered files from same ISO week merge into one session group
    assert "session-2026-w51" in by_id
    assert [d.filename for d in by_id["session-2026-w51"].decks] == ["alpha_topic.html"]
    assert [n.filename for n in by_id["session-2026-w51"].notebooks] == ["beta_exercise.ipynb"]
    assert by_id["session-2026-w51"].date == "2026-12-20"


def test_auto_organize_preserves_standalone_unnumbered_slug_id():
    from sync.grouping import auto_organize_lessons

    gh = GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True)
    files = [
        SourceFile(
            source_id="solo-deck",
            rel_path="bonus_workshop.html",
            size=100,
            modified_time="2026-12-27T18:00:00Z",
        )
    ]
    _, lessons = plan_sync_layout(files, gh, overrides={}, notebooks_mode="colab_drive_link")
    organized = auto_organize_lessons(
        lessons=lessons,
        lesson_overrides={},
        item_dates={("deck", "bonus_workshop.html"): "2026-12-27T18:00:00Z"},
    )
    assert len(organized) == 1
    assert organized[0].id == "bonus-workshop"
    assert organized[0].date == "2026-12-27"
