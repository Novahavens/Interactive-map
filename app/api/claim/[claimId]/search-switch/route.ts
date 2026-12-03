import { NextRequest, NextResponse } from "next/server";
import { editSecret } from "@/lib/edit-config";
import { featureOn } from "@/lib/features";
import { ID_RE, RateLimiter, clientIp } from "@/lib/map-agent";
import { SEARCH_SWITCH_OFF, parseSet, switchState, type SearchSwitchState } from "@/lib/search-switch";
import { fail, readJson, readSwitches, setSwitches } from "@/lib/search-switch-server";

export const dynamic = "force-dynamic";

const MAX_BODY = 2048;
/** Changes per client address: 30 in 10 minutes, per server instance. A guard against runaway use, not a login. */
const limiter = new RateLimiter(30, 10 * 60_000);

const answer = (state: SearchSwitchState) => NextResponse.json<SearchSwitchState>(state, { headers: { "Cache-Control": "no-store" } });

/**
 * GET /api/claim/:claimId/search-switch
 * The claim's "Search furnished homes" switch: `{ enabled, on, by, at }`. While it is off the agent searches
 * nothing and contacts no landlord for the claim. `by` and `at` are who turned it on and when (who turned it off
 * and when, while off). Never cached. `{ enabled: false, on: false, … }` while the `cockpit` feature is off.
 */
export async function GET(_req: NextRequest, ctx: { params: Promise<{ claimId: string }> }) {
  const { claimId } = await ctx.params;
  if (!ID_RE.test(claimId)) return fail(400, "bad_request", "Invalid claim id");

  const secret = editSecret();
  if (!featureOn("cockpit") || !secret) return answer(SEARCH_SWITCH_OFF);

  const read = await readSwitches("GET /api/claim/[claimId]/search-switch", secret, [claimId]);
  return read.ok ? answer(switchState(read.claims, claimId)) : read.response;
}

/**
 * POST /api/claim/:claimId/search-switch  { on: boolean, by: string }
 * Turns the claim's switch on or off and answers the new `{ enabled, on, by, at }`. `by` is the name the map
 * remembers on the device (at most 80 characters); it is needed to turn the search on. Turning on a claim that is
 * already on keeps the first person's name and time. Nothing is sent to anyone from here: the agent reads the
 * switch on its next pass.
 *
 * `{ enabled: false, … }` and nothing changed while the `cockpit` feature is off.
 * 400 bad id or body, `name_required` · 413 too long · 429 rate limit · 502 the database did not answer.
 */
export async function POST(req: NextRequest, ctx: { params: Promise<{ claimId: string }> }) {
  const { claimId } = await ctx.params;
  if (!ID_RE.test(claimId)) return fail(400, "bad_request", "Invalid claim id");

  const secret = editSecret();
  if (!featureOn("cockpit") || !secret) return answer(SEARCH_SWITCH_OFF);
  if (!limiter.allow(clientIp(req.headers))) return fail(429, "rate_limited", "Too many changes in a few minutes. Try again shortly");

  const json = await readJson(req, MAX_BODY);
  if (!json.ok) return json.response;
  const change = parseSet(json.body);
  if (!change.ok) return fail(change.status, change.code, change.error);

  const saved = await setSwitches("POST /api/claim/[claimId]/search-switch", secret, [claimId], change.value.on, change.value.by);
  return saved.ok ? answer(switchState(saved.claims, claimId)) : saved.response;
}
