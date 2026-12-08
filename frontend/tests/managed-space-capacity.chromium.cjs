const { createServer } = require("node:http");
const { spawn } = require("node:child_process");
const { mkdtemp, mkdir, readFile, realpath, rm, writeFile } = require("node:fs/promises");
const { basename, dirname, join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { once } = require("node:events");
const assert = require("node:assert/strict");

const base = "/api/v1/users/me";
const root = resolve(__dirname, "..", "dist");
const out = process.env.INVENTORY_SMOKE_SCREENSHOT_DIR;
const browserPath = process.env.CHROMIUM_EXECUTABLE;
if (!browserPath) throw Error("Set CHROMIUM_EXECUTABLE to a local Chromium executable.");
const profilePrefix = "managed-space-capacity-smoke-";
const fixtureErrors = [];
const summaryCalls = [];
const propertyCalls = [];
const delay = (ms) => new Promise((done) => setTimeout(done, ms));
const stamp = "2026-12-08T10:00:00Z";
let firstFailure = true;
let primaryTotal = 37;

function json(response, body, status = 200) {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "private, no-store" });
  response.end(JSON.stringify(body));
}

function summary(owner) {
  const primary = owner === "fixture-a";
  const managed = primary ? primaryTotal : 4;
  const archived = primary ? 6 : 1;
  return {
    property_id: null, active_properties: primary ? 3 : 1, archived_properties: 1,
    total_spaces: managed + archived, active_managed_spaces: managed, archived_spaces: archived,
    provisional_spaces: primary ? 2 : 0, linked_spaces: primary ? 28 : 2,
    unlinked_spaces: managed + archived - (primary ? 28 : 2),
    spaces_with_open_vacancies: 1, spaces_with_upcoming_vacancies: 0,
    spaces_with_paused_vacancies: 0, spaces_with_current_occupancies: 2,
    spaces_without_active_vacancy: managed + archived - 1,
    spaces_requiring_reconciliation: primary ? 4 : 0,
    unmapped_legacy_listings: primary ? 3 : 0, invalid_listing_links: primary ? 1 : 0,
    reconciliation_incomplete: primary,
  };
}

