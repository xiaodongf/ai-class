from __future__ import annotations

import json
from pathlib import Path

from sync.config import DriveConfig, GitHubConfig, SiteConfig, SyncConfig
from sync.drive_source import LocalDirSource
from sync.pipeline import run_sync


def _make_notebook_json(code: str = "print('hello')") -> str:
    return json.dumps(
        {
            "nbformat": 4,
            "nbformat_minor": 5,
            "metadata": {"language_info": {"name": "python"}},
            "cells": [
                {"cell_type": "markdown", "source": ["# Lab\n", "Test cell"]},
                {
                    "cell_type": "code",
                    "execution_count": 1,
                    "source": [code],
                    "outputs": [{"output_type": "stream", "name": "stdout", "text": ["hello\n"]}],
                },
            ],
        }
    )


def _test_config(notebooks_mode: str = "github") -> SyncConfig:
    return SyncConfig(
        drive=DriveConfig(
            folder_id="1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG",
            notebooks_mode=notebooks_mode,
        ),
        github=GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True),
        site=SiteConfig(),
        lessons={},
    )


def test_end_to_end_mirror_sync_preserves_index_and_exposes_zero_drive_links(tmp_path: Path):
    drive_dir = tmp_path / "mock_drive"
    repo_root = tmp_path / "repo"
    (repo_root / "site").mkdir(parents=True)
    index_html = repo_root / "site" / "index.html"
    custom_html = "<!doctype html><html><body>CUSTOM HAND-EDITED SITE</body></html>"
    index_html.write_text(custom_html, encoding="utf-8")

    # Populate mock Drive with flat files, multi-file subfolder, and drafts.
    drive_dir.mkdir()
    (drive_dir / "01_intro_to_ai.html").write_text("<h1>Slide 1</h1>", encoding="utf-8")
    (drive_dir / "01_intro_lab.ipynb").write_text(_make_notebook_json(), encoding="utf-8")
    (drive_dir / "_03_draft_deck.html").write_text("<h1>Draft</h1>", encoding="utf-8")

    folder = drive_dir / "02_neural_nets"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(
        "<link rel='stylesheet' href='deck.css'><img src='assets/diagram.svg'>",
        encoding="utf-8",
    )
    (folder / "deck.css").write_text("body { color: #111; }", encoding="utf-8")
    (folder / "assets" / "diagram.svg").write_text("<svg></svg>", encoding="utf-8")
    (folder / "README.md").write_text("# Neural Nets\n\nUnderstand layers and backprop.", encoding="utf-8")
    (folder / "nn_lab.ipynb").write_text(_make_notebook_json("print('nn')"), encoding="utf-8")

    draft_folder = drive_dir / "_draft_week04"
    draft_folder.mkdir()
    (draft_folder / "index.html").write_text("<h1>Secret draft</h1>", encoding="utf-8")

    cfg = _test_config()
    source = LocalDirSource(drive_dir)

    # Dry run does not write files
    dry = run_sync(cfg, source, repo_root, dry_run=True)
    assert dry.dry_run is True
    assert len(dry.added) == 6
    assert not (repo_root / "site" / "data" / "manifest.json").exists()

    # Real sync
    report = run_sync(cfg, source, repo_root, dry_run=False)
    assert report.lesson_count == 2
    assert report.deck_count == 2
    assert report.notebook_count == 2
    assert report.leak_warnings == []
    assert any("_03_draft_deck.html" in d for d in report.skipped_drafts)
    assert any("_draft_week04/" in d for d in report.skipped_drafts)

    # Hand-edited index.html MUST remain untouched
    assert index_html.read_text(encoding="utf-8") == custom_html

    # Verify mirrored files & rendered previews exist
    assert (repo_root / "site" / "content" / "decks" / "01_intro_to_ai.html").is_file()
    assert (repo_root / "site" / "content" / "decks" / "02_neural_nets" / "index.html").is_file()
    assert (repo_root / "site" / "content" / "decks" / "02_neural_nets" / "assets" / "diagram.svg").is_file()
    assert (repo_root / "site" / "content" / "notebooks" / "01_intro_lab.ipynb").is_file()
    assert (repo_root / "site" / "content" / "notebooks" / "02_neural_nets" / "nn_lab.ipynb").is_file()
    assert (repo_root / "site" / "content" / "notebook_previews" / "01-intro-lab.html").is_file()
    assert (repo_root / "site" / "content" / "notebook_previews" / "02-neural-nets--nn-lab.html").is_file()

    # Manifest must contain zero Google Drive links or folder IDs
    manifest_text = (repo_root / "site" / "data" / "manifest.json").read_text(encoding="utf-8")
    assert "drive.google.com" not in manifest_text
    assert "docs.google.com" not in manifest_text
    assert cfg.drive.folder_id not in manifest_text
    manifest = json.loads(manifest_text)
    assert manifest["lessons"][1]["description"] == "Understand layers and backprop."

    # Strict mirror deletion: delete lesson 01 notebook and rename deck to draft
    (drive_dir / "01_intro_lab.ipynb").unlink()
    (drive_dir / "01_intro_to_ai.html").rename(drive_dir / "_01_intro_to_ai.html")

    report2 = run_sync(cfg, source, repo_root, dry_run=False)
    assert report2.lesson_count == 1
    assert "decks/01_intro_to_ai.html" in report2.removed
    assert "notebooks/01_intro_lab.ipynb" in report2.removed
    assert "notebook_previews/01-intro-lab.html" in report2.removed
    assert not (repo_root / "site" / "content" / "decks" / "01_intro_to_ai.html").exists()
    assert not (repo_root / "site" / "content" / "notebooks" / "01_intro_lab.ipynb").exists()
    assert not (repo_root / "site" / "content" / "notebook_previews" / "01-intro-lab.html").exists()


