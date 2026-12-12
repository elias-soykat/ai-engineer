# Full Application QA, Code Audit & Browser Testing Report

**Audit Date:** 2026-12-12  
**Target Environment:** Windows 11 (Python 3.14.10, Node.js / Vite / React 19, Chromium)  
**Primary Specification:** `TAKE_HOME.md`  
**Secondary Documentation Audited:** `SUBMISSION.md`, `README.md`, `.env.example`

---

## A. Overall Verdict

**PASS WITH ISSUES**

All mandatory requirements in `TAKE_HOME.md` (reading heterogeneous Japanese invoices into structured data, deterministic verification of AI output, accounting API registration adhering strictly to the unmodified contract, and single-command startup) are verified and working end-to-end across all 12 sample invoices, automated test suites, and real Chromium browser workflows.

During the audit, **9 genuine bugs** (including 1 Critical clean-start configuration bug in `.env.example` / `backend/config.py`, 3 High backend/validation/concurrency bugs, and 5 Medium/Low backend & UI issues) were discovered, fixed, and verified with new regression tests and live Chromium re-testing. A few **non-blocking Medium/Low items** remain (single-user unauthenticated backend API, synchronous upload processing, faint blue stamp recognition miss on `invoice_04.jpg`, and missing documentation of optional Neon Postgres/S3 env vars in `README.md`), none of which block take-home submission.

---

## B. Requirement Compliance Matrix

