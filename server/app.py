from __future__ import annotations

import html
import json
import mimetypes
import os
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Deque, Dict, Optional, Tuple
from urllib.parse import quote

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from server.auth import (
    COOKIE_NAME,
    SESSION_TTL_SECONDS,
    AuthConfig,
    create_session_token,
    safe_next_path,
    verify_passcode,
    verify_session_token,
)

# Ensure common web/notebook MIME types are registered consistently across platforms.
mimetypes.add_type("application/x-ipynb+json", ".ipynb")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("text/javascript", ".mjs")

PUBLIC_PATHS = {
    "/health",
    "/unlock",
    "/logout",
    "/unlock.css",
    "/favicon.svg",
    "/api/auth-status",
}

UNLOCK_RATE_LIMIT_MAX_ATTEMPTS = 10
UNLOCK_RATE_LIMIT_WINDOW_SECONDS = 60.0

DEFAULT_SITE_META = {
    "title": "Chat-GP-Teen · AI/ML Class",
    "tagline": "Hands-on AI & Machine Learning",
    "default_theme": "light",
}


class _UnlockRateLimiter:
    """Lightweight in-memory sliding-window rate limiter for failed passcode attempts."""

    def __init__(self, max_attempts: int, window_seconds: float) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: Dict[str, Deque[float]] = defaultdict(deque)

    def _prune(self, client_key: str, now: float) -> Deque[float]:
        bucket = self._failures[client_key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def check_retry_after(self, client_key: str, now: Optional[float] = None) -> int:
        current = time.monotonic() if now is None else now
        bucket = self._prune(client_key, current)
        if len(bucket) < self.max_attempts:
            return 0
        oldest = bucket[0]
        return max(1, int(self.window_seconds - (current - oldest)) + 1)

    def record_failure(self, client_key: str, now: Optional[float] = None) -> None:
        current = time.monotonic() if now is None else now
        bucket = self._prune(client_key, current)
        bucket.append(current)

    def reset(self, client_key: str) -> None:
        self._failures.pop(client_key, None)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _load_site_meta(site_dir: Path, config_path: Path) -> Dict[str, str]:
    """Load unlock page branding from manifest.json first (no YAML dependency in prod)."""
    meta = dict(DEFAULT_SITE_META)
    manifest_path = site_dir / "data" / "manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            site_cfg = data.get("site") if isinstance(data, dict) else None
            if isinstance(site_cfg, dict):
                for key in ("title", "tagline", "default_theme"):
                    val = site_cfg.get(key)
                    if isinstance(val, str) and val.strip():
                        meta[key] = val.strip()
                return meta
        except Exception:
            pass

    if not config_path.is_file():
        return meta
    try:
        import yaml  # Local/dev convenience when PyYAML is installed.

        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        site_cfg = raw.get("site") or {}
        for key in ("title", "tagline", "default_theme"):
            if isinstance(site_cfg.get(key), str) and site_cfg[key].strip():
                meta[key] = site_cfg[key].strip()
    except Exception:
        pass
    return meta


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if forwarded_proto:
        first_proto = forwarded_proto.split(",")[0].strip().lower()
        if first_proto == "https":
            return True
        if first_proto == "http":
            return False
    return request.url.scheme == "https"


def _is_safe_subpath(root: Path, target: Path) -> bool:
    try:
        root_resolved = root.resolve()
        target_resolved = target.resolve()
        return (
            os.path.commonpath([str(root_resolved), str(target_resolved)])
            == str(root_resolved)
            and target_resolved != root_resolved
        )
    except ValueError:
        return False


def _wants_json(request: Request) -> bool:
    path = request.url.path
    if path.startswith("/data/") or path.startswith("/api/") or path.startswith("/download/"):
        return True
    accept = request.headers.get("accept", "")
    return "application/json" in accept and "text/html" not in accept


def _render_unlock_page(
    site_dir: Path,
    site_meta: Dict[str, str],
    next_path: str,
    error_message: str = "",
) -> str:
    template_path = site_dir / "unlock.html"
    error_html = ""
    if error_message:
        error_html = (
            '<p class="unlock-error" role="alert">'
            f"{html.escape(error_message)}"
            "</p>"
        )

    if template_path.is_file():
        tpl = template_path.read_text(encoding="utf-8")
        return (
            tpl.replace("{{SITE_TITLE}}", html.escape(site_meta["title"]))
            .replace("{{SITE_TAGLINE}}", html.escape(site_meta["tagline"]))
            .replace("{{DEFAULT_THEME}}", html.escape(site_meta["default_theme"]))
            .replace("{{NEXT_PATH}}", html.escape(next_path))
            .replace("{{ERROR_BLOCK}}", error_html)
        )

    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(site_meta['title'])}</title></head>"
        "<body><main>"
        f"<h1>{html.escape(site_meta['title'])}</h1>"
        f"<p>{html.escape(site_meta['tagline'])}</p>"
        f"{error_html}"
        "<form method='post' action='/unlock'>"
        f"<input type='hidden' name='next' value='{html.escape(next_path)}'>"
        "<input type='password' name='passcode' placeholder='Class passcode' required>"
        "<button type='submit'>Unlock</button>"
        "</form></main></body></html>"
    )


