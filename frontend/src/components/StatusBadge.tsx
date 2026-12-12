import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileWarning,
  HelpCircle,
  Loader2,
  ShieldAlert,
  XCircle,
} from "lucide-react";

const STATUS_STYLES: Record<
  string,
  { label: string; classes: string; icon: typeof CheckCircle2 }
> = {
  uploaded: {
    label: "Uploaded",
    classes: "bg-slate-100 text-slate-700 border-slate-200",
    icon: Clock,
  },
  processing: {
    label: "Processing",
    classes: "bg-sky-50 text-sky-700 border-sky-200",
    icon: Loader2,
  },
  needs_review: {
    label: "Needs Review",
    classes: "bg-amber-50 text-amber-800 border-amber-200",
    icon: AlertTriangle,
  },
  ready_for_approval: {
    label: "Ready to Approve",
    classes: "bg-indigo-50 text-indigo-700 border-indigo-200",
    icon: CheckCircle2,
  },
  approved: {
    label: "Approved",
    classes: "bg-emerald-50 text-emerald-700 border-emerald-200",
    icon: CheckCircle2,
  },
  registering: {
    label: "Registering",
    classes: "bg-sky-50 text-sky-700 border-sky-200",
    icon: Loader2,
  },
  registered: {
    label: "Registered",
    classes: "bg-emerald-600 text-white border-emerald-700",
    icon: CheckCircle2,
  },
  registration_failed: {
    label: "API Rejected",
    classes: "bg-rose-50 text-rose-700 border-rose-200",
    icon: FileWarning,
  },
  registration_uncertain: {
    label: "Timeout / Reconcile",
    classes: "bg-orange-100 text-orange-800 border-orange-300",
    icon: HelpCircle,
  },
  rejected: {
    label: "Rejected",
    classes: "bg-slate-200 text-slate-700 border-slate-300",
    icon: XCircle,
  },
  failed: {
    label: "Extraction Failed",
    classes: "bg-rose-100 text-rose-800 border-rose-300",
    icon: ShieldAlert,
  },
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_STYLES[status] ?? {
    label: status,
    classes: "bg-slate-100 text-slate-700 border-slate-200",
    icon: Clock,
  };
  const Icon = cfg.icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${cfg.classes}`}
    >
      <Icon
        className={`h-3 w-3 ${
          status === "processing" || status === "registering" ? "animate-spin" : ""
        }`}
      />
      {cfg.label}
    </span>
  );
}

const MATCH_STYLES: Record<string, { label: string; classes: string }> = {
  exact_reg_no: {
    label: "Exact Reg No.",
    classes: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
  exact_name: {
    label: "Exact Name",
    classes: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
  exact_alias: {
    label: "Alias Match",
    classes: "bg-sky-50 text-sky-700 border-sky-200",
  },
  fuzzy_high: {
    label: "Fuzzy Match",
    classes: "bg-sky-50 text-sky-700 border-sky-200",
  },
  manual_selected: {
    label: "Manual Override",
    classes: "bg-indigo-50 text-indigo-700 border-indigo-200",
  },
  fuzzy_uncertain: {
    label: "Uncertain Match",
    classes: "bg-amber-50 text-amber-800 border-amber-200",
  },
  no_match: {
    label: "Unregistered Supplier",
    classes: "bg-rose-50 text-rose-700 border-rose-200",
  },
};

export function SupplierMatchBadge({
  status,
  score,
}: {
  status: string;
  score?: number | null;
}) {
  const cfg = MATCH_STYLES[status] ?? {
    label: status,
    classes: "bg-slate-100 text-slate-700 border-slate-200",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium ${cfg.classes}`}
    >
      {cfg.label}
      {score !== null && score !== undefined ? ` (${Math.round(score)}%)` : ""}
    </span>
  );
}
