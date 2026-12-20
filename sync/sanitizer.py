from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

TEXT_SCAN_EXTENSIONS = {".html", ".htm", ".ipynb", ".js", ".css", ".md", ".json", ".txt"}

DRIVE_URL_PATTERNS = [
    ("Google Drive URL", re.compile(r"https?://drive\.google\.com[^\s\"'<>)]*", re.IGNORECASE)),
    ("Google Docs/Slides/Sheets URL", re.compile(r"https?://docs\.google\.com[^\s\"'<>)]*", re.IGNORECASE)),
    ("Google Drive reference", re.compile(r"\bdrive\.google\.com\b", re.IGNORECASE)),
]

COLAB_DRIVE_PATTERN = (
    "Colab Drive URL",
    re.compile(r"https?://colab\.research\.google\.com/drive/[^\s\"'<>)]*", re.IGNORECASE),
)


@dataclass(frozen=True)
class LeakFinding:
    rel_path: str
    label: str
    snippet: str


@dataclass(frozen=True)
class LargeFileWarning:
    rel_path: str
    size_bytes: int
    limit_mb: float

    @property
    def size_mb(self) -> float:
        return self.size_bytes / (1024 * 1024)


def scan_text_for_drive_leaks(
    text: str,
    rel_path: str,
    folder_id: Optional[str] = None,
    flag_colab_drive_links: bool = True,
) -> List[LeakFinding]:
    findings: List[LeakFinding] = []
    seen = set()

    patterns = list(DRIVE_URL_PATTERNS)
    if flag_colab_drive_links:
        patterns.append(COLAB_DRIVE_PATTERN)

    for label, pattern in patterns:
        for match in pattern.finditer(text):
            snippet = match.group(0)[:120]
            key = (rel_path, snippet)
            if key not in seen:
                seen.add(key)
                findings.append(LeakFinding(rel_path=rel_path, label=label, snippet=snippet))

    if folder_id and len(folder_id.strip()) >= 10:
        fid = folder_id.strip()
        if fid in text:
            key = (rel_path, fid)
            if key not in seen:
                seen.add(key)
                findings.append(
                    LeakFinding(
                        rel_path=rel_path,
                        label="Google Drive folder ID",
                        snippet=fid,
                    )
                )

    return findings


def scan_directory_for_issues(
    content_dir: Path,
    folder_id: Optional[str] = None,
    large_file_warn_mb: float = 25.0,
    flag_colab_drive_links: bool = True,
) -> Tuple[List[LeakFinding], List[LargeFileWarning]]:
    leaks: List[LeakFinding] = []
    large_files: List[LargeFileWarning] = []
    limit_bytes = int(large_file_warn_mb * 1024 * 1024)

    if not content_dir.is_dir():
        return leaks, large_files

    for file_path in sorted(content_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(content_dir).as_posix()
        size = file_path.stat().st_size
        if limit_bytes > 0 and size > limit_bytes:
            large_files.append(
                LargeFileWarning(rel_path=rel, size_bytes=size, limit_mb=large_file_warn_mb)
            )
        if file_path.suffix.lower() in TEXT_SCAN_EXTENSIONS:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            leaks.extend(
                scan_text_for_drive_leaks(
                    text,
                    rel_path=rel,
                    folder_id=folder_id,
                    flag_colab_drive_links=flag_colab_drive_links,
                )
            )

    return leaks, large_files
