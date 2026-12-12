import { useEffect, useMemo, useState } from "react";
import {
  AlertOctagon,
  AlertTriangle,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  History,
  PenTool,
  Plus,
  RefreshCw,
  Save,
  Send,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import type { InvoiceDetail, InvoiceLine, PartnerInfo } from "../types";
import { computeInvoiceTotals, formatJPY } from "../utils/calculations";
import { StatusBadge, SupplierMatchBadge } from "./StatusBadge";

interface Props {
  invoice: InvoiceDetail;
  partners: PartnerInfo[];
  busyAction: string | null;
  onSaveEdits: (payload: {
    partner_code: string | null;
    invoice_number: string | null;
    issue_date: string | null;
    due_date: string | null;
    currency: string;
    bank_details_raw: string | null;
    review_note: string | null;
    lines: Array<{
      description: string | null;
      quantity: number | null;
      unit: string | null;
      unit_price: number | null;
      amount: number | null;
      tax_code: string | null;
    }>;
  }) => Promise<void>;
  onApprove: (reviewNote?: string) => Promise<void>;
  onApproveAndRegister: (reviewNote?: string) => Promise<void>;
  onRegister: () => Promise<void>;
  onReconcile: () => Promise<void>;
  onReject: (reason: string) => Promise<void>;
  onReprocess: () => Promise<void>;
}

type WorkbenchTab = "review" | "accounting" | "audit";

export function ReviewWorkbench({
  invoice,
  partners,
  busyAction,
  onSaveEdits,
  onApprove,
  onApproveAndRegister,
  onRegister,
  onReconcile,
  onReject,
  onReprocess,
}: Props) {
  const [activeTab, setActiveTab] = useState<WorkbenchTab>("review");
  const [partnerCode, setPartnerCode] = useState<string>(invoice.partner_code ?? "");
  const [invoiceNumber, setInvoiceNumber] = useState<string>(invoice.invoice_number ?? "");
  const [issueDate, setIssueDate] = useState<string>(invoice.issue_date ?? "");
  const [dueDate, setDueDate] = useState<string>(invoice.due_date ?? "");
  const [currency, setCurrency] = useState<string>(invoice.currency ?? "JPY");
  const [bankDetailsRaw, setBankDetailsRaw] = useState<string>(invoice.bank_details_raw ?? "");
  const [reviewNote, setReviewNote] = useState<string>(invoice.review_note ?? "");
  const [lines, setLines] = useState<InvoiceLine[]>(invoice.lines);
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [showRawAiJson, setShowRawAiJson] = useState(false);
  const [bankAlterationVerified, setBankAlterationVerified] = useState(false);

  useEffect(() => {
    setPartnerCode(invoice.partner_code ?? "");
    setInvoiceNumber(invoice.invoice_number ?? "");
    setIssueDate(invoice.issue_date ?? "");
    setDueDate(invoice.due_date ?? "");
    setCurrency(invoice.currency ?? "JPY");
    setBankDetailsRaw(invoice.bank_details_raw ?? "");
    setReviewNote(invoice.review_note ?? "");
    setLines(invoice.lines.map((l) => ({ ...l })));
    setShowRejectBox(false);
    setRejectReason("");
    setBankAlterationVerified(false);
  }, [invoice]);

  const isLocked =
    invoice.status === "registered" ||
    invoice.status === "registering" ||
    invoice.status === "registration_uncertain";

  const isDirty = useMemo(() => {
    if ((partnerCode || null) !== (invoice.partner_code || null)) return true;
    if ((invoiceNumber || null) !== (invoice.invoice_number || null)) return true;
    if ((issueDate || null) !== (invoice.issue_date || null)) return true;
    if ((dueDate || null) !== (invoice.due_date || null)) return true;
    if (currency !== invoice.currency) return true;
    if ((bankDetailsRaw || null) !== (invoice.bank_details_raw || null)) return true;
    if ((reviewNote || null) !== (invoice.review_note || null)) return true;
    if (lines.length !== invoice.lines.length) return true;
    return lines.some((l, idx) => {
      const orig = invoice.lines[idx];
      if (!orig) return true;
      return (
        (l.description ?? null) !== (orig.description ?? null) ||
        (l.quantity ?? null) !== (orig.quantity ?? null) ||
        (l.unit ?? null) !== (orig.unit ?? null) ||
        (l.unit_price ?? null) !== (orig.unit_price ?? null) ||
        (l.amount ?? null) !== (orig.amount ?? null) ||
        (l.tax_code ?? null) !== (orig.tax_code ?? null)
      );
    });
  }, [
    partnerCode,
    invoiceNumber,
    issueDate,
    dueDate,
    currency,
    bankDetailsRaw,
    reviewNote,
    lines,
    invoice,
  ]);

  const liveTotals = useMemo(() => computeInvoiceTotals(lines), [lines]);
  const errors = invoice.validation_issues.filter((i) => i.severity === "error");
  const warnings = invoice.validation_issues.filter((i) => i.severity === "warning");
  const requiresBankVerification =
    invoice.has_bank_detail_alteration ||
    warnings.some((w) => w.code === "BANK_DETAIL_ALTERATION");
  const canApprove =
    !isLocked &&
    !isDirty &&
    errors.length === 0 &&
    invoice.status !== "failed" &&
    (!requiresBankVerification || bankAlterationVerified);

  const buildEditPayload = () => ({
    partner_code: partnerCode.trim() || null,
    invoice_number: invoiceNumber.trim() || null,
    issue_date: issueDate.trim() || null,
    due_date: dueDate.trim() || null,
    currency: currency.trim() || "JPY",
    bank_details_raw: bankDetailsRaw.trim() || null,
    review_note: reviewNote.trim() || null,
    lines: lines.map((l) => ({
      description: l.description?.trim() || null,
      quantity: l.quantity,
      unit: l.unit?.trim() || null,
      unit_price: l.unit_price,
      amount: l.amount,
      tax_code: l.tax_code?.trim() || null,
    })),
  });

  const updateLine = (idx: number, patch: Partial<InvoiceLine>) => {
    setLines((prev) => prev.map((line, i) => (i === idx ? { ...line, ...patch } : line)));
  };

  const addLine = () => {
    setLines((prev) => [
      ...prev,
      {
        line_index: prev.length,
        description: "",
        quantity: null,
        unit: "式",
        unit_price: null,
        amount: 0,
        tax_code: "T10",
      },
    ]);
  };

  const removeLine = (idx: number) => {
    setLines((prev) =>
      prev.filter((_, i) => i !== idx).map((line, i) => ({ ...line, line_index: i }))
    );
  };

  const accountingPayloadPreview = {
    partner_code: partnerCode || null,
    invoice_number: invoiceNumber || null,
    issue_date: issueDate || null,
    due_date: dueDate || null,
    currency,
    lines: lines.map((l) => ({
      description: l.description,
      quantity: l.quantity,
      unit: l.unit,
      unit_price: l.unit_price,
      amount: l.amount,
      tax_code: l.tax_code,
    })),
    subtotal: liveTotals.subtotal,
    tax_amount: liveTotals.taxAmount,
    total_amount: liveTotals.totalAmount,
  };

  return (
    <section className="flex h-full w-[56%] min-w-[540px] flex-col bg-white">
      {/* Header & Action Bar */}
      <div className="border-b border-slate-200 px-5 py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-base font-semibold text-slate-900">
                {invoice.source_filename}
              </h2>
              <StatusBadge status={invoice.status} />
              {invoice.accounting_id && (
                <span className="rounded-md bg-emerald-100 px-2 py-0.5 font-mono text-xs font-semibold text-emerald-800">
                  {invoice.accounting_id}
                </span>
              )}
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-500">
              {invoice.ai_model && <span>Model: {invoice.ai_model}</span>}
              {invoice.overall_confidence !== null && (
                <span>Confidence: {Math.round(invoice.overall_confidence * 100)}%</span>
              )}
              {invoice.ai_processing_ms !== null && (
                <span>{(invoice.ai_processing_ms / 1000).toFixed(2)}s</span>
              )}
              {invoice.ai_estimated_cost_usd !== null && (
                <span>Est. ${invoice.ai_estimated_cost_usd.toFixed(5)}</span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {!isLocked && (
              <button
                onClick={onReprocess}
                disabled={busyAction !== null}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                title="Re-run AI extraction"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${busyAction === "reprocess" ? "animate-spin" : ""}`}
                />
                Re-run AI
              </button>
            )}

            {!isLocked && (
              <button
                onClick={() => onSaveEdits(buildEditPayload())}
                disabled={!isDirty || busyAction !== null}
                className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-40"
              >
                <Save className="h-3.5 w-3.5" />
                {busyAction === "save" ? "Saving..." : "Save Edits"}
              </button>
            )}

            {invoice.status === "registration_uncertain" && (
              <button
                onClick={onReconcile}
                disabled={busyAction !== null}
                className="inline-flex items-center gap-1 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-orange-700 disabled:opacity-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                {busyAction === "reconcile" ? "Checking..." : "Reconcile with Accounting API"}
              </button>
            )}

            {!isLocked && invoice.status !== "approved" && invoice.status !== "rejected" && (
              <>
                <button
                  onClick={() => onApprove(reviewNote || undefined)}
                  disabled={!canApprove || busyAction !== null}
                  title={
                    isDirty
                      ? "Save your edits before approving"
                      : errors.length > 0
                        ? "Resolve blocking validation errors before approving"
                        : requiresBankVerification && !bankAlterationVerified
                          ? "Verify altered bank transfer details against trusted supplier records first"
                          : "Approve invoice"
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-600 bg-white px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-40"
                >
                  <Check className="h-3.5 w-3.5" />
                  Approve
                </button>
                <button
                  onClick={() => onApproveAndRegister(reviewNote || undefined)}
                  disabled={!canApprove || busyAction !== null}
                  title={
                    isDirty
                      ? "Save your edits first"
                      : errors.length > 0
                        ? "Resolve blocking validation errors before registering"
                        : requiresBankVerification && !bankAlterationVerified
                          ? "Verify altered bank transfer details against trusted supplier records first"
                          : "Approve and register into Accounting API"
                  }
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-40"
                >
                  <Send className="h-3.5 w-3.5" />
                  {busyAction === "approve_register" ? "Registering..." : "Approve & Register"}
                </button>
              </>
            )}

            {(invoice.status === "approved" || invoice.status === "registration_failed") && (
              <button
                onClick={onRegister}
                disabled={isDirty || errors.length > 0 || busyAction !== null}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-40"
              >
                <Send className="h-3.5 w-3.5" />
                {busyAction === "register" ? "Registering..." : "Register to Accounting"}
              </button>
            )}

            {!isLocked && invoice.status !== "rejected" && (
              <button
                onClick={() => setShowRejectBox((v) => !v)}
                disabled={busyAction !== null}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-40"
              >
                <XCircle className="h-3.5 w-3.5" />
                Reject
              </button>
            )}
          </div>
        </div>

        {showRejectBox && (
          <div className="mt-3 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 p-2.5">
            <input
              type="text"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Reason for rejecting (e.g. 1 JPY mismatch, duplicate, unregistered supplier)..."
              className="flex-1 rounded-md border border-rose-200 bg-white px-2.5 py-1 text-xs focus:border-rose-400 focus:outline-none"
            />
            <button
              onClick={async () => {
                if (rejectReason.trim()) {
                  await onReject(rejectReason.trim());
                  setShowRejectBox(false);
                }
              }}
              disabled={!rejectReason.trim() || busyAction !== null}
              className="rounded-md bg-rose-600 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-40"
            >
              Confirm Reject
            </button>
          </div>
        )}

        {/* Tabs */}
        <div className="mt-3 flex gap-4 border-t border-slate-100 pt-2.5 text-xs font-medium">
          {(
            [
              ["review", "Review & Edit", ShieldCheck],
              ["accounting", "Accounting API", Send],
              ["audit", `Audit Trail (${invoice.audit_events.length})`, History],
            ] as const
          ).map(([key, label, Icon]) => (
            <button
              key={key}
              onClick={() => setActiveTab(key)}
              className={`inline-flex items-center gap-1.5 border-b-2 pb-1 transition ${
                activeTab === key
                  ? "border-indigo-600 text-indigo-700"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-5 space-y-4">
        {invoice.extraction_error && (
          <div className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-xs text-rose-900">
            <div className="font-semibold">AI Extraction Error</div>
            <div className="mt-1">{invoice.extraction_error}</div>
          </div>
        )}

        {/* Validation & Risk Alerts */}
        {(errors.length > 0 || warnings.length > 0 || invoice.duplicate_matches.length > 0) && (
          <div className="space-y-2">
            {errors.map((err, i) => (
              <div
                key={`err-${i}`}
                className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900"
              >
                <AlertOctagon className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <div>
                  <span className="font-mono font-semibold text-rose-700">{err.code}</span>
                  <span className="mx-1.5">·</span>
                  <span>{err.message}</span>
                </div>
              </div>
            ))}

            {warnings.map((warn, i) => (
              <div
                key={`warn-${i}`}
                className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <span className="font-mono font-semibold text-amber-800">{warn.code}</span>
                  <span className="mx-1.5">·</span>
                  <span>{warn.message}</span>
                </div>
              </div>
            ))}

            {invoice.duplicate_matches.length > 0 && (
              <div className="rounded-lg border border-rose-300 bg-rose-50/70 p-2.5 text-xs text-rose-900">
                <div className="flex items-center gap-1.5 font-semibold text-rose-800">
                  <Copy className="h-3.5 w-3.5" />
                  Duplicate References
                </div>
                <ul className="mt-1 list-disc pl-5 space-y-0.5">
                  {invoice.duplicate_matches.map((d, i) => (
                    <li key={i}>
                      [{d.source}] {d.match_type} —{" "}
                      {d.matched_filename ?? d.matched_accounting_id ?? d.matched_invoice_id} (
                      {d.partner_code ?? "?"} / {d.invoice_number ?? "?"})
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {activeTab === "review" && (
          <>
            {isDirty && (
              <div className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-800">
                You have unsaved edits. Click <strong>Save Edits</strong> to re-run deterministic
                validation and unlock approval.
              </div>
            )}

            {/* Supplier Matching Card */}
            <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-slate-500" />
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                    Supplier Matching
                  </h3>
                </div>
                <SupplierMatchBadge
                  status={invoice.supplier_match_status}
                  score={invoice.supplier_match_score}
                />
              </div>

              <div className="mt-2.5 grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <div className="text-[11px] font-medium text-slate-500">
                    Extracted from Document
                  </div>
                  <div className="mt-0.5 text-sm font-semibold text-slate-900">
                    {invoice.supplier_name_extracted || "—"}
                  </div>
                  <div className="text-xs text-slate-500 font-mono">
                    Reg No: {invoice.supplier_registration_no || "—"}
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] font-medium text-slate-500">
                    Accounting Partner Master
                  </label>
                  <select
                    value={partnerCode}
                    disabled={isLocked}
                    onChange={(e) => setPartnerCode(e.target.value)}
                    className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
                  >
                    <option value="">-- Select registered supplier --</option>
                    {partners.map((p) => (
                      <option key={p.partner_code} value={p.partner_code}>
                        {p.partner_code} · {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {invoice.supplier_match_candidates.length > 0 && !partnerCode && (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-600">
                  <span>Top candidates:</span>
                  {invoice.supplier_match_candidates.slice(0, 3).map((c) => (
                    <button
                      key={c.partner_code}
                      type="button"
                      disabled={isLocked}
                      onClick={() => setPartnerCode(c.partner_code)}
                      className="rounded border border-slate-200 bg-white px-2 py-0.5 hover:border-indigo-400 hover:text-indigo-700"
                    >
                      {c.partner_code} {c.name} ({Math.round(c.score)}%)
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Invoice Header Fields */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div>
                <label className="block text-[11px] font-medium text-slate-500">
                  Invoice Number
                </label>
                <input
                  type="text"
                  value={invoiceNumber}
                  disabled={isLocked}
                  onChange={(e) => setInvoiceNumber(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
                />
              </div>

              <div>
                <label className="block text-[11px] font-medium text-slate-500">
                  Issue Date (YYYY-MM-DD)
                </label>
                <input
                  type="text"
                  value={issueDate}
                  disabled={isLocked}
                  onChange={(e) => setIssueDate(e.target.value)}
                  placeholder="YYYY-MM-DD"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
                />
                {invoice.issue_date_raw && (
                  <div className="mt-0.5 text-[10px] text-slate-500">
                    Raw: {invoice.issue_date_raw}
                  </div>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-medium text-slate-500">
                  Due Date (YYYY-MM-DD)
                </label>
                <input
                  type="text"
                  value={dueDate}
                  disabled={isLocked}
                  onChange={(e) => setDueDate(e.target.value)}
                  placeholder="YYYY-MM-DD"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
                />
                {invoice.due_date_raw && (
                  <div className="mt-0.5 text-[10px] text-slate-500">
                    Raw: {invoice.due_date_raw}
                  </div>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-medium text-slate-500">Currency</label>
                <input
                  type="text"
                  value={currency}
                  disabled={isLocked}
                  onChange={(e) => setCurrency(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
                />
              </div>
            </div>

            {/* Bank Details & Handwriting */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-[11px] font-medium text-slate-500">
                  Bank Transfer Details (お振込先)
                </label>
                <input
                  type="text"
                  value={bankDetailsRaw}
                  disabled={isLocked}
                  onChange={(e) => setBankDetailsRaw(e.target.value)}
                  className={`mt-1 w-full rounded-lg border px-2.5 py-1.5 text-xs focus:outline-none disabled:bg-slate-100 ${
                    invoice.has_bank_detail_alteration
                      ? "border-orange-400 bg-orange-50 text-orange-950"
                      : "border-slate-300"
                  }`}
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-500">
                  Reviewer Note
                </label>
                <input
                  type="text"
                  value={reviewNote}
                  disabled={isLocked}
                  onChange={(e) => setReviewNote(e.target.value)}
                  placeholder="Optional approval/review comment..."
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
                />
              </div>
            </div>

            {invoice.handwritten_notes.length > 0 && (
              <div className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
                <PenTool className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" />
                <div>
                  <span className="font-semibold">Handwriting / Stamps: </span>
                  {invoice.handwritten_notes.join(" | ")}
                </div>
              </div>
            )}

            {requiresBankVerification && !isLocked && invoice.status !== "approved" && invoice.status !== "rejected" && (
              <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-orange-300 bg-orange-50 px-3 py-2.5 text-xs text-orange-950">
                <input
                  type="checkbox"
                  checked={bankAlterationVerified}
                  onChange={(e) => setBankAlterationVerified(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-orange-400 text-orange-600 focus:ring-orange-500"
                />
                <span>
                  <strong>Mandatory Bank Verification:</strong> I have verified the handwritten/altered
                  bank transfer details (お振込先) against trusted supplier master records before
                  approving payment.
                </span>
              </label>
            )}

            {/* Editable Line Items Table */}
            <div className="rounded-xl border border-slate-200 overflow-hidden">
              <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3.5 py-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                  Line Items ({lines.length})
                </h3>
                {!isLocked && (
                  <button
                    type="button"
                    onClick={addLine}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    <Plus className="h-3 w-3" />
                    Add Line
                  </button>
                )}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/50 text-left text-[11px] font-semibold text-slate-500">
                      <th className="px-2.5 py-2 w-8">#</th>
                      <th className="px-2 py-2 min-w-[180px]">Description</th>
                      <th className="px-2 py-2 w-16">Qty</th>
                      <th className="px-2 py-2 w-20">Unit</th>
                      <th className="px-2 py-2 w-24">Unit Price</th>
                      <th className="px-2 py-2 w-28 min-w-[104px]">Tax</th>
                      <th className="px-2 py-2 w-28 text-right">Amount (¥)</th>
                      {!isLocked && <th className="px-2 py-2 w-8" />}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {lines.map((line, idx) => {
                      const missingUnit = !line.unit || !line.unit.trim();
                      const missingTax = !line.tax_code;
                      const isNegative = (line.amount ?? 0) < 0;
                      return (
                        <tr key={idx} className={isNegative ? "bg-amber-50/40" : ""}>
                          <td className="px-2.5 py-1.5 text-slate-400">{idx + 1}</td>
                          <td className="px-2 py-1.5">
                            <input
                              type="text"
                              value={line.description ?? ""}
                              disabled={isLocked}
                              onChange={(e) => updateLine(idx, { description: e.target.value })}
                              className="w-full rounded border border-slate-200 px-1.5 py-1 text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
                            />
                          </td>
                          <td className="px-2 py-1.5">
                            <input
                              type="number"
                              step={1}
                              value={line.quantity ?? ""}
                              disabled={isLocked}
                              onChange={(e) => {
                                const parsed = parseInt(e.target.value, 10);
                                updateLine(idx, {
                                  quantity: e.target.value === "" || Number.isNaN(parsed) ? null : parsed,
                                });
                              }}
                              className="w-full rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
                            />
                          </td>
                          <td className="px-2 py-1.5">
                            <input
                              type="text"
                              value={line.unit ?? ""}
                              disabled={isLocked}
                              onChange={(e) => updateLine(idx, { unit: e.target.value })}
                              placeholder="req"
                              className={`w-full rounded border px-1.5 py-1 text-xs focus:outline-none disabled:bg-slate-50 ${
                                missingUnit
                                  ? "border-rose-400 bg-rose-50"
                                  : "border-slate-200 focus:border-indigo-500"
                              }`}
                            />
                          </td>
                          <td className="px-2 py-1.5">
                            <input
                              type="number"
                              step={1}
                              value={line.unit_price ?? ""}
                              disabled={isLocked}
                              onChange={(e) => {
                                const parsed = parseInt(e.target.value, 10);
                                updateLine(idx, {
                                  unit_price:
                                    e.target.value === "" || Number.isNaN(parsed) ? null : parsed,
                                });
                              }}
                              className="w-full rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
                            />
                          </td>
                          <td className="px-2 py-1.5">
                            <select
                              value={line.tax_code ?? ""}
                              disabled={isLocked}
                              onChange={(e) =>
                                updateLine(idx, { tax_code: e.target.value || null })
                              }
                              className={`w-full rounded border px-1 py-1 text-xs focus:outline-none disabled:bg-slate-50 ${
                                missingTax
                                  ? "border-rose-400 bg-rose-50"
                                  : "border-slate-200 focus:border-indigo-500"
                              }`}
                            >
                              <option value="">--</option>
                              <option value="T10">T10 (10%)</option>
                              <option value="T08">T08 (8%)</option>
                            </select>
                          </td>
                          <td className="px-2 py-1.5">
                            <input
                              type="number"
                              step={1}
                              value={line.amount ?? ""}
                              disabled={isLocked}
                              onChange={(e) => {
                                const parsed = parseInt(e.target.value, 10);
                                updateLine(idx, {
                                  amount: e.target.value === "" || Number.isNaN(parsed) ? null : parsed,
                                });
                              }}
                              className={`w-full rounded border border-slate-200 px-1.5 py-1 text-right font-mono text-xs focus:border-indigo-500 focus:outline-none disabled:bg-slate-50 ${
                                isNegative ? "font-semibold text-amber-800" : ""
                              }`}
                            />
                          </td>
                          {!isLocked && (
                            <td className="px-2 py-1.5 text-center">
                              <button
                                type="button"
                                onClick={() => removeLine(idx)}
                                className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                                title="Remove line"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Deterministic Financial Verification */}
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                Financial Verification (Printed vs. Deterministic Python Calculation)
              </h3>
              <div className="mt-2.5 grid grid-cols-3 gap-2 text-xs">
                <div className="font-medium text-slate-500">Metric</div>
                <div className="text-right font-medium text-slate-500">Printed on Invoice</div>
                <div className="text-right font-medium text-slate-500">Computed from Lines</div>

                <div className="font-medium text-slate-800">Subtotal (小計)</div>
                <div className="text-right font-mono">{formatJPY(invoice.printed_subtotal)}</div>
                <div
                  className={`text-right font-mono font-semibold ${
                    invoice.printed_subtotal !== null &&
                    invoice.printed_subtotal !== liveTotals.subtotal
                      ? "text-rose-600"
                      : "text-slate-900"
                  }`}
                >
                  {formatJPY(liveTotals.subtotal)}
                </div>

                <div className="font-medium text-slate-800">
                  Tax (消費税 ·{" "}
                  {Object.entries(liveTotals.breakdown)
                    .map(([code, b]) => `${code}: ${formatJPY(b.tax)}`)
                    .join(", ") || "—"}
                  )
                </div>
                <div className="text-right font-mono">{formatJPY(invoice.printed_tax_amount)}</div>
                <div
                  className={`text-right font-mono font-semibold ${
                    invoice.printed_tax_amount !== null &&
                    invoice.printed_tax_amount !== liveTotals.taxAmount
                      ? "text-rose-600"
                      : "text-slate-900"
                  }`}
                >
                  {formatJPY(liveTotals.taxAmount)}
                </div>

                <div className="border-t border-slate-200 pt-1.5 font-semibold text-slate-900">
                  Total (合計)
                </div>
                <div className="border-t border-slate-200 pt-1.5 text-right font-mono font-semibold">
                  {formatJPY(invoice.printed_total_amount)}
                </div>
                <div
                  className={`border-t border-slate-200 pt-1.5 text-right font-mono font-bold ${
                    invoice.printed_total_amount !== null &&
                    invoice.printed_total_amount !== liveTotals.totalAmount
                      ? "text-rose-600"
                      : "text-emerald-700"
                  }`}
                >
                  {formatJPY(liveTotals.totalAmount)}
                </div>
              </div>
            </div>
          </>
        )}

        {activeTab === "accounting" && (
          <div className="space-y-4 text-xs">
            {invoice.accounting_id && (
              <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-900">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <div>
                  Registered as <strong className="font-mono">{invoice.accounting_id}</strong>{" "}
                  {invoice.registered_at
                    ? `at ${new Date(invoice.registered_at).toLocaleString()}`
                    : ""}
                </div>
              </div>
            )}

            <div>
              <h3 className="mb-1.5 font-semibold text-slate-700">
                Accounting API Request Payload (POST /invoices)
              </h3>
              <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                {JSON.stringify(accountingPayloadPreview, null, 2)}
              </pre>
            </div>

            {invoice.accounting_response_json && (
              <div>
                <h3 className="mb-1.5 font-semibold text-slate-700">Accounting API Response</h3>
                <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] text-emerald-300">
                  {JSON.stringify(invoice.accounting_response_json, null, 2)}
                </pre>
              </div>
            )}

            {invoice.registration_attempts.length > 0 && (
              <div>
                <h3 className="mb-1.5 font-semibold text-slate-700">Registration Attempts</h3>
                <div className="space-y-2">
                  {invoice.registration_attempts.map((att) => (
                    <div
                      key={att.id}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-2.5"
                    >
                      <div className="flex items-center justify-between font-mono">
                        <span className="font-semibold">{att.status}</span>
                        <span className="text-slate-500">
                          HTTP {att.http_status ?? "—"} ·{" "}
                          {new Date(att.created_at).toLocaleString()}
                        </span>
                      </div>
                      {att.error_message && (
                        <div className="mt-1 text-rose-700">{att.error_message}</div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === "audit" && (
          <div className="space-y-4 text-xs">
            <div className="space-y-2">
              {invoice.audit_events.map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                        {ev.event_type}
                      </span>
                      <span className="font-medium text-slate-700">{ev.actor}</span>
                    </div>
                    <span className="text-[11px] text-slate-400">
                      {new Date(ev.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="mt-1 text-slate-800">{ev.summary}</div>
                  {ev.details_json && (
                    <details className="mt-1.5">
                      <summary className="cursor-pointer text-[11px] text-indigo-600 hover:underline">
                        View details / diffs
                      </summary>
                      <pre className="mt-1 overflow-x-auto rounded bg-slate-900 p-2 font-mono text-[10px] text-slate-100">
                        {JSON.stringify(ev.details_json, null, 2)}
                      </pre>
                    </details>
                  )}
                </div>
              ))}
            </div>

            {invoice.ai_raw_json && (
              <div className="rounded-lg border border-slate-200">
                <button
                  type="button"
                  onClick={() => setShowRawAiJson((v) => !v)}
                  className="flex w-full items-center justify-between px-3 py-2 font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <span>Immutable Raw AI Extraction Snapshot</span>
                  {showRawAiJson ? (
                    <ChevronUp className="h-4 w-4" />
                  ) : (
                    <ChevronDown className="h-4 w-4" />
                  )}
                </button>
                {showRawAiJson && (
                  <pre className="max-h-80 overflow-auto border-t border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                    {JSON.stringify(invoice.ai_raw_json, null, 2)}
                  </pre>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
