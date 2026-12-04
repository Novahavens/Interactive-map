// Runs migrations/003_comms_and_assignments.sql on an in-memory Postgres (PGlite): the two tables the claims
// cockpit reads (who works a claim, and the claim's comms log). Then it loads the map's cockpit function
// (supabase/migrations/20261201_map_agent_cockpit.sql) with stand-ins for the two functions it depends on and
// shows what the map gets back. Nothing touches the real database.
//
// The statements the agent writes with are taken from lib/nearsite_core/comms.py, and the line the map's search
// switch writes is run through the map's own migration, so the SQL and its writers cannot drift apart.
// Run: PGLITE_DIR=<dir with @electric-sql/pglite> node --test tests/db/comms.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(process.env.PGLITE_DIR + "/");
const { PGlite } = await import(require.resolve("@electric-sql/pglite"));

const repo = (p) => readFileSync(new URL("../../../" + p, import.meta.url), "utf8");
const M001 = repo("nearsite-agent/migrations/001_agent_approvals_and_outreach_channels.sql");
const M002 = repo("nearsite-agent/migrations/002_harness_state.sql");
const M003 = repo("nearsite-agent/migrations/003_comms_and_assignments.sql");
const COCKPIT = repo("supabase/migrations/20261201_map_agent_cockpit.sql");
const SWITCH = repo("supabase/migrations/20261202_claim_search_switch.sql");
const CLAIM_REFS = /create or replace function public\.map_claim_refs[\s\S]*?\n\$\$;/.exec(repo("supabase/migrations/20261126_map_agent.sql"))[0];

