import { describe, expect, it } from "vitest";
import { computeInvoiceTotals } from "./calculations";

describe("computeInvoiceTotals", () => {
  it("calculates mixed 10% and 8% taxes per code with floor rounding", () => {
    const totals = computeInvoiceTotals([
      {
        line_index: 0,
        description: "Coffee beans",
        quantity: 24,
        unit: "袋",
        unit_price: 2800,
        amount: 67200,
        tax_code: "T08",
      },
      {
        line_index: 1,
        description: "Paper cups",
        quantity: 30,
        unit: "箱",
        unit_price: 1200,
        amount: 36000,
        tax_code: "T10",
      },
      {
        line_index: 2,
        description: "Water",
        quantity: 48,
        unit: "本",
        unit_price: 180,
        amount: 8640,
        tax_code: "T08",
      },
      {
        line_index: 3,
        description: "Delivery",
        quantity: null,
        unit: "式",
        unit_price: null,
        amount: 3500,
        tax_code: "T10",
      },
    ]);

    expect(totals.subtotal).toBe(115340);
    expect(totals.breakdown.T10).toEqual({ subtotal: 39500, tax: 3950 });
    expect(totals.breakdown.T08).toEqual({ subtotal: 75840, tax: 6067 });
    expect(totals.taxAmount).toBe(10017);
    expect(totals.totalAmount).toBe(125357);
  });

  it("handles negative discount lines", () => {
    const totals = computeInvoiceTotals([
      {
        line_index: 0,
        description: "System upgrade",
        quantity: null,
        unit: "式",
        unit_price: null,
        amount: 450000,
        tax_code: "T10",
      },
      {
        line_index: 1,
        description: "Licenses",
        quantity: 5,
        unit: "本",
        unit_price: 24000,
        amount: 120000,
        tax_code: "T10",
      },
      {
        line_index: 2,
        description: "値引き",
        quantity: null,
        unit: "式",
        unit_price: null,
        amount: -30000,
        tax_code: "T10",
      },
    ]);

    expect(totals.subtotal).toBe(540000);
    expect(totals.taxAmount).toBe(54000);
    expect(totals.totalAmount).toBe(594000);
  });
});
