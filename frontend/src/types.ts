export interface ValidationIssue {
  code: string;
  severity: "error" | "warning";
  field: string | null;
  message: string;
  details?: Record<string, unknown> | null;
}

export interface DuplicateMatch {
  source: "local" | "accounting_api";
  match_type: "file_sha256" | "partner_and_invoice_number" | "invoice_number_only";
  matched_invoice_id?: string | null;
  matched_filename?: string | null;
  matched_accounting_id?: string | null;
  partner_code?: string | null;
  invoice_number?: string | null;
  status?: string | null;
}

export interface SupplierCandidate {
  partner_code: string;
  name: string;
  aliases: string[];
  registration_no?: string | null;
  score: number;
  match_method: string;
}

export interface InvoiceLine {
  id?: number | null;
  line_index: number;
  description: string | null;
  quantity: number | null;
  unit: string | null;
  unit_price: number | null;
  amount: number | null;
  tax_code: string | null;
  raw_tax_rate_text?: string | null;
  confidence?: number | null;
  ai_snapshot_json?: Record<string, unknown> | null;
}

export interface AuditEvent {
  id: number;
  event_type: string;
  actor: string;
  summary: string;
  details_json?: Record<string, unknown> | null;
  created_at: string;
}

export interface RegistrationAttempt {
  id: string;
  partner_code: string;
  invoice_number: string;
  status: string;
  http_status?: number | null;
  response_json?: Record<string, unknown> | null;
  error_message?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface InvoiceSummary {
  id: string;
  source_filename: string;
  source_type: string;
  status: string;
  supplier_name_extracted: string | null;
  partner_code: string | null;
  partner_name: string | null;
  supplier_match_status: string;
  supplier_match_score: number | null;
  invoice_number: string | null;
  issue_date: string | null;
  due_date: string | null;
  computed_total_amount: number | null;
  printed_total_amount: number | null;
  error_count: number;
  warning_count: number;
  is_duplicate: boolean;
  has_handwriting: boolean;
  has_bank_detail_alteration: boolean;
  overall_confidence: number | null;
  accounting_id: string | null;
  ai_estimated_cost_usd: number | null;
  created_at: string;
  updated_at: string;
}

export interface InvoiceDetail {
  id: string;
  source_filename: string;
  source_type: string;
  file_sha256: string;
  page_count: number;
  rendered_page_urls: string[];
  original_file_url: string;
  extracted_text: string | null;
  status: string;
  ai_raw_json: Record<string, unknown> | null;
  ai_model: string | null;
  ai_input_tokens: number | null;
  ai_output_tokens: number | null;
  ai_estimated_cost_usd: number | null;
  ai_processing_ms: number | null;
  extraction_error: string | null;
  supplier_name_extracted: string | null;
  supplier_registration_no: string | null;
  partner_code: string | null;
  partner_name: string | null;
  supplier_match_status: string;
  supplier_match_score: number | null;
  supplier_match_candidates: SupplierCandidate[];
  invoice_number: string | null;
  issue_date_raw: string | null;
  issue_date: string | null;
  due_date_raw: string | null;
  due_date: string | null;
  currency: string;
  bank_details_raw: string | null;
  handwritten_notes: string[];
  has_handwriting: boolean;
  has_bank_detail_alteration: boolean;
  printed_subtotal: number | null;
  printed_tax_amount: number | null;
  printed_total_amount: number | null;
  computed_subtotal: number | null;
  computed_tax_amount: number | null;
  computed_total_amount: number | null;
  tax_breakdown_json: Record<string, { subtotal: number; tax: number }> | null;
  validation_issues: ValidationIssue[];
  is_duplicate_local: boolean;
  is_duplicate_remote: boolean;
  duplicate_matches: DuplicateMatch[];
  overall_confidence: number | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  accounting_id: string | null;
  accounting_response_json: Record<string, unknown> | null;
  registered_at: string | null;
  created_at: string;
  updated_at: string;
  lines: InvoiceLine[];
  audit_events: AuditEvent[];
  registration_attempts: RegistrationAttempt[];
}

export interface PartnerInfo {
  partner_code: string;
  name: string;
  aliases: string[];
  registration_no: string | null;
}

export interface HealthStatus {
  status: string;
  openai_configured: boolean;
  openai_model: string;
  database_backend?: string;
  neon_branch?: string | null;
  object_storage?: {
    enabled: boolean;
    bucket: string | null;
    region: string | null;
  };
  accounting_api: {
    reachable: boolean;
    registered_invoices: number | null;
    error: string | null;
  };
}

export interface AccountingLedgerRecord {
  accounting_id: string;
  partner_code: string;
  invoice_number: string;
  issue_date: string;
  due_date: string;
  subtotal: number;
  tax_amount: number;
  total_amount: number;
  line_count: number;
}
