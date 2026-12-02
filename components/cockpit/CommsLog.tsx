import BrandLogo from "@/components/BrandLogo";
import { commsLines, type CommsRow } from "@/lib/cockpit";
import { cn } from "@/lib/utils";

const fmt = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

/**
 * Every text, site message, reply, call and approval on the claim, oldest first. Read-only.
 * Quo texts and Sona's calls carry Quo's logo; a site message carries its listing site's (from `homeSources`).
 */
export default function CommsLog({ rows, homeTitles, homeSources, className }: {
  rows: CommsRow[];
  homeTitles: Record<string, string>;
  /** Home key → where the home came from ("zillow", "furnished_finder", …). */
  homeSources?: Record<string, string>;
  className?: string;
}) {
  const lines = commsLines(rows, homeTitles, homeSources);
  if (!lines.length) return <p className={cn("m-0 text-[13px] text-muted", className)}>Nothing yet. Texts, replies and calls show here as they happen.</p>;
  return (
    <ol className={cn("m-0 flex list-none flex-col gap-3 p-0", className)} aria-label="Comms log">
      {lines.map((l, i) => (
        <li key={i} className="grid grid-cols-[72px_minmax(0,1fr)] gap-2">
          <time dateTime={l.at} className="pt-px text-[11.5px] tabular-nums text-muted">{fmt(l.at)}</time>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[12.5px] font-medium">
              <span className="min-w-0">{l.who}</span>
              {l.brand && <BrandLogo brand={l.brand} className="font-normal text-muted" />}
            </div>
            <div className="text-[13px]">{l.summary}</div>
            {l.text && (
              <p className={cn("m-0 mt-1 whitespace-pre-wrap break-words rounded-md border px-2.5 py-1.5 text-[12.5px]",
                               l.incoming ? "border-line bg-surface-muted" : "border-line bg-surface")}>{l.text}</p>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
