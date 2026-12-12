"""FastAPI application for AI-powered Japanese invoice intake and accounting registration."""

from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.accounting_client import AccountingClient, AccountingError
from backend.ai_extractor import InvoiceExtractor, OpenAIResponsesExtractor
from backend.config import BASE_DIR, Settings, get_settings
from backend.db import get_db, init_db
from backend.models import InvoiceRecord
from backend.storage import StorageBackend, get_storage
from backend.schemas import (
    ApprovalRequest,
    InvoiceDetailDTO,
    InvoiceSummaryDTO,
    InvoiceUpdateRequest,
    PartnerInfo,
    RejectRequest,
    TaxCodeInfo,
)
from backend.services import (
    BusinessRuleError,
    approve_invoice,
    get_invoice_or_404,
    import_and_process_invoice,
    reconcile_registration,
    register_invoice,
    reject_invoice,
    reprocess_invoice,
    revalidate_invoice,
    revalidate_matching_siblings,
    to_detail_dto,
    to_summary_dto,
    update_invoice,
)


def get_accounting_client(settings: Annotated[Settings, Depends(get_settings)]) -> AccountingClient:
    return AccountingClient(settings)


def get_extractor(settings: Annotated[Settings, Depends(get_settings)]) -> InvoiceExtractor:
    return OpenAIResponsesExtractor(settings)


