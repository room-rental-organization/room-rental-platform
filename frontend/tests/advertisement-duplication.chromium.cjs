const { createServer } = require("node:http");
const { spawn } = require("node:child_process");
const { mkdtemp, mkdir, readFile, realpath, rm, writeFile } = require("node:fs/promises");
const { basename, dirname, join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { once } = require("node:events");
const assert = require("node:assert/strict");

const stamp = "2026-12-07T08:00:00Z";
const base = "/api/v1/users/me";
const listingApi = "/api/v1/listings";
const ownerA = "fixture-a";
const ownerB = "fixture-b";
const calls = [];
const drafts = [];
const registrations = [];
const fixtureErrors = [];
let mode = "create";
const area = { area_id: 1, name: "Parkview" };
const property = { property_id: 11, name: "Willow House", area_id: 1, private_address: "Private fixture address",
  archived_at: null, row_version: 1, created_at: stamp, updated_at: stamp };
const archive = { ...property, property_id: 21, name: "Juniper House", archived_at: stamp };
const alternate = { ...property, property_id: 31, name: "Other portfolio" };
const baseRoom = {
  property_id: 11, kind: "unit", listing_id: null, membership_state: "confirmed",
  archived_at: null, row_version: 1, created_at: stamp, updated_at: stamp,
  rental_state: { as_of_date: stamp.slice(0, 10), listing_status: null, active_vacancy: null,
    current_occupancy: false, future_occupancy: false, reconciliation_required: false, reconciliation_reasons: [] },
};
const makeRoom = (id, name, overrides = {}) => ({
  ...baseRoom, rentable_space_id: id, name, space_key: name.toLowerCase().replaceAll(" ", "-"), ...overrides,
});
const rooms = [
  makeRoom(101, "Garden room"), makeRoom(102, "Courtyard room"), makeRoom(103, "North room"),
  makeRoom(104, "West room"), makeRoom(105, "Archived room", { archived_at: stamp }),
  makeRoom(106, "Linked room", { listing_id: 299 }),
  makeRoom(107, "Unconfirmed room", { property_id: null, membership_state: "provisional", space_key: null }),
  makeRoom(108, "Room at archived property", { property_id: 21 }),
];
const source = {
  listing_id: 201, status: "draft", area_id: 1, area_name: area.name, title: "Garden suite original",
  description: "Furnished room with shared kitchen access.", room_type: "single_room",
  monthly_rent: "3200.00", deposit_amount: "0.00", address: "Source-only advertised address", date_available: "2026-12-12",
  created_at: stamp, updated_at: stamp, availability_status: "occupied", google_place_id: "source-only-place",
  latitude: null, longitude: null, photos: [{ photo_id: 1, url: "https://example.test/source-photo.jpg", uploaded_at: stamp }],
  amenities: [],
};
const advertisements = [
  source, { ...source, listing_id: 202, title: "Active owner source", status: "active", photos: [], amenities: ["Wi-Fi"] },
  { ...source, listing_id: 203, title: "Removed source", status: "removed", photos: [] },
  { ...source, listing_id: 299, title: "Existing linked advertisement", status: "closed", photos: [] },
];
const originalSource = JSON.stringify(source);

function summary(propertyId) {
  const count = rooms.filter((room) => room.archived_at === null && (propertyId == null || room.property_id === propertyId)).length;
  return { property_id: propertyId, active_properties: 1, archived_properties: 1, total_spaces: count,
    active_managed_spaces: count, archived_spaces: 1, provisional_spaces: 0, linked_spaces: 1, unlinked_spaces: count - 1,
    spaces_with_open_vacancies: 0, spaces_with_upcoming_vacancies: 0, spaces_with_paused_vacancies: 0,
    spaces_with_current_occupancies: 0, spaces_without_active_vacancy: count, spaces_requiring_reconciliation: 0 };
}

async function bodyOf(request) {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  return Buffer.concat(chunks).toString();
}

function json(response, body, status = 200, headers = {}) {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "private, no-store", ...headers });
  response.end(JSON.stringify(body));
}

