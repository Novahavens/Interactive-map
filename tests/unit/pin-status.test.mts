import { test } from "node:test";
import assert from "node:assert/strict";
import { PIN_LOOK, PIN_ORDER, isUnavailable, passesFilters, pinStatus } from "../../lib/status.ts";
import type { Pin } from "../../lib/types.ts";

function pin(over: Partial<Pin>): Pin {
  return { monday_item_id: "1", map_status: "green", availability: null, has_photos: true, monthly_rate: 2000, pet_status: null, ...over } as Pin;
}
const NONE = { green: false, yellow: false, red: false, unavailable: false };

test("an unavailable home is blue; the other availability labels keep their history colour", () => {
  assert.equal(pinStatus(pin({ availability: "Unavailable" })), "unavailable");
  assert.equal(pinStatus(pin({ availability: "  unavailable " })), "unavailable");
  assert.equal(pinStatus(pin({ availability: "Listing Removed" })), "green");
  assert.equal(pinStatus(pin({ availability: "Available (Unverified)" })), "green");
  assert.equal(pinStatus(pin({ availability: "Available Soon" })), "green");
  assert.equal(pinStatus(pin({ availability: null })), "green");
});

test("red (do not use) wins over unavailable", () => {
  assert.equal(pinStatus(pin({ map_status: "red", availability: "Unavailable" })), "red");
});

test("unavailable wins over neutral and used-before", () => {
  assert.equal(pinStatus(pin({ map_status: "yellow", availability: "Unavailable" })), "unavailable");
  assert.equal(pinStatus(pin({ map_status: "green", availability: "Unavailable" })), "unavailable");
});

test("an unknown history value is neutral, and still blue when unavailable", () => {
  assert.equal(pinStatus(pin({ map_status: "something" as never })), "yellow");
  assert.equal(pinStatus(pin({ map_status: "something" as never, availability: "Unavailable" })), "unavailable");
});

test("isUnavailable only matches the exact label, ignoring case and spaces", () => {
  assert.equal(isUnavailable("Unavailable"), true);
  assert.equal(isUnavailable("Unavailable soon"), false);
  assert.equal(isUnavailable(""), false);
  assert.equal(isUnavailable(undefined), false);
});

test("the legend lists the four states in order, with blue as a triangle", () => {
  assert.deepEqual(PIN_ORDER, ["green", "yellow", "red", "unavailable"]);
  assert.equal(PIN_LOOK.unavailable.shape, "triangle");
  assert.equal(PIN_LOOK.unavailable.color, "#0ea5e9");
  assert.equal(PIN_LOOK.green.shape, "circle");
  assert.equal(PIN_LOOK.red.shape, "square");
});

test("hiding the blue state hides only unavailable homes", () => {
  const hidden = { ...NONE, unavailable: true };
  assert.equal(passesFilters(pin({ availability: "Unavailable" }), { pets: false, photos: false, priced: false, hidden }), false);
  assert.equal(passesFilters(pin({ availability: "Available Now" }), { pets: false, photos: false, priced: false, hidden }), true);
});
