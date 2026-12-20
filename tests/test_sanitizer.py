from __future__ import annotations

from pathlib import Path

from sync.sanitizer import scan_directory_for_issues, scan_text_for_drive_leaks


def test_detects_drive_and_docs_links_and_folder_id():
    folder_id = "1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG"
    sample = (
        'See <a href="https://drive.google.com/file/d/abc123/view">file</a> '
        'and https://docs.google.com/presentation/d/xyz/edit '
        f"folder {folder_id}"
    )
    findings = scan_text_for_drive_leaks(sample, rel_path="decks/01.html", folder_id=folder_id)
    labels = {f.label for f in findings}
    assert "Google Drive URL" in labels
    assert "Google Docs/Slides/Sheets URL" in labels
    assert "Google Drive folder ID" in labels


def test_clean_github_colab_link_produces_zero_findings():
    sample = (
        '<a href="https://colab.research.google.com/github/xiaodongf/ai-class/blob/main/'
        'site/content/notebooks/01_lab.ipynb">Open in Colab</a>'
    )
    findings = scan_text_for_drive_leaks(
        sample,
        rel_path="notebook_previews/01-lab.html",
        folder_id="1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG",
    )
    assert findings == []


def test_colab_drive_link_mode_awareness():
    sample = (
        '<a href="https://colab.research.google.com/drive/1nne08GJsjaXuIKPu0ozgy59pwDCzETUP">'
        "Open in Colab</a>"
    )
    strict_findings = scan_text_for_drive_leaks(
        sample,
        rel_path="decks/01.html",
        folder_id="1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG",
        flag_colab_drive_links=True,
    )
    assert any(f.label == "Colab Drive URL" for f in strict_findings)

    allowed_findings = scan_text_for_drive_leaks(
        sample,
        rel_path="decks/01.html",
        folder_id="1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG",
        flag_colab_drive_links=False,
    )
    assert allowed_findings == []


def test_large_file_warning(tmp_path: Path):
    big = tmp_path / "decks" / "huge.bin"
    big.parent.mkdir(parents=True)
    big.write_bytes(b"x" * (2 * 1024 * 1024))  # 2 MB
    leaks, large = scan_directory_for_issues(tmp_path, large_file_warn_mb=1.0)
    assert leaks == []
    assert len(large) == 1
    assert large[0].rel_path == "decks/huge.bin"