def test_colab_drive_link_mode_links_directly_without_downloading_notebooks(tmp_path: Path):
    from sync.drive_source import ContentSource, SourceFile

    class _FakeDrive(ContentSource):
        def list_files(self, draft_prefixes):
            return (
                [
                    SourceFile(
                        source_id="drive-deck-1",
                        rel_path="01_intro.html",
                        size=50,
                        modified_time="2026-12-06T00:00:00Z",
                    ),
                    SourceFile(
                        source_id="1nne08GJsjaXuIKPu0ozgy59pwDCzETUP",
                        rel_path="01_lab.ipynb",
                        size=200,
                        modified_time="2026-12-06T00:00:00Z",
                    ),
                ],
                [],
                [],
            )

        def download_file(self, item, destination):
            destination.parent.mkdir(parents=True, exist_ok=True)
            if item.rel_path.endswith(".html"):
                destination.write_text("<h1>Intro</h1><p>Overview sentence for testing.</p>", encoding="utf-8")
            else:
                destination.write_text(_make_notebook_json(), encoding="utf-8")

    repo_root = tmp_path / "repo"
    (repo_root / "site").mkdir(parents=True)
    cfg = _test_config(notebooks_mode="colab_drive_link")
    report = run_sync(cfg, _FakeDrive(), repo_root, dry_run=False)

    assert report.lesson_count == 1
    assert report.deck_count == 1
    assert report.notebook_count == 1
    assert (repo_root / "site" / "content" / "decks" / "01_intro.html").is_file()
    assert not (repo_root / "site" / "content" / "notebooks").exists()
    assert not (repo_root / "site" / "content" / "notebook_previews").exists()

    manifest = json.loads((repo_root / "site" / "data" / "manifest.json").read_text(encoding="utf-8"))
    nb = manifest["lessons"][0]["notebooks"][0]
    assert nb["colab_url"] == "https://colab.research.google.com/drive/1nne08GJsjaXuIKPu0ozgy59pwDCzETUP"
    assert nb["preview_url"] is None
    assert nb["download_url"] is None
    assert nb["github_url"] is None


