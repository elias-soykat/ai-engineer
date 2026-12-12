"""AI invoice extraction using OpenAI Responses API with Pydantic Structured Outputs."""

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Protocol

from openai import APIConnectionError, APIError, APITimeoutError, OpenAI, RateLimitError

from backend.config import Settings
from backend.schemas import ExtractedInvoice


# Approximate public pricing (USD per 1M tokens) for cost estimation
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}

SYSTEM_PROMPT = """You are an expert Japanese accounting document extraction system.
Extract structured data from the supplied invoice (which may be a multi-page PDF, a scanned image,
or contain handwritten annotations and stamps).

CRITICAL ACCURACY RULES:
1. NEVER invent, guess, or fabricate missing fields. If a required printed field (such as unit/単位,
   tax rate/税率, registration number/登録番号, or invoice number) is NOT present or is illegible,
   set it to null and add it to `uncertain_fields`. Note: for lump-sum lines (単位: 式) where
   quantity and unit_price are intentionally blank, set them to null WITHOUT flagging them as uncertain.
2. Distinguish the ISSUING SUPPLIER from the RECIPIENT/BUYER (addressed with 御中, e.g. 株式会社サンプル商事).
   `supplier_name` must be the issuing company (e.g. 株式会社山田製作所, ヤマダ製作所, 東京フーズ株式会社, etc.).
3. Capture `issue_date_raw` and `due_date_raw` verbatim (including Wareki like 令和8年2月5日 or slashes 2026/01/18).
   Convert to YYYY-MM-DD in `issue_date_iso` / `due_date_iso` only if unambiguous.
4. Capture ALL line items across ALL pages in exact printed order.
   - For discounts or negative lines marked with △, ▲, or - (e.g. 値引き △ 30,000), output a negative integer (`-30000`).
   - For `tax_rate_percent`, output 8 or 10 ONLY if explicitly shown per line item; otherwise leave null and set
     `default_tax_rate_percent` if a single overall tax rate is printed in the summary (e.g. 消費税 10%).
5. NEVER alter or "fix" printed totals, and NEVER do mental arithmetic. Extract `printed_subtotal`
   and `printed_total_amount` strictly as printed. Put each printed summary consumption tax row
   verbatim into `printed_tax_amounts` (e.g. `[30400]` or `[680, 8256]`) instead of summing them yourself;
   only populate `printed_tax_amount` if a single combined tax figure is explicitly printed.
6. Inspect carefully for handwriting, rubber stamps, crossed-out text, or manual corrections anywhere
   on the page (including next to 御中 / recipient and around お振込先 / bank details):
   - Set `has_handwriting = true` if any handwritten text, stamps (e.g. 受領, 至急), or manual edits exist.
   - Transcribe each handwritten note/stamp in `handwritten_notes`.
   - Set `has_bank_detail_alteration = true` if bank transfer / account numbers (お振込先) are struck through,
     overwritten, or manually changed.
7. If an embedded PDF text layer is provided alongside page images, cross-check both carefully:
   some PDFs use non-embedded Japanese fonts that render blank in images while the text layer has the text.
   Do NOT invent text that is absent from both the text layer and the images."""


@dataclass
class ExtractionResult:
    """Result from running AI structured extraction on an invoice."""

    extracted: ExtractedInvoice
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    processing_ms: int


class ExtractionError(Exception):
    """Raised when AI extraction fails or returns malformed/refused output."""


class InvoiceExtractor(Protocol):
    """Protocol allowing clean dependency injection and testing."""

    def extract(
        self,
        rendered_pages: Sequence[Path | bytes],
        extracted_text: str | None = None,
    ) -> ExtractionResult:
        """Extract structured invoice data from rendered page images and optional PDF text."""
        ...


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate OpenAI API call cost in USD from token counts."""
    in_price, out_price = MODEL_PRICING_PER_1M.get(model, (0.40, 1.60))
    return round((input_tokens * in_price + output_tokens * out_price) / 1_000_000.0, 6)


def _encode_image_data_url(image_input: Path | bytes) -> str:
    raw = image_input if isinstance(image_input, (bytes, bytearray)) else image_input.read_bytes()
    encoded = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{encoded}"


class OpenAIResponsesExtractor:
    """Extracts structured Japanese invoice data via OpenAI Responses API."""

    def __init__(self, settings: Settings, client: OpenAI | None = None):
        self.settings = settings
        self._client = client

    def _get_client(self) -> OpenAI:
        if self._client is not None:
            return self._client
        if not self.settings.openai_api_key or self.settings.openai_api_key.startswith("your-"):
            raise ExtractionError(
                "OPENAI_API_KEY is not configured. Set OPENAI_API_KEY in .env or environment."
            )
        self._client = OpenAI(api_key=self.settings.openai_api_key, timeout=60.0)
        return self._client

    def extract(
        self,
        rendered_pages: Sequence[Path | bytes],
        extracted_text: str | None = None,
    ) -> ExtractionResult:
        if not rendered_pages:
            raise ExtractionError("No rendered invoice pages available for extraction.")

        client = self._get_client()
        user_content: list[dict[str, str]] = [
            {
                "type": "input_text",
                "text": (
                    f"Extract all invoice fields from this {len(rendered_pages)}-page document. "
                    "Follow the schema and rules strictly."
                ),
            }
        ]

        if extracted_text:
            user_content.append(
                {
                    "type": "input_text",
                    "text": f"<pdf_text_layer>\n{extracted_text}\n</pdf_text_layer>",
                }
            )

        for page in rendered_pages:
            user_content.append(
                {
                    "type": "input_image",
                    "image_url": _encode_image_data_url(page),
                    "detail": "high",
                }
            )

        started = time.perf_counter()
        try:
            response = client.responses.parse(
                model=self.settings.openai_model,
                input=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                text_format=ExtractedInvoice,
                temperature=0.0,
            )
        except (APIConnectionError, APITimeoutError, RateLimitError, APIError) as exc:
            raise ExtractionError(f"OpenAI API request failed: {exc}") from exc
        except Exception as exc:
            raise ExtractionError(f"Unexpected AI extraction error: {exc}") from exc

        elapsed_ms = int((time.perf_counter() - started) * 1000)

        parsed = getattr(response, "output_parsed", None)
        if parsed is None:
            refusal = None
            for item in getattr(response, "output", []) or []:
                for content_part in getattr(item, "content", []) or []:
                    if getattr(content_part, "type", None) == "refusal":
                        refusal = getattr(content_part, "refusal", None)
            detail = refusal or getattr(response, "output_text", None) or "empty parsed output"
            raise ExtractionError(f"AI returned malformed or refused response: {detail}")

        usage = getattr(response, "usage", None)
        input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
        output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
        cost = estimate_cost_usd(self.settings.openai_model, input_tokens, output_tokens)

        return ExtractionResult(
            extracted=parsed,
            model=self.settings.openai_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=cost,
            processing_ms=elapsed_ms,
        )
