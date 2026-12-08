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
const profilePrefix = "tenant-matching-smoke-";
const fixtureErrors = [];
const submitted = [];
const stamp = "2026-12-08T10:00:00Z";
let reviewRevision = 0;
let tenantPaused = false;
const delay = (ms) => new Promise((done) => setTimeout(done, ms));

const listing = { listing_id: 12, area_id: 3, area_name: "Parkview", title: "Willow Garden Room",
  description: "A quiet room near the local library.", room_type: "single_room", monthly_rent: "3500.00",
  deposit_amount: "1500.00", address: "Synthetic Parkview address", date_available: "2026-12-15",
  status: "active", availability_status: "available", created_at: stamp, updated_at: stamp,
  photos: [], amenities: ["Parking"] };
const vacancy = { vacancy_id: 21, listing_id: 12, availability_date: "2026-12-15", monthly_rent: "3500.00",
  status: "open", expires_at: null, completed_at: null, created_at: stamp, updated_at: stamp };
const landlord = { user_id: 1, full_name: "Fixture Landlord", email: "landlord@example.test", roles: ["landlord"], created_at: stamp };
const tenant = { user_id: 2, full_name: "Fixture Tenant", email: "tenant@example.test", roles: ["tenant"], created_at: stamp };
const budget = { criterion: "budget", points_awarded: "30.00", maximum_points: 30, explanation: "Monthly rent is within the tenant's budget." };
const score = { compatibility_score: "95.00", criteria: [budget],
  eligibility_explanations: ["All required amenities are available.", "The vacancy is open and approved."] };
const trustedListing = { phone_verified: false, phone_status: "unverified", phone_confirmed_at: null,
  identity_status: "unverified", identity_confirmed_at: null, property_authorization_status: "unverified",
  property_authorization_confirmed_at: null, listing_moderation_status: "approved", listing_moderated_at: stamp,
  listing_updated_at: stamp, verification_disclaimer: "Verification checks do not guarantee a booking." };
const rentalProfile = { profile_id: 41, minimum_budget: "2500.00", maximum_budget: "4500.00",
  preferred_room_type: "single_room", expected_move_in_date: "2026-12-20", expected_duration_months: 12,
  preferred_locations: [{ area_id: 3, name: "Parkview" }], required_amenities: [],
  consent_version: "v1", consented_at: stamp, created_at: stamp, updated_at: stamp,
  completeness: { percentage: 100, is_complete: true, missing_fields: [] } };
const page = (items) => ({ items, total: items.length, limit: 20, offset: 0, has_more: false });
function json(response, body, status = 200) {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "private, no-store" });
  response.end(JSON.stringify(body));
}

