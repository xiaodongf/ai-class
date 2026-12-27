from __future__ import annotations

import json
import subprocess
from unittest.mock import patch

from sync.drive_source import (
    SLIDES_MIME_TYPE,
    GdriveCliSource,
    _deduplicate_folder_entries,
)


def test_deduplicate_folder_entries_keeps_newest():
    warnings = []
    entries = [
        {"id": "old", "name": "Python Week 2", "modifiedTime": "2026-09-13T00:00:00Z"},
        {"id": "new", "name": "Python Week 2", "modifiedTime": "2026-09-20T00:00:00Z"},
        {"id": "other", "name": "Week 1", "modifiedTime": "2026-09-01T00:00:00Z"},
    ]
    deduped = _deduplicate_folder_entries(entries, "", warnings)
    assert [e["id"] for e in deduped] == ["new", "other"]
    assert len(warnings) == 1
    assert "Python Week 2" in warnings[0]


def test_gdrive_cli_source_retries_on_rate_limit_and_skips_google_docs():
    rate_limit = subprocess.CompletedProcess(
        args=["gdrive"],
        returncode=1,
        stdout="",
        stderr="Error 403: RATE_LIMIT_EXCEEDED",
    )
    listing = subprocess.CompletedProcess(
        args=["gdrive"],
        returncode=0,
        stdout=json.dumps(
            [
                {
                    "id": "slide-1",
                    "name": "Week 1 Slides",
                    "mimeType": SLIDES_MIME_TYPE,
                    "modifiedTime": "2026-09-01T00:00:00Z",
                    "size": "100",
                },
                {
                    "id": "doc-1",
                    "name": "Notes",
                    "mimeType": "application/vnd.google-apps.document",
                    "modifiedTime": "2026-09-01T00:00:00Z",
                },
                {
                    "id": "draft-1",
                    "name": "_wip.html",
                    "mimeType": "text/html",
                },
            ]
        ),
        stderr="",
    )

    src = GdriveCliSource(folder_id="root-id", gdrive_bin="gdrive")
    with patch("sync.drive_source.subprocess.run", side_effect=[rate_limit, listing]) as mock_run, patch(
        "sync.drive_source.time.sleep"
    ) as mock_sleep:
        files, drafts, warnings = src.list_files(["_"])

    assert mock_run.call_count == 2
    assert mock_run.call_args[0][0] == ["gdrive", "readonly", "ls", "root-id", "--max", "0", "--json"]
    assert mock_sleep.call_count == 1
    assert len(files) == 1
    assert files[0].source_id == "slide-1"
    assert drafts == ["_wip.html"]
    assert len(warnings) == 1
    assert "Notes" in warnings[0]
