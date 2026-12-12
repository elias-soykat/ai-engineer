import { X } from "lucide-react";
import type { AccountingLedgerRecord } from "../types";
import { formatJPY } from "../utils/calculations";

interface Props {
  open: boolean;
  onClose: () => void;
  records: AccountingLedgerRecord[];
  loading: boolean;
}

export function AccountingLedgerModal({ open, onClose, records, loading }: Props) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="flex max-h-[85vh] w-full max-w-4xl flex-col rounded-xl bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Accounting System Ledger (GET /invoices)
            </h2>
            <p className="text-xs text-slate-500">
              Live records currently registered in accounting_api.py
            </p>
          </div>
          <button
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-auto p-5">
          {loading ? (
            <div className="py-12 text-center text-sm text-slate-500">Loading ledger...</div>
          ) : records.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-500">
              No invoices registered in the accounting system yet.
            </div>
          ) : (
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-3">Accounting ID</th>
                  <th className="py-2 pr-3">Partner</th>
                  <th className="py-2 pr-3">Invoice #</th>
                  <th className="py-2 pr-3">Issue Date</th>
                  <th className="py-2 pr-3">Due Date</th>
                  <th className="py-2 pr-3 text-right">Subtotal</th>
                  <th className="py-2 pr-3 text-right">Tax</th>
                  <th className="py-2 pr-3 text-right">Total</th>
                  <th className="py-2 text-right">Lines</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {records.map((rec) => (
                  <tr key={rec.accounting_id} className="hover:bg-slate-50">
                    <td className="py-2.5 pr-3 font-mono font-semibold text-emerald-700">
                      {rec.accounting_id}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-xs">{rec.partner_code}</td>
                    <td className="py-2.5 pr-3 font-mono text-xs">{rec.invoice_number}</td>
                    <td className="py-2.5 pr-3 text-xs">{rec.issue_date}</td>
                    <td className="py-2.5 pr-3 text-xs">{rec.due_date}</td>
                    <td className="py-2.5 pr-3 text-right">{formatJPY(rec.subtotal)}</td>
                    <td className="py-2.5 pr-3 text-right">{formatJPY(rec.tax_amount)}</td>
                    <td className="py-2.5 pr-3 text-right font-semibold">
                      {formatJPY(rec.total_amount)}
                    </td>
                    <td className="py-2.5 text-right text-xs text-slate-500">{rec.line_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
