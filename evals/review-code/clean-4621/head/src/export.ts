export type Row = { amount: number; currency: string }

export const exportRows = (topUps: Row[]) => topUps.map((t) => ({ amount: t.amount, currency: t.currency }))

// Quotes a field that holds a comma, a quote, or a line break, as RFC 4180 does.
const csvField = (value: string | number) => {
  const text = String(value)
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

export const toCsv = (rows: Row[]) =>
  ["amount,currency", ...rows.map((r) => `${csvField(r.amount)},${csvField(r.currency)}`)].join("\n")

// Names the download after the export's date range, both YYYY-MM-DD.
const fileName = (from: string, to: string) => `top-ups-${from}-${to}.csv`

export const downloadExport = (from: string, to: string, topUps: Row[]) => ({
  fileName: fileName(from, to),
  body: toCsv(exportRows(topUps)),
})
