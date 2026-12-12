# Submission

- Name: Elias Soykat
- Submission date (YYYY-MM-DD): 2026-12-12
- Hours actually spent: 10
- Repository / how to run it: `https://github.com/elias-soykat/ai-engineer` — `python run.py` (see `README.md` for setup)

## 1. Understanding the request

The CEO of Sample Trading Co., Ltd. asked to replace manual invoice data entry by accounting staff with an AI-assisted workflow, motivated by two pain points: month-end overtime and a near-miss duplicate payment caused by a typo.

What I set out to build is not "AI auto-posts invoices into accounting," because silent AI mistakes in accounting cause duplicate payments, tax miscalculations, and unapproved bank-detail changes. Instead, I built an **AI-assisted, deterministically verified, human-gated invoice intake workbench**:

- AI reads heterogeneous Japanese PDFs (multi-page, non-embedded CID fonts, scanned PDFs) and copier-scanned JPGs, including handwriting and stamps.
- Deterministic Python logic normalizes Japanese dates (including Wareki such as `令和8年2月5日`), matches suppliers against `GET /partners`, independently recalculates subtotals, per-tax-code floored consumption taxes, and totals, detects local and remote duplicates, and flags missing fields or handwritten bank changes.
- Accounting staff review the original document side-by-side with extracted data, correct or confirm issues with full audit diffs, and explicitly click **Approve** or **Approve & Register** before any `POST /invoices` call is made.

## 2. What you would have asked the client

| What you wanted to ask | The assumption you made | Why |
|---|---|---|
| When a supplier invoice prints a 1-yen rounding difference vs. per-tax-code floor calculation (`invoice_09.pdf`: ¥147,497 printed vs. ¥147,496 computed), should staff request a corrected invoice or adjust the billed tax/total? | Flag as a blocking `PRINTED_TOTAL_MISMATCH` error requiring human review; never silently alter printed values or submit mismatched totals. | `accounting_api.py` rejects `422 AMOUNT_MISMATCH` if totals deviate from `math.floor(subtotal * rate)` per tax code, and silently changing a supplier's billed amount violates accounting controls. |
| When an invoice arrives from an unregistered supplier (`invoice_10.jpg`: 新星ロジスティクス株式会社), can staff create a new partner or should it be held? | Treat as `PARTNER_UNMATCHED` (blocking error) and hold/reject until IT/accounting adds the supplier to the master. | `accounting_api.py` exposes `GET /partners` as read-only and returns `400 PARTNER_NOT_FOUND` for unknown codes. |
| How should handwritten bank transfer edits (`invoice_08.jpg`: `お振込先` crossed out and changed by hand) be handled, given `POST /invoices` has no bank account field? | Detect and surface `BANK_DETAIL_ALTERATION` as a prominent manual-verification warning even though the API payload omits bank info. | Handwritten account changes are a high-severity fraud/mispayment risk during payment execution outside the API. |
| Should `invoice_01.pdf` and `invoice_07.jpg` (same `YM-2026-0107`, different file formats) be blocked as duplicates? | Block cross-format duplicates by `(partner_code, invoice_number)` locally and against `GET /invoices`, in addition to SHA-256 file deduplication. | Suppliers frequently email a PDF and also mail/scan a paper copy; preventing double payment is a core client goal. |
| Are single-person approvals sufficient for all invoice amounts? | Require one explicit human approval per invoice with `reviewed_by` and timestamp recorded in the audit trail. | Matches a small trading company's month-end workflow while remaining extensible to multi-tier thresholds. |

## 3. Scoping decisions

**What you built**

- **Full-stack review workbench** (FastAPI + SQLite/Postgres + React/TypeScript/Tailwind): split-pane UI with multi-page document viewer, editable header/line items, live deterministic recalculation, supplier matcher selector, duplicate alerts, accounting payload/response inspector, and immutable audit trail.
- **Ingestion pipeline** (`backend/ingestion.py`): PyMuPDF multi-page text extraction + 200 DPI PNG rendering + Pillow EXIF orientation/resizing so both text-layer PDFs (including non-embedded Japanese CID fonts) and scanned PDFs/JPGs are handled uniformly.
- **OpenAI Responses API extractor** (`backend/ai_extractor.py`): `responses.parse` with strict Pydantic Structured Outputs (`ExtractedInvoice`), zero-fabrication prompt rules, token/cost tracking, and graceful error/refusal handling.
- **Deterministic verification & matching** (`backend/date_utils.py`, `backend/supplier_matcher.py`, `backend/validator.py`): Wareki/Western date parser, RapidFuzz + registration-number supplier matcher, `accounting_api.py`-exact floored tax recalculation, and local+remote duplicate checks.
- **Timeout-safe accounting integration** (`backend/accounting_client.py`, `backend/services.py`): `registration_attempts` tracking with `GET /invoices` reconciliation on timeout instead of blind `POST` retries.
- **Automated tests**: 50 Pytest/Respx backend tests + 2 Vitest frontend calculation tests.

