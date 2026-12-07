import { describe, expect, it } from "vitest";

import { ApiError, type InventoryRoom } from "../api";
import type { Listing } from "../types/listing";
import { isEligibleAdvertisementRoom, projectAdvertisementSource, requiresAdvertisementVerification } from "./advertisementDuplication";
import {
  duplicateAdvertisementPath, duplicateTargetPath, matchDuplicateAdvertisement, matchInventoryPath, registerSimilarRoomPath,
} from "./inventoryRoutes";

const listing: Listing = {
  listing_id: 41, status: "draft", title: "Original advertisement", description: "Furnished with a shared kitchen",
  area_id: 5, area_name: "Source area", room_type: "single_room", monthly_rent: "2100.00", deposit_amount: 0,
  address: "Source-only address", date_available: "2026-12-20", availability_status: "occupied",
  latitude: -26.12, longitude: 28.03, google_place_id: "source-place", has_map_location: true,
  created_at: "2026-12-07T10:00:00Z",
  photos: [{ photo_id: 21, url: "https://example.test/source.jpg", uploaded_at: "2026-12-07T10:00:00Z" }],
  amenities: ["Wi-Fi", "Unsupported amenity", "Wi-Fi"],
};

const room: InventoryRoom = {
  rentable_space_id: 18, property_id: 3, name: "Target room", kind: "unit", space_key: "target-room",
  listing_id: null, archived_at: null, created_at: listing.created_at, updated_at: listing.created_at,
  row_version: 1, membership_state: "confirmed",
};

describe("single-room advertisement duplication", () => {
  it.each(["draft", "active"])("allows an owned %s source without requiring any inventory link", (status) => {
    expect(projectAdvertisementSource({ ...listing, status })).toEqual({
      id: 41, label: "Original advertisement", status,
      suggestions: {
        description: "Furnished with a shared kitchen", roomType: "single_room",
        monthlyRent: "2100.00", depositAmount: "0", amenities: ["Wi-Fi"],
      },
    });
  });

  it.each(["closed", "pending", "taken", "removed", "expired"])("excludes a %s source", (status) => {
    expect(projectAdvertisementSource({ ...listing, status })).toBeNull();
  });

  it("keeps empty amenities and does not mutate the source values", () => {
    const original = { ...listing, amenities: [] };
    const projected = projectAdvertisementSource(original);
    expect(projected?.suggestions.amenities).toEqual([]);
    projected?.suggestions.amenities.push("Laundry");
    expect(original.amenities).toEqual([]);
    expect(projectAdvertisementSource({ ...original, room_type: "unknown" })?.suggestions.roomType).toBe("");
  });

  it("only offers the action for an active, confirmed, unlinked room", () => {
    expect(isEligibleAdvertisementRoom(room)).toBe(true);
    expect(isEligibleAdvertisementRoom({ ...room, listing_id: 22 })).toBe(false);
    expect(isEligibleAdvertisementRoom({ ...room, archived_at: listing.created_at })).toBe(false);
    expect(isEligibleAdvertisementRoom({ ...room, membership_state: "provisional", property_id: null })).toBe(false);
  });

  it("parses entry points while retaining separate ordinary registration and advertising routes", () => {
    expect(matchDuplicateAdvertisement(duplicateAdvertisementPath(18))).toEqual({ roomId: 18 });
    expect(matchDuplicateAdvertisement(duplicateAdvertisementPath(18, 41))).toEqual({ roomId: 18, sourceId: 41 });
    expect(matchDuplicateAdvertisement("/landlord/rooms/new/0/duplicate")).toBeNull();
    expect(matchDuplicateAdvertisement("/landlord/rooms/new/18/duplicate/0")).toBeNull();
    expect(matchDuplicateAdvertisement("/landlord/rooms/new/18")).toBeNull();
    expect(matchInventoryPath(duplicateTargetPath(41))).toEqual({ kind: "duplicate-target", sourceId: 41 });
    expect(matchInventoryPath(registerSimilarRoomPath(3))).toEqual({ kind: "room-new", propertyId: 3, similar: true });
    expect(matchInventoryPath("/landlord/properties/3/rooms/new")).toEqual({ kind: "room-new", propertyId: 3 });
  });

  it.each([408, 409, 500, 503, 504])("checks the same room after HTTP %s", (status) => {
    expect(requiresAdvertisementVerification(new ApiError("fixture", status))).toBe(true);
  });

  it.each([401, 403, 404, 422])("treats HTTP %s as a definitive initial rejection", (status) => {
    expect(requiresAdvertisementVerification(new ApiError("fixture", status))).toBe(false);
  });

  it("checks the same room after a transport timeout or missing response", () => {
    expect(requiresAdvertisementVerification(new DOMException("fixture", "TimeoutError"))).toBe(true);
    expect(requiresAdvertisementVerification(new TypeError("fixture"))).toBe(true);
  });
});