// The agent's own statements and lists (psycopg style), read from its source.
const PY = repo("nearsite-agent/lib/nearsite_core/comms.py");
const numbered = (sql) => { let n = 0; return sql.replace(/%s/g, () => "$" + ++n); };
const INSERT_SQL = numbered(/^INSERT_SQL = "(.+)"$/m.exec(PY)[1]);
const ASSIGN_SQL = numbered(/^ASSIGN_SQL = "(.+)"$/m.exec(PY)[1]);
const tuple = (name) => [...new RegExp("^" + name + " = \\((.+)\\)$", "m").exec(PY)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const CHANNELS = tuple("CHANNELS"), DIRECTIONS = tuple("DIRECTIONS"), COLUMNS = tuple("COLUMNS"), ASSIGNMENT_COLUMNS = tuple("ASSIGNMENT_COLUMNS");
const MAX_BODY = Number(/^MAX_BODY = (\d+)\b/m.exec(PY)[1]);

const KEY = "test-map-key";
// Supabase's API roles, with the default it sets up: every new table in public is open to them unless a
// migration takes that away.
const ROLES = `create role anon; create role authenticated; create role service_role;
  alter default privileges in schema public grant all on tables to anon, authenticated, service_role;`;
// Stand-ins for the two functions the cockpit depends on. Monday item 5003 is the fictional claim nearsite:90003;
// 5004 is nearsite:EX-100, a claim that came in by email.
const STAND_INS = `
  create function public.listing_edit_key_ok(p_secret text) returns boolean language sql stable as $$ select coalesce(p_secret = '${KEY}', false) $$;
  create function public.map_claim_refs(p_secret text, p_claim_item_id text) returns table(claim_source text, claim_ref text) language sql stable as $$
    select v.s, v.r from (values ('5003', 'nearsite', '90003'), ('5004', 'nearsite', 'EX-100'), ('5005', 'nearsite', '90005')) v(item, s, r)
     where public.listing_edit_key_ok(p_secret) and v.item = p_claim_item_id $$;`;
const CLAIM = "nearsite:90003";
const T0 = Date.UTC(2026, 10, 26, 18);
const at = (minutes) => new Date(T0 + minutes * 60000).toISOString();

async function fresh({ roles = true, before = M002, extra = "" } = {}) {
  const db = new PGlite();
  await db.exec((roles ? ROLES : "") + before);
  await db.exec(M003);
  if (extra) await db.exec(extra);
  return db;
}
const one = async (db, sql, params = []) => (await db.query(sql, params)).rows[0];
const count = async (db, table = "agent_comms") => (await one(db, `select count(*)::int n from public.${table}`)).n;
const row = (over = {}) => ({ key: "k1", at: at(0), claim_id: CLAIM, home_key: null, channel: "system", direction: "none", actor: "agent", summary: "A plain line",
  body: null, ...over });
const log = (db, over) => db.query(INSERT_SQL, COLUMNS.map((c) => row(over)[c]));
const assign = (db, a) => db.query(ASSIGN_SQL, ASSIGNMENT_COLUMNS.map((c) => a[c] ?? null));
const cockpit = async (db, item, secret = KEY) => (await one(db, `select public.map_agent_cockpit($1, $2) j`, [secret, item])).j;
const state = (db, id, s = {}) => db.query(`insert into public.agent_state (claim_id, stage, state, graph_version) values ($1, $2, $3, 'v')`,
  [id, s.stage ?? "outreach", JSON.stringify({ stage: "outreach", facts: {}, homes: {}, ...s })]);

test("applies on its own, after 002, after 001 and 002, and can run twice keeping its rows", async () => {
  const outreach = `create table public.landlord_outreach (id uuid primary key default gen_random_uuid(), channel text not null
      constraint landlord_outreach_channel_check check (channel = 'ff_message'), status text not null constraint landlord_outreach_status_check check (status = 'queued'));
    create table public.submission_approvals (id bigint primary key, state text);`;
  for (const [name, before] of [["on its own", ""], ["after 002", M002], ["after 001 and 002", outreach + M001 + "\n" + M002]]) {
    const db = await fresh({ before });
    const tables = async () => (await db.query(`select table_name from information_schema.tables where table_schema = 'public' order by 1`)).rows.map((r) => r.table_name);
    const had = await tables();
    await log(db);
    await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Sam Example", assigned_at: at(1), updated_at: at(1) });
    await db.exec(M003);
    await db.exec(M003);
    assert.deepEqual(await tables(), had, name + ": running it again adds nothing");
    assert.deepEqual([await count(db), await count(db, "agent_assignments")], [1, 1], name + ": running it again keeps the rows");
    await assert.rejects(db.query(`delete from public.agent_comms`), /append-only/, name + ": still append-only after a second run");
    assert.equal((await one(db, `select count(*)::int n from pg_trigger where tgrelid = 'public.agent_comms'::regclass and not tgisinternal`)).n, 2, name);
  }
});

test("adds only its own objects: two tables with their indexes, and one function", async () => {
  const db = new PGlite();
  await db.exec(ROLES + M002);
  const names = async (sql) => (await db.query(sql)).rows.map((r) => r.n);
  const tables = `select table_name n from information_schema.tables where table_schema = 'public' order by 1`;
  const functions = `select proname n from pg_proc where pronamespace = 'public'::regnamespace order by 1`;
  const indexes = `select indexname n from pg_indexes where schemaname = 'public' order by 1`;
  const [t0, f0, i0] = [await names(tables), await names(functions), await names(indexes)];
  await db.exec(M003);
  assert.deepEqual((await names(tables)).filter((n) => !t0.includes(n)), ["agent_assignments", "agent_comms"]);
  assert.deepEqual((await names(functions)).filter((n) => !f0.includes(n)), ["agent_comms_no_change"]);
  assert.deepEqual((await names(indexes)).filter((n) => !i0.includes(n)),
    ["agent_assignments_pkey", "agent_comms_claim_at_idx", "agent_comms_key_key", "agent_comms_pkey"]);
  const fn = await one(db, `select proconfig, prosecdef from pg_proc where proname = 'agent_comms_no_change'`);
  assert.deepEqual([fn.proconfig, fn.prosecdef], [["search_path=\"\""], false], "the trigger function has a fixed, empty search_path and no extra rights");
});

test("loads on a plain Postgres that has no API roles", async () => {
  const db = await fresh({ roles: false, before: "" });
  await log(db);
  assert.equal(await count(db), 1);
  assert.equal((await one(db, `select count(*)::int n from pg_roles where rolname in ('anon', 'authenticated')`)).n, 0);
});

test("the two tables are the contract: columns, types, what may be empty, keys", async () => {
  const db = await fresh();
  const cols = async (t) => (await db.query(`select column_name c, data_type t, is_nullable n, is_identity i, identity_generation g from information_schema.columns
    where table_schema = 'public' and table_name = $1 order by ordinal_position`, [t])).rows.map((r) => [r.c, r.t, r.n, r.i === "YES" ? r.g : null]);
  const ts = "timestamp with time zone";
  assert.deepEqual(await cols("agent_assignments"), [
    ["claim_id", "text", "NO", null], ["source", "text", "NO", null], ["searcher", "text", "YES", null], ["assigned_at", ts, "YES", null], ["updated_at", ts, "YES", null]]);
  assert.deepEqual(await cols("agent_comms"), [
    ["id", "bigint", "NO", "ALWAYS"], ["key", "text", "NO", null], ["at", ts, "NO", null], ["claim_id", "text", "NO", null], ["home_key", "text", "YES", null],
    ["channel", "text", "NO", null], ["direction", "text", "NO", null], ["actor", "text", "NO", null], ["summary", "text", "NO", null], ["body", "text", "YES", null]]);
  const keys = (await db.query(`select conrelid::regclass::text t, contype k, pg_get_constraintdef(oid) d from pg_constraint
    where conrelid in ('public.agent_comms'::regclass, 'public.agent_assignments'::regclass) and contype in ('p', 'u') order by 1, 2, 3`)).rows.map((r) => [r.t, r.k, r.d]);
  assert.deepEqual(keys, [["agent_assignments", "p", "PRIMARY KEY (claim_id)"], ["agent_comms", "p", "PRIMARY KEY (id)"], ["agent_comms", "u", "UNIQUE (key)"]]);
  // The agent writes exactly these columns, by name.
  assert.deepEqual((await cols("agent_comms")).map((c) => c[0]).filter((c) => c !== "id"), COLUMNS);
  assert.deepEqual((await cols("agent_assignments")).map((c) => c[0]), ASSIGNMENT_COLUMNS);
});

test("a row is checked: channel, direction, body length, and the columns that may not be empty", async () => {
  const db = await fresh();
  assert.deepEqual(CHANNELS, ["quo_text", "sona_call", "site_message", "lookup", "note", "approval", "submit", "system"]);
  assert.deepEqual(DIRECTIONS, ["in", "out", "none"]);
  let n = 0;
  for (const channel of CHANNELS) for (const direction of DIRECTIONS) await log(db, { key: "ok" + ++n, channel, direction });
  assert.equal(await count(db), CHANNELS.length * DIRECTIONS.length, "every channel and direction the agent knows is taken");
  await log(db, { key: "longest", body: "x".repeat(MAX_BODY) });
  await log(db, { key: "home", home_key: "9900000140", body: "line one\nline two" });
  const before = await count(db);
  for (const [why, bad] of [["a channel nobody knows", { channel: "carrier_pigeon" }], ["a direction nobody knows", { direction: "sideways" }],
    ["no channel", { channel: null }], ["no direction", { direction: null }], ["no actor", { actor: null }], ["no summary", { summary: null }],
    ["no claim", { claim_id: null }], ["no key", { key: null }], ["no time", { at: null }], ["a body over the limit", { body: "x".repeat(MAX_BODY + 1) }]]) {
    await assert.rejects(log(db, { key: "bad", ...bad }), why);
  }
  assert.equal(await count(db), before, "none of the bad rows was written");
  assert.equal(MAX_BODY, 4000);
  await assert.rejects(assign(db, { claim_id: CLAIM, source: null, updated_at: at(0) }), "an assignment needs a source");
});

test("append-only: update, delete and truncate fail", async () => {
  const db = await fresh();
  await log(db, { key: "a", summary: "First" });
  await log(db, { key: "b", summary: "Second" });
  for (const sql of [`update public.agent_comms set summary = 'changed'`, `update public.agent_comms set body = 'x' where key = 'a'`,
    `delete from public.agent_comms`, `delete from public.agent_comms where key = 'b'`, `truncate public.agent_comms`,
    `insert into public.agent_comms (key, at, claim_id, channel, direction, actor, summary) values ('a', now(), '${CLAIM}', 'note', 'none', 'agent', 'Rewritten')
       on conflict (key) do update set summary = excluded.summary`]) {
    await assert.rejects(db.exec(sql), /append-only/, sql);
  }
  const rows = (await db.query(`select key, summary, body from public.agent_comms order by id`)).rows;
  assert.deepEqual(rows, [{ key: "a", summary: "First", body: null }, { key: "b", summary: "Second", body: null }]);
  // The assignment row is the other kind: one per claim, kept up to date.
  await assign(db, { claim_id: CLAIM, source: "nearsite", updated_at: at(1) });
  await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Sam Example", assigned_at: at(2), updated_at: at(2) });
  await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Kim Example", assigned_at: at(3), updated_at: at(3) });
  const a = (await db.query(`select claim_id, source, searcher, assigned_at, updated_at from public.agent_assignments`)).rows;
  assert.equal(a.length, 1);
  assert.deepEqual([a[0].searcher, a[0].assigned_at.toISOString(), a[0].updated_at.toISOString()], ["Kim Example", at(3), at(3)]);
});

test("a second insert with the same key adds no row, and the first one stands", async () => {
  const db = await fresh();
  const first = await log(db, { key: "outreach_sent:abc", summary: "First message sent to the landlord", body: "Hello", at: at(4) });
  const again = await log(db, { key: "outreach_sent:abc", summary: "First message sent to the landlord", body: "Hello", at: at(4) });
  const other = await log(db, { key: "outreach_sent:abc", summary: "Said again, differently", body: "Other words", at: at(9), claim_id: "nearsite:90004" });
  assert.deepEqual([first.affectedRows, again.affectedRows, other.affectedRows], [1, 0, 0]);
  const rows = (await db.query(`select key, claim_id, summary, body, at from public.agent_comms`)).rows;
  assert.equal(rows.length, 1);
  assert.deepEqual([rows[0].claim_id, rows[0].summary, rows[0].body, rows[0].at.toISOString()], [CLAIM, "First message sent to the landlord", "Hello", at(4)]);
  // Without the agent's "on conflict do nothing" the key still holds: a plain second insert is refused.
  await assert.rejects(db.query(`insert into public.agent_comms (key, at, claim_id, channel, direction, actor, summary) values ($1, now(), $2, 'note', 'none', 'agent', 'x')`,
    ["outreach_sent:abc", CLAIM]), /duplicate key|unique/);
  await log(db, { key: "outreach_sent:def" });
  assert.equal(await count(db), 2, "another key is another row");
});

test("no access for the API roles: row level security on, no policy, no table rights", async () => {
  const db = await fresh();
  await log(db);
  await assign(db, { claim_id: CLAIM, source: "nearsite", updated_at: at(0) });
  for (const t of ["agent_comms", "agent_assignments"]) {
    assert.equal((await one(db, `select relrowsecurity r from pg_class where oid = $1::regclass`, ["public." + t])).r, true, t + ": row level security is on");
    assert.equal((await one(db, `select count(*)::int n from pg_policies where tablename = $1`, [t])).n, 0, t + ": no policy lets anyone in");
    for (const role of ["anon", "authenticated"]) {
      for (const right of ["select", "insert", "update", "delete", "truncate", "references", "trigger"]) {
        assert.equal((await one(db, `select has_table_privilege($1, $2, $3) h`, [role, "public." + t, right])).h, false, `${role} may not ${right} ${t}`);
      }
    }
  }
  // The default really was open: a table made the same way without the migration's care is readable by anon.
  await db.exec(`create table public.left_open (id int)`);
  assert.equal((await one(db, `select has_table_privilege('anon', 'public.left_open', 'select') h`)).h, true);
  for (const role of ["anon", "authenticated"]) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query(`select * from public.agent_comms`), /permission denied/, role);
    await assert.rejects(db.query(`select * from public.agent_assignments`), /permission denied/, role);
    await assert.rejects(log(db, { key: "from-" + role }), /permission denied/, role);
    await assert.rejects(db.query(`update public.agent_assignments set searcher = 'me'`), /permission denied/, role);
    await assert.rejects(db.query(`select nextval(pg_get_serial_sequence('public.agent_comms', 'id'))`), /permission denied/, role);
    await db.exec(`reset role`);
  }
  assert.deepEqual([await count(db), await count(db, "agent_assignments")], [1, 1]);
});

