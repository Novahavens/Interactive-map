// Runs the Furnished Finder details agent migration (supabase/migrations/20261211_ff_enrich.sql) on an in-memory
// Postgres (PGlite) with stubs of the two tables it reads. Checks the run-day rule: homes are handed out only on
// the days in run_days (Saturday unless the config says otherwise). Nothing touches the real database.
// Run: PGLITE_DIR=<dir with @electric-sql/pglite> node --test tests/db/ff_enrich_days.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(process.env.PGLITE_DIR + "/");
const { PGlite } = await import(require.resolve("@electric-sql/pglite"));

const MIGRATION = readFileSync(new URL("../../../supabase/migrations/20261211_ff_enrich.sql", import.meta.url), "utf8");
const TZ = "America/Chicago";
const STUB = `
  create role anon; create role authenticated; create role service_role;
  create table public.nearsite_config (key text primary key, value jsonb not null, note text);
  create table public.properties (monday_item_id text primary key, property_link text, bedrooms numeric, bathrooms numeric,
    monthly_rate numeric, link_status text, availability text);
  -- Fictional homes: 1 has a blank rent, 2 is complete.
  insert into public.properties values
    ('1', 'https://www.furnishedfinder.com/property/100_1', 2, 1, null, null, null),
    ('2', 'https://www.furnishedfinder.com/property/200_1', 2, 1, 2500, null, null);`;

async function fresh() {
  const db = new PGlite();
  await db.exec(STUB);
  await db.exec(MIGRATION);
  return db;
}
const set = (db, patch) => db.query("update public.nearsite_config set value = value || $1::jsonb where key = 'ff_enrich'", [JSON.stringify(patch)]);
const due = async (db) => (await db.query("select public.ff_enrich_due() as r")).rows[0].r;
const today = async (db) => (await db.query(`select extract(dow from now() at time zone '${TZ}')::int as d`)).rows[0].d;

test("the config that ships is off and Saturday only", async () => {
  const db = await fresh();
  const cfg = (await db.query("select value from public.nearsite_config where key = 'ff_enrich'")).rows[0].value;
  assert.equal(cfg.enabled, false);
  assert.deepEqual(cfg.run_days, [6]);
  assert.equal(cfg.run_tz, TZ);
  assert.deepEqual(await due(db), { enabled: false, live: false, run_id: null, homes: [] });
});

test("on a run day the blank home is handed out", async () => {
  const db = await fresh();
  await set(db, { enabled: true, run_days: [await today(db)] });
  const r = await due(db);
  assert.equal(r.enabled, true);
  assert.ok(r.run_id);
  assert.deepEqual(r.homes.map((h) => h.monday_item_id), ["1"]);
  assert.equal(r.skipped, undefined);
});

test("on any other day nothing is handed out", async () => {
  const db = await fresh();
  const others = [0, 1, 2, 3, 4, 5, 6];
  const t = await today(db);
  await set(db, { enabled: true, run_days: others.filter((d) => d !== t) });
  assert.deepEqual(await due(db), { enabled: true, live: false, run_id: null, homes: [], skipped: "not a run day" });
});

test("a config with no run_days still means Saturday only", async () => {
  const db = await fresh();
  await db.exec("update public.nearsite_config set value = (value - 'run_days' - 'run_tz') || '{\"enabled\": true}' where key = 'ff_enrich'");
  const r = await due(db);
  if ((await today(db)) === 6) assert.deepEqual(r.homes.map((h) => h.monday_item_id), ["1"]);
  else assert.equal(r.skipped, "not a run day");
});
