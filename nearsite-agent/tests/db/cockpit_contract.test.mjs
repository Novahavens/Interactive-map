// The contract between the agent and the map's cockpit, tested end to end so the two cannot drift apart.
//
// The agent's own code (tests/db/cockpit_fixture.py, run here with python3) walks one made-up claim through every
// store and prints the row each store writes to agent_state, the claim's comms log and who works it. Those rows
// go into an in-memory Postgres (PGlite) that has the agent's migrations 001 to 003 and the map's two migrations
// (supabase/migrations/20261127_agent_graph.sql and 20261201_map_agent_cockpit.sql). Then the map's own functions
// are asked what they see. Nothing here is a hand-typed copy of what the agent writes.
//
// The last tests go the other way: a Send all recorded through the map's map_agent_event is handed back to the
// agent's code, in every store.
//
// Nothing touches a real database or the network. Without PGlite or python3 every test is skipped, with the reason.
// Run: PGLITE_DIR=<dir with @electric-sql/pglite> node --test tests/db/cockpit_contract.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const PYTHON = process.env.PYTHON || "python3";
const FIXTURE = fileURLToPath(new URL("./cockpit_fixture.py", import.meta.url));
const repo = (p) => readFileSync(new URL("../../../" + p, import.meta.url), "utf8");

