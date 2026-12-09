import { describe, expect, it } from "vitest";

import { ApiError, type BulkAdvertisementResponse, type InventoryProperty, type InventoryRoom } from "../api";
import {
  addAdvertisementTarget, applyCommonRoomDetails, canSelectAdvertisementRoom, describeAdvertisementFailure,
  emptyAdvertisementDefaults, isConfirmedAdvertisementResponse, MAX_BULK_ADVERTISEMENTS, prepareAdvertisementRequest,
  resetAdvertisementOverride, validateAdvertisementFields, validateAdvertisementTarget,
  type AdvertisementTarget, type SharedAdvertisementFields,
} from "./bulkAdvertisementFields";
import { findPropertyLocality, propertyAdvertisementLocation } from "./propertyLocality";

const room = (id: number, changes: Partial<InventoryRoom> = {}): InventoryRoom => ({
  rentable_space_id: id, name: "Room " + id, space_key: "room-" + id, row_version: id + 1, property_id: 5,
  membership_state: "confirmed", kind: "unit", listing_id: null, archived_at: null,
  created_at: "2026-12-07T03:00:00Z", updated_at: "2026-12-07T03:00:00Z", ...changes,
});
const fields: SharedAdvertisementFields = {
  description: "Landlord-entered details", room_type: "single_room", monthly_rent: "3000.00", deposit_amount: "500.00", amenities: ["Wi-Fi"],
};
const uuid = "11672aca-ae87-11ee-8ec9-0242ac120002";
const areaIds = new Set([7]);

function target(id: number): AdvertisementTarget {
  return applyCommonRoomDetails(addAdvertisementTarget([], room(id), 5)[0], {
    title: "Advertisement " + id, area_id: 7, address: "Fixture advertised address", date_available: "2027-01-10",
  });
}

describe("bulk advertisement preparation", () => {
  it("retains the landlord's choice order and versions across page results without selecting other rooms", () => {
    const firstPage = addAdvertisementTarget([], room(8), 5);
    const laterPage = addAdvertisementTarget(firstPage, room(13), 5);
    const backPage = addAdvertisementTarget(laterPage, room(2), 5);
    expect(backPage.map(({ room }) => [room.rentable_space_id, room.row_version])).toEqual([[8, 9], [13, 14], [2, 3]]);
    expect(addAdvertisementTarget(backPage, room(8, { row_version: 49 }), 5)).toBe(backPage);
  });

  it("enforces owned property eligibility and the ten-room limit", () => {
    expect(canSelectAdvertisementRoom(room(1, { property_id: 9 }), 5)).toBe(false);
    expect(canSelectAdvertisementRoom(room(1, { archived_at: "date" }), 5)).toBe(false);
    expect(canSelectAdvertisementRoom(room(1, { listing_id: 8 }), 5)).toBe(false);
    expect(canSelectAdvertisementRoom(room(1, { membership_state: "provisional" }), 5)).toBe(false);
    let selected: AdvertisementTarget[] = [];
    for (let id = 1; id <= 12; id++) selected = addAdvertisementTarget(selected, room(id), 5);
    expect(selected).toHaveLength(MAX_BULK_ADVERTISEMENTS);
  });

  it("starts independent details empty and validates that every field was entered", () => {
    const selected = addAdvertisementTarget([], room(8), 5)[0];
    expect(selected.details).toEqual({ title: "", area_id: null, address: "", date_available: "" });
    expect(validateAdvertisementTarget(selected, fields, areaIds).map((issue) => issue.field))
      .toEqual(["title", "area_id", "address", "date_available"]);
    expect(validateAdvertisementTarget(target(1), fields, areaIds)).toEqual([]);
    expect(validateAdvertisementTarget(applyCommonRoomDetails(target(1), { date_available: "2027-02-31" }), fields, areaIds))
      .toMatchObject([{ field: "date_available" }]);
  });

  it("uses the approved locality and excludes the property street and exact owner coordinates from the draft", () => {
    const property: InventoryProperty = {
      property_id: 5, row_version: 1, name: "Fixture property", area_id: 7,
      private_address: "Private Fixture Lane", archived_at: null,
      created_at: "2026-12-07T03:00:00Z", updated_at: "2026-12-07T03:00:00Z",
      location: { source: "owner_coordinates", latitude: -29.81234, longitude: 30.92765, suburb: "Westville" },
    };
    const areas = [{ area_id: 7, name: "Westville" }];
    const location = propertyAdvertisementLocation(property, findPropertyLocality(areas, property));
    expect(location).toEqual({ area_id: 7, address: "Westville", map: { latitude: -29.81, longitude: 30.93 } });
    expect(propertyAdvertisementLocation(property, undefined)).toBeNull();
    expect(findPropertyLocality(areas, { ...property, area_id: null })).toBeUndefined();
    const draft = { ...target(1), details: { ...target(1).details, address: location!.address }, map: location!.map, overrides: fields };
    const request = prepareAdvertisementRequest(emptyAdvertisementDefaults, [draft], uuid);
    expect(request.defaults).toEqual({ amenities: [] });
    expect(JSON.stringify(request)).not.toContain(property.private_address);
    expect(request.targets[0].details).toMatchObject({ address: "Westville", latitude: -29.81, longitude: 30.93, monthly_rent: "3000.00" });
  });

  it("validates money precision, zero deposit and positive rent", () => {
    expect(validateAdvertisementFields(fields)).toEqual([]);
    expect(validateAdvertisementFields({ ...fields, deposit_amount: "0" })).toEqual([]);
    expect(validateAdvertisementFields({ ...fields, monthly_rent: "0", deposit_amount: "2.123" }).map(({ field }) => field))
      .toEqual(["monthly_rent", "deposit_amount"]);
    expect(validateAdvertisementFields({ ...fields, monthly_rent: "100000000.00" })).toHaveLength(1);
    expect(validateAdvertisementFields(emptyAdvertisementDefaults)).toHaveLength(4);
  });

  it("builds explicit per-room values, preserving zero and empty amenities while omitting reset overrides", () => {
    const a = { ...target(16), overrides: { deposit_amount: "0.00", amenities: [], monthly_rent: "2900" }, map: { placeId: "target-map" } };
    const b = resetAdvertisementOverride({ ...target(1), overrides: { monthly_rent: "8000", description: "Different room" } }, "monthly_rent");
    const input = prepareAdvertisementRequest(fields, [a, b], uuid);
    expect(input.client_request_id).toBe(uuid);
    expect(input.confirmed).toBe(true);
    expect(input.targets.map(({ rentable_space_id, expected_room_version }) => [rentable_space_id, expected_room_version]))
      .toEqual([[16, 17], [1, 2]]);
    expect(input.targets[0].details).toMatchObject({ deposit_amount: "0.00", amenities: [], monthly_rent: "2900", google_place_id: "target-map" });
    expect(input.targets[0].details).not.toHaveProperty("description");
    expect(input.targets[1].details).toMatchObject({ description: "Different room" });
    expect(input.targets[1].details).not.toHaveProperty("monthly_rent");
    expect(prepareAdvertisementRequest(fields, [resetAdvertisementOverride(a)], uuid).targets[0].details).not.toHaveProperty("deposit_amount");
    expect(applyCommonRoomDetails(a, { address: "Updated separately" }).map).toBeNull();
  });
});