**What you left out, and why**

- **Multi-user authentication & RBAC**: Single `actor` identifier (`accounting-staff`) instead of OAuth/SSO, to focus 8 hours on extraction accuracy, verification, and integration safety.
- **Background job queue (Celery/Redis)**: Synchronous per-file processing keeps local Windows deployment to a single `python run.py` command without external brokers.
- **Automatic vendor master creation / payment batch export**: Out of scope of the existing read-only partner master and `POST /invoices` API.

## 4. Design and technology choices

**End-to-end flow**

1. **Upload / Batch Import** -> Original file saved untouched, SHA-256 computed, pages rendered to PNG via PyMuPDF/Pillow, embedded text extracted if present.
2. **AI Extraction** -> OpenAI Responses API (`gpt-4.1-mini` default, `temperature=0.0`) receives all rendered page images + `<pdf_text_layer>` (when present) and outputs `ExtractedInvoice` via Pydantic Structured Outputs.
3. **Deterministic Normalization & Matching** -> Python parses Japanese/Wareki dates (`令和8年2月5日` -> `2026-02-05`), matches supplier against `GET /partners` via `registration_no`, exact name/alias, and RapidFuzz (refusing to auto-assign uncertain matches), and computes subtotal/tax/total per tax code (`math.floor`).
4. **Human Review & Audit** -> `ai_raw_json` and line `ai_snapshot_json` remain immutable; human edits update working columns and append field-level `before`/`after` diffs to `audit_events`.
5. **Approval & Registration** -> Human approval is blocked while any `error`-severity validation issue exists. Approved invoices post to `POST /invoices`; timeouts enter `registration_uncertain` and reconcile via `GET /invoices`.

**Key trade-offs & alternatives rejected**

- **OpenAI Responses API (`gpt-4.1-mini`) with vision + PDF text layer vs. standalone OCR (Tesseract/PaddleOCR) + text LLM**: Japanese invoices vary wildly in table layout, stamps (`受領`, `至急`), triangle negative notation (`△ 30,000`), and handwritten edits (`invoice_08.jpg`). Passing both high-detail page images and PyMuPDF's text layer solves both scanned documents and ReportLab PDFs whose non-embedded `/HeiseiKakuGo-W5` CID fonts render blank in rasterizers, with zero local OCR binary dependencies on Windows.
- **SQLite + SQLAlchemy 2.0 vs. PostgreSQL**: Zero-install local SQLite persistence (`data/invoice_intake.db`) + local file storage by default so `python run.py` works out of the box, with optional environment-driven Neon Postgres + S3 object storage support (`DATABASE_URL`, `AWS_*`) for cloud deployments, while keeping relational separation between `invoices`, `invoice_lines`, `audit_events`, and `registration_attempts`.
- **RapidFuzz + deterministic rules vs. LLM-only supplier matching**: Prevents LLM hallucination of `partner_code`s and enforces explicit confidence thresholds (`fuzzy_uncertain` and `no_match` never auto-select a partner).

## 5. How you used AI, and how you checked it

**What you delegated to AI**

- Reading raw Japanese text, line items, units, tax rate labels, registration numbers (`T...`), raw date strings, bank details, and handwritten annotations/stamps from multi-page PDFs and copier scans into a strict Pydantic schema (`ExtractedInvoice`).

**How you verified the output**