| Requirement from `TAKE_HOME.md` | Implementation | Test Performed | Evidence | Status |
|---|---|---|---|---|
| Read heterogeneous Japanese invoices (text PDF, multi-page PDF, scanned PDF, scanned JPG) into structured data | `backend/ingestion.py` (`ingest_bytes` via PyMuPDF + Pillow) + `backend/ai_extractor.py` (`OpenAIResponsesExtractor`, `gpt-4.1-mini`, `responses.parse` with `ExtractedInvoice`) | Live processing of all 12 sample invoices (`invoice_01.pdf`–`invoice_12.jpg`) + unit tests in `tests/test_validation_and_ingestion.py` & `tests/test_ai_extractor.py` | All 12 sample invoices extracted accurately (`$0.0325` total, 100% line/amount accuracy); multi-page `invoice_02.pdf` (26 lines) & scanned `invoice_09.pdf` verified | **PASS** |
| Verify what was read (financial math, dates, supplier master, duplicates, missing fields) | Deterministic Python checks in `backend/validator.py` (`calculate_totals`, `validate_invoice`), `backend/date_utils.py` (`parse_japanese_date`), `backend/supplier_matcher.py` (`match_supplier`), `backend/services.py` (`detect_duplicates`) | Unit tests (`test_validation_and_ingestion.py`, `test_date_and_matching.py`, `test_edge_cases_and_failures.py`) + live 12-invoice audit + browser edit/approval tests | Caught 1-JPY mismatch on `invoice_09.pdf`, unmatched supplier on `invoice_10.jpg`, duplicate `invoice_07.jpg`, Reiwa dates on `invoice_11.jpg`, discount on `invoice_12.jpg`, bank alteration on `invoice_08.jpg` | **PASS** |
| Integrate with unmodified `accounting_api.py` (`GET /partners`, `GET /tax-codes`, `POST /invoices`, `GET /invoices`, `DELETE /invoices`) | `backend/accounting_client.py` (`AccountingClient`) + `backend/services.py` (`register_invoice`, `reconcile_registration`) + `accounting_api.py` | Verified `accounting_api.py` matches `TAKE_HOME.md` section 8 byte-for-byte; live HTTP tests; Respx error/timeout tests; live UI registrations `ACC-0001`–`ACC-0009` | `accounting_api.py` exact match = `True`; all 9 valid non-duplicate sample invoices registered with HTTP 201 and verified via `Accounting Ledger` (`GET /invoices`) | **PASS** |
| Handle API constraints (`YYYY-MM-DD`, integer JPY, `T10`/`T08`, `partner_code`, non-empty `unit`, error codes 400/401/409/422, timeout safety) | `backend/validator.py`, `backend/services.py` (`build_accounting_payload`, `RegistrationAttemptRecord`, `reconcile_registration`) | Live API contract test (`401`, `400`, `409`, `422`), `test_accounting_client_errors.py`, `test_workflow_and_api.py`, `test_edge_cases_and_failures.py` | Blocked invalid/missing fields locally before `POST`; handled `422`/`409`/`ReadTimeout`; timeout transitions to `registration_uncertain` and blocks blind retry until `POST /reconcile` | **PASS** |
| Single command to start the application | `run.py` (auto-re-execs `.venv` Python, starts `accounting_api.py` on `:8080`, starts `uvicorn` serving FastAPI + `frontend/dist` on `:8000`) | Windows 11 clean-start test via global `python run.py` with clean SQLite DB + local disk storage + `.env.example` fix | `python run.py` reached healthy `/api/health` (`sqlite`, `accounting_api.reachable: true`), served `/`, uploaded & registered `invoice_01.pdf` (`ACC-0001`) | **PASS** |
| *(Optional)* Human review and correction UI | React/TypeScript workbench (`ReviewWorkbench.tsx`, `DocumentViewer.tsx`, `InvoiceListSidebar.tsx`, `AccountingLedgerModal.tsx`) | Real Chromium E2E testing across all 12 invoices, editing, saving, rejecting, approving, registering, filtering, and reload persistence | Split-pane viewer, editable header/lines, live totals, mandatory bank-verification checkbox, audit trail (`audit_events`), and raw AI snapshot verified | **PASS** |
| *(Optional)* Low-confidence / failure handling | `overall_confidence`, `line.confidence`, `uncertain_fields`, `extraction_error`, `failed` status, `reprocess_invoice` | Unit & integration tests for AI timeout, malformed output, corrupted files, empty files, oversized files, API offline | Missing fields stay `null` and block approval; corrupted/empty/oversized uploads return HTTP 400 cleanly; AI failures record `failed` status | **PASS** |
| *(Optional)* Production cost & limits analysis | `SUBMISSION.md` Section 7 + per-invoice token/cost tracking in `ai_extractor.py` & `models.py` | Cross-checked `SUBMISSION.md` estimates against observed live 12-invoice run | Observed live 12-invoice total = `$0.0325` (`$0.00271`/invoice avg vs `$0.0328` / `$0.00273` documented) | **PASS** |

---

## C. Invoice Testing Results (All 12 Sample Invoices)

Every sample invoice in `invoices/` was inspected directly (PDF text layer via PyMuPDF + rendered PNG / JPG images) and processed live through the running application (`gpt-4.1-mini` + deterministic Python validation + `accounting_api.py`).

