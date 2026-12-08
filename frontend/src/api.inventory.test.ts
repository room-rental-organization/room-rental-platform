import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  createMyBulkAdvertisementDrafts,
  createMyUpcomingVacancies,
  getMyInventoryRooms,
  getMyInventorySummary,
  getMyListings,
  getMyProperties,
  getMyProperty,
  registerMyInventoryRooms,
} from "./api";

function mockResponses(...responses: Array<{ body: unknown; status?: number; etag?: string }>) {
  const fetch = vi.fn();
  for (const { body, status = 200, etag } of responses) {
    const headers = new Headers({ "Content-Type": "application/json" });
    if (etag !== undefined) headers.set("ETag", etag);
    fetch.mockResolvedValueOnce(new Response(JSON.stringify(body), { status, headers }));
  }
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

describe("landlord inventory API", () => {
  it("uses authenticated, cancellable no-store requests for portfolio and property summaries", async () => {
    const fetch = mockResponses({ body: { active_properties: 3 } }, { body: { active_properties: 1 } });
    const { signal } = new AbortController();

    await expect(getMyInventorySummary("landlord", undefined, signal)).resolves.toEqual({ active_properties: 3 });
    await expect(getMyInventorySummary("landlord", 12, signal)).resolves.toEqual({ active_properties: 1 });

    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/users/me/inventory/summary",
      "/api/v1/users/me/properties/12/summary",
    ]);
    for (const [, options] of fetch.mock.calls) {
      expect(options.cache).toBe("no-store");
      expect(options.signal).toBe(signal);
      expect(options.headers.get("authorization")).toBe("Bearer landlord");
    }
  });

  it("uses archive filters and cursor pagination, including separately scoped review rooms", async () => {
    const page = { items: [], next_cursor: 21 };
    const fetch = mockResponses({ body: page }, { body: page }, { body: page }, { body: page });

    await expect(getMyProperties("landlord", { limit: 6, cursor: 12, archived: true })).resolves.toEqual(page);
    await getMyProperties("landlord", { limit: 6, cursor: null, spaceCounts: true });
    await getMyInventoryRooms("landlord", { propertyId: 12, limit: 12, cursor: null });
    await getMyInventoryRooms("landlord", { provisional: true, limit: 12, cursor: 21 });

    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/users/me/properties?limit=6&cursor=12&archived=true",
      "/api/v1/users/me/properties?limit=6&space_counts=true",
      "/api/v1/users/me/rentable-spaces?limit=12&property_id=12",
      "/api/v1/users/me/rentable-spaces?limit=12&cursor=21&provisional=true",
    ]);
  });

  it.each([201, 200])("posts one authenticated batch and accepts HTTP %s", async (status) => {
    const payload = { confirmed: true as const, rooms: [{ name: "Room 01", space_key: "room-01", client_request_id: "fixture-id" }] };
    const body = { property_id: 12, requested_count: 1, created_count: Number(status === 201),
      replayed_count: Number(status === 200), rooms: [{ rentable_space_id: 81 }] };
    const fetch = mockResponses({ status, body });
    await expect(registerMyInventoryRooms("landlord", 12, payload)).resolves.toEqual(body);
    expect(fetch).toHaveBeenCalledTimes(1);
    const [[path, options]] = fetch.mock.calls;
    expect(path).toBe("/api/v1/users/me/properties/12/rentable-spaces/bulk");
    expect(options.method).toBe("POST");
    expect(options.signal).toBeInstanceOf(AbortSignal);
    expect(options.cache).toBe("no-store");
    expect(options.headers.get("authorization")).toBe("Bearer landlord");
    expect(JSON.parse(options.body)).toEqual(payload);
  });

  it("retains structured bulk conflict detail", async () => {
    const detail = { code: "bulk_registration_conflict", issues: [{ code: "mixed_replay", item_indices: [1] }] };
    mockResponses({ status: 409, body: { detail } });
    await expect(registerMyInventoryRooms("landlord", 12, { confirmed: true, rooms: [] })).rejects.toMatchObject({
      statusCode: 409, code: detail.code, detail,
    });
  });

  it("uses the authenticated private owner listing read for source selection", async () => {
    const fetch = mockResponses({ body: [] });
    const { signal } = new AbortController();
    await expect(getMyListings("owner", signal)).resolves.toEqual([]);
    const [[path, options]] = fetch.mock.calls;
    expect(path).toBe("/api/v1/users/me/listings");
    expect(options.cache).toBe("no-store");
    expect(options.signal).toBe(signal);
    expect(options.headers.get("Authorization")).toBe("Bearer owner");
  });

  it.each([201, 200])("sends the same exact private bulk advertisement payload and retains HTTP %s", async (status) => {
    const response = { outcome: status === 201 ? "created" : "replayed" };
    const fetch = mockResponses({ status, body: response }, { status, body: response });
    const { signal } = new AbortController();
    const payload = {
      client_request_id: "70296eb5-bd3b-4b73-a563-625f46da1591", confirmed: true as const,
      defaults: { monthly_rent: "3100.00" },
      targets: [
        { rentable_space_id: 14, expected_room_version: 8, details: { title: "Room B", area_id: 4, address: "B Road", date_available: "2027-01-02" } },
        { rentable_space_id: 3, expected_room_version: 2, details: { title: "Room A", area_id: 4, address: "A Road", date_available: "2027-01-03" } },
      ],
    };
    await expect(createMyBulkAdvertisementDrafts("owner", 12, payload, signal)).resolves.toEqual({ status, result: response });
    await createMyBulkAdvertisementDrafts("owner", 12, payload, signal);
    for (const [path, options] of fetch.mock.calls) {
      expect(path).toBe("/api/v1/users/me/properties/12/listing-drafts/bulk");
      expect(options.method).toBe("POST");
      expect(options.headers.get("authorization")).toBe("Bearer owner");
      expect(options.cache).toBe("no-store");
      expect(options.signal).toBe(signal);
      expect(options.body).toBe(JSON.stringify(payload));
    }
  });

  it("requests vacancy preparation explicitly and sends the unchanged reviewed payload for replay", async () => {
    const fetch = mockResponses({ body: { items: [], next_cursor: null } },
      { status: 201, body: { outcome: "created" } }, { status: 200, body: { outcome: "replayed" } });
    const { signal } = new AbortController();
    await getMyInventoryRooms("owner", { propertyId: 12, cursor: 5, limit: 10, vacancyPreparation: true }, signal);
    const payload = {
      client_request_id: "70296eb5-bd3b-4b73-a563-625f46da1591", confirmed: true as const,
      defaults: { availability_date: "2030-02-01", monthly_rent: "3500.10" },
      targets: [{ rentable_space_id: 8, listing_id: 77, expected_room_version: 2, expected_rental_state: "opaque" }],
    };
    await expect(createMyUpcomingVacancies("owner", 12, payload, signal)).resolves.toEqual({ outcome: "created" });
    await expect(createMyUpcomingVacancies("owner", 12, payload, signal)).resolves.toEqual({ outcome: "replayed" });
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/users/me/rentable-spaces?limit=10&cursor=5&property_id=12&vacancy_preparation=true");
    for (const [path, options] of fetch.mock.calls.slice(1)) {
      expect(path).toBe("/api/v1/users/me/properties/12/vacancies/bulk");
      expect(options.body).toBe(JSON.stringify(payload));
      expect(options.headers.get("authorization")).toBe("Bearer owner");
      expect(options.cache).toBe("no-store");
    }
  });

  it("retains the strong ETag and server row version", async () => {
    mockResponses({ body: { property_id: 12, row_version: 7 }, etag: '"7"' });

    await expect(getMyProperty("landlord", 12)).resolves.toEqual({
      data: { property_id: 12, row_version: 7 },
      etag: '"7"',
    });
  });

  it.each([401, 403, 404, 409, 412, 503])("preserves HTTP %s without falling back to public data", async (status) => {
    mockResponses({ status, body: { detail: "Fixture error" } });

    await expect(getMyProperty("landlord", 12)).rejects.toMatchObject({
      name: ApiError.name,
      statusCode: status,
    });
  });
});

