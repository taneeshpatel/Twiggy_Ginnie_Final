import clsx from 'clsx';
import type { VegType } from '@twiggy/contracts';

/**
 * Food-type mark in the style of the FSSAI symbols printed on Indian packaging:
 * a square outline with a dot (veg, green), a triangle (non-veg, brown), and
 * an egg variant in ochre.
 */
export function FoodMark({ type, className }: { type: VegType; className?: string }) {
  const color = type === 'veg' ? 'var(--color-leaf)' : type === 'egg' ? 'var(--color-egg)' : 'var(--color-meat)';
  const label = type === 'veg' ? 'Vegetarian' : type === 'egg' ? 'Contains egg' : 'Non-vegetarian';
  return (
    <svg width="15" height="15" viewBox="0 0 13 13" role="img" aria-label={label} className={clsx('shrink-0', className)}>
      <title>{label}</title>
      <rect x="0.75" y="0.75" width="11.5" height="11.5" rx="1.5" fill="none" stroke={color} strokeWidth="1.3" />
      {type === 'nonveg' ? <path d="M6.5 3.3 9.6 9H3.4z" fill={color} /> : <circle cx="6.5" cy="6.5" r="2.7" fill={color} />}
    </svg>
  );
}

const HEAT = ['', 'Mild', 'Mild', 'Medium', 'Hot', 'Very hot'];

/** How spicy, in a word. Nothing for a dish without spice. */
export function Spice({ level }: { level: number }) {
  return HEAT[level] ? <span title={`Spice ${level} of 5`}>{HEAT[level]}</span> : null;
}

/** Dishes and restaurants added by a partner have no rating yet. */
export function Rating({ value }: { value: number }) {
  if (!value) return <span className="font-semibold">New</span>;
  return (
    <span className="inline-flex items-center gap-1 tabular-nums">
      <svg width="13" height="13" viewBox="0 0 16 16" aria-hidden><path fill="currentColor" d="m8 1 2.1 4.6 5 .5-3.8 3.4 1.1 4.9L8 11.9l-4.4 2.5 1.1-4.9L.9 6.1l5-.5z" /></svg>
      {value.toFixed(1)}
    </span>
  );
}

/** A curry-leaf twig: Twiggy's mark, and Genie's. */
export function Twig({ className, size = 24 }: { className?: string; size?: number }) {
  return (
    <svg width={(size * 20) / 24} height={size} viewBox="0 0 20 24" aria-hidden className={className}>
      <path d="M10 23V6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" fill="none" />
      <path fill="currentColor" d="M10 8c-2.6-1.8-2.6-5 0-7.5 2.6 2.5 2.6 5.7 0 7.5ZM9.2 14C5.8 14.3 3 12.3 2 8.8c3.6-.3 6.4 1.7 7.2 5.2ZM10.8 14c.8-3.5 3.6-5.5 7.2-5.2-1 3.5-3.8 5.5-7.2 5.2ZM9.2 20.2c-3 .2-5.4-1.5-6.3-4.5 3.2-.2 5.6 1.5 6.3 4.5ZM10.8 20.2c.7-3 3.1-4.7 6.3-4.5-.9 3-3.3 4.7-6.3 4.5Z" />
    </svg>
  );
}

/** White, for the orange bar; `onLight` is orange, for white pages. */
export function Wordmark({ onLight, className }: { onLight?: boolean; className?: string }) {
  return (
    <span className={clsx('inline-flex items-center gap-1.5', onLight ? 'text-brand' : 'text-white', className)}>
      <Twig size={26} />
      <span className="display text-[25px] md:text-[29px]">Twiggy</span>
    </span>
  );
}
