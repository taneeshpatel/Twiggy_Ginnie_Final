'use client';
import Link from 'next/link';
import clsx from 'clsx';
import { ALLERGEN_LABEL, type DishCard, formatINR } from '@twiggy/contracts';
import { FoodMark, Rating, Spice } from '@/components/ui/marks';
import type { DishGroup } from '@/lib/shop';
import { AddButton } from './add-button';
import { FavouriteDishButton } from './heart';
import { DishPhoto } from './photo';

const REASON: Record<string, string> = {
  DIET: 'Not in your diet',
  ALLERGEN: 'Has something you’re allergic to',
  RESTAURANT_CLOSED: 'Restaurant is closed',
  SOLD_OUT: 'Sold out',
  OTHER_CITY: 'Doesn’t deliver to your city',
};
export const blockedText = (d: DishCard) => d.blocked_reasons.map((r) => REASON[r] ?? r).join(' · ');

/** A dish as a menu row: the words, then the plate with its plus. */
export function DishItem({ group, showRestaurant }: { group: DishGroup; showRestaurant?: boolean }) {
  const { best, allowed } = group;
  const available = allowed.length > 0;
  return (
    <article className="grid h-full grid-cols-[minmax(0,1fr)_128px] items-center gap-3 border-b-[1.5px] border-rule py-4 @2xl:grid-cols-[minmax(0,1fr)_158px] @2xl:py-6">
      <div className={clsx(!available && 'opacity-70')}>
        <h3 className="display text-[20px] @2xl:text-[23px]">{group.name}</h3>
        {showRestaurant && <Link href={`/restaurants/${group.restaurant.restaurant_id}`} className="mt-1 block truncate font-semibold text-accent underline-offset-2 hover:underline">{group.restaurant.name}</Link>}
        <p className="mt-2 flex items-center gap-2 text-[18px] font-bold tabular-nums"><FoodMark type={best.veg_type} />{group.from !== group.to && 'From '}{formatINR(group.from)}</p>
        <p className="mt-1.5 flex flex-wrap items-center gap-x-3 text-ink-3">
          <Rating value={best.rating} />
          {showRestaurant && <span>{best.eta_minutes} min</span>}
          <Spice level={best.spice_level} />
          {best.jain_friendly && <span className="font-semibold text-leaf">Jain</span>}
        </p>
        {best.allergens.length > 0 && <p className="text-ink-3">Contains {best.allergens.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(', ')}</p>}
        {!available && <p className="mt-1 font-semibold">{blockedText(best)}</p>}
      </div>
      <div className="relative h-[116px] @2xl:h-[142px]">
        <DishPhoto name={group.name} className={clsx('size-full', !available && 'grayscale')} />
        <FavouriteDishButton group={group} className="absolute right-0 top-0" />
        {available && <AddButton group={group} />}
      </div>
    </article>
  );
}