// ---------------------------------------------------------------- what this test needs, and why it may be skipped
let PGlite = null;
let skip = false;
try {
  const require = createRequire(process.env.PGLITE_DIR + "/");
  ({ PGlite } = await import(require.resolve("@electric-sql/pglite")));
} catch {
  skip = "PGlite is not installed here (set PGLITE_DIR to a folder that has @electric-sql/pglite)";
}
if (!skip && spawnSync(PYTHON, ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"]).status !== 0) {
  skip = `${PYTHON} (3.10 or newer) is not installed here`;
}
// On CI nothing may be skipped: there a missing piece is a failure, or the contract would go unchecked unseen.
const MUST_RUN = process.env.CI === "true";
if (skip && MUST_RUN) throw new Error("the cockpit contract test cannot run: " + skip);

/** Runs the agent's fixture and returns what it printed. With inbox rows, they are applied in every store. */
function agent(inbox = null) {
  const dir = mkdtempSync(join(tmpdir(), "cockpit-contract-"));
  try {
    const args = [FIXTURE];
    if (inbox) {
      writeFileSync(join(dir, "inbox.json"), JSON.stringify(inbox));
      args.push(join(dir, "inbox.json"));
    }
    const run = spawnSync(PYTHON, args, { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
    assert.equal(run.status, 0, "the agent's fixture failed:\n" + run.stderr);
    return JSON.parse(run.stdout);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// ---------------------------------------------------------------- the database the map's functions run on
const M001 = repo("nearsite-agent/migrations/001_agent_approvals_and_outreach_channels.sql");
const M002 = repo("nearsite-agent/migrations/002_harness_state.sql");
const M003 = repo("nearsite-agent/migrations/003_comms_and_assignments.sql");
const GRAPH = repo("supabase/migrations/20261127_agent_graph.sql");
const COCKPIT = repo("supabase/migrations/20261201_map_agent_cockpit.sql");
// The real claim lookup, taken from the map's migration, on stand-ins for the two tables it reads.
const CLAIM_REFS = /create or replace function public\.map_claim_refs[\s\S]*?\n\$\$;/.exec(repo("supabase/migrations/20261126_map_agent.sql"))[0];

// The agent's own statements (psycopg style), read from its source.
const numbered = (sql) => { let n = 0; return sql.replace(/%s/g, () => "$" + ++n); };
const COMMS_PY = repo("nearsite-agent/lib/nearsite_core/comms.py");
const INSERT_SQL = numbered(/^INSERT_SQL = "(.+)"$/m.exec(COMMS_PY)[1]);
const ASSIGN_SQL = numbered(/^ASSIGN_SQL = "(.+)"$/m.exec(COMMS_PY)[1]);
const tuple = (name) => [...new RegExp("^" + name + " = \\((.+)\\)$", "m").exec(COMMS_PY)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const COLUMNS = tuple("COLUMNS"), ASSIGNMENT_COLUMNS = tuple("ASSIGNMENT_COLUMNS");
// The statement the runtime writes a claim's row with (router.pg_projector).
const STATE_SQL = numbered(/def pg_projector[\s\S]*?cur\.execute\("""([\s\S]*?)"""/.exec(repo("nearsite-agent/lib/nearsite_core/router.py"))[1]);

const SECRET = "test-map-key";
const ITEM = "5003";                 // the Monday item the map knows the claim by
const CLAIM = "nearsite:90003";      // the agent's id for it
const SETUP = `
  create role anon; create role authenticated; create role service_role;
  alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
  create table public.sync_config (key text primary key, value text);
  insert into public.sync_config values ('MAP_EDIT_KEY', '${SECRET}');
  create function public.listing_edit_key_ok(p_secret text) returns boolean language sql stable security definer set search_path to 'public' as $$
    select coalesce(p_secret is not null and p_secret <> '' and p_secret = (select value from public.sync_config where key = 'MAP_EDIT_KEY'), false) $$;
  create table public.nearsite_claims (nearsite_claim_id text primary key, monday_item_id text unique, old_monday_item_id text,
    handoff_state text, handoff_detail jsonb);
  create table public.search_claims (claim_source text not null, claim_ref text not null, board_id text);
  insert into public.nearsite_claims values ('90003', '${ITEM}', '5103', null, null);
  ${CLAIM_REFS}
  -- What migration 001 alters: stand-ins for two tables the search system already has.
  create table public.landlord_outreach (id uuid primary key default gen_random_uuid(), channel text not null
    constraint landlord_outreach_channel_check check (channel = 'ff_message'), status text not null constraint landlord_outreach_status_check check (status = 'queued'));
  create table public.submission_approvals (id bigint primary key, state text);`;

const one = async (db, sql, params = []) => (await db.query(sql, params)).rows[0];

/** A database holding what one store wrote: the claim's row, its comms log and who works it. One per store. */
const databases = new WeakMap();
async function database(store) {
  if (!databases.has(store)) {
    const db = new PGlite();
    await db.exec(SETUP + M001 + "\n" + M002);
    await db.exec(M003);
    await db.exec(GRAPH);
    await db.exec(COCKPIT);
    const r = store.row;
    await db.query(STATE_SQL, [r.claim_id, r.stage, JSON.stringify(r.state), r.graph_version]);
    for (const c of store.comms) await db.query(INSERT_SQL, COLUMNS.map((k) => c[k] ?? null));
    if (store.assignment) await db.query(ASSIGN_SQL, ASSIGNMENT_COLUMNS.map((k) => store.assignment[k] ?? null));
    databases.set(store, db);
  }
  return databases.get(store);
}
const cockpit = async (db, item = ITEM, secret = SECRET) => (await one(db, `select public.map_agent_cockpit($1, $2) j`, [secret, item])).j;
const panel = async (db, item = ITEM) => (await one(db, `select public.map_agent_state($1, $2) j`, [SECRET, item])).j;
const sendEvent = async (db, home, type, payload, by) =>
  (await one(db, `select public.map_agent_event($1, $2, $3, $4, $5::jsonb, $6) j`, [SECRET, ITEM, home, type, JSON.stringify(payload), by])).j;
/** The open inbox rows, in the shape the agent's inbox reader hands them on. */
const inboxRows = async (db) => (await db.query(`select id::int as id, claim_id, home_key, type, payload, created_by, created_at
  from public.agent_inbox where processed_at is null order by id`)).rows.map((r) => ({ ...r, created_at: r.created_at.toISOString() }));

const byKey = (homes) => Object.fromEntries(homes.map((h) => [h.home_key, h]));
const FF_1 = "https://www.furnishedfinder.com/property/000001_1";
const told = (c) => [c.home_key, c.channel, c.direction, c.actor, c.summary, c.body].map((v) => v ?? null);
const digits = (s) => s.replace(/\D/g, "");

/** Every store the fixture ran, each as its own sub-test. A store the fixture left out is skipped by name. */
async function eachStore(t, out, check) {
  assert.deepEqual(Object.keys(out.stores).sort(), ["file", "runtime", "supabase"]);
  for (const [name, store] of Object.entries(out.stores)) {
    assert.ok(store || !MUST_RUN, `the ${name} store was not walked`);
    await t.test(name + " store", { skip: store ? false : "LangGraph is not installed here, so the runtime was not walked" }, () => check(store, name));
  }
}

const walked = skip ? null : agent();

// ---------------------------------------------------------------- what the agent writes, as the map reads it
test("the cockpit shows what each store saved: the claim, each home, the approvals, the log and the searcher", { skip }, async (t) => {
  assert.equal(walked.claim_id, CLAIM);
  await eachStore(t, walked, async (store) => {
    const db = await database(store);
    const got = await cockpit(db);
    assert.deepEqual([got.ok, got.found], [true, true]);
    assert.equal(got.claim_id, CLAIM, "the claim is kept under its one id, '<source>:<ref>'");
    assert.equal(store.row.claim_id, CLAIM);
    assert.deepEqual([got.source, got.searcher, got.stage], ["nearsite", walked.searcher, "verifying"]);
    assert.deepEqual(got.approvals, { [walked.approver]: "hold" }, "the approver's answer, under the approver's key in the config");

    // Each home: title, where it came from, its listing page, the step it is shown at, whether there is a number,
    // whether a lookup was done, the drafted message, and whether a person sent the site message.
    const homes = byKey(got.homes);
    const D = walked.draft;
    assert.ok(typeof D === "string" && D.length > 40, "the fixture gave the first message");
    const want = {
      "ours-1": ["123 Example Pine Ct, Exampleburg, TX 77991", "internal", null, "ok_to_call", true, false, null, false],
      "ff-1": ["Example cottage near the school", "furnished_finder", FF_1, "site_message", false, true, D, false],
      "ff-2": ["Example duplex", "furnished_finder", "https://www.furnishedfinder.com/property/000002_1", "accepted", true, false, D, false],
      "zl-1": ["Example bungalow", "zillow", "https://www.zillow.com/homedetails/000003_zpid/", "messaged", false, false, D, true],
      "other-1": ["Example loft", "other", "https://example.invalid/listing/4", "accepted", true, true, D, false],
    };
    assert.deepEqual(Object.keys(homes).sort(), Object.keys(want).sort(), "a home nobody picked and a declined home are left out");
    for (const [key, w] of Object.entries(want)) {
      const h = homes[key];
      assert.deepEqual([h.title, h.source, h.listing_url, h.status, h.has_phone, h.lookup_done, h.draft, h.site_message_sent], w, key);
    }
    // The number itself is not what says "has a number": the row carries only its last four digits.
    assert.equal(store.row.state.homes["ours-1"].facts.landlord_phone, "***0000");
    assert.equal(store.row.state.homes["ff-2"].facts.landlord_phone, "***0001");
    assert.equal(store.row.state.homes["other-1"].facts.landlord_phone, "***0002");
    assert.ok(!("landlord_phone" in store.row.state.homes["ff-1"].facts), "no number: no key at all");

    // The comms log: every row the store wrote, in time order, and nothing that says the agent sent a thing.
    assert.equal(got.comms.length, store.comms.length);
    assert.ok(got.comms.length >= 10);
    const times = got.comms.map((c) => Date.parse(c.at));
    assert.deepEqual(times, [...times].sort((a, b) => a - b), "oldest first");
    assert.deepEqual(got.comms.map(told).map(String).sort(), store.comms.map(told).map(String).sort());
    const lines = got.comms.map((c) => [c.home_key ?? "(claim)", c.channel, c.direction, c.actor, c.summary].join(" | "));
    for (const line of [
      `(claim) | system | none | Lee Example | Claim assigned to ${walked.searcher}`,
      "ff-1 | lookup | none | agent | Phone lookup done: no number found",
      `zl-1 | site_message | out | ${walked.searcher} | Site message sent with Send all`,
      "ours-1 | sona_call | none | agent | Verification call held: calls are switched off",
      "ours-1 | quo_text | none | agent | First message to the landlord held: texts are switched off",
      "ff-1 | site_message | none | agent | First message to the landlord held: a person sends site messages, not the agent",
      "(claim) | approval | none | Approver One | Approver One put this on hold",
    ]) assert.ok(lines.includes(line), `${line}\n  in:\n  ${lines.join("\n  ")}`);
    assert.deepEqual(got.comms.filter((c) => c.actor === "agent" && c.direction === "out"), [], "every live switch is off: the agent sent nothing");

    // The secret still comes first, and another item is another claim.
    assert.deepEqual(await cockpit(db, ITEM, "nope"), { ok: false, error: "forbidden" });
    assert.deepEqual(await cockpit(db, "9999"), { ok: true, found: false });
    assert.equal((await cockpit(db, "5103")).claim_id, CLAIM, "the claim's earlier Monday item finds the same row");
  });
});

// What the cockpit shows beside a home's name. The agent's projection writes it (harness.home_fit); the map's SQL
// passes it on; the map's own code reads it. Nothing in between may change a value.
const FIT_KEYS = ["rank", "score", "bedrooms", "bathrooms", "distance_mi", "rate_per_day", "owner_monthly", "pets", "availability"];
const HOME_KEYS = ["draft", "has_phone", "home_key", "listing_url", "lookup_done", "site_message_sent", "source", "status", "title"];

test("a home's fit comes out of the cockpit exactly as the agent wrote it, and only when it is an object", { skip }, async (t) => {
  await eachStore(t, walked, async (store) => {
    const db = await database(store);
    const wrote = store.row.state.homes;
    const homes = byKey((await cockpit(db)).homes);
    for (const [key, h] of Object.entries(homes)) {
      assert.deepEqual(h.fit, wrote[key].fit, key + ": value for value, as the agent's projection wrote it");
      assert.deepEqual(Object.keys(h).sort(), [...HOME_KEYS, "fit"].sort(), key + ": nothing else is new in the answer");
      assert.deepEqual(Object.keys(h.fit).filter((k) => !FIT_KEYS.includes(k)), [], key + ": only the nine things the cockpit shows");
    }
    // The agent's own order among the homes shown: the higher score first, a tie in the order listed, and the home
    // with something against it last, whatever its score. The home nobody picked and the declined one have no place.
    assert.deepEqual(Object.fromEntries(Object.entries(homes).map(([k, h]) => [k, [h.fit.rank, h.fit.score]])),
      { "ff-1": [1, 91.5], "ours-1": [2, 88], "ff-2": [3, 84], "zl-1": [4, 84], "other-1": [5, 95] });
    assert.ok(!("rank" in wrote["ours-2"].fit) && !("rank" in wrote["no-1"].fit));
    // Size, distance, rent, pets and availability, from what the agent holds. What it does not hold is not there.
    const f = homes["ff-1"].fit;
    assert.deepEqual([f.bedrooms, f.bathrooms, f.distance_mi, f.owner_monthly, f.pets, f.availability], [2, 1.5, 4.1, 2150, "ok", "Available now"]);
    assert.ok(typeof f.rate_per_day === "number" && f.rate_per_day > 0 && f.rate_per_day > homes["ff-2"].fit.rate_per_day, "a dearer home is quoted a higher rate");
    assert.deepEqual([homes["ours-1"].fit.bedrooms, homes["ours-1"].fit.availability], [3, "Yes, the landlord confirmed it"]);
    assert.equal(homes["ff-2"].fit.availability, "From 1 Dec 2026 to 31 Mar 2027");
    assert.equal(homes["other-1"].fit.pets, "no");
    assert.ok(!("pets" in homes["zl-1"].fit) && !("availability" in homes["zl-1"].fit), "not known: not said");

    // A row whose fit is not an object (an older row has none at all): the home still shows, with no fit.
    const without = async (change, params, why) => {
      await db.exec("begin");
      try {
        await db.query(`update public.agent_state set state = ${change} where claim_id = $1`, [CLAIM, ...params]);
        const h = byKey((await cockpit(db)).homes)["ff-1"];
        assert.deepEqual(Object.keys(h).sort(), HOME_KEYS, why);
        assert.deepEqual([h.title, h.status, h.draft], ["Example cottage near the school", "site_message", walked.draft], why);
      } finally {
        await db.exec("rollback");
      }
    };
    await without(`state #- '{homes,ff-1,fit}'`, [], "no fit at all");
    for (const bad of ['"3 bd"', "[1, 2]", "null", "7", "true"]) await without(`jsonb_set(state, '{homes,ff-1,fit}', $2::jsonb)`, [bad], "fit is " + bad);
    assert.deepEqual(byKey((await cockpit(db)).homes)["ff-1"].fit, wrote["ff-1"].fit, "the row itself was not changed");
  });
});

test("the claim's panel (map_agent_state) reads the same row: every field it had before is still there", { skip }, async (t) => {
  await eachStore(t, walked, async (store) => {
    const db = await database(store);
    const got = await panel(db);
    assert.deepEqual([got.ok, got.claim_key], [true, CLAIM]);
    assert.deepEqual(got.state, store.row.state, "the map is handed exactly what the agent wrote");
    const s = got.state;
    assert.deepEqual(Object.keys(s).sort(), ["facts", "graph_version", "held", "hold", "homes", "label", "stage", "waiting_on"]);
    assert.deepEqual([s.stage, s.hold, s.graph_version], ["verifying", null, store.row.graph_version]);
    assert.ok(typeof s.label === "string" && s.label && typeof s.waiting_on === "string" && s.waiting_on);
    assert.deepEqual(Object.keys(s.facts), ["approvals"]);
    assert.ok(Array.isArray(s.held) && s.held.length === 4 && s.held.every((id) => id.startsWith(CLAIM + ":")), "work that is held, by the claim's one id");
    assert.equal(new Set(s.held).size, s.held.length);
    for (const [key, h] of Object.entries(s.homes)) {
      assert.deepEqual(Object.keys(h).sort(), ["draft", "facts", "fit", "home", "label", "status", "waiting_on"], key);
      assert.deepEqual(Object.keys(h.home).sort(), ["address", "listing_url", "source", "title"], key);
      assert.deepEqual(Object.keys(h.facts).filter((k) => k !== "landlord_phone").sort(), ["draft_message", "lookup_done", "site_message_sent"], key);
      assert.equal(h.draft, h.facts.draft_message, key + ": one draft, in both places the map looks");
    }
    // A home at the site-message step: shown as its own step, with the message a person will send.
    const ff = s.homes["ff-1"];
    assert.deepEqual([ff.status, ff.label, ff.draft], ["site_message", "Site message ready", walked.draft]);
    assert.match(ff.waiting_on, /Send all/);
    // A home that waits for a person's tick keeps its plain step and has no draft.
    assert.deepEqual([s.homes["ours-2"].status, s.homes["ours-2"].draft, s.homes["no-1"].status], ["suggested", null, "declined"]);
  });
});

test("no landlord details reach the map: no number, no name, no email, in the row or in the cockpit's answer", { skip }, async (t) => {
  assert.equal(walked.numbers.length, 3);
  const secrets = [...walked.numbers, ...walked.numbers.map(digits), ...walked.numbers.map((n) => digits(n).slice(-10)), ...walked.landlord];
  await eachStore(t, walked, async (store) => {
    const db = await database(store);
    const answer = await cockpit(db);
    for (const [where, text] of [["the agent_state row", JSON.stringify(store.row)], ["the cockpit's homes", JSON.stringify(answer.homes)],
      ["the panel's answer", JSON.stringify(await panel(db))]]) {
      for (const s of secrets) assert.ok(!text.includes(s), `${where} holds ${s}`);
      assert.ok(!text.includes('"claim":'), `${where} holds the claim record`);
    }
    assert.equal((await one(db, `select count(*)::int n from public.agent_state where state::text ~ '555010000[0-9]'`)).n, 0);
  });
});

test("the map's own code takes the answers: nothing dropped, Send all gets the one home that needs it", { skip }, async (t) => {
  let toCockpitResponse, sendAllBatch, approvalState, fitLine, toAgentState;
  try {
    ({ toCockpitResponse, sendAllBatch, approvalState, fitLine } = await import(new URL("../../../lib/cockpit.ts", import.meta.url).href));
    ({ toAgentState } = await import(new URL("../../../lib/agent-graph.ts", import.meta.url).href));
  } catch (e) {
    return t.skip("this Node cannot load the map's TypeScript files as they are: " + String(e.message).split("\n")[0]);
  }
  await eachStore(t, walked, async (store) => {
    const db = await database(store);
    const raw = await cockpit(db);
    const res = toCockpitResponse(raw);
    assert.deepEqual([res.enabled, res.found, res.source, res.searcher, res.stage], [true, true, "nearsite", walked.searcher, "verifying"]);
    assert.equal(res.homes.length, raw.homes.length, "every home has a step the map knows");
    assert.equal(res.comms.length, raw.comms.length, "every comms row has a channel the map knows");
    assert.deepEqual(res.approvals, { [walked.approver]: "hold" }, "the config's approver key is one the map reads");
    assert.equal(approvalState(res.approvals).allApproved, false);
    assert.deepEqual(Object.fromEntries(res.homes.map((h) => [h.homeKey, h.source])),
      { "ours-1": "internal", "ff-1": "furnished_finder", "ff-2": "furnished_finder", "zl-1": "zillow", "other-1": "other" });
    // Each home's fit, read by the map's own code: the values the agent's projection wrote, unchanged, under the
    // map's names. And the homes come in the agent's order.
    const asMap = (f) => Object.fromEntries(Object.entries({ rank: f.rank, score: f.score, bedrooms: f.bedrooms, bathrooms: f.bathrooms, distanceMi: f.distance_mi,
      ratePerDay: f.rate_per_day, ownerMonthly: f.owner_monthly, pets: f.pets, availability: f.availability }).filter(([, v]) => v !== undefined));
    assert.deepEqual(res.homes.map((h) => h.homeKey), ["ff-1", "ours-1", "ff-2", "zl-1", "other-1"], "ranked 1 to 5");
    for (const h of res.homes) {
      const wrote = store.row.state.homes[h.homeKey].fit;
      assert.ok(Object.keys(wrote).length >= 6, h.homeKey + ": the agent wrote a fit");
      assert.deepEqual(h.fit, asMap(wrote), h.homeKey);
      assert.equal(Object.keys(h.fit).length, Object.keys(wrote).length, h.homeKey + ": nothing dropped on the way");
    }
    const top = res.homes[0].fit;
    assert.equal(fitLine(top), `2 bd · 1.5 ba · 4.1 mi · $${Math.round(top.ratePerDay)}/day`);
    const batch = sendAllBatch(raw.claim_id, res.homes);
    assert.deepEqual(batch.items, [{ homeId: "ff-1", url: FF_1, draft: walked.draft }]);
    assert.deepEqual(batch.skipped, []);
    const st = toAgentState(await panel(db));
    assert.deepEqual([st.enabled, st.claimKey, st.stage, st.held], [true, CLAIM, "verifying", 4]);
    assert.deepEqual(Object.keys(st.homes).sort(), Object.keys(store.row.state.homes).sort());
    assert.deepEqual([st.homes["ff-1"].status, st.homes["ff-1"].label, st.homes["ff-1"].draft], ["site_message", "Site message ready", walked.draft]);
  });
});

// ---------------------------------------------------------------- what the map writes, as the agent reads it
test("a Send all recorded in the map reaches the claim in every store, and the home then reads messaged", { skip }, async (t) => {
  // The map finds the claim through agent_state, so its inbox row carries the id the agent wrote there.
  const first = Object.values(walked.stores).find(Boolean);
  const db = await database(first);
  assert.deepEqual(await sendEvent(db, "ff-1", "person_action", { action: "site_message_sent" }, walked.searcher), { ok: true });
  assert.deepEqual(await sendEvent(db, "ff-2", "person_action", { action: "teleport" }, walked.searcher), { ok: true }, "the map's function does not read the action");
  const rows = await inboxRows(db);
  assert.deepEqual(rows.map((r) => [r.claim_id, r.home_key, r.type, r.payload, r.created_by]), [
    [CLAIM, "ff-1", "person_action", { action: "site_message_sent" }, walked.searcher],
    [CLAIM, "ff-2", "person_action", { action: "teleport" }, walked.searcher]]);

  const after = agent(rows);
  await eachStore(t, after, async (store, name) => {
    assert.deepEqual({ applied: store.inbox.applied, refused: store.inbox.refused }, { applied: 1, refused: 1 }, name);
    assert.deepEqual(Object.keys(store.inbox.errors), [String(rows[1].id)], "only the unknown action is refused");
    assert.match(store.inbox.errors[rows[1].id], /action must be drop, resume or site_message_sent/);

    const before = walked.stores[name].row.state.homes;
    const home = store.row.state.homes["ff-1"];
    assert.deepEqual([before["ff-1"].status, home.status, home.facts.site_message_sent], ["site_message", "messaged", true]);
    assert.deepEqual(store.row.state.homes["ff-2"], before["ff-2"], "the refused row changed nothing");
    const sent = store.comms.filter((c) => c.home_key === "ff-1" && c.summary === "Site message sent with Send all");
    assert.deepEqual(sent.map((c) => [c.channel, c.direction, c.actor]), [["site_message", "out", walked.searcher]], "one line, by the person who sent it");
    assert.equal(store.comms.length, walked.stores[name].comms.length + 1);

    // Back in the map: the home is past Send all, and stays there.
    const again = await database(store);
    const h = byKey((await cockpit(again)).homes)["ff-1"];
    assert.deepEqual([h.status, h.site_message_sent, h.has_phone], ["messaged", true, false]);
  });
});

test("a second Send all row for the same home is refused, and the log keeps one line", { skip }, async (t) => {
  const row = { id: 7, claim_id: CLAIM, home_key: "ff-1", type: "person_action", payload: { action: "site_message_sent" }, created_by: walked.searcher,
    created_at: "2026-11-26T18:15:00.000Z" };
  // The first message is already recorded by then, so the second row changes nothing and keeps the reason.
  const twice = agent([row, { ...row, id: 8 }]);
  await eachStore(t, twice, async (store, name) => {
    assert.deepEqual({ applied: store.inbox.applied, refused: store.inbox.refused }, { applied: 1, refused: 1 }, name);
    assert.deepEqual(Object.keys(store.inbox.errors), ["8"]);
    assert.equal(store.comms.filter((c) => c.summary === "Site message sent with Send all" && c.home_key === "ff-1").length, 1);
    assert.equal(store.row.state.homes["ff-1"].status, "messaged");
  });
});
