#!/usr/bin/env python3
"""CLI tool to sync AI/ML class content from Google Drive into GitHub for Railway auto-deploy."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from sync.config import load_config
from sync.drive_source import (
    ContentSource,
    GdriveCliSource,
    GoogleDriveSource,
    LocalDirSource,
)
from sync.pipeline import SyncReport, run_sync


def _print_report(report: SyncReport) -> None:
    prefix = "[DRY RUN] " if report.dry_run else ""
    print(
        f"\n{prefix}Sync summary: "
        f"{report.lesson_count} lesson(s) | "
        f"{report.deck_count} deck(s) | "
        f"{report.notebook_count} notebook(s)"
    )

    if report.added:
        print(f"  + Added ({len(report.added)}):")
        for item in report.added:
            print(f"      + {item}")
    if report.updated:
        print(f"  ~ Updated ({len(report.updated)}):")
        for item in report.updated:
            print(f"      ~ {item}")
    if report.removed:
        print(f"  - Removed ({len(report.removed)}):")
        for item in report.removed:
            print(f"      - {item}")
    if not report.has_changes:
        print("  (No file changes detected)")

    if report.skipped_drafts:
        print(f"  Skipped drafts ({len(report.skipped_drafts)}):")
        for draft in report.skipped_drafts:
            print(f"      · {draft}")

    if report.source_warnings:
        print("\nSource warnings:")
        for warning in report.source_warnings:
            print(f"  ! {warning}")

    if report.large_file_warnings:
        print("\nLarge file warnings (GitHub limit is 100 MB/file):")
        for lf in report.large_file_warnings:
            print(
                f"  ! {lf.rel_path} is {lf.size_mb:.1f} MB "
                f"(threshold: {lf.limit_mb:.0f} MB — consider a Railway Bucket for large media)"
            )

    if report.leak_warnings:
        print("\nWARNING: Possible Google Drive links detected in synced content:")
        for leak in report.leak_warnings:
            print(f"  ! [{leak.label}] {leak.rel_path}: {leak.snippet}")


def _run_git(args: List[str], repo_root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        text=True,
        capture_output=True,
    )


def _publish_to_github(repo_root: Path, report: SyncReport, include_all: bool, message: Optional[str]) -> int:
    if include_all:
        add_targets = ["."]
    else:
        add_targets = ["site/content", "site/data/manifest.json"]
        if (repo_root / "config.yaml").is_file():
            add_targets.append("config.yaml")

    add_res = _run_git(["add", "--", *add_targets], repo_root)
    if add_res.returncode != 0:
        print(f"git add failed:\n{add_res.stderr}", file=sys.stderr)
        return add_res.returncode

    status_res = _run_git(["diff", "--cached", "--name-only"], repo_root)
    staged_files = [line.strip() for line in status_res.stdout.splitlines() if line.strip()]
    if not staged_files:
        print("\nNothing new to commit — repository is already up to date.")
        return 0

    commit_msg = message or (
        f"Sync class content ({report.lesson_count} lessons, "
        f"+{len(report.added)} ~{len(report.updated)} -{len(report.removed)})"
    )
    commit_res = _run_git(["commit", "-m", commit_msg], repo_root)
    if commit_res.returncode != 0:
        print(f"git commit failed:\n{commit_res.stderr or commit_res.stdout}", file=sys.stderr)
        return commit_res.returncode

    print(f"\nCommitted {len(staged_files)} file(s): {commit_msg}")
    push_res = _run_git(["push", "origin", "HEAD"], repo_root)
    if push_res.returncode != 0:
        print(f"git push failed:\n{push_res.stderr or push_res.stdout}", file=sys.stderr)
        return push_res.returncode

    print("Pushed to origin — Railway will auto-deploy shortly.")
    return 0


def _start_preview_server(host: str, port: int, passcode: Optional[str]) -> int:
    if passcode is not None:
        os.environ["CLASS_PASSCODE"] = passcode
    print(f"\nStarting local preview server at http://{host}:{port}")
    if os.environ.get("CLASS_PASSCODE"):
        print("  Passcode gate: ENABLED (test the branded /unlock screen)")
    else:
        print("  Passcode gate: disabled locally (pass --passcode <pw> to test /unlock)")
    print("  Press Ctrl+C to stop.\n")

    import uvicorn

    uvicorn.run("server.app:app", host=host, port=port, reload=False)
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync AI/ML class decks & Colab notebooks from Google Drive to GitHub/Railway."
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to config.yaml (default: config.yaml)",
    )
    parser.add_argument(
        "--local-dir",
        default=None,
        help="Sync from a local folder instead of Google Drive (useful for offline testing)",
    )
    parser.add_argument(
        "--source",
        choices=["auto", "gdrive", "oauth"],
        default="auto",
        help="Google Drive auth backend: auto (prefer gdrive CLI if available, else OAuth), gdrive, or oauth",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned additions, updates, and removals without modifying files",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any Drive-link leak warnings are found",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Commit synced content and push to origin (triggers Railway GitHub auto-deploy)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="With --publish, also stage edits to site/index.html, CSS, and other tracked files",
    )
    parser.add_argument(
        "--message",
        default=None,
        help="Custom git commit message when using --publish",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Run the FastAPI server locally after syncing so you can inspect the site",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="With --preview, skip syncing and immediately serve existing site/ files",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Preview server bind host")
    parser.add_argument("--port", type=int, default=8000, help="Preview server port")
    parser.add_argument(
        "--passcode",
        default=None,
        help="With --preview, set CLASS_PASSCODE locally to test the unlock page",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parent

    if args.preview and args.no_sync:
        return _start_preview_server(args.host, args.port, args.passcode)

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = repo_root / config_path
    config = load_config(config_path)

    source: ContentSource
    if args.local_dir:
        source = LocalDirSource(Path(args.local_dir))
    else:
        creds_path = Path(config.drive.credentials_path)
        if not creds_path.is_absolute():
            creds_path = repo_root / creds_path
        token_path = Path(config.drive.token_path)
        if not token_path.is_absolute():
            token_path = repo_root / token_path

        gdrive_bin = shutil.which("gdrive")
        use_gdrive = args.source == "gdrive" or (
            args.source == "auto" and gdrive_bin is not None and not creds_path.is_file()
        )
        if use_gdrive:
            if not gdrive_bin:
                raise FileNotFoundError("`gdrive` CLI not found on PATH.")
            source = GdriveCliSource(folder_id=config.drive.folder_id, gdrive_bin=gdrive_bin)
        else:
            source = GoogleDriveSource(
                folder_id=config.drive.folder_id,
                credentials_path=creds_path,
                token_path=token_path,
            )

    report = run_sync(
        config=config,
        source=source,
        repo_root=repo_root,
        dry_run=args.dry_run,
    )
    _print_report(report)

    if args.strict and report.leak_warnings:
        print(
            "\nAborting (--strict): remove Google Drive links from the flagged files before publishing.",
            file=sys.stderr,
        )
        return 2

    if args.publish:
        if args.dry_run:
            print("\nSkipping --publish because --dry-run was set.")
            return 0
        code = _publish_to_github(repo_root, report, include_all=args.all, message=args.message)
        if code != 0:
            return code

    if args.preview:
        return _start_preview_server(args.host, args.port, args.passcode)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
