// End-to-end check of the search-switch routes against a mock that plays Supabase (PostgREST RPC). Hermetic:
// nothing reaches the live database.
//
//   1. node tests/api/search-switch-route.mjs serve                          (mock on 127.0.0.1:3097)
//   2. ENV="SUPABASE_URL=http://127.0.0.1:3097 SUPABASE_KEY=test NEXT_DIST_DIR=.next-api"
//      env $ENV MAP_EDIT_SECRET=test-secret MAP_FEATURES=cockpit npx next dev -p 3032 → node tests/api/search-switch-route.mjs
//      ... MAP_EDIT_SECRET=test-secret MAP_FEATURES=all        → MODE=off   ("all" leaves the cockpit off)
//      ... MAP_EDIT_SECRET=test-secret (no MAP_FEATURES)       → MODE=off
//      ... MAP_FEATURES=cockpit (no MAP_EDIT_SECRET)           → MODE=off
//      ... MAP_EDIT_SECRET=wrong-secret MAP_FEATURES=cockpit   → MODE=forbidden
//   BASE=http://localhost:3032 by default.
import http from "node:http";

const PORT = 3097;
const MOCK = `http://127.0.0.1:${PORT}`;
const BASE = process.env.BASE ?? "http://localhost:3032";
const MODE = process.env.MODE ?? "on";
const SECRET = "test-secret"; // the mock's sync_config MAP_EDIT_KEY

const DB_ERRORS = "500500"; // the function call itself fails
const JUNK = "400400"; // the function answers something this code does not understand
const NO_ROW = "777001"; // the answer leaves this claim out
const STRING_ON = "777002"; // the answer says on: "true" (text, not a boolean)

