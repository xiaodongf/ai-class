from __future__ import annotations

import hashlib
import io
import json
import os
import random
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, List, Optional, Sequence, Tuple

DRIVE_READONLY_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
SLIDES_MIME_TYPE = "application/vnd.google-apps.presentation"
GOOGLE_APPS_PREFIX = "application/vnd.google-apps."

IGNORED_SYSTEM_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "__MACOSX"}


@dataclass(frozen=True)
class SourceFile:
    """Normalized file record returned by Drive or a local directory source.

    Note: source_id is internal to the download step and must NEVER be written
    into published manifest or HTML files.
    """

    source_id: str
    rel_path: str
    size: int
    modified_time: str
    md5_checksum: Optional[str] = None
    mime_type: str = "application/octet-stream"
    created_time: Optional[str] = None


def is_draft_or_ignored(name: str, draft_prefixes: Sequence[str]) -> bool:
    if not name or name in IGNORED_SYSTEM_NAMES:
        return True
    if name.startswith("."):
        return True
    lowered = name.lower()
    for prefix in draft_prefixes:
        if prefix and lowered.startswith(prefix.lower()):
            return True
    return False


def _file_md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 64), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _deduplicate_folder_entries(
    entries: List[dict],
    rel_prefix: str,
    warnings: List[str],
) -> List[dict]:
    """Keep newest entry when multiple files in the same Drive folder share an identical name."""
    by_name: dict = {}
    order: List[str] = []
    for entry in entries:
        name = str(entry.get("name", "")).strip()
        if not name:
            continue
        key = name.lower()
        if key not in by_name:
            by_name[key] = entry
            order.append(key)
        else:
            prev = by_name[key]
            prev_mtime = str(prev.get("modifiedTime") or "")
            curr_mtime = str(entry.get("modifiedTime") or "")
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            if curr_mtime > prev_mtime:
                warnings.append(
                    f"Skipped older duplicate '{rel}' ({prev_mtime}); kept newer ({curr_mtime})."
                )
                by_name[key] = entry
            else:
                warnings.append(
                    f"Skipped older duplicate '{rel}' ({curr_mtime}); kept newer ({prev_mtime})."
                )
    return [by_name[k] for k in order]


def _walk_drive_tree(
    root_folder_id: str,
    list_children: Callable[[str], List[dict]],
    draft_prefixes: Sequence[str],
) -> Tuple[List[SourceFile], List[str], List[str]]:
    """Shared recursive traversal for Drive API and `gdrive` CLI sources."""
    files: List[SourceFile] = []
    skipped_drafts: List[str] = []
    warnings: List[str] = []
    visited_folders = set()

    def _walk(folder_id: str, rel_prefix: str) -> None:
        if folder_id in visited_folders:
            return
        visited_folders.add(folder_id)

        for entry in _deduplicate_folder_entries(
            list_children(folder_id), rel_prefix, warnings
        ):
            name = str(entry.get("name", "")).strip()
            mime = str(entry.get("mimeType", "application/octet-stream"))
            entry_id = str(entry.get("id", ""))
            if not name or not entry_id:
                continue

            # Avoid path-separator injection from Drive names containing '/'.
            safe_name = name.replace("/", "_").replace("\\", "_")
            rel = f"{rel_prefix}/{safe_name}" if rel_prefix else safe_name

            if safe_name in IGNORED_SYSTEM_NAMES or safe_name.startswith("."):
                continue
            if is_draft_or_ignored(safe_name, draft_prefixes):
                skipped_drafts.append(rel + ("/" if mime == FOLDER_MIME_TYPE else ""))
                continue

            if mime == FOLDER_MIME_TYPE:
                _walk(entry_id, rel)
                continue

            if mime.startswith(GOOGLE_APPS_PREFIX) and mime != SLIDES_MIME_TYPE:
                warnings.append(
                    f"Skipped native Google Workspace item '{rel}' ({mime}); "
                    "upload exported .html or .ipynb files instead."
                )
                continue

            files.append(
                SourceFile(
                    source_id=entry_id,
                    rel_path=PurePosixPath(rel).as_posix(),
                    size=int(entry.get("size") or 0),
                    modified_time=str(entry.get("modifiedTime") or ""),
                    md5_checksum=entry.get("md5Checksum"),
                    mime_type=mime,
                    created_time=(
                        str(entry.get("createdTime"))
                        if entry.get("createdTime")
                        else None
                    ),
                )
            )

    _walk(root_folder_id, "")
    return files, skipped_drafts, warnings


class ContentSource(ABC):
    @abstractmethod
    def list_files(
        self, draft_prefixes: Sequence[str]
    ) -> Tuple[List[SourceFile], List[str], List[str]]:
        """Return (files, skipped_drafts, warnings)."""

    @abstractmethod
    def download_file(self, item: SourceFile, destination: Path) -> None:
        """Download or copy item to destination atomically."""


