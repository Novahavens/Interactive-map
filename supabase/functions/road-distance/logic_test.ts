import { assertEquals } from "jsr:@std/assert@1";
import {
  keepsApproval, toCoord, haversineMiles, metersToMiles, parseGoogleMatrix, parseOrsMatrix, parseProvider, plausible, pointKey, renameMiles, tagIfStraight,
} from "./logic.ts";

Deno.test("haversine matches a known distance (Dallas to Fort Worth city halls, about 30.5 mi)", () => {
  const d = haversineMiles({ lat: 32.7767, lng: -96.7970 }, { lat: 32.7555, lng: -97.3308 });
  assertEquals(Math.abs(d - 31.0) < 0.6, true, String(d));
});

Deno.test("metres to miles keeps two decimals", () => {
  assertEquals(metersToMiles(1609.344), 1);
  assertEquals(metersToMiles(12345), 7.67);
});

Deno.test("point key is 5 decimals", () => {
  assertEquals(pointKey({ lat: 30.1234567, lng: -97.7654321 }), "30.12346,-97.76543");
});

Deno.test("provider names", () => {
  assertEquals(parseProvider(" Google "), "google");
  assertEquals(parseProvider("ors"), "ors");
  assertEquals(parseProvider("off"), null);
  assertEquals(parseProvider(null), null);
});

Deno.test("Google matrix: by destination index, skips elements without a route", () => {
  const body = [
    { originIndex: 0, destinationIndex: 1, distanceMeters: 5000, condition: "ROUTE_EXISTS", status: {} },
    { originIndex: 0, destinationIndex: 0, distanceMeters: 1200, condition: "ROUTE_EXISTS" },
    { originIndex: 0, destinationIndex: 2, condition: "ROUTE_NOT_FOUND" },
    { originIndex: 0, destinationIndex: 3, distanceMeters: 9, status: { code: 5 } },
  ];
  assertEquals(parseGoogleMatrix(body, 4), [1200, 5000, null, null]);
  assertEquals(parseGoogleMatrix({ error: "x" }, 2), [null, null]);
});

Deno.test("ORS matrix: first row, nulls kept", () => {
  assertEquals(parseOrsMatrix({ distances: [[100, null, 300]] }, 3), [100, null, 300]);
  assertEquals(parseOrsMatrix({}, 2), [null, null]);
});

Deno.test("plausibility: road can't beat the straight line or be wildly longer", () => {
  assertEquals(plausible(5.2, 4.1), true);
  assertEquals(plausible(4.06, 4.1), true); // rounding slack
  assertEquals(plausible(3.0, 4.1), false);
  assertEquals(plausible(80, 4.1), false);
  assertEquals(plausible(17, 1.5), true); // short hop across a river can need a long drive
});

Deno.test("rename only touches the Nearsite 14 distance suffix", () => {
  assertEquals(renameMiles("12 Oak St 2BR – 3.4 mi", 5.18, "road"), "12 Oak St 2BR – 5.2 mi");
  assertEquals(renameMiles("12 Oak St - 3 mi", 4, "road"), "12 Oak St - 4.0 mi");
  assertEquals(renameMiles("18928 Platte River Way – 8.56 mi", 11.234, "road"), "18928 Platte River Way – 11.23 mi");
  assertEquals(renameMiles("12 Oak St – 3.4 mi", 3.4, "straight_line"), "12 Oak St – 3.4 mi (straight line)");
  assertEquals(renameMiles("12 Oak St – 3.4 mi (straight line)", 6.1, "road"), "12 Oak St – 6.1 mi");
  assertEquals(renameMiles("Oak St $3,200", 6.1, "road"), "Oak St $3,200");
  assertEquals(renameMiles("Unit 4 - 2BR", 6.1, "road"), "Unit 4 - 2BR");
});

Deno.test("map names get the tag only for a fallback, within 255 chars", () => {
  assertEquals(tagIfStraight("Oak St $3,200", "road"), "Oak St $3,200");
  assertEquals(tagIfStraight("Oak St $3,200", "straight_line"), "Oak St $3,200 (straight line)");
  assertEquals(tagIfStraight("x".repeat(255), "straight_line").length, 255);
  assertEquals(tagIfStraight("x".repeat(255), "straight_line").endsWith("(straight line)"), true);
});

Deno.test("missing coordinates stay missing instead of becoming 0,0", () => {
  assertEquals(Number.isNaN(toCoord(null)), true);
  assertEquals(Number.isNaN(toCoord(undefined)), true);
  assertEquals(Number.isNaN(toCoord(" ")), true);
  assertEquals(toCoord("30.5"), 30.5);
  assertEquals(toCoord(0), 0);
});

Deno.test("an approval survives a re-run only if the row is unchanged", () => {
  const next = { new_miles: 5.2, new_name: "A – 5.2 mi" };
  assertEquals(keepsApproval(undefined, next), false);
  assertEquals(keepsApproval({ approved: false, new_miles: 5.2, new_name: "A – 5.2 mi" }, next), false);
  assertEquals(keepsApproval({ approved: true, new_miles: "5.2", new_name: "A – 5.2 mi" }, next), true);
  assertEquals(keepsApproval({ approved: true, new_miles: 5.3, new_name: "A – 5.2 mi" }, next), false);
  assertEquals(keepsApproval({ approved: true, new_miles: 5.2, new_name: "A – 5.3 mi" }, next), false);
});
