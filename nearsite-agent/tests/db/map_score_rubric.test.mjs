// Runs the map-score migration (supabase/migrations/20261207_map_score_rubric.sql) on an in-memory Postgres (PGlite).
// Nothing touches the real database. Two things are proved here:
//   1. The part-score functions give the same numbers as the agent's Python rubric (lib/nearsite_core/rubric.py) over a
//      grid of inputs, so the map and the agent rank homes the same way.
//   2. The whole migration (both matchers) is valid SQL, and can be run twice. The matchers read PostGIS and the real
//      tables, so they are not run here; they are checked on the real data with the read-only comparison in the runbook.
// Run: PGLITE_DIR=<dir with @electric-sql/pglite> node --test tests/db/map_score_rubric.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
const require = createRequire(process.env.PGLITE_DIR + "/");
const { PGlite } = await import(require.resolve("@electric-sql/pglite"));

const here = fileURLToPath(new URL(".", import.meta.url));
const MIGRATION = readFileSync(new URL("../../../supabase/migrations/20261207_map_score_rubric.sql", import.meta.url), "utf8");
const HELPERS = MIGRATION.slice(0, MIGRATION.indexOf("-- Claim Process Board claims."));
const LIB = fileURLToPath(new URL("../../lib", import.meta.url));

// The agent's own rubric, run in Python over the same inputs.
const PY = `
import json, sys
sys.path.insert(0, ${JSON.stringify(LIB)})
from datetime import date, timedelta
from nearsite_core import rubric as R
out = {"distance": [], "size": [], "avail": [], "margin": [], "weights": R.WEIGHTS}
for mi in [None, 0, 1, 2, 2.5, 5, 7, 10, 15, 20, 35, 50, 80]:
    out["distance"].append([mi, R.distance_score(mi)])
for nb in [None, 0, 1, 2, 3]:
  for nba in [None, 0, 1, 2]:
    for b in [None, 1, 2, 3, 4, 5]:
      for ba in [None, 1, 1.5, 2, 3]:
        s, smaller, unk = R.size_score(nb, nba, b, ba)
        out["size"].append([nb, nba, b, ba, s])
mv = date(2026, 12, 20)
for av in ["Available Now", "Available", "Available Soon", "Available (Unverified)", "Unavailable", "", None, "Listing Removed", "Booked"]:
  for dd in [None, -5, 0, 1, 3, 4, 6, 7, 10]:
    nxt = None if dd is None else (mv + timedelta(days=dd)).isoformat()
    s, _ = R.availability_score({"move_in": mv.isoformat()}, {"availability": av, "next_availability": nxt})
    out["avail"].append([av, nxt, mv.isoformat(), s])
for m in [0, 100, 799, 800, 1000, 1499, 1500, 3000]:
    t, f = 1500, 800
    out["margin"].append([m, 100.0 if m >= t else 50 + 50 * (m - f) / max(t - f, 1) if m >= f else 0.0])
print(json.dumps(out))
`;
const py = spawnSync("python3", ["-c", PY], { encoding: "utf8" });
const EXPECT = py.status === 0 ? JSON.parse(py.stdout) : null;
const skip = EXPECT ? false : "python3 not available";

const STUBS = `create table public.search_claims (claim_ref text); create table public.nearsite_claims (nearsite_claim_id text);`;
async function fresh() { const db = new PGlite(); await db.exec(STUBS); await db.exec(HELPERS); return db; }
const num = (v) => (v === null || v === undefined ? null : Number(v));
const q = async (db, sql, params = []) => (await db.query(sql, params)).rows[0].v;
const close = (a, b, what) => { assert.ok(a === null && b === null || Math.abs(a - b) < 0.0005, `${what}: sql ${a}, python ${b}`); };

test("distance matches the agent's rubric", { skip }, async () => {
  const db = await fresh();
  for (const [mi, want] of EXPECT.distance) close(num(await q(db, `select public.rubric_distance($1::numeric) v`, [mi])), want, `distance ${mi}`);
});

test("size matches the agent's rubric (bedrooms, then bathrooms)", { skip }, async () => {
  const db = await fresh();
  for (const [nb, nba, b, ba, want] of EXPECT.size) {
    close(num(await q(db, `select public.rubric_size($1::numeric, $2::numeric, $3::numeric, $4::numeric) v`, [nb, nba, b, ba])), want, `size need ${nb}/${nba} has ${b}/${ba}`);
  }
});

test("availability matches the agent's rubric, and not free is null", { skip }, async () => {
  const db = await fresh();
  for (const [av, nxt, mv, want] of EXPECT.avail) {
    close(num(await q(db, `select public.rubric_availability($1::text, $2::date, $3::date) v`, [av, nxt, mv])), want, `availability ${av} next ${nxt}`);
  }
});

test("margin: target 100, between floor and target 50 to 100, under the floor 0, unknown 50", { skip }, async () => {
  const db = await fresh();
  for (const [m, want] of EXPECT.margin) close(num(await q(db, `select public.rubric_margin($1::numeric, 1500, 800) v`, [m])), want, `margin ${m}`);
  assert.equal(num(await q(db, `select public.rubric_margin(null, 1500, 800) v`)), 50);
});