class LocalDirSource(ContentSource):
    """Recursive local-folder source matching GoogleDriveSource semantics."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        if not self.root_dir.is_dir():
            raise FileNotFoundError(f"Local source directory not found: {self.root_dir}")

    def list_files(
        self, draft_prefixes: Sequence[str]
    ) -> Tuple[List[SourceFile], List[str], List[str]]:
        files: List[SourceFile] = []
        skipped_drafts: List[str] = []
        warnings: List[str] = []

        def _walk(current: Path, rel_prefix: str) -> None:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
            for entry in entries:
                rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                if entry.name in IGNORED_SYSTEM_NAMES or entry.name.startswith("."):
                    continue
                if is_draft_or_ignored(entry.name, draft_prefixes):
                    skipped_drafts.append(rel + ("/" if entry.is_dir() else ""))
                    continue
                if entry.is_symlink():
                    warnings.append(f"Skipped symlink: {rel}")
                    continue
                if entry.is_dir():
                    _walk(entry, rel)
                elif entry.is_file():
                    stat = entry.stat()
                    mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                    files.append(
                        SourceFile(
                            source_id=str(entry),
                            rel_path=PurePosixPath(rel).as_posix(),
                            size=stat.st_size,
                            modified_time=mtime,
                            md5_checksum=_file_md5(entry),
                        )
                    )

        _walk(self.root_dir, "")
        return files, skipped_drafts, warnings

    def download_file(self, item: SourceFile, destination: Path) -> None:
        src = Path(item.source_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".tmp")
        shutil.copy2(src, tmp)
        os.replace(tmp, destination)


class GoogleDriveSource(ContentSource):
    """Recursive Google Drive API v3 read-only OAuth 2.0 desktop source."""

    def __init__(
        self,
        folder_id: str,
        credentials_path: Path,
        token_path: Path,
    ) -> None:
        self.folder_id = folder_id
        self.credentials_path = credentials_path
        self.token_path = token_path
        self._service = None

    def _get_service(self):
        if self._service is not None:
            return self._service

        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        creds = None
        if self.token_path.is_file():
            creds = Credentials.from_authorized_user_file(
                str(self.token_path), DRIVE_READONLY_SCOPES
            )

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.credentials_path.is_file():
                    raise FileNotFoundError(
                        f"Google OAuth credentials not found at '{self.credentials_path}'.\n"
                        "Complete the one-time setup in README.md to download your Desktop OAuth "
                        "client JSON into .secrets/credentials.json, or test locally with "
                        "`python3 sync.py --local-dir <folder>`."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path), DRIVE_READONLY_SCOPES
                )
                creds = flow.run_local_server(port=0)

            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
            try:
                os.chmod(self.token_path, 0o600)
            except OSError:
                pass

        self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def _list_folder_children(self, folder_id: str) -> List[dict]:
        service = self._get_service()
        query = f"'{folder_id}' in parents and trashed = false"
        items: List[dict] = []
        page_token: Optional[str] = None

        while True:
            response = (
                service.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields=(
                        "nextPageToken, "
                        "files(id, name, mimeType, md5Checksum, modifiedTime, createdTime, size)"
                    ),
                    pageSize=200,
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            items.extend(response.get("files", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break

        items.sort(key=lambda entry: str(entry.get("name", "")).lower())
        return items

    def list_files(
        self, draft_prefixes: Sequence[str]
    ) -> Tuple[List[SourceFile], List[str], List[str]]:
        return _walk_drive_tree(
            self.folder_id, self._list_folder_children, draft_prefixes
        )

    def download_file(self, item: SourceFile, destination: Path) -> None:
        from googleapiclient.http import MediaIoBaseDownload

        service = self._get_service()
        if item.mime_type == SLIDES_MIME_TYPE:
            request = service.files().export_media(
                fileId=item.source_id, mimeType="application/pdf"
            )
        else:
            request = service.files().get_media(fileId=item.source_id, supportsAllDrives=True)
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".tmp")

        with tmp.open("wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()

        os.replace(tmp, destination)


class GdriveCliSource(ContentSource):
    """Recursive Google Drive source powered by the authenticated `gdrive` CLI."""

    def __init__(self, folder_id: str, gdrive_bin: str = "gdrive") -> None:
        self.folder_id = folder_id
        self.gdrive_bin = gdrive_bin

    def _run_gdrive(self, args: Sequence[str], max_retries: int = 4) -> subprocess.CompletedProcess:
        for attempt in range(max_retries + 1):
            proc = subprocess.run(
                [self.gdrive_bin, *args],
                text=True,
                capture_output=True,
            )
            if proc.returncode == 0:
                return proc
            err = (proc.stderr or proc.stdout).strip()
            is_rate_limit = any(
                marker in err
                for marker in ("RATE_LIMIT_EXCEEDED", "rateLimitExceeded", "userRateLimitExceeded", "Error 429")
            )
            if is_rate_limit and attempt < max_retries:
                delay = (2 ** (attempt + 1)) + random.uniform(0.0, 0.75)
                time.sleep(delay)
                continue
            raise RuntimeError(f"gdrive {' '.join(args)} failed: {err}")
        raise RuntimeError(f"gdrive {' '.join(args)} failed after retries")

    def _list_folder_children(self, folder_id: str) -> List[dict]:
        proc = self._run_gdrive(["readonly", "ls", folder_id, "--max", "0", "--json"])
        raw = json.loads(proc.stdout or "[]")
        items = raw if isinstance(raw, list) else []
        items.sort(key=lambda entry: str(entry.get("name", "")).lower())
        return items

    def list_files(
        self, draft_prefixes: Sequence[str]
    ) -> Tuple[List[SourceFile], List[str], List[str]]:
        return _walk_drive_tree(
            self.folder_id, self._list_folder_children, draft_prefixes
        )

    def download_file(self, item: SourceFile, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".tmp")
        if item.mime_type == SLIDES_MIME_TYPE:
            self._run_gdrive(["readonly", "export", item.source_id, str(tmp), "--format", "pdf"])
        else:
            self._run_gdrive(["readonly", "download", item.source_id, "--out", str(tmp)])
        os.replace(tmp, destination)

