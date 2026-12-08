import { describe, expect, it } from "vitest";
import { accommodationDate, marketplaceEmptyMessage, roomTypeLabel } from "./accommodationPresentation";

describe("marketplace display values", () => {
  it("does not report an exhausted search while more records are available", () => {
    expect(marketplaceEmptyMessage(true, true)).toContain("loaded so far");
    expect(marketplaceEmptyMessage(true, false)).toContain("More rooms are available");
    expect(marketplaceEmptyMessage(false, true)).toContain("completed search");
    expect(marketplaceEmptyMessage(false, false)).toContain("No public rooms");
  });

  it("formats advertised dates without rollover and formats room enums", () => {
    expect(accommodationDate("2026-12-08")).toBe("08 Dec 2026");
    expect(accommodationDate("2026-02-30")).toBeNull();
    expect(accommodationDate("2026-12-08T00:00:00Z")).toBeNull();
    expect(roomTypeLabel("single_room")).toBe("Single room");
    expect(roomTypeLabel("self_contained")).toBe("Self-contained");
  });
});
