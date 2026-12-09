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
const profilePrefix = "ux03-marketplace-tenant-smoke-";
const radiusFixture = process.argv.includes("--radius-fixture");
const supportFixture = process.argv.includes("--support-layout");
const futureInterestFixture = process.argv.includes("--future-interest-layout");
let futureInterestState = "no_rooms";
const supportPosts = [];
let supportRequest = null;
let supportHistoryUnavailable = true;
const radiusCursors = [];
let releaseBasePage;
const basePageGate = new Promise((release) => { releaseBasePage = release; });
const fixtureErrors = [];
const submitted = []; const calls = []; let saved = false, searches = [], trustFail = true, mapFail = true, amenityFail = false;
const stamp = "2026-12-08T10:00:00Z";
let reviewRevision = 0;
let tenantPaused = false;
const delay = (ms) => new Promise((done) => setTimeout(done, ms));

const listing = { listing_id: 12, area_id: 3, area_name: "Parkview", title: "Willow Garden Room",
  description: "A quiet room near the local library.", room_type: "single_room", monthly_rent: "3500.00",
  deposit_amount: "1500.00", address: "Synthetic Parkview address", date_available: "2026-12-15",
  status: "active", availability_status: "available", created_at: stamp, updated_at: stamp,
  photos: [], amenities: ["Parking"] };
