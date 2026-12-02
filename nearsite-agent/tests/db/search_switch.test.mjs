// Runs the map's search-switch migration (supabase/migrations/20261202_claim_search_switch.sql) on an in-memory
// Postgres (PGlite) with stubs of the tables it reads through map_claim_refs. Nothing touches the real database.
// It lives with the agent's database tests because the agent reads this table: the last tests run the agent's
// own read query and the map's rollback check (tests/sql/search-switch-rollback.sql) against it.
// Run: PGLITE_DIR=<dir with @electric-sql/pglite> node --test tests/db/search_switch.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(process.env.PGLITE_DIR + "/");
const { PGlite } = await import(require.resolve("@electric-sql/pglite"));

const repo = (p) => readFileSync(new URL("../../../" + p, import.meta.url), "utf8");
const MIGRATION = repo("supabase/migrations/20261202_claim_search_switch.sql");
const ROLLBACK_CHECK = repo("tests/sql/search-switch-rollback.sql");
// The real claim lookup, taken from the map's migration so the switch is tested against the join it will use.
const CLAIM_REFS = /create or replace function public\.map_claim_refs[\s\S]*?\n\$\$;/.exec(repo("supabase/migrations/20261126_map_agent.sql"))[0];
// The query the agent's reader runs (psycopg style), taken from its source so the two cannot drift apart.
const READ_SQL = /^READ_SQL = "(.+)"$/m.exec(repo("nearsite-agent/lib/nearsite_core/search_switch.py"))[1].replace("%s", "$1");

const KEY = "test-map-key";
const STUB = `
  create role anon; create role authenticated; create role service_role;
  create table public.sync_config (key text primary key, value text);
  insert into public.sync_config values ('MAP_EDIT_KEY', '${KEY}');
  create function public.listing_edit_key_ok(p_secret text) returns boolean language sql stable security definer set search_path to 'public' as $$
    select coalesce(p_secret is not null and p_secret <> '' and p_secret = (select value from public.sync_config where key = 'MAP_EDIT_KEY'), false) $$;
  create table public.nearsite_claims (nearsite_claim_id text primary key, monday_item_id text unique, old_monday_item_id text,
    handoff_state text, handoff_detail jsonb);
  create table public.search_claims (claim_source text not null, claim_ref text not null, board_id text);
  -- Fictional claims. 90003 has a current and an earlier Monday item; 90004 was handed off to the Claim Process
  -- Board item 7004, which the search system has also saved; 7001 is a Claim Process Board claim.
  insert into public.nearsite_claims values ('90003', '5003', '5103', null, null), ('90004', '5004', null, 'done', '{"item_id": "7004"}');
  insert into public.search_claims values ('monday', '7001', '9030696652'), ('monday', '7004', '9030696652');
  ${CLAIM_REFS}`;
const COMMS = `create table public.agent_comms (id bigint generated always as identity primary key, claim_id text not null, at timestamptz not null default now(),
  home_key text, channel text not null, direction text, actor text not null, summary text not null, body text);`;

async function fresh(extra = "") {
  const db = new PGlite();
  await db.exec(STUB + extra);
  await db.exec(MIGRATION);
  return db;
}
const one = async (db, sql, params = []) => (await db.query(sql, params)).rows[0];
const get = async (db, keys, secret = KEY) => (await one(db, `select public.map_search_switch_get($1, $2::text[]) j`, [secret, keys])).j;
const set = async (db, keys, on, by, secret = KEY) => (await one(db, `select public.map_search_switch_set($1, $2::text[], $3, $4) j`, [secret, keys, on, by])).j;
const rows = async (db) => (await db.query(`select claim_id, is_on, turned_on_by, turned_off_by from public.claim_search_switch order by claim_id`)).rows;