def get_storage_backend(settings: Annotated[Settings, Depends(get_settings)]) -> StorageBackend:
    return get_storage(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    init_db()
    yield


app = FastAPI(
    title="Invoice Intake Automation API",
    version="1.0.0",
    description="AI-powered Japanese invoice extraction, deterministic verification, and accounting integration.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(BusinessRuleError)
async def business_rule_exception_handler(_request, exc: BusinessRuleError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "details": exc.details},
    )


@app.get("/api/health")
def api_health(
    settings: Annotated[Settings, Depends(get_settings)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    accounting_status = {"reachable": False, "registered_invoices": None, "error": None}
    try:
        health_data = accounting_client.health()
        accounting_status = {
            "reachable": True,
            "registered_invoices": health_data.get("registered_invoices"),
            "error": None,
        }
    except AccountingError as exc:
        accounting_status["error"] = str(exc)

    openai_configured = bool(
        settings.openai_api_key and not settings.openai_api_key.startswith("your-")
    )
    return {
        "status": "ok",
        "openai_configured": openai_configured,
        "openai_model": settings.openai_model,
        "database_backend": "neon-postgres" if settings.is_postgres else "sqlite",
        "neon_branch": settings.neon_branch or None,
        "object_storage": {
            "enabled": settings.is_object_storage_configured,
            "bucket": settings.neon_storage_bucket if settings.is_object_storage_configured else None,
            "region": settings.aws_region if settings.is_object_storage_configured else None,
        },
        "accounting_api": accounting_status,
    }


@app.get("/api/partners", response_model=list[PartnerInfo])
def api_list_partners(
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    try:
        return accounting_client.list_partners()
    except AccountingError as exc:
        raise HTTPException(status_code=502, detail=f"Accounting API error: {exc}") from exc


@app.get("/api/tax-codes", response_model=list[TaxCodeInfo])
def api_list_tax_codes(
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    try:
        return accounting_client.list_tax_codes()
    except AccountingError as exc:
        raise HTTPException(status_code=502, detail=f"Accounting API error: {exc}") from exc


@app.get("/api/accounting/invoices")
def api_list_accounting_invoices(
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    try:
        return {"invoices": accounting_client.list_registered_invoices()}
    except AccountingError as exc:
        raise HTTPException(status_code=502, detail=f"Accounting API error: {exc}") from exc


@app.get("/api/invoices", response_model=list[InvoiceSummaryDTO])
def api_list_invoices(
    db: Annotated[Session, Depends(get_db)],
    status: str | None = Query(default=None),
):
    stmt = (
        select(InvoiceRecord)
        .options(selectinload(InvoiceRecord.lines))
        .order_by(InvoiceRecord.created_at.desc())
    )
    if status:
        stmt = stmt.where(InvoiceRecord.status == status)
    records = db.scalars(stmt).all()
    return [to_summary_dto(r) for r in records]


@app.post("/api/invoices/upload", response_model=list[InvoiceDetailDTO], status_code=201)
async def api_upload_invoices(
    files: Annotated[list[UploadFile], File(...)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    extractor: Annotated[InvoiceExtractor, Depends(get_extractor)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
    storage: Annotated[StorageBackend, Depends(get_storage_backend)],
    actor: str = Query(default="accounting-staff"),
):
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")

    results: list[InvoiceDetailDTO] = []
    for upload in files:
        content = await upload.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"File '{upload.filename}' is empty.")
        try:
            record = import_and_process_invoice(
                db,
                filename=upload.filename or "invoice.pdf",
                content=content,
                settings=settings,
                extractor=extractor,
                accounting_client=accounting_client,
                storage=storage,
                actor=actor,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        results.append(to_detail_dto(record))
    return results


@app.post("/api/invoices/import-samples", response_model=list[InvoiceDetailDTO])
def api_import_samples(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    extractor: Annotated[InvoiceExtractor, Depends(get_extractor)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
    storage: Annotated[StorageBackend, Depends(get_storage_backend)],
    skip_existing: bool = Query(default=True),
):
    sample_dir = settings.sample_invoices_dir
    if not sample_dir.exists():
        raise HTTPException(status_code=404, detail=f"Sample directory not found: {sample_dir}")

    sample_files = sorted(
        p for p in sample_dir.iterdir() if p.is_file() and p.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png"}
    )
    if not sample_files:
        raise HTTPException(status_code=404, detail="No sample invoice files found.")

    existing_filenames = set(db.scalars(select(InvoiceRecord.source_filename)).all())
    imported: list[InvoiceDetailDTO] = []

    for path in sample_files:
        if skip_existing and path.name in existing_filenames:
            continue
        record = import_and_process_invoice(
            db,
            filename=path.name,
            content=path.read_bytes(),
            settings=settings,
            extractor=extractor,
            accounting_client=accounting_client,
            storage=storage,
            actor="sample-importer",
        )
        imported.append(to_detail_dto(record))
    return imported


@app.get("/api/invoices/{invoice_id}", response_model=InvoiceDetailDTO)
def api_get_invoice(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
):
    return to_detail_dto(get_invoice_or_404(db, invoice_id))


@app.get("/api/invoices/{invoice_id}/pages/{page_num}")
def api_get_invoice_page(
    invoice_id: str,
    page_num: int,
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageBackend, Depends(get_storage_backend)],
):
    invoice = get_invoice_or_404(db, invoice_id)
    if page_num < 1 or page_num > len(invoice.rendered_page_paths):
        raise HTTPException(status_code=404, detail=f"Page {page_num} not found.")
    ref = invoice.rendered_page_paths[page_num - 1]
    try:
        data = storage.get_bytes(ref)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Rendered page missing: {exc}") from exc
    return Response(content=data, media_type="image/png")


@app.get("/api/invoices/{invoice_id}/original")
def api_get_original_file(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageBackend, Depends(get_storage_backend)],
):
    invoice = get_invoice_or_404(db, invoice_id)
    try:
        data = storage.get_bytes(invoice.stored_file_path)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Original invoice file missing: {exc}") from exc
    media_type = mimetypes.guess_type(invoice.source_filename)[0] or "application/octet-stream"
    encoded_name = quote(invoice.source_filename)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"},
    )


@app.patch("/api/invoices/{invoice_id}", response_model=InvoiceDetailDTO)
def api_update_invoice(
    invoice_id: str,
    payload: InvoiceUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    record = update_invoice(db, invoice_id, payload, accounting_client)
    return to_detail_dto(record)


@app.post("/api/invoices/{invoice_id}/reprocess", response_model=InvoiceDetailDTO)
def api_reprocess_invoice(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    extractor: Annotated[InvoiceExtractor, Depends(get_extractor)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
    storage: Annotated[StorageBackend, Depends(get_storage_backend)],
    actor: str = Query(default="accounting-staff"),
):
    record = reprocess_invoice(
        db,
        invoice_id,
        settings=settings,
        extractor=extractor,
        accounting_client=accounting_client,
        storage=storage,
        actor=actor,
    )
    return to_detail_dto(record)


@app.post("/api/invoices/{invoice_id}/revalidate", response_model=InvoiceDetailDTO)
def api_revalidate_invoice(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    invoice = get_invoice_or_404(db, invoice_id)
    revalidate_invoice(db, invoice, accounting_client, update_status=True)
    db.commit()
    return to_detail_dto(get_invoice_or_404(db, invoice_id))


@app.post("/api/invoices/{invoice_id}/approve", response_model=InvoiceDetailDTO)
def api_approve_invoice(
    invoice_id: str,
    payload: ApprovalRequest,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    record = approve_invoice(
        db,
        invoice_id,
        actor=payload.actor,
        review_note=payload.review_note,
        accounting_client=accounting_client,
        acknowledge_warnings=payload.acknowledge_warnings,
    )
    return to_detail_dto(record)


@app.post("/api/invoices/{invoice_id}/reject", response_model=InvoiceDetailDTO)
def api_reject_invoice(
    invoice_id: str,
    payload: RejectRequest,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    record = reject_invoice(
        db,
        invoice_id,
        actor=payload.actor,
        reason=payload.reason,
        accounting_client=accounting_client,
    )
    return to_detail_dto(record)


@app.post("/api/invoices/{invoice_id}/register", response_model=InvoiceDetailDTO)
def api_register_invoice(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
    actor: str = Query(default="accounting-staff"),
):
    record = register_invoice(db, invoice_id, actor=actor, accounting_client=accounting_client)
    return to_detail_dto(record)


@app.post("/api/invoices/{invoice_id}/approve-and-register", response_model=InvoiceDetailDTO)
def api_approve_and_register(
    invoice_id: str,
    payload: ApprovalRequest,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    approve_invoice(
        db,
        invoice_id,
        actor=payload.actor,
        review_note=payload.review_note,
        accounting_client=accounting_client,
        acknowledge_warnings=payload.acknowledge_warnings,
    )
    record = register_invoice(
        db, invoice_id, actor=payload.actor, accounting_client=accounting_client
    )
    return to_detail_dto(record)


@app.post("/api/invoices/{invoice_id}/reconcile", response_model=InvoiceDetailDTO)
def api_reconcile_registration(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
    actor: str = Query(default="accounting-staff"),
):
    record = reconcile_registration(db, invoice_id, actor=actor, accounting_client=accounting_client)
    return to_detail_dto(record)


@app.delete("/api/invoices/{invoice_id}")
def api_delete_invoice(
    invoice_id: str,
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageBackend, Depends(get_storage_backend)],
    accounting_client: Annotated[AccountingClient, Depends(get_accounting_client)],
):
    invoice = get_invoice_or_404(db, invoice_id)
    if invoice.status in ("registered", "registration_uncertain", "registering"):
        raise BusinessRuleError(
            "Cannot delete a registered, in-flight, or pending-reconciliation invoice.",
            409,
        )
    refs = [invoice.stored_file_path, *list(invoice.rendered_page_paths or [])]
    file_sha256 = invoice.file_sha256
    invoice_number = invoice.invoice_number
    db.delete(invoice)
    db.flush()
    revalidate_matching_siblings(
        db,
        exclude_invoice_id=invoice_id,
        file_sha256=file_sha256,
        invoice_number=invoice_number,
        accounting_client=accounting_client,
    )
    db.commit()
    try:
        storage.delete_refs(refs)
    except Exception:
        pass
    return {"deleted": invoice_id}


# Serve built React SPA when frontend/dist exists
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        dist_root = FRONTEND_DIST.resolve()
        candidate = (dist_root / full_path).resolve()
        if full_path and candidate.is_relative_to(dist_root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist_root / "index.html")
