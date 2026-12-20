from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import quote

from sync.config import FileOverride, GitHubConfig, LessonOverride
from sync.content_metadata import extract_html_metadata, extract_notebook_metadata
from sync.drive_source import SLIDES_MIME_TYPE, SourceFile

HTML_EXTENSIONS = {".html", ".htm"}
NOTEBOOK_EXTENSIONS = {".ipynb"}
README_FILENAMES = {"readme.md", "overview.md", "description.md"}

RANGE_KEYWORD_RE = re.compile(
    r"^(week|lesson|lecture|class|session|module|day|unit|chap(?:ter)?|ch|homework|hw)"
    r"\s*[-_.]?\s*(\d{1,3})\s*-\s*(\d{1,3})(?:[\s._-]+(.*))?$",
    re.IGNORECASE,
)
KEYWORD_NUM_RE = re.compile(
    r"^(?:week|lesson|lecture|class|session|module|day|unit|chap(?:ter)?|ch|part)"
    r"\s*[-_.]?\s*(\d{1,3})(?:[\s._-]+(.*))?$",
    re.IGNORECASE,
)
LEADING_NUM_RE = re.compile(r"^(\d{1,3})[\s._-]+(.*)$")
EMBEDDED_KEYWORD_NUM_RE = re.compile(
    r"\b(?:week|lesson|lecture|class|session|module|day|unit)\s*[-_.]?\s*(\d{1,3})\b",
    re.IGNORECASE,
)
GENERIC_REMAINDERS = {
    "",
    "slide",
    "slides",
    "deck",
    "decks",
    "presentation",
    "lab",
    "labs",
    "notebook",
    "notebooks",
    "colab",
    "homework",
    "hw",
    "exercise",
    "exercises",
    "final",
    "index",
}

PRESERVED_TOKENS = {
    "ai": "AI",
    "ml": "ML",
    "dl": "DL",
    "rl": "RL",
    "llm": "LLM",
    "llms": "LLMs",
    "nlp": "NLP",
    "cnn": "CNN",
    "cnns": "CNNs",
    "rnn": "RNN",
    "rnns": "RNNs",
    "gan": "GAN",
    "gans": "GANs",
    "gpt": "GPT",
    "rag": "RAG",
    "api": "API",
    "apis": "APIs",
    "sql": "SQL",
    "html": "HTML",
    "css": "CSS",
    "js": "JS",
    "gpu": "GPU",
    "gpus": "GPUs",
    "cpu": "CPU",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "openai": "OpenAI",
    "chatgpt": "ChatGPT",
    "colab": "Colab",
    "python": "Python",
    "numpy": "NumPy",
    "pandas": "Pandas",
    "sklearn": "scikit-learn",
    "cv": "CV",
    "vlm": "VLM",
}
LOWERCASE_CONNECTORS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


@dataclass(frozen=True)
class ParsedKey:
    lesson_id: str
    lesson_number: Optional[int]
    remainder: str
    sort_key: Tuple[int, int, str]


@dataclass(frozen=True)
class PlannedCopy:
    source: SourceFile
    content_rel_path: str  # Relative to site/content/ (e.g. decks/01_intro.html)
    kind: str  # "deck" | "notebook" | "asset" | "readme"
    lesson_id: Optional[str] = None
    display_title: Optional[str] = None
    is_folder_deck: bool = False


@dataclass
class DeckEntry:
    id: str
    title: str
    filename: str
    url: str
    multi_file: bool
    modified_time: str
    size: int
    summary: str = ""


@dataclass
class NotebookEntry:
    id: str
    title: str
    filename: str
    content_rel_path: str  # Relative to site/content/notebooks/
    preview_url: Optional[str]
    download_url: Optional[str]
    colab_url: Optional[str]
    github_url: Optional[str]
    modified_time: str
    size: int
    summary: str = ""


@dataclass
class LessonGroup:
    id: str
    number: Optional[int]
    title: str
    description: str
    date: Optional[str]
    order: Tuple[int, int, str]
    decks: List[DeckEntry] = field(default_factory=list)
    notebooks: List[NotebookEntry] = field(default_factory=list)


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return cleaned or "item"


