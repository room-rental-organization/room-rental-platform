import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, type InventoryProperty, type InventoryRoomRead, type InventorySummary, type RoomRentalState } from "../api";
import LandlordInventoryPage, { ManagedSpaceUsage, matchInventoryPath, type InventoryView } from "./LandlordInventoryPage";
import { useInventoryQuery } from "./useInventoryQuery";

vi.mock("./useInventoryQuery", () => ({ useInventoryQuery: vi.fn() }));

const mockQuery = vi.mocked(useInventoryQuery);
const retry = vi.fn();
const property: InventoryProperty = {
  property_id: 12,
  name: "Parkview House",
  area_id: 4,
  private_address: "7 Fixture Road",
  archived_at: null,
  created_at: "2026-12-01T08:00:00Z",
  updated_at: "2026-12-01T08:00:00Z",
  row_version: 1,
};
const roomRentalState: RoomRentalState = {
  as_of_date: "2026-12-07",
  listing_status: "active",
  active_vacancy: {
    vacancy_id: 9, status: "upcoming", availability_date: "2026-12-14", expires_at: null,
  },
  current_occupancy: true,
  future_occupancy: false,
  reconciliation_required: false,
  reconciliation_reasons: [],
};
const room: InventoryRoomRead = {
  rentable_space_id: 56,
  property_id: 12,
  name: "Garden room",
  kind: "unit",
  space_key: "garden-room",
  listing_id: 84,
  archived_at: null,
  created_at: property.created_at,
  updated_at: property.updated_at,
  row_version: 2,
  membership_state: "confirmed",
  rental_state: roomRentalState,
};
const summary: InventorySummary = {
  property_id: null,
  active_properties: 2,
  archived_properties: 1,
  total_spaces: 12,
  active_managed_spaces: 11,
  archived_spaces: 1,
  provisional_spaces: 2,
  linked_spaces: 8,
  unlinked_spaces: 4,
  spaces_with_open_vacancies: 3,
  spaces_with_upcoming_vacancies: 2,
  spaces_with_paused_vacancies: 1,
  spaces_with_current_occupancies: 4,
  spaces_without_active_vacancy: 6,
  spaces_without_recorded_rental_status: 3,
  spaces_requiring_reconciliation: 2,
};

function data(value: unknown) {
  mockQuery.mockReturnValueOnce({ result: { status: "success", data: value }, retry });
}

function load(view: InventoryView = { kind: "portfolio" }, advancedRooms = view.kind === "property") {
  return renderToStaticMarkup(
    <LandlordInventoryPage accessToken="fixture" view={view} advancedRooms={advancedRooms} onNavigate={vi.fn()} onSignOut={vi.fn()} onCreateVacancy={vi.fn()} />,
  );
}

afterEach(() => vi.unstubAllGlobals());

beforeEach(() => {
  mockQuery.mockReset();
  mockQuery.mockReturnValue({ result: { status: "loading" }, retry });
});

describe("managed space usage", () => {
  const usage = <ManagedSpaceUsage accessToken="fixture" onNavigate={vi.fn()} onSignOut={vi.fn()} refreshVersion={0} />;

  it("shows owned space counts and keeps unmapped listings separate", () => {
    data({ ...summary, unmapped_legacy_listings: 3, invalid_listing_links: 1, reconciliation_incomplete: true });
    const html = renderToStaticMarkup(usage);
    expect(html).toContain("<dt>Total managed spaces</dt><dd>11</dd>");
    expect(html).toContain("<dt>Archived spaces</dt><dd>1</dd>");
    expect(html).toContain("<dt>Unmapped legacy listings</dt><dd>3</dd>");
    expect(html).toContain("Reconciliation incomplete");
    expect(html).toContain("1 listing has an invalid or duplicate space link.");
  });

  it("shows unavailable reconciliation without making up a zero", () => {
    data(summary);
    const html = renderToStaticMarkup(usage);
    expect(html).toContain("<dt>Total managed spaces</dt><dd>11</dd>");
    expect(html).toContain("Legacy reconciliation details are unavailable");
    expect(html).not.toContain("<dt>Unmapped legacy listings</dt>");
  });

  it("shows a retry instead of fabricated space counts when the read fails", () => {
    mockQuery.mockReturnValueOnce({ result: { status: "error", error: new ApiError("Unavailable", 503) }, retry });
    const html = renderToStaticMarkup(usage);
    expect(html).toContain('role="alert"');
    expect(html).toContain("Try again");
    expect(html).not.toContain("<dt>Total managed spaces</dt>");
  });
});