test("an index serves the newest rows for one claim", async () => {
  const db = await fresh();
  const idx = await one(db, `select indexdef d from pg_indexes where schemaname = 'public' and indexname = 'agent_comms_claim_at_idx'`);
  assert.match(idx.d, /ON public\.agent_comms USING btree \(claim_id, at DESC\)/);
  // A few busy claims, each with far more rows than the 200 the cockpit asks for.
  await db.exec(`insert into public.agent_comms (key, at, claim_id, channel, direction, actor, summary)
    select 'k' || g, timestamptz '2026-11-26 18:00+00' + g * interval '1 minute', 'nearsite:' || (g % 4), 'note', 'none', 'agent', 'line ' || g from generate_series(1, 8000) g;
    analyze public.agent_comms;`);
  // The cockpit's own read, as its function writes it.
  assert.match(COCKPIT, /from public\.agent_comms where claim_id = \$1 order by at desc limit 200/);
  const plan = (await db.query(`explain select * from public.agent_comms where claim_id = 'nearsite:3' order by at desc limit 200`)).rows.map((r) => r["QUERY PLAN"]).join("\n");
  assert.match(plan, /Index Scan using agent_comms_claim_at_idx/, plan);
  assert.doesNotMatch(plan, /Sort/, "the index gives the rows already in order:\n" + plan);
  const newest = (await db.query(`select summary from public.agent_comms where claim_id = 'nearsite:3' order by at desc limit 3`)).rows.map((r) => r.summary);
  assert.deepEqual(newest, ["line 7999", "line 7995", "line 7991"]);
});