def humanize_title(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    # Split camelCase / PascalCase boundaries before splitting separators.
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    words = [w for w in re.split(r"[\s._-]+", text) if w]
    formatted: List[str] = []
    for idx, word in enumerate(words):
        lower = word.lower()
        if lower in PRESERVED_TOKENS:
            formatted.append(PRESERVED_TOKENS[lower])
        elif idx > 0 and lower in LOWERCASE_CONNECTORS:
            formatted.append(lower)
        else:
            formatted.append(word[:1].upper() + word[1:].lower())
    return " ".join(formatted)


def parse_lesson_key(raw_name: str) -> ParsedKey:
    """Extract normalized lesson_id, optional numeric index, and descriptive remainder."""
    text = raw_name.strip()

    range_match = RANGE_KEYWORD_RE.match(text)
    if range_match:
        prefix_word = range_match.group(1).lower()
        start_num = int(range_match.group(2))
        end_num = int(range_match.group(3))
        extra = (range_match.group(4) or "").strip(" -_.")
        label_word = "Homework" if prefix_word in {"homework", "hw"} else "Weeks"
        range_title = f"{label_word} {start_num}-{end_num}"
        if extra:
            range_title = f"{range_title}: {extra}"
        lid = f"{slugify(prefix_word)}-{start_num:02d}-{end_num:02d}"
        return ParsedKey(
            lesson_id=lid,
            lesson_number=None,
            remainder=range_title,
            sort_key=(0, end_num, f"z-{start_num:02d}-{lid}"),
        )

    match = KEYWORD_NUM_RE.match(text)
    if match:
        num = int(match.group(1))
        rem = (match.group(2) or "").strip(" -_.")
        return ParsedKey(
            lesson_id=f"{num:02d}",
            lesson_number=num,
            remainder=rem,
            sort_key=(0, num, ""),
        )

    match = LEADING_NUM_RE.match(text)
    if match:
        num = int(match.group(1))
        rem = (match.group(2) or "").strip(" -_.")
        return ParsedKey(
            lesson_id=f"{num:02d}",
            lesson_number=num,
            remainder=rem,
            sort_key=(0, num, ""),
        )

    embedded = EMBEDDED_KEYWORD_NUM_RE.search(text)
    if embedded:
        num = int(embedded.group(1))
        return ParsedKey(
            lesson_id=f"{num:02d}",
            lesson_number=num,
            remainder=text,
            sort_key=(0, num, ""),
        )

    slug = slugify(text)
    return ParsedKey(
        lesson_id=slug,
        lesson_number=None,
        remainder=text,
        sort_key=(1, 0, slug),
    )


def _url_encode_rel_path(rel_path: str) -> str:
    return "/".join(quote(part, safe="") for part in PurePosixPath(rel_path).parts)


def build_colab_url(github: GitHubConfig, notebook_rel_under_notebooks: str) -> Optional[str]:
    if not github.colab_links or not github.owner or not github.repo:
        return None
    encoded = _url_encode_rel_path(notebook_rel_under_notebooks)
    return (
        f"https://colab.research.google.com/github/"
        f"{github.owner}/{github.repo}/blob/{github.branch}/site/content/notebooks/{encoded}"
    )


def build_github_blob_url(github: GitHubConfig, notebook_rel_under_notebooks: str) -> Optional[str]:
    if not github.owner or not github.repo:
        return None
    encoded = _url_encode_rel_path(notebook_rel_under_notebooks)
    return (
        f"https://github.com/{github.owner}/{github.repo}/blob/"
        f"{github.branch}/site/content/notebooks/{encoded}"
    )


def build_colab_drive_url(source_id: str) -> Optional[str]:
    cleaned = source_id.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned:
        return None
    return f"https://colab.research.google.com/drive/{quote(cleaned, safe='')}"


def notebook_preview_slug(notebook_rel_under_notebooks: str) -> str:
    without_ext = PurePosixPath(notebook_rel_under_notebooks).with_suffix("")
    return "--".join(slugify(part) for part in without_ext.parts)


def plan_sync_layout(
    source_files: Sequence[SourceFile],
    github: GitHubConfig,
    overrides: Dict[str, LessonOverride],
    readme_texts: Optional[Dict[str, str]] = None,
    file_groups: Optional[Dict[str, str]] = None,
    notebooks_mode: str = "github",
) -> Tuple[List[PlannedCopy], List[LessonGroup]]:
    """Classify flat and nested files into planned copies and grouped LessonGroup objects."""
    readme_texts = readme_texts or {}
    file_groups = file_groups or {}

    def _apply_file_group(parsed: ParsedKey, lookup_keys: Sequence[str]) -> ParsedKey:
        for key in lookup_keys:
            target = file_groups.get(key.lower())
            if target:
                if target.isdigit():
                    num = int(target)
                    return ParsedKey(
                        lesson_id=f"{num:02d}",
                        lesson_number=num,
                        remainder=parsed.remainder,
                        sort_key=(0, num, ""),
                    )
                return ParsedKey(
                    lesson_id=target,
                    lesson_number=None,
                    remainder=parsed.remainder,
                    sort_key=(1, 0, target),
                )
        return parsed

    # Identify top-level subfolders and check whether each contains an index.html.
    folder_has_index: Dict[str, bool] = {}
    for item in source_files:
        parts = PurePosixPath(item.rel_path).parts
        if len(parts) == 2 and parts[1].lower() == "index.html":
            folder_has_index[parts[0]] = True

    copies: List[PlannedCopy] = []
    # Track candidate lesson titles by priority: (priority_rank, text)
    # Lower priority_rank wins: 0=folder name, 1=descriptive deck, 2=descriptive notebook, 3=generic
    title_candidates: Dict[str, List[Tuple[int, str]]] = {}
    lesson_numbers: Dict[str, Optional[int]] = {}
    lesson_sort_keys: Dict[str, Tuple[int, int, str]] = {}
    lesson_decks: Dict[str, List[DeckEntry]] = {}
    lesson_notebooks: Dict[str, List[NotebookEntry]] = {}
    lesson_readmes: Dict[str, str] = {}

    def _register_lesson(parsed: ParsedKey, priority: int, raw_candidate: str) -> None:
        lid = parsed.lesson_id
        if lid not in lesson_sort_keys:
            lesson_sort_keys[lid] = parsed.sort_key
            lesson_numbers[lid] = parsed.lesson_number
        if lid not in title_candidates:
            title_candidates[lid] = []
        cleaned = raw_candidate.strip()
        if cleaned:
            eff_priority = 3 if cleaned.lower() in GENERIC_REMAINDERS else priority
            title_candidates[lid].append((eff_priority, cleaned))

    for item in sorted(source_files, key=lambda f: f.rel_path.lower()):
        parts = PurePosixPath(item.rel_path).parts
        if not parts:
            continue

        if len(parts) == 1:
            # Flat root-level file.
            filename = parts[0]
            ext = Path(filename).suffix.lower()
            stem = Path(filename).stem

            if item.mime_type == SLIDES_MIME_TYPE:
                parsed = _apply_file_group(parse_lesson_key(filename), [item.rel_path, filename])
                slides_title = filename.strip()
                _register_lesson(parsed, 1, slides_title)
                deck_slug = slugify(slides_title)
                content_rel = f"decks/{deck_slug}/index.html"
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path=content_rel,
                        kind="slides_pdf",
                        lesson_id=parsed.lesson_id,
                        display_title=slides_title,
                        is_folder_deck=True,
                    )
                )
                lesson_decks.setdefault(parsed.lesson_id, []).append(
                    DeckEntry(
                        id=deck_slug,
                        title=slides_title,
                        filename=f"{deck_slug}/index.html",
                        url=f"/content/decks/{deck_slug}/index.html",
                        multi_file=True,
                        modified_time=item.modified_time,
                        size=item.size,
                    )
                )
            elif ext in HTML_EXTENSIONS:
                parsed = _apply_file_group(parse_lesson_key(stem), [item.rel_path, filename, stem])
                _register_lesson(parsed, 1, parsed.remainder)
                content_rel = f"decks/{filename}"
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path=content_rel,
                        kind="deck",
                        lesson_id=parsed.lesson_id,
                        display_title=humanize_title(parsed.remainder) or "Slide Deck",
                        is_folder_deck=False,
                    )
                )
                lesson_decks.setdefault(parsed.lesson_id, []).append(
                    DeckEntry(
                        id=slugify(stem),
                        title=humanize_title(parsed.remainder) or humanize_title(stem) or "Slide Deck",
                        filename=filename,
                        url=f"/content/decks/{_url_encode_rel_path(filename)}",
                        multi_file=False,
                        modified_time=item.modified_time,
                        size=item.size,
                    )
                )
            elif ext in NOTEBOOK_EXTENSIONS:
                parsed = _apply_file_group(parse_lesson_key(stem), [item.rel_path, filename, stem])
                _register_lesson(parsed, 2, parsed.remainder)
                nb_rel = filename
                preview_slug = notebook_preview_slug(nb_rel)
                nb_title = humanize_title(parsed.remainder) or humanize_title(stem) or "Colab Notebook"
                if notebooks_mode == "colab_drive_link":
                    copies.append(
                        PlannedCopy(
                            source=item,
                            content_rel_path="",
                            kind="notebook_link",
                            lesson_id=parsed.lesson_id,
                            display_title=nb_title,
                        )
                    )
                    lesson_notebooks.setdefault(parsed.lesson_id, []).append(
                        NotebookEntry(
                            id=preview_slug,
                            title=nb_title,
                            filename=filename,
                            content_rel_path=nb_rel,
                            preview_url=None,
                            download_url=None,
                            colab_url=build_colab_drive_url(item.source_id),
                            github_url=None,
                            modified_time=item.modified_time,
                            size=item.size,
                        )
                    )
                else:
                    content_rel = f"notebooks/{filename}"
                    copies.append(
                        PlannedCopy(
                            source=item,
                            content_rel_path=content_rel,
                            kind="notebook",
                            lesson_id=parsed.lesson_id,
                            display_title=nb_title,
                        )
                    )
                    lesson_notebooks.setdefault(parsed.lesson_id, []).append(
                        NotebookEntry(
                            id=preview_slug,
                            title=nb_title,
                            filename=filename,
                            content_rel_path=nb_rel,
                            preview_url=f"/content/notebook_previews/{preview_slug}.html",
                            download_url=f"/download/notebooks/{_url_encode_rel_path(nb_rel)}",
                            colab_url=build_colab_url(github, nb_rel),
                            github_url=build_github_blob_url(github, nb_rel),
                            modified_time=item.modified_time,
                            size=item.size,
                        )
                    )
            else:
                # Root-level supporting asset (image/css/js/csv/etc.) copied alongside flat decks.
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path=f"decks/{filename}",
                        kind="asset",
                    )
                )
        else:
            # File inside a top-level subfolder (multi-file deck or lesson folder).
            top_folder = parts[0]
            sub_rel = "/".join(parts[1:])
            filename = parts[-1]
            ext = Path(filename).suffix.lower()
            folder_parsed = parse_lesson_key(top_folder)
            _register_lesson(folder_parsed, 0, folder_parsed.remainder)

            if len(parts) == 2 and filename.lower() in README_FILENAMES:
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path="",
                        kind="readme",
                        lesson_id=folder_parsed.lesson_id,
                    )
                )
                if item.rel_path in readme_texts and folder_parsed.lesson_id not in lesson_readmes:
                    lesson_readmes[folder_parsed.lesson_id] = readme_texts[item.rel_path]
                continue

            if item.mime_type == SLIDES_MIME_TYPE:
                slides_title = filename.strip()
                deck_slug = slugify(slides_title)
                deck_rel = f"{top_folder}/{deck_slug}/index.html"
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path=f"decks/{deck_rel}",
                        kind="slides_pdf",
                        lesson_id=folder_parsed.lesson_id,
                        display_title=slides_title,
                        is_folder_deck=True,
                    )
                )
                lesson_decks.setdefault(folder_parsed.lesson_id, []).append(
                    DeckEntry(
                        id=slugify(f"{top_folder}-{deck_slug}"),
                        title=slides_title,
                        filename=deck_rel,
                        url=f"/content/decks/{_url_encode_rel_path(deck_rel)}",
                        multi_file=True,
                        modified_time=item.modified_time,
                        size=item.size,
                    )
                )
                continue

            if ext in NOTEBOOK_EXTENSIONS:
                nb_rel = f"{top_folder}/{sub_rel}"
                preview_slug = notebook_preview_slug(nb_rel)
                nb_parsed = parse_lesson_key(Path(filename).stem)
                nb_title = (
                    humanize_title(nb_parsed.remainder)
                    or humanize_title(Path(filename).stem)
                    or "Colab Notebook"
                )
                if notebooks_mode == "colab_drive_link":
                    copies.append(
                        PlannedCopy(
                            source=item,
                            content_rel_path="",
                            kind="notebook_link",
                            lesson_id=folder_parsed.lesson_id,
                            display_title=nb_title,
                        )
                    )
                    lesson_notebooks.setdefault(folder_parsed.lesson_id, []).append(
                        NotebookEntry(
                            id=preview_slug,
                            title=nb_title,
                            filename=filename,
                            content_rel_path=nb_rel,
                            preview_url=None,
                            download_url=None,
                            colab_url=build_colab_drive_url(item.source_id),
                            github_url=None,
                            modified_time=item.modified_time,
                            size=item.size,
                        )
                    )
                else:
                    copies.append(
                        PlannedCopy(
                            source=item,
                            content_rel_path=f"notebooks/{nb_rel}",
                            kind="notebook",
                            lesson_id=folder_parsed.lesson_id,
                            display_title=nb_title,
                        )
                    )
                    lesson_notebooks.setdefault(folder_parsed.lesson_id, []).append(
                        NotebookEntry(
                            id=preview_slug,
                            title=nb_title,
                            filename=filename,
                            content_rel_path=nb_rel,
                            preview_url=f"/content/notebook_previews/{preview_slug}.html",
                            download_url=f"/download/notebooks/{_url_encode_rel_path(nb_rel)}",
                            colab_url=build_colab_url(github, nb_rel),
                            github_url=build_github_blob_url(github, nb_rel),
                            modified_time=item.modified_time,
                            size=item.size,
                        )
                    )
                continue

            # All other files in the subfolder mirror into site/content/decks/<top_folder>/...
            deck_rel = f"{top_folder}/{sub_rel}"
            is_primary_deck = False
            if len(parts) == 2 and ext in HTML_EXTENSIONS:
                if folder_has_index.get(top_folder):
                    is_primary_deck = filename.lower() == "index.html"
                else:
                    is_primary_deck = True

            if is_primary_deck:
                if filename.lower() == "index.html":
                    deck_title = (
                        humanize_title(folder_parsed.remainder)
                        or humanize_title(top_folder)
                        or "Interactive Deck"
                    )
                else:
                    stem_parsed = parse_lesson_key(Path(filename).stem)
                    deck_title = (
                        humanize_title(stem_parsed.remainder)
                        or humanize_title(Path(filename).stem)
                        or "Slide Deck"
                    )
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path=f"decks/{deck_rel}",
                        kind="deck",
                        lesson_id=folder_parsed.lesson_id,
                        display_title=deck_title,
                        is_folder_deck=True,
                    )
                )
                lesson_decks.setdefault(folder_parsed.lesson_id, []).append(
                    DeckEntry(
                        id=slugify(f"{top_folder}-{Path(filename).stem}"),
                        title=deck_title,
                        filename=deck_rel,
                        url=f"/content/decks/{_url_encode_rel_path(deck_rel)}",
                        multi_file=True,
                        modified_time=item.modified_time,
                        size=item.size,
                    )
                )
            else:
                copies.append(
                    PlannedCopy(
                        source=item,
                        content_rel_path=f"decks/{deck_rel}",
                        kind="asset",
                        lesson_id=folder_parsed.lesson_id,
                    )
                )

    # Assemble LessonGroup objects for every lesson that has at least one deck or notebook.
    groups: List[LessonGroup] = []
    all_lesson_ids = sorted(
        set(lesson_decks.keys()) | set(lesson_notebooks.keys()),
        key=lambda lid: lesson_sort_keys.get(lid, (1, 0, lid)),
    )

    for lid in all_lesson_ids:
        override = overrides.get(lid)
        if override and override.hidden:
            continue

        candidates = sorted(title_candidates.get(lid, []), key=lambda pair: (pair[0], len(pair[1])))
        inferred_title = ""
        if candidates:
            raw_best = candidates[0][1]
            # Preserve already well-formatted titles containing punctuation like ":" or "&".
            if any(ch in raw_best for ch in (":", "&")):
                inferred_title = raw_best
            else:
                inferred_title = humanize_title(raw_best)
        if not inferred_title:
            num = lesson_numbers.get(lid)
            inferred_title = f"Lesson {num}" if num is not None else humanize_title(lid)

        title = override.title if (override and override.title) else inferred_title
        description = (
            override.description
            if (override and override.description is not None)
            else lesson_readmes.get(lid, "")
        )
        date = override.date if override else None

        base_sort = lesson_sort_keys.get(lid, (1, 0, lid))
        if override and override.order is not None:
            effective_sort = (0, override.order, lid)
        else:
            effective_sort = base_sort

        decks = sorted(lesson_decks.get(lid, []), key=lambda d: d.filename.lower())
        notebooks = sorted(lesson_notebooks.get(lid, []), key=lambda n: n.filename.lower())

        groups.append(
            LessonGroup(
                id=lid,
                number=lesson_numbers.get(lid),
                title=title,
                description=description,
                date=date,
                order=effective_sort,
                decks=decks,
                notebooks=notebooks,
            )
        )

    groups.sort(key=lambda g: g.order)
    hidden_lesson_ids = {lid for lid, ov in overrides.items() if ov.hidden}
    if hidden_lesson_ids:
        copies = [c for c in copies if c.lesson_id not in hidden_lesson_ids]
    return copies, groups