describe("bulk advertisement preparation entry", () => {
  it("routes the property workspace separately from individual duplication", () => {
    expect(matchInventoryPath("/landlord/properties/12/advertisements/prepare")).toEqual({
      kind: "bulk-advertisements", propertyId: 12,
    });
    expect(matchInventoryPath("/landlord/properties/0/advertisements/prepare")).toEqual({ kind: "missing" });
  });

  it("offers preparation for an active property and protects a direct archived route", () => {
    data([]);
    data({ data: property, etag: '"1"' });
    const active = load({ kind: "property", propertyId: 12 });
    expect(active).toContain('href="/landlord/properties/12/advertisements/prepare"');
    data([]);
    data({ data: { ...property, archived_at: property.updated_at }, etag: '"1"' });
    const archived = load({ kind: "bulk-advertisements", propertyId: 12 });
    expect(archived).toContain("Advertisements can only be prepared for an active property");
    expect(archived).not.toContain("Choose up to");
  });
});

describe("upcoming vacancy preparation entry", () => {
  it("routes within the property workspace and gives archived properties a blocked state", () => {
    expect(matchInventoryPath("/landlord/properties/12/vacancies/prepare")).toEqual({
      kind: "bulk-vacancies", propertyId: 12,
    });
    data([]);
    data({ data: property, etag: '"1"' });
    expect(load({ kind: "property", propertyId: 12 })).toContain('href="/landlord/properties/12/vacancies/prepare"');
    data([]);
    data({ data: { ...property, archived_at: property.updated_at }, etag: '"1"' });
    expect(load({ kind: "bulk-vacancies", propertyId: 12 })).toContain("can only be prepared for an active property");
  });
});

describe("bulk room registration workspace", () => {
  it("recognizes bulk and single-room routes separately", () => {
    expect(matchInventoryPath("/landlord/properties/12/rooms/bulk")).toEqual({ kind: "bulk-rooms", propertyId: 12 });
    expect(matchInventoryPath("/landlord/properties/12/rooms/new")).toEqual({ kind: "room-new", propertyId: 12 });
    expect(matchInventoryPath("/landlord/properties/0/rooms/bulk")).toEqual({ kind: "missing" });
  });

  it("offers both registration actions on an active property", () => {
    data([]);
    data({ data: property, etag: '"1"' });
    const html = load({ kind: "property", propertyId: 12 });
    expect(html).toContain('href="/landlord/properties/12/rooms/new"');
    expect(html).toContain('href="/landlord/properties/12/rooms/bulk"');
  });

  it("offers neither registration link on an archived property and blocks its direct bulk route", () => {
    const archived = { data: { ...property, archived_at: property.updated_at }, etag: '"1"' };
    data([]);
    data(archived);
    const details = load({ kind: "property", propertyId: 12 });
    expect(details).not.toContain("/rooms/new");
    expect(details).not.toContain("/rooms/bulk");
    data([]);
    data(archived);
    const html = load({ kind: "bulk-rooms", propertyId: 12 });
    expect(html).toContain("This property is archived");
    expect(html).not.toContain("Generate numbered rooms");
  });

  it.each([401, 403, 404])("hides both the form and property details after a %s", (status) => {
    data([]);
    mockQuery.mockReturnValueOnce({ result: { status: "error", error: new ApiError("fixture", status) }, retry });
    const html = load({ kind: "bulk-rooms", propertyId: 12 });
    expect(html).not.toContain("Parkview House");
    expect(html).not.toContain("Generate numbered rooms");
    expect(html).toContain('role="alert"');
  });
});

