from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import yaml


@dataclass(frozen=True)
class DriveConfig:
    folder_id: str
    credentials_path: str = ".secrets/credentials.json"
    token_path: str = ".secrets/token.json"
    draft_prefixes: List[str] = field(default_factory=lambda: ["_", "[DRAFT]", "DRAFT_"])
    ignore_files: List[str] = field(default_factory=list)
    large_file_warn_mb: float = 25.0
    notebooks_mode: str = "colab_drive_link"  # "colab_drive_link" | "github"


@dataclass(frozen=True)
class GitHubConfig:
    owner: str
    repo: str
    branch: str = "main"
    colab_links: bool = True


@dataclass(frozen=True)
class SiteConfig:
    title: str = "Chat-GP-Teen · AI/ML Class"
    tagline: str = "Hands-on AI & Machine Learning with Xiaodong & William"
    default_theme: str = "light"


@dataclass(frozen=True)
class LessonOverride:
    title: Optional[str] = None
    description: Optional[str] = None
    date: Optional[str] = None
    order: Optional[int] = None
    hidden: bool = False


@dataclass(frozen=True)
class FileOverride:
    title: Optional[str] = None
    summary: Optional[str] = None


@dataclass(frozen=True)
class SyncConfig:
    drive: DriveConfig
    github: GitHubConfig
    site: SiteConfig
    lessons: Dict[str, LessonOverride] = field(default_factory=dict)
    file_groups: Dict[str, str] = field(default_factory=dict)
    file_overrides: Dict[str, FileOverride] = field(default_factory=dict)


def _normalize_override_key(raw_key: object) -> str:
    key = str(raw_key).strip().lower()
    if key.isdigit():
        return f"{int(key):02d}"
    return key


def load_config(path: Path) -> SyncConfig:
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    drive_raw = raw.get("drive") or {}
    github_raw = raw.get("github") or {}
    site_raw = raw.get("site") or {}
    lessons_raw = raw.get("lessons") or {}
    file_groups_raw = raw.get("file_groups") or {}
    file_overrides_raw = raw.get("file_overrides") or {}

    folder_id = str(drive_raw.get("folder_id", "")).strip()
    if not folder_id:
        raise ValueError("config.yaml: drive.folder_id is required")

    draft_prefixes = [
        str(prefix) for prefix in (drive_raw.get("draft_prefixes") or ["_", "[DRAFT]", "DRAFT_"])
    ]

    notebooks_mode = str(drive_raw.get("notebooks_mode", "colab_drive_link")).strip().lower()
    if notebooks_mode not in {"colab_drive_link", "github"}:
        raise ValueError("config.yaml: drive.notebooks_mode must be 'colab_drive_link' or 'github'")

    ignore_files = [
        str(name).strip()
        for name in (drive_raw.get("ignore_files") or [])
        if str(name).strip()
    ]

    drive = DriveConfig(
        folder_id=folder_id,
        credentials_path=str(drive_raw.get("credentials_path", ".secrets/credentials.json")),
        token_path=str(drive_raw.get("token_path", ".secrets/token.json")),
        draft_prefixes=draft_prefixes,
        ignore_files=ignore_files,
        large_file_warn_mb=float(drive_raw.get("large_file_warn_mb", 25.0)),
        notebooks_mode=notebooks_mode,
    )

    github = GitHubConfig(
        owner=str(github_raw.get("owner", "")).strip(),
        repo=str(github_raw.get("repo", "")).strip(),
        branch=str(github_raw.get("branch", "main")).strip() or "main",
        colab_links=bool(github_raw.get("colab_links", True)),
    )

    site = SiteConfig(
        title=str(site_raw.get("title", "Chat-GP-Teen · AI/ML Class")).strip(),
        tagline=str(
            site_raw.get("tagline", "Hands-on AI & Machine Learning with Xiaodong & William")
        ).strip(),
        default_theme=str(site_raw.get("default_theme", "light")).strip().lower() or "light",
    )

    lessons: Dict[str, LessonOverride] = {}
    if isinstance(lessons_raw, dict):
        for raw_key, val in lessons_raw.items():
            if not isinstance(val, dict):
                continue
            norm_key = _normalize_override_key(raw_key)
            order_val = val.get("order")
            lessons[norm_key] = LessonOverride(
                title=str(val["title"]).strip() if val.get("title") is not None else None,
                description=(
                    str(val["description"]).strip()
                    if val.get("description") is not None
                    else None
                ),
                date=str(val["date"]).strip() if val.get("date") is not None else None,
                order=int(order_val) if order_val is not None else None,
                hidden=bool(val.get("hidden", False)),
            )

    file_groups: Dict[str, str] = {}
    if isinstance(file_groups_raw, dict):
        for fname, target_lesson in file_groups_raw.items():
            file_groups[str(fname).strip().lower()] = _normalize_override_key(target_lesson)

    file_overrides: Dict[str, FileOverride] = {}
    if isinstance(file_overrides_raw, dict):
        for fname, val in file_overrides_raw.items():
            if not isinstance(val, dict):
                continue
            file_overrides[str(fname).strip().lower()] = FileOverride(
                title=str(val["title"]).strip() if val.get("title") is not None else None,
                summary=str(val["summary"]).strip() if val.get("summary") is not None else None,
            )

    return SyncConfig(
        drive=drive,
        github=github,
        site=site,
        lessons=lessons,
        file_groups=file_groups,
        file_overrides=file_overrides,
    )