const delay = (ms) => new Promise((done) => setTimeout(done, ms));
const root = resolve(__dirname, "..", "dist");
const out = process.env.INVENTORY_SMOKE_SCREENSHOT_DIR;
const browserPath = process.env.CHROMIUM_EXECUTABLE;
if (!browserPath) throw new Error("Set CHROMIUM_EXECUTABLE to a local Chromium executable.");
const profilePrefix = "inventory-c161-smoke-";

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://127.0.0.1");
    const path = url.pathname;
    const owner = (req.headers.authorization ?? "").replace(/^Bearer /, "");
    if (path.startsWith("/api/")) {
      calls.push({ path, search: url.search, owner, method: req.method });
      if (path === base) {
        if (![ownerA, ownerB, "tenant"].includes(owner)) return json(res, {}, 401);
        return json(res, { user_id: owner === ownerA ? 1 : owner === ownerB ? 2 : 3, full_name: "Demo Owner",
          roles: [owner === "tenant" ? "tenant" : "landlord"], email: "fixture@example.test", created_at: stamp });
      }
      if (path === "/api/v1/areas") return json(res, [area]);
      if (path === "/api/v1/amenities") return json(res, [{ amenity_id: 1, name: "Wi-Fi" }]);
      if (path === base + "/listings") return json(res, owner === ownerA ? advertisements : []);
      if (path === base + "/properties") {
        const archived = url.searchParams.get("archived") === "true";
        return json(res, { items: owner === ownerA ? [archived ? archive : property] : archived ? [] : [alternate], next_cursor: null });
      }
      if (path === base + "/inventory/summary") return json(res, summary(null));
      const propertyMatch = /\/properties\/(\d+)(\/summary)?$/.exec(path);
      if (propertyMatch) {
        const selected = (owner === ownerA ? [property, archive] : [alternate]).find((item) => item.property_id === Number(propertyMatch[1]));
        if (!selected) return json(res, {}, 404);
        return json(res, propertyMatch[2] ? summary(selected.property_id) : selected, 200, { ETag: '"1"' });
      }
      const roomMatch = /\/rentable-spaces\/(\d+)$/.exec(path);
      if (roomMatch) {
        const room = owner === ownerA && rooms.find((item) => item.rentable_space_id === Number(roomMatch[1]));
        return room ? json(res, room, 200, { ETag: '"1"' }) : json(res, {}, 404);
      }
      if (path === base + "/rentable-spaces") {
        const propertyId = Number(url.searchParams.get("property_id"));
        const active = url.searchParams.get("archived") === "false";
        const items = owner === ownerA ? rooms.filter((room) => room.property_id === propertyId && (!active || room.archived_at === null)) : [];
        return json(res, { items, next_cursor: null });
      }
      if (path === base + "/properties/11/rentable-spaces" && req.method === "POST" && owner === ownerA) {
        const payload = JSON.parse(await bodyOf(req));
        registrations.push(payload);
        const room = makeRoom(160, payload.name, { space_key: payload.space_key });
        rooms.push(room);
        return json(res, room, 201, { ETag: '"1"' });
      }
      if (path === listingApi && req.method === "POST" && owner === ownerA) {
        const raw = await bodyOf(req);
        const input = JSON.parse(raw);
        drafts.push({ raw, input });
        const room = rooms.find((item) => item.rentable_space_id === input.rentable_space_id);
        assert.ok(room && room.listing_id === null);
        assert.deepEqual(Object.keys(input).sort(), [
          "address", "amenities", "area_id", "date_available", "deposit_amount", "description", "google_place_id",
          "latitude", "longitude", "monthly_rent", "rentable_space_id", "room_type", "title",
        ]);
        if (mode === "reject") return json(res, { detail: "Synthetic invalid fields" }, 422);
        if (mode === "unavailable") return json(res, {}, 503);
        const listing_id = 400 + drafts.length;
        const { rentable_space_id, ...fields } = input;
        const record = { ...fields, listing_id, status: "draft", area_name: area.name,
          availability_status: "available", photos: [], created_at: stamp, updated_at: stamp };
        if (mode === "compete") record.title = "Draft saved by a second session";
        advertisements.push(record);
        room.listing_id = listing_id;
        if (mode === "compete") return json(res, { detail: "This rentable space already has a canonical listing." }, 409);
        if (mode === "drop") {
          res.writeHead(201, { "Content-Type": "application/json" });
          res.write('{"listing_id":');
          await delay(35);
          return res.destroy();
        }
        if (mode === "slow") await delay(350);
        return json(res, record, 201);
      }
      if (path === base + "/notification-preferences") return json(res, {
        settings: [], email_supported: false, frequency_supported: false, frequency: "immediate",
        delivery_schedule: { timezone: "Africa/Johannesburg", saved_search_frequency: "immediate",
          quiet_hours_enabled: false, quiet_hours_start: null, quiet_hours_end: null },
      });
      if (path === base + "/leads/summary") return json(res, {
        total_leads: 0, closed_leads: 0, conversion_rate: 0,
        stages: { new: 0, contacted: 0, viewing_scheduled: 0, viewing_completed: 0,
          interested: 0, rented: 0, unsuccessful: 0, disputed: 0 },
      });
      if (path === base + "/vacancies/summary") return json(res, {
        total_vacancies: 0, upcoming: 0, open: 0, paused: 0, filled: 0, cancelled: 0, expired: 0,
      });
      return json(res, []);
    }
    if (/^\/assets\/[A-Za-z0-9_.-]+$/.test(path)) {
      const asset = await readFile(join(root, path.slice(1)));
      res.writeHead(200, { "Content-Type": path.endsWith(".css") ? "text/css" : "text/javascript" });
      return res.end(asset);
    }
    if (path.includes(".")) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": "text/html" });
    res.end(await readFile(join(root, "index.html")));
  } catch (error) {
    fixtureErrors.push(error);
    console.error(error);
    res.writeHead(500);
    res.end("Fixture error");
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

  const lookup = (selector) => "document.querySelector(" + JSON.stringify(selector) + ")";
  const form = "#listing-form form";
  const pick = ".advertisement-source select";
  const title = form + " input[maxlength='150']:not([list])";
  const description = form + " textarea";
  const areaField = form + " input[list='landlord-area-suggestions']";
  const address = form + " input[autocomplete='street-address']";
  const date = form + " input[type='date']";
  const confirm = ".advertisement-suggestion-confirmation input";
  const save = form + " button[type=submit]";
  async function edit(selector, value, type = "HTMLInputElement") {
    await until("Boolean(" + lookup(selector) + ")", selector);
    await evaluate('((input) => { const options = { bubbles: true }; Object.getOwnPropertyDescriptor(' + type
      + '.prototype, "value").set.call(input, ' + JSON.stringify(value) + '); input.dispatchEvent(new Event('
      + (type === "HTMLSelectElement" ? '"change"' : '"input"') + ', options)); })(' + lookup(selector) + ')');
  }
  async function enter() {
    const key = { key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 };
    await send("Input.dispatchKeyEvent", { type: "keyDown", text: "\r", unmodifiedText: "\r", ...key });
    await send("Input.dispatchKeyEvent", { type: "keyUp", ...key });
  }
  async function useSource() {
    await edit(pick, "201", "HTMLSelectElement");
    await until("!document.querySelector('.advertisement-source button').disabled", "source selection enabled");
    await evaluate("document.querySelector('.advertisement-source button').focus()");
    await until("document.querySelector('.advertisement-source button') === document.activeElement", "source action has focus");
    await enter();
    await has("Suggestions are editable");
    await until(lookup(title) + " === document.activeElement", "title receives keyboard focus");
  }
  async function fill(text) {
    await edit(title, text);
    await has("Public locality: Parkview");
    await edit(date, "2027-01-26");
    await evaluate(lookup(confirm) + ".click()");
    assert.equal(await evaluate(lookup(save) + ".disabled"), false);
  }
  const duplicate = (id) => "/landlord/rooms/new/" + id + "/duplicate";
  await viewport(1440, 1100);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "sign-in page");
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-a')");
  await navigate("/landlord/properties/11");
  await click(".inventory-advanced-rooms > summary", "Advanced management");
  await has("Garden room");
  await click(".inventory-room-card:first-child summary", "More room actions");
  await click(".inventory-room-card:first-child a", "Duplicate Advertisement Details");
  await until("location.pathname === " + JSON.stringify(duplicate(101)), "room-first entry");
  await until(lookup(pick) + "?.options.length === 3", "owned active and draft sources only");
  assert.ok(!(await evaluate(lookup(pick) + ".textContent")).includes("Removed source"));
  assert.equal(await evaluate("document.querySelectorAll('img[src*=\"source-photo\"]').length"), 0);
  await screenshot("desktop-source-selection");
  await useSource();
  assert.equal(await evaluate(lookup(description) + ".value"), source.description);
  assert.equal(await evaluate(lookup(form + " input[type=number][min='0']") + ".value"), "0.00");
  assert.equal(await evaluate(lookup(title) + ".value"), "Garden room");
  assert.equal(await evaluate(lookup(date) + ".value"), "");
  assert.equal(await evaluate(lookup(areaField)), null);
  assert.equal(await evaluate(lookup(address)), null);
  assert.equal(await evaluate(lookup(save) + ".disabled"), true);
  assert.ok(!(await evaluate("document.body.innerText")).includes(source.address));
  await has("Private property address: " + property.private_address);
  assert.equal(await evaluate("document.querySelectorAll('#listing-form input[type=file]').length"), 0);
  await edit(description, "Edited copy for this room.", "HTMLTextAreaElement");
  await fill("Independent garden advertisement");
  await screenshot("desktop-draft-preparation");
  mode = "slow";
  const beforeWrite = calls.length;
  await evaluate(lookup(save) + ".click(); " + lookup(save) + ".click()");
  await has("Saving your draft");
  assert.equal(await evaluate(lookup(title) + ".matches(':disabled')"), true);
  await has("Draft saved");
  assert.equal(drafts.length, 1);
  assert.deepEqual(drafts[0].input, {
    area_id: 1, title: "Independent garden advertisement", description: "Edited copy for this room.",
    room_type: "single_room", monthly_rent: "3200.00", deposit_amount: "0.00", address: "Parkview",
    date_available: "2027-01-26", google_place_id: null, latitude: null, longitude: null, amenities: [], rentable_space_id: 101,
  });
  assert.equal(JSON.stringify(source), originalSource);
  assert.ok(calls.slice(beforeWrite).some(({ path }) => path === base + "/properties/11/summary"));
  assert.ok(calls.slice(beforeWrite).some(({ path }) => path === base + "/listings"));
  assert.ok(calls.slice(beforeWrite).some(({ path }) => path === base + "/rentable-spaces/101"));
  await click(".advertisement-save-feedback a", "Open draft editor");
  await until("location.pathname === '/landlord/rooms/drafts/401'", "existing draft editor handoff");
  await until(lookup(title) + "?.value === 'Independent garden advertisement'", "draft editor loads new record");

  await navigate("/landlord/rooms");
  await has("Garden suite original");
  await click("#landlord-listing-201 a", "Duplicate Advertisement Details");
  await has("Choose a target room");
  await until("document.querySelector('.advertisement-source-label select')?.options.length === 2", "owned active properties");
  await edit(".advertisement-source-label select", "11", "HTMLSelectElement");
  await has("Courtyard room");
  for (const invalid of ["Archived room", "Linked room", "Unconfirmed room"]) {
    assert.ok(!(await evaluate("document.querySelector('.advertisement-target-list').textContent")).includes(invalid));
  }
  await evaluate("Array.from(document.querySelectorAll('.advertisement-target-list a')).find((a) => a.textContent.trim() === 'Courtyard room').focus()");
  await enter();
  await until("location.pathname.endsWith('/102/duplicate/201')", "source-first keyboard entry");
  await viewport(390, 1100, true);
  await until(lookup(pick) + "?.value === '201'", "owner source selected explicitly by entry action");
  await screenshot("mobile-source-selection");
  await useSource();
  await fill("Independent courtyard advertisement");
  assert.equal(await evaluate("document.documentElement.scrollWidth <= innerWidth"), true);
  assert.ok(await evaluate("document.querySelector('.advertisement-source button').getBoundingClientRect().height >= 44"));
  await screenshot("mobile-draft-preparation", 460);
  mode = "drop";
  await click(save, "Save draft");
  await has("This room has an advertisement");
  assert.ok(!(await evaluate("document.querySelector('.advertisement-save-feedback').textContent")).includes("Draft saved"));
  assert.equal(await evaluate(lookup(title) + ".value"), "Independent courtyard advertisement");
  assert.equal(await evaluate(lookup(title) + ".matches(':disabled')"), true);
  await click(".advertisement-save-feedback a", "Verify existing advertisement");
  await until("location.hash === '#landlord-listing-402'", "verified-room link is offered");
  await navigate(duplicate(103));
  await useSource();
  await fill("Review before exact retry");
  mode = "unavailable";
  await click(save, "Save draft");
  await has("Retry same details");
  const failed = drafts.at(-1).raw;
  assert.equal(await evaluate(lookup(title) + ".matches(':disabled')"), true);
  mode = "create";
  await click(".advertisement-save-feedback button", "Retry same details");
  await has("Draft saved");
  assert.equal(drafts.at(-1).raw, failed);
  await navigate(duplicate(104));
  await useSource();
  await fill("My attempted title");
  mode = "compete";
  await click(save, "Save draft");
  await has("Verify existing advertisement");
  assert.equal(await evaluate(lookup(title) + ".value"), "My attempted title");
  assert.equal(advertisements.at(-1).title, "Draft saved by a second session");
  console.log("Draft success and recovery: edited values, zero deposit, independent fields, source preservation, refresh, double click, lost committed response, same-value retry and competing link.");

  for (const id of [105, 107, 108]) {
    await navigate(duplicate(id));
    await has("Only an active room in an active property can be advertised");
    assert.equal(await evaluate(lookup(pick)), null);
  }
  await navigate(duplicate(106));
  await has("Open existing advertisement");
  await navigate("/landlord/properties/11");
  await click(".inventory-advanced-rooms > summary", "Advanced management");
  await click(".inventory-management summary", "Manual room registration");
  await click(".inventory-management a", "Register a similar room");
  await has("Enter a new physical room name and reference");
  const roomName = ".inventory-registration input[maxlength='150']";
  const roomReference = ".inventory-registration input[maxlength='64']";
  for (const field of [roomName, roomReference]) assert.equal(await evaluate(lookup(field) + ".value"), "");
  await viewport(1440, 1100);
  await screenshot("desktop-similar-room-registration");
  await viewport(390, 1100, true);
  await screenshot("mobile-similar-room-registration");
  await edit(roomName, "New independent room");
  await edit(roomReference, "annex-new");
  await click(".inventory-registration button", "Review details");
  await evaluate("document.querySelector('.inventory-registration input[type=checkbox]').click()");
  await click(".inventory-registration button", "Save room");
  await has("Room registered");
  assert.deepEqual(Object.keys(registrations[0]).sort(), ["client_request_id", "confirmed", "name", "space_key"]);
  assert.equal(registrations[0].confirmed, true);
  assert.equal(registrations[0].space_key, "annex-new");
  assert.match(registrations[0].client_request_id, /^[0-9a-f-]{36}$/);
  await click(".inventory-registration a", "Duplicate Advertisement Details");
  await until("location.pathname === " + JSON.stringify(duplicate(160)), "registered room passed to optional preparation");
  await useSource();
  await fill("Optional prepared advertisement");
  mode = "reject";
  await click(save, "Save draft");
  await has("Check the details");
  assert.equal(rooms.find((item) => item.rentable_space_id === 160).listing_id, null);
  await click(".advertisement-save-feedback a", "Back to property");
  await click(".inventory-advanced-rooms > summary", "Advanced management");
  await has("New independent room");
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-b')");
  await navigate("/landlord/properties/advertisements/201/duplicate");
  await has("This advertisement is unavailable as a source");
  assert.ok(!(await evaluate("document.body.innerText")).includes(source.title));
  await navigate(duplicate(101));
  await has("unavailable to your account");
  assert.equal(await evaluate(lookup(pick)), null);
  await evaluate("sessionStorage.setItem('room-rental-access-token', 'tenant')");
  await navigate(duplicate(101));
  await has("Landlord access required");
  assert.deepEqual(exceptions, []);
  assert.deepEqual(fixtureErrors, []);
  assert.equal(drafts.length, 6);
  assert.ok(!calls.some(({ path, method }) => method === "GET" && path.startsWith(listingApi)));
  assert.ok(!calls.some(({ path, method }) => method === "POST" && path.endsWith("/areas/resolve")));
  assert.ok(!calls.some(({ path, method }) => method === "POST" && /photos|submit|vacancies|occupancies/.test(path)));
  console.log("Eligibility and privacy: archived, provisional, linked, cross-owner and tenant access; no public source reads or side-effect writes; similar registration survives a rejected draft.");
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