| Invoice | Expected Result | Actual Result | Field Accuracy | Validation | Final Status |
|---|---|---|---|---|---|
| `invoice_01.pdf` | Text PDF, P-1001 (`株式会社山田製作所`), `YM-2026-0107`, 2026-01-07 / 2026-02-28, 3 lines, ¥334,400; register cleanly | Matched `P-1001` (`exact_reg_no`), extracted all 3 lines (incl. `式` lump-sum), ¥334,400; approved & registered as `ACC-0001` | 100% match to PDF text layer | 0 errors initially (`ready_for_approval`); `POTENTIAL_OR_NEWER_DUPLICATE` warning shown once `invoice_07.jpg` exists | **Registered (`ACC-0001`)** |
| `invoice_02.pdf` | 2-page text PDF, P-1004 (`大阪機械工業株式会社`), `OSK-26-0112`, 2026-01-12 / 2026-02-20, 26 lines, ¥1,560,988 | Matched `P-1004` (`exact_reg_no`), extracted all 26 lines across 2 pages, ¥1,560,988; registered as `ACC-0003` | 100% match across all 26 lines (`No.001`–`No.026`) | 0 errors, 0 warnings (`ready_for_approval`) | **Registered (`ACC-0003`)** |
| `invoice_03.pdf` | Text PDF with mixed 8%/10% tax, P-1003 (`東京フーズ株式会社`), `TF-2026-0115`, ¥115,340 + ¥10,017 (`T08: 6,067`, `T10: 3,950`) = ¥125,357 | Matched `P-1003` (`exact_reg_no`), mixed `T08`/`T10` lines exact, tax breakdown `T08: 6,067` + `T10: 3,950`, ¥125,357; registered as `ACC-0004` | 100% match to PDF text layer | 0 errors, 0 warnings (`ready_for_approval`) | **Registered (`ACC-0004`)** |
| `invoice_04.jpg` | Scanned JPG, P-1002 (`有限会社佐藤商店`), `SATO-260118`, `2026/01/18` → `2026-01-18`, `2026/03/31` → `2026-03-31`, ¥240,900; blue stamp `受領 1/20 経理` | Matched `P-1002` (`exact_reg_no`), dates & 2 lines exact, ¥240,900; registered as `ACC-0005`. *(Note: faint blue stamp `受領 1/20 経理` not flagged)* | 100% financial/header accuracy; faint stamp missed | 0 errors, 0 warnings (`ready_for_approval`) | **Registered (`ACC-0005`)** |
| `invoice_05.jpg` | Scanned JPG, P-1005 (`みらいITソリューションズ株式会社`), `MIT-2026-011`, 2026-01-20 / 2026-02-28, lump-sum `式` lines + 6 `時間`, ¥436,700 | Matched `P-1005` (`exact_reg_no`), `quantity=null`/`unit_price=null` on `式` lines, ¥436,700; registered as `ACC-0006` | 100% match to JPG | 0 errors, 0 warnings (`ready_for_approval`) | **Registered (`ACC-0006`)** |
| `invoice_06.jpg` | Scanned JPG with alias `ヤマダ製作所` (`T1010001000101`), P-1001, `YM-2026-0122`, 2026-01-22 / 2026-02-28, ¥102,300 | Matched `P-1001` (`exact_reg_no`), 2 lines exact, ¥102,300; registered as `ACC-0007` | 100% match to JPG | 0 errors, 0 warnings (`ready_for_approval`) | **Registered (`ACC-0007`)** |
| `invoice_07.jpg` | Scanned JPG duplicate of `invoice_01.pdf` (`P-1001`, `YM-2026-0107`, ¥334,400); **must be blocked as duplicate** | Matched `P-1001`, ¥334,400; blocked by `DUPLICATE_INVOICE_DETECTED` (`local: partner_and_invoice_number` vs `invoice_01.pdf`); Approve disabled | 100% match to JPG | 1 blocking error (`DUPLICATE_INVOICE_DETECTED`), `needs_review` | **Blocked (`needs_review`)** |
| `invoice_08.jpg` | Scanned JPG, P-1003, `TF-2026-0125`, mixed 8%/10% (`T08: 8,256`, `T10: 680`, total ¥118,936), **handwriting (`至急`) & bank alteration (`1234567` → `5 に変更`) requiring human verification** | Matched `P-1003`, `printed_tax_amount=8936`, `has_handwriting=True`, `has_bank_detail_alteration=True`, notes `['1234567 5 に変更']`; mandatory bank-verification checkbox blocked Approve until checked; edited note, verified, approved & registered `ACC-0002` | 100% financial/bank-alteration accuracy *(faint `至急` stamp not transcribed)* | 2 warnings (`BANK_DETAIL_ALTERATION`, `HANDWRITING_DETECTED`), `needs_review` → verified → `registered` | **Verified & Registered (`ACC-0002`)** |
| `invoice_09.pdf` | Scanned PDF (no text layer), P-1004, `OSK-26-0128`, printed total **¥147,497** vs computed **¥147,496**; **must detect mismatch & block** | `source_type=pdf_scanned`, matched `P-1004`, printed `147,497` vs computed `147,496`; blocked by `PRINTED_TOTAL_MISMATCH` (`+1 JPY`); rejected in UI | 100% match to scanned PDF | 1 blocking error (`PRINTED_TOTAL_MISMATCH`), `needs_review` → `rejected` | **Blocked & Rejected (`rejected`)** |
| `invoice_10.jpg` | Scanned JPG, unregistered supplier `新星ロジスティクス株式会社` (`T9090009000909`), `SSL-2026-0203`, ¥214,280; **must NOT auto-register** | Extracted `新星ロジスティクス株式会社`, `partner_code=None` (`no_match`, 36% top candidate); blocked by `PARTNER_UNMATCHED`; Approve disabled | 100% match to JPG | 1 blocking error (`PARTNER_UNMATCHED`), `needs_review` | **Blocked (`needs_review`)** |
| `invoice_11.jpg` | Scanned JPG with Wareki dates (`令和8年2月5日` → `2026-02-05`, `令和8年3月31日` → `2026-03-31`), P-1002, `SATO-260205`, ¥125,070 | Deterministic `parse_japanese_date` normalized both Reiwa dates accurately; matched `P-1002`; ¥125,070; registered as `ACC-0008` | 100% match to JPG | 0 errors, 0 warnings (`ready_for_approval`) | **Registered (`ACC-0008`)** |
| `invoice_12.jpg` | Scanned JPG with triangle discount (`値引き △ 30,000` → `-30000`), P-1005, `MIT-2026-014`, ¥540,000 + ¥54,000 = ¥594,000 | Extracted line 3 `amount=-30000`, `subtotal=540000`, `tax=54000`, `total=594000`; emitted `NEGATIVE_LINE_AMOUNT` warning; approved & registered as `ACC-0009` | 100% match to JPG | 1 warning (`NEGATIVE_LINE_AMOUNT`), `needs_review` → `registered` | **Verified & Registered (`ACC-0009`)** |

