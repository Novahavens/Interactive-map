# CLAUDE.md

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
- GitHub here: GraphQL gh commands blocked, use gh api REST; shallow clone needs explicit refspecs
- Commit trailer is only the Claude-Session line; PRs opened as drafts against main or the branch they stack on
- Another chat holds unpushed agent pieces (comms and assignment tables, batch Send all extension); check repo before assuming a table or message type exists
- TinyFish runs need a saved sign-in profile; owner signs in on TinyFish setup page, passwords never in chat
- Handoff save replaces the learnings block: carry every existing rule and decision over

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
- Decision: approver is sole sign-off; approver list is config, never hard-coded — Reason: owner removed second gatekeeper
- Decision: one per-claim Search furnished homes switch gates search and landlord contact, stored in Supabase and shown on map, not Monday — Reason: a person decides when work starts; new build does not touch Monday
- Decision: outreach texts and AI calls use the approver's Quo line; number only in private overlay — Reason: owner direction; repo is public
- Decision: scoring weights come from history of closed claims; agent stays off until reviewer signs off the rubric — Reason: evidence over opinion
- Decision: business figures live in private artifacts, never in repo, commits or PR text — Reason: repo is public
- Decision: cockpit feature must be named in MAP_FEATURES; all leaves it off; agentGraph and cockpit both kept — Reason: no accidental go-live
- Decision: cockpit read uses assignment and comms tables only when they exist — Reason: their migration is not in this repo yet
- Decision: TinyFish only for Nearsite submit (homes first, then proposal with homes attached); listing-site messages stay with Send all extension from searcher's own account — Reason: no unattended sends from personal accounts
- Decision: n8n removals are unpublish + archive, never hard delete — Reason: restorable

<!-- handoff:learnings:end -->