test("the cockpit answer carries the searcher, the source and the comms rows in time order, newest 200", async () => {
  const db = await fresh({ extra: STAND_INS + COCKPIT });
  await state(db, CLAIM, { facts: { approvals: { william: "waiting" } }, homes: {
    "9900000140": { status: "messaged", home: { title: "123 Example Pine Ct", source: "internal", listing_url: "https://example.invalid/listing/1" },
      facts: { site_message_sent: true, lookup_done: true } },
    "9900000141": { status: "suggested", home: { title: "Not picked yet" }, facts: {} } } });
  await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Sam Example", assigned_at: at(0), updated_at: at(0) });
  // 250 rows for the claim, written out of time order (as replays and waiting rows can be), and some for another claim.
  const order = [...Array(250).keys()].sort((a, b) => ((a * 97) % 250) - ((b * 97) % 250));
  assert.notDeepEqual(order.slice(0, 5), [0, 1, 2, 3, 4]);
  for (const i of order) {
    await log(db, { key: "line:" + i, at: at(i), summary: "line " + i, channel: CHANNELS[i % CHANNELS.length], direction: DIRECTIONS[i % 3],
      actor: i % 2 ? "agent" : "Sam Example", home_key: i % 5 ? "9900000140" : null, body: i % 7 ? null : "words " + i });
  }
  for (let i = 0; i < 10; i++) await log(db, { key: "other:" + i, at: at(1000 + i), claim_id: "nearsite:90005", summary: "another claim " + i });
  await log(db, { key: "line:249", at: at(5000), summary: "a replay of line 249" });       // the same key again: nothing new

  const got = await cockpit(db, "5003");
  assert.deepEqual([got.ok, got.found, got.claim_id, got.source, got.searcher, got.stage], [true, true, CLAIM, "nearsite", "Sam Example", "outreach"]);
  assert.equal(got.comms.length, 200, "the newest 200, not all 250");
  assert.deepEqual(got.comms.map((c) => c.summary), [...Array(200).keys()].map((i) => "line " + (i + 50)), "oldest of the newest 200 first, in time order");
  const times = got.comms.map((c) => Date.parse(c.at));
  assert.deepEqual(times, [...times].sort((a, b) => a - b));
  assert.deepEqual([times[0], times[199]], [Date.parse(at(50)), Date.parse(at(249))]);
  assert.deepEqual(Object.keys(got.comms[0]).sort(), ["actor", "at", "body", "channel", "direction", "home_key", "summary"]);
  const last = got.comms[199];       // line 249: 249 % 8 = 1, 249 % 3 = 0, odd, 249 % 5 = 4, 249 % 7 = 4
  assert.deepEqual([last.channel, last.direction, last.actor, last.home_key, last.body], ["sona_call", "in", "agent", "9900000140", null]);
  assert.equal(got.comms.find((c) => c.summary === "line 56").body, "words 56");
  assert.ok(got.comms.every((c) => !c.summary.startsWith("another claim")), "another claim's rows stay out");
  // The homes the cockpit already showed are still there, beside the new parts.
  assert.deepEqual(got.homes.map((h) => [h.home_key, h.status, h.site_message_sent, h.lookup_done]), [["9900000140", "messaged", true, true]]);
  assert.deepEqual(got.approvals, { william: "waiting" });
});

