import { NextRequest, NextResponse } from "next/server";
import { editSecret } from "@/lib/edit-config";
import { featureOn } from "@/lib/features";
import { RateLimiter, clientIp } from "@/lib/map-agent";
import { MAX_READ, MAX_SET, SEARCH_SWITCH_LIST_OFF, parseIds, parseSet, switchList, type SearchSwitchList } from "@/lib/search-switch";
import { fail, readJson, readSwitches, setSwitches } from "@/lib/search-switch-server";

export const dynamic = "force-dynamic";

/** 50 ids of up to 20 digits, a name and the JSON around them fit well inside this. */
const MAX_BODY = 4096;
/** Bulk changes per client address: 10 in 10 minutes, per server instance (each can turn on 50 claims). */
const limiter = new RateLimiter(10, 10 * 60_000);

const answer = (list: SearchSwitchList) => NextResponse.json<SearchSwitchList>(list, { headers: { "Cache-Control": "no-store" } });

/**
 * GET /api/claims/search-switch?ids=a,b,c
 * The "Search furnished homes" switch of each claim in a list (Monday claim item ids, at most 200):
 * `{ enabled, claims: { [id]: { on, by, at } } }`, one entry per id, off for a claim nobody has touched.
 * Never cached. `{ enabled: false, claims: {} }` while the `cockpit` feature is off.
 */
export async function GET(req: NextRequest) {
  const ids = parseIds(req.nextUrl.searchParams.get("ids") ?? "", MAX_READ);
  if (!ids.ok) return fail(ids.status, ids.code, ids.error);

  const secret = editSecret();
  if (!featureOn("cockpit") || !secret) return answer(SEARCH_SWITCH_LIST_OFF);
  if (ids.value.length === 0) return answer({ enabled: true, claims: {} });

  const read = await readSwitches("GET /api/claims/search-switch", secret, ids.value);
  return read.ok ? answer(switchList(read.claims, ids.value)) : read.response;
}

/**
 * POST /api/claims/search-switch  { ids: string[], on: boolean, by: string }
 * Turns several claims on (or off) in one go, at most 50, and answers their new state in the shape GET uses.
 * The same rules as one claim: a name is needed to turn on, and a claim already on keeps its first name and time.
 *
 * `{ enabled: false, claims: {} }` and nothing changed while the `cockpit` feature is off.
 * 400 bad ids or body, `name_required` · 413 too long or more than 50 · 429 rate limit · 502 the database did not answer.
 */
export async function POST(req: NextRequest) {
  const secret = editSecret();
  if (!featureOn("cockpit") || !secret) return answer(SEARCH_SWITCH_LIST_OFF);
  if (!limiter.allow(clientIp(req.headers))) return fail(429, "rate_limited", "Too many changes in a few minutes. Try again shortly");

  const json = await readJson(req, MAX_BODY);
  if (!json.ok) return json.response;
  const change = parseSet(json.body);
  if (!change.ok) return fail(change.status, change.code, change.error);
  const list = (json.body as { ids?: unknown }).ids;
  if (!Array.isArray(list) || list.length === 0) return fail(400, "bad_request", "ids must be a list of claim ids");
  const ids = parseIds(list, MAX_SET);
  if (!ids.ok) return fail(ids.status, ids.code, ids.error);

  const saved = await setSwitches("POST /api/claims/search-switch", secret, ids.value, change.value.on, change.value.by);
  return saved.ok ? answer(switchList(saved.claims, ids.value)) : saved.response;
}
