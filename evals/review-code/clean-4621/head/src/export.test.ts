import assert from "node:assert/strict"
import { test } from "node:test"
import { buildExportFile, toCsv } from "./export.ts"

test("toCsv writes a header and one line per row", () => {
  assert.equal(toCsv([{ amount: 10, currency: "EUR" }, { amount: 20, currency: "USD" }]), "amount,currency\n10,EUR\n20,USD")
})

test("toCsv writes only the header when there are no rows", () => {
  assert.equal(toCsv([]), "amount,currency")
})

for (const [name, currency, field] of [
  ["a comma", "USD, x", '"USD, x"'],
  ["a quote", 'US"D', '"US""D"'],
  ["a carriage return", "USD\rx", '"USD\rx"'],
  ["a line feed", "USD\nx", '"USD\nx"'],
]) {
  test(`toCsv quotes a field that holds ${name}`, () => {
    assert.equal(toCsv([{ amount: 10, currency }]), `amount,currency\n10,${field}`)
  })
}

test("buildExportFile names the file after the full date range", () => {
  assert.deepEqual(buildExportFile("2026-01-01", "2026-01-15", [{ amount: 10, currency: "EUR" }]), {
    fileName: "top-ups-2026-01-01-2026-01-15.csv",
    body: "amount,currency\n10,EUR",
  })
})