test("applies cleanly, can run twice, adds only its own objects, RLS on", async () => {
  const db = await fresh();
  await set(db, ["7001"], true, "Dana");
  await db.exec(MIGRATION);
  assert.equal((await rows(db)).length, 1, "re-running keeps the rows");
  const tables = (await db.query(`select table_name from information_schema.tables where table_schema = 'public' order by 1`)).rows.map((r) => r.table_name);
  assert.deepEqual(tables, ["claim_search_switch", "nearsite_claims", "search_claims", "sync_config"]);
  assert.equal((await one(db, `select relrowsecurity from pg_class where relname = 'claim_search_switch'`)).relrowsecurity, true);
  assert.equal((await one(db, `select count(*)::int n from pg_policies where tablename = 'claim_search_switch'`)).n, 0);
  for (const fn of ["claim_search_switch_ids", "map_search_switch_get", "map_search_switch_set"]) {
    const f = await one(db, `select prosecdef, proconfig from pg_proc where proname = $1`, [fn]);
    assert.deepEqual(f.proconfig, ["search_path=public"], fn + " has a fixed search_path");
    assert.equal(f.prosecdef, fn !== "claim_search_switch_ids", fn);
  }
});

test("a wrong or missing secret reads nothing and changes nothing", async () => {
  const db = await fresh();
  for (const secret of ["nope", "", null]) {
    assert.deepEqual(await get(db, ["7001"], secret), { ok: false, error: "forbidden" });
    assert.deepEqual(await set(db, ["7001"], true, "Dana", secret), { ok: false, error: "forbidden" });
  }
  assert.equal((await rows(db)).length, 0);
});

test("no row means off; one answer per claim asked for; limits and bad keys are refused", async () => {
  const db = await fresh();
  assert.deepEqual(await get(db, []), { ok: true, claims: [] });
  assert.deepEqual(await get(db, null), { ok: true, claims: [] });
  assert.deepEqual(await get(db, ["7001", "5003", "7001"]), {
    ok: true,
    claims: [{ claim_key: "5003", on: false, by: null, at: null }, { claim_key: "7001", on: false, by: null, at: null }],
  });
  const many = (n) => Array.from({ length: n }, (_, i) => String(8_000_000 + i));
  assert.equal((await get(db, many(200))).claims.length, 200);
  assert.deepEqual(await get(db, many(201)), { ok: false, error: "too_many" });
  for (const bad of ["monday:7001", "", "12 34", "1".repeat(21), null]) {
    assert.deepEqual(await get(db, ["7001", bad]), { ok: false, error: "bad_claim_key" }, String(bad));
    assert.deepEqual(await set(db, ["7001", bad], true, "Dana"), { ok: false, error: "bad_claim_key" }, String(bad));
  }
  assert.equal((await set(db, many(50), true, "Dana")).changed, 50);
  assert.deepEqual(await set(db, many(51), false, "Dana"), { ok: false, error: "too_many" });
  assert.deepEqual(await set(db, [], true, "Dana"), { ok: false, error: "bad_request" });
  assert.deepEqual(await set(db, ["7001"], null, "Dana"), { ok: false, error: "bad_request" });
  assert.equal((await rows(db)).length, 50, "the refused calls wrote nothing");
});

test("turning on needs a name, records who and when, and the first name stays", async () => {
  const db = await fresh();
  for (const by of [null, "", "   \n "]) assert.deepEqual(await set(db, ["7001"], true, by), { ok: false, error: "name_required" });
  assert.deepEqual(await set(db, ["7001"], true, "x".repeat(81)), { ok: false, error: "name_too_long" });
  assert.equal((await rows(db)).length, 0);

  const on = await set(db, ["7001"], true, "  Dana   Whitfield ");
  assert.equal(on.ok, true);
  assert.equal(on.changed, 1);
  assert.equal(on.logged, 0, "no comms log table here");
  assert.equal(on.claims.length, 1);
  assert.deepEqual({ ...on.claims[0], at: null }, { claim_key: "7001", on: true, by: "Dana Whitfield", at: null });
  assert.ok(Math.abs(Date.parse(on.claims[0].at) - Date.now()) < 60_000, "at is now");

  const again = await set(db, ["7001"], true, "Theo");
  assert.equal(again.changed, 0);
  assert.equal(again.claims[0].by, "Dana Whitfield");
  assert.equal(again.claims[0].at, on.claims[0].at);
  assert.deepEqual((await get(db, ["7001"])).claims, on.claims);
  assert.equal((await set(db, ["7001"], true, "x".repeat(80))).ok, true, "80 characters is allowed");
});

