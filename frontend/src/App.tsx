import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  FolderInput,
  Loader2,
  Upload,
} from "lucide-react";
import { api } from "./api";
import { AccountingLedgerModal } from "./components/AccountingLedgerModal";
import { DocumentViewer } from "./components/DocumentViewer";
import { InvoiceListSidebar } from "./components/InvoiceListSidebar";
import { ReviewWorkbench } from "./components/ReviewWorkbench";
import { WorkspaceSkeleton } from "./components/Skeletons";
import type {
  AccountingLedgerRecord,
  HealthStatus,
  InvoiceDetail,
  InvoiceSummary,
  PartnerInfo,
} from "./types";

export function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [partners, setPartners] = useState<PartnerInfo[]>([]);
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedInvoice, setSelectedInvoice] = useState<InvoiceDetail | null>(null);
  const [filterStatus, setFilterStatus] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [banner, setBanner] = useState<{ type: "error" | "success"; text: string } | null>(null);
  const [ledgerOpen, setLedgerOpen] = useState(false);
  const [ledgerRecords, setLedgerRecords] = useState<AccountingLedgerRecord[]>([]);
  const [ledgerLoading, setLedgerLoading] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const refreshAll = useCallback(async (keepSelectedId?: string | null) => {
    const [h, list] = await Promise.all([api.getHealth(), api.listInvoices()]);
    setHealth(h);
    setInvoices(list);

    try {
      const p = await api.getPartners();
      setPartners(p);
    } catch {
      // Accounting API may be offline; keep existing partners if any
    }

    const targetId = keepSelectedId ?? list[0]?.id ?? null;
    if (targetId && list.some((i) => i.id === targetId)) {
      setSelectedId(targetId);
      const detail = await api.getInvoice(targetId);
      setSelectedInvoice(detail);
    } else if (list.length > 0) {
      setSelectedId(list[0].id);
      const detail = await api.getInvoice(list[0].id);
      setSelectedInvoice(detail);
    } else {
      setSelectedId(null);
      setSelectedInvoice(null);
    }
  }, []);

  useEffect(() => {
    refreshAll()
      .catch((err) =>
        setBanner({ type: "error", text: err instanceof Error ? err.message : String(err) })
      )
      .finally(() => setInitialLoading(false));
  }, [refreshAll]);

  const handleSelectInvoice = async (id: string) => {
    setSelectedId(id);
    setLoadingDetail(true);
    try {
      const detail = await api.getInvoice(id);
      setSelectedInvoice(detail);
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setBusyAction("upload");
    setBanner(null);
    try {
      const created = await api.uploadInvoices(files);
      await refreshAll(created[0]?.id);
      setBanner({
        type: "success",
        text: `Processed ${created.length} invoice file(s).`,
      });
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyAction(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleImportSamples = async () => {
    setBusyAction("import_samples");
    setBanner(null);
    try {
      const imported = await api.importSamples(true);
      await refreshAll(imported[0]?.id);
      setBanner({
        type: "success",
        text:
          imported.length > 0
            ? `Imported and processed ${imported.length} sample invoice(s).`
            : "All 12 sample invoices are already in the queue.",
      });
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyAction(null);
    }
  };

  const openLedger = async () => {
    setLedgerOpen(true);
    setLedgerLoading(true);
    try {
      const res = await api.getAccountingInvoices();
      setLedgerRecords(res.invoices);
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setLedgerLoading(false);
    }
  };

  const runInvoiceAction = async (
    actionName: string,
    fn: (id: string) => Promise<InvoiceDetail>,
    successMsg?: string
  ) => {
    if (!selectedId) return;
    setBusyAction(actionName);
    setBanner(null);
    try {
      const updated = await fn(selectedId);
      setSelectedInvoice(updated);
      const [h, list] = await Promise.all([api.getHealth(), api.listInvoices()]);
      setHealth(h);
      setInvoices(list);
      if (successMsg) setBanner({ type: "success", text: successMsg });
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyAction(null);
    }
  };

  const totalCost = invoices.reduce((acc, i) => acc + (i.ai_estimated_cost_usd ?? 0), 0);
  const registeredCount = invoices.filter((i) => i.status === "registered").length;
  const rejectedCount = invoices.filter((i) => i.status === "rejected").length;
  const needsReviewCount = invoices.filter((i) =>
    ["needs_review", "failed", "registration_failed", "registration_uncertain"].includes(i.status)
  ).length;
  const readyCount = invoices.filter((i) =>
    ["ready_for_approval", "approved"].includes(i.status)
  ).length;
  const ledgerMismatch =
    Boolean(health?.accounting_api.reachable) &&
    (health?.accounting_api.registered_invoices ?? 0) !== registeredCount;

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-50">
      {/* Top Navbar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <FileSpreadsheet className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-slate-900">
              Sample Trading Co. · Invoice Intake Automation
            </h1>
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
              {initialLoading ? (
                <span className="inline-block h-3.5 w-56 animate-pulse rounded bg-slate-200" />
              ) : (
                <>
                  <span>Queue: {invoices.length}</span>
                  <span className="text-amber-700 font-medium">Review: {needsReviewCount}</span>
                  <span className="text-indigo-700 font-medium">Ready/Approved: {readyCount}</span>
                  <span className="text-emerald-700 font-medium">Registered: {registeredCount}</span>
                  <span className="text-slate-600 font-medium">Rejected: {rejectedCount}</span>
                  <span>AI Cost: ${totalCost.toFixed(4)}</span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {health && (
            <>
              <span
                title={
                  ledgerMismatch
                    ? `Accounting API (in-memory) currently holds ${health.accounting_api.registered_invoices ?? 0} invoice(s), while local queue shows ${registeredCount} registered.`
                    : undefined
                }
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${
                  !health.accounting_api.reachable
                    ? "border-rose-200 bg-rose-50 text-rose-700"
                    : ledgerMismatch
                      ? "border-amber-200 bg-amber-50 text-amber-800"
                      : "border-emerald-200 bg-emerald-50 text-emerald-700"
                }`}
              >
                <Database className="h-3.5 w-3.5" />
                Accounting API:{" "}
                {health.accounting_api.reachable
                  ? `Online (${health.accounting_api.registered_invoices ?? 0})`
                  : "Offline"}
              </span>

              {!health.openai_configured && (
                <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800">
                  OpenAI Key Missing
                </span>
              )}
            </>
          )}

          <button
            onClick={openLedger}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <BookOpen className="h-3.5 w-3.5" />
            Accounting Ledger
          </button>

          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.jpg,.jpeg,.png,.webp"
            onChange={(e) => handleUploadFiles(e.target.files)}
            className="hidden"
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {busyAction === "upload" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Upload className="h-3.5 w-3.5" />
            )}
            Upload Invoices
          </button>
        </div>
      </header>

      {/* Notification Banner */}
      {banner && (
        <div
          className={`flex items-center justify-between px-5 py-2 text-xs font-medium ${
            banner.type === "error"
              ? "bg-rose-600 text-white"
              : "bg-emerald-600 text-white"
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.type === "error" ? (
              <AlertCircle className="h-4 w-4" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
            <span>{banner.text}</span>
          </div>
          <button onClick={() => setBanner(null)} className="underline opacity-90 hover:opacity-100">
            Dismiss
          </button>
        </div>
      )}

      {/* Main 3-Pane Workspace */}
      <main className="flex min-h-0 flex-1 overflow-hidden">
        <InvoiceListSidebar
          invoices={invoices}
          loading={initialLoading}
          selectedId={selectedId}
          onSelect={handleSelectInvoice}
          filterStatus={filterStatus}
          onFilterStatusChange={setFilterStatus}
          searchQuery={searchQuery}
          onSearchQueryChange={setSearchQuery}
        />

        {initialLoading || busyAction === "import_samples" || (busyAction === "upload" && !selectedInvoice) ? (
          <WorkspaceSkeleton />
        ) : selectedInvoice ? (
          <div
            className={`flex min-w-0 flex-1 transition-opacity duration-150 ${
              loadingDetail ? "opacity-65 pointer-events-none" : "opacity-100"
            }`}
          >
            <DocumentViewer invoice={selectedInvoice} />
            <ReviewWorkbench
              invoice={selectedInvoice}
              partners={partners}
              busyAction={busyAction}
              onSaveEdits={(payload) =>
                runInvoiceAction(
                  "save",
                  (id) => api.updateInvoice(id, payload),
                  "Saved edits and re-ran deterministic validation."
                )
              }
              onApprove={(note) =>
                runInvoiceAction(
                  "approve",
                  (id) => api.approveInvoice(id, note),
                  "Invoice approved for accounting registration."
                )
              }
              onApproveAndRegister={(note) =>
                runInvoiceAction(
                  "approve_register",
                  (id) => api.approveAndRegister(id, note),
                  "Invoice approved and submitted to Accounting API."
                )
              }
              onRegister={() =>
                runInvoiceAction(
                  "register",
                  (id) => api.registerInvoice(id),
                  "Registration request completed."
                )
              }
              onReconcile={() =>
                runInvoiceAction(
                  "reconcile",
                  (id) => api.reconcileRegistration(id),
                  "Reconciled status against Accounting API."
                )
              }
              onReject={(reason) =>
                runInvoiceAction(
                  "reject",
                  (id) => api.rejectInvoice(id, reason),
                  "Invoice rejected."
                )
              }
              onReprocess={() =>
                runInvoiceAction(
                  "reprocess",
                  (id) => api.reprocessInvoice(id),
                  "Re-ran AI extraction and validation."
                )
              }
            />
          </div>
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center p-10 text-center">
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 max-w-md shadow-xs">
              <FileSpreadsheet className="mx-auto h-10 w-10 text-indigo-500" />
              <h2 className="mt-3 text-base font-semibold text-slate-900">
                No invoices imported yet
              </h2>
              <p className="mt-1.5 text-sm text-slate-500">
                Upload PDF or scanned JPG invoices, or click <strong>Import 12 Samples</strong> to
                run the intake pipeline on the client&apos;s two-month batch.
              </p>
              <div className="mt-5 flex justify-center gap-2.5">
                <button
                  onClick={handleImportSamples}
                  disabled={busyAction !== null}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  <FolderInput className="h-4 w-4" />
                  Import 12 Samples
                </button>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={busyAction !== null}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Upload className="h-4 w-4" />
                  Upload File
                </button>
              </div>
            </div>
          </div>
        )}
      </main>

      <AccountingLedgerModal
        open={ledgerOpen}
        onClose={() => setLedgerOpen(false)}
        records={ledgerRecords}
        loading={ledgerLoading}
      />
    </div>
  );
}

export default App;
