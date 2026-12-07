import { afterEach, describe, expect, it, vi } from "vitest";
import {
  confirmMyInventoryRoom, createListing, createMyInventoryRoom, createMyProperty, updateMyInventoryRoom, updateMyProperty,
  type InventoryProperty, type InventoryRoom, type InventorySnapshot,
} from "../api";
import {
  changedPropertyFields, creationRequestIds, registrationError, suggestRoomReference, validRoomReference,
} from "./inventoryRegistrationFields";
import { advertisedRoomId, matchInventoryPath } from "./inventoryRoutes";
import { ApiError } from "../api";
import type { ListingCreateRequest } from "../types/listing";

const property = { property_id: 12, name: "Parkview House", area_id: 5, private_address: "7 Fixture Road", row_version: 3 } as InventoryProperty;
const room = {
  rentable_space_id: 29, property_id: null, name: "Garden room", listing_id: 17, row_version: 4,
} as InventoryRoom;
const propertySnapshot: InventorySnapshot<InventoryProperty> = { data: property, etag: '"3"' };
const roomSnapshot: InventorySnapshot<InventoryRoom> = { data: room, etag: '"4"' };
const advert: ListingCreateRequest = {
  area_id: 5, title: "Garden room", description: "An independently rentable room.", room_type: "single_room",
  monthly_rent: "3000", deposit_amount: "1200", date_available: "2026-12-20", address: "Fixture advert address",
};
const fixedId = "311e4552-90b2-418b-9b27-08ac621420ac";

function stubResponse(body: unknown, status = 200, etag = '"4"') {
  const fetch = vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json", ETag: etag },
  })));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

describe("registration values and routes", () => {
  it.each([
    ["  Room No. 12  ", "room-no-12"], ["Suite Étage", "suite-etage"],
    ["garden---room", "garden-room"], ["🍃", ""], ["a".repeat(63) + " room", "a".repeat(63)],
  ])("suggests a valid normalized reference for %s", (name, expected) => {
    expect(suggestRoomReference(name)).toBe(expected);
    expect(validRoomReference(expected)).toBe(expected !== "");
  });

  it.each(["room/2", "å", "a--b", "-a", "a-", "a".repeat(65)])("rejects invalid reference %s", (input) => {
    expect(validRoomReference(input)).toBe(false);
  });

  it("keeps stable creation IDs for the same fields and allocates a new identity for a new room", () => {
    const next = vi.fn().mockReturnValueOnce(fixedId).mockReturnValueOnce("another").mockReturnValueOnce("new room");
    const requests = creationRequestIds(next);
    expect(requests.forPayload({ name: "Garden room", space_key: "garden-room" })).toBe(fixedId);
    expect(requests.forPayload({ name: "Upper room", space_key: "upper-room" })).toBe("another");
    expect(requests.forPayload({ name: "Garden room", space_key: "garden-room" })).toBe(fixedId);
    requests.clear();
    expect(requests.forPayload({ name: "Garden room", space_key: "garden-room" })).toBe("new room");
    expect(next).toHaveBeenCalledTimes(3);
  });

  it("generates only changed supported metadata, including deliberately cleared values", () => {
    expect(changedPropertyFields(property, { name: property.name, area_id: null, private_address: null }))
      .toEqual({ area_id: null, private_address: null });
  });

  it("recognizes only supported protected destinations", () => {
    expect(matchInventoryPath("/landlord/properties/new")).toEqual({ kind: "property-new" });
    expect(matchInventoryPath("/landlord/properties/12/edit")).toEqual({ kind: "property-edit", propertyId: 12 });
    expect(matchInventoryPath("/landlord/properties/12/rooms/new")).toEqual({ kind: "room-new", propertyId: 12 });
    expect(matchInventoryPath("/landlord/properties/rooms/29/edit")).toEqual({ kind: "room-edit", roomId: 29 });
    expect(matchInventoryPath("/landlord/properties/rooms/29/assign")).toEqual({ kind: "room-assign", roomId: 29 });
    expect(matchInventoryPath("/landlord/properties/rooms/0/assign")).toEqual({ kind: "missing" });
    expect(advertisedRoomId("/landlord/rooms/new/29")).toBe(29);
    expect(advertisedRoomId("/landlord/rooms/new/9007199254740992")).toBeNull();
  });
});