test("the cockpit takes the source and the searcher from the assignment row, and says so when there is none", async () => {
  const db = await fresh({ extra: STAND_INS + COCKPIT });
  await state(db, CLAIM);
  await state(db, "nearsite:EX-100");
  let got = await cockpit(db, "5003");
  assert.deepEqual([got.found, got.source, got.searcher, got.comms], [true, "nearsite", null, []], "no row yet: no searcher, an empty log");
  await assign(db, { claim_id: CLAIM, source: "nearsite", updated_at: at(1) });                  // first worked, nobody named
  got = await cockpit(db, "5003");
  assert.deepEqual([got.source, got.searcher], ["nearsite", null]);
  await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Sam Example", assigned_at: at(2), updated_at: at(2) });
  await assign(db, { claim_id: "nearsite:EX-100", source: "email", searcher: "Kim Example", assigned_at: at(2), updated_at: at(2) });
  assert.deepEqual([(await cockpit(db, "5003")).searcher, (await cockpit(db, "5003")).source], ["Sam Example", "nearsite"]);
  got = await cockpit(db, "5004");
  assert.deepEqual([got.claim_id, got.source, got.searcher], ["nearsite:EX-100", "email", "Kim Example"], "the source is the row's, not a guess from the id");
  await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Kim Example", assigned_at: at(5), updated_at: at(5) });   // the searcher changes
  assert.equal((await cockpit(db, "5003")).searcher, "Kim Example");
  // The secret still comes first, and an unknown claim is "not found", never an error.
  assert.deepEqual(await cockpit(db, "5003", "nope"), { ok: false, error: "forbidden" });
  assert.deepEqual(await cockpit(db, "9999"), { ok: true, found: false });
});