test("turning off records who and when; a claim that was never on gets no row", async () => {
  const db = await fresh();
  assert.equal((await set(db, ["7001"], false, "Theo")).changed, 0);
  assert.equal((await rows(db)).length, 0);
  await set(db, ["7001"], true, "Dana");
  const off = await set(db, ["7001"], false, "Theo");
  assert.equal(off.changed, 1);
  assert.deepEqual({ ...off.claims[0], at: null }, { claim_key: "7001", on: false, by: "Theo", at: null });
  assert.ok(off.claims[0].at);
  assert.deepEqual(await rows(db), [{ claim_id: "monday:7001", is_on: false, turned_on_by: "Dana", turned_off_by: "Theo" }]);
  // Off needs no name; on again by someone else replaces who turned it on.
  await set(db, ["7001"], true, "Mara");
  const quiet = await set(db, ["7001"], false, null);
  assert.equal(quiet.changed, 1);
  assert.equal(quiet.claims[0].by, null);
  assert.deepEqual(await rows(db), [{ claim_id: "monday:7001", is_on: false, turned_on_by: "Mara", turned_off_by: null }]);
});

test("rows are kept under the agent's claim id, so every Monday item of a claim shows one switch", async () => {
  const db = await fresh();
  // A Nearsite claim: stored as nearsite:<request>, read back through its current and its earlier Monday item.
  await set(db, ["5003"], true, "Dana");
  assert.deepEqual((await rows(db)).map((r) => r.claim_id), ["nearsite:90003"]);
  assert.deepEqual((await get(db, ["5003", "5103"])).claims.map((c) => [c.claim_key, c.on, c.by]), [["5003", true, "Dana"], ["5103", true, "Dana"]]);
  await set(db, ["5103"], false, "Theo");
  assert.equal((await get(db, ["5003"])).claims[0].on, false);

  // A claim nobody has saved yet is kept as monday:<item>, the id it gets once the search system saves it.
  await set(db, ["6001"], true, "Dana");
  assert.ok((await rows(db)).some((r) => r.claim_id === "monday:6001" && r.is_on));
  await db.exec(`insert into public.search_claims values ('monday', '6001', '9030696652')`);
  assert.equal((await get(db, ["6001"])).claims[0].on, true);

  // A handed-off claim has two ids (nearsite:90004 and monday:7004): a change sets both, and it reads as on
  // while either is on, so the map never says "off" for a claim the agent may still be working.
  const both = await set(db, ["7004"], true, "Dana");
  assert.equal(both.changed, 2);
  assert.equal(both.claims.length, 1);
  assert.deepEqual((await rows(db)).filter((r) => r.is_on).map((r) => r.claim_id).sort(), ["monday:6001", "monday:7004", "nearsite:90004"]);
  await set(db, ["5004"], false, "Theo");           // the Nearsite item only reaches nearsite:90004
  assert.equal((await get(db, ["5004"])).claims[0].on, false);
  assert.deepEqual((await get(db, ["7004"])).claims.map((c) => [c.on, c.by]), [[true, "Dana"]]);
  assert.equal((await set(db, ["7004"], false, "Theo")).changed, 1);
  assert.equal((await rows(db)).filter((r) => r.is_on).length, 1);
});

test("several claims in one call", async () => {
  const db = await fresh();
  await set(db, ["7001"], true, "Dana");
  const out = await set(db, ["7001", "5003", "6002", "6002"], true, "Theo");
  assert.equal(out.changed, 2);
  assert.deepEqual(out.claims.map((c) => [c.claim_key, c.on, c.by]), [["5003", true, "Theo"], ["6002", true, "Theo"], ["7001", true, "Dana"]]);
});

