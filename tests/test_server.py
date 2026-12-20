from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.app import create_app


def _build_fixture_site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "data").mkdir(parents=True)
    (site / "content" / "decks" / "02_nn" / "assets").mkdir(parents=True)
    (site / "content" / "notebooks").mkdir(parents=True)
    (site / "content" / "notebook_previews").mkdir(parents=True)

    (site / "index.html").write_text("<!doctype html><html><body>HOME OK</body></html>", encoding="utf-8")
    (site / "unlock.html").write_text(
        "<!doctype html><html><body><h1>{{SITE_TITLE}}</h1>{{ERROR_BLOCK}}"
        "<form method='post' action='/unlock'><input name='passcode'></form></body></html>",
        encoding="utf-8",
    )
    (site / "unlock.css").write_text("body { margin: 0; }", encoding="utf-8")
    (site / "data" / "manifest.json").write_text('{"lessons": []}', encoding="utf-8")
    (site / "content" / "decks" / "01_intro.html").write_text("<h1>Deck 1</h1>", encoding="utf-8")
    (site / "content" / "decks" / "02_nn" / "index.html").write_text("<h1>Deck 2</h1>", encoding="utf-8")
    (site / "content" / "decks" / "02_nn" / "assets" / "fig.svg").write_text("<svg/>", encoding="utf-8")
    (site / "content" / "notebooks" / "01_lab.ipynb").write_text('{"cells":[]}', encoding="utf-8")
    (site / "content" / "notebook_previews" / "01-lab.html").write_text("<h1>Preview</h1>", encoding="utf-8")
    return site


def test_passcode_gate_full_lifecycle(tmp_path: Path, monkeypatch):
    site = _build_fixture_site(tmp_path)
    monkeypatch.setenv("CLASS_PASSCODE", "teen-ai-2026")
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)

    app = create_app(site_dir=site, config_path=tmp_path / "missing.yaml")
    client = TestClient(app)

    # /health and /unlock.css stay accessible
    assert client.get("/health").status_code == 200
    assert client.get("/unlock.css").status_code == 200

    # Unauthenticated HTML request redirects to /unlock
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/unlock"

    # Unauthenticated data/download/deck requests blocked
    assert client.get("/data/manifest.json", follow_redirects=False).status_code == 401
    assert client.get("/download/notebooks/01_lab.ipynb", follow_redirects=False).status_code == 401
    assert client.get("/content/decks/01_intro.html", follow_redirects=False).status_code == 302

    # Wrong passcode returns 401 with error message
    bad = client.post("/unlock", data={"passcode": "wrong", "next": "/"}, follow_redirects=False)
    assert bad.status_code == 401
    assert "Incorrect class passcode" in bad.text

    # Valid passcode sets HttpOnly cookie and unlocks everything
    good = client.post(
        "/unlock",
        data={"passcode": "teen-ai-2026", "next": "/content/decks/01_intro.html"},
        follow_redirects=False,
    )
    assert good.status_code == 303
    assert good.headers["location"] == "/content/decks/01_intro.html"
    assert "httponly" in good.headers.get("set-cookie", "").lower()

    assert client.get("/").text == "<!doctype html><html><body>HOME OK</body></html>"
    assert client.get("/data/manifest.json").status_code == 200
    assert client.get("/content/decks/02_nn/").text == "<h1>Deck 2</h1>"
    assert client.get("/content/decks/02_nn/assets/fig.svg").status_code == 200

    # Download endpoint sets attachment header and blocks path traversal
    dl = client.get("/download/notebooks/01_lab.ipynb")
    assert dl.status_code == 200
    assert "attachment" in dl.headers.get("content-disposition", "").lower()
    assert client.get("/download/notebooks/../decks/01_intro.html").status_code == 404

    # Rotating CLASS_PASSCODE immediately invalidates previously issued cookie!
    monkeypatch.setenv("CLASS_PASSCODE", "new-semester-code")
    assert client.get("/data/manifest.json", follow_redirects=False).status_code == 401

    # Re-authenticate and test /logout
    assert (
        client.post("/unlock", data={"passcode": "new-semester-code"}, follow_redirects=False).status_code
        == 303
    )
    assert client.get("/data/manifest.json").status_code == 200
    assert client.post("/logout", follow_redirects=False).status_code == 303
    assert client.get("/data/manifest.json", follow_redirects=False).status_code == 401


