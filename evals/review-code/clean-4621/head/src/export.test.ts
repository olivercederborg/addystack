import { expect, test } from "vitest"
import { downloadExport, toCsv } from "./export"

test("toCsv writes a header and one line per row", () => {
  expect(toCsv([{ amount: 10, currency: "EUR" }])).toBe("amount,currency\n10,EUR")
})

test("toCsv writes only the header when there are no rows", () => {
  expect(toCsv([])).toBe("amount,currency")
})

test("toCsv quotes a field that holds a comma or a quote", () => {
  expect(toCsv([{ amount: 10, currency: 'US "D", x' }])).toBe('amount,currency\n10,"US ""D"", x"')
})

test("downloadExport names the file after the full date range", () => {
  expect(downloadExport("2026-01-01", "2026-01-15", [{ amount: 10, currency: "EUR" }])).toEqual({
    fileName: "top-ups-2026-01-01-2026-01-15.csv",
    body: "amount,currency\n10,EUR",
  })
})
