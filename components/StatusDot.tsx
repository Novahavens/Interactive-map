import { PIN_LOOK, type PinStatus } from "@/lib/status";

/** The one dot used everywhere (pins, list rows, panel, legend): colour plus its own shape. */
export function StatusDot({ status, className }: { status: PinStatus; className?: string }) {
  const s = PIN_LOOK[status];
  return <span role="img" aria-label={s.label} className={`nh-dot nh-dot--${s.shape} ${className ?? ""}`} style={{ background: s.color }} />;
}
