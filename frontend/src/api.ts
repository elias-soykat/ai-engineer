import type {
  AccountingLedgerRecord,
  HealthStatus,
  InvoiceDetail,
  InvoiceLine,
  InvoiceSummary,
  PartnerInfo,
} from "./types";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data as T;
}

export const api = {
  getHealth: () => requestJson<HealthStatus>("/api/health"),
  getPartners: () => requestJson<PartnerInfo[]>("/api/partners"),
  getAccountingInvoices: () =>
    requestJson<{ invoices: AccountingLedgerRecord[] }>("/api/accounting/invoices"),
  listInvoices: (status?: string) =>
    requestJson<InvoiceSummary[]>(
      status ? `/api/invoices?status=${encodeURIComponent(status)}` : "/api/invoices"
    ),
  getInvoice: (id: string) => requestJson<InvoiceDetail>(`/api/invoices/${id}`),
  uploadInvoices: async (files: FileList | File[]) => {
    const form = new FormData();
    for (const f of Array.from(files)) {
      form.append("files", f);
    }
    return requestJson<InvoiceDetail[]>("/api/invoices/upload", {
      method: "POST",
      body: form,
    });
  },
  importSamples: (skipExisting = true) =>
    requestJson<InvoiceDetail[]>(`/api/invoices/import-samples?skip_existing=${skipExisting}`, {
      method: "POST",
    }),
  updateInvoice: (
    id: string,
    payload: {
      partner_code?: string | null;
      invoice_number?: string | null;
      issue_date?: string | null;
      due_date?: string | null;
      currency?: string;
      bank_details_raw?: string | null;
      review_note?: string | null;
      lines?: Array<{
        description: string | null;
        quantity: number | null;
        unit: string | null;
        unit_price: number | null;
        amount: number | null;
        tax_code: string | null;
      }>;
      actor?: string;
    }
  ) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  reprocessInvoice: (id: string) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/reprocess`, { method: "POST" }),
  revalidateInvoice: (id: string) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/revalidate`, { method: "POST" }),
  approveInvoice: (id: string, reviewNote?: string, acknowledgeWarnings = true) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: "accounting-staff",
        review_note: reviewNote ?? null,
        acknowledge_warnings: acknowledgeWarnings,
      }),
    }),
  rejectInvoice: (id: string, reason: string) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: "accounting-staff", reason }),
    }),
  registerInvoice: (id: string) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/register`, { method: "POST" }),
  approveAndRegister: (id: string, reviewNote?: string, acknowledgeWarnings = true) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/approve-and-register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: "accounting-staff",
        review_note: reviewNote ?? null,
        acknowledge_warnings: acknowledgeWarnings,
      }),
    }),
  reconcileRegistration: (id: string) =>
    requestJson<InvoiceDetail>(`/api/invoices/${id}/reconcile`, { method: "POST" }),
  deleteInvoice: (id: string) =>
    requestJson<{ deleted: string }>(`/api/invoices/${id}`, { method: "DELETE" }),
};

export function toEditableLines(lines: InvoiceLine[]) {
  return lines.map((l) => ({ ...l }));
}
