"use client";

// Dev-only preview of the hands-off claims cockpit (never ships: 404 in production). All data is fictional.
//   /dev/cockpit                 a Nearsite claim mid-outreach: one verified, one replied with a number, one site message
//                                ready and one sent. Shows every logo: Nearsite, Zillow, Furnished Finder, Quo.
//                                Homes carry made-up facts (size, distance, rates, match) and are listed in the
//                                agent's order, not the order they are written in here; the last has none.
//   ?claim=email                 a company claim William has approved: two homes up for approval, each with its rate
//   ?claim=stuck                 one home handed to a person, with the agent's own panel on: "Drop this home" shows
//   ?claim=stuck&panel=off       the same claim with the agent's own panel off: no drop is offered
import { notFound, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import ClaimCockpit from "@/components/cockpit/ClaimCockpit";
import type { CockpitResponse } from "@/lib/cockpit";

const NEARSITE: CockpitResponse = {
  enabled: true, found: true, source: "nearsite", searcher: "Alex (example)", stage: "outreach", approvals: {},
  homes: [
    { homeKey: "h1", title: "14 Sample Court", source: "internal", status: "verified", listingUrl: null, hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false,
      fit: { rank: 2, score: 91, bedrooms: 3, bathrooms: 2, distanceMi: 2.4, ratePerDay: 168, ownerMonthly: 3100, pets: "ok", availability: "From 4 Dec 2026" } },
    { homeKey: "h2", title: "Cedar Ridge townhome", source: "furnished_finder", status: "ok_to_call", listingUrl: "https://www.furnishedfinder.com/property/000001", hasPhone: true, lookupDone: true, draft: null, siteMessageSent: false,
      fit: { rank: 1, score: 94, bedrooms: 3, bathrooms: 2.5, distanceMi: 4.8, ratePerDay: 172.5, ownerMonthly: 3250, pets: "ok", availability: "Yes, the landlord confirmed it" } },
    { homeKey: "h3", title: "2207 Example Way", source: "zillow", status: "messaged", listingUrl: "https://www.zillow.com/homedetails/000002", hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false,
      fit: { rank: 3, score: 81, bedrooms: 4, bathrooms: 2, distanceMi: 6.2, ratePerDay: 165, ownerMonthly: 2950 } },
    { homeKey: "h4", title: "Lakeside cottage", source: "furnished_finder", status: "site_message", listingUrl: "https://www.furnishedfinder.com/property/000003", hasPhone: false, lookupDone: true,
      draft: "Hi, I'm with the housing team at Nova Havens. Is your 3-bed free from Dec 4 for about 60 days, and would a 40 lb dog be OK? If so, please reply with the best number to reach you.", siteMessageSent: false,
      fit: { rank: 4, score: 74, bedrooms: 3, bathrooms: 2, distanceMi: 7.9, ratePerDay: 158, ownerMonthly: 2800, pets: "Small dogs only", availability: "Available now" } },
    { homeKey: "h5", title: "Willow Bend house", source: "furnished_finder", status: "accepted", listingUrl: "https://www.furnishedfinder.com/property/000004", hasPhone: false, lookupDone: false, draft: null, siteMessageSent: false,
      fit: { rank: 5, score: 66, bedrooms: 3, distanceMi: 11.3 } },                       // the agent does not hold the rest: nothing is shown for it
    { homeKey: "h6", title: "Maple Row duplex", source: "furnished_finder", status: "messaged", listingUrl: "https://www.furnishedfinder.com/property/000005", hasPhone: false, lookupDone: true, draft: null, siteMessageSent: true },
  ],
  comms: [
    { at: "2026-12-01T09:06:00Z", homeKey: null, channel: "system", direction: "none", actor: "agent", summary: "Assigned 6 home(s) to Alex (example)", body: null },
    { at: "2026-12-01T09:07:00Z", homeKey: "h2", channel: "quo_text", direction: "out", actor: "agent", summary: "First message sent",
      body: "Hi, this is the housing team at Nova Havens. Is your 3-bed free from Dec 4 for about 60 days? If yes, reply with the best number to reach you." },
    { at: "2026-12-01T09:31:00Z", homeKey: "h2", channel: "quo_text", direction: "in", actor: "landlord", summary: "Landlord replied", body: "Yes, free from the 3rd. Call me on 615 000 0000." },
    { at: "2026-12-01T09:36:00Z", homeKey: "h1", channel: "sona_call", direction: "out", actor: "agent", summary: "Sona called: dates and pets confirmed", body: null },
    { at: "2026-12-01T09:40:00Z", homeKey: "h4", channel: "lookup", direction: "none", actor: "agent", summary: "No number found online; site message drafted for Send all", body: null },
    { at: "2026-12-01T09:48:00Z", homeKey: "h6", channel: "site_message", direction: "out", actor: "Alex (example)", summary: "Site message sent with Send all", body: null },
  ],
};
const EMAIL: CockpitResponse = {
  ...NEARSITE, source: "email", stage: "ready", approvals: { william: "approved" },
  homes: NEARSITE.homes.slice(0, 2).map((h) => ({ ...h, status: "ready" as const })),
};
const STUCK: CockpitResponse = {
  ...NEARSITE,
  homes: NEARSITE.homes.map((h) => (h.homeKey === "h3" ? { ...h, status: "needs_person" as const } : h)),
};

function Preview() {
  const q = useSearchParams();
  const claim = q.get("claim");
  const data = claim === "email" ? EMAIL : claim === "stuck" ? STUCK : NEARSITE;
  return (
    <main className="mx-auto flex max-w-[420px] flex-col gap-4 p-4">
      <h1 className="m-0 text-base font-semibold">Cockpit preview · fictional data</h1>
      <ClaimCockpit claimId="9900000001" initial={data} canDrop={claim === "stuck" && q.get("panel") !== "off"} />
    </main>
  );
}

export default function CockpitPreview() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Suspense><Preview /></Suspense>;
}
