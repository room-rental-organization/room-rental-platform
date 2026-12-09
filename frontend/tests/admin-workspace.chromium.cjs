const { createServer } = require("node:http");
const { spawn } = require("node:child_process");
const { mkdtemp, mkdir, readFile, realpath, rm, writeFile } = require("node:fs/promises");
const { basename, dirname, join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { once } = require("node:events");
const assert = require("node:assert/strict");


const api = "/api/v1";
const admin = api + "/admin";
const date = "2026-12-08T08:00:00Z";
const root = resolve(__dirname, "..", "dist");
const out = process.env.INVENTORY_SMOKE_SCREENSHOT_DIR;
const browserPath = process.env.CHROMIUM_EXECUTABLE;
if (!browserPath) throw Error("Set CHROMIUM_EXECUTABLE to a local Chromium executable.");
const profilePrefix = "ux04-admin-smoke-";
const fixtureErrors = [];
const requests = [];
const mutations = [];
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const delay = pause;
const ownerName = "Nandi Reviewer";
const full = ["operations.read", "accounts.read", "accounts.restrict", "accounts.roles", "permissions.manage",
  "listings.review", "verification.review", "verification.evidence.read", "reports.read", "reports.manage", "reports.resolve",
  "disputes.read", "disputes.resolve", "audit.read", "vacancies.read", "abuse.read", "support.read", "notifications.read"];
const limited = ["verification.review", "reports.read", "disputes.read"];
const states = new Map([["full", full], ["limited", limited]]);
let overviewError = true;
let publishedError = true;
let accountRestricted = false;
let listingApproved = false;
let trustReviewed = false;
let disputeDismissed = false;

const listing = {
  listing_id: 24, area_id: 2, area_name: "Parkview", title: "Garden Courtyard Room",
  description: "Shared kitchen and a separate entrance.", room_type: "single_room",
  monthly_rent: "3600.00", deposit_amount: "900.00", address: "Approved Parkview locality",
  date_available: "2026-12-12", status: "pending", availability_status: "available",
  created_at: date, updated_at: date, amenities: ["Parking"], photos: [],
};
const report = {
  report_id: 31, listing_id: 24, tenant_id: 81, admin_id: null,
  lead_id: 41, target_user_id: null, details: "Fixture investigation note.",
  reason: "incorrect_rental_record", status: "open", priority: "high", created_at: date,
  assigned_at: null, escalated_at: null, closed_at: null, closure_reason: null,
};
const listingReport = { ...report, report_id: 32, lead_id: null, reason: "misleading_listing", priority: "urgent" };
const trust = {
  request_id: 52, user_id: 76, listing_id: 24, status: "pending", verification_type: "property_authorization",
  evidence_statement: "Synthetic owner statement", reviewer_user_id: null, decision_reason: null,
  submitted_at: date, updated_at: date, reviewed_at: null, expires_at: null,
};
function json(response, data, status = 200) {
  response.writeHead(status, { "content-type": "application/json", "cache-control": "no-store" });
  response.end(JSON.stringify(data));
}
async function body(request) {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  return JSON.parse(Buffer.concat(chunks).toString() || "{}");
}
const server = createServer(async (request, response) => {
  try {
    const { pathname, searchParams } = new URL(request.url, "http://127.0.0.1");
    const token = (request.headers.authorization ?? "").replace(/^Bearer /, "");
    if (pathname.startsWith(api) || pathname.startsWith("/health")) requests.push([request.method, pathname, token]);
    if (pathname === "/health" || pathname === "/health/database" || pathname === api + "/health/worker") {
      assert.equal(token, "");
      if (pathname.endsWith("database")) return json(response, { detail: "fixture internal database detail" }, 503);
      if (pathname.endsWith("worker")) return json(response, { detail: { status: "stale", heartbeat_at: date } }, 503);
      return json(response, { status: "ok" });
    }
    if (pathname === api + "/auth/login") {
      const credentials = await body(request);
      return json(response, { access_token: credentials.email.startsWith("limited") ? "limited" : "full", token_type: "bearer" });
    }
    if (pathname === api + "/users/me") {
      const role = states.has(token) ? "admin" : "tenant";
      return json(response, { user_id: token === "full" ? 1 : token === "limited" ? 2 : 81,
        full_name: token === "full" ? ownerName : token === "limited" ? "Limited Reviewer" : "Tenant Fixture",
        email: "fixture@example.test", roles: [role], created_at: date });
    }
    if (pathname.startsWith(admin)) {
      if (!states.has(token)) return json(response, {}, 403);
      const permissions = states.get(token);
      const path = pathname.slice(admin.length);
      if (path === "/me/permissions") return json(response, permissions);
      if (path === "/overview") {
        if (overviewError) { overviewError = false; return json(response, { detail: "fixture internal overview detail" }, 503); }
        return json(response, {
          as_of: date, registered_tenants: 120, registered_landlords: 39, active_accounts: 150, restricted_accounts: 9,
          pending_verifications: 12, outstanding_reports: 8, open_disputes: 3, open_support_cases: 4, open_abuse_indicators: 2,
          moderated_listings: 96, open_vacancies: 18,
          recent_activity: [{ event_type: "listing_moderation", target_id: 24, action: "approved", actor_user_id: 1, created_at: date }],
        });
      }
      if (path.startsWith("/users")) {
        assert.ok(permissions.includes("accounts.read"));
        if (path === "/users") return json(response, [
          { user_id: 73, full_name: "Jordan Example", roles: ["tenant"], is_suspended: accountRestricted, created_at: date },
        ]);
        if (path.endsWith("moderation-history")) return json(response, accountRestricted ? [
          { history_id: 1, action: "restricted", actor_user_id: 1, reason: "Verified policy breach", created_at: date },
        ] : []);
        if (path.endsWith("role-history")) return json(response, []);
        if (path.endsWith("restrict") || path.endsWith("restore")) {
          const data = await body(request);
          assert.equal(data.reason, "Verified policy breach");
          accountRestricted = path.endsWith("restrict");
          mutations.push(path);
          return json(response, { user_id: 73, is_suspended: accountRestricted });
        }
      }
      if (path === "/listings/pending") return json(response, listingApproved ? [] : [listing]);
      if (path === "/listings/published") {
        if (publishedError) { publishedError = false; return json(response, {}, 503); }
        return json(response, [{ ...listing, status: "active", title: "Willow Studio", listing_id: 64 }]);
      }
      if (path === "/listings/removed") return json(response, []);
      if (path === "/listings/24/moderation-history") return json(response, [
        { moderation_id: 9, decision: "corrections_requested", admin_id: 3, decided_at: date, reason: "Earlier review note" },
      ]);
      if (path === "/listings/24/approve") {
        mutations.push(path); listingApproved = true;
        return json(response, { ...listing, status: "active" });
      }
      if (path === "/trust-verifications") return json(response, trustReviewed ? [] : [trust]);
      if (path === "/trust-verifications/52/history") return json(response, [
        { history_id: 1, request_id: 52, action: "submitted", actor_type: "user", actor_user_id: 76, note: null, created_at: date },
      ]);
      if (path === "/trust-verifications/52/evidence") {
        assert.ok(permissions.includes("verification.evidence.read"));
        return json(response, [{ evidence_id: 76, content_type: "application/pdf", file_size_bytes: 2048, uploaded_at: date }]);
      }
      if (path === "/trust-verifications/52/decision") {
        mutations.push(path); trustReviewed = true;
        return json(response, { ...trust, status: "approved", reviewed_at: date });
      }
      if (path === "/reports") {
        const items = [report, listingReport];
        const status = searchParams.get("status");
        return json(response, status ? items.filter((item) => item.status === status) : items);
      }
      if (path === "/reports/31/history") return json(response, []);
      if (path === "/reports/31/assign") {
        mutations.push(path); report.status = "under_review"; report.admin_id = 1;
        return json(response, report);
      }
      if (path === "/reports/31/resolve") {
        mutations.push(path); report.status = "resolved";
        return json(response, report);
      }
      if (path === "/lead-disputes") return json(response, disputeDismissed ? [] : [{
        lead_id: 41, stage: "VIEWING_SCHEDULED", tenant_name: "Fixture Tenant", landlord_name: "Fixture Landlord",
        listing_title: listing.title, listing_address: listing.address, report_id: 31, report_status: report.status,
        report_reason: report.reason, report_details: report.details, report_created_at: date, history: [], report_history: [], dispute_history: [],
      }]);
      if (path === "/leads/41/dismiss-dispute") {
        mutations.push(path); disputeDismissed = true;
        return json(response, {});
      }
      if (path === "/audit-events") return json(response, [{
        event_id: 51, actor_user_id: 1, actor_role: "admin", action_type: "listing.approved", resource_type: "listing",
        resource_id: "24", created_at: date, outcome: "success", reason: "Audited moderation", request_id: "synthetic-request",
      }]);
      return json(response, []);
    }
    if (pathname.startsWith(api)) return json(response, []);
    if (/^\/assets\/[A-Za-z0-9_.-]+$/.test(pathname)) {
      const asset = await readFile(join(root, pathname.slice(1)));
      response.writeHead(200, { "Content-Type": pathname.endsWith(".css") ? "text/css" : "text/javascript" });
      return response.end(asset);
    }
    if (pathname.includes(".")) { response.writeHead(404); return response.end(); }
    const index = await readFile(join(root, "index.html"));
    response.writeHead(200, { "Content-Type": "text/html" });
    return response.end(index);
  } catch (error) {
    fixtureErrors.push(error);
    console.error(error);
    if (!response.headersSent) response.writeHead(500);
    response.end();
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
    } else if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") {
      console.log("Synthetic browser console:", ...message.params.args.map(item => item.description || item.value).slice(0,1));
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
      ")).find(node => node.getAttribute('aria-label') === " + JSON.stringify(text) + " || node.textContent.trim().startsWith(" + JSON.stringify(text) + "))";
    await until("Boolean(" + finder + ")", "control " + selector + " " + text);
    await evaluate(finder + ".click()");
  }

  async function press(key, code, windowsVirtualKeyCode) {
    const params = { key, code, windowsVirtualKeyCode };
    await send("Input.dispatchKeyEvent", { type: "keyDown", ...(key === "Enter" ? { text: "\r", unmodifiedText: "\r" } : {}), ...params });
    await send("Input.dispatchKeyEvent", { type: "keyUp", ...params });
  }

  function contrast(foreground, background) {
    function luminance(rgb) {
      const [red, green, blue] = rgb.match(/\d+/g).map((value) => {
        const channel = Number(value) / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
    }
    const values = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
    return (values[0] + 0.05) / (values[1] + 0.05);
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



  async function fill(selector,value) {
    await evaluate("(() => { const node=document.querySelector("+JSON.stringify(selector)+"); const type=node.tagName==='SELECT'?HTMLSelectElement:node.tagName==='TEXTAREA'?HTMLTextAreaElement:HTMLInputElement; Object.getOwnPropertyDescriptor(type.prototype,'value').set.call(node,"+JSON.stringify(value)+"); node.dispatchEvent(new Event(node.tagName==='SELECT'?'change':'input',{bubbles:true})); })()");
  }
  async function widths(label) {
    for (const width of [320,390,430,768,1440]) {
      await viewport(width, width < 760 ? 844 : 1000, width < 760);
      const info=await evaluate("({width:innerWidth, document:document.documentElement.scrollWidth})");
      assert.ok(info.document <= info.width, label + " overflows at " + width + ": " + JSON.stringify(info));
    }
  }

  let contrastRatio = 0;
  const count = (path, method = "GET") => requests.filter(([verb, url]) => verb === method && url === path).length;
  const first = async (selector) => {
    await until("Boolean(document.querySelector(" + JSON.stringify(selector) + "))", selector);
    await evaluate("document.querySelector(" + JSON.stringify(selector) + ").click()");
  };
  const expectPath = (path) => until("location.pathname === " + JSON.stringify(path), path);
  const confirm = async () => {
    await until("document.querySelector('.admin-action-dialog').open", "confirmation visible");
    await click(".admin-action-dialog button", "Confirm decision");
  };
  await viewport(1440, 1000);
  await navigate("/admin/users");
  await has("Welcome back");
  assert.ok(!requests.some(([, path]) => path.startsWith(admin)));
  await fill("input[type=email]", "admin@example.test");
  await fill("input[type=password]", "synthetic-password");
  await click("button", "Sign in");
  await expectPath("/admin/users");
  await has("Jordan Example");
  assert.equal(count(admin + "/me/permissions"), 1);
  assert.ok(!(await evaluate("document.body.innerText")).includes("Administrative reason"));
  await widths("accounts");
  await click("summary", "Review account");
  await fill(".admin-context textarea", "Verified policy breach");
  await evaluate("Array.from(document.querySelectorAll('button')).find(node => node.textContent.trim() === 'Restrict account').focus()");
  await press("Enter", "Enter", 13);
  await has("Confirm decision");
  await until("document.activeElement.textContent.trim() === 'Cancel'", "safe confirmation focus");
  await press("Escape", "Escape", 27);
  await until("!document.querySelector('.admin-action-dialog').open", "escape cancels confirmation");
  assert.equal(mutations.length, 0);
  assert.equal(await evaluate("document.activeElement.textContent.trim()"), "Restrict account");
  await click("button", "Restrict account");
  await confirm();
  await has("Account #73 was restricted.");
  await click("button", "View account history");
  await has("Verified policy breach");
  await click("button", "Restore account");
  await confirm();
  await has("Account #73 was restored.");
  await screenshot("desktop-admin-accounts");

  await click("#admin-primary-navigation a", "Overview");
  await has("Operational counts are temporarily unavailable.");
  await has("Listings awaiting moderation");
  await click("button", "Retry overview");
  await has("Registered tenants");
  assert.equal(count(admin + "/overview"), 2);
  assert.equal(count(admin + "/me/permissions"), 1);
  assert.equal(count(admin + "/listings/pending"), 0);
  assert.equal(count("/health"), 0);
  await responsiveOverview();
  await screenshot("desktop-admin-overview");
  await viewport(390, 900, true);
  await screenshot("mobile-admin-overview");
  await click("button", "Run checks");
  await has("Heartbeat stale");
  await has("Service reported unavailable");
  await has("Verified");
  assert.ok(!(await evaluate("document.body.innerText")).includes("fixture internal database detail"));
  assert.equal(count("/health"), 1);
  assert.equal(count("/health/database"), 1);
  assert.equal(count(api + "/health/worker"), 1);

  await click("a.admin-overview-queue", "Listings awaiting moderation");
  await has("Garden Courtyard Room");
  assert.equal(count(admin + "/listings/pending"), 1);
  assert.equal(count(admin + "/listings/published"), 0);
  assert.equal(count(admin + "/listings/removed"), 0);
  await widths("moderation");
  await screenshot("desktop-admin-moderation");
  await first("button[aria-label='Review Garden Courtyard Room']");
  await has("Advertised from");
  await click("button", "View history");
  await has("Earlier review note");
  await click("button", "Approve");
  await has("Publication still depends");
  await confirm();
  await has("The listing was approved.");
  await has("No listings are waiting for review.");
  await click(".admin-listing-tabs button", "Approved");
  await has("This queue could not be loaded.");
  await click("button", "Retry queue");
  await has("Willow Studio");
  await click(".admin-listing-tabs button", "Removed");
  await has("No listings have been removed.");

  await click(".workspace-secondary a", "Verification");
  await has("Verification queue");
  await has("Listing #24");
  assert.equal(count(admin + "/trust-verifications/52/evidence"), 0);
  await widths("verification");
  await viewport(390, 900, true);
  await screenshot("mobile-admin-verification");
  await click("summary", "Review request");
  await click("button", "Review private evidence");
  await has("application/pdf");
  await click("button", "View audit history");
  await has("submitted");
  await fill(".admin-context textarea", "Reviewed submitted evidence");
  await click("button", "Approve");
  await confirm();
  await has("Verification request #52 was updated.");

  await click("#admin-primary-navigation a", "Cases");
  await has("Report queue");
  await widths("reports");
  await fill(".workspace-filter select", "listing");
  await has("Report #32");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Report #31"));
  await fill(".workspace-filter select", "all");
  await click("summary", "Review report");
  await click("button", "Assign to me");
  await has("Report #31 is now under review.");
  await fill("form select", "under_review");
  await has("Report #31");
  if (await evaluate("Boolean(document.querySelector('details.admin-context:not([open])'))")) {
    await click("details.admin-context:not([open]) > summary", "Review report");
  }
  await screenshot("desktop-admin-report");
  await until("Boolean(document.querySelector('details.admin-context[open] textarea'))", "assigned report action is visible");
  await fill("details.admin-context[open] textarea", "Report investigated");
  await click("button", "Resolve");
  await has("associated lead dispute");
  await confirm();
  await has("remains a separate decision.");
  await click(".workspace-secondary a", "Rental disputes");
  await has("Rental disputes");
  await has("Report resolved");
  await widths("disputes");
  await click("summary", "Review dispute");
  await viewport(390, 900, true);
  await screenshot("mobile-admin-dispute");
  await fill(".admin-context textarea", "Existing lead stage remains accurate.");
  await click("button", "Dismiss dispute");
  await has("without changing its stage?");
  await confirm();
  await has("Dispute for lead #41 was dismissed.");

  await navigate("/admin/audit");
  await has("Security audit log");
  await has("Audited moderation");
  await widths("audit");
  await navigate("/admin/undeclared");
  await has("Admin page not found");

  const priorEvidenceReads = count(admin + "/trust-verifications/52/evidence");
  await evaluate("sessionStorage.setItem('room-rental-access-token','limited')");
  trustReviewed = false;
  await navigate("/admin/trust");
  await has("Verification queue");
  await click("summary", "Review request");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Review private evidence"));
  assert.equal(count(admin + "/trust-verifications/52/evidence"), priorEvidenceReads);
  await click("#admin-primary-navigation a", "Cases");
  await has("Report queue");
  await click("summary", "Review report");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Assign to me"));
  const userReads = count(admin + "/users");
  await navigate("/admin/users");
  await has("Access restricted");
  assert.equal(count(admin + "/users"), userReads);
  await evaluate("sessionStorage.setItem('room-rental-access-token','tenant')");
  await navigate("/admin/trust");
  await has("Administrator access required");
  assert.ok(!(await evaluate("document.body.innerText")).includes(ownerName));
  assert.deepEqual(mutations, ["/users/73/restrict", "/users/73/restore", "/listings/24/approve", "/trust-verifications/52/decision",
    "/reports/31/assign", "/reports/31/resolve", "/leads/41/dismiss-dispute"]);
  assert.deepEqual(fixtureErrors.map(String), []);
  assert.deepEqual(exceptions, []);
  console.log(JSON.stringify({ widths: [320, 390, 430, 768, 1440], contrast: contrastRatio, requests: Object.fromEntries(
    [...new Set(requests.map(([, path]) => path))].map((path) => [path, requests.filter(([, value]) => value === path).length])
  ), fixtureMutations: mutations.length }, null, 2));

  async function responsiveOverview() {
    await widths("overview");
    await evaluate("document.body.tabIndex = -1; document.body.focus()");
    await press("Tab", "Tab", 9);
    await until("document.activeElement.classList.contains('workspace-skip')", "admin skip link focus");
    await press("Enter", "Enter", 13);
    await until("document.activeElement.id === 'workspace-content'", "admin main content focus");
    const colors = await evaluate("(() => { const action=document.querySelector('.admin-overview-queue');const style=getComputedStyle(action);return [style.color, style.backgroundColor]; })()");
    contrastRatio = contrast(...colors);
    assert.ok(contrastRatio >= 4.5, "overview queue contrast " + contrastRatio);
  }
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