describe("guided registration mutations", () => {
  it("posts only the existing property fields and treats a replay as a saved version", async () => {
    const fetch = stubResponse(property, 200, '"3"');
    const fields = { name: property.name, area_id: property.area_id, private_address: property.private_address };
    const payload = { ...fields, client_request_id: fixedId };
    await expect(createMyProperty("owner", payload)).resolves.toEqual(propertySnapshot);
    const [[path, options]] = fetch.mock.calls;
    expect(path).toBe("/api/v1/users/me/properties");
    expect(options.method).toBe("POST");
    expect(options.headers.get("Authorization")).toBe("Bearer owner");
    expect(JSON.parse(options.body)).toEqual(payload);
  });

  it("creates rooms independently under the provided property without an advertisement request", async () => {
    const fetch = stubResponse({ ...room, listing_id: null, property_id: 12 }, 201);
    const payload = { name: "Garden room", space_key: "garden-room", confirmed: true as const, client_request_id: fixedId };
    const created = await createMyInventoryRoom("owner", 12, payload);
    expect(created.data.listing_id).toBeNull();
    const [[path, options]] = fetch.mock.calls;
    expect(path).toBe("/api/v1/users/me/properties/12/rentable-spaces");
    expect(JSON.parse(options.body)).toEqual(payload);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("sends the detail ETag and only supported changes for both metadata endpoints", async () => {
    const fetch = stubResponse({ row_version: 5 });
    await updateMyProperty("owner", propertySnapshot, { private_address: null });
    await updateMyInventoryRoom("owner", roomSnapshot, { name: "New room name" });
    expect(fetch.mock.calls.map(([path, options]) => [path, options.method, options.headers.get("If-Match"), JSON.parse(options.body)]))
      .toEqual([
        ["/api/v1/users/me/properties/12", "PATCH", '"3"', { private_address: null }],
        ["/api/v1/users/me/rentable-spaces/29", "PATCH", '"4"', { name: "New room name" }],
      ]);
  });

  it("confirms membership with explicit property, room reference and existing room version", async () => {
    const fetch = stubResponse({ ...room, property_id: 12, membership_state: "confirmed" });
    const changes = { property_id: 12, space_key: "garden-room", confirmed: true as const };
    const result = await confirmMyInventoryRoom("owner", roomSnapshot, changes);
    const [[path, options]] = fetch.mock.calls;
    expect(path).toBe("/api/v1/users/me/rentable-spaces/29/confirm-membership");
    expect(options.headers.get("If-Match")).toBe('"4"');
    expect(JSON.parse(options.body)).toEqual(changes);
    expect(result.data.listing_id).toBe(17);
    expect(result.data.rentable_space_id).toBe(29);
  });

  it.each([null, 'W/"4"', '"3"'])("fails closed for a missing, weak or mismatched ETag %s", async (etag) => {
    const fetch = stubResponse({});
    await expect(updateMyInventoryRoom("owner", { data: room, etag }, { name: "Updated" }))
      .rejects.toMatchObject({ statusCode: 428 });
    expect(fetch).not.toHaveBeenCalled();
  });

  it("extends draft creation only when an authorized room is explicitly selected", async () => {
    const fetch = stubResponse({ status: "draft" });
    await createListing("owner", advert, 29);
    await createListing("owner", advert);
    expect(fetch.mock.calls.map(([path, options]) => [path, JSON.parse(options.body)]))
      .toEqual([["/api/v1/listings", { ...advert, rentable_space_id: 29 }], ["/api/v1/listings", advert]]);
  });

  it.each([401, 403, 404, 409, 412, 422, 428, 503])("propagates HTTP %s for recoverable UI handling", async (status) => {
    stubResponse({ detail: "Private server detail" }, status);
    const mutation = updateMyProperty("owner", propertySnapshot, { name: "Updated" });
    await expect(mutation).rejects.toMatchObject({ statusCode: status });
    expect(registrationError(new ApiError("Private server detail", status), true)).not.toContain("Private server detail");
  });
});