const server = createServer(async (req, res) => {
  try {
    const { pathname: path, searchParams } = new URL(req.url, "http://127.0.0.1");
    const token = (req.headers.authorization ?? "").replace(/^Bearer /, "");
    if (path === base) {
      if (token === "fixture-tenant") return json(res, tenant);
      if (token === "fixture-landlord") return json(res, landlord);
      return json(res, {}, 401);
    }
    if (path === "/api/v1/areas") return json(res, [{ area_id: 3, name: "Parkview" }]);
    if (path === "/api/v1/amenities") return json(res, [{ amenity_id: 1, name: "Parking" }]);
    if (path === base + "/rental-profile" || path === base + "/ready-to-move") {
      assert.equal(token, "fixture-tenant");
      const status = { participation_status: tenantPaused ? "paused" : "active",
        current_consent_version: "v1", consent_is_current: true, consent_version: "v1", consented_at: stamp };
      return json(res, path.endsWith("/rental-profile") ? { ...rentalProfile, ...status } : status);
    }
    if (path === base + "/rental-profile/matches") {
      assert.equal(token, "fixture-tenant");
      if (tenantPaused) return json(res, { detail: "Ready-to-Move is paused." }, 409);
      return json(res, page([{
        ...score, match_exposure_id: 801, match_review: "fixture-match-proof-" + (++reviewRevision),
        vacancy_id: 21, listing_id: 12, room_title: listing.title, area_name: listing.area_name,
        monthly_rent: vacancy.monthly_rent, availability_date: vacancy.availability_date, room_type: listing.room_type,
        vacancy_status: "open", listing_updated_at: stamp, vacancy_updated_at: stamp, landlord_trust: trustedListing,
      }]));
    }
    if (path === base + "/vacancies/21/matches") {
      if (token !== "fixture-landlord") return json(res, { detail: "Unavailable." }, 403);
      return json(res, page([{ ...score, tenant_trust: null, profile: {
        preferred_locations: ["Parkview"], minimum_budget: "2500.00", maximum_budget: "4500.00",
        preferred_room_type: "single_room", expected_move_in_date: "2026-12-20",
        expected_duration_months: 12, required_amenities: [],
      } }]));
    }
    if (path === base + "/vacancies") return json(res, token === "fixture-landlord" ? [vacancy] : []);
    if (path === base + "/vacancies/summary") return json(res, {
      total_vacancies: 1, upcoming: 0, open: 1, paused: 0, filled: 0, cancelled: 0, expired: 0,
    });
    if (path === base + "/listings") return json(res, token === "fixture-landlord" ? [listing] : []);
    if (path === "/api/v1/listings/12") return json(res, listing);
    if (path === "/api/v1/listings/12/trust") return json(res, {
      ...trustedListing, active_listing_count: 1, account_created_at: stamp,
    });
    if (path === "/api/v1/listings/12/contact-requests" && req.method === "POST") {
      assert.equal(token, "fixture-tenant");
      assert.equal(searchParams.get("match_exposure_id"), "801");
      assert.equal(searchParams.has("match-review"), false);
      submitted.push(req.headers["x-match-review"]);
      if (submitted.length === 1) return json(res, { detail: "The rental match is no longer current. Refresh your matches and try again." }, 422);
      assert.notEqual(submitted[0], submitted[1]);
      return json(res, { request_id: 22, listing_id: 12, vacancy_id: 21, match_exposure_id: 801, status: "pending" }, 201);
    }
    if (path === base + "/notifications/history") return json(res, page([]));
    if (path === base + "/notifications/unread-count") return json(res, { unread_count: 0 });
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



  await viewport(1440, 1000);
  await navigate("/login");
  await until("document.querySelector('#auth-heading') !== null", "sign-in page");
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-landlord')");
  await navigate("/landlord/vacancies");
  await has("Willow Garden Room");
  await click("summary", "Ready-to-Move tenant matches");
  await has("Showing 1 of 1 eligible profiles");
  await click(".landlord-vacancy-match-details summary", "View rental preferences and match reasons");
  await has("Monthly rent is within the tenant's budget.");
  assert.ok(!(await evaluate("document.querySelector('.landlord-vacancy-match-list').textContent")).includes(tenant.email));
  await screenshot("desktop-landlord-matches", 300);
  await click("button", "Manage registered tenant interest");
  await has("Future Tenant Interest");

  await viewport(390, 844, true);
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-tenant')");
  await navigate("/tenant?view=matches");
  await has("Willow Garden Room");
  const roomLink = "document.querySelector('.tenant-vacancy-matches a[href^=\"/listings/12?\"]')";
  await until("Boolean(" + roomLink + ")", "tenant reviewed vacancy");
  assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
  const matchTop = await evaluate("document.querySelector('.tenant-vacancy-matches').getBoundingClientRect().top + scrollY");
  await screenshot("mobile-tenant-matches", matchTop);
  await evaluate(roomLink + ".click()");
  await has("Request to contact");
  assert.match(await evaluate("location.hash"), /^#match-review=fixture-match-proof-/);
  await click("button", "Request to contact");
  await has("The rental match is no longer current");
  await click("a", "Return to your rental matches");
  await has("Willow Garden Room");
  await until("Boolean(" + roomLink + ")", "refreshed tenant reviewed vacancy");
  await evaluate(roomLink + ".click()");
  await click("button", "Request to contact");
  await has("Your contact request was submitted.");
  assert.equal(submitted.length, 2);
  assert.ok(submitted.every((value) => /^fixture-match-proof-/.test(value)));

  tenantPaused = true;
  await navigate("/tenant?view=matches");
  await has("Open vacancies matched to you");
  assert.ok(!(await evaluate("document.querySelector('.tenant-vacancy-matches').textContent")).includes(listing.title));
  assert.deepEqual(exceptions, []);
  assert.deepEqual(fixtureErrors, []);
  console.log("Desktop anonymous landlord discovery and mobile tenant matching passed, including registered-interest navigation, stale-link recovery, enquiry attribution and paused state.");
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
