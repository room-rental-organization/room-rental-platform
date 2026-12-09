const { createServer } = require("node:http");
const { spawn } = require("node:child_process");
const { mkdtemp, mkdir, readFile, realpath, rm, writeFile } = require("node:fs/promises");
const { basename, dirname, join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { once } = require("node:events");
const assert = require("node:assert/strict");

const base = "/api/v1/users/me";
const stamp = "2026-12-07T08:00:00Z";
const landlordA = "fixture-a";
const tenant = "fixture-tenant";
const landlordB = "fixture-b";
const calls = [];
const propertyFirst = process.argv.includes("--property-first");
const lifecycleFixture = process.argv.includes("--inventory-lifecycle");
const groupFixture = process.argv.includes("--group-management");
const googleFixture = propertyFirst && process.argv.includes("--google-fixture");
const legacyPropertySave = propertyFirst && process.argv.includes("--legacy-property-save");
const propertyRequests = [];
const draftRequests = [];
const singleAdvertisementRequests = [];
let createdProperty;
let draftReceipt;
let coverSaved = false;
const updatedRoomDefaults = [];
const coverFixture = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNwbzAFAAIOAP3jeuPmAAAAAElFTkSuQmCC', 'base64');
let registeredLocalityOutage = false;
const savedRooms = [];
const batches = [];
let mode = "create";
let singleCalls = 0;
const areas = [
  { area_id: 1, name: "Parkview" }, { area_id: 2, name: "Rosebank" },
  { area_id: 3, name: "Brixton" }, { area_id: 4, name: "Melville" },
];
const featured = [
  [11, "Willow House", "14 Example Lane", 1],
  [12, "Maple Court", "6 Sample Avenue", 2],
  [13, "Cedar Place", null, 3],
  [14, "The Courtyard", "22 Demo Street", 4],
  [15, "Aloe House", null, 1],
  [16, "Rosewood Lodge", "8 Example Lane", 2],
  [17, "Olive Grove", null, 4],
].map(([property_id, name, private_address, area_id]) =>
  ({ property_id, name, private_address, area_id, archived_at: null, row_version: 3, created_at: stamp, updated_at: stamp }),
);
const archived = [{ ...featured[0], property_id: 21, name: "Juniper House", archived_at: stamp, private_address: null }];
const secondary = [{ ...featured[0], property_id: 31, name: "Demo B Portfolio", private_address: "9 Sample Crescent" }];
const roomTitles = ["Garden room", "North room", "En-suite room", "Courtyard room", "West room", "Balcony room"];
const rooms = Array.from({ length: 13 }, (_, i) => ({
  rentable_space_id: 101 + i, property_id: 11, name: roomTitles[i] ?? "Upstairs room " + (i + 1),
  kind: "unit", space_key: null, listing_id: i === 4 ? null : 201 + i, membership_state: "confirmed",
  archived_at: i === 12 ? stamp : null, row_version: 1, created_at: stamp, updated_at: stamp,
}));
const lifecycleProperty = { ...featured[0] };
const lifecycleListing = {
  listing_id: 201, area_id: 1, area_name: "Parkview", title: "Garden room",
  address: "Parkview", description: "Garden room with a private entrance.",
  room_type: "single_room", monthly_rent: "3500.00", deposit_amount: "1000.00",
  status: "active", availability_status: "available", date_available: "2027-01-01",
  created_at: stamp, updated_at: stamp, amenities: [], photos: [],
};
const lifecycleRoom = { ...rooms[0] };
let lifecycleEnabled = false;
function lifecycleConflict(res, code, message) {
  return json(res, { detail: { code: "inventory_lifecycle_conflict", blockers: [{ code, message }] } }, 409);
}
const managedGroups = new Map([5, 20, 50, 100].map((count) => {
  const id = 1000 + count;
  const defaults = { room_type: "single_room", monthly_rent: "3200", deposit_amount: "500", description: "Room with shared kitchen", amenity_ids: [1] };
  const groupRooms = Array.from({ length: count }, (_, index) => {
    const occupied = index === 0;
    const vacant = index === 1;
    const linked = index < 3;
    return { ...rooms[0], rentable_space_id: id * 1000 + index + 1, property_id: id,
      name: "Synthetic room " + (index + 1), space_key: "unit-" + (index + 1), archived_at: null,
      listing_id: linked ? id * 1000 + 801 + index : null, advertisement_defaults: { ...defaults },
      rental_state: { as_of_date: "2030-02-01", listing_status: linked ? "active" : null,
        current_occupancy: linked ? occupied : null, future_occupancy: linked ? false : null,
        publicly_advertised: vacant, confirmed_vacant: vacant, reconciliation_required: false, reconciliation_reasons: [],
        active_vacancy: vacant ? { vacancy_id: id * 1000 + 701, status: "open", availability_date: "2030-01-01", expires_at: null } : null },
    };
  });
  return [id, { property: { ...featured[0], property_id: id, name: "Synthetic property " + count, facility_ids: [1] },
    rooms: groupRooms, registration: new Map() }];
}));
const groupWrites = [];
let loseGroupRegistrationResponse = true;
async function groupResponse(req, res, url, owner) {
  if (!groupFixture) return false;
  const { pathname, searchParams } = url;
  const route = pathname.match(/^\/api\/v1\/users\/me\/properties\/(\d+)(?:\/(.+))?$/);
  const propertyId = Number(route?.[1] ?? searchParams.get("property_id"));
  const fixture = managedGroups.get(propertyId);
  if (!fixture) return false;
  if (owner !== landlordA) { json(res, {}, 404); return true; }
  if (route && !route[2]) {
    json(res, fixture.property, 200, { ETag: '"3"' });
  } else if (route?.[2] === "cover-photo") {
    json(res, {}, 404);
  } else if (pathname === base + "/rentable-spaces") {
    const records = fixture.rooms.map((room) => {
      if (!searchParams.has("vacancy_preparation")) return room;
      const eligible = room.listing_id !== null && room.rental_state.current_occupancy === false && !room.rental_state.active_vacancy;
      return { ...room, vacancy_preparation: { rentable_space_id: room.rentable_space_id, listing_id: room.listing_id,
        eligible, room_version: room.row_version, as_of_date: "2030-02-01", current_occupancy: room.rental_state.current_occupancy,
        future_occupancy: room.rental_state.future_occupancy, earliest_availability_date: eligible ? "2030-02-01" : null,
        reviewed_rental_state: eligible ? "verified-" + room.rentable_space_id : null,
      } };
    });
    json(res, page(records, searchParams, "rentable_space_id"));
  } else if (route?.[2] && ["rentable-spaces/bulk", "room-defaults", "listing-drafts/bulk", "vacancies/bulk"].includes(route[2])) {
    const raw = await readRequest(req);
    const payload = JSON.parse(raw);
    const kind = route[2];
    groupWrites.push({ kind, propertyId, raw, payload });
    if (kind === "rentable-spaces/bulk") {
      assert.equal(payload.confirmed, true);
      const first = payload.rooms[0].client_request_id;
      const replay = fixture.registration.has(first);
      if (!replay) {
        const added = payload.rooms.map((room, index) => ({
          ...fixture.rooms[0], ...room, rentable_space_id: propertyId * 1000 + fixture.rooms.length + index + 1,
          listing_id: null, rental_state: { ...fixture.rooms[0].rental_state, listing_status: null,
            current_occupancy: null, future_occupancy: null, publicly_advertised: false, confirmed_vacant: false },
        }));
        fixture.rooms.push(...added);
        fixture.registration.set(first, added);
      }
      if (loseGroupRegistrationResponse) {
        loseGroupRegistrationResponse = false;
        json(res, { detail: "Synthetic response lost after commit." }, 503);
      } else {
        json(res, { property_id: propertyId, requested_count: payload.rooms.length, created_count: replay ? 0 : payload.rooms.length,
          replayed_count: replay ? payload.rooms.length : 0, rooms: fixture.registration.get(first) }, replay ? 200 : 201);
      }
    } else if (kind === "room-defaults") {
      const result = payload.rooms.map((target) => {
        const room = fixture.rooms.find((room) => room.rentable_space_id === target.rentable_space_id);
        assert.equal(room.row_version, target.row_version);
        room.advertisement_defaults = { ...room.advertisement_defaults, ...payload.defaults };
        room.row_version++;
        return room;
      });
      json(res, result);
    } else {
      const drafts = kind === "listing-drafts/bulk";
      const mappings = payload.targets.map((target, index) => {
        const room = fixture.rooms.find(({ rentable_space_id }) => rentable_space_id === target.rentable_space_id);
        assert.equal(room.row_version, target.expected_room_version);
        if (drafts) {
          assert.equal(room.listing_id, null);
          assert.equal(target.details.address, "Parkview");
          assert.equal(target.details.title, "Single room in Parkview");
          assert.ok(!raw.includes(fixture.property.private_address));
          room.listing_id = 8000000 + room.rentable_space_id;
          room.rental_state.listing_status = "draft";
        } else {
          assert.equal(target.expected_rental_state, "verified-" + room.rentable_space_id);
          assert.equal(room.listing_id, target.listing_id);
          assert.equal(room.rental_state.current_occupancy, false);
          room.rental_state.active_vacancy = { vacancy_id: 6000000 + room.rentable_space_id, status: "upcoming",
            availability_date: payload.defaults.availability_date, expires_at: null };
        }
        room.row_version++;
        return { rentable_space_id: room.rentable_space_id, listing_id: room.listing_id,
          initial_status: drafts ? "draft" : "upcoming", ...(drafts ? {} : { vacancy_id: room.rental_state.active_vacancy.vacancy_id }) };
      });
      json(res, { property_id: propertyId, client_request_id: payload.client_request_id, requested_count: mappings.length,
        outcome: "created", created_count: mappings.length, replayed_count: 0, [drafts ? "drafts" : "vacancies"]: mappings }, 201);
    }
  } else return false;
  return true;
}
const review = [{ ...rooms[0], rentable_space_id: 501, property_id: null, name: "Oak studio", membership_state: "provisional" }];
function summary(propertyId, owner) {
  const portfolio = propertyId === null;
  const isArchived = propertyId === 21;
  const main = propertyId === 11;
  const active = (isArchived ? 0 : main ? 12 : portfolio ? (owner === landlordB ? 2 : 31) : 3) + (owner === landlordA && (portfolio || main) ? savedRooms.length : 0);
  return {
    property_id: propertyId, active_properties: isArchived ? 0 : portfolio ? (owner === landlordB ? 1 : 7) : 1,
    archived_properties: isArchived ? 1 : portfolio && owner === landlordA ? 1 : 0,
    total_spaces: active + Number(isArchived || main), active_managed_spaces: active, archived_spaces: Number(isArchived || main),
    provisional_spaces: portfolio && owner === landlordA ? 1 : 0,
    linked_spaces: Math.max(0, active - 1), unlinked_spaces: 1,
    spaces_with_open_vacancies: isArchived ? 0 : main ? 2 : portfolio ? (owner === landlordB ? 0 : 8) : 1,
    spaces_without_recorded_rental_status: isArchived ? 0 : Math.max(0, active - 2),
    spaces_with_upcoming_vacancies: isArchived ? 0 : main ? 1 : portfolio && owner === landlordA ? 1 : 0,
    spaces_with_paused_vacancies: isArchived ? 0 : main ? 1 : portfolio && owner === landlordA ? 1 : 0,
    spaces_with_current_occupancies: isArchived ? 0 : main ? 4 : portfolio ? (owner === landlordB ? 1 : 10) : 1,
    spaces_without_active_vacancy: isArchived ? 1 : main ? 9 : Math.max(0, active - 1),
    spaces_requiring_reconciliation: portfolio && owner === landlordA ? 1 : 0,
  };
}
function page(items, query, key) {
  const limit = Number(query.get("limit"));
  const cursor = Number(query.get("cursor"));
  const remaining = items.filter((item) => item[key] > cursor).sort((a, b) => a[key] - b[key]);
  const rows = remaining.slice(0, limit);
  return { items: rows, next_cursor: remaining.length > limit ? rows.at(-1)[key] : null };
}
function json(res, body, status = 200, headers = {}) {
  res.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store", ...headers });
  res.end(JSON.stringify(body));
}
const delay = (ms) => new Promise((done) => setTimeout(done, ms));
async function readRequest(request) {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  return Buffer.concat(chunks).toString();
}
const root = process.env.PROPERTY_BROWSER_DIST ? resolve(process.env.PROPERTY_BROWSER_DIST) : resolve(__dirname, "..", "dist");
const out = process.env.INVENTORY_SMOKE_SCREENSHOT_DIR;
const browserPath = process.env.CHROMIUM_EXECUTABLE;
if (!browserPath) throw new Error("Set CHROMIUM_EXECUTABLE to a local Chromium executable.");
const profilePrefix = "inventory-c16b-smoke-";
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://127.0.0.1");
    const owner = (req.headers.authorization ?? "").replace(/^Bearer /, "");
    const pathname = url.pathname;
    if (pathname.startsWith("/api/")) {
      calls.push({ pathname, query: Object.fromEntries(url.searchParams), owner, method: req.method });
      if (pathname === base) {
        const role = owner === tenant ? "tenant" : "landlord";
        if (![landlordA, landlordB, tenant].includes(owner)) return json(res, {}, 401);
        return json(res, {
          user_id: owner === landlordA ? 1 : owner === landlordB ? 2 : 3,
          full_name: owner === landlordA ? "Alex Demo" : "Morgan Demo", roles: [role],
          email: "fixture@example.test", business_name: null, created_at: stamp,
        });
      }
      if (pathname === "/api/v1/auth/login") return json(res, { access_token: landlordB, token_type: "bearer" });
      if (pathname === "/api/v1/areas") {
        if (registeredLocalityOutage) {
          registeredLocalityOutage = false;
          return json(res, { detail: "Synthetic outage" }, 503);
        }
        return json(res, areas);
      }
      if (pathname === "/api/v1/amenities") return json(res, propertyFirst || groupFixture ? [{ amenity_id: 1, name: "Wi-Fi" }, { amenity_id: 2, name: "Parking" }] : []);
      if (await groupResponse(req, res, url, owner)) return;
      if (lifecycleFixture) {
        if (pathname === base + "/notification-preferences") return json(res, {
          settings: [], email_supported: false, frequency_supported: false, frequency: "immediate",
          delivery_schedule: { timezone: "Africa/Johannesburg", saved_search_frequency: "immediate",
            quiet_hours_enabled: false, quiet_hours_start: null, quiet_hours_end: null },
        });
        if (pathname === base + "/properties" && req.method === "GET") {
          const matches = url.searchParams.get("archived") === String(lifecycleProperty.archived_at !== null);
          return json(res, page(owner === landlordA && matches ? [lifecycleProperty] : [], url.searchParams, "property_id"));
        }
        if (pathname === base + "/inventory/summary") {
          const active = Number(owner === landlordA && lifecycleProperty.archived_at === null);
          return json(res, { ...summary(null, owner), active_properties: active, provisional_spaces: 0,
            active_managed_spaces: Number(owner === landlordA && lifecycleRoom.archived_at === null) });
        }
        if (pathname === base + "/listings") return json(res, owner === landlordA ? [lifecycleListing] : []);
        if (pathname === "/api/v1/listings/201/withdraw" && req.method === "POST" && owner === landlordA) {
          lifecycleListing.status = "closed";
          return json(res, lifecycleListing);
        }
        const transition = pathname.match(/^\/api\/v1\/users\/me\/(properties\/11|rentable-spaces\/101)\/(archive|restore)$/);
        if (transition) {
          if (owner !== landlordA) return json(res, {}, 404);
          if (!lifecycleEnabled) return json(res, { detail: "Inventory lifecycle changes are unavailable." }, 503);
          const isProperty = transition[1] === "properties/11";
          const resource = isProperty ? lifecycleProperty : lifecycleRoom;
          const archive = transition[2] === "archive";
          assert.equal(req.method, "POST");
          assert.deepEqual(JSON.parse(await readRequest(req)), { confirmed: true });
          assert.equal(req.headers["if-match"], '"' + resource.row_version + '"');
          if (archive && isProperty && lifecycleRoom.archived_at === null) {
            return lifecycleConflict(res, "active_child_spaces", "Archive all child spaces explicitly before archiving the property.");
          }
          if (archive && !isProperty && lifecycleListing.status === "active") {
            return lifecycleConflict(res, "active_listing", "Close or withdraw the active listing before archiving.");
          }
          resource.archived_at = archive ? stamp : null;
          resource.row_version++;
          return json(res, resource, 200, { ETag: '"' + resource.row_version + '"' });
        }
        if (pathname === base + "/properties/11" || pathname === base + "/rentable-spaces/101") {
          if (owner !== landlordA) return json(res, {}, 404);
          const resource = pathname.endsWith("11") ? lifecycleProperty : lifecycleRoom;
          return json(res, resource, 200, { ETag: '"' + resource.row_version + '"' });
        }
        if (pathname === base + "/properties/11/summary") {
          return json(res, { ...summary(11, owner), active_managed_spaces: Number(lifecycleRoom.archived_at === null),
            spaces_with_open_vacancies: 0, spaces_with_upcoming_vacancies: 0, spaces_with_current_occupancies: 0 });
        }
        if (pathname === base + "/rentable-spaces" && url.searchParams.get("property_id") === "11") {
          const matches = url.searchParams.get("archived") === String(lifecycleRoom.archived_at !== null);
          const owned = owner === landlordA && matches;
          return json(res, page(owned ? [lifecycleRoom] : [], url.searchParams, "rentable_space_id"));
        }
      }
      if (propertyFirst && pathname === "/api/v1/listings" && req.method === "POST" && owner === landlordA) {
        const payload = JSON.parse(await readRequest(req));
        singleAdvertisementRequests.push(payload);
        return json(res, { ...payload, listing_id: 933, status: "draft", photos: [] }, 201);
      }
      if (pathname === "/api/v1/listings") return json(res, []);
      const propertyRoute = pathname.match(/^\/api\/v1\/users\/me\/properties\/(\d+)(\/summary)?$/);
      const inventoryRoute = /\/(inventory\/summary|properties|rentable-spaces)$/.test(pathname) || propertyRoute;
      if (inventoryRoute && ![landlordA, landlordB].includes(owner)) return json(res, {}, owner === tenant ? 403 : 401);
      if (propertyFirst && pathname === base + "/properties/41/cover-photo") {
        if (owner !== landlordA) { res.writeHead(404); return res.end(); }
        if (req.method === "PUT") {
          assert.match(await readRequest(req), /name="photo"; filename="property-cover.jpg"/);
          coverSaved = true;
          res.writeHead(204);
          return res.end();
        }
        res.writeHead(coverSaved ? 200 : 404, { "Content-Type": "image/png" });
        return res.end(coverSaved ? coverFixture : undefined);
      }
      if (propertyFirst && pathname === base + "/properties/41/room-defaults") {
        assert.equal(owner, landlordA);
        assert.equal(req.method, "PATCH");
        const payload = JSON.parse(await readRequest(req));
        updatedRoomDefaults.push(payload);
        const changed = payload.rooms.map(({ rentable_space_id, row_version }) => {
          const room = savedRooms.find(({ record }) => record.rentable_space_id === rentable_space_id).record;
          assert.equal(room.row_version, row_version);
          room.advertisement_defaults = { ...room.advertisement_defaults, ...payload.defaults };
          room.row_version++;
          return room;
        });
        return json(res, changed);
      }
      if (pathname === base + "/inventory/summary") return json(res, summary(null, owner));
      if (pathname === base + "/properties") {
        if (propertyFirst && req.method === "POST" && owner === landlordA) {
          const raw = await readRequest(req);
          propertyRequests.push(raw);
          const data = JSON.parse(raw);
          if (legacyPropertySave) {
            if (propertyRequests.length === 1) {
              assert.deepEqual(data.facility_ids, [1]);
              assert.equal(createdProperty, undefined);
              return json(res, { detail: {
                code: "property_registration_schema_outdated",
                message: "The property was not saved. Saved map details and facilities require a database update.",
              } }, 503);
            }
            assert.deepEqual(Object.keys(data).sort(), ["area_id", "client_request_id", "name", "private_address"]);
            assert.notEqual(data.client_request_id, JSON.parse(propertyRequests[0]).client_request_id);
            assert.equal(data.private_address, JSON.parse(propertyRequests[0]).private_address);
            createdProperty = { ...featured[0], ...data, property_id: 41, row_version: 1 };
            return json(res, createdProperty, 201, { ETag: '"1"' });
          }
          assert.deepEqual(Object.keys(data).sort(), ["area_id", "client_request_id", "facility_ids", "location", "name", "private_address"]);
          assert.deepEqual(data.facility_ids, [1]);
          assert.deepEqual(data.location, googleFixture
            ? { source: "google_street_selection", google_place_id: "synthetic-private-place" }
            : { source: "manual" });
          if (!createdProperty) {
            createdProperty = { ...featured[0], ...data, property_id: 41, row_version: 1 };
            delete createdProperty.client_request_id;
            return json(res, { detail: "Synthetic uncertain property response" }, 503);
          }
          assert.equal(raw, propertyRequests[0]);
          return json(res, createdProperty, 200, { ETag: '"1"' });
        }
        const archivedOnly = url.searchParams.get("archived") === "true";



        const properties = owner === landlordB ? (archivedOnly ? [] : secondary) : archivedOnly ? archived : [...featured, ...(createdProperty ? [createdProperty] : [])];
        const search = url.searchParams.get("query")?.trim().toLowerCase();
        const matching = search ? properties.filter(({ name, area_id }) => [name, areas.find((area) => area.area_id === area_id)?.name]
          .some((value) => value?.toLowerCase().includes(search))) : properties;
        const includeCounts = url.searchParams.has("space_counts");
        return json(res, page(matching.map((property) => includeCounts ? {
          ...property, space_counts: summary(property.property_id, owner),
        } : property), url.searchParams, "property_id"));
      }
      if (propertyRoute) {
        const id = Number(propertyRoute[1]);
        const row = (owner === landlordB ? secondary : [...featured, ...archived, ...(createdProperty ? [createdProperty] : [])]).find((property) => property.property_id === id);
        if (!row) return json(res, { detail: "Not found" }, 404);
        if (propertyFirst && propertyRoute[2] && id === 41) {
          const active = savedRooms.length;
          return json(res, { ...summary(id, owner), active_managed_spaces: active, total_spaces: active,
            spaces_without_recorded_rental_status: active,
            linked_spaces: Number(!!draftReceipt), unlinked_spaces: active - Number(!!draftReceipt),
            spaces_with_open_vacancies: 0, spaces_with_current_occupancies: 0 });
        }
        return propertyRoute[2] ? json(res, summary(id, owner)) : json(res, row, 200, { ETag: '"3"' });
      }
      if (pathname === base + "/properties/11/rentable-spaces" && req.method === "POST") {
        singleCalls++;
        return json(res, {}, 500);
      }
      if (/\/properties\/\d+\/rentable-spaces\/bulk$/.test(pathname)) {
        const propertyId = propertyFirst ? 41 : 11;
        if (owner !== landlordA || pathname !== base + `/properties/${propertyId}/rentable-spaces/bulk`) return json(res, {}, 404);
        const chunks = [];
        for await (const chunk of req) chunks.push(chunk);
        const raw = Buffer.concat(chunks).toString();
        const payload = JSON.parse(raw);
        batches.push({ raw, payload });
        assert.equal(payload.confirmed, true);
        assert.equal(new Set(payload.rooms.map((room) => room.client_request_id)).size, payload.rooms.length);
        for (const room of payload.rooms) assert.match(room.client_request_id, /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/);
        const issue = (code, item_indices) => ({ code, item_indices, message: "Synthetic issue" });
        const conflict = (...issues) => json(res, { detail: { code: "bulk_registration_conflict", issues } }, 409);
        if (mode === "conflict") return conflict(issue("space_key_conflict", [0]), issue("client_request_id_conflict", [2]));
        if (mode === "mixed") return conflict(issue("mixed_replay", [0]));
        if (mode === "timeout") {
          await delay(600);
          return json(res, { detail: "Synthetic unavailable" }, 503);
        }
        if (mode === "structural") return json(res, { detail: [{ loc: ["body", "rooms", 1, "name"], type: "value_error", msg: "Synthetic invalid room name" }] }, 422);
        if (typeof mode === "number") return json(res, { detail: "Synthetic unavailable" }, mode);
        const replayed = payload.rooms.every((room) => savedRooms.some((saved) => saved.request === room.client_request_id));
        const records = payload.rooms.map((room) => {
          if (replayed) return savedRooms.find((saved) => saved.request === room.client_request_id).record;
          const record = {
            ...rooms[0], property_id: propertyId, rentable_space_id: 70 + savedRooms.length, name: room.name, space_key: room.space_key,
            archived_at: null, listing_id: null,
            advertisement_defaults: room.advertisement_defaults ?? null,
            rental_state: { as_of_date: stamp.slice(0, 10), listing_status: null, active_vacancy: null,
              current_occupancy: false, future_occupancy: false, reconciliation_required: false, reconciliation_reasons: [] },
          };
          savedRooms.push({ request: room.client_request_id, record });
          return record;
        });
        if (mode === "drop") { res.destroy(); return; }
        if (mode === "503-after-commit") return json(res, { detail: "Synthetic uncertain room response" }, 503);
        if (mode === "slow") await delay(450);
        return json(res, {
          property_id: propertyId, requested_count: records.length, created_count: replayed ? 0 : records.length,
          replayed_count: replayed ? records.length : 0, rooms: records.reverse(),
        }, replayed ? 200 : 201);
      }
      if (propertyFirst && pathname === base + "/properties/41/listing-drafts/bulk") {
        if (owner !== landlordA) return json(res, {}, 404);
        const raw = await readRequest(req);
        draftRequests.push(raw);
        const data = JSON.parse(raw);
        assert.equal(data.confirmed, true);
        assert.equal(data.targets.length, 1);
        const [selected] = data.targets;
        const saved = savedRooms.find(({ record }) => record.rentable_space_id === selected.rentable_space_id);
        assert.equal(saved.record.space_key, "sg-02");
        assert.equal(selected.details.title, "Single Room 02");
        assert.equal(selected.details.room_type, "single_room");
        assert.equal(selected.details.monthly_rent, "3600");
        assert.equal(selected.details.deposit_amount, "900");
        assert.equal(selected.details.address, "Parkview");
        assert.equal(selected.details.area_id, 1);
        assert.equal(selected.details.google_place_id, googleFixture ? "synthetic-private-place" : undefined);
        assert.deepEqual(selected.details.amenities.sort(), ["Parking", "Wi-Fi"]);
        assert.ok(!raw.includes(createdProperty.private_address));
        if (!draftReceipt) {
          draftReceipt = { property_id: 41, client_request_id: data.client_request_id, requested_count: 1,
            drafts: [{ rentable_space_id: selected.rentable_space_id, listing_id: 601, initial_status: "draft" }] };
          saved.record.listing_id = 601;
          saved.record.rental_state.listing_status = "draft";
          return json(res, { detail: "Synthetic uncertain draft response" }, 503);
        }
        assert.equal(raw, draftRequests[0]);
        return json(res, { ...draftReceipt, outcome: "replayed", created_count: 0, replayed_count: 1 });
      }
      const singleRoom = /^\/api\/v1\/users\/me\/rentable-spaces\/(\d+)$/.exec(pathname);
      if (singleRoom && owner === landlordA) {
        const selected = savedRooms.find((room) => room.record.rentable_space_id === Number(singleRoom[1]));
        return selected ? json(res, selected.record, 200, { ETag: '"1"' }) : json(res, {}, 404);
      }
      if (pathname === base + "/rentable-spaces") {
        const requestedProperty = url.searchParams.get("property_id");
        const saved = savedRooms.map(({ record }) => record);
        const values = url.searchParams.has("provisional") ? review : requestedProperty === "11" ? [...rooms, ...saved] : requestedProperty === "41" ? saved : [];
        const activeValues = url.searchParams.get("management_status") === "true"
          ? values.filter((room) => !room.archived_at)
          : values;
        return json(res, page(activeValues, url.searchParams, "rentable_space_id"));
      }
      return json(res, []);
    }

    if (/^\/assets\/[A-Za-z0-9_.-]+$/.test(pathname)) {
      const asset = await readFile(join(root, pathname.slice(1)));
      res.writeHead(200, { "Content-Type": pathname.endsWith(".css") ? "text/css" : "text/javascript" });
      return res.end(asset);
    }
    if (pathname.includes(".")) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": "text/html" });
    res.end(await readFile(join(root, "index.html")));
  } catch (error) {
    res.writeHead(500);
    res.end("Fixture server error");
    console.error(error);
  }
});
let browser;
let socket;
let profile;
let profileRoot;
async function run() {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const url = "http://127.0.0.1:" + server.address().port;
  profileRoot = await realpath(tmpdir());
  profile = await mkdtemp(join(profileRoot, profilePrefix));
  browser = spawn(browserPath, [
    "--remote-debugging-port=0", "--user-data-dir=" + profile,
    "--disable-background-networking", "--disable-component-update", "--no-first-run",
    "--disable-sync", "--disable-gpu", "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost",
    "about:blank",
  ], { windowsHide: true, stdio: ["ignore", "ignore", "pipe"] });
  const debug = await new Promise((done, fail) => {
    const timer = setTimeout(() => fail(Error("Chromium debugging startup timed out")), 12000);
    let output = "";
    browser.stderr.on("data", (chunk) => {
      output += chunk.toString();
      const matched = output.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/);
      if (matched) { clearTimeout(timer); done(Number(matched[1])); }
    });
    browser.on("error", (error) => { clearTimeout(timer); fail(error); });
    browser.on("exit", (code) => { clearTimeout(timer); fail(Error("Chromium exited " + code)); });
  });
  const response = await fetch("http://127.0.0.1:" + debug + "/json/list");
  const targets = await response.json();
  socket = new WebSocket(targets.find((target) => target.type === "page").webSocketDebuggerUrl);
  await new Promise((done, fail) => {
    socket.addEventListener("open", done, { once: true });
    socket.addEventListener("error", fail, { once: true });
  });
  const pending = new Map();
  const exceptions = [];
  let messageId = 0;
  const send = (method, params = {}) => new Promise((done, fail) => {
    const id = ++messageId;
    pending.set(id, { done, fail });
    socket.send(JSON.stringify({ id, method, params }));
  });
  socket.addEventListener("message", ({ data }) => {
    const message = JSON.parse(data);
    if (message.id !== undefined) {
      const request = pending.get(message.id);
      pending.delete(message.id);
      if (request) {
        if (message.error) request.fail(Error(JSON.stringify(message.error)));
        else request.done(message.result);
      }
    } else if (message.method === "Fetch.requestPaused") {
      const allowed = message.params.request.url.startsWith(url + "/");
      const requestId = message.params.requestId;
      void (allowed
        ? send("Fetch.continueRequest", { requestId })
        : send("Fetch.failRequest", { requestId, errorReason: "BlockedByClient" }));
    } else if (message.method === "Runtime.exceptionThrown") {
      const error = message.params.exceptionDetails.exception?.description ?? message.params.exceptionDetails.text;
      console.error("Browser exception:", error);
      exceptions.push(error);
    }
  });
  await send("Page.enable");
  await send("Emulation.setFocusEmulationEnabled", { enabled: true });
  await send("Runtime.enable");
  await send("Fetch.enable", { patterns: [{ urlPattern: "http*" }] });

  if (googleFixture) {
    await send("Page.addScriptToEvaluateOnNewDocument", { source: String.raw`(() => {
      class FixtureAutocomplete extends HTMLElement {}
      customElements.define("fixture-address-picker", FixtureAutocomplete);
      const libraries = {
        places: { PlaceAutocompleteElement: FixtureAutocomplete },
        maps: { Map: class {
          constructor(element) { element.textContent = "Synthetic map preview"; }
          setCenter(position) { window.fixturePrivatePin = position; }
          getZoom() { return 5; }
          setZoom() {}
        } },
        marker: { AdvancedMarkerElement: class {} },
      };
      window.google = { maps: { importLibrary: (name) => Promise.resolve(libraries[name]) } };
    })();` });
  }

  async function evaluate(expression) {
    const data = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (data.exceptionDetails) throw Error(data.exceptionDetails.exception?.description ?? data.exceptionDetails.text);
    return data.result.value;
  }

  async function until(expression, label) {
    for (let i = 0; i < 100; i++) {
      try {
        if (await evaluate(expression)) return;
      } catch (error) {
        if (!/context|navigation/i.test(error.message)) throw error;
      }
      await delay(70);
    }
    throw Error("Timed out: " + label + "\n" + await evaluate("document.body.innerText.slice(0, 1400)"));
  }

  async function has(text) {
    await until("document.body.innerText.includes(" + JSON.stringify(text) + ")", text);
  }

  async function click(selector, text) {
    const finder = "Array.from(document.querySelectorAll(" + JSON.stringify(selector) +
      ")).find(node => node.textContent.trim().startsWith(" + JSON.stringify(text) + "))";
    await until("Boolean(" + finder + ")", "control " + selector + " " + text);
    await evaluate(finder + ".click()");
  }

  async function navigate(path) {
    const navigation = await send("Page.navigate", { url: url + path });
    if (navigation.errorText) throw Error("Local browser navigation " + path + ": " + navigation.errorText);
    await until("location.pathname === " + JSON.stringify(path.split(/[?#]/)[0]), path);
  }

  async function viewport(width, height, mobile = false) {
    await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await send("Emulation.setTouchEmulationEnabled", { enabled: mobile });
  }

  async function screenshot(name, top = 0) {
    if (!out) return;
    await until("document.readyState === 'complete'", "screenshot layout ready");
    await evaluate("window.scrollTo({top: " + top + ", behavior: 'instant'})");
    await delay(180);
    const result = await send("Page.captureScreenshot", { format: "png", fromSurface: true, captureBeyondViewport: false });
    await mkdir(out, { recursive: true });
    await writeFile(join(out, name + ".png"), Buffer.from(result.data, "base64"));
  }

  const route = "/landlord/properties/11/rooms/bulk";
  const form = ".inventory-bulk form";
  const bulk = ".inventory-bulk";
  const rows = ".bulk-room-row";
  const selector = (value) => "document.querySelector(" + JSON.stringify(value) + ")";
  const valueOf = (value) => evaluate(selector(value) + ".value");
  async function edit(value, next) {
    await until("Boolean(" + selector(value) + ")", "editable field " + value);
    await evaluate('((input) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, '
      + JSON.stringify(next) + '); input.dispatchEvent(new Event("input", { bubbles: true })); })(' + selector(value) + ')');
  }
  async function key(name, windowsVirtualKeyCode) {
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: name, code: name, windowsVirtualKeyCode, ...(name === "Enter" ? { text: "\r", unmodifiedText: "\r" } : {}) });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: name, code: name, windowsVirtualKeyCode });
  }
  const rowField = (number, field) => rows + ":nth-child(" + number + ") input[id^='bulk-" + field + "-']";
  const submit = () => click(form + ' button[type="submit"]', "Register");
  const confirm = () => evaluate(selector(form + " input[type=checkbox]") + ".click()");
  const countRows = (count) => until("document.querySelectorAll(" + JSON.stringify(rows) + ").length === " + count, count + " room rows");
  async function openAdvanced() {
    await until("Boolean(document.querySelector('.inventory-advanced-rooms'))", "Advanced management");
    if (!(await evaluate("document.querySelector('.inventory-advanced-rooms').open"))) {
      await click(".inventory-advanced-rooms > summary", "Advanced management");
    }
  }
  async function batchName(name) {
    await click(bulk + " button", "Add a room manually");
    await edit(rows + ":last-child input[id^='bulk-name-']", name);
  }
  if (groupFixture) {
    const groupForm = ".group-operation";
    async function fillGroup(selector, next) {
      await until("Boolean(" + selectorExpression(selector) + ")", selector);
      await evaluate(`((node) => {
        const kind = node instanceof HTMLSelectElement ? HTMLSelectElement : node instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
        Object.getOwnPropertyDescriptor(kind.prototype, "value").set.call(node, ${JSON.stringify(next)});
        node.dispatchEvent(new Event(kind === HTMLSelectElement ? "change" : "input", {bubbles:true}));
      })(${selectorExpression(selector)})`);
    }
    const selectorExpression = (value) => "document.querySelector(" + JSON.stringify(value) + ")";
    async function total(expected) {
      await until("document.querySelector('.group-property-counts dd')?.textContent === " + JSON.stringify(String(expected)), "registered rooms: " + expected);
    }
    async function reviewGroup() {
      await click(groupForm + " button", "Review changes");
      await until("Boolean(document.querySelector('.group-operation h4'))", "group confirmation");
      await evaluate("document.querySelector('.group-operation input[type=checkbox]').click()");
      await click(groupForm + " button", "Confirm changes");
    }
    await viewport(1440, 1000);
    await navigate("/login");
    await until("Boolean(document.querySelector('#auth-heading'))", "sign-in page");
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
    for (const count of [5, 20, 50, 100]) {
      await navigate("/landlord/properties/" + (1000 + count));
      await total(count);
      assert.equal(await evaluate("document.querySelectorAll('.accommodation-group').length"), 1);
      assert.equal(await evaluate("document.querySelectorAll('.inventory-room-card').length"), 0);
      assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.group-property-counts dd'), node => node.textContent)"),
        [String(count), "1", "1", "1", "0", String(count - 2)]);
      await viewport(390, 880, true);
      assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
      await viewport(1440, 1000);
    }

    await click(".accommodation-group button", "Edit group");
    await fillGroup("#property-group-monthly_rent", "3475");
    await reviewGroup();
    await has("Group defaults saved.");
    await total(100);
    const editRequest = groupWrites.find(({ kind }) => kind === "room-defaults");
    assert.equal(editRequest.payload.rooms.length, 100);
    assert.deepEqual(editRequest.payload.defaults, { monthly_rent: "3475" });
    assert.equal(managedGroups.get(1100).rooms[0].rental_state.current_occupancy, true);
    assert.equal(managedGroups.get(1100).rooms[0].listing_id, 1100801);

    await navigate("/landlord/properties/1005");
    await total(5);
    await click(".property-toolbar > button", "Add rooms");
    const groupKey = await evaluate("document.querySelector('.group-operation select').options[1].value");
    await fillGroup(".group-operation select", groupKey);
    assert.equal(await evaluate("document.querySelector('#property-group-room_type')"), null);
    await fillGroup(groupForm + " input[type=number]", "2");
    await reviewGroup();
    await has("The outcome could not be confirmed");
    await click(groupForm + " button", "Retry same request");
    await has("Rooms registered.");
    await total(7);
    const [first, replay] = groupWrites.filter(({ kind }) => kind === "rentable-spaces/bulk");
    assert.equal(first.raw, replay.raw);
    assert.equal(first.payload.rooms.length, 2);
    assert.equal(first.payload.rooms[0].advertisement_defaults.monthly_rent, "3200.00");

    await click(".property-toolbar > button", "Add rooms");
    await fillGroup(groupForm + " input[type=number]", "1");
    await fillGroup("#property-group-room_type", "shared_room");
    await fillGroup("#property-group-monthly_rent", "2300");
    await fillGroup("#property-group-deposit_amount", "0");
    await fillGroup("#property-group-description", "Room with shared facilities");
    await reviewGroup();
    await has("Rooms registered.");
    await total(8);
    assert.equal(await evaluate("document.querySelectorAll('.accommodation-group').length"), 2);

    await click(".accommodation-group:first-child button", "Prepare advertisements");
    await fillGroup(groupForm + " input[type=number]", "1");
    await fillGroup(groupForm + " input[type=date]", "2030-02-04");
    await fillGroup(groupForm + " input[inputmode=decimal]", "3250");
    await reviewGroup();
    await has("Advertisement drafts prepared.");
    await total(8);
    assert.equal(groupWrites.find(({ kind }) => kind === "listing-drafts/bulk").payload.targets.length, 1);
    assert.equal(await evaluate("document.querySelectorAll('.inventory-room-card').length"), 0);

    await viewport(390, 880, true);
    await click(".accommodation-group:first-child button", "Update availability");
    await has("Confirmed vacant now: 1");
    await fillGroup(groupForm + " input[type=number]", "2");
    await fillGroup(groupForm + " input[type=date]", "2030-02-04");
    await click(groupForm + " button", "Review changes");
    await has("Only 1 room meets the recorded tenancy");
    assert.equal(groupWrites.filter(({ kind }) => kind === "vacancies/bulk").length, 0);
    await fillGroup(groupForm + " input[type=number]", "1");
    await reviewGroup();
    await has("Upcoming vacancies prepared.");
    await total(8);
    assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.group-property-counts dd'), node => node.textContent)"),
      ["8", "1", "1", "1", "1", "6"]);
    assert.equal(await evaluate("document.querySelectorAll('.inventory-room-card').length"), 0);
    assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
    await openAdvanced();
    await has("Synthetic room 1");
    assert.deepEqual(exceptions, []);
    console.log("Group workspace: 5, 20, 50 and 100 rooms, atomic 100-room edit, quantity registration and exact retry, private advertisement draft, eligibility-aware upcoming opening and mobile layout.");
    return;
  }
  if (lifecycleFixture) {
    await viewport(390, 880, true);
    await navigate("/login");
    await until("Boolean(document.querySelector('#auth-heading'))", "sign-in page");
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
    await navigate("/landlord/properties");
    await has("Willow House");
    await evaluate("window.confirm = (message) => { window.lastConfirmation = message; return false; }");
    await click(".inventory-property-card button", "Archive property");
    assert.equal(calls.filter(({ method }) => method === "POST").length, 0);
    await evaluate("window.confirm = (message) => { window.lastConfirmation = message; return true; }");
    await click("button", "Archive property");
    await has("Archiving and restoring inventory are currently unavailable.");
    lifecycleEnabled = true;
    await click("button", "Archive property");
    await has("Archive all child spaces explicitly before archiving the property.");
    await click(".inventory-property-card a", "Manage property");
    await openAdvanced();
    await has("Garden room");
    await click("summary", "More room actions");
    await click("button", "Archive room");
    await has("Close or withdraw the active listing before archiving.");

    await click(".inventory-room-card a", "Review listing status");
    await has("Close advertisement");
    await evaluate("window.confirm = (message) => { window.lastConfirmation = message; return true; }");
    await click("button", "Close advertisement");
    await has("Advertisement closed. The room is still in your property inventory.");
    assert.equal(lifecycleListing.status, "closed");
    assert.equal(lifecycleRoom.archived_at, null);

    await navigate("/landlord/properties/11");
    await openAdvanced();
    await has("Garden room");
    await evaluate("window.confirm = () => true");
    await click("summary", "More room actions");
    await click("button", "Archive room");
    await has("Garden room was archived.");
    await has("No active rooms at this property");
    await until("document.querySelector('.inventory-metrics dd')?.textContent === '0'", "updated active room count");
    await click("button", "Archived rooms");
    await has("Archived room");
    await until("Boolean(document.querySelector('.inventory-back'))", "back to property portfolio");
    await evaluate("document.querySelector('.inventory-back').click()");
    await has("Willow House");
    await click(".inventory-property-card button", "Archive property");
    await has("Willow House was archived.");
    await has("No active properties yet");
    await until("document.querySelector('.inventory-metrics dd')?.textContent === '0'", "portfolio counts refreshed");
    await click(".inventory-portfolio-toolbar button", "Archived");
    await click(".inventory-property-card button", "Restore property");
    await has("Willow House was restored.");
    await has("No archived properties");
    await until("document.querySelector('.inventory-metrics dd')?.textContent === '1'", "restored property counted");
    await click(".inventory-portfolio-toolbar button", "Active");
    await click(".inventory-property-card a", "Manage property");
    await openAdvanced();
    await click("button", "Archived rooms");
    await click("summary", "More room actions");
    await click("button", "Restore room");
    await has("Garden room was restored.");
    await click("button", "Active rooms");
    await until("Boolean(document.querySelector('.inventory-room-card'))", "restored room is in active inventory");
    assert.equal(lifecycleRoom.archived_at, null);
    assert.equal(lifecycleListing.status, "closed");
    assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
    await navigate("/landlord/properties");
    for (const width of [320, 390, 768, 1440]) {
      await viewport(width, 880, width < 768);
      assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"), "Portfolio fits at " + width);
    }
    await navigate("/landlord#account");
    await has("Profile details");
    await has("WhatsApp relay settings");
    for (const width of [320, 390, 768, 1440]) {
      await viewport(width, 880, width < 768);
      assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"), "Account profile fits at " + width);
    }
    assert.deepEqual(exceptions, []);
    console.log("Portfolio and room archive/restore, blocked changes, close advertisement, and responsive profile checks passed.");
    return;
  }
  if (propertyFirst) {
    const privateAddress = "27 Synthetic Lane, Parkview, Johannesburg, 2193";
    async function responsive(label) {
      for (const width of [320, 390, 430, 768, 1440]) {
        await viewport(width, width < 760 ? 880 : 1120, width < 760);
        const sizes = await evaluate("({ visible: innerWidth, page: document.documentElement.scrollWidth })");
        assert.ok(sizes.page <= sizes.visible, label + " overflows at " + width + ": " + JSON.stringify(sizes));
      }
    }
    async function fill(selector, next) {
      await until("Boolean(document.querySelector(" + JSON.stringify(selector) + "))", selector);
      await evaluate(`((input) => {
        const select = input instanceof HTMLSelectElement;
        const prototype = select ? HTMLSelectElement.prototype : input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(prototype, "value").set.call(input, ${JSON.stringify(next)});
        input.dispatchEvent(new Event(select ? "change" : "input", { bubbles: true }));
      })(document.querySelector(${JSON.stringify(selector)}))`);
    }
    await viewport(1440, 1120);
    await navigate("/login");
    await until("Boolean(document.querySelector('#auth-heading'))", "sign-in page");
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
    await navigate("/landlord/properties/new");
    await has("Property name");
    await edit(".inventory-registration-form input[maxlength='150']", "Sunrise Accommodation");
    if (googleFixture) {
      await until("Boolean(document.querySelector('fixture-address-picker'))", "synthetic Google picker");
      assert.equal(await evaluate("document.querySelectorAll('fixture-address-picker').length"), 1);
      await evaluate(`(() => {
        const prediction = new Event("gmp-select");
        prediction.placePrediction = { toPlace: () => ({ id: "not-a-street", types: ["locality"], formattedAddress: "Parkview",
          location: { toJSON: () => ({ lat: -26.16, lng: 28.04 }) }, fetchFields: async () => {} }) };
        document.querySelector("fixture-address-picker").dispatchEvent(prediction);
      })()`);
      await has("Select a street address or enter the property address manually.");
      const streetSelection = `(() => {
        const prediction = new Event("gmp-select");
        prediction.placePrediction = { toPlace: () => ({
          id: "synthetic-private-place",
          types: ["street_address"],
          formattedAddress: ${JSON.stringify(privateAddress)},
          location: { toJSON: () => ({ lat: -26.16, lng: 28.04 }) },
          addressComponents: [
            { types: ["sublocality_level_1"], longText: "Parkview" },
            { types: ["locality"], longText: "Johannesburg" },
            { types: ["postal_code"], longText: "2193" },
          ],
          fetchFields: async ({ fields }) => { window.fixtureFields = fields; },
        }) };
        document.querySelector("fixture-address-picker").dispatchEvent(prediction);
      })()`;
      await evaluate(streetSelection);
      await has("Synthetic map preview");
      await has("Public locality: Parkview");
      await until("window.fixturePrivatePin?.lat === -26.16", "private preview pin");
      assert.ok((await evaluate("window.fixtureFields")).includes("addressComponents"));
      assert.equal(await evaluate("document.querySelector('input[autocomplete=street-address]')"), null);
      assert.equal(await evaluate("document.querySelector('.inventory-registration-form button[type=submit]').disabled"), true);
      await click("button", "Enter address manually");
      assert.equal(await valueOf("input[autocomplete=street-address]"), "");
      await click("button", "Use map search");
      await until("Boolean(document.querySelector('fixture-address-picker'))", "picker reopened");
      await evaluate(streetSelection);
      await has("Public locality: Parkview");
      await evaluate("document.querySelector('.property-address input[type=checkbox]').click()");
    } else {
      await click("button", "Enter address manually");
      await edit("input[autocomplete=street-address]", privateAddress);
      await edit("#property-area-search", "Parkview");
      await click(".workspace-area-options button", "Parkview");
      await has("Public locality: Parkview");
    }
    await click(".property-address summary", "Property facilities (optional)");
    await until("Array.from(document.querySelectorAll('.property-address label')).some(node => node.textContent.trim() === 'Wi-Fi')", "property facility catalogue loaded");
    await evaluate("Array.from(document.querySelectorAll('.property-address label')).find(node => node.textContent.trim() === 'Wi-Fi').querySelector('input').click()");
    const contrast = await evaluate(`(() => {
      const style = getComputedStyle(document.querySelector(".inventory-registration-form button[type=submit]"));
      const luminance = (color) => color.match(/\\d+/g).slice(0, 3).map((number, index) => {
        const channel = Number(number) / 255;
        const linear = channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
        return linear * [.2126, .7152, .0722][index];
      }).reduce((sum, channel) => sum + channel);
      const [light, dark] = [luminance(style.color), luminance(style.backgroundColor)].sort((a, b) => b - a);
      return (light + .05) / (dark + .05);
    })()`);
    assert.ok(contrast >= 4.5, "Save property contrast is " + contrast);
    await responsive("property registration");
    await screenshot(googleFixture ? "desktop-property-map-fixture" : "desktop-property-registration");
    await viewport(390, 880, true);
    await screenshot(googleFixture ? "mobile-property-map-fixture" : "mobile-property-registration");
    await click(".inventory-registration-form button[type=submit]", "Save property");
    if (legacyPropertySave) {
      await has("The property was not saved.");
      assert.equal(propertyRequests.length, 1);
      assert.equal(createdProperty, undefined);
      await click("button", "Save basic property");
      await has("Property registered");
      assert.equal(propertyRequests.length, 2);
      assert.equal(createdProperty.private_address, privateAddress);
      assert.deepEqual(exceptions, []);
      console.log("Legacy schema: the original save preserved its optional details until the owner explicitly chose a basic save.");
      return;
    }
    await has("We could not confirm whether the property was saved");
    await click("button", "Retry same property");
    await has("Property registered");
    assert.equal(propertyRequests.length, 2);
    assert.equal(JSON.parse(propertyRequests[0]).private_address, privateAddress);
    assert.equal(JSON.parse(propertyRequests[0]).area_id, 1);
    await until("Boolean(document.querySelector('.property-cover input[type=file]:not([disabled])'))", "cover photo control after registering");
    await evaluate(`(() => {
      const input = document.querySelector('.property-cover input[type=file]');
      const bytes = Uint8Array.from(atob(${JSON.stringify(coverFixture.toString('base64'))}), (value) => value.charCodeAt(0));
      const transfer = new DataTransfer();
      transfer.items.add(new File([bytes], 'cover.png', { type: 'image/png' }));
      input.files = transfer.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await has("Cover photo saved.");
    await until("document.querySelector('.property-cover img')?.naturalWidth > 0", "private cover photo preview");
    await click(".inventory-registration a", "Add rooms");
    await has("Generate numbered rooms");
    await has("Shared room details (optional)");
    await fill("#bulk-group-room_type", "shared_room");
    await fill("#bulk-group-description", "A sharing room rented as one unit.");
    await fill("#bulk-group-monthly_rent", "5200");
    await fill("#bulk-group-deposit_amount", "1200");
    await edit("#bulk-prefix", "Sharing Room");
    await edit(".bulk-generator-fields input[type=number]", "5");
    await edit(".bulk-generator-fields label:last-child input", "SH");
    await click("button", "Generate rooms");
    await countRows(5);
    await evaluate("Array.from(document.querySelectorAll('button')).find(node => node.textContent.trim()==='Add Another Room Group').focus()");
    await key("Enter", 13);
    await until("document.activeElement.id === 'bulk-prefix'", "new group focuses its name");
    await edit("#bulk-prefix", "Single Room");
    await edit(".bulk-generator-fields input[type=number]", "3");
    await edit(".bulk-generator-fields label:last-child input", "SG");
    await fill("#bulk-group-room_type", "single_room");
    await fill("#bulk-group-description", "A whole single room near the park.");
    await fill("#bulk-group-monthly_rent", "3400");
    await fill("#bulk-group-deposit_amount", "900");
    await evaluate("Array.from(document.querySelectorAll('.bulk-generator .draft-checkbox')).filter(node => node.textContent.trim()==='Parking').at(-1).querySelector('input').click()");
    await click("button", "Add group rooms to review");
    await countRows(8);
    assert.equal(await valueOf(rowField(1, "reference")), "sh-01");
    assert.equal(await valueOf(rowField(7, "reference")), "sg-02");
    await click(rows + ":nth-child(7) summary", "Advertisement defaults for Single Room 02");
    await edit("#bulk-terms-7-monthly_rent", "3600");
    assert.equal(await valueOf("#bulk-terms-6-monthly_rent"), "3400");
    assert.equal(await valueOf("#bulk-terms-8-monthly_rent"), "3400");
    assert.equal(await valueOf("#bulk-terms-1-monthly_rent"), "5200");
    await responsive("room group review");
    await screenshot("desktop-room-groups");
    await viewport(390, 880, true);
    await screenshot("mobile-room-groups");
    await evaluate("document.querySelector('.bulk-confirmation input').click()");
    mode = "503-after-commit";
    await submit();
    await has("Retry same batch");
    mode = "create";
    await click("button", "Retry same batch");
    await has("8 rooms already saved at Sunrise Accommodation");
    assert.equal(await evaluate("document.querySelectorAll('.landlord-inventory h1').length"), 1);
    await has("No duplicates were added.");
    await responsive("room registration confirmation");
    const actionLayout = `(() => {
      const property = document.querySelector('.bulk-receipt-actions a').getBoundingClientRect();
      const ads = document.querySelector('.bulk-receipt-actions .secondary-button').getBoundingClientRect();
      const disclosure = document.querySelector('.bulk-receipt-rooms summary').getBoundingClientRect();
      return { propertyTop: property.top, adTop: ads.top, adBottom: ads.bottom, disclosureTop: disclosure.top };
    })()`;
    const desktopActions = await evaluate(actionLayout);
    assert.ok(Math.abs(desktopActions.propertyTop - desktopActions.adTop) <= 4);
    await screenshot("desktop-room-registration-confirmation");
    await viewport(390, 880, true);
    const mobileActions = await evaluate(actionLayout);
    assert.ok(mobileActions.propertyTop < mobileActions.adTop && mobileActions.adBottom < mobileActions.disclosureTop);
    await screenshot("mobile-room-registration-confirmation");
    await viewport(1440, 1120);
    assert.equal(batches.length, 2);
    assert.equal(new Set(batches.map(({ raw }) => raw)).size, 1);
    assert.equal(savedRooms.length, 8);
    assert.equal(new Set(savedRooms.map(({ record }) => record.space_key)).size, 8);
    assert.equal(savedRooms.filter(({ record }) => record.listing_id !== null).length, 0);
    await click("button", "Choose rooms to advertise");
    await has("Only selected rooms can receive drafts here");
    await evaluate("Array.from(document.querySelectorAll('.draft-room-list label')).find(label => label.textContent.trim()==='Single Room 02').querySelector('input').click()");
    await until("Array.from(document.querySelectorAll('button')).some(node => node.textContent.trim()==='Review selected rooms' && !node.disabled)", "draft options loaded");
    await click("button", "Review selected rooms");
    await has("Public locality: Parkview");
    await has("Private property address: " + privateAddress);
    assert.equal(await evaluate("document.querySelector('.draft-editor input[id$=-address]')"), null);
    await fill(".draft-editor input[type=date]", "2026-12-20");
    await click("button", "Review advertisement drafts");
    await has("Each room gets its own advertisement");
    await responsive("draft review");
    await screenshot("desktop-selective-draft");
    await viewport(390, 880, true);
    await screenshot("mobile-selective-draft");
    await evaluate("document.querySelector('.draft-confirmation input').click()");
    await click("button", "Create 1 draft");
    await has("Retry exact batch");
    await click("button", "Retry exact batch");
    await has("Advertisements prepared");
    assert.equal(draftRequests.length, 2);
    assert.equal(savedRooms.filter(({ record }) => record.listing_id !== null).length, 1);
    assert.equal(savedRooms.filter(({ record }) => record.rental_state.active_vacancy !== null).length, 0);
    await click("a.inventory-link", "Back to property");
    await openAdvanced();
    await has("Active rooms");
    await until("Array.from(document.querySelectorAll('dt')).some(node => node.textContent.trim()==='Registered rooms' && node.nextElementSibling?.textContent.trim()==='8')", "managed capacity stays eight");
    await has("Single Room 02");
    await until("document.querySelector('.property-cover img')?.naturalWidth > 0", "saved property photo on the property page");
    await evaluate("Array.from(document.querySelectorAll('.property-room-select')).filter(node => /Sharing Room 0[12]/.test(node.textContent)).forEach(node => node.querySelector('input').click())");
    await click("button", "Edit details for 2 selected rooms");
    await fill("#selected-room-monthly_rent", "5300");
    await evaluate("Array.from(document.querySelectorAll('.property-room-defaults label')).find(node => node.textContent.includes('Apply these changes')).querySelector('input').click()");
    await click("button", "Save room details");
    await has("Room details saved.");
    assert.deepEqual(updatedRoomDefaults.map(({ defaults }) => defaults), [{ monthly_rent: '5300' }]);
    assert.equal(savedRooms.find(({ record }) => record.space_key === 'sh-03').record.advertisement_defaults.monthly_rent, '5200');
    await screenshot("mobile-private-inventory");
    assert.ok(!calls.some(({ method, pathname }) => method !== "GET" && /vacancies|occupancies|notifications|moderation/.test(pathname)));
    const handoffRoomReads = calls.filter(({ method, pathname }) => method === "GET" && /\/rentable-spaces\/\d+$/.test(pathname)).length;
    assert.equal(handoffRoomReads, 0);
    await click(".property-add-rooms summary", "Manual room registration");
    await click(".property-add-rooms a", "Copy details from an existing room");
    await has("Copy details from");
    const source = savedRooms.find(({ record }) => record.space_key === 'sh-01').record;
    await fill(".property-defaults-source select", String(source.rentable_space_id));
    await click("button", "Use saved details");
    assert.equal(await valueOf("#bulk-group-monthly_rent"), "5300");
    assert.equal(await valueOf("#bulk-group-description"), "A sharing room rented as one unit.");
    await click(".workspace-account summary", "Alex Demo");
    await click(".workspace-account button", "Sign out");
    await until("sessionStorage.getItem('room-rental-access-token') === null", "previous owner session is closed");
    await navigate("/login");
    await until("Boolean(document.querySelector('#auth-heading'))", "return from sign-in");
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
    registeredLocalityOutage = true;
    const nextRoom = savedRooms.find(({ record }) => record.space_key === "sg-03").record;
    await navigate("/landlord/rooms/new/" + nextRoom.rentable_space_id);
    await has("The registered locality is temporarily unavailable");
    const editor = "#listing-form form";
    await until("document.querySelector('#listing-form textarea')?.value === 'A whole single room near the park.'", "durable description prefills the later draft");
    assert.equal(await valueOf(editor + " input[type=number][min='0.01']"), "3400");
    await until("Array.from(document.querySelectorAll('.landlord-amenities label')).filter(node => /Wi-Fi|Parking/.test(node.textContent)).every(node => node.querySelector('input').checked) && document.querySelectorAll('.landlord-amenities input:checked').length === 2", "property and room amenities are prefilled");
    await fill(editor + " textarea", "New description during locality outage");
    assert.equal(await evaluate("document.querySelector('#listing-form button[type=submit]').disabled"), true);
    assert.equal(await evaluate("document.querySelector('#listing-form input[autocomplete=street-address]')"), null);
    await click("button", "Retry locality");
    await has("Public locality: Parkview");
    assert.equal(await valueOf(editor + " textarea"), "New description during locality outage");
    assert.equal(await valueOf(editor + " input[type=number][min='0.01']"), "3400");
    await has("Private property address: " + privateAddress);
    await has(googleFixture ? "Renters see an approximate map location." : "This property has no saved map location.");
    assert.equal(await valueOf(editor + " input[maxlength='150']"), nextRoom.name);
    assert.equal(await evaluate("document.querySelector('#listing-form input[autocomplete=street-address], #listing-form input[list], #listing-form fixture-address-picker')"), null);
    await screenshot("mobile-returning-room-defaults");
    await fill(editor + " input[type=date]", "2027-02-01");
    await evaluate("document.querySelector('.advertisement-suggestion-confirmation input').click()");
    await click("button", "Save draft");
    await until("location.hash.includes('933')", "saved room draft opens advertisements");
    assert.equal(singleAdvertisementRequests.length, 1);
    assert.equal(singleAdvertisementRequests[0].area_id, 1);
    assert.equal(singleAdvertisementRequests[0].address, "Parkview");
    assert.equal(singleAdvertisementRequests[0].google_place_id, googleFixture ? "synthetic-private-place" : null);
    assert.equal(singleAdvertisementRequests[0].latitude, null);
    assert.equal(singleAdvertisementRequests[0].longitude, null);
    assert.equal(nextRoom.advertisement_defaults.description, "A whole single room near the park.");
    assert.ok(!JSON.stringify(singleAdvertisementRequests[0]).includes(privateAddress));
    assert.equal(draftRequests.length, 2);
    await navigate("/landlord/rooms");
    await has("No advertisements yet.");
    await click("a.landlord-add-listing", "Prepare advertisement");
    await has("Choose a room to advertise");
    await fill(".advertisement-source-label select", "41");
    await click(".advertisement-target-list a", "Single Room 03");
    await has("Advertisement for Single Room 03");
    const approvedArea = createdProperty.area_id;
    createdProperty.area_id = null;
    await navigate("/landlord/properties/41");
    await navigate("/landlord/rooms/new/" + nextRoom.rentable_space_id);
    await has("Set an approved public locality on the property to reuse it for every room.");
    assert.equal(await evaluate("document.querySelector('#listing-form button[type=submit]').disabled"), true);
    assert.equal(await evaluate("document.querySelector('#listing-form input[list], #listing-form input[autocomplete=street-address]')"), null);
    assert.equal(await evaluate("document.querySelector('#listing-form .inherited-advertisement-location a').pathname"), "/landlord/properties/41/edit");
    createdProperty.area_id = approvedArea;
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-b')");
    await navigate("/landlord/properties/41/rooms/bulk");
    await has("This inventory could not be found or is unavailable to your account");
    assert.ok(!(await evaluate("document.body.innerText")).includes("Sunrise Accommodation"));
    assert.deepEqual(exceptions, []);
    console.log(JSON.stringify({ location: googleFixture ? "synthetic Google selection" : "manual fallback", widths: [320, 390, 430, 768, 1440],
      requests: Object.fromEntries([...new Set(calls.map(({ method, pathname }) => method + " " + pathname))].map((key) => [key, calls.filter(({ method, pathname }) => method + " " + pathname === key).length])),
      registered: savedRooms.length, prepared: 1, individualRoomReadsInRegistrationHandoff: handoffRoomReads, savePropertyContrast: Number(contrast.toFixed(2)) }, null, 2));
    return;
  }

  await viewport(1440, 1120);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "login");
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
  await navigate("/landlord/properties/11");
  await has("Willow House");
  await openAdvanced();
  await click(".property-add-rooms summary", "Manual room registration");
  await click(".inventory-management a", "One room");
  await has("Room name or number");
  await until("location.pathname.endsWith('/rooms/new')", "legacy new room route");
  await navigate("/landlord/properties/11");
  await openAdvanced();
  await click(".property-add-rooms summary", "Manual room registration");
  await click(".inventory-management a", "Several similar rooms");
  await until("location.pathname.endsWith('/rooms/bulk')", "bulk entry point");
  await has("Generate numbered rooms");
  await edit(form + " label:nth-of-type(3) input", "8");
  await delay(200);
  await evaluate("document.querySelector('#bulk-generate').focus()");
  assert.equal(await evaluate("document.activeElement.id"), "bulk-generate");
  await key("Enter", 13);
  await countRows(5);
  assert.equal(await valueOf(rowField(1, "name")), "Room 08");
  assert.equal(await valueOf(rowField(5, "reference")), "room-12");
  assert.equal(await evaluate("document.activeElement.id"), "bulk-review-heading");
  await edit(rowField(1, "name"), "Garden Room");
  assert.equal(await valueOf(rowField(1, "reference")), "garden-room");
  await edit(rowField(1, "reference"), "annex-1");
  await edit(rowField(1, "name"), "Garden Room Ensuite");
  assert.equal(await valueOf(rowField(1, "reference")), "annex-1");
  await click(bulk + " button", "Add a room manually");
  await countRows(6);
  await until("document.activeElement.id.startsWith('bulk-name-')", "manual room input focused");
  await key("Tab", 9);
  assert.match(await evaluate("document.activeElement.id"), /^bulk-reference-/);
  await evaluate(selector(rows + ":nth-child(6) button") + ".click()");
  await countRows(5);
  await click(bulk + " button", "Generate rooms");
  await has("will replace the room declarations you edited");
  await click(bulk + " button", "Keep current rooms");
  assert.equal(await valueOf(rowField(1, "name")), "Garden Room Ensuite");
  await edit(form + " label:nth-of-type(2) input", "31");
  await click(bulk + " button", "Generate rooms");
  await has("a quantity from 1 to 30");
  await edit(form + " label:nth-of-type(2) input", "30");
  await edit(form + " label:nth-of-type(3) input", "1");
  await click(bulk + " button", "Generate rooms");
  await click(bulk + " button", "Replace room list");
  await countRows(30);
  assert.equal(await valueOf(rowField(30, "reference")), "room-30");
  assert.equal(await evaluate(selector("#bulk-add-row") + ".disabled"), true);
  assert.equal(await evaluate(selector(form + ' button[type="submit"]') + ".disabled"), true);
  await screenshot("desktop-30-room-batch");
  await edit(rowField(2, "reference"), " ROOM-01 ");
  await has("Use a different physical reference for each room");
  await confirm();
  await submit();
  assert.equal(batches.length, 0);
  await until(selector(rowField(1, "reference")) + " === document.activeElement", "duplicate error focus");
  await edit(rowField(2, "reference"), "room-02");
  assert.equal(await evaluate(selector(form + " input[type=checkbox]") + ".checked"), false);
  mode = "conflict";
  await confirm();
  await submit();
  await has("This physical reference is already registered");
  assert.equal(savedRooms.length, 0);
  assert.equal(await evaluate(selector(rowField(1, "reference")) + ".getAttribute('aria-invalid')"), "true");
  assert.equal(await evaluate(selector(rowField(2, "reference")) + ".getAttribute('aria-invalid')"), null);
  assert.match(await evaluate(selector(rows + ":nth-child(3)") + ".textContent"), /request ID has already been used/);
  await screenshot("desktop-reference-conflict");
  await viewport(390, 1100, true);
  assert.equal(await evaluate("document.documentElement.scrollWidth <= innerWidth"), true);
  await click(bulk + " button", "Review declaration 1");
  await until(selector(rowField(1, "reference")) + " === document.activeElement", "mapped conflict field focused");
  await screenshot("mobile-reference-conflict", 330);
  await edit(rowField(1, "reference"), "west-annex-1");
  mode = "slow";
  await confirm();
  await evaluate(selector(form + ' button[type="submit"]') + ".click(); " + selector(form + ' button[type="submit"]') + ".click()");
  await has("Registering rooms together");
  assert.equal(await evaluate(selector(rowField(1, "reference")) + ".matches(':disabled')"), true);
  await has("30 rooms added to Willow House");
  await has("Your rooms are saved privately.");
  assert.equal(batches.length, 2);
  assert.equal(batches[1].payload.rooms.length, 30);
  assert.notEqual(batches[0].payload.rooms[0].client_request_id, batches[1].payload.rooms[0].client_request_id);
  assert.deepEqual(batches[0].payload.rooms.slice(1), batches[1].payload.rooms.slice(1));
  assert.equal(savedRooms.length, 30);
  await until("document.activeElement.id === 'bulk-saved'", "success heading focused");
  assert.equal(await evaluate("document.querySelector('.bulk-receipt-rooms').open"), false);
  await evaluate("document.querySelector('.bulk-receipt-rooms summary').focus()");
  await key("Enter", 13);
  await until("document.querySelector('.bulk-receipt-rooms').open", "keyboard opens registered rooms");
  assert.equal(await evaluate("document.querySelectorAll('.bulk-registered-rooms li').length"), 30);
  assert.equal(await evaluate(selector(".bulk-registered-rooms a") + ".getAttribute('href')"), "/landlord/properties/rooms/99/edit");
  const priorDetails = calls.length;
  await click(bulk + " a", "View property rooms");
  await openAdvanced();
  await has("Room 01");
  await until("Array.from(document.querySelectorAll('.inventory-metrics dd')).some(node => node.textContent === '42')", "updated property room count");
  assert.ok(calls.slice(priorDetails).some((call) => call.pathname.endsWith("/rentable-spaces") && call.query.management_status === "true"));
  assert.ok(calls.slice(priorDetails).some((call) => call.pathname.endsWith("/rentable-spaces") && call.query.property_id === "11"));
  await click(".inventory-back", "");
  await until("Array.from(document.querySelectorAll('.inventory-metrics dd')).some(node => node.textContent === '61')", "updated portfolio room count");
  assert.ok(calls.slice(priorDetails).some((call) => call.pathname.endsWith("/inventory/summary")));
  await until("Boolean(document.querySelector('.inventory-portfolio-heading a[href=\"/landlord/properties/new\"]'))", "Add Property beside title");
  const priorSearches = calls.filter(({ query }) => Object.hasOwn(query, "query")).length;
  await edit(".inventory-property-search input", " Olive Grove ");
  assert.equal(calls.filter(({ query }) => Object.hasOwn(query, "query")).length, priorSearches);
  await click(".inventory-property-search button", "Search");
  await has("Olive Grove");
  const results = await evaluate("Array.from(document.querySelectorAll('.inventory-property-card h3'), heading => heading.textContent)");
  assert.deepEqual(results, ["Olive Grove"]);
  const searchCall = calls.find(({ query }) => query.query === "Olive Grove");
  assert.equal(searchCall.query.archived, "false");
  assert.equal(searchCall.query.cursor, undefined);
  assert.equal(searchCall.query.limit, "6");
  await click(".inventory-property-search button", "Clear search");
  await has("Willow House");
  await edit(".inventory-property-search input", "Nonexistent");
  await click(".inventory-property-search button", "Search");
  await has("No properties match your search");
  console.log("Generation and editing: configurable start, 30-row cap, duplicates, explicit replacement and registration confirmation, keyboard focus, row conflicts, double-submit guard, 201, property and portfolio refresh.");
  await navigate(route);
  await batchName("Garden Room");
  await has("1 of 30 rooms");
  await confirm();
  await evaluate("window.originalInventoryTimeout = AbortSignal.timeout; AbortSignal.timeout = (ms) => window.originalInventoryTimeout(ms === 30000 ? 150 : ms)");
  mode = "timeout";
  await submit();
  await has("We couldn't confirm the batch");
  await evaluate("AbortSignal.timeout = window.originalInventoryTimeout; delete window.originalInventoryTimeout");
  const timedOutRequest = batches.at(-1).raw;
  mode = 503;
  await click(bulk + " button", "Retry same batch");
  await has("Inventory is temporarily unavailable");
  assert.equal(batches.at(-1).raw, timedOutRequest);
  assert.equal(await evaluate(selector(rowField(1, "name")) + ".matches(':disabled')"), true);
  const firstAttempt = batches.at(-1).raw;
  mode = "drop";
  await click(bulk + " button", "Retry same batch");
  await has("We couldn't confirm the batch");
  assert.equal(await evaluate(selector(rowField(1, "name")) + ".matches(':disabled')"), true);
  assert.equal(batches.at(-1).raw, firstAttempt);
  assert.equal(savedRooms.length, 31);
  mode = "create";
  await click(bulk + " button", "Retry same batch");
  await has("1 room already saved at Willow House");
  await has("No duplicates were added.");
  assert.equal(batches.at(-1).raw, firstAttempt);
  assert.equal(savedRooms.length, 31);
  const roomLink = await evaluate(selector(".bulk-registered-rooms a") + ".getAttribute('href')");
  await click(bulk + " button", "Add more rooms");
  await countRows(0);
  assert.equal(await evaluate(selector(form + " input[type=checkbox]") + ".checked"), false);
  await navigate(roomLink);
  await has("Edit room name");
  await until("location.pathname === '/landlord/properties/rooms/100/edit'", "returned room identity used");
  console.log("Recovery: client timeout, 503, dropped response after mock commit, byte-identical retries and 200 replay without duplication.");

  await navigate(route);
  await batchName("Room A");
  await batchName("Room B");
  await confirm();
  mode = "structural";
  await submit();
  await has("Synthetic invalid room name");
  assert.equal(await evaluate(selector(rowField(2, "name")) + ".getAttribute('aria-invalid')"), "true");
  assert.equal(await evaluate(selector(rowField(1, "name")) + ".getAttribute('aria-invalid')"), null);
  assert.equal(await evaluate(selector(rowField(2, "name")) + ".matches(':disabled')"), false);
  await edit(rowField(2, "name"), "Room C");
  await confirm();
  mode = "mixed";
  await submit();
  await has("Some of these rooms were already registered");
  assert.equal(await evaluate(selector(rowField(2, "name")) + ".matches(':disabled')"), true);
  assert.equal(await evaluate("Array.from(document.querySelectorAll('.inventory-bulk button')).some(b => b.textContent === 'Retry same batch')"), false);
  await click(bulk + " a", "Check property rooms");
  await until("location.pathname === '/landlord/properties/11'", "mixed replay verification path");
  await openAdvanced();
  await click(".property-add-rooms summary", "Manual room registration");
  await click(".inventory-management a", "Several similar rooms");
  await countRows(0);
  await edit(form + " label:nth-of-type(2) input", "30");
  await click(bulk + " button", "Generate rooms");
  await countRows(30);
  await screenshot("mobile-30-room-batch");
  assert.equal(await evaluate("document.documentElement.scrollWidth <= innerWidth"), true);
  assert.ok(await evaluate("document.querySelector('#bulk-generate').getBoundingClientRect().height >= 44"));
  const last = selector(rowField(30, "name"));
  await evaluate(last + ".scrollIntoView({block:'center', behavior:'instant'})");
  await until(last + ".getBoundingClientRect().top > 0 && " + last + ".getBoundingClientRect().bottom < innerHeight", "row 30 within viewport");
  console.log("Mobile at 390 CSS pixels: no overflow, 44-pixel generator controls and row 30 reachable by scrolling.");

  const writeCount = batches.length;
  await navigate("/landlord/properties/21");
  await has("Archived property");
  assert.equal(await evaluate("document.querySelector('.property-add-rooms') !== null"), false);
  await navigate("/landlord/properties/21/rooms/bulk");
  await has("Rooms can only be added to an active property");
  assert.equal(await evaluate("document.querySelector('.inventory-bulk form')"), null);
  for (const status of [401, 403, 404]) {
    await navigate(route);
    await batchName("Do not leak " + status);
    mode = status;
    await confirm();
    await submit();
    await has(status === 401 ? "Your session has expired" : status === 403 ? "You don't have permission" : "This property is unavailable");
    assert.equal(await valueOf(rowField(1, "name")), "Do not leak " + status);
  }
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-b')");
  await navigate(route);
  await has("This inventory could not be found or is unavailable to your account");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Do not leak"));
  await navigate("/landlord/properties/31/rooms/bulk");
  await has("Demo B Portfolio");
  await countRows(0);
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-tenant')");
  await navigate(route);
  await has("Landlord access required");
  assert.equal(batches.length, writeCount + 3);
  assert.equal(singleCalls, 0);
  assert.ok(!calls.some((call) => call.method === "POST" && /vacancies|listings|occupancies/.test(call.pathname)));
  assert.deepEqual(exceptions, []);
  console.log("Access: archived routes gated, 401/403/404 preserve input, cross-owner and tenant blocked, second account starts empty. No single-room, listing, vacancy or occupancy writes.");
  if (out) console.log("Four synthetic screenshots saved.");
}

run().catch((error) => { console.error(error); process.exitCode = 1; }).finally(async () => {
  socket?.close();
  server.closeAllConnections();
  server.close();
  if (browser && browser.exitCode === null && browser.signalCode === null && browser.pid) {
    const exit = once(browser, "exit");
    browser.kill();
    await exit;
  }
  if (profile) {
    const target = await realpath(profile);
    if (dirname(target) !== profileRoot || !basename(target).startsWith(profilePrefix)) {
      throw new Error("Unexpected Chromium test profile path");
    }
    await rm(target, { recursive: true, force: true, maxRetries: 5 });
  }
});

