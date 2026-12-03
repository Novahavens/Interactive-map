import { brandIcon, brandKeepsName, brandName, splitBrand, type Brand } from "@/lib/brand";
import { cn } from "@/lib/utils";

interface Props {
  brand: Brand;
  /** Nearsite only: the wordmark (the N with its pin, then NEARSITE) or, for tight spots, the N on its own. */
  variant?: "wordmark" | "mark";
  /** Height in px. The colour icons are square: 14 to 16 in a chip. */
  size?: number;
  /** Print the name after the logo. On by default for Furnished Finder only; the logo is then decoration. */
  withName?: boolean;
  /** The words next to it already name the brand: keep the logo out of the accessible name. */
  decorative?: boolean;
  /** Hover text when the logo stands in a chip that has more to say. The brand's name otherwise. */
  title?: string;
  className?: string;
}

/**
 * A company's own logo where its name used to be printed: Nearsite, Zillow, Furnished Finder, Quo.
 * It keeps the name for screen readers and on hover, so a button or tab that shows only the logo is still
 * called "Nearsite", "Zillow" or "Quo".
 */
export default function BrandLogo({ brand, variant = "wordmark", size = 14, withName = brandKeepsName(brand), decorative = false, title, className }: Props) {
  const name = brandName(brand);
  const silent = decorative || withName;
  const hover = title ?? (silent ? undefined : name);
  const icon = brandIcon(brand);
  const logo = icon ? (
    // A small PNG from public/logos drawn at 14 to 16 px, so no next/image.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={icon}
      alt={silent ? "" : name}
      title={hover}
      aria-hidden={silent || undefined}
      width={size}
      height={size}
      data-brand={brand}
      className={cn("nh-brand", !withName && className)}
    />
  ) : (
    <Nearsite variant={variant} size={size} silent={silent} title={hover} className={cn("nh-brand", !withName && className)} />
  );
  if (!withName) return logo;
  return (
    <span className={cn("nh-brand-named", className)}>
      {logo}
      {name}
    </span>
  );
}

/**
 * A label that names a brand, with the logo standing where the name was: "Open on Zillow", "Nearsite proposal".
 * A label that names none is printed as it is. Screen readers hear the same words either way.
 */
export function BrandLabel({ text, size, variant }: { text: string; size?: number; variant?: Props["variant"] }) {
  const parts = splitBrand(text);
  if (!parts) return <>{text}</>;
  return (
    <>
      {parts.before}
      <BrandLogo brand={parts.brand} size={size} variant={variant} />
      {parts.after}
    </>
  );
}

const NEARSITE_VIEW = { wordmark: "22.3 54.15 120.4 26.65", mark: "22.3 54.15 25.4 26.65" } as const;
const NEARSITE_RATIO = { wordmark: 120.4 / 26.65, mark: 25.4 / 26.65 } as const;

/**
 * Nearsite's logo (the shapes of public/logos/nearsite.svg), drawn inline in the text colour. It is one colour:
 * as an image it would be black on the dark theme's near-black surface.
 */
function Nearsite({ variant, size, silent, title, className }: { variant: "wordmark" | "mark"; size: number; silent: boolean; title?: string; className?: string }) {
  const width = Math.round(size * NEARSITE_RATIO[variant] * 10) / 10;
  return (
    <svg
      viewBox={NEARSITE_VIEW[variant]}
      width={width}
      height={size}
      // Also as a style: tabs and menus size any svg inside them to 16 px square, which would squash the wordmark.
      style={{ width, height: size }}
      fill="currentColor"
      role={silent ? undefined : "img"}
      aria-label={silent ? undefined : "Nearsite"}
      aria-hidden={silent || undefined}
      data-brand="nearsite"
      className={className}
    >
      {title && <title>{title}</title>}
      {/* The N and its map pin. */}
      <polygon points="24,54.2 22.3,54.2 22.3,80.4 27.5,80.4 27.5,64.9 42.4,80.8 44.2,80.8 44.2,75.5 38.9,70" />
      <path d="M41.8,55.2c-1.3,1.3-1.3,3.5,0,4.8l2.4,2.4l2.4-2.4c1.3-1.3,1.3-3.5,0-4.8C45.3,53.8,43.1,53.8,41.8,55.2z M45.3,58.7c-0.6,0.6-1.6,0.6-2.2,0s-0.6-1.6,0-2.2c0.6-0.6,1.6-0.6,2.2,0C45.9,57.1,45.9,58.1,45.3,58.7z" />
      {variant === "wordmark" && (
        <>
          <polygon points="64.6,72.2 56.9,61.8 55.2,61.8 55.2,75.2 56.9,75.2 56.9,64.5 64.7,75.2 66.3,75.2 66.3,61.8 64.6,61.8" />
          <polygon points="69.4,75.2 78.1,75.2 78.1,73.7 71,73.7 71,69.1 78,69.1 78,67.6 71,67.6 71,63.3 78.1,63.3 78.1,61.8 69.4,61.8" />
          <path d="M84.8,61.8l-5.4,13.3h1.9l1.2-3h6.6l1.2,3h1.9l-5.4-13.3H84.8z M82.9,70.7l2.8-7.2l2.8,7.2H82.9z" />
          <path d="M103.5,65.8c0-2.5-1.8-4-4.2-4h-5.4v13.3h1.7v-5.3h2.7l3.4,5.3h2l-3.6-5.4C101.8,69.6,103.5,68.2,103.5,65.8z M95.6,68.4v-5.1h3.5c1.6,0,2.7,1,2.7,2.5c0,1.5-1.1,2.6-2.7,2.6H95.6z" />
          <path d="M107.4,65.2c0-1.3,1.2-2.1,2.7-2.1c1.5,0,2.9,0.5,3.9,1.6l1-1.2c-1.1-1.2-2.7-1.9-4.7-1.9c-2.6,0-4.6,1.5-4.6,3.7c0,4.8,7.9,2.8,7.9,6.3c0,1-0.8,2.3-3.1,2.3c-1.9,0-3.3-0.9-4.2-1.9l-1,1.3c1.1,1.2,2.8,2.1,5.1,2.1c3.6,0,4.9-2,4.9-3.9C115.3,66.5,107.4,68.2,107.4,65.2z" />
          <rect x="117.8" y="61.8" width="1.7" height="13.3" />
          <polygon points="121.7,63.3 125.9,63.3 125.9,75.2 127.6,75.2 127.6,63.3 131.8,63.3 131.8,61.8 121.7,61.8" />
          <polygon points="142.7,63.3 142.7,61.8 134,61.8 134,75.2 142.7,75.2 142.7,73.7 135.6,73.7 135.6,69.1 142.6,69.1 142.6,67.6 135.6,67.6 135.6,63.3" />
        </>
      )}
    </svg>
  );
}