test("comms log: one system line per changed claim when the table is there", async () => {
  const db = await fresh(COMMS);
  const out = await set(db, ["5003", "7001"], true, "Dana");
  assert.equal(out.logged, 2);
  await set(db, ["5003", "7001"], true, "Theo");      // already on: nothing new
  await set(db, ["5003"], false, "Theo");
  await set(db, ["7001"], false, null);
  const lines = (await db.query(`select claim_id, channel, direction, actor, summary, home_key, body from public.agent_comms order by id`)).rows;
  const told = lines.map((l) => [l.claim_id, l.channel, l.direction, l.actor, l.summary]);
  // The two lines of the first call have no set order between them.
  assert.deepEqual([...told.slice(0, 2).sort(), ...told.slice(2)], [
    ["monday:7001", "system", "none", "Dana", "Dana turned the search on"],
    ["nearsite:90003", "system", "none", "Dana", "Dana turned the search on"],
    ["nearsite:90003", "system", "none", "Theo", "Theo turned the search off"],
    ["monday:7001", "system", "none", "map", "Someone turned the search off"],
  ]);
  assert.ok(lines.every((l) => l.home_key === null && l.body === null));
});

test("comms log: the switch still works when the log will not take the line", async () => {
  for (const comms of [
    `create table public.agent_comms (claim_id text not null, channel text not null check (channel in ('quo_text')), direction text, actor text, summary text);`,
    `create table public.agent_comms (claim_id text not null, note text);`,
  ]) {
    const db = await fresh(comms);
    const out = await set(db, ["7001"], true, "Dana");
    assert.deepEqual([out.ok, out.changed, out.logged, out.claims[0].on], [true, 1, 0, true]);
    assert.equal((await one(db, `select count(*)::int n from public.agent_comms`)).n, 0);
  }
});

test("API roles reach the switch only through the two functions, with the secret", async () => {
  const db = await fresh();
  await set(db, ["7001"], true, "Dana");
  for (const role of ["anon", "authenticated"]) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query(`select * from public.claim_search_switch`), /permission denied/, role);
    await assert.rejects(db.query(`insert into public.claim_search_switch (claim_id, is_on) values ('monday:1', true)`), /permission denied/, role);
    await assert.rejects(db.query(`select * from public.claim_search_switch_ids($1, array['7001'])`, [KEY]), /permission denied/, role);
    assert.deepEqual(await get(db, ["7001"], null), { ok: false, error: "forbidden" });
    assert.equal((await get(db, ["7001"])).claims[0].on, true);
    assert.equal((await set(db, ["7001"], true, "Again")).changed, 0);
    await db.exec(`reset role`);
  }
});

test("the agent's own read query finds a claim by the agent's id", async () => {
  const db = await fresh();
  await set(db, ["5003", "7001"], true, "Dana");
  await set(db, ["7001"], false, "Theo");
  const found = (await db.query(READ_SQL, [["nearsite:90003", "monday:7001", "nearsite:1"]])).rows;
  assert.deepEqual(found.map((r) => [r.claim_id, r.is_on, r.turned_on_by]).sort(), [["monday:7001", false, "Dana"], ["nearsite:90003", true, "Dana"]]);
  assert.ok(found.every((r) => r.updated_at instanceof Date));
});

test("the map's rollback check says what its header expects, and leaves nothing", async () => {
  const db = await fresh();
  await db.exec("begin");
  let message = "";
  try {
    await db.exec(ROLLBACK_CHECK);
  } catch (e) {
    message = String(e.message);
  }
  await db.exec("rollback");
  assert.match(message, /^ROLLBACK-TEST /);
  for (const part of [
    "key_present=true", "get_wrong=forbidden", "set_wrong=forbidden",
    'get_empty=[{"at": null, "by": null, "on": false, "claim_key": "999999999999"}]',
    "on_no_name=name_required", "long_name=name_too_long", "too_many=too_many", "get_too_many=too_many", "bad_key=bad_claim_key",
    "rows_after_refusals=0",
    "on=true by=Test Person has_at=true changed=1 logged=0 rows=1 key=monday:999999999999",
    "on_again by=Test Person changed=0", "off=false by=Closer has_at=true changed=1", "off_again changed=0 rows=1",
    "never_on_off changed=0 rows=1", "ns key=true same_switch=true",
    "anon_read=denied", "anon_ids=denied", "anon_get_no_secret=forbidden", "anon_set_no_secret=forbidden", "anon_get_with_secret=true",
  ]) assert.ok(message.includes(part + ";"), `${part}\n  in: ${message}`);
  assert.equal((await rows(db)).length, 0);
});
