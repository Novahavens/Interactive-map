import BrandLogo from "@/components/BrandLogo";
import { contactSteps, statusBadge, type CockpitHome } from "@/lib/cockpit";
import { cn } from "@/lib/utils";

const TONE = {
  ok: "border-ok-line bg-ok-bg text-ok-ink",
  amber: "border-amber-line bg-amber-bg text-amber-ink",
  info: "border-line bg-surface-muted text-ink",
  bad: "border-bad-line bg-bad-bg text-bad-ink",
  muted: "border-line bg-surface-muted text-muted",
} as const;

/** A home's status pill: what the agent is waiting on, in a searcher's words. */
export function HomeBadge({ home }: { home: CockpitHome }) {
  const b = statusBadge(home.status);
  return <span className={cn("inline-flex h-5 items-center rounded-full border px-2 text-[11.5px] font-medium", TONE[b.tone])}>{b.label}</span>;
}

/** Text first, call after a reply with a number. "Now" is what the home is waiting on. A step that runs on Quo shows its logo. */
export default function ContactLadder({ home, className }: { home: CockpitHome; className?: string }) {
  const steps = contactSteps(home);
  return (
    <ol className={cn("m-0 flex list-none flex-col gap-1.5 p-0", className)} aria-label="How the landlord is being reached">
      {steps.map((s, i) => (
        <li key={s.key} aria-current={s.phase === "now" ? "step" : undefined}
            className={cn("flex items-center gap-2 text-[13px]", s.phase === "later" ? "text-muted" : "text-ink", s.phase === "now" && "font-medium")}>
          <span aria-hidden="true" className={cn(
            "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] font-bold",
            s.phase === "done" ? "border-ok-line bg-ok-bg text-ok-ink" : s.phase === "now" ? "border-ink bg-ink text-bg" : "border-line2 bg-surface text-muted",
          )}>{s.phase === "done" ? "✓" : i + 1}</span>
          <span className="min-w-0">{s.label}<span className="sr-only">{s.phase === "done" ? " (done)" : s.phase === "now" ? " (waiting on this)" : " (not yet)"}</span></span>
          {s.brand && <BrandLogo brand={s.brand} className={cn(s.phase === "later" && "opacity-60")} />}
        </li>
      ))}
    </ol>
  );
}