describe("bulk advertisement save responses", () => {
  const payload = prepareAdvertisementRequest(fields, [target(18), target(94)], uuid);
  const result: BulkAdvertisementResponse = {
    client_request_id: uuid, property_id: 5, outcome: "created", requested_count: 2, created_count: 2, replayed_count: 0,
    drafts: [{ rentable_space_id: 94, listing_id: 62, initial_status: "draft" }, { rentable_space_id: 18, listing_id: 99, initial_status: "draft" }],
  };

  it("accepts 201 or replay 200 by returned room identity", () => {
    expect(isConfirmedAdvertisementResponse(201, result, 5, payload)).toBe(true);
    expect(isConfirmedAdvertisementResponse(200, { ...result, outcome: "replayed", created_count: 0, replayed_count: 2 }, 5, payload)).toBe(true);
  });

  it("rejects an unexpected UUID, count, property, status and room or listing mapping", () => {
    const [first, second] = result.drafts;
    for (const response of [
      { ...result, client_request_id: "wrong" }, { ...result, property_id: 4 }, { ...result, created_count: 1 },
      { ...result, drafts: [first, { ...second, rentable_space_id: 35 }] },
      { ...result, drafts: [first, { ...second, listing_id: first.listing_id }] },
      { ...result, drafts: [first, first] },
    ]) expect(isConfirmedAdvertisementResponse(201, response, 5, payload)).toBe(false);
    expect(isConfirmedAdvertisementResponse(200, result, 5, payload)).toBe(false);
    expect(isConfirmedAdvertisementResponse(202, result, 5, payload)).toBe(false);
  });

  it("maps server indices to the submitted room IDs and marks stale selections for review", () => {
    const conflict = new ApiError("fixture", 409, null, {
      code: "draft_batch_conflict",
      issues: [{ code: "stale_room_version", item_indices: [1] }, { code: "canonical_listing_exists", item_indices: [0] }],
    });
    expect(describeAdvertisementFailure(conflict, payload, false)).toMatchObject({
      unresolved: false, issues: [{ roomId: 94, refresh: true }, { roomId: 18, refresh: true }],
    });
  });

  it.each([new TypeError("lost response"), new ApiError("service down", 503)])("locks for exact retry after a transient failure", (error) => {
    expect(describeAdvertisementFailure(error, payload, false)).toMatchObject({ unresolved: true, canRetry: true });
  });

  it.each([401, 403, 404, 409, 422])("preserves an earlier uncertain attempt when a retry returns %s", (status) => {
    expect(describeAdvertisementFailure(new ApiError("response", status), payload, true)).toMatchObject({
      unresolved: true, canRetry: false, signIn: status === 401,
    });
  });

  it("requires verification when the batch UUID conflicts", () => {
    expect(describeAdvertisementFailure(new ApiError("conflict", 409, null, { code: "request_identity_conflict", issues: [] }), payload, false))
      .toMatchObject({ unresolved: true, canRetry: false });
  });
});

