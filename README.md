# Invoice Intake Automation

AI-powered Japanese invoice intake, deterministic financial verification, human review workbench, and accounting API integration built for Sample Trading Co., Ltd.

## Architecture

- **Backend**: Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite, HTTPX
- **AI & Document Processing**: OpenAI Responses API (`responses.parse` with Pydantic Structured Outputs), PyMuPDF (multi-page PDF text + rendering), Pillow (EXIF/image preprocessing), RapidFuzz (supplier matching)
- **Frontend**: React, TypeScript, Vite, Tailwind CSS, Lucide icons
- **Accounting System**: Provided `accounting_api.py` (unmodified, listening on `http://localhost:8080`)
- **Tests**: Pytest, Respx, Vitest

## Prerequisites (Windows)

- Python 3.11+ (tested on Python 3.14)
- Node.js 20+ and npm (only required if rebuilding the frontend; pre-built assets live in `frontend/dist/`)
- An OpenAI API key (`OPENAI_API_KEY`)

## Setup (Windows PowerShell)

1. **Create and activate the virtual environment, then install Python dependencies:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. **Build the frontend (optional if `frontend/dist` already exists):**

```powershell
cd frontend
npm install
npm run build
cd ..
```

3. **Configure environment variables:**

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set your `OPENAI_API_KEY`:

```env
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4.1-mini
```

## Single-Command Startup

Run the entire stack (`accounting_api.py` on port `8080` + FastAPI backend and built React UI on port `8000`):

```powershell
python run.py
```

(`run.py` automatically delegates to `.venv\Scripts\python.exe` if invoked from an unactivated shell.)

Then open **http://127.0.0.1:8000** in your browser. If you run the Vite dev server separately (`cd frontend && npm run dev` on `:5173`), keep `python run.py` running in another terminal so `/api/*` proxy requests reach port `8000`.

Click **Import 12 Samples** in the top bar (or upload individual PDF/JPG files) to run ingestion, AI extraction, deterministic validation, supplier matching, and duplicate detection.

> Note: `accounting_api.py` stores registered invoices in memory only. Restarting `run.py` resets the accounting API ledger unless it was already running separately.

## Running Automated Tests

**Backend (Pytest + Respx):**

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

**Frontend (Vitest + TypeScript build check):**

```powershell
cd frontend
npm test
npm run build
```

## Key Safety & Verification Guarantees

- **Human-in-the-loop gate**: Invoices cannot be registered in the accounting API without explicit human approval and zero unresolved blocking errors.
- **Deterministic financial math**: Subtotals, per-tax-code floored consumption tax (`T10` 10% / `T08` 8%), and totals are computed independently in Python matching `accounting_api.py` and cross-checked against printed invoice totals.
- **No fabricated data**: Missing fields (such as `unit` or unregistered suppliers) remain `null` and block approval until resolved by a human reviewer.
- **Immutable AI snapshot & audit trail**: Raw AI JSON and line snapshots are stored separately from human edits, with full `before`/`after` field diffs logged in `audit_events`.
- **Timeout-safe registration**: `POST /invoices` timeouts mark the invoice `registration_uncertain` and block blind retries until reconciled via `GET /invoices`.
