"use client";

// Dev-only preview of the hands-off claims cockpit (never ships: 404 in production). All data is fictional.
//   /dev/cockpit                 a Nearsite claim mid-outreach: one verified, one replied with a number, one site message
//   ?claim=email                 a company claim with both approvals in
import { notFound, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import ClaimCockpit from "@/components/cockpit/ClaimCockpit";
import type { CockpitResponse } from "@/lib/cockpit";

const NEARSITE: CockpitResponse = {
  enabled: true, found: true, source: "nearsite", searcher: "Alex (example)", stage: "outreach", approvals: {},
  homes: [
    { homeKey: "h1", title: "14 Sample Court", source: "internal", status: "verified", listingUrl: null, hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false },
    { homeKey: "h2", title: "Cedar Ridge townhome", source: "furnished_finder", status: "ok_to_call", listingUrl: "https://www.furnishedfinder.com/property/000001", hasPhone: true, lookupDone: true, draft: null, siteMessageSent: false },
    { homeKey: "h3", title: "2207 Example Way", source: "zillow", status: "messaged", listingUrl: "https://www.zillow.com/homedetails/000002", hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false },
    { homeKey: "h4", title: "Lakeside cottage", source: "furnished_finder", status: "site_message", listingUrl: "https://www.furnishedfinder.com/property/000003", hasPhone: false, lookupDone: true,
      draft: "Hi, I'm with the housing team at Nova Havens. Is your 3-bed free from Dec 4 for about 60 days, and would a 40 lb dog be OK? If so, please reply with the best number to reach you.", siteMessageSent: false },
    { homeKey: "h5", title: "Willow Bend house", source: "furnished_finder", status: "accepted", listingUrl: "https://www.furnishedfinder.com/property/000004", hasPhone: false, lookupDone: false, draft: null, siteMessageSent: false },
  ],
  comms: [
    { at: "2026-12-01T09:06:00Z", homeKey: null, channel: "system", direction: "none", actor: "agent", summary: "Assigned 5 home(s) to Alex (example)", body: null },
    { at: "2026-12-01T09:07:00Z", homeKey: "h2", channel: "quo_text", direction: "out", actor: "agent", summary: "First message sent",
      body: "Hi, this is the housing team at Nova Havens. Is your 3-bed free from Dec 4 for about 60 days? If yes, reply with the best number to reach you." },
    { at: "2026-12-01T09:31:00Z", homeKey: "h2", channel: "quo_text", direction: "in", actor: "landlord", summary: "Landlord replied", body: "Yes, free from the 3rd. Call me on 615 000 0000." },
    { at: "2026-12-01T09:40:00Z", homeKey: "h4", channel: "lookup", direction: "none", actor: "agent", summary: "No number found online; site message drafted for Send all", body: null },
  ],
};
const EMAIL: CockpitResponse = {
  ...NEARSITE, source: "email", stage: "ready", approvals: { william: "approved", lou: "approved" },
  homes: NEARSITE.homes.slice(0, 2).map((h) => ({ ...h, status: "ready" as const })),
};

function Preview() {
  const q = useSearchParams();
  const data = q.get("claim") === "email" ? EMAIL : NEARSITE;
  return (
    <main className="mx-auto flex max-w-[420px] flex-col gap-4 p-4">
      <h1 className="m-0 text-base font-semibold">Cockpit preview · fictional data</h1>
      <ClaimCockpit claimId="9900000001" initial={data} />
    </main>
  );
}

export default function CockpitPreview() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Suspense><Preview /></Suspense>;
}