def extract_readme_summary(markdown_text: str, max_chars: int = 420) -> str:
    """Extract a clean plain-text summary from a folder README.md."""
    lines: List[str] = []
    for raw_line in markdown_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            if lines:
                break
            continue
        if stripped.startswith("#"):
            # Skip top heading if followed by body text; otherwise keep heading as fallback.
            continue
        # Strip light markdown syntax for card subtitle readability.
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
        cleaned = re.sub(r"[`*_~]+", "", cleaned)
        lines.append(cleaned)

    summary = " ".join(lines).strip()
    if not summary:
        for raw_line in markdown_text.splitlines():
            stripped = raw_line.strip().lstrip("#").strip()
            if stripped:
                summary = stripped
                break
    if summary:
        if len(summary) > max_chars:
            summary = summary[: max_chars - 1].rstrip() + "…"
    return summary


def enrich_lessons_from_content(
    lessons: List[LessonGroup],
    content_dir: Path,
    lesson_overrides: Dict[str, LessonOverride],
    file_overrides: Optional[Dict[str, FileOverride]] = None,
) -> None:
    """Enrich deck/notebook titles & one-sentence summaries from actual synced file contents."""
    file_overrides = file_overrides or {}

    for lesson in lessons:
        l_override = lesson_overrides.get(lesson.id)

        for deck in lesson.decks:
            deck_path = content_dir / "decks" / deck.filename
            extracted_title, extracted_summary = extract_html_metadata(deck_path)
            if extracted_title:
                deck.title = extracted_title
            if extracted_summary:
                deck.summary = extracted_summary

            f_override = (
                file_overrides.get(deck.filename.lower())
                or file_overrides.get(deck.id.lower())
            )
            if f_override:
                if f_override.title:
                    deck.title = f_override.title
                if f_override.summary is not None:
                    deck.summary = f_override.summary

        for nb in lesson.notebooks:
            nb_path = content_dir / "notebooks" / nb.content_rel_path
            if nb_path.is_file():
                extracted_title, extracted_summary = extract_notebook_metadata(nb_path)
                if extracted_title:
                    nb.title = extracted_title
                if extracted_summary:
                    nb.summary = extracted_summary

            f_override = (
                file_overrides.get(nb.content_rel_path.lower())
                or file_overrides.get(nb.filename.lower())
                or file_overrides.get(nb.id.lower())
            )
            if f_override:
                if f_override.title:
                    nb.title = f_override.title
                if f_override.summary is not None:
                    nb.summary = f_override.summary

        # Upgrade lesson title & description from primary deck/notebook content unless explicitly overridden.
        if not (l_override and l_override.title):
            if lesson.decks and lesson.decks[0].title:
                lesson.title = lesson.decks[0].title
            elif lesson.notebooks and lesson.notebooks[0].title:
                lesson.title = lesson.notebooks[0].title

        if not (l_override and l_override.description is not None) and not lesson.description:
            for deck in lesson.decks:
                if deck.summary:
                    lesson.description = deck.summary
                    break
            if not lesson.description:
                for nb in lesson.notebooks:
                    if nb.summary:
                        lesson.description = nb.summary
                        break