- **Never trusted AI arithmetic**: `calculate_totals()` recomputes `subtotal`, per-tax-code `math.floor(subtotal * rate)`, and `total_amount` from line amounts and cross-checks them against `printed_subtotal`, `printed_tax_amount`, `printed_total_amount`, and `quantity * unit_price`.
- **Never trusted AI date conversion alone**: `parse_japanese_date()` deterministically parses `issue_date_raw` (including Wareki `令和`/`平成` and full-width numerals) and validates calendar existence.
- **Never trusted AI supplier matching**: `match_supplier()` matches against live `GET /partners` data using `registration_no` and RapidFuzz, blocking uncertain or unregistered matches (`invoice_10.jpg`).
- **Never allowed fabricated fields**: Missing `unit` or `tax_code` stays `null` and triggers blocking validation errors rather than defaulting to `個` or `T10`.

**A case where the AI got it wrong**

1. **Mental arithmetic on split tax rows (`invoice_08.jpg`)**: `invoice_08.jpg` prints two separate tax rows (`消費税 10%: 680` and `消費税 8%: 8,256`) with no combined tax total. When the schema asked for a single `printed_tax_amount`, `gpt-4.1-mini` mis-added `680 + 8,256` as `9,480` on the first run and `9,436` on the second run. Our deterministic Python validator caught both via `PRINTED_TAX_MISMATCH` (`8,936` expected). We fixed the root cause in the schema by replacing LLM mental math with `printed_tax_amounts: list[int]` so the AI outputs `[680, 8256]` verbatim and Python sums them (`8,936`), which passed cleanly on reprocess.
2. **Non-embedded CID fonts (`invoice_01.pdf`–`03.pdf`)**: Visual-only PDF rendering omits Japanese glyphs for ReportLab's non-embedded `/HeiseiKakuGo-W5` font; pairing PyMuPDF's `<pdf_text_layer>` with rendered PNGs resolved all 3 PDFs cleanly.

## 6. Integrating with the accounting system

- **Strict format & schema enforcement**: Converts dates to `YYYY-MM-DD`, amounts to JPY integers, tax rates to `T10`/`T08`, and validates non-empty `unit` before calling `POST /invoices`.
- **Error mapping & duplicate prevention**: Checks local SQLite and `GET /invoices` before registration, and records `400`/`401`/`409`/`422` error envelopes in `registration_attempts`.
- **Timeout safety**: `AccountingTimeoutError` transitions the invoice to `registration_uncertain` and blocks blind `POST` retries until the reviewer runs **Reconcile** (`GET /invoices` lookup).

All 12 sample invoices were processed live via `gpt-4.1-mini` (`responses.parse`) and verified against `accounting_api.py`:

| Invoice | Result | How you handled it |
|---|---|---|
| `invoice_01.pdf` | Registered (`YM-2026-0107`, `P-1001`, ¥334,400) | Extracted non-embedded CID text layer via PyMuPDF + image; matched `T1010001000101` (`9.29s`, `$0.00260`). |
| `invoice_02.pdf` | Registered (`OSK-26-0112`, `P-1004`, ¥1,560,988) | Ingested both pages and extracted all 26 lines accurately (`19.88s`, `$0.00552`). |
| `invoice_03.pdf` | Registered (`TF-2026-0115`, `P-1003`, ¥125,357) | Mixed `T08` (¥75,840 -> ¥6,067) + `T10` (¥39,500 -> ¥3,950) floored per code (`6.78s`, `$0.00268`). |
| `invoice_04.jpg` | Registered (`SATO-260118`, `P-1002`, ¥240,900) | Normalized `2026/01/18` and `¥` amounts (`7.88s`, `$0.00241`). |
| `invoice_05.jpg` | Registered (`MIT-2026-011`, `P-1005`, ¥436,700) | Accepted lump-sum `式` lines with `quantity=null`, `unit_price=null` (`9.94s`, `$0.00250`). |
| `invoice_06.jpg` | Registered (`YM-2026-0122`, `P-1001`, ¥102,300) | Matched alias `ヤマダ製作所` + `T1010001000101` to `P-1001` (`7.25s`, `$0.00241`). |
| `invoice_07.jpg` | **Blocked** (`YM-2026-0107`, `P-1001`, ¥334,400) | Cross-format duplicate of `invoice_01.pdf` blocked (`HTTP 422`, `DUPLICATE_INVOICE_DETECTED`, `6.23s`, `$0.00222`). |
| `invoice_08.jpg` | Needs Review -> Registered (`TF-2026-0125`, `P-1003`, ¥118,936) | Mixed 8%/10% tax; flagged `BANK_DETAIL_ALTERATION` & `HANDWRITING_DETECTED` (`1234567 5 に変更`) requiring manual bank verification (`7.11s`, `$0.00247`). |
| `invoice_09.pdf` | **Blocked -> Rejected** (`OSK-26-0128`, `P-1004`, ¥147,497 vs ¥147,496) | Scanned PDF rendered to PNG; `PRINTED_TOTAL_MISMATCH` (+1 JPY) blocked approval/registration (`HTTP 422`) and was rejected by reviewer (`6.40s`, `$0.00240`). |
| `invoice_10.jpg` | **Blocked** (`SSL-2026-0203`, Unregistered, ¥214,280) | `新星ロジスティクス株式会社` (`T9090009000909`) not in `GET /partners`; `PARTNER_UNMATCHED` blocked approval/registration (`HTTP 422`, `10.80s`, `$0.00242`). |
| `invoice_11.jpg` | Registered (`SATO-260205`, `P-1002`, ¥125,070) | Deterministic Wareki conversion: `令和8年2月5日` -> `2026-02-05`, `令和8年3月31日` -> `2026-03-31` (`7.32s`, `$0.00242`). |
| `invoice_12.jpg` | Registered (`MIT-2026-014`, `P-1005`, ¥594,000) | Parsed `△ 30,000` discount as `-30000` with `NEGATIVE_LINE_AMOUNT` warning (`7.79s`, `$0.00249`). |

