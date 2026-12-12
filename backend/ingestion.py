"""Document ingestion and preprocessing for PDFs (text/scanned/multi-page) and images."""

from dataclasses import dataclass
import hashlib
from io import BytesIO
import mimetypes
from pathlib import Path
import re
import pymupdf
from PIL import Image, ImageOps

from backend.config import Settings
from backend.storage import StorageBackend, get_storage


SUPPORTED_PDF_EXTS = {".pdf"}
SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
MAX_IMAGE_EDGE_PX = 2200
PDF_RENDER_SCALE = 2.0  # ~144-200 DPI; crisp for Japanese characters and stamps


@dataclass
class IngestedDocument:
    """Result of saving and preprocessing an uploaded invoice document."""

    source_filename: str
    source_type: str  # pdf_text | pdf_scanned | pdf_mixed | image
    file_sha256: str
    stored_file_ref: str
    page_count: int
    rendered_page_refs: list[str]
    rendered_page_bytes: list[bytes]
    extracted_text: str | None


def compute_sha256(content: bytes) -> str:
    """Return hex SHA-256 digest of raw file bytes."""
    return hashlib.sha256(content).hexdigest()


def sanitize_filename(filename: str) -> str:
    """Return a filesystem-safe filename preserving ASCII extension even for non-ASCII stems."""
    p = Path(filename)
    ext = re.sub(r"[^A-Za-z0-9.]+", "", p.suffix.lower())
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", p.stem).strip("_-") or "invoice"
    return f"{stem}{ext}"


def _prepare_pil_image(img: Image.Image) -> Image.Image:
    """Normalize EXIF orientation, convert to RGB, and bound maximum edge resolution."""
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    elif img.mode == "L":
        img = img.convert("RGB")

    width, height = img.size
    max_edge = max(width, height)
    if max_edge > MAX_IMAGE_EDGE_PX:
        scale = MAX_IMAGE_EDGE_PX / float(max_edge)
        new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
    return img


def _encode_png(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def ingest_bytes(
    invoice_id: str,
    filename: str,
    content: bytes,
    settings: Settings,
    storage: StorageBackend | None = None,
) -> IngestedDocument:
    """Persist original document bytes to storage and produce rendered PNG pages + PDF text."""
    store = storage or get_storage(settings)
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_PDF_EXTS and ext not in SUPPORTED_IMAGE_EXTS:
        raise ValueError(
            f"Unsupported file type '{ext}'. Supported: PDF, JPG, PNG, WEBP, TIFF, BMP."
        )
    if not content:
        raise ValueError(f"File '{filename}' is empty.")
    if len(content) > settings.max_upload_bytes:
        raise ValueError(
            f"File '{filename}' exceeds maximum allowed size ({settings.max_upload_bytes // (1024 * 1024)} MB)."
        )

    file_sha256 = compute_sha256(content)
    content_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"

    rendered_refs: list[str] = []
    rendered_bytes: list[bytes] = []

    if ext in SUPPORTED_PDF_EXTS:
        try:
            doc = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:
            raise ValueError(f"Invalid or corrupted PDF file '{filename}': {exc}") from exc
        try:
            page_count = len(doc)
            if page_count == 0:
                raise ValueError("PDF contains zero pages.")

            page_texts: list[str] = []
            pages_with_text = 0
            matrix = pymupdf.Matrix(PDF_RENDER_SCALE, PDF_RENDER_SCALE)

            for idx, page in enumerate(doc, start=1):
                try:
                    raw_text = (page.get_text("text") or "").strip()
                    non_ws_len = len(re.sub(r"\s+", "", raw_text))
                    if non_ws_len >= 20:
                        pages_with_text += 1
                    if raw_text:
                        page_texts.append(f"--- Page {idx} of {page_count} ---\n{raw_text}")

                    pix = page.get_pixmap(matrix=matrix, alpha=False)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    png_data = _encode_png(_prepare_pil_image(img))
                except Exception as exc:
                    raise ValueError(
                        f"Failed to render page {idx} of PDF '{filename}': {exc}"
                    ) from exc
                rendered_bytes.append(png_data)

            if pages_with_text == page_count:
                source_type = "pdf_text"
            elif pages_with_text == 0:
                source_type = "pdf_scanned"
            else:
                source_type = "pdf_mixed"

            extracted_text = "\n\n".join(page_texts) if page_texts else None
        finally:
            doc.close()
    else:
        try:
            with Image.open(BytesIO(content)) as raw_img:
                raw_img.load()
                png_data = _encode_png(_prepare_pil_image(raw_img))
        except Exception as exc:
            raise ValueError(f"Invalid or corrupted image file '{filename}': {exc}") from exc
        rendered_bytes.append(png_data)
        page_count = 1
        source_type = "image"
        extracted_text = None

    stored_ref = store.put_bytes(
        f"invoices/{invoice_id}/original/{safe_name}",
        content,
        content_type=content_type,
    )
    for idx, png_data in enumerate(rendered_bytes, start=1):
        ref = store.put_bytes(
            f"invoices/{invoice_id}/pages/page_{idx}.png",
            png_data,
            content_type="image/png",
        )
        rendered_refs.append(ref)

    return IngestedDocument(
        source_filename=Path(filename).name,
        source_type=source_type,
        file_sha256=file_sha256,
        stored_file_ref=stored_ref,
        page_count=page_count,
        rendered_page_refs=rendered_refs,
        rendered_page_bytes=rendered_bytes,
        extracted_text=extracted_text,
    )
