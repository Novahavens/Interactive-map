# AGENTS.md

<!-- handoff:learnings:begin -->
## Session Learnings (auto-updated by handoff)

### Implicit Rules
- Stack: Next.js 15 App Router on Vercel, project prj_zSihjixsFypaSv342c7Z9jBVKO6K, team nova-havens, prod nova-havens-map.vercel.app
- Supabase project nmandvqfuwvqxeabptjd. MAP_EDIT_SECRET equals sync_config MAP_EDIT_KEY (values never in docs)
- Monday boards: Nearsite Claims 18438016194, Claim Process 9030696652, PROPERTY DATABASE 18415735059 (Last Contact Date col date_mm5yh71z); never touch hand-added Monday options
- Quo API version 2026-03-30; QUO_TIMEZONE default America/Chicago
- n8n Cloud runs the Nearsite workflows (instance address lives in env, not in this public repo). Check a workflow's draft against its live version before publishing: unpublished draft edits ship too
- Repo is public: no secrets or internal findings in commits; commits and PR text name no model
- Replies to the user: short, plain words, no jargon
- PR #12 stays draft; merge only on explicit user word

### Key Decisions
- Decision: Standard Webhooks signature check, keys in sync_config QUO_WEBHOOK_KEYS — Reason: rotate without deploy
- Decision: modes shadow/live/off in sync_config, 5s cache, QUO_LIVE_USERS pilot list — Reason: instant kill switch
- Decision: answered calls + any text move date; notes one per property/day/slot (call:<id> per answered call) — Reason: avoid Monday spam
- Decision: claim note before posting; timeout/5xx keeps claim; partial failure returns 503 — Reason: Quo retries 8x/27h, never double-post
- Decision: smart pick = active-claim properties else up to 5; summary goes to named street else smart pick — Reason: shared owner numbers
- Decision: Owner said rule-based, no AI model; contradictory facts dropped — Reason: predictable, cheap
- Decision: Update Monday prefills Edit form, saves via existing edit route with source quo_call — Reason: reuse audited path
- Decision: all DB writes via SECURITY DEFINER RPCs gated by listing_edit_key_ok(MAP_EDIT_KEY) — Reason: app holds only publishable key
- Decision: landlord replies via paste-in box, not phone matching — Reason: Furnished Finder listings have no phones; replies arrive via Furnished Finder messaging
- Decision: repeated street in a landlord reply uses the first mention with a zip or city plus state — Reason: keeping the last mention lost the place
- Decision: all live switches off (MAP_FEATURES unset in prod, claims agent switches off) — Reason: staged rollout, kill switches
- Decision: the map (cockpit) is the team's tool, not the Monday Search Chat panel or the Slack agent; approvals stay in Slack — Reason: user direction
- Decision: while n8n scheduled runs were blocked (from 28 Nov 2026), the Nearsite orchestrator ran by hand every 30 min — Reason: claims must keep flowing; re-publishing did not revive schedules, the block was account-level
- Decision: polling jobs cut to every 15 min (Slack follow-ups from 5, property images from 1); Prospect CRM job left at 5 min — Reason: reduce run usage; the CRM job's draft holds unpublished changes

<!-- handoff:learnings:end -->
