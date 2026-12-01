import { NextRequest, NextResponse } from "next/server";
import { COCKPIT_OFF, toCockpitResponse, type CockpitResponse } from "@/lib/cockpit";
import { editSecret } from "@/lib/edit-config";
import { featureOn } from "@/lib/features";
import { ID_RE, refused } from "@/lib/map-agent";
import { supabase } from "@/lib/supabase";
import type { ApiError } from "@/lib/types";

export const dynamic = "force-dynamic";

const fail = (status: number, code: string, error: string) => NextResponse.json<ApiError>({ error, code }, { status });

/**
 * GET /api/claim/:claimId/cockpit
 * The hands-off agent's work on one claim: assigned homes, where each is on the contact ladder, the comms log,
 * and William's and Lou's approvals. Read-only; never cached. `{ enabled: false, … }` while the `cockpit` feature
 * is off (it stays off under MAP_FEATURES=all and must be named).
 */
export async function GET(_req: NextRequest, ctx: { params: Promise<{ claimId: string }> }) {
  const { claimId } = await ctx.params;
  if (!ID_RE.test(claimId)) return fail(400, "bad_request", "Invalid claim id");

  const secret = editSecret();
  if (!featureOn("cockpit") || !secret) return NextResponse.json<CockpitResponse>(COCKPIT_OFF);

  try {
    const { data, error } = await supabase().rpc("map_agent_cockpit", { p_secret: secret, p_claim_item_id: claimId });
    if (error) throw error;
    if (refused(data)) {
      console.error("GET /api/claim/[claimId]/cockpit: the database refused the map secret");
      return fail(502, "db_error", "Database query failed");
    }
    return NextResponse.json<CockpitResponse>(toCockpitResponse(data), { headers: { "Cache-Control": "no-store" } });
  } catch (e) {
    console.error("GET /api/claim/[claimId]/cockpit failed", claimId, e instanceof Error ? e.message : e);
    return fail(502, "db_error", "Database query failed");
  }
}
