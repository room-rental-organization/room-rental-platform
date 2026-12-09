const { createServer } = require("node:http");
const { spawn } = require("node:child_process");
const { mkdtemp, mkdir, readFile, realpath, rm, writeFile } = require("node:fs/promises");
const { basename, dirname, join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { once } = require("node:events");
const assert = require("node:assert/strict");

const stamp = "2026-12-07T08:00:00Z";
const base = "/api/v1/users/me";
const propertyId = 11;
const sourceOwner = "fixture-a";
const otherOwner = "fixture-b";
const propertyPath = "/landlord/properties/11";
const preparePath = propertyPath + "/advertisements/prepare";
const endpoint = base + "/properties/11/listing-drafts/bulk";
const calls = [];
const requests = [];
const receipts = new Map();
const fixtureErrors = [];
let mode = "create";
let delaySources = false;

const property = { property_id: 11, name: "Willow House", area_id: 4, private_address: "Owner-only property address",
  archived_at: null, created_at: stamp, updated_at: stamp, row_version: 1 };
const archivedProperty = { ...property, property_id: 21, name: "Archived house", archived_at: stamp };
const otherProperty = { ...property, property_id: 31, name: "Other account house", private_address: "Other private address" };
const source = {
  listing_id: 211, title: "Garden Suite", description: "Private entrance and shared kitchen.", status: "draft",
  room_type: "single_room", monthly_rent: "3100.00", deposit_amount: "900.00", amenities: ["Wi-Fi", "Unlisted amenity"],
  area_id: 5, address: "Source-only advertised address", date_available: "2026-12-20", google_place_id: "source-only-place",
  created_at: stamp, updated_at: stamp, availability_status: "available",
  photos: [{ photo_id: 1, url: "https://example.test/private-source.jpg", uploaded_at: stamp }],
};
const advertisements = [
  source,
  { ...source, listing_id: 212, title: "Active listing source", status: "active", photos: [] },
  { ...source, listing_id: 213, title: "Excluded closed source", status: "closed", photos: [] },
];
const areas = [{ area_id: 4, name: "Parkview" }, { area_id: 5, name: "Rosebank" }];
const amenities = [{ amenity_id: 1, name: "Wi-Fi" }, { amenity_id: 2, name: "Laundry" }];
const roomData = {
  property_id: 11, membership_state: "confirmed", kind: "unit", listing_id: null, archived_at: null, row_version: 1,
  created_at: stamp, updated_at: stamp,
  rental_state: { as_of_date: stamp.slice(0, 10), listing_status: null, active_vacancy: null,
    current_occupancy: false, future_occupancy: false, reconciliation_required: false, reconciliation_reasons: [] },
};
const rooms = Array.from({ length: 15 }, (_, index) => ({
  ...roomData, rentable_space_id: 101 + index,
  name: "Room " + String(index + 1).padStart(2, "0"), space_key: "room-" + (index + 1),
}));
rooms.push(
  { ...roomData, rentable_space_id: 90, name: "Already advertised", space_key: "linked", listing_id: 211 },
  { ...roomData, rentable_space_id: 91, name: "Archived room", space_key: "archive", archived_at: stamp },
  { ...roomData, rentable_space_id: 92, name: "Unconfirmed room", property_id: null, membership_state: "provisional" },
);
const delay = (ms) => new Promise((done) => setTimeout(done, ms));
function json(response, body, status = 200, headers = {}) {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "private, no-store", ...headers });
  response.end(JSON.stringify(body));
}

function summary(id, owner) {
  const linked = owner === sourceOwner ? rooms.filter((room) => room.listing_id).length : 0;
  return { property_id: id, active_properties: 1, archived_properties: 1, total_spaces: rooms.length,
    active_managed_spaces: rooms.length - 1, archived_spaces: 1, provisional_spaces: 1, linked_spaces: linked,
    unlinked_spaces: rooms.length - linked, spaces_with_open_vacancies: 0, spaces_with_upcoming_vacancies: 0,
    spaces_with_paused_vacancies: 0, spaces_with_current_occupancies: 0, spaces_without_active_vacancy: rooms.length,
    spaces_requiring_reconciliation: 0 };
}

const root = resolve(__dirname, "..", "dist");
const out = process.env.INVENTORY_SMOKE_SCREENSHOT_DIR;
const browserPath = process.env.CHROMIUM_EXECUTABLE;
if (!browserPath) throw Error("Set CHROMIUM_EXECUTABLE to a local Chromium executable.");
const profilePrefix = "inventory-c163-smoke-";

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://127.0.0.1");
    const { pathname: path, searchParams: query } = url;
    const owner = (req.headers.authorization ?? "").replace(/^Bearer /, "");
    if (path.startsWith("/api/")) {
      calls.push({ path, owner, query: Object.fromEntries(query), method: req.method });
      if (path === base) {
        if (![sourceOwner, otherOwner, "tenant"].includes(owner)) return json(res, {}, 401);
        return json(res, { user_id: owner === sourceOwner ? 1 : owner === otherOwner ? 2 : 3,
          full_name: "Fixture Owner", roles: [owner === "tenant" ? "tenant" : "landlord"],
          email: "fixture@example.test", created_at: stamp });
      }
      if (path === "/api/v1/areas") return json(res, areas);
      if (path === "/api/v1/amenities") return json(res, amenities);
      if (path === base + "/listings") {
        if (delaySources && owner === sourceOwner) await delay(500);
        return json(res, owner === sourceOwner ? advertisements : []);
      }
      if (path === base + "/properties") {
        const archived = query.get("archived") === "true";
        return json(res, { items: owner === sourceOwner ? [archived ? archivedProperty : property] : archived ? [] : [otherProperty], next_cursor: null });
      }
      if (path === base + "/inventory/summary") return json(res, summary(null, owner));
      const propertyMatch = /\/properties\/(\d+)(\/summary)?$/.exec(path);
      if (propertyMatch) {
        const value = (owner === sourceOwner ? [property, archivedProperty] : [otherProperty])
          .find(({ property_id }) => property_id === Number(propertyMatch[1]));
        return value ? json(res, propertyMatch[2] ? summary(value.property_id, owner) : value, 200, { ETag: '"1"' }) : json(res, {}, 404);
      }
      const roomMatch = /\/rentable-spaces\/(\d+)$/.exec(path);
      if (roomMatch) {
        const value = owner === sourceOwner && rooms.find(({ rentable_space_id }) => rentable_space_id === Number(roomMatch[1]));
        return value ? json(res, value, 200, { ETag: '"' + value.row_version + '"' }) : json(res, {}, 404);
      }
      if (path === base + "/rentable-spaces") {
        const limit = Number(query.get("limit"));
        const remaining = owner !== sourceOwner ? [] : rooms.filter((room) => room.property_id === Number(query.get("property_id"))
          && room.rentable_space_id > Number(query.get("cursor"))
          && (query.get("archived") !== "false" || room.archived_at === null))
          .sort((a, b) => a.rentable_space_id - b.rentable_space_id);
        const items = remaining.slice(0, limit);
        return json(res, { items, next_cursor: remaining.length > limit ? items.at(-1).rentable_space_id : null });
      }
      if (path === endpoint && req.method === "POST" && owner === sourceOwner) {
        const chunks = [];
        for await (const chunk of req) chunks.push(chunk);
        const raw = Buffer.concat(chunks).toString();
        const payload = JSON.parse(raw);
        requests.push({ raw, payload });
        assert.equal(payload.confirmed, true);
        assert.match(payload.client_request_id, /^[\da-f-]{36}$/);
        assert.ok(payload.targets.length >= 1 && payload.targets.length <= 10);
        if (mode === "unavailable") return json(res, {}, 503);
        if (mode === "identity") return json(res, { detail: { code: "request_identity_conflict", issues: [] } }, 409);
        if (mode === "structural") return json(res, { detail: { code: "invalid_draft_batch",
          issues: [{ code: "invalid_area_id", item_indices: [0], field: "area_id" }] } }, 422);
        if (mode === "stale") {
          const room = rooms.find(({ rentable_space_id }) => rentable_space_id === payload.targets[1].rentable_space_id);
          room.name = "Updated " + room.name;
          room.row_version++;
          return json(res, { detail: { code: "draft_batch_conflict", issues: [{ code: "stale_room_version", item_indices: [1] }] } }, 409);
        }
        if (mode === "canonical") {
          const room = rooms.find(({ rentable_space_id }) => rentable_space_id === payload.targets[0].rentable_space_id);
          room.listing_id = 211;
          return json(res, { detail: { code: "draft_batch_conflict",
            issues: [{ code: "canonical_listing_exists", item_indices: [0] }] } }, 409);
        }
        if (mode === "bad-response") return json(res, { client_request_id: "wrong" }, 201);
        const count = payload.targets.length;
        const replay = receipts.get(payload.client_request_id);
        if (replay) {
          assert.equal(raw, replay.raw);
          return json(res, { ...replay.result, outcome: "replayed", created_count: 0, replayed_count: count }, 200);
        }
        const result = {
          property_id: propertyId, client_request_id: payload.client_request_id, requested_count: count,
          outcome: "created", created_count: count, replayed_count: 0,
          drafts: payload.targets.map((target) => {
            const room = rooms.find(({ rentable_space_id }) => rentable_space_id === target.rentable_space_id);
            assert.equal(room.listing_id, null);
            assert.equal(room.row_version, target.expected_room_version);
            const id = room.rentable_space_id + 400;
            room.listing_id = id;
            advertisements.push({ ...source, ...payload.defaults, ...target.details, listing_id: id, photos: [] });
            return { rentable_space_id: room.rentable_space_id, listing_id: id, initial_status: "draft" };
          }).reverse(),
        };
        receipts.set(payload.client_request_id, { raw, result });
        if (mode === "drop") {
          res.writeHead(201, { "Content-Type": "application/json" });
          res.write('{"property_id":');
          await delay(120);
          return res.destroy();
        }
        return json(res, result, 201);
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


  const wizard = ".bulk-advertisements";
  const eligible = '.draft-room-list[aria-label="Eligible rooms on this page"]';
  const selected = ".draft-selected li";
  const lookup = (selector) => "document.querySelector(" + JSON.stringify(selector) + ")";
  const find = (selector, text) => "Array.from(document.querySelectorAll(" + JSON.stringify(selector)
    + ")).find((node) => node.textContent.trim() === " + JSON.stringify(text) + ")";
  async function edit(selector, value, prototype = "HTMLInputElement") {
    await until("Boolean(" + lookup(selector) + ")", selector);
    await evaluate('((node) => { Object.getOwnPropertyDescriptor(' + prototype
      + '.prototype,"value").set.call(node,' + JSON.stringify(value) + '); node.dispatchEvent(new Event('
      + (prototype === "HTMLSelectElement" ? '"change"' : '"input"') + ', { bubbles: true })); })(' + lookup(selector) + ')');
  }
  async function key(name, code, virtualKeyCode) {
    await send("Input.dispatchKeyEvent", {
      type: "keyDown", key: name, code, windowsVirtualKeyCode: virtualKeyCode,
      ...(name === "Enter" ? { text: "\r", unmodifiedText: "\r" } : name === " " ? { text: " ", unmodifiedText: " " } : {}),
    });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: name, code, windowsVirtualKeyCode: virtualKeyCode });
  }
  async function chooseRoom(name, keyboard = false) {
    const label = find(eligible + " label", name);
    await until("Boolean(" + label + ")", name + " eligible");
    if (keyboard) {
      await evaluate(label + ".querySelector('input').focus()");
      await key(" ", "Space", 32);
    } else {
      await evaluate(label + ".querySelector('input').click()");
    }
  }
  async function commonFields() {
    await click(".draft-common summary", "Apply one date");
    await edit('.draft-common input[type="date"]', "2027-01-15");
    await click(".draft-common button", "Apply to");
    await has("Date applied");
    await click(".draft-common summary", "Apply one date");
  }
  async function editTitle(id, value) {
    const button = lookup('[aria-controls="draft-editor-' + id + '"]');
    await evaluate(button + ".click()");
    await edit("#draft-room-" + id + "-title", value);
    const panel = lookup("#draft-editor-" + id);
    assert.equal(await evaluate(panel + '.querySelector("input[maxlength=\'255\']")'), null);
  }
  async function review() { await click(wizard + " button", "Review advertisement drafts"); await has("Review and confirm"); }
  function confirm() { return evaluate(lookup(".draft-confirmation input") + ".click()"); }
  function submit() { return click(wizard + " button", "Create"); }
  async function openWizard() {
    await navigate(propertyPath);
    await click(".inventory-advanced-rooms > summary", "Advanced management");
    await click(".inventory-management summary", "Advertisements");
    await click(".inventory-management a", "Prepare multiple advertisements");
    await has("Select rooms");
  }
  async function defaultsManually() {
    await click(wizard + " button", "Continue to shared details");
    await edit("#draft-default-description", "Manual shared description", "HTMLTextAreaElement");
    await edit("#draft-default-room_type", "single_room", "HTMLSelectElement");
    await edit("#draft-default-monthly_rent", "3600");
    await edit("#draft-default-deposit_amount", "0");
    await click(wizard + " button", "Continue to customise rooms");
    await has("Customise rooms");
  }

  await viewport(1440, 1120);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "sign-in page");
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-a')");
  await openWizard();
  await chooseRoom("Room 03", true);
  await has("1 of 10 rooms selected");
  for (const name of ["Room 01", "Room 02", "Room 04", "Room 05", "Room 06", "Room 07"]) await chooseRoom(name);
  assert.ok(!(await evaluate(lookup(eligible) + ".textContent")).includes("Already advertised"));
  await click('nav[aria-label="Eligible room pages"] button', "Next");
  await has("Page 2");
  for (const name of ["Room 10", "Room 08", "Room 09"]) await chooseRoom(name);
  await has("10 of 10 rooms selected");
  assert.ok(await evaluate(find(eligible + " label", "Room 11") + ".querySelector('input').disabled"));
  assert.equal(await evaluate("document.querySelectorAll(" + JSON.stringify(selected) + ").length"), 10);
  await screenshot("desktop-room-selection");
  await click(wizard + " button", "Continue to shared details");
  await click(".draft-import button", "Use an owned advertisement");
  await until("document.querySelector('.draft-import select')?.options.length === 3", "draft and active owner sources");
  await edit(".draft-import select", "211", "HTMLSelectElement");
  await click(".draft-import button", "Apply shared suggestions");
  assert.equal(await evaluate(lookup("#draft-default-description") + ".value"), source.description);
  assert.ok(!await evaluate(lookup(".draft-import select") + ".textContent.includes('Excluded closed source')"));
  await edit("#draft-default-description", "Reviewed shared kitchen and laundry.", "HTMLTextAreaElement");
  await click(wizard + " button", "Continue to customise rooms");
  await has("Customise rooms");
  await click(wizard + " button", "Review advertisement drafts");
  await has("Check the rooms with highlighted details");
  await has("Public locality: Parkview");
  assert.equal(await evaluate(lookup("#draft-room-103-address")), null);
  assert.equal(await evaluate(lookup("#draft-room-103-area_id")), null);
  assert.ok(!(await evaluate("document.body.innerText")).includes(source.address));
  await has("Private property address: " + property.private_address);
  await commonFields();

  const ordered = [103, 101, 102, 104, 105, 106, 107, 110, 108, 109];
  await evaluate(lookup('[aria-controls="draft-editor-103"]') + ".click()");
  for (const id of ordered) {
    await editTitle(id, "Independent advertisement " + (id - 100));
    if (id === 103 || id === 101) {
      await click("#draft-editor-" + id + " button", "Override monthly rent");
      await edit("#draft-room-" + id + "-monthly_rent", id === 103 ? "2850" : "3475");
    }
    if (id === 101) {
      await click("#draft-editor-101 button", "Override deposit");
      await edit("#draft-room-101-deposit_amount", "0");
      await click("#draft-editor-101 button", "Override amenities");
      await evaluate(lookup("#draft-editor-101 .draft-amenities input") + ".click()");
    }
    if (id === 102) {
      await click("#draft-editor-102 button", "Override monthly rent");
      await edit("#draft-room-102-monthly_rent", "9100");
      await click("#draft-editor-102 button", "Reset monthly rent");
    }
  }
  await review();
  assert.equal(await evaluate("document.querySelectorAll('.draft-review').length"), 10);
  await has("R 2850");
  await has("R 3475");
  await screenshot("desktop-draft-review");
  await viewport(390, 1100, true);
  assert.equal(await evaluate("document.documentElement.scrollWidth <= innerWidth"), true);
  await screenshot("mobile-draft-review", 270);
  await confirm();
  await click('.draft-review button[aria-label="Edit Room 03"]', "Edit details");
  await edit("#draft-room-103-title", "Reviewed independent room 3");
  await review();
  assert.equal(await evaluate(lookup(".draft-confirmation input") + ".checked"), false);

  mode = "stale";
  await confirm();
  await submit();
  await has("This room changed since it was selected");
  assert.equal(await evaluate("Array.from(document.querySelectorAll('.draft-review')).find((node) => node.textContent.includes('Reload room details')).getAttribute('aria-label')"), "Review Room 01");
  assert.equal(await evaluate(lookup(".draft-confirmation input") + ".disabled"), true);
  await click(".draft-save-feedback button", "Review Room 01");
  await until("document.activeElement.id === 'draft-review-101'", "stale-room review focus");
  const staleTop = await evaluate("document.querySelector('#draft-review-101').getBoundingClientRect().top + scrollY - 110");
  await screenshot("mobile-stale-room", staleTop);
  await click(".draft-review button", "Reload room details");
  await has("Updated Room 01");
  await click(".draft-review button", "Use updated room");
  assert.equal(await evaluate(lookup(".draft-confirmation input") + ".checked"), false);
  mode = "drop";
  await confirm();
  const before = calls.length;
  const submitButton = "Array.from(document.querySelectorAll('.bulk-advertisements button')).find((b) => b.textContent === 'Create 10 drafts')";
  await evaluate(submitButton + ".click(); " + submitButton + ".click()");
  await has("Retry exact batch");
  assert.equal(requests.length, 2);
  assert.equal(await evaluate("document.querySelector('.draft-confirmation input')"), null);
  const sent = requests[1];
  assert.notEqual(sent.payload.client_request_id, requests[0].payload.client_request_id);
  assert.deepEqual(sent.payload.targets.map((target) => target.rentable_space_id), ordered);
  assert.deepEqual(sent.payload.targets.map((target) => target.expected_room_version), [1, 2, 1, 1, 1, 1, 1, 1, 1, 1]);
  assert.equal(sent.payload.targets[0].details.monthly_rent, "2850");
  assert.equal(sent.payload.targets[1].details.monthly_rent, "3475");
  assert.equal(sent.payload.targets[1].details.deposit_amount, "0");
  assert.deepEqual(sent.payload.targets[1].details.amenities, []);
  assert.equal(sent.payload.targets[2].details.monthly_rent, undefined);
  assert.ok(sent.payload.targets.every(({ details }) => details.area_id === property.area_id && details.address === "Parkview"));
  assert.ok(!sent.raw.includes("source-only") && !sent.raw.includes("Owner-only") && !sent.raw.includes("source_listing_id"));
  mode = "create";
  await click(wizard + " button", "Retry exact batch");
  await has("Previously created");
  assert.equal(requests[2].raw, sent.raw);
  assert.equal(receipts.size, 1);
  await until("document.querySelectorAll('.draft-room-list a').length === 10", "confirmed mappings");
  const mapped = await evaluate("Array.from(document.querySelectorAll('.draft-room-list a')).map(a => [a.parentElement.querySelector('strong').textContent, a.pathname])");
  assert.deepEqual(mapped[0], ["Room 09", "/landlord/rooms/drafts/509"]);
  assert.ok(calls.slice(before).some((call) => call.path.endsWith("/properties/11/summary")));
  assert.ok(calls.slice(before).some((call) => call.path.endsWith("/inventory/summary")));
  assert.ok(calls.slice(before).some((call) => call.path.endsWith("/rentable-spaces") && call.query.property_id === "11"));
  assert.ok(calls.slice(before).some((call) => call.path.endsWith("/users/me/listings")));
  await screenshot("mobile-replayed-batch");
  console.log("Ten-room scenario: paginated explicit selection, keyboard selection, source projection, independent rental overrides, stale-version review, duplicate-click guard, interrupted committed response, byte-identical replay, returned-ID links and refreshed views.");

  await openWizard();
  await click('nav[aria-label="Eligible room pages"] button', "Next");
  await chooseRoom("Room 11");
  await defaultsManually();
  await commonFields();
  await editTitle(111, "Manually prepared draft");
  await review();
  await confirm();
  mode = "bad-response";
  await submit();
  await has("Retry exact batch");
  const unexpected = requests.at(-1).raw;
  mode = "create";
  await click(wizard + " button", "Retry exact batch");
  await has("Advertisements prepared");
  assert.equal(requests.at(-1).raw, unexpected);
  assert.equal(await evaluate("document.querySelector('.draft-room-list a').pathname"), "/landlord/rooms/drafts/511");
  await openWizard();
  await click('nav[aria-label="Eligible room pages"] button', "Next");
  await chooseRoom("Room 12");
  await defaultsManually();
  await commonFields();
  await editTitle(112, "Keep this unresolved");
  await review();
  await confirm();
  mode = "unavailable";
  await submit();
  await has("Retry exact batch");
  const authLater = requests.at(-1).raw;
  mode = "structural";
  await click(wizard + " button", "Retry exact batch");
  await has("original batch is still unresolved");
  await has("Choose an existing area for this advertisement");
  assert.equal(requests.at(-1).raw, authLater);
  assert.equal(await evaluate("document.querySelector('.draft-confirmation input')"), null);
  await click(wizard + " a", "Check property inventory");
  await has("Willow House");

  await openWizard();
  await click('nav[aria-label="Eligible room pages"] button', "Next");
  await chooseRoom("Room 13");
  await defaultsManually();
  await commonFields();
  await editTitle(113, "Try an existing room conflict");
  await review();
  await confirm();
  mode = "canonical";
  await submit();
  await has("already has an advertisement");
  await click(".draft-review button", "Reload room details");
  await has("Open existing advertisement");
  assert.equal(await evaluate("document.querySelector('.draft-room-check a').hash"), "#landlord-listing-211");

  await openWizard();
  await click('nav[aria-label="Eligible room pages"] button', "Next");
  await chooseRoom("Room 14");
  await defaultsManually();
  await commonFields();
  await editTitle(114, "Identity conflict draft");
  await review();
  await confirm();
  mode = "identity";
  await submit();
  await has("request ID is already associated with different details");
  assert.equal(await evaluate("document.querySelector('.draft-confirmation input')"), null);
  await click(wizard + " a", "Check property inventory");

  await navigate("/landlord/rooms/new/115/duplicate");
  await has("Source advertisement");
  await until("document.querySelector('.advertisement-source select')?.options.length > 1", "single-room editor source list");
  await openWizard();
  await click('nav[aria-label="Eligible room pages"] button', "Next");
  await chooseRoom("Room 15");
  await click(wizard + " button", "Continue to shared details");
  await edit("#draft-default-description", "First owner's unsaved private draft", "HTMLTextAreaElement");
  delaySources = true;
  await click(".draft-import button", "Use an owned advertisement");
  await has("Loading your advertisements");
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-b')");
  await navigate(preparePath);
  await has("unavailable to your account");
  await navigate("/landlord/properties/31/advertisements/prepare");
  await has("Other account house");
  await has("No eligible rooms on this page");
  assert.ok(!(await evaluate("document.body.innerText")).includes("First owner's unsaved private draft"));
  assert.ok(!(await evaluate("document.body.innerText")).includes("Garden Suite"));
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-a')");
  await navigate("/landlord/properties/21/advertisements/prepare");
  await has("Advertisements can only be prepared for an active property");
  assert.ok(!calls.some((call) => call.path === "/api/v1/listings" && call.method === "POST"));
  assert.deepEqual(exceptions, []);
  assert.deepEqual(fixtureErrors, []);
  console.log("Single draft and recovery checks: manual defaults, unexpected success body, subsequent 422 keeps original unresolved, canonical conflict link, request-identity conflict, existing single-room duplication, and account switching with a delayed read.");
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

