from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set

from sync.config import SyncConfig
from sync.drive_source import ContentSource, SourceFile
from sync.content_metadata import (
    extract_colab_drive_ids,
    extract_embedded_week_number,
    strip_citation_artifacts,
)
from sync.grouping import (
    LessonGroup,
    PlannedCopy,
    auto_organize_lessons,
    enrich_lessons_from_content,
    extract_readme_summary,
    notebook_preview_slug,
    plan_sync_layout,
)
from sync.notebook_renderer import render_notebook_file
from sync.sanitizer import LargeFileWarning, LeakFinding, scan_directory_for_issues
from sync.slides_renderer import render_slides_pdf_to_html_deck

MANAGED_SUBDIRS = ("decks", "notebooks", "notebook_previews")


@dataclass
class SyncReport:
    dry_run: bool
    added: List[str] = field(default_factory=list)
    updated: List[str] = field(default_factory=list)
    unchanged: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    skipped_drafts: List[str] = field(default_factory=list)
    source_warnings: List[str] = field(default_factory=list)
    leak_warnings: List[LeakFinding] = field(default_factory=list)
    large_file_warnings: List[LargeFileWarning] = field(default_factory=list)
    lesson_count: int = 0
    deck_count: int = 0
    notebook_count: int = 0

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.updated or self.removed)


def _load_sync_state(state_path: Path) -> Dict[str, dict]:
    if not state_path.is_file():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_sync_state(state_path: Path, state: Dict[str, dict]) -> None:
    state_path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _needs_download(
    copy_item: PlannedCopy,
    dest_path: Path,
    prev_state: Dict[str, dict],
) -> bool:
    if not dest_path.is_file():
        return True
    prev = prev_state.get(copy_item.content_rel_path)
    if not isinstance(prev, dict):
        return True
    if copy_item.source.md5_checksum and prev.get("md5") == copy_item.source.md5_checksum:
        return False
    if (
        copy_item.source.modified_time
        and prev.get("modified_time") == copy_item.source.modified_time
        and prev.get("size") == copy_item.source.size
    ):
        return False
    return True