const server = createServer(async (req, res) => {
  try {
    const { pathname: path, searchParams } = new URL(req.url, "http://127.0.0.1");
    const token = (req.headers.authorization ?? "").replace(/^Bearer /, "");
    if (path === base) {
      if (!["fixture-a", "fixture-b"].includes(token)) return json(res, {}, 401);
      return json(res, {
        user_id: token === "fixture-a" ? 1 : 2, full_name: "Fixture Landlord",
        email: "landlord@example.test", roles: ["landlord"], created_at: stamp,
      });
    }
    if (path === base + "/inventory/summary") {
      assert.ok(["fixture-a", "fixture-b"].includes(token));
      summaryCalls.push(token);
      if (token === "fixture-a" && firstFailure) {
        firstFailure = false;
        return json(res, { detail: "Inventory is temporarily unavailable." }, 503);
      }
      return json(res, summary(token));
    }
    if (path === base + "/properties") {
      assert.ok(["fixture-a", "fixture-b"].includes(token));
      assert.equal(searchParams.get("space_counts"), "true");
      propertyCalls.push(token);
      const primary = token === "fixture-a";
      const card = (property_id, name, active, open = 0, occupied = 0) => ({
        property_id, name, area_id: null, private_address: null, archived_at: null, row_version: 1,
        space_counts: { active_managed_spaces: active, spaces_with_open_vacancies: open, spaces_with_current_occupancies: occupied },
      });
      const items = primary
        ? [card(15, "Fixture Grove", 12, 1, 2), card(16, "Fixture Court", 12), card(17, "Fixture Lane", primaryTotal - 26)]
        : [card(20, "Fixture Hill", 4, 1, 2)];
      return json(res, { items, next_cursor: null });
    }
    assert.ok(!new RegExp("^" + base + "/properties/[0-9]+/summary$").test(path), "Property cards must not fetch summaries individually");
    if (path === base + "/vacancies/summary") return json(res, {
      total_vacancies: 0, upcoming: 0, open: 0, paused: 0, filled: 0, cancelled: 0, expired: 0,
    });
    if (path === base + "/leads/summary") return json(res, {
      total_leads: 0, closed_leads: 0, conversion_rate: 0,
      stages: { new: 0, contacted: 0, viewing_scheduled: 0, viewing_completed: 0,
        interested: 0, rented: 0, unsuccessful: 0, disputed: 0 },
    });
    if (path === base + "/notification-preferences") return json(res, {
      settings: [], email_supported: false, frequency_supported: false, frequency: "immediate",
      delivery_schedule: { timezone: "Africa/Johannesburg", saved_search_frequency: "immediate",
        quiet_hours_enabled: false, quiet_hours_start: null, quiet_hours_end: null },
    });
    if (path === base + "/notifications/history") return json(res, { items: [], total: 0, has_more: false, offset: 0, limit: 20 });
    if (path === base + "/notifications/unread-count") return json(res, { unread_count: 0 });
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



  const scope = ".managed-space-usage";
  const readMetric = (name) => "Array.from(document.querySelectorAll('.managed-space-usage dt'))"
    + ".find(node => node.textContent === " + JSON.stringify(name) + ")?.nextElementSibling?.textContent";
  const verifyMetric = (name, count) => until(
    readMetric(name) + " === " + JSON.stringify(String(count)), name + " equals " + count,
  );

  await viewport(1440, 1024);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "sign-in page");
  const routeChunks = () => evaluate("performance.getEntriesByType('resource').map(entry => entry.name)");
  assert.ok(!(await routeChunks()).some(name => /LandlordDashboardPage|DashboardPage|AdminOperationsDashboardPage/.test(name)));
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-a')");
  await navigate("/landlord");
  await has("Managed space usage");
  await until(
    "document.querySelector('.managed-space-usage [role=alert]')?.textContent.includes('temporarily unavailable')",
    "capacity retry after a failed read",
  );
  assert.equal(await evaluate(readMetric("Total managed spaces")), undefined);
  await click(scope + " button", "Try again");
  await click(scope + " summary", "Usage details");
  await verifyMetric("Total managed spaces", 37);
  await verifyMetric("Archived spaces", 6);
  await verifyMetric("Rooms needing review", 4);
  await verifyMetric("Unmapped legacy listings", 3);
  await has("Reconciliation incomplete");
  await has("1 listing has an invalid or duplicate space link");
  await screenshot("desktop-managed-space-usage");

  primaryTotal = 38;
  await click("button", "Refresh workspace");
  await verifyMetric("Total managed spaces", 38);
  assert.deepEqual(summaryCalls, ["fixture-a", "fixture-a", "fixture-a"]);
  assert.ok((await routeChunks()).some(name => name.includes("LandlordDashboardPage-")));
  await navigate("/landlord/properties");
  await has("Fixture Grove");
  await until("document.querySelector('.inventory-card-counts dd')?.textContent === '12'", "desktop room counts");
  await screenshot("desktop-property-portfolio");

  await viewport(390, 844, true);
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-b')");
  await navigate("/landlord");
  await verifyMetric("Total managed spaces", 4);
  await verifyMetric("Archived spaces", 1);
  await verifyMetric("Unmapped legacy listings", 0);
  assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
  assert.ok(!(await evaluate("document.querySelector('.managed-space-usage').textContent")).includes("Reconciliation incomplete"));
  assert.deepEqual(summaryCalls, ["fixture-a", "fixture-a", "fixture-a", "fixture-a", "fixture-b"]);
  const top = await evaluate("document.querySelector('.managed-space-usage').getBoundingClientRect().top + scrollY");
  await screenshot("mobile-managed-space-usage", top);
  await navigate("/landlord/properties");
  await has("Fixture Hill");
  await until("document.querySelector('.inventory-card-counts dd')?.textContent === '4'", "mobile room counts");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Fixture Grove"));
  assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
  assert.deepEqual(propertyCalls, ["fixture-a", "fixture-b"]);
  await screenshot("mobile-property-portfolio", 240);
  assert.deepEqual(exceptions, []);
  assert.deepEqual(fixtureErrors, []);
  console.log("Desktop and mobile capacity and property counts passed, including lazy routes, reconciliation, retry, refresh and owner isolation.");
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
