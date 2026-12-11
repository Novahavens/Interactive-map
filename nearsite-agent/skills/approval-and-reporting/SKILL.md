---
name: approval-and-reporting
description: Builds the Slack approval card that goes to the approver in config (William) when claims are ready to submit on Nearsite ("claims ready to submit on Nearsite" with a summary and Approve, Hold, Reject), tracks the approval, and writes the status report for each run and the monitor. Use this whenever claims are ready for approval, someone asks who has approved, wants a status or summary of claims, or asks what the agent did.
---

# Approval and reporting

## The approval card

1. Gather every home that passed the checker for this batch, grouped by claim.
2. Build the card: `ns.py slack-card --batch-id <id> --items items.json` where each item is `{"claim": {...}, "homes": [full home records]}` (the card works out each home's quote and checker result itself). Keep the output: it prints the batch id and each home's digest, and the submit steps need both (`--batch-items`).
3. The card goes to the approvers listed in config `approvals.nearsite_required`: William only, since the owner's call on 2 Dec 2026. Names and Slack ids live in the private settings file. Post it only with `ns.py slack-post --card card.json`, which posts as the Nova Havens Claims app to `approvals.slack_channel`, and only when `slack_posts` is live. Never post the card through a Slack connector: Slack sends a button press to the app that posted the card, so William's press would never reach the handler (the gate refuses it). Otherwise save `slack_card.json` in the run folder.
4. Approvals are recorded by the Slack button handler (`handlers/slack-approvals`, a Supabase Edge Function) into `agent_approvals`, one row per press with person, action and batch id. The agent never writes that table; the gate blocks it.
5. Submit unlocks only when `approvals_complete` says every approver in `approvals.nearsite_required` approved on the same batch; today that is William's Approve alone. A press from anyone else is refused by the handler and never counts. The latest press per person counts, so a Hold after an Approve takes it back.

## Reports

- Per run: the shape in the orchestrator's `references/report.md`.
- After a submit: one line per proposal with request, address, per-day rate and markup, and the Nearsite proposal link if the page shows one.
- Monitor (new claims): a new claim lands on the All Claims board in New and as a badge on the map's Claims tab. Urgent claims (Nearsite closes within 48 hours) also go to the person on the claim. Wording, not a wall of text.

Write numbers as people use them: "$176.59 a day ($5,298 a month), our margin $1,800 a month" (example numbers).