## 7. Cost, limits, and risk in production

- **Cost per invoice**: Observed across the 12 sample invoices using `gpt-4.1-mini` (`$0.40`/1M input tokens, `$1.60`/1M output tokens): **`$0.0325` total (`$0.032537`) / `$0.00271` average per invoice** (ranging from `$0.00222` for a 1-page scan to `$0.00552` for the 2-page 26-line `invoice_02.pdf`).
- **Monthly cost at 1,000 invoices per month**: **`~$2.71 / month`** in OpenAI API spend (assuming a similar mix of 1–2 page invoices).
- **Processing time per invoice**: Observed **`8.89s` average** across the 12 invoices (`6.23s`–`10.80s` for 1-page invoices, `19.88s` for 2-page 26-line `invoice_02.pdf`). Local accounting API validation/reconciliation against `accounting_api.py` runs in milliseconds once configured to use `127.0.0.1` (avoiding Windows IPv6 `localhost` fallback delays). Note: faint blue office stamps (`受領 1/20 経理` on `invoice_04.jpg`, `至急` on `invoice_08.jpg`) were not consistently flagged as handwriting, so human visual review remains essential.
- **Where this breaks first**:
  1. **Synchronous HTTP uploads** at month-end spikes (50+ invoices uploaded simultaneously) will hit browser/request timeouts and OpenAI rate limits (`429`).
  2. **SQLite single-writer lock** under concurrent multi-worker deployments.
  3. **Accounting API partner/ledger drift** if partners are added/renamed outside sync windows or if `GET /invoices` grows large without pagination/filtering.
- **How you would find out if something was registered incorrectly**:
  1. Reconcile local `invoices` (where `status == "registered"`) nightly against `GET /invoices` on the accounting system (`accounting_id`, `partner_code`, `invoice_number`, `total_amount`).
  2. Monitor `audit_events` for high rates of `human_edited` overrides per supplier (indicating prompt/layout drift) and track `registration_uncertain` / `registration_failed` alerts.
  3. Require secondary review on invoices with `BANK_DETAIL_ALTERATION`, `NEGATIVE_LINE_AMOUNT`, or `PRINTED_TOTAL_MISMATCH` overrides.

## 8. What you would do with another 8 hours

1. **Async background worker queue + SSE/WebSocket progress**: Move AI extraction out of the HTTP upload request into a persistent job queue with rate-limit backoff and live per-document progress updates for month-end batches.
2. **Automated golden-set evaluation & prompt regression harness**: Run nightly/CI accuracy scoring across labeled Japanese invoices (field-level precision/recall on dates, line items, tax codes, and handwritten warnings) before changing models or prompts.
3. **Hardened auth, RBAC & bank-account master cross-check**: Add reviewer login/roles, approval thresholds (e.g., dual sign-off above ¥1,000,000), and bank-account verification against a vendor master table to catch payment redirection fraud like `invoice_08.jpg`.