---

## D. Code Audit Findings & Fixes Applied

### Bugs Found and Fixed During Audit

1. **[Critical — Fixed] Clean-Start Crash from `.env.example` Placeholder Credentials (`.env.example`, `backend/config.py`)**
   - **Finding:** `README.md` instructs users to copy `.env.example` to `.env` and set only `OPENAI_API_KEY`. However, `.env.example` had uncommented Neon Postgres (`ep-example-pooler...`) and Neon S3 (`your-neon-s3-access-key-id`, `br-example-branch-id`) placeholder values, and `Settings.is_postgres` / `Settings.is_object_storage_configured` treated them as active credentials—causing `init_db()` to crash on startup.
   - **Fix:** Commented out optional Neon Postgres and S3 variables in `.env.example` (defaulting cleanly to local SQLite + disk) and guarded `is_object_storage_configured` against `your-` / `br-example` placeholders.

2. **[High — Fixed] Corrupted PDF/Image Uploads Returned HTTP 500 and Left Orphaned Files (`backend/ingestion.py`)**
   - **Finding:** `ingest_bytes` persisted raw bytes to storage before validating the file and did not catch `pymupdf.FileDataError` or `PIL.UnidentifiedImageError`, causing HTTP 500 crashes and orphaned files on corrupted uploads. There was also no upload size cap.
   - **Fix:** Validated and rendered PDFs/images in memory *before* writing to storage, converted parser/decoder errors into `ValueError` (HTTP 400), and added `Settings.max_upload_bytes` (25 MB).

