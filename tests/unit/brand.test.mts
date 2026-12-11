import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";
import { BRANDS, brandIcon, brandKeepsName, brandName, listingBrand, splitBrand } from "../../lib/brand.ts";
import { sourceLogo } from "../../lib/outside-pins.ts";

const inPublic = (path: string) => new URL(`../../public${path}`, import.meta.url);

test("brands: the four the map shows by logo, each with the name a screen reader hears", () => {
  assert.deepEqual(BRANDS, ["nearsite", "zillow", "furnished_finder", "quo"]);
  assert.deepEqual(BRANDS.map(brandName), ["Nearsite", "Zillow", "Furnished Finder", "Quo"]);
});

test("brand icon: a colour icon for Zillow, Furnished Finder and Quo; none for Nearsite (drawn inline)", () => {
  assert.equal(brandIcon("zillow"), "/logos/zillow.png");
  assert.equal(brandIcon("furnished_finder"), "/logos/furnished-finder.png");
  assert.equal(brandIcon("quo"), "/logos/quo.png");
  assert.equal(brandIcon("nearsite"), null);
  // The listing sites use the same files as their pins.
  assert.equal(brandIcon("zillow"), sourceLogo("zillow"));
  assert.equal(brandIcon("furnished_finder"), sourceLogo("furnished_finder"));
});

test("every brand's logo is a file in public/", () => {
  for (const brand of BRANDS) {
    const path = brandIcon(brand) ?? "/logos/nearsite.svg";
    assert.ok(existsSync(inPublic(path)), `missing ${path}`);
  }
  // Nearsite's file has no colour of its own: the inline drawing takes the text colour, so it shows in the dark theme.
  const svg = readFileSync(inPublic("/logos/nearsite.svg"), "utf8");
  assert.match(svg, /viewBox="22\.3 54\.15 120\.4 26\.65"/);
  assert.doesNotMatch(svg, /fill=|style=|class=|<script/);
});

test("only Furnished Finder keeps its name beside its logo", () => {
  assert.deepEqual(BRANDS.filter(brandKeepsName), ["furnished_finder"]);
});

test("listing brand: Zillow and Furnished Finder, nothing else", () => {
  assert.equal(listingBrand("zillow"), "zillow");
  assert.equal(listingBrand(" Zillow "), "zillow");
  assert.equal(listingBrand("furnished_finder"), "furnished_finder");
  for (const other of ["internal", "other", "apartments_com", "quo", "nearsite", "constructor", "", null, undefined]) {
    assert.equal(listingBrand(other), null, String(other));
  }
  // Not text at all (a bad row): no brand, and no error.
  for (const odd of [7, {}, ["zillow"], () => "zillow"]) assert.equal(listingBrand(odd as unknown as string), null);
});

test("split a label at the brand it names, so the logo stands where the name was", () => {
  assert.deepEqual(splitBrand("Nearsite proposal"), { before: "", brand: "nearsite", after: " proposal" });
  assert.deepEqual(splitBrand("Open on Zillow"), { before: "Open on ", brand: "zillow", after: "" });
  assert.deepEqual(splitBrand("From Furnished Finder"), { before: "From ", brand: "furnished_finder", after: "" });
  assert.deepEqual(splitBrand("Contact history · Quo"), { before: "Contact history · ", brand: "quo", after: "" });
  assert.deepEqual(splitBrand("Zillow"), { before: "", brand: "zillow", after: "" });
  // The first brand named wins; the rest of the label is left as words.
  assert.deepEqual(splitBrand("Zillow and Furnished Finder"), { before: "", brand: "zillow", after: " and Furnished Finder" });
});

test("split leaves a label alone when it names no brand as a whole word", () => {
  for (const label of ["Email on the company's template", "Outside listing", "Quote sent", "Quorum", "zillow", "NEARSITE", "Furnished", "", "Our home"]) {
    assert.equal(splitBrand(label), null, label);
  }
});
