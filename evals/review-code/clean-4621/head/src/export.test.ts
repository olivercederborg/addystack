import { expect, test } from "vitest"
import { buildExportFile, toCsv } from "./export"

test("toCsv writes a header and one line per row", () => {
  expect(toCsv([{ amount: 10, currency: "EUR" }, { amount: 20, currency: "USD" }])).toBe("amount,currency\n10,EUR\n20,USD")
})

test("toCsv writes only the header when there are no rows", () => {
  expect(toCsv([])).toBe("amount,currency")
})

test.each([
  ["a comma", "USD, x", '"USD, x"'],
  ["a quote", 'US"D', '"US""D"'],
  ["a carriage return", "USD\rx", '"USD\rx"'],
  ["a line feed", "USD\nx", '"USD\nx"'],
])("toCsv quotes a field that holds %s", (_, currency, field) => {
  expect(toCsv([{ amount: 10, currency }])).toBe(`amount,currency\n10,${field}`)
})

test("buildExportFile names the file after the full date range", () => {
  expect(buildExportFile("2026-01-01", "2026-01-15", [{ amount: 10, currency: "EUR" }])).toEqual({
    fileName: "top-ups-2026-01-01-2026-01-15.csv",
    body: "amount,currency\n10,EUR",
  })
})
