const roomTypes: Record<string, string> = {
  single_room: "Single room",
  shared_room: "Shared room",
  bachelor_flat: "Bachelor flat",
  self_contained: "Self-contained",
};

const dateFormatter = new Intl.DateTimeFormat("en-ZA", {
  dateStyle: "medium", timeZone: "Africa/Johannesburg",
});

export function roomTypeLabel(value: string): string {
  return roomTypes[value] ?? (value ? value.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase()) : "Room");
}

export function accommodationDate(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(value + "T00:00:00Z");
  return Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value ? null : dateFormatter.format(date);
}

export function marketplaceEmptyMessage(hasMore: boolean, filtered: boolean): string {
  if (hasMore) return "No matches in the rooms loaded so far. More rooms are available to check.";
  return filtered ? "No rooms match these filters in the completed search." : "No public rooms are available right now.";
}
