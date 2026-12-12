# Invoice Intake Automation

AI-powered Japanese invoice intake, deterministic financial verification, human review workbench, and accounting API integration built for Sample Trading Co., Ltd.

## Architecture

- **Backend**: Python 3.11+ (tested on 3.14), FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite (default; optional Neon Postgres + S3 storage via `.env`), HTTPX
- **AI & Document Processing**: OpenAI Responses API (`responses.parse` with Pydantic Structured Outputs), PyMuPDF (multi-page PDF text + rendering), Pillow (EXIF/image preprocessing), RapidFuzz (supplier matching)
- **Frontend**: React, TypeScript, Vite, Tailwind CSS, Lucide icons
- **Accounting System**: Provided `accounting_api.py` (unmodified, listening on `http://localhost:8080`)
- **Tests**: Pytest, Respx, Vitest

## Prerequisites

- Python 3.11+ (tested on Python 3.14)
- Node.js 20+ and npm (required to build `frontend/dist/` on a fresh Git clone)
- An OpenAI API key (`OPENAI_API_KEY`)

## Setup

1. **Create and activate the virtual environment, then install Python dependencies:**

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

*(macOS / Linux: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`)*

2. **Build the frontend (required on a fresh Git clone; skip if `frontend/dist/` already exists):**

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

By default, `.env.example` runs locally with zero-config SQLite (`data/invoice_intake.db`) and local disk storage. Optional Neon Postgres (`DATABASE_URL` / `DATABASE_URL_UNPOOLED`) and Neon Object Storage (`AWS_*`) variables remain commented out for optional cloud deployments.

## Single-Command Startup

Run the entire stack (`accounting_api.py` on port `8080` + FastAPI backend and built React UI on port `8000`):

```powershell
python run.py
```

(`run.py` automatically delegates to `.venv\Scripts\python.exe` if invoked from an unactivated shell.)

Then open **http://127.0.0.1:8000** in your browser. If you run the Vite dev server separately (`cd frontend && npm run dev` on `:5173`), keep `python run.py` running in another terminal so `/api/*` proxy requests reach port `8000`.

Click **Import 12 Samples** on the empty-state screen (or use **Upload Invoices** in the top bar for individual PDF/JPG files) to run ingestion, AI extraction, deterministic validation, supplier matching, and duplicate detection.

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

## Demo Screenshots

1. **Discount (`△ 30,000`) detection & registered invoice (`invoice_12.jpg` -> `ACC-0009`):**  
   ![invoice_12.jpg registered with negative discount warning](docs/screenshots/01_invoice_12_negative_discount_registered.png)

2. **Handwritten bank detail alteration gate & mixed 8%/10% tax (`invoice_08.jpg` -> `ACC-0002`):**  
   ![invoice_08.jpg handwriting and bank alteration verification](docs/screenshots/02_invoice_08_handwriting_bank_alteration.png)

3. **Cross-format duplicate blocking (`invoice_07.jpg` matching `invoice_01.pdf`):**  
   ![invoice_07.jpg blocked as duplicate](docs/screenshots/03_invoice_07_duplicate_blocked.png)

4. **Scanned PDF & +1 JPY rounding mismatch blocking (`invoice_09.pdf` rejected):**  
   ![invoice_09.pdf rejected for printed total mismatch](docs/screenshots/04_invoice_09_rounding_mismatch_rejected.png)

5. **Unregistered supplier blocking (`invoice_10.jpg` `PARTNER_UNMATCHED`):**  
   ![invoice_10.jpg blocked for unregistered supplier](docs/screenshots/05_invoice_10_unregistered_supplier_blocked.png)

6. **Live Accounting System Ledger (`GET /invoices` showing `ACC-0001`–`ACC-0009`):**  
   ![Accounting Ledger modal with 9 registered invoices](docs/screenshots/06_accounting_ledger_registered.png)