const opportunity = {
  opportunity_id: 61, listing_id: listing.listing_id, listing_title: listing.title,
  address: "", area_name: listing.area_name, room_type: listing.room_type,
  monthly_rent: listing.monthly_rent, amenities: [], available_from: "2027-01-15",
  available_until: null, available_units: 1, expected_rental_duration_months: 12,
  status: "open", availability_status: "open", max_active_registrations: 5,
  active_registration_count: 0, waitlist_count: 0, waitlist_enabled: true,
};
const registration = {
  interest_id: 81, tenant_name: "Synthetic Future Tenant", opportunity,
  expected_move_in_date: "2027-02-01", expected_duration_months: 12,
  monthly_budget: "4000.00", preferred_room_type: "single_room", required_amenities: [],
  status: "active", reservation_confirmed: false, registered_at: stamp,
  expires_at: "2027-02-01T10:00:00Z", history: [], compatibility_score: 90,
  compatibility_reasons: ["Rent is within budget."],
};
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
    calls.push([req.method,path,searchParams.get("offset")]);
    if (path === "/api/v1/auth/login" && req.method === "POST") return json(res,{access_token:"fixture-tenant",token_type:"bearer"});
    if (supportFixture && path === "/api/v1/support/cases") {
      if (token !== "fixture-landlord" && token !== "fixture-tenant") return json(res, {}, 401);
      if (req.method === "GET") {
        if (token === "fixture-landlord" && supportHistoryUnavailable) {
          supportHistoryUnavailable = false;
          return json(res, { detail: "History is temporarily unavailable." }, 503);
        }
        return json(res, token === "fixture-landlord" && supportRequest ? [supportRequest] : []);
      }
      assert.equal(token, "fixture-landlord");
      let raw = "";
      for await (const chunk of req) raw += chunk.toString();
      const payload = JSON.parse(raw);
      supportPosts.push(payload);
      if (supportPosts.length === 1) return json(res, { detail: "The request could not be saved. Try again." }, 503);
      supportRequest = {
        ...payload, case_id: 34, status: "open", created_at: stamp, updated_at: stamp, resolution_note: null,
      };
      return json(res, supportRequest, 201);
    }
    if (path === "/api/v1/listings/search") {
      assert.equal(searchParams.get("limit"), "50");
      assert.equal(searchParams.has("offset"), false);
      if (radiusFixture && searchParams.has("radius_km")) {
        assert.equal(searchParams.get("radius_km"), "5");
        assert.equal(searchParams.get("latitude"), "-26.16");
        const cursor = searchParams.get("cursor");
        radiusCursors.push(cursor);
        if (cursor !== null) assert.equal(cursor, "radius-next");
        const item = { ...listing, listing_id: cursor ? 72 : 71, title: cursor ? "Second nearby room" : "First nearby room" };
        return json(res, { items:[item], has_more: cursor === null, next_cursor: cursor === null ? "radius-next" : null });
      }
      if (radiusFixture) await basePageGate;
      const locality = searchParams.get("locality");
      const rosebank = {...listing, listing_id:51, title:"Rosebank Courtyard Room", area_name:"Rosebank", address:"Synthetic Rosebank area"};
      if (locality === "Rosebank" || searchParams.get("cursor") === "fixture-next") {
        return json(res, {items:[rosebank], has_more:false, next_cursor:null});
      }
      if (locality) return json(res, {items:[], has_more:false, next_cursor:null});
      return json(res, {items:[listing,{...listing,listing_id:14,title:"Parkview Studio",room_type:"self_contained",monthly_rent:"4400.00",has_map_location:false},
        {...listing,listing_id:15,title:"Oak Street Room",monthly_rent:"2950.00"},
        ...Array.from({length:47},(_,i)=>({...listing,listing_id:100+i,title:"Parkview Room " + (i+4)}))],
        has_more:true, next_cursor:"fixture-next"});
    }
    if (path === base + "/saved-listings") return json(res,saved?[listing]:[]);
    if (path === base + "/saved-listings/12") {
      assert.equal(token,"fixture-tenant");
      if (req.method === "PUT") saved=true;
      if (req.method === "DELETE") saved=false;
      return json(res,{listing_id:12,is_saved:saved});
    }
    if (path === base + "/saved-searches" && req.method === "POST") {
      assert.equal(token,"fixture-tenant");
      let body="";
      for await (const chunk of req) body+=chunk;
      searches=[{location:null,room_type:null,minimum_rent:null,maximum_rent:null,amenities:[],...JSON.parse(body),saved_search_id:88,created_at:stamp,alerts_enabled:false}];
      return json(res, searches[0],201);
    }
    if (path === base + "/saved-searches") return json(res,searches);
    if (path === base + "/contact-requests") return json(res,token==="fixture-tenant"?[
      {request_id:22,listing_id:12,status:"approved",requested_at:stamp,vacancy_id:21}
    ]:[]);
    if (path === base + "/lead-enquiries") return json(res, token==="fixture-tenant"?[{
      lead_id:72,contact_request_id:22,listing_id:12,listing_title:listing.title,listing_address:"Parkview",
      stage:"VIEWING_SCHEDULED",dispute_status:"none",rented_at:null,created_at:stamp,updated_at:stamp
    }]:[]);
    if (path === base + "/conversation-summaries") return json(res, {
      items: token === "fixture-tenant" ? [{
        conversation_id:81, contact_request_id:22, created_at:stamp, accommodation_title:listing.title,
        counterpart_name:"Morgan", latest_preview:"Would Saturday morning suit you for a viewing?",
        latest_activity_at:stamp, unread:true,
      }] : [],
      next_cursor:null,
    });
    if (path === "/api/v1/conversations/81/messages") return token==="fixture-tenant" ? json(res,[{
      message_id:90,conversation_id:81,sender_id:1,content:"Would Saturday morning suit you for a viewing?",status:"sent",sent_at:stamp,read_at:null
    }]) : json(res,{},404);
    if (path === "/api/v1/interest-opportunities") return json(res,[{
      opportunity_id:61,listing_id:12,listing_title:listing.title,area_name:listing.area_name,address:"",
      room_type:listing.room_type,monthly_rent:listing.monthly_rent,amenities:[],available_from:"2027-01-15",
      available_until:null,expected_rental_duration_months:12,status:"open",availability_status:"open",
      public_action:"register_interest",waitlist_enabled:true
    }]);
    if (path === "/api/v1/listings/12/map-location") {
      if (mapFail) { mapFail=false; return json(res,{detail:"Synthetic map unavailable"},503); }
      return json(res,{approximate_latitude:-26.16,approximate_longitude:28.02});
    }
    if (path === "/api/v1/listings/14") return json(res,{...listing,listing_id:14,title:"Parkview Studio",has_map_location:false});
    if (path === "/api/v1/listings/12/trust" && trustFail) { trustFail=false; return json(res,{detail:"Synthetic trust unavailable"},503); }
    if (path === "/api/v1/amenities" && amenityFail) return json(res,{detail:"Synthetic amenities unavailable"},503);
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
    if (futureInterestFixture && path === base + "/interest-opportunities") {
      assert.equal(token, "fixture-landlord");
      const published = futureInterestState === "no_registrations" || futureInterestState === "registrations";
      return json(res, published ? [opportunity] : []);
    }
    if (futureInterestFixture && path === base + "/received-rental-interests") {
      assert.equal(token, "fixture-landlord");
      const budget = Number(searchParams.get("minimum_budget"));
      return json(res, futureInterestState === "registrations" && budget <= 4000 ? [registration] : []);
    }
    if (path === base + "/listings") {
      const hasRooms = !futureInterestFixture || futureInterestState !== "no_rooms";
      return json(res, token === "fixture-landlord" && hasRooms ? [listing] : []);
    }
    if (path === "/api/v1/listings/12") return json(res, {...listing, date_available:"2026-12-11", has_map_location:true});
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
    } else if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") {
      console.log("Synthetic browser console:", ...message.params.args.map(item => item.description || item.value).slice(0,1));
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
  if (radiusFixture) await send("Page.addScriptToEvaluateOnNewDocument", { source: String.raw`(() => {
    class FixtureAutocomplete extends HTMLElement {}
    customElements.define('fixture-address-picker', FixtureAutocomplete);
    window.google = { maps: { importLibrary: (name) => Promise.resolve(
      name === 'places' ? { PlaceAutocompleteElement: FixtureAutocomplete } : {},
    ) } };
  })();` });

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
    await evaluate("(() => { const node=document.querySelector("+JSON.stringify(selector)+"); const type=node.tagName==='SELECT'?HTMLSelectElement:HTMLInputElement; Object.getOwnPropertyDescriptor(type.prototype,'value').set.call(node,"+JSON.stringify(value)+"); node.dispatchEvent(new Event(node.tagName==='SELECT'?'change':'input',{bubbles:true})); })()");
  }
  async function widths(label) {
    for (const width of [320,390,430,768,1440]) {
      await viewport(width, width < 760 ? 844 : 1000, width < 760);
      const info=await evaluate("({width:innerWidth, document:document.documentElement.scrollWidth})");
      assert.ok(info.document <= info.width, label + " overflows at " + width + ": " + JSON.stringify(info));
    }
  }
  await viewport(1440,1000);
  await navigate("/");
  if (futureInterestFixture) {
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-landlord')");
    async function openFutureInterest(state) {
      futureInterestState = state;
      await navigate("/");
      await navigate("/landlord#future");
      await until("Boolean(document.querySelector('#opportunity-management-heading'))", "future interest workspace");
    }

    await openFutureInterest("no_rooms");
    await has("Get a room ready to accept interest");
    assert.equal(await evaluate("document.querySelector('.future-interest-empty a').getAttribute('href')"), "/landlord/rooms");
    assert.equal(await evaluate("document.querySelectorAll('#landlord-primary-navigation [aria-current=page]').length"), 1);
    assert.equal(await evaluate("document.querySelector('#landlord-primary-navigation [aria-current=page]').getAttribute('aria-label')"), "Tenants");
    const point = await evaluate(`(() => {
      const rect = document.querySelector('#landlord-primary-navigation [aria-label=Messages]').getBoundingClientRect();
      return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
    })()`);
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", ...point });
    assert.equal(await evaluate("document.querySelector('#landlord-primary-navigation a:hover').getAttribute('aria-label')"), "Messages");
    assert.ok(await evaluate(`getComputedStyle(document.querySelector('#landlord-primary-navigation a:hover')).backgroundColor
      !== getComputedStyle(document.querySelector('#landlord-primary-navigation [aria-current=page]')).backgroundColor`));
    assert.equal(await evaluate("document.querySelector('.future-interest-filters') === null"), true);
    await widths("future interest with no advertisement");

    await openFutureInterest("no_window");
    await has("No future availability is open yet.");
    await click("button", "Set future availability");
    await until("Boolean(document.querySelector('#future-interest .rental-interest-form'))", "availability editor");

    await openFutureInterest("no_registrations");
    await has("No tenant interest yet.");
    assert.equal(await evaluate("document.querySelector('.future-interest-filters') === null"), true);

    await openFutureInterest("registrations");
    await has("Synthetic Future Tenant");
    assert.ok(await evaluate(`document.querySelector('#received-rental-interests-heading')
      .compareDocumentPosition(document.querySelector('#opportunity-management-heading')) & Node.DOCUMENT_POSITION_FOLLOWING`));
    assert.equal(await evaluate("document.querySelector('.future-interest-filters').open"), false);
    await widths("future interest with registrations");
    await viewport(390, 844, true);
    await click(".future-interest-filters summary", "Filters");
    await fill(".future-interest-filters input[type=number]", "5000");
    await click("button", "Apply filters");
    await has("No registrations match these filters.");
    await click("button", "Clear filters");
    await has("Synthetic Future Tenant");
    await click("button", "Manage future availability");
    assert.equal(await evaluate("document.activeElement.id"), "opportunity-management-heading");
    assert.equal(await evaluate("location.hash"), "#future");
    assert.deepEqual(fixtureErrors, []);
    assert.deepEqual(exceptions, []);
    console.log("Future interest empty states, registration filters, availability and navigation passed on desktop and mobile.");
    return;
  }
  if (supportFixture) {
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-landlord')");
    await navigate("/support");
    await has("Support requests");
    await has("Your support requests could not be loaded.");
    await click("button", "Retry requests");
    await has("You have not submitted a support request yet.");
    await widths("support");
    const layout = `(() => {
      const topic = document.querySelector('.support-form-fields select').getBoundingClientRect();
      const subject = document.querySelector('input[name=subject]').getBoundingClientRect();
      const details = document.querySelector('textarea[name=details]').getBoundingClientRect();
      return { topic: topic.y, subject: subject.y, subjectLeft: subject.left, topicRight: topic.right, details: details.y, height: details.height };
    })()`;
    let fields = await evaluate(layout);
    assert.ok(Math.abs(fields.topic - fields.subject) <= 1 && fields.subjectLeft > fields.topicRight);
    assert.ok(fields.details > fields.subject && fields.height >= 125);
    await viewport(390, 844, true);
    fields = await evaluate(layout);
    assert.ok(fields.topic < fields.subject && fields.subject < fields.details);
    await fill("input[name=subject]", "Fixture account support");
    await evaluate(`(() => {
      const textarea = document.querySelector('textarea[name=details]');
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(textarea, 'Please help me with this synthetic request.');
      textarea.dispatchEvent(new Event('input', { bubbles:true }));
    })()`);
    await click("button", "Submit support request");
    await has("The request could not be saved. Try again.");
    assert.equal(await evaluate("document.querySelector('input[name=subject]').value"), "Fixture account support");
    await click("button", "Submit support request");
    await has("Your support request has been submitted.");
    await has("Fixture account support");
    assert.equal(supportPosts.length, 2);
    assert.deepEqual(supportPosts[0], supportPosts[1]);
    await evaluate("sessionStorage.setItem('room-rental-access-token', 'fixture-tenant')");
    await navigate("/support");
    await has("You have not submitted a support request yet.");
    assert.ok(!(await evaluate("document.body.innerText")).includes("Fixture account support"));
    assert.deepEqual(fixtureErrors, []);
    assert.deepEqual(exceptions, []);
    console.log("Support layout, request retry, history, and account separation passed on desktop and mobile.");
    return;
  }
  if (radiusFixture) {
    await click(".filter-toggle", "Filters +");
    await click("button", "Find a location on Maps");
    await until("Boolean(document.querySelector('fixture-address-picker'))", "synthetic location picker");
    await evaluate(`(() => {
      const event = new Event("gmp-select");
      event.placePrediction = { toPlace: () => ({
        id: "synthetic-public-place",
        formattedAddress: "Parkview",
        location: { toJSON: () => ({ lat: -26.16, lng: 28.02 }) },
        fetchFields: async () => {},
      }) };
      document.querySelector("fixture-address-picker").dispatchEvent(event);
    })()`);
    for (let attempt = 0; attempt < 60 && radiusCursors.length === 0; attempt++) await delay(25);
    assert.deepEqual(radiusCursors, [null]);
    releaseBasePage();
    await has("First nearby room");
    await click("button", "Load more rooms");
    await has("Second nearby room");
    assert.deepEqual(radiusCursors, [null, "radius-next"]);
    assert.deepEqual(fixtureErrors, []);
    assert.deepEqual(exceptions, []);
    console.log("A delayed base page left the radius request and its pagination cursor intact.");
    return;
  }
  await has("Willow Garden Room");
  const initialRequests = calls.slice();
  assert.equal(initialRequests.filter(([,path])=>path==="/api/v1/listings/search").length,1);
  assert.ok(!initialRequests.some(([,path])=>path==="/api/v1/listings"));
  assert.ok(!initialRequests.some(([,path])=>path==="/api/v1/amenities" || path.endsWith("map-location")));
  const searchColors = await evaluate("(() => { const button = Array.from(document.querySelectorAll('button')).find(node => node.textContent.trim() === 'Apply filters'); const style = getComputedStyle(button); return [style.color, style.backgroundColor]; })()");
  const searchContrast = contrast(...searchColors);
  assert.ok(searchContrast >= 4.5, "primary search action contrast: " + searchContrast);
  await widths("public marketplace");
  await screenshot("desktop-marketplace");
  await viewport(390,844,true);
  await screenshot("mobile-marketplace");
  await click("button","Load more rooms");
  await has("Rosebank Courtyard Room");
  await fill("#room-location","Rosebank");
  await click("button","Apply filters");
  await until("document.activeElement.id === 'room-results'", "focus moves to the results after Apply");
  await until("location.search.includes('Rosebank')","location filter in address bar");
  await has("Rosebank Courtyard Room");
  await until("!document.body.innerText.includes('Willow Garden Room')","server filters the complete catalogue");
  assert.ok(!calls.some(([,path])=>path==="/api/v1/listings"));
  await has("All pages for this search are loaded.");
  await fill("#room-location","No such suburb");
  await click("button","Apply filters");
  await has("No rooms match these filters in the completed search.");
  await evaluate("history.back()");
  await has("Rosebank Courtyard Room");
  await evaluate("history.forward()");
  await has("No rooms match these filters in the completed search.");
  await viewport(1440,1000);
  const detailStart=calls.length;
  await navigate("/listings/12?browse=%2F%3Flocation%3DRosebank");
  await has("Advertised availability");
  await has("11 Dec 2026");
  await has("Trust information is temporarily unavailable.");
  const detailReads=calls.slice(detailStart);
  assert.ok(!detailReads.some(([,path])=>path.endsWith("map-location")));
  await click("button","Retry trust information");
  await until("Array.from(document.querySelectorAll('[aria-labelledby=\"landlord-trust-heading\"] span')).some(span => /unverified|not verified/i.test(span.innerText))","unverified after successful trust lookup");
  await screenshot("desktop-listing-detail");
  await click("button","Show approximate map");
  await has("The approximate map location could not be loaded.");
  await click("button","Retry map location");
  await has("Google Maps is unavailable");
  await has("Monthly rent");
  await navigate("/listings/14");
  await has("No approximate map location is available.");
  await navigate("/listings/12?match_exposure_id=801#match-review=fixture-auth-proof");
  await click("a","Sign in as a tenant");
  await until("location.pathname==='/login' && location.search.includes('match_exposure_id') && location.hash.includes('fixture-auth-proof')","match proof stays in auth fragment");
  assert.ok(!(await evaluate("location.search")).includes("fixture-auth-proof"));
  await fill("input[type=email]","tenant@example.test");
  await fill("input[type=password]","synthetic-password");
  await click("button","Sign in");
  await until("location.pathname==='/listings/12' && location.hash.includes('fixture-auth-proof')","authentication returns to exact reviewed listing");
  await has("Request to contact");
  await click("summary","Safety and reporting");
  await has("Report this listing");
  await click("summary","Safety and reporting");
  await viewport(390,844,true);
  await screenshot("mobile-listing-detail");
  await navigate("/");
  await until("Boolean(document.querySelector('[aria-label=\"Save room: Willow Garden Room\"]'))","save action after saved status");
  await evaluate("document.querySelector('[aria-label=\"Save room: Willow Garden Room\"]').click()");
  await has("Room added to Saved.");
  await fill("#room-location","Parkview");
  await click("button","Apply filters");
  await click("button","Save this search");
  await has("Search saved");
  await navigate("/tenant?view=saved");
  await has("Willow Garden Room");
  await has("Saved searches");
  await has("Parkview");
  await navigate("/tenant?view=matches");
  await has("Ready-to-Move matches");
  await has("Willow Garden Room");
  await has("15 Dec 2026");
  await screenshot("mobile-ready-to-move");
  await navigate("/tenant?view=activity");
  await has("Willow Garden Room");
  await has("Viewing scheduled");
  await evaluate("document.activeElement.blur()");
  await press("Tab", "Tab", 9);
  await until("document.activeElement.classList.contains('workspace-skip')", "skip link is keyboard reachable");
  await press("Enter", "Enter", 13);
  await until("document.activeElement.id === 'workspace-content'", "skip link moves focus to the tenant workspace");
  await widths("activity");
  await screenshot("desktop-tenant-activity");
  await viewport(390,844,true);
  await screenshot("mobile-tenant-activity");
  amenityFail=true;
  await navigate("/tenant?view=future");
  await has("Optional amenity choices are unavailable.");
  await has("Willow Garden Room");
  await click("button","Register free interest");
  await has("Expected move-in date");
  await screenshot("mobile-future-availability");
  amenityFail=false;
  await click("button","Retry amenities");
  await has("Parking");
  await navigate("/tenant?view=profile");
  await has("Pause");
  await has("Notification preferences");
  await navigate("/conversations?conversation_id=81");
  await has("Would Saturday morning suit you for a viewing?");
  await has("Morgan");
  await widths("tenant messages");
  await viewport(390,844,true);
  await screenshot("mobile-tenant-messages");
  await click("a","Back to inbox");
  await click("a","Communication settings");
  await has("WhatsApp relay settings");
  await evaluate("sessionStorage.setItem('room-rental-access-token','fixture-landlord')");
  await navigate("/");
  await has("Willow Garden Room");
  assert.ok(!(await evaluate("document.body.innerText")).includes("Room added to Saved."));
  assert.equal(await evaluate("document.querySelectorAll('.room-card-save').length"),0);
  assert.deepEqual(fixtureErrors.map(String), []);
  assert.deepEqual(exceptions, []);
  console.log(JSON.stringify({initialRequests, widths:[320,390,430,768,1440],
    searchContrast,
    trustRequests:calls.filter(([,path])=>path.endsWith("/trust")).length,
    detailsBeforeMapClick:detailReads},null,2));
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

