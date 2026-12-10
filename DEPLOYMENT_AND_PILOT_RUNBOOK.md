# Phase 12 – Deployment, Security Hardening & Controlled Pilot Runbook

## 1. Pre-Deployment Project Audit Summary (Step 1)

- **Entry Point:** `app/main.py` (launched via `start_pilot.py` or `streamlit run app/main.py`)
- **Database Engine & Models:** SQLAlchemy 2.0 ORM backed by `tn_legal_property.db` (SQLite) across 26 models in `app/database/models.py` (including Phase 12 `UserSession` and RBAC fields on `User` & `Property`).
- **Document & Vector Storage Paths:**
  - `STORAGE_DIR` (`./storage/originals`) — SHA-256 hashed original deed/Patta PDFs & images
  - `TRANSLATED_PDF_STORAGE_DIR` (`./storage/translated_pdfs`)
  - `LEGAL_KB_DIR` (`./storage/legal_kb`) & `CHROMA_DB_DIR` (`./storage/chroma_legal_kb`)
  - `TEMP_PROCESSING_DIR` (`./storage/tmp_isolated`) — isolated transient workspace wiped after processing
- **External Integrations:** OpenAI-compatible Chat API (`OpenAITranslationProvider`), local OCR (`PyMuPDF`, `Tesseract`, `EasyOCR`), official government portals (`TNREGINET` / `Tamil Nilam` — CAPTCHA-gated, safe abstention without autonomous scraping).
- **Pre-Phase-12 Backup Snapshot:** Stored cleanly in `backups/pre_phase12_20261209/` (transactional SQLite `.backup`, `app/`, `tests/`, `storage/`, `.streamlit/`, `requirements.txt`, `.env.example`).

---

## 2. Environment Separation & Hosting Architecture (Step 2)

`app/config.py` loads environment overrides in precedence order:
1. `.env.<APP_ENV>` (e.g., `.env.development`, `.env.testing`, `.env.pilot`)
2. `.env`
3. OS environment variables

### Database Scaling Recommendation (SQLite vs PostgreSQL)
- **Development / Testing / Controlled Single-Node Pilot (<= 5 concurrent reviewers):** SQLite (`sqlite:///./tn_legal_property.db`) with `PRAGMA foreign_keys=ON` and `timeout=30.0` is operational.
- **Unrestricted Multi-User Production:** **Do NOT use SQLite** for concurrent multi-officer writes or clustered hosting. Migrate to PostgreSQL (`DATABASE_URL=postgresql://tn_app:<pw>@<host>:5432/tn_legal_property_db`) behind a reverse proxy (HTTPS/TLS via Nginx/Caddy) with daily automated off-host backups.

---

## 3. Startup & Migration Procedure

```bash
# 1. Create & activate virtual environment
python -m venv .venv
.venv\Scripts\activate  # Windows (or source .venv/bin/activate on Linux)

# 2. Install pinned/minimum dependencies
pip install -r requirements.txt

# 3. Configure secrets outside source code
copy .env.example .env.pilot
# Edit .env.pilot: set APP_ENV=pilot, strong SECRET_KEY, DEFAULT_OFFICER_PASSWORD, OPENAI_API_KEY

# 4. Run preflight integrity checks & additive schema migrations cleanly (preserves existing DB)
python start_pilot.py --preflight-only --strict-pilot

# 5. Launch controlled pilot server
python start_pilot.py --host 127.0.0.1 --port 8501
```

---

## 4. Rollback Procedure

If an upgrade or schema migration must be rolled back:
1. Stop the running Streamlit / `start_pilot.py` process.
2. Restore the verified backup database and storage snapshot from `backups/pre_phase12_20261209/`:
   - Copy `backups/pre_phase12_20261209/tn_legal_property.db` -> `tn_legal_property.db`
   - Restore `backups/pre_phase12_20261209/app` and `backups/pre_phase12_20261209/storage` if files changed.
3. Verify SQLite integrity before restarting:
   ```bash
   python -c "import sqlite3; c=sqlite3.connect('tn_legal_property.db'); print(c.execute('PRAGMA integrity_check;').fetchone())"
   ```
4. Restart the previous stable revision.