3. **[High — Fixed] Clearing `issue_date` / `due_date` Passed Validation via `raw_value` Fallback (`backend/validator.py`)**
   - **Finding:** `_validate_date_field` used `iso_value or parse_japanese_date(raw_value)`. If a reviewer cleared `issue_date` in the editor while `issue_date_raw` existed, validation passed with 0 errors even though `invoice.issue_date` was `None`, causing `POST /invoices` to fail later with `422 VALIDATION_ERROR`.
   - **Fix:** Validated `iso_value` directly in `_validate_date_field` (since `_apply_extraction_to_invoice` already normalizes raw dates at extraction time).

4. **[High — Fixed] Concurrent `register_invoice` Race Condition (`backend/services.py`, `backend/main.py`)**
   - **Finding:** Two concurrent `POST /api/invoices/{id}/register` requests could both read `status == "approved"`, both send `POST /invoices` to `accounting_api.py`, and the second (`409 DUPLICATE_INVOICE`) would overwrite `invoice.status = "registration_failed"` on an already registered invoice. Also, `DELETE /api/invoices/{id}` allowed deleting `registration_uncertain` records before reconciliation.
   - **Fix:** Added atomic SQL `UPDATE invoices SET status = 'registering' WHERE id = :id AND status IN ('approved', 'registration_failed') AND accounting_id IS NULL` before calling `accounting_client.register_invoice`, added `"registering"` state handling in `StatusBadge.tsx` and `ReviewWorkbench.tsx`, and blocked `DELETE` for `("registered", "registration_uncertain", "registering")`.

5. **[High — Fixed] `ACCOUNTING_API_UNREACHABLE` Suppressed During Ingestion/Revalidation (`backend/services.py`)**
   - **Finding:** `import_and_process_invoice`, `reprocess_invoice`, and `update_invoice` passed `partners=partners` (which is `[]` when the Accounting API is offline) into `revalidate_invoice`, causing `revalidate_invoice` to assume `accounting_reachable = True` and omit the `ACCOUNTING_API_UNREACHABLE` warning.
   - **Fix:** Added explicit `accounting_reachable: bool | None = None` parameter to `revalidate_invoice` and propagated the boolean from `_load_partners_safe`.

6. **[Medium — Fixed] Bank Alteration Verification Gate & Unused `acknowledge_warnings` (`backend/services.py`, `backend/main.py`, `frontend/src/components/ReviewWorkbench.tsx`, `frontend/src/api.ts`)**
   - **Finding:** `ApprovalRequest.acknowledge_warnings` was ignored by `approve_invoice`, and `invoice_08.jpg` could be approved in one click without confirming bank-detail verification.
   - **Fix:** Wired `acknowledge_warnings` into `approve_invoice` and added a mandatory bank-verification checkbox in `ReviewWorkbench.tsx` whenever `has_bank_detail_alteration` or `BANK_DETAIL_ALTERATION` is present.

7. **[Medium — Fixed] Rejecting/Deleting a Duplicate Did Not Revalidate Sibling Invoices (`backend/services.py`, `backend/main.py`)**
   - **Finding:** Rejecting or deleting an earlier invoice left the sibling copy stuck with stale `DUPLICATE_INVOICE_DETECTED` errors, and `reject_invoice` needed `db.flush()` before querying remaining non-rejected siblings.
   - **Fix:** Added `revalidate_matching_siblings` (with `db.flush()`) in `reject_invoice` and `api_delete_invoice`, plus NFKC normalization (`_normalize_invoice_number`) in `detect_duplicates`.

8. **[Medium — Fixed] Saving Any Edit Overwrote `supplier_match_status` to `manual_selected` (`backend/services.py`)**
   - **Finding:** Observed during Chromium testing on `invoice_08.jpg`: editing `Reviewer Note` without changing the supplier dropdown sent `partner_code` in `PATCH`, causing `update_invoice` to overwrite `exact_reg_no` with `manual_selected`. Also, invalid `partner_code` values left the previous `partner_name` stale.
   - **Fix:** Restricted `supplier_match_status` updates to `if "partner_code" in diffs:`, and cleared stale `partner_name` on unknown codes.