def test_ignore_files_and_notebook_metadata_cache(tmp_path: Path):
    from sync.drive_source import ContentSource, SourceFile

    download_counts = {}

    class _CountingDrive(ContentSource):
        def list_files(self, draft_prefixes):
            return (
                [
                    SourceFile(
                        source_id="nb-good",
                        rel_path="01_lab.ipynb",
                        size=200,
                        modified_time="2026-12-06T00:00:00Z",
                        md5_checksum="md5-good",
                    ),
                    SourceFile(
                        source_id="nb-bad",
                        rel_path="week4-5.ipynb",
                        size=100,
                        modified_time="2026-12-06T00:00:00Z",
                        md5_checksum="md5-bad",
                    ),
                ],
                [],
                [],
            )

        def download_file(self, item, destination):
            download_counts[item.rel_path] = download_counts.get(item.rel_path, 0) + 1
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(_make_notebook_json(), encoding="utf-8")

    repo_root = tmp_path / "repo"
    (repo_root / "site").mkdir(parents=True)
    cfg = SyncConfig(
        drive=DriveConfig(
            folder_id="1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG",
            notebooks_mode="colab_drive_link",
            ignore_files=["week4-5.ipynb"],
        ),
        github=GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True),
        site=SiteConfig(),
        lessons={},
    )
    source = _CountingDrive()

    report1 = run_sync(cfg, source, repo_root, dry_run=False)
    assert report1.notebook_count == 1
    assert download_counts == {"01_lab.ipynb": 1}
    assert any("week4-5.ipynb" in d for d in report1.skipped_drafts)
    assert report1.leak_warnings == []

    # Second sync with unchanged md5 reuses cached notebook metadata instead of re-downloading.
    report2 = run_sync(cfg, source, repo_root, dry_run=False)
    assert report2.notebook_count == 1
    assert download_counts == {"01_lab.ipynb": 1}
    manifest = json.loads((repo_root / "site" / "data" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["lessons"][0]["notebooks"][0]["title"] == "Lab"


def test_pipeline_auto_pairs_colab_deck_and_strips_citations(tmp_path: Path):
    from sync.drive_source import ContentSource, SourceFile

    linked_nb_id = "1poZhI4HcTbBy03GSttC1KWs1MWI3d4fh"

    class _PairingDrive(ContentSource):
        def list_files(self, draft_prefixes):
            return (
                [
                    SourceFile(
                        source_id="deck-ml",
                        rel_path="ml_linear_regression.html",
                        size=120,
                        modified_time="2026-12-06T20:00:00Z",
                        created_time="2026-12-06T19:00:00Z",
                        md5_checksum="md5-deck-1",
                    ),
                    SourceFile(
                        source_id=linked_nb_id,
                        rel_path="fundamentals_lab.ipynb",
                        size=220,
                        modified_time="2026-12-06T21:00:00Z",
                        created_time="2026-12-06T19:30:00Z",
                        md5_checksum="md5-nb-1",
                    ),
                ],
                [],
                [],
            )

        def download_file(self, item, destination):
            destination.parent.mkdir(parents=True, exist_ok=True)
            if item.rel_path.endswith(".html"):
                destination.write_text(
                    "<html><head><title>Linear Regression</title></head>"
                    "<body><p>Learn regression from data [cite: 1].</p>"
                    "<code>arr[cite: 2]</code>"
                    f"<a href='https://colab.research.google.com/drive/{linked_nb_id}'>Open Lab</a>"
                    "</body></html>",
                    encoding="utf-8",
                )
            else:
                destination.write_text(_make_notebook_json(), encoding="utf-8")

    repo_root = tmp_path / "repo"
    (repo_root / "site").mkdir(parents=True)
    index_html = repo_root / "site" / "index.html"
    index_html.write_text("<html><body>KEEP ME</body></html>", encoding="utf-8")

    cfg = SyncConfig(
        drive=DriveConfig(
            folder_id="1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG",
            notebooks_mode="colab_drive_link",
        ),
        github=GitHubConfig(owner="xiaodongf", repo="ai-class", branch="main", colab_links=True),
        site=SiteConfig(),
        lessons={},
        file_groups={},  # Zero manual grouping rules!
    )

    report = run_sync(cfg, _PairingDrive(), repo_root, dry_run=False)
    assert report.lesson_count == 1
    assert report.deck_count == 1
    assert report.notebook_count == 1
    assert any("citation marker" in w for w in report.source_warnings)
    assert index_html.read_text(encoding="utf-8") == "<html><body>KEEP ME</body></html>"

    deck_html = (repo_root / "site" / "content" / "decks" / "ml_linear_regression.html").read_text(
        encoding="utf-8"
    )
    assert "Learn regression from data." in deck_html
    assert "<code>arr[cite: 2]</code>" in deck_html

    manifest = json.loads((repo_root / "site" / "data" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["lessons"]) == 1
    lesson = manifest["lessons"][0]
    assert len(lesson["decks"]) == 1
    assert len(lesson["notebooks"]) == 1
    assert lesson["notebooks"][0]["colab_url"] == f"https://colab.research.google.com/drive/{linked_nb_id}"
