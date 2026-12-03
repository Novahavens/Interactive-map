import "server-only";
import { NextRequest, NextResponse } from "next/server";
import { readSwitchAnswer, type SwitchRow } from "./search-switch";
import { supabase } from "./supabase";
import type { ApiError } from "./types";

// The server half of the "Search furnished homes" switch, shared by /api/claim/:claimId/search-switch and
// /api/claims/search-switch: the two database calls and one way of answering when they go wrong.

export const fail = (status: number, code: string, error: string) => NextResponse.json<ApiError>({ error, code }, { status });

export type Switches = { ok: true; claims: Map<string, SwitchRow> } | { ok: false; response: NextResponse };

const DB_FAILED = "Database query failed";
const REFUSED: Record<string, string> = {
  too_many: "Too many claims at a time",
  bad_claim_key: "Invalid claim id",
  name_required: "Add your name before you turn the search on",
  name_too_long: "The name is too long",
  bad_request: "Bad request",
};

/** Calls one of the two gated functions and reads its answer strictly: every claim asked for must be in it. */
async function call(where: string, fn: "map_search_switch_get" | "map_search_switch_set", args: Record<string, unknown>, ids: string[]): Promise<Switches> {
  try {
    const { data, error } = await supabase().rpc(fn, args);
    if (error) throw error;
    const answer = readSwitchAnswer(data);
    if (answer.kind === "forbidden") {
      console.error(`${where}: the database refused the map secret`);
      return { ok: false, response: fail(502, "db_error", DB_FAILED) };
    }
    if (answer.kind === "refused") return { ok: false, response: fail(400, answer.error, REFUSED[answer.error] ?? "Bad request") };
    if (answer.kind === "malformed" || ids.some((id) => !answer.claims.has(id))) {
      console.error(`${where}: the database answer could not be read`);
      return { ok: false, response: fail(502, "db_error", DB_FAILED) };
    }
    return { ok: true, claims: answer.claims };
  } catch (e) {
    console.error(`${where} failed`, e instanceof Error ? e.message : e);
    return { ok: false, response: fail(502, "db_error", DB_FAILED) };
  }
}

/** The switch of each claim (Monday claim item ids, at most 200). A claim nobody has touched is off. */
export function readSwitches(where: string, secret: string, ids: string[]): Promise<Switches> {
  return call(where, "map_search_switch_get", { p_secret: secret, p_claim_keys: ids }, ids);
}

/** Turns each claim on or off (at most 50) and answers the new state. `by` is who did it; needed to turn on. */
export function setSwitches(where: string, secret: string, ids: string[], on: boolean, by: string): Promise<Switches> {
  return call(where, "map_search_switch_set", { p_secret: secret, p_claim_keys: ids, p_on: on, p_by: by || null }, ids);
}

/** The request body as JSON, refused when it is longer than `max` bytes or not JSON. */
export async function readJson(req: NextRequest, max: number): Promise<{ ok: true; body: unknown } | { ok: false; response: NextResponse }> {
  try {
    const raw = await req.text();
    if (Buffer.byteLength(raw) > max) return { ok: false, response: fail(413, "too_large", "Request is too long") };
    return { ok: true, body: JSON.parse(raw) as unknown };
  } catch {
    return { ok: false, response: fail(400, "bad_request", "Body must be a JSON object") };
  }
}
