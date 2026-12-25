'use client';
import clsx from 'clsx';
import { PHOTOS } from '@/lib/photos';
import { baseName, photoSlug } from '@/lib/shop';

/** An empty plate stands in for a photo that is still on its way (globals.css). Set by hand, so React draws nothing twice. */
const waitForPhoto = (el: HTMLImageElement | null) => { if (el && !el.complete) el.dataset.photo = 'waiting'; };
const showPhoto = (e: React.SyntheticEvent<HTMLImageElement>) => { if (e.currentTarget.dataset.photo) e.currentTarget.dataset.photo = 'arrived'; };

/** The dish, cut out of a representative photo; not this restaurant's own plate. Credits are on /credits. `sizes` is only for photos larger than a card's. */
export function DishPhoto({ name, className, eager, sizes = '(max-width: 575px) 110px, 210px' }: { name: string | null; className?: string; eager?: boolean; sizes?: string }) {
  const slug = name ? photoSlug(name) : '';
  if (!name || !PHOTOS[slug]) {
    return (
      <span className={clsx('grid place-items-center overflow-hidden rounded-xl bg-paper-3 p-1 text-center text-[13px] leading-tight text-ink-2', className)}>
        {name ? baseName(name) : 'No photo'}
      </span>
    );
  }
  // eslint-disable-next-line @next/next/no-img-element -- already sized and compressed; no image server needed
  return <img ref={waitForPhoto} onLoad={showPhoto} sizes={sizes} srcSet={`/dishes/360/${slug}.webp 360w, /dishes/${slug}.webp 720w`} src={`/dishes/${slug}.webp`} alt={baseName(name)} width={720} height={720} loading={eager ? 'eager' : 'lazy'} decoding="async" className={clsx('object-contain drop-shadow-[0_7px_6px_rgba(36,22,15,.26)]', className)} />;
}