test("the API roles read the log only through the cockpit, with the secret", async () => {
  const db = await fresh({ extra: STAND_INS + COCKPIT });
  await state(db, CLAIM);
  await assign(db, { claim_id: CLAIM, source: "nearsite", searcher: "Sam Example", assigned_at: at(0), updated_at: at(0) });
  await log(db, { summary: "First message to the landlord held: texts are switched off", channel: "quo_text" });
  for (const role of ["anon", "authenticated"]) {
    await db.exec(`set role ${role}`);
    await assert.rejects(db.query(`select * from public.agent_comms`), /permission denied/, role);
    const got = await cockpit(db, "5003");
    assert.deepEqual([got.searcher, got.comms.map((c) => c.summary)], ["Sam Example", ["First message to the landlord held: texts are switched off"]], role);
    assert.deepEqual(await cockpit(db, "5003", ""), { ok: false, error: "forbidden" }, role);
    await db.exec(`reset role`);
  }
});

test("the map's search switch line is taken, though it gives no key and no time", async () => {
  // The real switch migration and the real claim lookup this time, on the real log table.
  const db = new PGlite();
  await db.exec(`${ROLES}
    create table public.sync_config (key text primary key, value text);
    insert into public.sync_config values ('MAP_EDIT_KEY', '${KEY}');
    create function public.listing_edit_key_ok(p_secret text) returns boolean language sql stable security definer set search_path to 'public' as $$
      select coalesce(p_secret is not null and p_secret <> '' and p_secret = (select value from public.sync_config where key = 'MAP_EDIT_KEY'), false) $$;
    create table public.nearsite_claims (nearsite_claim_id text primary key, monday_item_id text unique, old_monday_item_id text, handoff_state text, handoff_detail jsonb);
    create table public.search_claims (claim_source text not null, claim_ref text not null, board_id text);
    insert into public.nearsite_claims values ('90003', '5003', null, null, null);
    ${CLAIM_REFS}`);
  await db.exec(M002);
  await db.exec(M003);
  await db.exec(SWITCH);
  await db.exec(COCKPIT);
  await state(db, CLAIM);
  const set = async (on, by) => (await one(db, `select public.map_search_switch_set($1, $2::text[], $3, $4) j`, [KEY, ["5003"], on, by])).j;
  assert.deepEqual([(await set(true, "Dana Example")).logged, (await set(true, "Dana Example")).logged, (await set(false, "Theo Example")).logged], [1, 0, 1]);
  const rows = (await db.query(`select key, at, claim_id, channel, direction, actor, summary, home_key, body from public.agent_comms order by id`)).rows;
  assert.deepEqual(rows.map((r) => [r.claim_id, r.channel, r.direction, r.actor, r.summary, r.home_key, r.body]), [
    [CLAIM, "system", "none", "Dana Example", "Dana Example turned the search on", null, null],
    [CLAIM, "system", "none", "Theo Example", "Theo Example turned the search off", null, null]]);
  assert.ok(rows.every((r) => /^auto:[0-9a-f-]{36}$/.test(r.key) && r.at instanceof Date), "each line got a key and a time of its own");
  assert.notEqual(rows[0].key, rows[1].key);
  // The agent's rows and the map's lines sit in one log, and the cockpit shows both.
  await log(db, { key: "homes_assigned:abc", at: new Date(Date.now() + 60000).toISOString(), summary: "3 homes assigned to Sam Example" });
  assert.deepEqual((await cockpit(db, "5003")).comms.map((c) => c.summary),
    ["Dana Example turned the search on", "Theo Example turned the search off", "3 homes assigned to Sam Example"]);
});