def _parse_iso_date(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def auto_organize_lessons(
    lessons: List[LessonGroup],
    lesson_overrides: Dict[str, LessonOverride],
    explicit_keys: Optional[Set[Tuple[str, str]]] = None,
    deck_colab_ids: Optional[Dict[str, List[str]]] = None,
    notebook_source_ids: Optional[Dict[str, str]] = None,
    embedded_weeks: Optional[Dict[Tuple[str, str], int]] = None,
    item_dates: Optional[Dict[Tuple[str, str], str]] = None,
) -> List[LessonGroup]:
    """Refine lesson grouping for unnumbered files using a predictable 5-tier hierarchy.

    Priority (highest to lowest):
      1. Explicit `config.yaml` `file_groups` or Drive subfolder membership
      2. Filename lesson numbers / range cues (already assigned in `plan_sync_layout`)
      3. Embedded `Week X` / `Lesson X` cues inside deck/notebook title or heading
      4. Colab cross-link pairing (`colab.research.google.com/drive/<id>` inside HTML decks)
      5. ISO week date fallback (`created_time` or `modified_time`) after numbered lessons
    """
    explicit_keys = explicit_keys or set()
    deck_colab_ids = deck_colab_ids or {}
    notebook_source_ids = notebook_source_ids or {}
    embedded_weeks = embedded_weeks or {}
    item_dates = item_dates or {}

    by_id: Dict[str, LessonGroup] = {lesson.id: lesson for lesson in lessons}
    deck_lesson: Dict[str, str] = {}
    deck_objs: Dict[str, DeckEntry] = {}
    nb_lesson: Dict[str, str] = {}
    nb_objs: Dict[str, NotebookEntry] = {}

    # Track items whose grouping is already fixed by Tier 1/2/3/4.
    fixed_decks: Set[str] = set()
    fixed_notebooks: Set[str] = set()

    for lesson in lessons:
        is_lesson_locked = (
            lesson.number is not None
            or lesson.id in lesson_overrides
            or bool(RANGE_KEYWORD_RE.match(lesson.id))
            or lesson.id.startswith(("homework-", "hw-", "week-"))
        )
        for deck in lesson.decks:
            deck_lesson[deck.filename] = lesson.id
            deck_objs[deck.filename] = deck
            if ("deck", deck.filename) in explicit_keys or is_lesson_locked:
                fixed_decks.add(deck.filename)
        for nb in lesson.notebooks:
            nb_lesson[nb.content_rel_path] = lesson.id
            nb_objs[nb.content_rel_path] = nb
            if ("notebook", nb.content_rel_path) in explicit_keys or is_lesson_locked:
                fixed_notebooks.add(nb.content_rel_path)

    def _ensure_numbered_lesson(num: int) -> LessonGroup:
        lid = f"{num:02d}"
        if lid not in by_id:
            ov = lesson_overrides.get(lid)
            group = LessonGroup(
                id=lid,
                number=num,
                title=ov.title if (ov and ov.title) else f"Lesson {num}",
                description=ov.description if (ov and ov.description is not None) else "",
                date=ov.date if ov else None,
                order=(0, ov.order if (ov and ov.order is not None) else num, ""),
            )
            by_id[lid] = group
        return by_id[lid]

    def _move_deck(filename: str, target_lid: str) -> None:
        old_lid = deck_lesson.get(filename)
        if old_lid == target_lid:
            return
        deck = deck_objs[filename]
        if old_lid and old_lid in by_id:
            by_id[old_lid].decks = [d for d in by_id[old_lid].decks if d.filename != filename]
        by_id[target_lid].decks.append(deck)
        deck_lesson[filename] = target_lid

    def _move_notebook(rel_path: str, target_lid: str) -> None:
        old_lid = nb_lesson.get(rel_path)
        if old_lid == target_lid:
            return
        nb = nb_objs[rel_path]
        if old_lid and old_lid in by_id:
            by_id[old_lid].notebooks = [
                n for n in by_id[old_lid].notebooks if n.content_rel_path != rel_path
            ]
        by_id[target_lid].notebooks.append(nb)
        nb_lesson[rel_path] = target_lid

    # Tier 3: Embedded Week/Lesson cues inside extracted deck/notebook titles.
    for filename in list(deck_objs.keys()):
        if filename in fixed_decks:
            continue
        week_num = embedded_weeks.get(("deck", filename))
        if week_num is not None:
            target = _ensure_numbered_lesson(week_num)
            _move_deck(filename, target.id)
            fixed_decks.add(filename)

    for rel_path in list(nb_objs.keys()):
        if rel_path in fixed_notebooks:
            continue
        week_num = embedded_weeks.get(("notebook", rel_path))
        if week_num is not None:
            target = _ensure_numbered_lesson(week_num)
            _move_notebook(rel_path, target.id)
            fixed_notebooks.add(rel_path)

    # Tier 4: Pair HTML decks with notebooks referenced via Colab Drive links.
    nb_rel_by_drive_id: Dict[str, str] = {
        drive_id: rel_path
        for rel_path, drive_id in notebook_source_ids.items()
        if drive_id and rel_path in nb_objs
    }
    paired_items: Set[Tuple[str, str]] = set()
    for filename in sorted(deck_objs.keys()):
        if ("deck", filename) in explicit_keys:
            continue
        linked_ids = deck_colab_ids.get(filename) or []
        for drive_id in linked_ids:
            nb_rel = nb_rel_by_drive_id.get(drive_id)
            if not nb_rel or ("notebook", nb_rel) in explicit_keys:
                continue
            d_lid = deck_lesson[filename]
            n_lid = nb_lesson[nb_rel]
            if d_lid == n_lid:
                paired_items.add(("deck", filename))
                paired_items.add(("notebook", nb_rel))
                continue
            d_fixed = filename in fixed_decks
            n_fixed = nb_rel in fixed_notebooks
            if d_fixed and not n_fixed:
                _move_notebook(nb_rel, d_lid)
                fixed_notebooks.add(nb_rel)
            elif n_fixed and not d_fixed:
                _move_deck(filename, n_lid)
                fixed_decks.add(filename)
            elif not d_fixed and not n_fixed:
                _move_notebook(nb_rel, d_lid)
                paired_items.add(("deck", filename))
                paired_items.add(("notebook", nb_rel))

    # Tier 5: Group remaining unnumbered, unpaired items by ISO year-week from Drive date.
    date_buckets: Dict[str, List[Tuple[str, str, datetime]]] = {}
    for filename in list(deck_objs.keys()):
        if filename in fixed_decks or ("deck", filename) in paired_items:
            continue
        dt = _parse_iso_date(item_dates.get(("deck", filename)))
        if dt is None:
            continue
        iso_year, iso_week, _ = dt.isocalendar()
        gid = f"session-{iso_year}-w{iso_week:02d}"
        date_buckets.setdefault(gid, []).append(("deck", filename, dt))

    for rel_path in list(nb_objs.keys()):
        if rel_path in fixed_notebooks or ("notebook", rel_path) in paired_items:
            continue
        dt = _parse_iso_date(item_dates.get(("notebook", rel_path)))
        if dt is None:
            continue
        iso_year, iso_week, _ = dt.isocalendar()
        gid = f"session-{iso_year}-w{iso_week:02d}"
        date_buckets.setdefault(gid, []).append(("notebook", rel_path, dt))

    for gid, entries in date_buckets.items():
        if len(entries) < 2:
            # Preserve stable slug IDs for standalone unnumbered files; only attach date metadata.
            kind, key, dt = entries[0]
            curr_lid = deck_lesson[key] if kind == "deck" else nb_lesson[key]
            if curr_lid in by_id and not by_id[curr_lid].date:
                by_id[curr_lid].date = dt.strftime("%Y-%m-%d")
            continue
        earliest = min(dt for _, _, dt in entries)
        date_label = earliest.strftime("%Y-%m-%d")
        iso_year, iso_week, _ = earliest.isocalendar()
        if gid not in by_id:
            by_id[gid] = LessonGroup(
                id=gid,
                number=None,
                title="",
                description="",
                date=date_label,
                order=(1, iso_year * 100 + iso_week, gid),
            )
        else:
            by_id[gid].date = by_id[gid].date or date_label
        for kind, key, _ in entries:
            if kind == "deck":
                _move_deck(key, gid)
            else:
                _move_notebook(key, gid)

    # Prune empty groups, finalize ordering & titles/descriptions.
    final_groups: List[LessonGroup] = []
    for group in by_id.values():
        if not group.decks and not group.notebooks:
            continue
        ov = lesson_overrides.get(group.id)
        if ov and ov.hidden:
            continue
        group.decks.sort(key=lambda d: d.filename.lower())
        group.notebooks.sort(key=lambda n: n.filename.lower())
        if not (ov and ov.title):
            if group.decks and group.decks[0].title:
                group.title = group.decks[0].title
            elif group.notebooks and group.notebooks[0].title:
                group.title = group.notebooks[0].title
        if not (ov and ov.description is not None) and not group.description:
            for deck in group.decks:
                if deck.summary:
                    group.description = deck.summary
                    break
            if not group.description:
                for nb in group.notebooks:
                    if nb.summary:
                        group.description = nb.summary
                        break
        final_groups.append(group)

    final_groups.sort(key=lambda g: g.order)
    return final_groups