def _resolve_static_target(site_dir: Path, url_path: str) -> Optional[Path]:
    rel = url_path.lstrip("/")
    if not rel:
        candidate = site_dir / "index.html"
        return candidate if candidate.is_file() else None

    site_root = site_dir.resolve()
    candidate = (site_root / rel).resolve()
    if not _is_safe_subpath(site_root, candidate):
        return None
    if candidate.is_dir():
        index_file = candidate / "index.html"
        return index_file if index_file.is_file() else None
    if candidate.is_file():
        return candidate
    return None


def _apply_security_headers(response: Response) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )


def _apply_cache_headers(response: Response, file_path: Path) -> None:
    _apply_security_headers(response)
    suffix = file_path.suffix.lower()
    if suffix in {".html", ".htm", ".json", ".js", ".css"}:
        response.headers["Cache-Control"] = "no-cache"
    else:
        response.headers["Cache-Control"] = "public, max-age=300"


def create_app(
    site_dir: Optional[Path] = None,
    config_path: Optional[Path] = None,
    rate_limit_max_attempts: int = UNLOCK_RATE_LIMIT_MAX_ATTEMPTS,
    rate_limit_window_seconds: float = UNLOCK_RATE_LIMIT_WINDOW_SECONDS,
) -> FastAPI:
    repo_root = Path(__file__).resolve().parent.parent
    resolved_site_dir = (site_dir or (repo_root / "site")).resolve()
    resolved_config_path = (config_path or (repo_root / "config.yaml")).resolve()
    rate_limiter = _UnlockRateLimiter(
        max_attempts=rate_limit_max_attempts,
        window_seconds=rate_limit_window_seconds,
    )

    app = FastAPI(title="Chat-GP-Teen AI/ML Class", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def passcode_gate_middleware(request: Request, call_next):
        path = request.url.path
        auth_cfg = AuthConfig.from_env()

        if path in PUBLIC_PATHS:
            response = await call_next(request)
            _apply_security_headers(response)
            return response

        if auth_cfg.fail_closed:
            if _wants_json(request):
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": (
                            "Site locked: CLASS_PASSCODE environment variable "
                            "must be configured on Railway."
                        )
                    },
                )
            return HTMLResponse(
                status_code=503,
                content=(
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<title>Configuration Required</title></head><body "
                    "style='font-family:system-ui,sans-serif;max-width:520px;"
                    "margin:4rem auto;padding:1.5rem;'>"
                    "<h1>Class Passcode Not Configured</h1>"
                    "<p>Set the <code>CLASS_PASSCODE</code> variable in Railway "
                    "service settings to unlock this deployment.</p></body></html>"
                ),
            )

        if auth_cfg.passcode_active:
            token = request.cookies.get(COOKIE_NAME)
            if not verify_session_token(
                token,
                passcode=auth_cfg.passcode,
                session_secret=auth_cfg.session_secret,
            ):
                if _wants_json(request):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "Class passcode required"},
                    )
                raw_target = path
                if request.url.query:
                    raw_target = f"{path}?{request.url.query}"
                next_dest = safe_next_path(raw_target)
                redirect_url = "/unlock"
                if next_dest != "/":
                    redirect_url = f"/unlock?next={quote(next_dest, safe='')}"
                return RedirectResponse(url=redirect_url, status_code=302)

        response = await call_next(request)
        _apply_security_headers(response)
        return response

    @app.get("/health")
    async def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/auth-status")
    async def auth_status(request: Request) -> Dict[str, bool]:
        auth_cfg = AuthConfig.from_env()
        if not auth_cfg.passcode_active:
            return {
                "passcode_enabled": False,
                "authenticated": not auth_cfg.fail_closed,
            }
        token = request.cookies.get(COOKIE_NAME)
        authenticated = verify_session_token(
            token,
            passcode=auth_cfg.passcode,
            session_secret=auth_cfg.session_secret,
        )
        return {"passcode_enabled": True, "authenticated": authenticated}

    @app.get("/favicon.svg")
    async def favicon_svg() -> Response:
        icon_file = resolved_site_dir / "favicon.svg"
        if not icon_file.is_file():
            return Response(status_code=404)
        resp = FileResponse(icon_file, media_type="image/svg+xml")
        _apply_cache_headers(resp, icon_file)
        return resp

    @app.get("/unlock.css")
    async def unlock_css() -> Response:
        css_file = resolved_site_dir / "unlock.css"
        if not css_file.is_file():
            return Response(status_code=404)
        resp = FileResponse(css_file, media_type="text/css")
        _apply_cache_headers(resp, css_file)
        return resp

    @app.get("/unlock", response_class=HTMLResponse)
    async def unlock_get(request: Request, next: Optional[str] = None) -> Response:
        auth_cfg = AuthConfig.from_env()
        next_dest = safe_next_path(next)
        if auth_cfg.fail_closed:
            return HTMLResponse(
                status_code=503,
                content="CLASS_PASSCODE must be set in Railway service variables.",
            )
        if not auth_cfg.passcode_active:
            return RedirectResponse(url=next_dest, status_code=302)
        if verify_session_token(
            request.cookies.get(COOKIE_NAME),
            passcode=auth_cfg.passcode,
            session_secret=auth_cfg.session_secret,
        ):
            return RedirectResponse(url=next_dest, status_code=302)
        meta = _load_site_meta(resolved_site_dir, resolved_config_path)
        body = _render_unlock_page(resolved_site_dir, meta, next_dest)
        return HTMLResponse(content=body, headers={"Cache-Control": "no-store"})

    async def _extract_unlock_payload(request: Request) -> Tuple[str, str, bool]:
        content_type = request.headers.get("content-type", "").lower()
        if "application/json" in content_type:
            try:
                data = await request.json()
            except Exception:
                data = {}
            return (
                str(data.get("passcode", "")),
                safe_next_path(data.get("next")),
                True,
            )
        form = await request.form()
        return (
            str(form.get("passcode", "")),
            safe_next_path(str(form.get("next", "/"))),
            False,
        )

    @app.post("/unlock")
    async def unlock_post(request: Request) -> Response:
        auth_cfg = AuthConfig.from_env()
        candidate, next_dest, is_json = await _extract_unlock_payload(request)

        if auth_cfg.fail_closed:
            return JSONResponse(
                status_code=503,
                content={"detail": "CLASS_PASSCODE not configured."},
            )
        if not auth_cfg.passcode_active:
            if is_json:
                return JSONResponse({"ok": True, "next": next_dest})
            return RedirectResponse(url=next_dest, status_code=303)

        client_key = _client_ip(request)
        retry_after = rate_limiter.check_retry_after(client_key)
        if retry_after > 0:
            if is_json:
                return JSONResponse(
                    status_code=429,
                    content={
                        "ok": False,
                        "detail": f"Too many attempts. Try again in {retry_after} seconds.",
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            meta = _load_site_meta(resolved_site_dir, resolved_config_path)
            body = _render_unlock_page(
                resolved_site_dir,
                meta,
                next_dest,
                error_message=f"Too many incorrect attempts. Please try again in {retry_after} seconds.",
            )
            return HTMLResponse(
                content=body,
                status_code=429,
                headers={"Cache-Control": "no-store", "Retry-After": str(retry_after)},
            )

        if not verify_passcode(candidate, auth_cfg.passcode):
            rate_limiter.record_failure(client_key)
            if is_json:
                return JSONResponse(
                    status_code=401,
                    content={"ok": False, "detail": "Incorrect passcode. Please try again."},
                )
            meta = _load_site_meta(resolved_site_dir, resolved_config_path)
            body = _render_unlock_page(
                resolved_site_dir,
                meta,
                next_dest,
                error_message="Incorrect class passcode. Please try again.",
            )
            return HTMLResponse(
                content=body,
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )

        rate_limiter.reset(client_key)
        token = create_session_token(
            passcode=auth_cfg.passcode,
            session_secret=auth_cfg.session_secret,
        )
        if is_json:
            response: Response = JSONResponse({"ok": True, "next": next_dest})
        else:
            response = RedirectResponse(url=next_dest, status_code=303)

        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
        return response

    @app.post("/logout")
    async def logout() -> Response:
        response = RedirectResponse(url="/unlock", status_code=303)
        response.delete_cookie(key=COOKIE_NAME, path="/")
        return response

    @app.get("/download/notebooks/{file_path:path}")
    async def download_notebook(file_path: str) -> Response:
        notebooks_root = (resolved_site_dir / "content" / "notebooks").resolve()
        if not notebooks_root.is_dir():
            return JSONResponse(status_code=404, content={"detail": "Notebook not found"})
        candidate = (notebooks_root / file_path).resolve()
        if (
            not _is_safe_subpath(notebooks_root, candidate)
            or not candidate.is_file()
            or candidate.suffix.lower() != ".ipynb"
        ):
            return JSONResponse(status_code=404, content={"detail": "Notebook not found"})
        response = FileResponse(
            candidate,
            media_type="application/x-ipynb+json",
            filename=candidate.name,
        )
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/")
    @app.get("/{full_path:path}")
    async def serve_site(full_path: str = "") -> Response:
        # Never expose unlock.html directly when unlocked via raw path lookup.
        if full_path.strip("/") == "unlock.html":
            return RedirectResponse(url="/unlock", status_code=302)

        # Ensure /playground resolves with a trailing slash so relative Vite assets work.
        if full_path == "playground":
            return RedirectResponse(url="/playground/", status_code=302)

        target = _resolve_static_target(resolved_site_dir, f"/{full_path}")
        if target is None:
            return HTMLResponse(
                status_code=404,
                content=(
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<title>Not Found</title></head><body "
                    "style='font-family:system-ui,sans-serif;max-width:520px;"
                    "margin:4rem auto;padding:1.5rem;'>"
                    "<h1>Page not found</h1>"
                    "<p><a href='/'>Return to class homepage</a></p>"
                    "</body></html>"
                ),
            )
        media_type, _ = mimetypes.guess_type(str(target))
        response = FileResponse(target, media_type=media_type)
        _apply_cache_headers(response, target)
        # Enable SharedArrayBuffer (inline Python input() & KeyboardInterrupt) for the Pyodide playground.
        if full_path.startswith("playground/"):
            response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
            response.headers["Cross-Origin-Embedder-Policy"] = "credentialless"
        return response

    return app


app = create_app()