9. **[Low — Fixed] UI Clipping, Empty-State Flash, Missing `Rejected` Filter & Storage Path Check (`frontend/src/...`, `backend/storage.py`)**
   - **Fixes:** Widened the Line Items `Tax` column (`w-28 min-w-[104px]`) so `"T10 (10%)"` is not clipped; added `initialLoading` state in `App.tsx` to eliminate the brief `"No invoices imported yet"` flash on reload; added `Rejected` filter tab in `InvoiceListSidebar.tsx`; added `aria-label="Close modal"` in `AccountingLedgerModal.tsx`; added `target.is_relative_to(base_resolved)` check in `LocalDiskStorage.put_bytes`.

---

## E. Browser Testing Results (Real Chromium)

Tested end-to-end against live `http://127.0.0.1:8000` (FastAPI + built React SPA + Neon Postgres/S3 + OpenAI `gpt-4.1-mini` + `accounting_api.py`), plus a post-fix verification pass after rebuilding `frontend/dist`.

| Check | Workflow Tested | Outcome |
|---|---|---|
| 1–2 | App open & empty dashboard | **PASS** — HTTP 200 on all assets & API calls, 0 console errors, accurate status badges & counters (`Queue: 0`) |
| 3–5 | Invoice upload, PDF/JPG acceptance, invalid `.txt` rejection | **PASS** — `Import 12 Samples` processed all 12 files; dispatching `.txt` returned HTTP 400 and displayed error banner without mutating queue |
| 6 | Processing/loading states | **PASS** — Spinner & disabled action buttons shown while processing; post-fix reload shows `"Loading invoices..."` with no empty-state flash |
| 7–10 | Extraction display, missing/uncertain fields, warnings, human review gates | **PASS** — Multi-page pagination (`1 / 2` → `2 / 2`), `Text Layer`, and Zoom tested on `invoice_02.pdf`; `invoice_07.jpg`, `invoice_09.pdf`, `invoice_10.jpg` blocked; `invoice_08.jpg` required mandatory bank verification checkbox |
| 11–12 | Editing extracted fields & saving changes | **PASS** — Dirty banner shown on edit; `Save Edits` persisted `PATCH` (`200`), re-ran validation, preserved `Exact Reg No. (100%)`, and logged `human_edited` diff |
| 13–16 | Approval, registration, rejection, duplicate blocking | **PASS** — 9 valid invoices registered (`ACC-0001`–`ACC-0009`); `invoice_09.pdf` rejected cleanly; `invoice_07.jpg` blocked; `invoice_10.jpg` blocked |
| 17–20 | Audit trail, accounting tab, ledger modal, search/filters, reload persistence | **PASS** — `Audit Trail`, `Accounting API` payload/response, `Accounting Ledger` modal, search (`OSK-26-0112`), all 6 filter tabs (incl. `Rejected`), and hard-reload persistence verified with 0 console errors and 0 unexpected failed network requests |

Browser session recordings were captured in the conversation artifacts (`recording.mp4`, `recording_2.mp4`, `recording_3.mp4`).

---

## F. API Integration Results (`accounting_api.py`)

Verified `accounting_api.py` matches `TAKE_HOME.md` Section 8 exactly (`exact_match: True`).

