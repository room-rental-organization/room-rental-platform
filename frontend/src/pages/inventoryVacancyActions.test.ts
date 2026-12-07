import { describe, expect, it } from "vitest";

import { ApiError, type InventoryRoomRead, type RoomRentalState } from "../api";
import { canCreateQuickVacancy, roomVacancyAction, vacancyError } from "./inventoryVacancyActions";
import { draftListingId, matchFocusedVacancyPath } from "./inventoryRoutes";

const savedRoom: InventoryRoomRead = {
  rentable_space_id: 5, property_id: 7, name: "Garden room", kind: "unit", space_key: "garden",
  listing_id: 9, archived_at: null, created_at: "2026-12-07T00:00:00", updated_at: "2026-12-07T00:00:00",
  row_version: 1, membership_state: "confirmed",
  rental_state: {
    as_of_date: "2026-12-07", listing_status: "active", active_vacancy: null,
    current_occupancy: false, future_occupancy: false, reconciliation_required: false, reconciliation_reasons: [],
  },
};

function room(changes: Partial<InventoryRoomRead> = {}, state: Partial<RoomRentalState> = {}): InventoryRoomRead {
  return { ...savedRoom, ...changes, rental_state: { ...savedRoom.rental_state, ...state } };
}

describe("quick vacancy suggestions", () => {
  it("offers upcoming vacancy creation for a room with current or future occupancy", () => {
    for (const occupancy of [{ current_occupancy: true }, { future_occupancy: true }, { current_occupancy: true, future_occupancy: true }]) {
      const target = room({}, occupancy);
      expect(canCreateQuickVacancy(target, true)).toBe(true);
      expect(roomVacancyAction(target, true)).toEqual({ kind: "create", label: "Create vacancy" });
    }
  });

  it("links unadvertised rooms to the existing listing editor and drafts to their existing edit form", () => {
    expect(roomVacancyAction(room({ listing_id: null }, { listing_status: null }), true))
      .toEqual({ kind: "link", label: "Create advertisement", href: "/landlord/rooms/new/5" });
    expect(roomVacancyAction(room({}, { listing_status: "draft" }), true))
      .toEqual({ kind: "link", label: "Continue draft", href: "/landlord/rooms/drafts/9" });
    expect(draftListingId("/landlord/rooms/drafts/9")).toBe(9);
    expect(draftListingId("/landlord/rooms/drafts/0")).toBeNull();
    expect(roomVacancyAction(room({}, { listing_status: "pending" }), true))
      .toEqual({ kind: "link", label: "Review listing status", href: "/landlord/rooms#landlord-listing-9" });
  });

  it.each([
    ["upcoming", "Manage upcoming vacancy"],
    ["open", "Manage open vacancy"],
    ["paused", "Review paused vacancy"],
  ] as const)("opens the existing focused vacancy workflow for %s", (status, label) => {
    const target = room({}, {
      active_vacancy: { vacancy_id: 14, status, availability_date: "2026-12-16", expires_at: null },
    });
    const action = roomVacancyAction(target, true);
    expect(canCreateQuickVacancy(target, true)).toBe(false);
    expect(action).toEqual({ kind: "link", label, href: "/landlord/vacancies/14/from-property/7" });
    if (action.kind === "link") expect(matchFocusedVacancyPath(action.href)).toEqual({ vacancyId: 14, propertyId: 7 });
    expect(matchFocusedVacancyPath("/landlord/vacancies/14/from-property/0")).toBeNull();
  });

  it.each([
    [room({ archived_at: "2026-12-07" }), true, "View listing"],
    [room(), false, "View listing"],
    [room({ membership_state: "provisional", property_id: null }), true, "Assign to property"],
    [room({}, { reconciliation_required: true }), true, "Review rental records"],
    [room({}, { current_occupancy: null }), true, "Review rental records"],
    [room({}, { future_occupancy: null }), true, "Review rental records"],
  ] as const)("keeps unsafe or unknown states in existing review flows %#", (target, active, label) => {
    expect(canCreateQuickVacancy(target, active)).toBe(false);
    expect(roomVacancyAction(target, active)).toMatchObject({ kind: "link", label });
  });

  it("keeps network errors recoverable and preserves a server transition conflict", () => {
    expect(vacancyError(new TypeError("Failed to fetch"))).toContain("Check the latest vacancy state");
    expect(vacancyError(new ApiError("The room already has an active vacancy.", 409)))
      .toBe("The room already has an active vacancy.");
    expect(vacancyError(new ApiError("Bad owner", 403))).toContain("permission");
  });
});

