import { useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileCode2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { InvoiceDetail } from "../types";

export function DocumentViewer({ invoice }: { invoice: InvoiceDetail }) {
  const [pageIdx, setPageIdx] = useState(0);
  const [zoom, setZoom] = useState(100);
  const [showTextLayer, setShowTextLayer] = useState(false);

  useEffect(() => {
    setPageIdx(0);
    setShowTextLayer(false);
  }, [invoice.id]);

  const safeIdx = Math.min(pageIdx, Math.max(0, invoice.rendered_page_urls.length - 1));
  const currentUrl = invoice.rendered_page_urls[safeIdx];

  return (
    <section className="flex h-full min-w-0 flex-1 flex-col border-r border-slate-200 bg-slate-100">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 py-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Original Document
          </span>
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-mono text-slate-600">
            {invoice.source_type}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {invoice.page_count > 1 && (
            <div className="flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-xs">
              <button
                onClick={() => setPageIdx((p) => Math.max(0, p - 1))}
                disabled={safeIdx === 0}
                className="p-0.5 text-slate-600 disabled:opacity-30"
                title="Previous page"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              <span className="px-1 font-medium text-slate-700">
                {safeIdx + 1} / {invoice.page_count}
              </span>
              <button
                onClick={() =>
                  setPageIdx((p) => Math.min(invoice.rendered_page_urls.length - 1, p + 1))
                }
                disabled={safeIdx >= invoice.rendered_page_urls.length - 1}
                className="p-0.5 text-slate-600 disabled:opacity-30"
                title="Next page"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <div className="flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-xs">
            <button
              onClick={() => setZoom((z) => Math.max(50, z - 25))}
              className="p-0.5 text-slate-600 hover:text-slate-900"
              title="Zoom out"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => setZoom(100)}
              className="min-w-[3rem] text-center font-medium text-slate-700"
            >
              {zoom}%
            </button>
            <button
              onClick={() => setZoom((z) => Math.min(225, z + 25))}
              className="p-0.5 text-slate-600 hover:text-slate-900"
              title="Zoom in"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
          </div>

          {invoice.extracted_text && (
            <button
              onClick={() => setShowTextLayer((v) => !v)}
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium ${
                showTextLayer
                  ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
              title="Toggle embedded PDF text layer"
            >
              <FileCode2 className="h-3.5 w-3.5" />
              Text Layer
            </button>
          )}

          <a
            href={invoice.original_file_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" />
            Original
          </a>
        </div>
      </div>

      {showTextLayer && invoice.extracted_text && (
        <div className="max-h-56 overflow-y-auto border-b border-slate-200 bg-slate-900 p-3 font-mono text-xs text-slate-100 whitespace-pre-wrap">
          {invoice.extracted_text}
        </div>
      )}

      <div className="flex-1 overflow-auto p-4">
        {currentUrl ? (
          <div className="flex justify-center">
            <img
              src={currentUrl}
              alt={`${invoice.source_filename} page ${safeIdx + 1}`}
              style={{ width: `${zoom}%`, maxWidth: zoom === 100 ? "100%" : "none" }}
              className="rounded-md border border-slate-300 bg-white shadow-sm"
            />
          </div>
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-slate-500">
            No preview image available.
          </div>
        )}
      </div>
    </section>
  );
}
