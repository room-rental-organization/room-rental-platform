export type AdminAnalyticsCsvRow = {
  section: string;
  metric: string;
  value: string | number | boolean | null;
  definition: string;
};

function escapeCsvCell(value: string | number | boolean | null): string {
  const text = value === null ? "Unavailable" : String(value);
  const safeText =
    typeof value === "string" && /^[\s]*[=+\-@]/.test(text)
      ? `'${text}`
      : text;
  return `"${safeText.replaceAll('"', '""')}"`;
}

export function buildAdminAnalyticsCsv(
  rows: readonly AdminAnalyticsCsvRow[],
): string {
  const header = ["Section", "Metric", "Value", "Definition"];
  return [header, ...rows.map((row) => [
    row.section,
    row.metric,
    row.value,
    row.definition,
  ])]
    .map((cells) => cells.map(escapeCsvCell).join(","))
    .join("\r\n");
}
