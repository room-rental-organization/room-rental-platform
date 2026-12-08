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
const googleFixture = propertyFirst && process.argv.includes("--google-fixture");
const propertyRequests = [];
const draftRequests = [];
let createdProperty;
let draftReceipt;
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
      if (pathname === "/api/v1/areas") return json(res, areas);
      if (pathname === "/api/v1/amenities") return json(res, propertyFirst ? [{ amenity_id: 1, name: "Wi-Fi" }, { amenity_id: 2, name: "Parking" }] : []);
      if (pathname === "/api/v1/listings") return json(res, []);
      const propertyRoute = pathname.match(/^\/api\/v1\/users\/me\/properties\/(\d+)(\/summary)?$/);
      const inventoryRoute = /\/(inventory\/summary|properties|rentable-spaces)$/.test(pathname) || propertyRoute;
      if (inventoryRoute && ![landlordA, landlordB].includes(owner)) return json(res, {}, owner === tenant ? 403 : 401);
      if (pathname === base + "/inventory/summary") return json(res, summary(null, owner));
      if (pathname === base + "/properties") {
        if (propertyFirst && req.method === "POST" && owner === landlordA) {
          const raw = await readRequest(req);
          propertyRequests.push(raw);
          const data = JSON.parse(raw);
          assert.deepEqual(Object.keys(data).sort(), ["area_id", "client_request_id", "name", "private_address"]);
          if (!createdProperty) {
            createdProperty = { ...featured[0], ...data, property_id: 41, row_version: 1 };
            delete createdProperty.client_request_id;
            return json(res, { detail: "Synthetic uncertain property response" }, 503);
          }
          assert.equal(raw, propertyRequests[0]);
          return json(res, createdProperty, 200, { ETag: '"1"' });
        }
        const archivedOnly = url.searchParams.get("archived") === "true";



        const properties = owner === landlordB ? (archivedOnly ? [] : secondary) : archivedOnly ? archived : featured;
        return json(res, page(properties, url.searchParams, "property_id"));
      }
      if (propertyRoute) {
        const id = Number(propertyRoute[1]);
        const row = (owner === landlordB ? secondary : [...featured, ...archived, ...(createdProperty ? [createdProperty] : [])]).find((property) => property.property_id === id);
        if (!row) return json(res, { detail: "Not found" }, 404);
        if (propertyFirst && propertyRoute[2] && id === 41) {
          const active = savedRooms.length;
          return json(res, { ...summary(id, owner), active_managed_spaces: active, total_spaces: active,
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
        return json(res, page(values, url.searchParams, "rentable_space_id"));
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
    await until("location.pathname === " + JSON.stringify(path.split("?")[0]), path);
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
  async function batchName(name) {
    await click(bulk + " button", "Add a room manually");
    await edit(rows + ":last-child input[id^='bulk-name-']", name);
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
        prediction.placePrediction = { toPlace: () => ({
          id: "synthetic-private-place",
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
      })()`);
      await has("Synthetic map preview");
      await has("Public locality: Parkview");
      await until("window.fixturePrivatePin?.lat === -26.16", "private preview pin");
      assert.ok((await evaluate("window.fixtureFields")).includes("addressComponents"));
      assert.equal(await evaluate("document.querySelector('input[autocomplete=street-address]')"), null);
    } else {
      await click("button", "Enter address manually");
      await edit("input[autocomplete=street-address]", privateAddress);
      await edit("#property-area-search", "Parkview");
      await click(".workspace-area-options button", "Parkview");
      await has("Public locality: Parkview");
    }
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
    await has("We could not confirm whether the property was saved");
    await click("button", "Retry same property");
    await has("Property registered");
    assert.equal(propertyRequests.length, 2);
    assert.equal(JSON.parse(propertyRequests[0]).private_address, privateAddress);
    assert.equal(JSON.parse(propertyRequests[0]).area_id, 1);
    await click(".inventory-registration a", "Add rooms");
    await has("Generate numbered rooms");
    await click("summary", "Shared property facilities");
    await has("Wi-Fi");
    await evaluate("Array.from(document.querySelectorAll('.bulk-generator .draft-checkbox')).find(node => node.textContent.trim()==='Wi-Fi').querySelector('input').click()");
    await click("summary", "Room group advertisement defaults");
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
    await has("Rooms registered at Sunrise Accommodation");
    assert.equal(batches.length, 2);
    assert.equal(new Set(batches.map(({ raw }) => raw)).size, 1);
    assert.equal(savedRooms.length, 8);
    assert.equal(new Set(savedRooms.map(({ record }) => record.space_key)).size, 8);
    assert.equal(savedRooms.filter(({ record }) => record.listing_id !== null).length, 0);
    await click("button", "Prepare selected advertisements");
    await has("Only selected rooms can receive drafts here");
    await evaluate("Array.from(document.querySelectorAll('.draft-room-list label')).find(label => label.textContent.trim()==='Single Room 02').querySelector('input').click()");
    await until("Array.from(document.querySelectorAll('button')).some(node => node.textContent.trim()==='Review selected rooms' && !node.disabled)", "draft options loaded");
    await click("button", "Review selected rooms");
    await has("The suggested public location is Parkview");
    assert.ok(!(await evaluate("document.body.innerText")).includes(privateAddress));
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
    await has("Active rooms");
    await until("Array.from(document.querySelectorAll('dt')).some(node => node.textContent.trim()==='Active rooms' && node.nextElementSibling?.textContent.trim()==='8')", "managed capacity stays eight");
    await has("Single Room 02");
    await screenshot("mobile-private-inventory");
    assert.ok(!calls.some(({ method, pathname }) => method !== "GET" && /vacancies|occupancies|notifications|moderation/.test(pathname)));
    assert.ok(!calls.some(({ method, pathname }) => method === "GET" && /\/rentable-spaces\/\d+$/.test(pathname)));
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-b')");
    await navigate("/landlord/properties/41/rooms/bulk");
    await has("This inventory could not be found or is unavailable to your account");
    assert.ok(!(await evaluate("document.body.innerText")).includes("Sunrise Accommodation"));
    assert.deepEqual(exceptions, []);
    console.log(JSON.stringify({ location: googleFixture ? "synthetic Google selection" : "manual fallback", widths: [320, 390, 430, 768, 1440],
      requests: Object.fromEntries([...new Set(calls.map(({ method, pathname }) => method + " " + pathname))].map((key) => [key, calls.filter(({ method, pathname }) => method + " " + pathname === key).length])),
      registered: savedRooms.length, prepared: 1, individualRoomReads: 0, savePropertyContrast: Number(contrast.toFixed(2)) }, null, 2));
    return;
  }

  await viewport(1440, 1120);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "login");
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
  await navigate("/landlord/properties/11");
  await has("Willow House");
  await click(".inventory-management a", "Add Room");
  await has("Room name or number");
  await until("location.pathname.endsWith('/rooms/new')", "legacy new room route");
  await navigate("/landlord/properties/11");
  await click(".inventory-management a", "Add Multiple Rooms");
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
  await has("Rooms registered at Willow House");
  assert.equal(batches.length, 2);
  assert.equal(batches[1].payload.rooms.length, 30);
  assert.notEqual(batches[0].payload.rooms[0].client_request_id, batches[1].payload.rooms[0].client_request_id);
  assert.deepEqual(batches[0].payload.rooms.slice(1), batches[1].payload.rooms.slice(1));
  assert.equal(savedRooms.length, 30);
  await until("document.activeElement.id === 'bulk-saved'", "success heading focused");
  assert.equal(await evaluate(selector(".bulk-registered-rooms a") + ".getAttribute('href')"), "/landlord/properties/rooms/99/edit");
  const priorDetails = calls.length;
  await click(bulk + " a", "View property rooms");
  await has("Room 01");
  await until("Array.from(document.querySelectorAll('.inventory-metric dd')).some(node => node.textContent === '42')", "updated property room count");
  assert.ok(calls.slice(priorDetails).some((call) => call.pathname.endsWith("/properties/11/summary")));
  assert.ok(calls.slice(priorDetails).some((call) => call.pathname.endsWith("/rentable-spaces") && call.query.property_id === "11"));
  await click(".inventory-back", "");
  await until("Array.from(document.querySelectorAll('.inventory-metric dd')).some(node => node.textContent === '61')", "updated portfolio room count");
  assert.ok(calls.slice(priorDetails).some((call) => call.pathname.endsWith("/inventory/summary")));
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
  await has("Previously registered");
  assert.equal(batches.at(-1).raw, firstAttempt);
  assert.equal(savedRooms.length, 31);
  const roomLink = await evaluate(selector(".bulk-registered-rooms a") + ".getAttribute('href')");
  await click(bulk + " button", "Register another batch");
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
  await click(".inventory-management a", "Add Multiple Rooms");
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
  assert.equal(await evaluate("Array.from(document.querySelectorAll('.inventory-management a')).some(a => /Add Room|Add Multiple Rooms/.test(a.textContent))"), false);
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

