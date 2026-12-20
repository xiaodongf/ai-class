# Chat-GP-Teen · AI/ML Class (`ai-class`)

Standalone class website hosted on **Railway.com**, paired with a local CLI sync tool that mirrors slide decks (HTML files, multi-file deck folders, and converted Google Slides) from Google Drive into GitHub while linking directly to runnable **Google Colab** notebooks.

## How It Works

1. **Edit the website freely (`site/index.html`, `site/styles.css`, `site/app.js`):** Add announcements, schedule notes, or custom sections anytime. `sync.py` **never overwrites** your custom website files.
2. **Drop lessons in Google Drive:** Add `.html` decks, multi-file deck folders (`index.html` + images/CSS/JS/demos + optional `README.md`), native Google Slides presentations, and `.ipynb` notebooks into the class Drive folder (`1LdJl0HSSWi0DUKm5oLArMRVFgWD-NQRG`).
3. **Run one command to publish:**
   ```bash
   .venv/bin/python sync.py --publish
   ```
   This mirrors decks into `site/content/decks/`, converts Google Slides to interactive WebP HTML decks, extracts one-sentence content summaries, runs leak/size checks, rebuilds `site/data/manifest.json`, commits, and pushes to GitHub — triggering **Railway GitHub auto-deploy**.

### Notebook Modes (`drive.notebooks_mode` in `config.yaml`)
- **`colab_drive_link` (current default):** Links directly to `https://colab.research.google.com/drive/<file_id>` without committing `.ipynb` files or HTML previews to Git. Make sure shared `.ipynb` files in Drive are viewable by students.
- **`github`:** Downloads `.ipynb` files into `site/content/notebooks/`, renders local read-only HTML previews under `site/content/notebook_previews/`, and generates GitHub-backed Colab/GitHub/download links (no Drive IDs exposed in `manifest.json`).

---

## One-Time Setup

### 1. Local Python Environment
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-sync.txt
```
*(Python 3.11+ is recommended locally and `RAILPACK_PYTHON_VERSION=3.12` on Railway.)*

### 2. Google Drive Access (Choose One)
- **Option A — `gdrive` CLI (used automatically when installed & signed in):** No `.secrets/` file needed inside Antigravity.
- **Option B — Standalone OAuth 2.0 Desktop login (required outside Antigravity):**
  1. Open [Google Cloud Console](https://console.cloud.google.com/) and enable **Google Drive API**.
  2. Configure **OAuth consent screen** with scope `https://www.googleapis.com/auth/drive.readonly` and add yourself as a test user.
  3. Create **Credentials → OAuth client ID → Desktop app**, download JSON, and save locally to `.secrets/credentials.json` (excluded by both `.gitignore` and `.railwayignore`).
  4. Run `.venv/bin/python sync.py --dry-run` to complete the one-time browser sign-in (saves `.secrets/token.json`).

### 3. Railway.com Deployment (Optional Passcode)
1. In [Railway](https://railway.com/), create a new project → **Deploy from GitHub repo** → select `xiaodongf/ai-class` (`main` branch).
2. Railway automatically reads `railway.json` (Railpack builder, minimal `requirements.txt` FastAPI runtime, `/health` healthcheck).
3. Recommended Railway service **Variables**:
   - `RAILPACK_PYTHON_VERSION` = `3.12`
   - *(Optional)* `CLASS_PASSCODE` = `<your-chosen-class-passcode>` *(disabled by default; setting it enables the branded `/unlock` gate with rate-limited verification and 30-day signed cookies)*
   - *(Optional)* `REQUIRE_PASSCODE` = `true` *(fail closed with HTTP 503 if `CLASS_PASSCODE` is missing)*
   - *(Optional)* `SESSION_SECRET` = `<random-string>`
4. Under **Settings → Networking**, generate a Railway domain (or attach your custom domain).

> **Tip:** When `CLASS_PASSCODE` is enabled, rotating its value in Railway immediately invalidates all previously issued student cookies.

---

## Organizing Files in Google Drive

- **Flat files in root folder:** Paired automatically by leading lesson number (`01_*`, `Week 2*`) or explicit `file_groups` rules in `config.yaml`.
- **Native Google Slides:** Automatically exported to PDF and converted into crisp, keyboard-navigable WebP HTML decks. When two files share an identical name, the newer copy wins.
- **Multi-file deck folders:** Create a subfolder (e.g., `03_transformers/`) with `index.html`, assets, and an optional `README.md` (its first paragraph becomes the lesson summary).
- **Drafts & ignored files:** Prefix any file or folder with `_`, `[DRAFT]`, or `DRAFT_` — or list exact filenames under `drive.ignore_files` in `config.yaml` (e.g., broken backups like `week4-5.ipynb`).
- **Custom titles, summaries & order:** Override any file or lesson in `config.yaml` under `file_overrides:` or `lessons:`.

---

## Day-to-Day Commands

| Command | What It Does |
| :--- | :--- |
| `.venv/bin/python sync.py --dry-run` | Preview exact `+ added / ~ updated / - removed` diff from Drive without changing files |
| `.venv/bin/python sync.py` | Mirror Drive decks into `site/content/decks/` and rebuild `site/data/manifest.json` |
| `.venv/bin/python sync.py --preview` | Sync and run the FastAPI site locally at `http://127.0.0.1:8000` |
| `.venv/bin/python sync.py --preview --no-sync --port 8765` | Serve current `site/` files without syncing from Drive |
| `.venv/bin/python sync.py --preview --passcode secret123` | Preview locally with the branded `/unlock` passcode gate enabled |
| `.venv/bin/python sync.py --publish` | Sync Drive, commit `site/content/`, `site/data/manifest.json`, and `config.yaml`, and push to GitHub (auto-deploys to Railway) |
| `.venv/bin/python sync.py --publish --all` | Same as `--publish`, also committing direct edits you made to `site/index.html`, `site/styles.css`, etc. |
| `.venv/bin/python sync.py --publish --strict` | Abort before committing/pushing if any disallowed Drive-link leak warnings are found |
| `.venv/bin/python sync.py --local-dir /path/to/folder --preview` | Test locally from any folder on your Mac without Google Drive access |