test("the weights are the rubric's and add up to 100", { skip }, async () => {
  const db = await fresh();
  assert.deepEqual(EXPECT.weights, { distance: 35, size: 25, speed: 15, availability: 10, needs: 10, margin: 5 });
  // Every part at 100 scores 100; one part at a time shows its weight.
  assert.equal(num(await q(db, `select public.rubric_score(100, 100, 100, 100, 100, 100) v`)), 100);
  const w = { distance: [1, 0, 0, 0, 0, 0], size: [0, 1, 0, 0, 0, 0], speed: [0, 0, 1, 0, 0, 0], avail: [0, 0, 0, 1, 0, 0], needs: [0, 0, 0, 0, 1, 0], margin: [0, 0, 0, 0, 0, 1] };
  const got = {};
  for (const [k, f] of Object.entries(w)) got[k] = num(await q(db, `select public.rubric_score(${f.map((x) => x * 100).join(", ")}) v`));
  assert.deepEqual(got, { distance: 35, size: 25, speed: 15, avail: 10, needs: 10, margin: 5 });
});

test("a thin margin costs almost nothing, a far home costs a lot (the point of the change)", { skip }, async () => {
  const db = await fresh();
  const score = (d, size, speed, av, needs, m) => q(db, `select public.rubric_score($1::numeric, $2::numeric, $3::numeric, $4::numeric, $5::numeric, $6::numeric) v`, [d, size, speed, av, needs, m]).then(num);
  const close2 = await score(100, 100, 100, 100, 100, 0);     // 2 mi, exact size, ready, free, needs met, margin under the floor
  const far = await score(20, 100, 100, 100, 100, 100);       // 20 mi, everything else perfect
  assert.ok(close2 > far, `close but thin (${close2}) should beat far but fat (${far})`);
  assert.equal(close2, 95);
});

test("the whole migration is valid SQL, can run twice, and adds only its own functions", { skip }, async () => {
  const db = new PGlite();
  await db.exec(STUBS);
  await db.exec(MIGRATION);
  await db.exec(MIGRATION);
  const fns = (await db.query(`select proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace where n.nspname = 'public' order by 1`)).rows.map((r) => r.proname);
  assert.deepEqual(fns, ["nearsite_match_claim", "rubric_availability", "rubric_distance", "rubric_margin", "rubric_score", "rubric_size", "typed_match_claim"]);
  const tables = (await db.query(`select table_name from information_schema.tables where table_schema = 'public' order by 1`)).rows.map((r) => r.table_name);
  assert.deepEqual(tables, ["nearsite_claims", "search_claims"], "no table was added");
});

test("the matchers keep every column they wrote before (nothing the Monday sync reads is dropped)", async () => {
  for (const col of ["pct_of_budget", "headroom_usd", "margin_usd", "thin", "same_zip", "zipcode", "pets_ok", "bedrooms", "bathrooms",
    "availability", "trust", "why", "stretch", "smaller", "score_breakdown"]) {
    assert.ok(MIGRATION.includes(col), `${col} is still written`);
  }
  assert.ok(MIGRATION.includes("sync_state = 'pending'"), "the claim is still queued for the Monday sync");
  assert.ok(!/\bis_thin,\s*f2?\.score desc/.test(MIGRATION), "a thin margin no longer sorts a home last");
});

// ---- the first ten places on a claim go to homes that clear the margin floor ----
const FRAGMENTS = [...MIGRATION.matchAll(/-- clear-first:begin\n([\s\S]*?)\n\s*-- clear-first:end/g)].map((m) => m[1]);

test("both matchers use the same first-ten rule", () => {
  assert.equal(FRAGMENTS.length, 2);
  assert.equal(FRAGMENTS[0], FRAGMENTS[1]);
});

async function rankedIds(homes) {
  const db = new PGlite();
  await db.exec(`create table homes (property_id text, score numeric, distance_mi numeric, bedrooms numeric, want_beds numeric, p_speed numeric,
    margin numeric, availability text, trust text, is_thin boolean, is_blocked boolean)`);
  for (const h of homes) {
    await db.query(`insert into homes values ($1, $2, $3, 2, 2, 100, $4, 'Available Now', 'green', $5, $6)`, [h.id, h.score, h.d ?? 3, h.margin ?? 1500, !!h.thin, !!h.blocked]);
  }
  const rows = (await db.query(`with pool as (select * from homes), ${FRAGMENTS[0]} select property_id, r::int r from ranked order by r`)).rows;
  return rows.map((r) => r.property_id);
}

test("thin-margin homes never take a top-ten place while ten clear homes exist", async () => {
  const homes = [];
  for (let i = 1; i <= 12; i++) homes.push({ id: `ok${i}`, score: 80 - i });                       // 12 clear homes, scores 79 down to 68
  for (let i = 1; i <= 4; i++) homes.push({ id: `thin${i}`, score: 99 - i, thin: true, margin: 200 }); // thin homes that score higher than all of them
  homes.push({ id: "smaller", score: 100, blocked: true });
  const ids = await rankedIds(homes);
  assert.deepEqual(ids.slice(0, 10), Array.from({ length: 10 }, (_, i) => `ok${i + 1}`), "the first ten are the ten best clear homes");
  assert.equal(ids.at(-1), "smaller", "a blocked home is last whatever its score");
  // After the first ten, the rest keep their score order: the thin homes (98 down to 95) come before ok11 (68) and ok12 (67).
  assert.deepEqual(ids.slice(10), ["thin1", "thin2", "thin3", "thin4", "ok11", "ok12", "smaller"]);
});

test("with fewer than ten clear homes, thin homes fill in behind them by score, blocked last", async () => {
  const ids = await rankedIds([
    { id: "ok1", score: 70 }, { id: "ok2", score: 60 },
    { id: "thinA", score: 90, thin: true }, { id: "thinB", score: 80, thin: true },
    { id: "blk", score: 95, blocked: true },
  ]);
  assert.deepEqual(ids, ["ok1", "ok2", "thinA", "thinB", "blk"]);
});
