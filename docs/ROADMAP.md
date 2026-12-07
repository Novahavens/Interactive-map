# 📌 Roadmap

[← README](../README.md) · [All documentation](README.md)

**Shipped:** the map, claims drawer, pins and colours, Add to claim, Send summary, Edit listing, Report bad link, availability, Quo (call and text, contact history, contact log, Owner said), the housing agent (switched off), the cockpit (switched off), the evidence rubric (live in the database matchers since 7 Dec 2026), the claims agent with its safety gate, preflight and runbook (off), and William as the only approver.

**Waiting on a decision**

- [ ] **Apply the cockpit and claims-agent migrations.** Waits for Will and Virginia to approve go-live and Fuzz to say go.
- [ ] **Decide PR [#35](https://github.com/Novahavens/Interactive-map/pull/35) (road miles).** Its migration is already in the live database.
- [x] **Scoring rubric adopted** by the owner on 7 Dec 2026, and applied to the database matchers.
- [ ] **Say "ready to switch on"** to start the [go-live runbook](GO-LIVE-RUNBOOK.md).
- [ ] **Confirm the outside-search sources:** Furnished Finder and Zillow only, or the wider list in the sourcing notes.

**Next**

- [ ] Save one Nearsite sign-in in TinyFish, then one look-only run to confirm the forms. The submit step itself is built.
- [ ] Deploy the Slack approval card ([runbook](GO-LIVE-RUNBOOK.md) S7).
- [ ] Check each listing site once in a signed-in Chrome. Then decide on publishing the extension (owner's go-ahead).
- [ ] Fill in past Last Contact Dates from Quo's history (report first, then apply).
- [ ] Coverage badge: switch to `database_coverage()`.
- [ ] Grey out claims that already have options sent, in the drawer.
- [ ] *Add to claim* and the agent chat for Nearsite claims. Today they work on the Claim Process Board only.
- [ ] **Report a problem** (screenshot and note to Slack): [#12](https://github.com/Novahavens/Interactive-map/pull/12), held until the owner says merge.
- [ ] A real Google **Map ID**; optional server-only Supabase access.
