import type { InvoiceLine } from "../types";

const TAX_RATES: Record<string, number> = {
  T10: 0.1,
  T08: 0.08,
};

export interface LiveTotals {
  subtotal: number;
  taxAmount: number;
  totalAmount: number;
  breakdown: Record<string, { subtotal: number; tax: number }>;
}

/**
 * Mirrors accounting_api.py tax rounding:
 * summed per tax code, multiplied by rate, floored to integer JPY.
 */
export function computeInvoiceTotals(lines: InvoiceLine[]): LiveTotals {
  let subtotal = 0;
  const subtotalByCode: Record<string, number> = {};

  for (const line of lines) {
    if (typeof line.amount === "number" && Number.isFinite(line.amount)) {
      subtotal += line.amount;
      if (line.tax_code && line.tax_code in TAX_RATES) {
        subtotalByCode[line.tax_code] = (subtotalByCode[line.tax_code] ?? 0) + line.amount;
      }
    }
  }

  const breakdown: Record<string, { subtotal: number; tax: number }> = {};
  let taxAmount = 0;
  for (const code of Object.keys(subtotalByCode).sort()) {
    const codeSubtotal = subtotalByCode[code];
    const tax = Math.floor(codeSubtotal * TAX_RATES[code]);
    breakdown[code] = { subtotal: codeSubtotal, tax };
    taxAmount += tax;
  }

  return {
    subtotal,
    taxAmount,
    totalAmount: subtotal + taxAmount,
    breakdown,
  };
}

export function formatJPY(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return `¥${value.toLocaleString("en-US")}`;
}