| Endpoint / Scenario | Test Method | Observed Result |
|---|---|---|
| `GET /health` | Live HTTP + `AccountingClient.health()` | `200 OK`, returns `{"status": "ok", "registered_invoices": ...}` |
| `GET /partners` | Live HTTP + Respx | `200 OK`, returns 5 partners (`P-1001`–`P-1005`); `401 UNAUTHORIZED` when `X-API-Key` missing |
| `GET /tax-codes` | Live HTTP + Respx | `200 OK`, returns `T10` (`0.1`) and `T08` (`0.08`) |
| `POST /invoices` (valid) | Live HTTP + 9 UI registrations | `201 Created`, assigns `ACC-0001`–`ACC-0009`; integer JPY, `YYYY-MM-DD`, `T10`/`T08`, `partner_code` verified |
| `POST /invoices` (`409 DUPLICATE_INVOICE`) | Live HTTP + Respx | `409 Conflict` returned and mapped cleanly to `AccountingAPIError` / `registration_failed` |
| `POST /invoices` (`422 AMOUNT_MISMATCH`) | Live HTTP + Respx + workflow test | `422 Unprocessable Entity` returned and recorded in `registration_attempts` |
| `POST /invoices` (`400 PARTNER_NOT_FOUND` / `UNKNOWN_TAX_CODE` / `DUE_DATE_BEFORE_ISSUE_DATE`) | Live HTTP + `test_accounting_client_errors.py` | All mapped cleanly to `AccountingAPIError` with status code & envelope preserved |
| `GET /invoices` & `DELETE /invoices` | Live HTTP | `200 OK`; `Accounting Ledger` modal reflects live records; `reconcile_registration` queries `GET /invoices` |
| Timeout & Reconciliation | Respx `ReadTimeout` (`test_workflow_and_api.py`, `test_edge_cases_and_failures.py`) | Marks invoice `registration_uncertain`, blocks blind `POST` retry (`409`), reconciles via `GET /invoices` (both found → `registered`, and not found → `approved`) |

---

## G. Automated Test Results

All automated checks were executed after the final code edit:

1. **Backend Test Suite (`.\.venv\Scripts\python.exe -m pytest -v`):**
   - **Result:** **50 passed, 0 failed** in `8.54s`
   - Covers: `test_accounting_client_errors.py` (7), `test_ai_extractor.py` (3), `test_date_and_matching.py` (8), `test_edge_cases_and_failures.py` (13), `test_storage_and_db.py` (4), `test_validation_and_ingestion.py` (9), `test_workflow_and_api.py` (6).
2. **Frontend Unit Tests (`cd frontend; npm test` / `vitest run`):**
   - **Result:** **2 passed, 0 failed** in `1.10s` (`src/utils/calculations.test.ts` — mixed 8%/10% tax floor rounding and negative discount lines).
3. **Frontend Type Check & Production Build (`cd frontend; npm run build` / `tsc -b && vite build`):**
   - **Result:** **PASS** (`exit code 0`, built in `5.45s` → `frontend/dist/index.html`, `dist/assets/index-BR2hDx-R.css`, `dist/assets/index-DmLjuluY.js`).
4. **Windows 11 Clean-Start Verification (`python run.py` with clean SQLite DB + temp disk storage):**
   - **Result:** **PASS** — `run.py` auto-delegated to `.venv\Scripts\python.exe`, started `accounting_api.py` (`:8080`) + FastAPI (`:8000`), returned `200` on `/api/health` (`sqlite`, `object_storage.enabled: false`) and `/`, uploaded `invoice_01.pdf` (`201`, `ready_for_approval`), and registered `ACC-0001` (`200`, `registered`).
5. **Linting / Python Type Checking:**
   - **NOT VERIFIED / Not Configured** — no `ruff`, `flake8`, or `mypy` configuration or tool is installed in `.venv` or `frontend/package.json` (TypeScript checking via `tsc -b` passed).

---

## H. Remaining Issues