if (process.argv[2] === "serve") {
  let seen, rows;
  const reset = () => {
    seen = [];
    rows = new Map();
  };
  reset();
  const row = (id) => ({ claim_key: id, ...(rows.get(id) ?? { on: false, by: null, at: null }) });
  http
    .createServer(async (req, res) => {
      const url = new URL(req.url, MOCK);
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const body = raw ? JSON.parse(raw) : null;
      const send = (code, payload) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(payload));
      };
      if (url.pathname === "/__seen") return send(200, { seen, rows: Object.fromEntries(rows) });
      if (url.pathname === "/__reset") {
        reset();
        return send(200, { ok: true });
      }
      const fn = /^\/rest\/v1\/rpc\/(map_search_switch_get|map_search_switch_set)$/.exec(url.pathname)?.[1];
      if (!fn) return send(404, { message: "no such function" });
      seen.push({ fn, args: body, apikey: req.headers.apikey ?? null });
      if (body.p_secret !== SECRET) return send(200, { ok: false, error: "forbidden" });
      const keys = body.p_claim_keys;
      if (keys.includes(DB_ERRORS)) return send(500, { message: "boom" });
      if (keys.includes(JUNK)) return send(200, { ok: true, claims: "none" });
      let changed = 0;
      if (fn === "map_search_switch_set") {
        if (body.p_on && !body.p_by) return send(200, { ok: false, error: "name_required" });
        for (const k of keys) {
          if ((rows.get(k)?.on ?? false) === body.p_on) continue;
          rows.set(k, { on: body.p_on, by: body.p_by, at: new Date().toISOString() });
          changed += 1;
        }
      }
      const claims = [...new Set(keys)].filter((k) => k !== NO_ROW).map((k) => (k === STRING_ON ? { ...row(k), on: "true" } : row(k)));
      return send(200, { ok: true, claims, ...(fn === "map_search_switch_set" && { changed, logged: 0 }) });
    })
    .listen(PORT, "127.0.0.1", () => console.log(`mock PostgREST on ${MOCK}`));
} else {
  const failures = [];
  const check = (name, ok, extra = "") => {
    console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  " + extra : ""}`);
    if (!ok) failures.push(name);
  };
  let ipSeq = 0;
  /** Each call comes from its own address unless one is given, so the rate limit only counts where it is tested. */
  const call = async (method, path, body, ip = `203.0.113.${(ipSeq = (ipSeq % 250) + 1)}`) => {
    const res = await fetch(BASE + path, {
      method,
      headers: { "x-forwarded-for": ip, ...(body !== undefined && { "content-type": "application/json" }) },
      body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
    });
    return { status: res.status, cache: res.headers.get("cache-control"), json: await res.json().catch(() => null) };
  };
  const seen = async () => (await (await fetch(`${MOCK}/__seen`)).json()).seen;
  const reset = () => fetch(`${MOCK}/__reset`);
  const one = (id) => `/api/claim/${id}/search-switch`;
  const LIST = "/api/claims/search-switch";
  const OFF = { enabled: false, on: false, by: null, at: null };
  const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  await reset();

  if (MODE === "off") {
    // The feature is off (not named, or no server secret): every route says so and the database is never asked.
    const answers = [
      await call("GET", one("9900000001")),
      await call("POST", one("9900000001"), { on: true, by: "Dana" }),
      await call("POST", one("9900000001"), { on: false }),
    ];
    check("off: GET and POST for one claim answer { enabled: false, on: false }", answers.every((a) => a.status === 200 && eq(a.json, OFF)), JSON.stringify(answers.map((a) => a.json)));
    const lists = [await call("GET", `${LIST}?ids=9900000001,9900000002`), await call("POST", LIST, { ids: ["9900000001"], on: true, by: "Dana" })];
    check("off: GET and POST for a list answer { enabled: false, claims: {} }", lists.every((a) => a.status === 200 && eq(a.json, { enabled: false, claims: {} })), JSON.stringify(lists.map((a) => a.json)));
    check("off: a bad claim id is still a 400", (await call("GET", one("abc"))).status === 400 && (await call("POST", one("12x"), { on: true, by: "Dana" })).status === 400);
    check("off: the database was never called, so nothing changed", (await seen()).length === 0, JSON.stringify(await seen()));
  } else if (MODE === "forbidden") {
    // The server's secret is not the database's: nothing is read or changed, and the answer is a plain 502.
    const g = await call("GET", one("9900000001"));
    const p = await call("POST", one("9900000001"), { on: true, by: "Dana" });
    const l = await call("POST", LIST, { ids: ["9900000001"], on: true, by: "Dana" });
    check("forbidden: 502 db_error everywhere, never 'on'", [g, p, l].every((a) => a.status === 502 && a.json.code === "db_error" && !("on" in a.json)), JSON.stringify([g, p, l].map((a) => a.json)));
  } else {
    // ---- one claim: read ----
    const fresh = await call("GET", one("9900000001"));
    check("GET: a claim nobody touched is off, enabled, never cached", fresh.status === 200 && eq(fresh.json, { enabled: true, on: false, by: null, at: null }) && fresh.cache === "no-store", JSON.stringify(fresh));
    let s = await seen();
    check("GET: asks map_search_switch_get with the server secret and this one claim", s.length === 1 && s[0].fn === "map_search_switch_get" && eq(s[0].args, { p_secret: SECRET, p_claim_keys: ["9900000001"] }), JSON.stringify(s));
    for (const bad of ["abc", "12x", "monday:1", "1".repeat(21), "1%202"]) {
      check(`GET: claim id ${bad} is a 400`, (await call("GET", one(bad))).status === 400);
    }

    // ---- one claim: change ----
    await reset();
    const refusals = [
      ["no name", { on: true }, 400, "name_required"],
      ["blank name", { on: true, by: "   " }, 400, "name_required"],
      ["on as text", { on: "true", by: "Dana" }, 400, "bad_request"],
      ["on missing", { by: "Dana" }, 400, "bad_request"],
      ["name too long", { on: true, by: "x".repeat(81) }, 400, "bad_request"],
      ["name not text", { on: true, by: { name: "Dana" } }, 400, "bad_request"],
      ["an array", [{ on: true, by: "Dana" }], 400, "bad_request"],
      ["not JSON", "on=true", 400, "bad_request"],
      ["too long", JSON.stringify({ on: true, by: "Dana", pad: "x".repeat(3000) }), 413, "too_large"],
    ];
    for (const [name, body, status, code] of refusals) {
      const r = await call("POST", one("9900000001"), body);
      check(`POST refused: ${name} → ${status} ${code}`, r.status === status && r.json?.code === code, JSON.stringify(r));
    }
    check("POST refused: a bad claim id is a 400", (await call("POST", one("abc"), { on: true, by: "Dana" })).status === 400);
    check("none of the refused requests reached the database", (await seen()).length === 0, JSON.stringify(await seen()));

    const on = await call("POST", one("9900000001"), { on: true, by: "  Dana\u0000   Whitfield‮ " });
    check("POST on: answers the new state, never cached", on.status === 200 && on.json.enabled === true && on.json.on === true && on.json.by === "Dana Whitfield"
      && !Number.isNaN(Date.parse(on.json.at)) && on.cache === "no-store", JSON.stringify(on));
    s = await seen();
    check("POST on: asks map_search_switch_set once, with the cleaned name", s.length === 1 && s[0].fn === "map_search_switch_set"
      && eq(s[0].args, { p_secret: SECRET, p_claim_keys: ["9900000001"], p_on: true, p_by: "Dana Whitfield" }), JSON.stringify(s));
    check("GET after: on, with who and when", eq((await call("GET", one("9900000001"))).json, on.json));
    const again = await call("POST", one("9900000001"), { on: true, by: "Theo" });
    check("POST on again: the first name and time stay", eq(again.json, on.json), JSON.stringify(again.json));
    await reset();
    const off = await call("POST", one("9900000001"), { on: false });
    s = await seen();
    check("POST off: needs no name (sent as null)", off.status === 200 && off.json.on === false && eq(s[0].args, { p_secret: SECRET, p_claim_keys: ["9900000001"], p_on: false, p_by: null }), JSON.stringify(s));

    // ---- when the database misbehaves, the answer is never "on" ----
    for (const [name, id] of [["the call fails", DB_ERRORS], ["an answer that cannot be read", JUNK], ["an answer without this claim", NO_ROW], ["on as text, not a boolean", STRING_ON]]) {
      const g = await call("GET", one(id));
      const p = await call("POST", one(id), { on: true, by: "Dana" });
      check(`database trouble (${name}): 502, never 'on'`, g.status === 502 && p.status === 502 && g.json.code === "db_error" && !("on" in g.json) && !("on" in p.json), JSON.stringify([g.json, p.json]));
    }

    // ---- a list of claims ----
    await reset();
    await call("POST", one("9900000002"), { on: true, by: "Dana" });
    const list = await call("GET", `${LIST}?ids=9900000001,%209900000002,9900000001,,9900000003`);
    check("list GET: one entry per claim, off unless turned on, never cached", list.status === 200 && list.json.enabled === true && list.cache === "no-store"
      && eq(Object.keys(list.json.claims), ["9900000001", "9900000002", "9900000003"]) && list.json.claims["9900000002"].on === true
      && list.json.claims["9900000002"].by === "Dana" && eq(list.json.claims["9900000001"], { on: false, by: null, at: null }), JSON.stringify(list.json));
    s = await seen();
    check("list GET: one database call with the ids, repeats dropped", eq(s.at(-1).args, { p_secret: SECRET, p_claim_keys: ["9900000001", "9900000002", "9900000003"] }), JSON.stringify(s.at(-1)));
    await reset();
    check("list GET: no ids is an empty answer and no database call", eq((await call("GET", LIST)).json, { enabled: true, claims: {} }) && (await seen()).length === 0);
    const ids = (n) => Array.from({ length: n }, (_, i) => String(9_900_100_000 + i));
    check("list GET: 200 claims is fine", Object.keys((await call("GET", `${LIST}?ids=${ids(200).join(",")}`)).json.claims).length === 200);
    const tooMany = await call("GET", `${LIST}?ids=${ids(201).join(",")}`);
    check("list GET: 201 claims is refused, not cut", tooMany.status === 413 && tooMany.json.code === "too_many", JSON.stringify(tooMany.json));
    check("list GET: a bad id is a 400", (await call("GET", `${LIST}?ids=9900000001,abc`)).status === 400);

    await reset();
    const bulk = await call("POST", LIST, { ids: ["9900000011", "9900000012", "9900000011"], on: true, by: "Dana Whitfield" });
    check("list POST: turns every claim on and answers them all", bulk.status === 200 && bulk.json.enabled === true && eq(Object.keys(bulk.json.claims), ["9900000011", "9900000012"])
      && Object.values(bulk.json.claims).every((c) => c.on === true && c.by === "Dana Whitfield"), JSON.stringify(bulk.json));
    s = await seen();
    check("list POST: one database call for all of them", s.length === 1 && eq(s[0].args, { p_secret: SECRET, p_claim_keys: ["9900000011", "9900000012"], p_on: true, p_by: "Dana Whitfield" }), JSON.stringify(s));
    await reset();
    const bulkRefusals = [
      ["no name", { ids: ["9900000011"], on: true }, 400, "name_required"],
      ["no ids", { on: true, by: "Dana" }, 400, "bad_request"],
      ["empty ids", { ids: [], on: true, by: "Dana" }, 400, "bad_request"],
      ["ids as text", { ids: "9900000011", on: true, by: "Dana" }, 400, "bad_request"],
      ["a bad id", { ids: ["9900000011", "abc"], on: true, by: "Dana" }, 400, "bad_request"],
      ["a number id", { ids: [9900000011], on: true, by: "Dana" }, 400, "bad_request"],
      ["51 claims", { ids: ids(51), on: true, by: "Dana" }, 413, "too_many"],
      ["on as text", { ids: ["9900000011"], on: "yes", by: "Dana" }, 400, "bad_request"],
    ];
    for (const [name, body, status, code] of bulkRefusals) {
      const r = await call("POST", LIST, body);
      check(`list POST: ${name} → ${status}${code ? " " + code : ""}`, r.status === status && r.json?.code === code, JSON.stringify(r.json));
    }
    check("list POST: 50 claims is fine", (await call("POST", LIST, { ids: ids(50), on: true, by: "Dana" })).status === 200);

    // ---- rate limits, per client address ----
    await reset();
    const single = [];
    for (let i = 0; i < 31; i++) single.push((await call("POST", one("9900000020"), { on: i % 2 === 0, by: "Dana" }, "198.51.100.7")).status);
    check("rate limit: 30 changes in 10 minutes from one address, then 429", single.slice(0, 30).every((x) => x === 200) && single[30] === 429, JSON.stringify(single));
    check("rate limit: the refused change did not reach the database", (await seen()).length === 30);
    check("rate limit: another address is not held up", (await call("POST", one("9900000020"), { on: true, by: "Dana" }, "198.51.100.8")).status === 200);
    check("rate limit: reading is not limited", (await call("GET", one("9900000020"), undefined, "198.51.100.7")).status === 200);
    const many = [];
    for (let i = 0; i < 11; i++) many.push((await call("POST", LIST, { ids: ["9900000021"], on: true, by: "Dana" }, "198.51.100.9")).status);
    check("rate limit: 10 bulk changes in 10 minutes from one address, then 429", many.slice(0, 10).every((x) => x === 200) && many[10] === 429, JSON.stringify(many));
  }

  console.log(failures.length ? `\n${failures.length} FAILED:\n - ${failures.join("\n - ")}` : "\nALL PASSED");
  process.exit(failures.length ? 1 : 0);
}
