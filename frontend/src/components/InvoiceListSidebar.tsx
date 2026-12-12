import { Copy, FileText, PenTool, Search } from "lucide-react";
import type { InvoiceSummary } from "../types";
import { formatJPY } from "../utils/calculations";
import { SidebarSkeleton } from "./Skeletons";
import { StatusBadge } from "./StatusBadge";

interface Props {
  invoices: InvoiceSummary[];
  loading?: boolean;
  selectedId: string | null;
  onSelect: (id: string) => void;
  filterStatus: string;
  onFilterStatusChange: (status: string) => void;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
}

const FILTER_TABS = [
  { key: "all", label: "All" },
  { key: "needs_review", label: "Review" },
  { key: "ready_for_approval", label: "Ready" },
  { key: "approved", label: "Approved" },
  { key: "registered", label: "Registered" },
  { key: "rejected", label: "Rejected" },
];

export function InvoiceListSidebar({
  invoices,
  loading = false,
  selectedId,
  onSelect,
  filterStatus,
  onFilterStatusChange,
  searchQuery,
  onSearchQueryChange,
}: Props) {
  const filtered = invoices.filter((inv) => {
    if (filterStatus !== "all") {
      if (filterStatus === "needs_review") {
        if (
          !["needs_review", "failed", "registration_failed", "registration_uncertain"].includes(
            inv.status
          )
        ) {
          return false;
        }
      } else if (inv.status !== filterStatus) {
        return false;
      }
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const haystack = [
        inv.source_filename,
        inv.supplier_name_extracted,
        inv.partner_name,
        inv.invoice_number,
        inv.accounting_id,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    }
    return true;
  });

  return (
    <aside className="flex h-full w-80 shrink-0 flex-col border-r border-slate-200 bg-white">
      <div className="border-b border-slate-200 p-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            placeholder="Search filename, supplier, #..."
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
          />
        </div>
        <div className="mt-2.5 flex flex-wrap gap-1">
          {FILTER_TABS.map((tab) => (
            <button
              key={tab.key}
              onClick={() => onFilterStatusChange(tab.key)}
              className={`rounded-md px-2 py-1 text-xs font-medium transition ${
                filterStatus === tab.key
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
        {loading ? (
          <SidebarSkeleton />
        ) : filtered.length === 0 ? (
          <div className="p-6 text-center text-sm text-slate-500">
            No invoices match the current filter.
          </div>
        ) : (
          filtered.map((inv) => {
            const isSelected = inv.id === selectedId;
            return (
              <button
                key={inv.id}
                onClick={() => onSelect(inv.id)}
                className={`w-full p-3 text-left transition ${
                  isSelected
                    ? "bg-indigo-50/80 border-l-4 border-l-indigo-600"
                    : "hover:bg-slate-50 border-l-4 border-l-transparent"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    <span className="truncate text-xs font-semibold text-slate-700">
                      {inv.source_filename}
                    </span>
                  </div>
                  <StatusBadge status={inv.status} />
                </div>

                <div className="mt-1.5 truncate text-sm font-medium text-slate-900">
                  {inv.partner_name || inv.supplier_name_extracted || "Unknown Supplier"}
                </div>

                <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
                  <span className="font-mono">{inv.invoice_number || "No Invoice #"}</span>
                  <span className="font-semibold text-slate-800">
                    {formatJPY(inv.computed_total_amount ?? inv.printed_total_amount)}
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {inv.error_count > 0 && (
                    <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                      {inv.error_count} error{inv.error_count > 1 ? "s" : ""}
                    </span>
                  )}
                  {inv.warning_count > 0 && (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                      {inv.warning_count} warn
                    </span>
                  )}
                  {inv.is_duplicate && (
                    <span className="inline-flex items-center gap-0.5 rounded bg-rose-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                      <Copy className="h-2.5 w-2.5" />
                      DUP
                    </span>
                  )}
                  {(inv.has_handwriting || inv.has_bank_detail_alteration) && (
                    <span
                      className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                        inv.has_bank_detail_alteration
                          ? "bg-orange-100 text-orange-800"
                          : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      <PenTool className="h-2.5 w-2.5" />
                      {inv.has_bank_detail_alteration ? "Bank Edit" : "Note"}
                    </span>
                  )}
                  {inv.accounting_id && (
                    <span className="ml-auto font-mono text-[10px] font-semibold text-emerald-700">
                      {inv.accounting_id}
                    </span>
                  )}
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