describe("My Properties workspace", () => {
  it("renders portfolio totals, review link, owned location and a next page action", () => {
    data([{ area_id: 4, name: "Parkview" }]);
    data(summary);
    data({ items: [{ ...property, space_counts: summary }], next_cursor: 21 });

    const html = load();
    expect(html).toContain("My Properties");
    expect(html).toContain('class="inventory-metrics" data-layout="portfolio"');
    expect(html).toContain("<dt>Registered rooms</dt><dd>11</dd>");
    expect(html).toContain("<dt>Status not recorded</dt><dd>3</dd>");
    expect(html).toContain('aria-label="Property name or suburb"');
    expect(html).not.toContain(">Active property<");
    expect(mockQuery).toHaveBeenCalledTimes(3); // Areas, portfolio summary and one property page.
    expect(html).toContain("<dt>Open vacancies</dt><dd>3</dd>");
    expect(html).toContain("<dt>Confirmed occupied</dt><dd>4</dd>");
    expect(html).toContain("2 rooms are awaiting property confirmation");
    expect(html).toContain('href="/landlord/properties/review"');
    expect(html).toContain('href="/landlord/properties/12"');
    expect(html).toContain("7 Fixture Road · Parkview");
    expect(html).toContain('aria-label="Property pages"');
    expect(html).toContain('aria-pressed="false">Archived');
    expect(html).toContain('aria-label="Archive property: Parkview House">Archive property<');
    expect(html).not.toContain(">Restore property<");
  });

  it("shows room inventory, vacancy and occupancy separately and links to rental management", () => {
    data([]);
    data({ data: { ...property, archived_at: property.updated_at }, etag: '"1"' });
    data(null);
    data(summary);
    data({
      items: [room, {
        ...room, rentable_space_id: 57, name: "Courtyard room", listing_id: 85, archived_at: room.updated_at,
        rental_state: { ...roomRentalState, active_vacancy: null, current_occupancy: false, listing_status: "closed" },
      }],
      next_cursor: 57,
    });
    const html = load({ kind: "property", propertyId: 12 });
    expect(html).toContain("Parkview House");
    expect(html).toContain("Archived property");
    expect(html).toContain("Archived room");
    expect(html).not.toContain("Confirmed property");
    expect(html).toContain("View listing");
    expect(html).not.toContain(">Create vacancy<");
    expect(html).toContain('href="/landlord/rooms#landlord-listing-84"');
    expect(html).toContain("<dd>Upcoming vacancy</dd>");
    expect(html).toContain('<time dateTime="2026-12-14">');
    expect(html).toContain("<dd>Confirmed occupied</dd>");
    expect(html).toContain("<dd>No active vacancy</dd>");
    expect(html).toContain("<dt>Occupancy</dt><dd>Not recorded</dd>");
    expect(html).toContain('href="/landlord/rooms"');
    expect(html).toContain('href="/landlord/vacancies"');
    expect(html).toContain('aria-label="Room pages"');
    expect(html).not.toContain(">Archive room<");
    expect(html).not.toContain(">Restore room<");
  });

  it("shows review rooms as provisional and avoids guessing vacancy for an unlinked room", () => {
    data([]);
    data({
      items: [{
        ...room, property_id: null, listing_id: null, membership_state: "provisional",
        rental_state: {
          ...roomRentalState, listing_status: null, active_vacancy: null, current_occupancy: null, future_occupancy: null,
          reconciliation_required: true, reconciliation_reasons: ["provisional_membership"],
        },
      }],
      next_cursor: null,
    });

    const html = load({ kind: "review" });
    expect(html).toContain("Awaiting property confirmation");
    expect(html).toContain("Not advertised");
    expect(html).toContain("Vacancy status unavailable");
    expect(html).toContain("Occupancy unknown");
    expect(html).not.toContain("Needs review");
    expect(html).not.toContain("Confirm membership");
  });

  it("shows one prominent Create vacancy action for an eligible selected room in Advanced management", () => {
    data([]);
    data({ data: property, etag: '"1"' });
    data(null);
    data({ rooms: [room], complete: true });
    data([]);
    data({
      items: [{ ...room, rental_state: { ...roomRentalState, active_vacancy: null } }],
      next_cursor: null,
    });
    const html = load({ kind: "property", propertyId: 12 });
    expect(html.match(/>Create vacancy</g)).toHaveLength(1);
    expect(html).toContain("<dd>Confirmed occupied</dd>");
    expect(html).not.toContain(">Mark as filled<");
  });

  it("shows explicit future and unknown occupancy alongside paused and open vacancies", () => {
    data([]);
    data({ data: property, etag: '"1"' });
    data(null);
    data({ rooms: [room], complete: true });
    data([]);
    data({
      items: [
        {
          ...room,
          rental_state: {
            ...roomRentalState, current_occupancy: null, future_occupancy: true,
            active_vacancy: { ...roomRentalState.active_vacancy, status: "paused" },
            reconciliation_required: true, reconciliation_reasons: ["filled_vacancy_missing_occupancy"],
          },
        },
        {
          ...room, rentable_space_id: 57,
          rental_state: { ...roomRentalState, active_vacancy: { ...roomRentalState.active_vacancy, status: "open" } },
        },
      ],
      next_cursor: null,
    });
    const html = load({ kind: "property", propertyId: 12 });
    expect(html).toContain("<dd>Paused vacancy</dd>");
    expect(html).toContain("<dd>Open vacancy</dd>");
    expect(html).toContain("<dd>Occupancy unknown</dd>");
    expect(html).toContain("<dd>Future occupancy recorded</dd>");
    expect(html).toContain('data-tone="amber">Needs review');
  });

  it("loads one bounded advanced room page and makes no inventory vacancy request", async () => {
    data([]);
    data({ data: property, etag: '"1"' });
    data(null);
    data({ rooms: [room], complete: true });
    data([]);
    data({ items: [room], next_cursor: null });
    load({ kind: "property", propertyId: 12 });
    expect(mockQuery).toHaveBeenCalledTimes(6); // Areas, property, cover, group rooms, amenity catalogue, advanced rooms.
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [room], next_cursor: null }), {
      headers: { "Content-Type": "application/json" },
    }));
    vi.stubGlobal("fetch", fetch);
    const { signal } = new AbortController();
    await expect(mockQuery.mock.calls[5][0](signal)).resolves.toMatchObject({ items: [room] });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/users/me/rentable-spaces?limit=12&archived=false&property_id=12");
    expect(fetch.mock.calls[0][1].signal).toBe(signal);
    expect(fetch.mock.calls[0][1].cache).toBe("no-store");
  });

  it("shows room page loading and errors without rendering the previous room", () => {
    data([]);
    data({ data: property, etag: '"1"' });
    data(null);
    data({ rooms: [], complete: true });
    data([]);
    expect(load({ kind: "property", propertyId: 12 })).toContain("Loading rooms");
    data([]);
    data({ data: property, etag: '"1"' });
    data(null);
    data({ rooms: [], complete: true });
    data([]);
    mockQuery.mockReturnValueOnce({ result: { status: "error", error: new ApiError("Private server detail", 503) }, retry });
    const html = load({ kind: "property", propertyId: 12 });
    expect(html).toContain("Inventory is temporarily unavailable");
    expect(html).toContain("Try again");
    expect(html).not.toContain("Garden room");
    expect(html).not.toContain("Private server detail");
  });

  it("renders only the grouped workspace by default", () => {
    data([]);
    data({ data: property, etag: '"1"' });
    data(null);
    data({ rooms: [room], complete: true });
    data([]);
    const html = load({ kind: "property", propertyId: 12 }, false);
    expect(html).toContain("Accommodation groups");
    expect(html).toContain("Advanced management");
    expect(html).not.toContain("inventory-room-card");
    expect(mockQuery).toHaveBeenCalledTimes(5);
  });

  it("renders working loading and empty states", () => {
    expect(load()).toContain('role="status">Loading your properties');
    mockQuery.mockReset().mockReturnValue({ result: { status: "loading" }, retry });
    data([]);
    data({ ...summary, provisional_spaces: 0 });
    data({ items: [], next_cursor: null });
    const html = load();
    expect(html).toContain("No active properties yet");
    expect(html).toContain("Review rooms");
    expect(html).not.toContain("Property pages");
  });

  it.each([
    [401, "Your session has expired", "Sign in again"],
    [403, "don&#x27;t have access", null],
    [404, "could not be found", null],
    [409, "inventory changed", "Try again"],
    [412, "inventory changed", "Try again"],
    [503, "temporarily unavailable", "Try again"],
  ] as const)("renders an appropriate response for HTTP %s", (status, message, action) => {
    data([]);
    mockQuery.mockReturnValueOnce({ result: { status: "error", error: new ApiError("Private server detail", status) }, retry });

    const html = load({ kind: "property", propertyId: 12 });
    expect(html).toContain('role="alert"');
    expect(html).toContain(message);
    expect(html).not.toContain("Private server detail");
    expect(html).not.toContain("7 Fixture Road");
    if (action !== null) expect(html).toContain(action);
    else expect(html).not.toContain("Try again");
  });

  it("recognizes only the inventory route and safe identifiers", () => {
    expect(matchInventoryPath("/landlord/properties/")).toEqual({ kind: "portfolio" });
    expect(matchInventoryPath("/landlord/properties/12")).toEqual({ kind: "property", propertyId: 12 });
    expect(matchInventoryPath("/landlord/properties/review")).toEqual({ kind: "review" });
    expect(matchInventoryPath("/landlord/properties/9007199254740992")).toEqual({ kind: "missing" });
    expect(matchInventoryPath("/landlord/properties/0")).toEqual({ kind: "missing" });
    expect(matchInventoryPath("/landlord/properties-overview")).toBeNull();
    expect(matchInventoryPath("/tenant/properties")).toBeNull();
  });
});

