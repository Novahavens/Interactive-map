import { BrandLabel } from "@/components/BrandLogo";
import { approvalState, byRank, ratePerDayText, submitRoute, type CockpitResponse } from "@/lib/cockpit";
import { cn } from "@/lib/utils";

/**
 * Every claim needs a yes from each approver in APPROVERS (William, in Slack). Read-only here: the map shows which
 * homes are up for approval (those that passed the checker, each with its rate to the family when the agent holds
 * one), where the approval stands and where the options go once it is in. Nothing is approved or submitted from the map.
 */
export default function ApprovalPanel({ data, className }: { data: CockpitResponse; className?: string }) {
  const a = approvalState(data.approvals);
  const homes = byRank(data.homes.filter((h) => h.status === "ready"));
  const ready = homes.length;
  return (
    <div className={cn("flex flex-col gap-2 rounded-lg border border-line bg-surface p-3", className)} data-approval={a.allApproved ? "approved" : "waiting"}>
      {/* In the map's narrow rail the route drops under the heading instead of squeezing it onto two lines. */}
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <span className="nh-eyebrow whitespace-nowrap">Approve and submit</span>
        {/* "Nearsite proposal" shows Nearsite's logo in place of the name. */}
        <span className="inline-flex items-center gap-1 text-[12px] text-muted" data-submit-route="">
          <BrandLabel text={submitRoute(data.source ?? "")} size={16} />
        </span>
      </div>
      {ready > 0 && (
        <ol aria-label="Homes to approve" className="m-0 flex list-none flex-col gap-1 border-b border-line p-0 pb-2">
          {homes.map((h) => (
            <li key={h.homeKey} className="flex items-baseline justify-between gap-2 text-[13px]">
              <span className="min-w-0 break-words">{h.title}</span>
              {h.fit?.ratePerDay !== undefined && <span className="shrink-0 whitespace-nowrap tabular-nums text-muted">{ratePerDayText(h.fit.ratePerDay)}</span>}
            </li>
          ))}
        </ol>
      )}
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {a.rows.map((r) => (
          <li key={r.key} className="flex items-center justify-between gap-2 text-[13px]">
            <span>{r.name}</span>
            <span className={cn("inline-flex h-5 items-center rounded-full border px-2 text-[11.5px] font-medium",
              r.value === "approved" ? "border-ok-line bg-ok-bg text-ok-ink" : r.value === "waiting" ? "border-line bg-surface-muted text-muted" : "border-amber-line bg-amber-bg text-amber-ink")}>
              {r.value === "approved" ? "Approved" : r.value === "waiting" ? "Waiting" : r.value === "hold" ? "On hold" : "Rejected"}
            </span>
          </li>
        ))}
      </ul>
      <p className="m-0 text-[12.5px] text-muted">
        {ready ? `${ready} home${ready === 1 ? "" : "s"} passed the checker. ` : "No home has passed the checker yet. "}
        {a.allApproved ? `${a.line}: the agent submits next.` : `${a.line}. Approvals happen in Slack.`}
      </p>
    </div>
  );
}
