'use client';
import Link from 'next/link';
import clsx from 'clsx';
import { formatINR } from '@twiggy/contracts';
import { Rating } from '@/components/ui/marks';
import { type DishGroup, type Shop, face } from '@/lib/shop';
import { FavouriteButton } from './heart';
import { ClosedStrip } from './closed-strip';
import { DishPhoto } from './photo';

/** What decides between restaurants: one dish, the lowest price, the time, the rating and the cuisine. */
export function RestaurantCard({ shop, test, eager }: { shop: Shop; test?: (g: DishGroup) => boolean; eager?: boolean }) {
  const r = shop.restaurant;
  const dish = face(shop, test);
  return (
    <article className="group relative grid grid-cols-[124px_1fr] items-center gap-3.5 @xl:block">
      <div className="relative h-[104px] overflow-hidden rounded-[20px] bg-paper-3 @xl:h-[172px] @xl:rounded-xl">
        {dish && <DishPhoto name={dish.name} eager={eager} className={clsx('absolute -bottom-3 -right-2.5 h-[106px] w-[122px] object-right-bottom transition-transform duration-200 group-hover:scale-[1.03] @xl:-bottom-[26px] @xl:-right-3.5 @xl:h-[190px] @xl:w-[210px]', !r.is_open && 'grayscale')} />}
        <p className="absolute bottom-3.5 left-[18px] hidden font-semibold leading-[1.15] @xl:block">From<b className="block text-[25px] font-extrabold tabular-nums">{formatINR(shop.from)}</b></p>
        {!r.is_open && <ClosedStrip className="absolute inset-x-0 top-1/2 -translate-y-1/2" />}
      </div>
      <div className="min-w-0 pr-12 @xl:pr-0">
        <h3 className="display truncate text-[20px] @xl:mt-3">
          <Link href={`/restaurants/${r.restaurant_id}`} className="after:absolute after:inset-0 after:rounded-xl group-hover:text-accent">{r.name}</Link>
        </h3>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 text-ink-3">
          <b className="tabular-nums text-ink">{shop.fastest} min</b>
          <b className="text-ink"><Rating value={r.rating} /></b>
          <span className="max-@xl:w-full">{r.cuisine}<span className="tabular-nums @xl:hidden">, from {formatINR(shop.from)}</span></span>
        </p>
        {!r.is_open && <p className="font-semibold">Not taking orders</p>}
        {!shop.hasFit && <p className="text-ink-2">Nothing here fits your profile</p>}
      </div>
      <FavouriteButton id={r.restaurant_id} name={r.name} className="absolute right-0 top-1/2 z-10 -translate-y-1/2 @xl:left-3 @xl:right-auto @xl:top-3 @xl:translate-y-0" />
    </article>
  );
}
