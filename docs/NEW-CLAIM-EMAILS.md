# New-claim emails for corporate Nearsite claims

Status: **live since 11 Dec 2026, 15:21 UTC.** Notify version 50ecabc6, database version 20261211152116.

## The problem

Louise uses the new-claim emails in the claims inbox to spot new Nearsite work. On 9 Dec she saw many new claims on Nearsite but few emails.

The cause: only **insurance** claims were ever emailed. **Corporate** claims were always marked "no email needed". On 9 Dec, 16 of 43 new claims were corporate.

The insurance emails were working: each was sent within about 2 minutes of the claim being seen.

## The change

1. **Corporate claims are emailed.** A new corporate claim sends an email to the **claims inbox only**. It does not go to William and does not post in Slack. Insurance claims still go to William, with the claims inbox on copy.
2. **One email per claim.** Before, more than 3 claims in one 10-minute check became one summary email. Now every claim gets its own email.
3. **The subject says the type**: "New insurance request #…" or "New corporate request #…".
4. **Old corporate claims are not emailed.** Only claims first seen after the change.

## Where it lives

- **Database** (`supabase/migrations/20261211d_corporate_claim_emails.sql`):
  - `nearsite_ingest` queues new corporate claims for an email.
  - `nearsite_notify_payload` adds the claim type and sends corporate claims to the claims inbox (taken from the `default_am` setting).
  - `nearsite_config.digest_threshold` goes from 3 to 100.
- **n8n "Nearsite · 04 Notify"**:
  - "Compose messages" uses each claim's own recipient and names the type.
  - "Email William" takes the copy address from the message when one is set, so corporate claims get no copy.
  - The change is built on the live version, not on the older unpublished draft.

## Order to go live

1. Publish the Notify change first. With the old workflow, a corporate claim at the front of a batch would pull that batch's insurance claims to the claims inbox.
2. Then apply the database file.
3. Check the next real run: one corporate claim should reach the claims inbox, and one insurance claim should reach William with the copy.

## Tests done

- The database change was run on the live database inside a transaction that rolled back:
  - A recent corporate claim was addressed to the claims inbox with no Slack.
  - A recent insurance claim was addressed to William with Slack.
  - The ingest rule was changed and the summary setting read 100.
- Afterwards both functions matched their original fingerprints, the summary setting was still 3, and no backup rows remained.
- The new Notify code was run against sample insurance, corporate and no-match corporate claims, live and in preview. Each went to the right recipient with the right subject.

## Undo

- Set `nearsite_config.digest_threshold` back to `3`.
- Restore `nearsite_ingest` and `nearsite_notify_payload` from `nearsite_fn_backup` (reason "before corporate claim emails").
- Republish the previous Notify version.
