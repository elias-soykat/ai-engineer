export function SidebarSkeleton() {
  return (
    <div className="divide-y divide-slate-100" aria-label="Loading invoices">
      {Array.from({ length: 6 }).map((_, idx) => (
        <div key={idx} className="animate-pulse p-3 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="h-3.5 w-28 rounded bg-slate-200" />
            <div className="h-5 w-20 rounded-full bg-slate-200" />
          </div>
          <div className="h-4 w-44 rounded bg-slate-200" />
          <div className="flex items-center justify-between">
            <div className="h-3 w-24 rounded bg-slate-100" />
            <div className="h-3.5 w-16 rounded bg-slate-200" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function WorkspaceSkeleton() {
  return (
    <div className="flex min-w-0 flex-1 animate-pulse" aria-label="Loading invoice workspace">
      {/* Document Viewer Skeleton */}
      <section className="flex h-full min-w-0 flex-1 flex-col border-r border-slate-200 bg-slate-100">
        <div className="flex items-center justify-between border-b border-slate-200 bg-white px-3 py-2.5">
          <div className="h-4 w-36 rounded bg-slate-200" />
          <div className="flex gap-2">
            <div className="h-6 w-20 rounded bg-slate-200" />
            <div className="h-6 w-16 rounded bg-slate-200" />
          </div>
        </div>
        <div className="flex flex-1 items-start justify-center p-6">
          <div className="h-[78%] w-[82%] max-w-xl rounded-md border border-slate-200 bg-white p-6 space-y-4">
            <div className="h-6 w-32 mx-auto rounded bg-slate-200" />
            <div className="flex justify-between pt-4">
              <div className="h-4 w-40 rounded bg-slate-200" />
              <div className="h-4 w-28 rounded bg-slate-200" />
            </div>
            <div className="h-12 w-40 rounded bg-slate-100" />
            <div className="space-y-2.5 pt-4">
              <div className="h-4 w-full rounded bg-slate-100" />
              <div className="h-4 w-full rounded bg-slate-100" />
              <div className="h-4 w-5/6 rounded bg-slate-100" />
              <div className="h-4 w-4/6 rounded bg-slate-100" />
            </div>
          </div>
        </div>
      </section>

      {/* Review Workbench Skeleton */}
      <section className="flex h-full w-[56%] min-w-[540px] flex-col bg-white">
        <div className="border-b border-slate-200 px-5 py-3.5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <div className="h-5 w-32 rounded bg-slate-200" />
                <div className="h-5 w-24 rounded-full bg-slate-200" />
              </div>
              <div className="h-3 w-40 rounded bg-slate-100" />
            </div>
            <div className="flex gap-2">
              <div className="h-8 w-24 rounded-lg bg-slate-200" />
              <div className="h-8 w-24 rounded-lg bg-slate-200" />
              <div className="h-8 w-32 rounded-lg bg-slate-200" />
            </div>
          </div>
          <div className="flex gap-5 border-t border-slate-100 pt-2.5">
            <div className="h-4 w-24 rounded bg-slate-200" />
            <div className="h-4 w-24 rounded bg-slate-100" />
            <div className="h-4 w-24 rounded bg-slate-100" />
          </div>
        </div>

        <div className="flex-1 p-5 space-y-4">
          <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 space-y-3">
            <div className="h-4 w-36 rounded bg-slate-200" />
            <div className="grid grid-cols-2 gap-3">
              <div className="h-10 rounded bg-slate-200" />
              <div className="h-10 rounded bg-slate-200" />
            </div>
          </div>
          <div className="grid grid-cols-4 gap-3">
            <div className="h-12 rounded-lg bg-slate-100" />
            <div className="h-12 rounded-lg bg-slate-100" />
            <div className="h-12 rounded-lg bg-slate-100" />
            <div className="h-12 rounded-lg bg-slate-100" />
          </div>
          <div className="rounded-xl border border-slate-200 p-4 space-y-2.5">
            <div className="h-4 w-28 rounded bg-slate-200" />
            <div className="h-8 w-full rounded bg-slate-100" />
            <div className="h-8 w-full rounded bg-slate-100" />
            <div className="h-8 w-full rounded bg-slate-100" />
          </div>
        </div>
      </section>
    </div>
  );
}

export function LedgerTableSkeleton() {
  return (
    <div className="animate-pulse space-y-2.5" aria-label="Loading accounting ledger">
      <div className="h-7 w-full rounded bg-slate-100" />
      {Array.from({ length: 4 }).map((_, idx) => (
        <div key={idx} className="h-10 w-full rounded bg-slate-100" />
      ))}
    </div>
  );
}