| Severity | Issue | Impact | Blocks Submission? |
|---|---|---|---|
| **Critical** | *None remaining* | — | No |
| **High** | *None remaining* | — | No |
| **Medium** | **No authentication / RBAC on FastAPI backend** (`actor` is a client-supplied string) | Any local caller can call `/approve`, `/register`, or `/reject` and spoof `actor`. Intentionally scoped out in `SUBMISSION.md` for a single-user local demo, but required before multi-user deployment. | **No** (explicitly scoped out for 12h assignment) |
| **Medium** | **Synchronous AI extraction inside HTTP upload/import requests** | Uploading large batches (e.g., 50+ invoices) holds HTTP connections open and can hit browser timeouts or OpenAI 429 rate limits. Documented in `SUBMISSION.md` Section 7–8. | **No** |
| **Medium** | **Faint blue rubber stamps missed by `gpt-4.1-mini` (`invoice_04.jpg` `受領 1/20 経理`, `invoice_08.jpg` `至急`)** | `invoice_08.jpg` was still flagged via its red handwritten bank change (`1234567 5 に変更`), while `invoice_04.jpg` did not warn about its blue receipt stamp. Documented in `SUBMISSION.md` Section 7. | **No** |
| **Medium** | **`README.md` does not document optional Neon Postgres / S3 env vars** | `backend/config.py` and `.env.example` support Neon Postgres & Neon Object Storage (and `SUBMISSION.md` still describes SQLite-only). `.env.example` now defaults cleanly to SQLite, but `README.md` should briefly document optional Neon vars if kept in the repo. | **No** |
| **Low** | **Minor HTML form accessibility warnings in Chromium DevTools** | Some `<input>`/`<select>` elements in `ReviewWorkbench.tsx` lack `id`/`name` or `htmlFor` bindings. | **No** |
| **Low** | **`SUBMISSION.md` test count is slightly stale** | States "31 Pytest/Respx backend tests" whereas the suite now has 50 backend tests. | **No** |

---

## I. Final Submission Readiness

1. **Does the actual implementation satisfy every mandatory requirement in `TAKE_HOME.md`?**  
   **Yes.** Structured extraction across all 4 input formats, deterministic verification (totals, mixed 8%/10% floored tax, Reiwa/Western dates, supplier matching, duplicate detection), unmodified accounting API registration with full error & timeout reconciliation, and single-command startup (`python run.py`) are all verified working.
2. **Can a reviewer run the application using the documented instructions?**  
   **Yes** (post-fix). After commenting out the placeholder Neon Postgres/S3 values in `.env.example`, following `README.md` (`Copy-Item .env.example .env`, set `OPENAI_API_KEY`, run `python run.py`) starts cleanly on Windows 11 with zero external DB setup.
3. **Can all 12 invoices be processed with the expected outcomes?**  
   **Yes.** All 12 sample invoices extracted with 100% line-item, date, and financial accuracy, and produced the exact expected outcomes (`01`–`06`, `11`, `12` registered; `07` blocked as duplicate; `08` flagged for handwriting & bank alteration and gated behind manual bank verification; `09` blocked on +1 JPY mismatch; `10` blocked as unregistered supplier).
4. **Are financial calculations and API registrations correct?**  
   **Yes.** `backend/validator.py` and `frontend/src/utils/calculations.ts` mirror `accounting_api.py`'s per-tax-code `math.floor(subtotal * rate)` calculation, and all 9 registered invoices (`ACC-0001`–`ACC-0009`) matched `GET /invoices` exactly.
5. **Does the real browser workflow work end to end?**  
   **Yes.** Verified in Chromium from empty state → import → multi-page & text-layer inspection → edit/save → bank verification → approve/reject/register → accounting ledger modal → search/filter → hard-reload persistence with 0 console errors.
6. **Are human-review and approval safeguards working?**  
   **Yes.** Direct `/register` without approval returns `422`, invoices with any `error` issue cannot be approved, human edits invalidate prior approvals, `invoice_08.jpg` bank alterations require explicit verification confirmation, and concurrent `register` calls are prevented atomically.
7. **Is the project ready to submit?**  
   **Yes.** *(Optional minor polish before packaging: update the test count in `SUBMISSION.md` from 31 to 50 and mention optional Neon Postgres/S3 support in `README.md`.)*
