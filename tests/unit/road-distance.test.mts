import { test } from "node:test";
import assert from "node:assert/strict";
import { optionName, pickResult, roadDistanceOn } from "../../lib/road-distance-core.ts";

test("road miles are off unless ROAD_DISTANCE=on and the key is set", () => {
  assert.equal(roadDistanceOn(undefined, "k"), false);
  assert.equal(roadDistanceOn("off", "k"), false);
  assert.equal(roadDistanceOn("on", null), false);
  assert.equal(roadDistanceOn(" ON ", "k"), true);
});

test("picks this home's result; anything odd is null", () => {
  const body = { results: [{ key: "1", miles: 4.2, source: "road" }, { key: "2", miles: 3.1, source: "straight_line" }] };
  assert.deepEqual(pickResult(body, "1"), { miles: 4.2, source: "road" });
  assert.deepEqual(pickResult(body, "2"), { miles: 3.1, source: "straight_line" });
  assert.equal(pickResult(body, "3"), null);
  assert.equal(pickResult({ results: [{ key: "1", miles: null }] }, "1"), null);
  assert.equal(pickResult({ error: "x" }, "1"), null);
  assert.equal(pickResult(null, "1"), null);
});

test("fallback figures are marked in the option name", () => {
  assert.equal(optionName("Oak St $3,200", "road"), "Oak St $3,200");
  assert.equal(optionName("Oak St $3,200", null), "Oak St $3,200");
  assert.equal(optionName("Oak St $3,200", "straight_line"), "Oak St $3,200 (straight line)");
  const long = optionName("x".repeat(260), "straight_line");
  assert.equal(long.length, 255);
  assert.ok(long.endsWith("(straight line)"));
});
