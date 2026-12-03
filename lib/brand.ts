// The companies the map shows by their own logo instead of a text label (2 Dec 2026). Pure: no DOM here.
// The drawing is components/BrandLogo.tsx; the listing sites' icons are the ones the pins already use.
import { sourceLogo } from "./outside-pins.ts";

export type Brand = "nearsite" | "zillow" | "furnished_finder" | "quo";
/** The listing sites an outside home can come from that have a logo. */
export type ListingBrand = Extract<Brand, "zillow" | "furnished_finder">;

const NAME: Record<Brand, string> = { nearsite: "Nearsite", zillow: "Zillow", furnished_finder: "Furnished Finder", quo: "Quo" };

export const BRANDS = Object.keys(NAME) as Brand[];

/** The name a screen reader hears and a hover shows: "Nearsite", "Zillow", "Furnished Finder", "Quo". */
export const brandName = (brand: Brand): string => NAME[brand];

/**
 * The colour icon in public/logos for a brand drawn as an image. Null for Nearsite: its logo is one colour, so it is
 * drawn inline in the text colour (a black image would vanish in the dark theme).
 */
export function brandIcon(brand: Brand): string | null {
  if (brand === "nearsite") return null;
  return brand === "quo" ? "/logos/quo.png" : sourceLogo(brand);
}

/** Furnished Finder keeps its name beside its key icon (the icon alone is not well known). The others stand alone. */
export const brandKeepsName = (brand: Brand): boolean => brand === "furnished_finder";

/** The listing site a home came from, when it is one with a logo. Null keeps the caller's own words ("Our home", "Listing site"). */
export function listingBrand(source: string | null | undefined): ListingBrand | null {
  // The source comes from listing data, so anything that is not text reads as no brand.
  const s = typeof source === "string" ? source.trim().toLowerCase() : "";
  return s === "zillow" || s === "furnished_finder" ? s : null;
}

/** A name as a literal inside a pattern ("Apartments.com" would not match "Apartments-com"). */
const literal = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const NAMED = new RegExp(`\\b(${BRANDS.map((b) => literal(NAME[b])).join("|")})\\b`);

/**
 * Splits a label at the first brand it names, so the logo can stand where the name was:
 * "Open on Zillow" → "Open on ", zillow, "". Whole words in their own spelling only ("Quote" and "zillow" are
 * left alone). Null when the label names none.
 */
export function splitBrand(label: string): { before: string; brand: Brand; after: string } | null {
  const m = NAMED.exec(label);
  if (!m) return null;
  const brand = BRANDS.find((b) => NAME[b] === m[1]);
  return brand ? { before: label.slice(0, m.index), brand, after: label.slice(m.index + m[1].length) } : null;
}
