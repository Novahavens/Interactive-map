# Checker rules and where they come from

| Rule | Source |
|---|---|
| Never share contact info between parties; no phone or email in landlord messages | Searching SOP |
| One follow-up text at most | Searching SOP |
| Ask pet breed and weight | Searching SOP |
| Avoid property managers and complexes | Searching SOP |
| No contact in quiet hours (8 PM to 9 AM landlord time) | Nova Havens default |
| AI-voice call only after a written yes | Calls policy (prior consent) |
| Property name is the street address; apartment needs a floor; furnished; guests = 2 per bedroom | Lou's Loom, Nearsite add-property |
| Proposal: base rent per day, deposit, misc fees, utilities with electric cap, notice 30 days, background check, contact name and number | Nearsite proposal wizard |
| Monthly markup at least `pricing.monthly_markup_target`; under `monthly_markup_floor` needs management | Master Markup Calculator (values in the private config overlay) |
| Application fee per adult, admin fee, cleaning and non-refundable pet fee at least their minimums, deposit passed through | Master Markup Calculator (values in the private config overlay) |
| Utility caps by bedrooms (`pricing.utility_caps`) | Master Markup Calculator (values in the private config overlay) |
| Quote never over the Nearsite budget or the FRV | Claim |
| William approves Nearsite submits (config `approvals.nearsite_required`) | the owner, 2 Dec 2026, Lou removed as approver |