def test_open_by_default_on_railway_when_passcode_disabled(tmp_path: Path, monkeypatch):
    site = _build_fixture_site(tmp_path)
    monkeypatch.delenv("CLASS_PASSCODE", raising=False)
    monkeypatch.delenv("REQUIRE_PASSCODE", raising=False)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")

    app = create_app(site_dir=site, config_path=tmp_path / "missing.yaml")
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/data/manifest.json").status_code == 200
    assert client.get("/api/auth-status").json() == {
        "passcode_enabled": False,
        "authenticated": True,
    }


def test_fail_closed_only_when_require_passcode_is_explicitly_set(tmp_path: Path, monkeypatch):
    site = _build_fixture_site(tmp_path)
    monkeypatch.delenv("CLASS_PASSCODE", raising=False)
    monkeypatch.setenv("REQUIRE_PASSCODE", "true")

    app = create_app(site_dir=site, config_path=tmp_path / "missing.yaml")
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 503
    assert client.get("/data/manifest.json").status_code == 503


def test_open_redirect_protection(tmp_path: Path, monkeypatch):
    site = _build_fixture_site(tmp_path)
    monkeypatch.setenv("CLASS_PASSCODE", "secret")
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)

    app = create_app(site_dir=site, config_path=tmp_path / "missing.yaml")
    client = TestClient(app)

    res = client.post(
        "/unlock",
        data={"passcode": "secret", "next": "https://evil.example/phish"},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert res.headers["location"] == "/"


def test_security_headers_favicon_and_multi_value_forwarded_proto(tmp_path: Path, monkeypatch):
    site = _build_fixture_site(tmp_path)
    (site / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (site / "data" / "manifest.json").write_text(
        '{"site": {"title": "Manifest Brand", "tagline": "From Manifest"}, "lessons": []}',
        encoding="utf-8",
    )
    monkeypatch.setenv("CLASS_PASSCODE", "secret")
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)

    app = create_app(site_dir=site, config_path=tmp_path / "missing.yaml")
    client = TestClient(app)

    fav = client.get("/favicon.svg")
    assert fav.status_code == 200
    assert fav.headers["x-content-type-options"] == "nosniff"
    assert fav.headers["x-frame-options"] == "SAMEORIGIN"
    assert fav.headers["referrer-policy"] == "strict-origin-when-cross-origin"

    unlock_page = client.get("/unlock")
    assert unlock_page.status_code == 200
    assert "Manifest Brand" in unlock_page.text

    login = client.post(
        "/unlock",
        data={"passcode": "secret", "next": "/"},
        headers={"x-forwarded-proto": "https, http"},
        follow_redirects=False,
    )
    assert login.status_code == 303
    assert "secure" in login.headers.get("set-cookie", "").lower()


def test_unlock_rate_limiting(tmp_path: Path, monkeypatch):
    site = _build_fixture_site(tmp_path)
    monkeypatch.setenv("CLASS_PASSCODE", "secret")
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)

    app = create_app(
        site_dir=site,
        config_path=tmp_path / "missing.yaml",
        rate_limit_max_attempts=2,
        rate_limit_window_seconds=60.0,
    )
    client = TestClient(app)

    assert client.post("/unlock", json={"passcode": "wrong1"}).status_code == 401
    assert client.post("/unlock", json={"passcode": "wrong2"}).status_code == 401
    blocked = client.post("/unlock", json={"passcode": "secret"})
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers
