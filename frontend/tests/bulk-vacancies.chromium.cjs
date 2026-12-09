const { createServer } = require("node:http");
const { spawn } = require("node:child_process");
const { mkdtemp, mkdir, readFile, realpath, rm, writeFile } = require("node:fs/promises");
const { basename, dirname, join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { once } = require("node:events");
const assert = require("node:assert/strict");

const stamp = "2026-12-08T08:00:00Z";
const base = "/api/v1/users/me";
const propertyPath = "/landlord/properties/11";
const preparePath = propertyPath + "/vacancies/prepare";
const endpoint = base + "/properties/11/vacancies/bulk";
const root = resolve(__dirname, "..", "dist");
const out = process.env.INVENTORY_SMOKE_SCREENSHOT_DIR;
const browserPath = process.env.CHROMIUM_EXECUTABLE;
if (!browserPath) throw Error("Set CHROMIUM_EXECUTABLE to a local Chromium executable.");
const profilePrefix = "inventory-vacancy-smoke-";
const fixtureErrors = [];
const requests = [];
const receipts = new Map();
const active = new Map();
let roomStateVersion = 1;
let firstConflict = true;
let dropNext = true;

const property = { property_id: 11, name: "Willow House", area_id: 4, private_address: "Fixture owner address",
  archived_at: null, created_at: stamp, updated_at: stamp, row_version: 1 };
const areas = [{ area_id: 4, name: "Parkview" }];
const rooms = Array.from({ length: 12 }, (_, index) => ({
  property_id: 11, membership_state: "confirmed", kind: "unit", listing_id: 201 + index, archived_at: null,
  row_version: 1, created_at: stamp, updated_at: stamp, rentable_space_id: 101 + index,
  name: "Room " + String(index + 1).padStart(2, "0"), space_key: "room-" + (index + 1),
  ...(index === 2 && { advertisement_defaults: { monthly_rent: "3850" } }),
}));
const delay = (ms) => new Promise((done) => setTimeout(done, ms));
function json(response, body, status = 200, headers = {}) {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "private, no-store", ...headers });
  response.end(JSON.stringify(body));
}

function roomPageEntry(room, optIn) {
  const vacancy = active.get(room.rentable_space_id) ?? null;
  const isLegacy = room.rentable_space_id === 101;
  const occupied = room.rentable_space_id === 111;
  const day = occupied ? "2030-02-03" : "2030-02-01";
  const rental_state = { as_of_date: stamp.slice(0, 10), listing_status: "active", active_vacancy: vacancy,
    current_occupancy: occupied ? true : null, future_occupancy: null,
    reconciliation_required: false, reconciliation_reasons: [] };
  return { ...room, rental_state, ...(optIn ? { vacancy_preparation: {
    ...rental_state, rentable_space_id: room.rentable_space_id, listing_id: room.listing_id,
    room_version: room.row_version, eligible: !isLegacy && vacancy === null,
    reasons: isLegacy ? ["legacy_visibility_impact"] : vacancy ? ["active_vacancy_exists"] : [],
    publication_gate: true, earliest_availability_date: day, legacy_visibility_impact: isLegacy,
    reviewed_rental_state: "token-" + room.rentable_space_id + "-" + roomStateVersion,
  } } : {}) };
}

function summary(id) {
  return { property_id: id, active_properties: 1, archived_properties: 0, total_spaces: rooms.length,
    active_managed_spaces: rooms.length, archived_spaces: 0, provisional_spaces: 0, linked_spaces: rooms.length,
    unlinked_spaces: 0, spaces_with_open_vacancies: 0, spaces_with_upcoming_vacancies: active.size,
    spaces_with_paused_vacancies: 0, spaces_with_current_occupancies: 1,
    spaces_without_active_vacancy: rooms.length - active.size, spaces_requiring_reconciliation: 0 };
}

const server = createServer(async (req, res) => {
  try {
    const { pathname: path, searchParams: query } = new URL(req.url, "http://127.0.0.1");
    const owner = (req.headers.authorization ?? "").replace(/^Bearer /, "");
    if (path === base) {
      return ["fixture-a", "fixture-b"].includes(owner) ? json(res, {
        user_id: owner === "fixture-a" ? 1 : 2, full_name: "Fixture Owner",
        roles: ["landlord"], email: "fixture@example.test", created_at: stamp,
      }) : json(res, {}, 401);
    }
    if (path === "/api/v1/areas") return json(res, areas);
    if (path === base + "/properties/11" || path === base + "/properties/11/summary") {
      if (owner !== "fixture-a") return json(res, { detail: "Inventory resource not found." }, 404);
      return json(res, path.endsWith("/summary") ? summary(11) : property, 200, { ETag: '"1"' });
    }
    if (path === base + "/rentable-spaces") {
      if (owner !== "fixture-a") return json(res, {}, 404);
      const cursor = Number(query.get("cursor") ?? 0);
      const limit = Number(query.get("limit") ?? 10);
      const remaining = rooms.filter((room) => room.rentable_space_id > cursor);
      const items = remaining.slice(0, limit).map((room) => roomPageEntry(room, query.get("vacancy_preparation") === "true"));
      return json(res, { items, next_cursor: remaining.length > limit ? items.at(-1).rentable_space_id : null });
    }
    if (path === endpoint && req.method === "POST") {
      assert.equal(owner, "fixture-a");
      let raw = "";
      for await (const chunk of req) raw += chunk;
      requests.push(raw);
      const payload = JSON.parse(raw);
      assert.equal(payload.confirmed, true);
      assert.match(payload.client_request_id, /^[0-9a-f-]{36}$/);
      if (firstConflict) {
        firstConflict = false;
        roomStateVersion++;
        return json(res, { detail: {
          code: "vacancy_batch_conflict", issues: [{ code: "stale_rental_state", item_indices: [0] }],
        } }, 409);
      }
      const previous = receipts.get(payload.client_request_id);
      if (previous) {
        assert.equal(raw, previous.raw);
        return json(res, { ...previous.result, outcome: "replayed", created_count: 0,
          replayed_count: previous.result.requested_count });
      }
      const vacancies = payload.targets.map((entry) => {
        assert.equal(entry.expected_rental_state, "token-" + entry.rentable_space_id + "-" + roomStateVersion);
        const vacancy_id = 1000 + entry.rentable_space_id;
        active.set(entry.rentable_space_id, { vacancy_id, status: "upcoming",
          availability_date: entry.overrides?.availability_date ?? payload.defaults.availability_date, expires_at: null });
        return { rentable_space_id: entry.rentable_space_id, listing_id: entry.listing_id, vacancy_id, initial_status: "upcoming" };
      });
      const result = { property_id: 11, client_request_id: payload.client_request_id, outcome: "created",
        requested_count: vacancies.length, created_count: vacancies.length, replayed_count: 0, vacancies };
      receipts.set(payload.client_request_id, { raw, result });
      if (dropNext) {
        dropNext = false;
        res.writeHead(201, { "Content-Type": "application/json" });
        res.write('{"property_id":');
        await delay(100);
        return res.destroy();
      }
      return json(res, result, 201);
    }
    if (path === base + "/inventory/summary") return json(res, summary(null));
    if (path.startsWith("/api/")) return json(res, []);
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
    if (!res.headersSent) res.writeHead(500);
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
    "--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile,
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



  const selectRoom = (id) => ".draft-checkbox input[aria-describedby='vacancy-reason-" + id + "']";
  async function choose(id, keyboard = false) {
    const selector = JSON.stringify(selectRoom(id));
    await until("Boolean(document.querySelector(" + selector + "))", "Room " + id);
    if (keyboard) {
      await evaluate("document.querySelector(" + selector + ").focus()");
      await send("Input.dispatchKeyEvent", { type: "keyDown", key: " ", code: "Space", windowsVirtualKeyCode: 32, text: " " });
      await send("Input.dispatchKeyEvent", { type: "keyUp", key: " ", code: "Space", windowsVirtualKeyCode: 32 });
    } else {
      await evaluate("document.querySelector(" + selector + ").click()");
    }
  }
  async function edit(selector, value) {
    await evaluate("((node) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(node,"
      + JSON.stringify(value) + "); node.dispatchEvent(new Event('input', { bubbles: true })); })("
      + "document.querySelector(" + JSON.stringify(selector) + "))");
  }
  const setTerms = async () => {
    await click("button", "Set terms");
    await has("Set availability and rent");
    await edit(".draft-field-grid input[type=date]", "2030-02-01");
    await edit(".draft-field-grid input[inputmode=decimal]", "3500");
  };
  const review = async () => { await click("button", "Review vacancies"); await has("Review and confirm"); };
  const confirm = async () => evaluate("document.querySelector('.draft-confirmation input').click()");
  const submit = async () => click("button", "Prepare vacancies");
  const fitMobile = async () => assert.ok(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"));

  await viewport(1440, 1000);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "sign-in page");
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-a')");
  await navigate(propertyPath);
  await click(".inventory-advanced-rooms > summary", "Advanced management");
  await click(".inventory-management summary", "Vacancies");
  await click(".inventory-management a", "Prepare upcoming vacancies");
  await has("A first upcoming vacancy would hide this public advertisement");
  assert.ok(await evaluate("document.querySelector(" + JSON.stringify(selectRoom(101)) + ").disabled"));
  await choose(102, true);
  await has("1 of 10 rooms selected");
  await click(".inventory-pagination button", "Next");
  await choose(111);
  await has("2 of 10 rooms selected");
  await has("Currently occupied according to rental records");
  await setTerms();
  await click("summary", "Room 11");
  await edit("details[open] input[type=date]", "2030-02-03");
  await edit("details[open] input[inputmode=decimal]", "4150.25");
  await review();
  await has("2030-02-03 \u00b7 R 4150.25");
  await screenshot("desktop-effective-terms");
  await confirm();
  await submit();
  await has("The rental state changed since review");
  await click("button", "Refresh selected rooms");
  await has("Room details refreshed");
  await review();
  assert.equal(await evaluate("document.querySelector('.draft-confirmation input').checked"), false);
  await confirm();
  await submit();
  await has("The outcome is uncertain");
  await click("button", "Retry same request");
  await has("Recovered original results for 2 rooms");
  assert.equal(requests[1], requests[2]);
  assert.notEqual(JSON.parse(requests[0]).client_request_id, JSON.parse(requests[1]).client_request_id);
  assert.deepEqual(JSON.parse(requests[1]).targets.map((entry) => entry.rentable_space_id), [102, 111]);
  assert.ok(await evaluate("Boolean(document.querySelector('a[href=\"/landlord/vacancies/1102/from-property/11\"]'))"));
  await screenshot("desktop-replayed-receipt");
  await click("a", "Back to property");
  await has("Upcoming vacancies");

  await viewport(390, 844, true);
  await navigate(preparePath);
  await has("Existing upcoming vacancy");
  await fitMobile();
  await screenshot("mobile-room-selection");
  await has("Public locality: Parkview");
  await choose(103);
  await setTerms();
  await edit('.draft-editor input[inputmode=decimal]', "");
  await review();
  await has("R 3850");
  await fitMobile();
  await screenshot("mobile-confirmation");
  await confirm();
  await submit();
  await has("Prepared 1 room");
  assert.equal(JSON.parse(requests.at(-1)).defaults.monthly_rent, "3850");
  assert.ok(!requests.at(-1).includes(property.private_address));
  await fitMobile();
  await screenshot("mobile-creation-results");

  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-b')");
  await navigate(preparePath);
  await has("unavailable to your account");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Willow House"));
  assert.deepEqual(exceptions, []);
  assert.deepEqual(fixtureErrors, []);
  console.log("Desktop and mobile vacancy workspace passed, including keyboard selection, pagination, occupancy, stale refresh, exact replay, results and account isolation.");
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