def _prune_empty_dirs(root: Path) -> None:
    if not root.is_dir():
        return
    for subdir in sorted(root.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if subdir.is_dir():
            try:
                subdir.rmdir()
            except OSError:
                pass


def _serialize_manifest(
    config: SyncConfig,
    lessons: List[LessonGroup],
    synced_at: str,
) -> dict:
    """Serialize site/data/manifest.json.

    In `github` mode, emits zero Drive IDs or URLs. In `colab_drive_link` mode,
    emits direct `colab.research.google.com/drive/<id>` links for notebooks.
    """
    return {
        "schema_version": 1,
        "synced_at": synced_at,
        "site": {
            "title": config.site.title,
            "tagline": config.site.tagline,
            "default_theme": config.site.default_theme,
            "colab_links_enabled": (
                config.github.colab_links or config.drive.notebooks_mode == "colab_drive_link"
            ),
        },
        "stats": {
            "lessons": len(lessons),
            "decks": sum(len(lesson.decks) for lesson in lessons),
            "notebooks": sum(len(lesson.notebooks) for lesson in lessons),
        },
        "lessons": [
            {
                "id": lesson.id,
                "number": lesson.number,
                "title": lesson.title,
                "description": lesson.description,
                "date": lesson.date,
                "decks": [
                    {
                        "id": deck.id,
                        "title": deck.title,
                        "summary": deck.summary,
                        "filename": deck.filename,
                        "url": deck.url,
                        "multi_file": deck.multi_file,
                        "modified_time": deck.modified_time,
                        "size": deck.size,
                    }
                    for deck in lesson.decks
                ],
                "notebooks": [
                    {
                        "id": nb.id,
                        "title": nb.title,
                        "summary": nb.summary,
                        "filename": nb.filename,
                        "preview_url": nb.preview_url,
                        "download_url": nb.download_url,
                        "colab_url": nb.colab_url,
                        "github_url": nb.github_url,
                        "modified_time": nb.modified_time,
                        "size": nb.size,
                    }
                    for nb in lesson.notebooks
                ],
            }
            for lesson in lessons
        ],
    }


def run_sync(
    config: SyncConfig,
    source: ContentSource,
    repo_root: Path,
    dry_run: bool = False,
) -> SyncReport:
    """Mirror Drive/local files into site/content/ and rebuild site/data/manifest.json.

    IMPORTANT: Never modifies site/index.html, site/styles.css, site/app.js,
    or site/unlock.html so you can customize the main website freely.
    """
    site_dir = repo_root / "site"
    content_dir = site_dir / "content"
    manifest_path = site_dir / "data" / "manifest.json"
    state_path = repo_root / ".sync_state.json"

    source_files, skipped_drafts, source_warnings = source.list_files(config.drive.draft_prefixes)

    # Filter exact filenames/relative paths excluded via config.yaml `drive.ignore_files`.
    ignore_set = {name.strip().lower() for name in config.drive.ignore_files if name.strip()}
    if ignore_set:
        filtered_files: List[SourceFile] = []
        for sf in source_files:
            base = Path(sf.rel_path).name.lower()
            if sf.rel_path.lower() in ignore_set or base in ignore_set:
                skipped_drafts.append(f"{sf.rel_path} (ignored)")
            else:
                filtered_files.append(sf)
        source_files = filtered_files

    # First pass to find folder README.md files so we can extract descriptions.
    initial_copies, _ = plan_sync_layout(
        source_files,
        config.github,
        config.lessons,
        file_groups=config.file_groups,
        notebooks_mode=config.drive.notebooks_mode,
    )
    readme_texts: Dict[str, str] = {}
    if any(c.kind == "readme" for c in initial_copies):
        with tempfile.TemporaryDirectory() as tmpdir:
            for idx, copy_item in enumerate(initial_copies):
                if copy_item.kind != "readme":
                    continue
                tmp_file = Path(tmpdir) / f"readme_{idx}.md"
                source.download_file(copy_item.source, tmp_file)
                raw_md = tmp_file.read_text(encoding="utf-8", errors="ignore")
                readme_texts[copy_item.source.rel_path] = extract_readme_summary(raw_md)

    planned_copies, lessons = plan_sync_layout(
        source_files,
        config.github,
        config.lessons,
        readme_texts=readme_texts,
        file_groups=config.file_groups,
        notebooks_mode=config.drive.notebooks_mode,
    )

    prev_state = _load_sync_state(state_path)
    new_state: Dict[str, dict] = {}
    expected_paths: Set[str] = set()

    report = SyncReport(
        dry_run=dry_run,
        skipped_drafts=skipped_drafts,
        source_warnings=source_warnings,
        lesson_count=len(lessons),
        deck_count=sum(len(lesson.decks) for lesson in lessons),
        notebook_count=sum(len(lesson.notebooks) for lesson in lessons),
    )

    # Index notebook metadata by content_rel_path for rendering previews.
    notebook_lookup = {}
    for lesson in lessons:
        for nb in lesson.notebooks:
            notebook_lookup[f"notebooks/{nb.content_rel_path}"] = nb

    # 1. Process copies (decks, converted Google Slides, assets, notebooks).
    for copy_item in planned_copies:
        if copy_item.kind in {"readme", "notebook_link"} or not copy_item.content_rel_path:
            continue

        expected_paths.add(copy_item.content_rel_path)
        dest_path = content_dir / copy_item.content_rel_path
        existed_before = dest_path.is_file()
        needs_dl = _needs_download(copy_item, dest_path, prev_state)

        if not existed_before:
            report.added.append(copy_item.content_rel_path)
        elif needs_dl:
            report.updated.append(copy_item.content_rel_path)
        else:
            report.unchanged.append(copy_item.content_rel_path)

        if copy_item.kind == "slides_pdf":
            deck_dir = dest_path.parent
            deck_prefix = deck_dir.relative_to(content_dir).as_posix()
            generated_rels: List[str] = []

            if not dry_run and needs_dl:
                with tempfile.TemporaryDirectory() as tmpdir:
                    tmp_pdf = Path(tmpdir) / "slides.pdf"
                    source.download_file(copy_item.source, tmp_pdf)
                    created = render_slides_pdf_to_html_deck(
                        pdf_path=tmp_pdf,
                        output_dir=deck_dir,
                        title=copy_item.display_title or deck_dir.name,
                    )
                    generated_rels = [f"{deck_prefix}/{rel}" for rel in created]
            else:
                prev_entry = prev_state.get(copy_item.content_rel_path)
                if isinstance(prev_entry, dict) and isinstance(prev_entry.get("generated_files"), list):
                    generated_rels = list(prev_entry["generated_files"])
                elif deck_dir.is_dir():
                    generated_rels = [
                        p.relative_to(content_dir).as_posix()
                        for p in sorted(deck_dir.rglob("*"))
                        if p.is_file()
                    ]

            for rel in generated_rels:
                expected_paths.add(rel)

            new_state[copy_item.content_rel_path] = {
                "md5": copy_item.source.md5_checksum,
                "modified_time": copy_item.source.modified_time,
                "size": copy_item.source.size,
                "generated_files": generated_rels,
            }
            continue

        if not dry_run and needs_dl:
            source.download_file(copy_item.source, dest_path)
            if copy_item.kind == "deck" and dest_path.suffix.lower() in {".html", ".htm"}:
                raw_html = dest_path.read_text(encoding="utf-8", errors="ignore")
                cleaned_html, removed_cites = strip_citation_artifacts(raw_html)
                if removed_cites:
                    dest_path.write_text(cleaned_html, encoding="utf-8")
                    report.source_warnings.append(
                        f"Cleaned {removed_cites} leftover citation marker(s) from '{copy_item.content_rel_path}'."
                    )

        new_state[copy_item.content_rel_path] = {
            "md5": copy_item.source.md5_checksum,
            "modified_time": copy_item.source.modified_time,
            "size": copy_item.source.size,
        }

        # Render or verify HTML preview for every notebook.
        if copy_item.kind == "notebook":
            nb_meta = notebook_lookup.get(copy_item.content_rel_path)
            if nb_meta is not None:
                preview_slug = notebook_preview_slug(nb_meta.content_rel_path)
                preview_rel = f"notebook_previews/{preview_slug}.html"
                expected_paths.add(preview_rel)
                preview_dest = content_dir / preview_rel
                if not dry_run and (needs_dl or not preview_dest.is_file()):
                    nb_warn = render_notebook_file(
                        notebook_path=dest_path,
                        output_html_path=preview_dest,
                        title=nb_meta.title,
                        colab_url=nb_meta.colab_url,
                        download_url=nb_meta.download_url,
                    )
                    if nb_warn:
                        report.source_warnings.append(nb_warn)

    # 2. Strict mirror cleanup: remove stale files in managed content subdirectories.
    for subdir_name in MANAGED_SUBDIRS:
        subdir = content_dir / subdir_name
        if not subdir.is_dir():
            continue
        for existing in sorted(subdir.rglob("*")):
            if not existing.is_file():
                continue
            rel = existing.relative_to(content_dir).as_posix()
            if rel not in expected_paths:
                report.removed.append(rel)
                if not dry_run:
                    existing.unlink()
        if not dry_run:
            _prune_empty_dirs(subdir)

    # 3. Enrich titles/summaries from file contents, write manifest.json, and scan for leaks.
    if not dry_run:
        (content_dir / "decks").mkdir(parents=True, exist_ok=True)
        if config.drive.notebooks_mode == "github":
            (content_dir / "notebooks").mkdir(parents=True, exist_ok=True)
            (content_dir / "notebook_previews").mkdir(parents=True, exist_ok=True)

        enrich_lessons_from_content(
            lessons=lessons,
            content_dir=content_dir,
            lesson_overrides=config.lessons,
            file_overrides=config.file_overrides,
        )

        # In colab_drive_link mode, extract and cache one-sentence summaries for notebooks lacking
        # an override so unchanged notebooks are not re-downloaded on every sync.
        if config.drive.notebooks_mode == "colab_drive_link":
            from sync.content_metadata import extract_notebook_metadata

            nb_source_by_rel = {
                c.source.rel_path: c.source for c in planned_copies if c.kind == "notebook_link"
            }
            for lesson in lessons:
                for nb in lesson.notebooks:
                    src = nb_source_by_rel.get(nb.content_rel_path)
                    if not src:
                        continue
                    cache_key = f"notebook_meta:{nb.content_rel_path}"
                    cached = prev_state.get(cache_key)
                    cache_valid = (
                        isinstance(cached, dict)
                        and (
                            (src.md5_checksum and cached.get("md5") == src.md5_checksum)
                            or (
                                src.modified_time
                                and cached.get("modified_time") == src.modified_time
                                and cached.get("size") == src.size
                            )
                        )
                    )
                    if nb.summary:
                        # Explicit override already filled title/summary; keep cache fresh if present.
                        if cache_valid:
                            new_state[cache_key] = cached
                        continue
                    if cache_valid:
                        if cached.get("title"):
                            nb.title = str(cached["title"])
                        if cached.get("summary"):
                            nb.summary = str(cached["summary"])
                        new_state[cache_key] = cached
                        continue
                    with tempfile.TemporaryDirectory() as tmpdir:
                        tmp_nb = Path(tmpdir) / "nb.ipynb"
                        source.download_file(src, tmp_nb)
                        t, s = extract_notebook_metadata(tmp_nb)
                    if t:
                        nb.title = t
                    if s:
                        nb.summary = s
                    new_state[cache_key] = {
                        "md5": src.md5_checksum,
                        "modified_time": src.modified_time,
                        "size": src.size,
                        "title": nb.title,
                        "summary": nb.summary,
                    }

        # Smart hybrid auto-organization for unnumbered decks & notebooks.
        explicit_keys = set()
        file_groups_lower = {k.lower() for k in config.file_groups.keys()}
        notebook_source_ids: Dict[str, str] = {}
        item_dates: Dict[tuple, str] = {}
        deck_colab_ids: Dict[str, List[str]] = {}
        embedded_weeks: Dict[tuple, int] = {}

        for copy_item in planned_copies:
            src = copy_item.source
            date_val = src.created_time or src.modified_time or ""
            stem_lower = Path(src.rel_path).stem.lower()
            name_lower = Path(src.rel_path).name.lower()
            is_explicit = (
                src.rel_path.lower() in file_groups_lower
                or name_lower in file_groups_lower
                or stem_lower in file_groups_lower
                or copy_item.is_folder_deck
            )
            if copy_item.kind in {"deck", "slides_pdf"}:
                deck_rel = copy_item.content_rel_path.removeprefix("decks/")
                if is_explicit:
                    explicit_keys.add(("deck", deck_rel))
                if date_val:
                    item_dates[("deck", deck_rel)] = date_val
                deck_file = content_dir / copy_item.content_rel_path
                if deck_file.is_file():
                    state_entry = new_state.get(copy_item.content_rel_path)
                    prev_entry = prev_state.get(copy_item.content_rel_path)
                    cached_ok = (
                        isinstance(state_entry, dict)
                        and isinstance(prev_entry, dict)
                        and state_entry.get("md5") == prev_entry.get("md5")
                        and state_entry.get("modified_time") == prev_entry.get("modified_time")
                        and "colab_ids" in prev_entry
                    )
                    if cached_ok:
                        deck_colab_ids[deck_rel] = list(prev_entry.get("colab_ids") or [])
                    else:
                        deck_html = deck_file.read_text(encoding="utf-8", errors="ignore")
                        found_ids = extract_colab_drive_ids(deck_html)
                        deck_colab_ids[deck_rel] = found_ids
                        if isinstance(state_entry, dict):
                            state_entry["colab_ids"] = found_ids
            elif copy_item.kind in {"notebook", "notebook_link"}:
                nb_rel = (
                    copy_item.content_rel_path.removeprefix("notebooks/")
                    if copy_item.content_rel_path
                    else src.rel_path
                )
                if is_explicit:
                    explicit_keys.add(("notebook", nb_rel))
                if date_val:
                    item_dates[("notebook", nb_rel)] = date_val
                notebook_source_ids[nb_rel] = src.source_id

        for lesson in lessons:
            for deck in lesson.decks:
                week_num = extract_embedded_week_number(deck.title)
                if week_num is not None:
                    embedded_weeks[("deck", deck.filename)] = week_num
            for nb in lesson.notebooks:
                week_num = extract_embedded_week_number(nb.title)
                if week_num is not None:
                    embedded_weeks[("notebook", nb.content_rel_path)] = week_num

        lessons = auto_organize_lessons(
            lessons=lessons,
            lesson_overrides=config.lessons,
            explicit_keys=explicit_keys,
            deck_colab_ids=deck_colab_ids,
            notebook_source_ids=notebook_source_ids,
            embedded_weeks=embedded_weeks,
            item_dates=item_dates,
        )
        report.lesson_count = len(lessons)
        report.deck_count = sum(len(lesson.decks) for lesson in lessons)
        report.notebook_count = sum(len(lesson.notebooks) for lesson in lessons)

        synced_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest_data = _serialize_manifest(config, lessons, synced_at=synced_at)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        _save_sync_state(state_path, new_state)

        flag_colab_drive = config.drive.notebooks_mode == "github"
        leaks, large_files = scan_directory_for_issues(
            content_dir,
            folder_id=config.drive.folder_id,
            large_file_warn_mb=config.drive.large_file_warn_mb,
            flag_colab_drive_links=flag_colab_drive,
        )
        # Also verify manifest itself contains zero disallowed Drive references.
        manifest_text = manifest_path.read_text(encoding="utf-8")
        from sync.sanitizer import scan_text_for_drive_leaks

        leaks.extend(
            scan_text_for_drive_leaks(
                manifest_text,
                rel_path="site/data/manifest.json",
                folder_id=config.drive.folder_id,
                flag_colab_drive_links=flag_colab_drive,
            )
        )
        report.leak_warnings = leaks
        report.large_file_warnings = large_files

    return report
