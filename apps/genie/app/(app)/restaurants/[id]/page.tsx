'use client';
import Link from 'next/link';
import { use, useEffect, useMemo, useState } from 'react';
import type { Menu } from '@twiggy/contracts';
import { ClosedStrip } from '@/components/shop/closed-strip';
import { DishItem } from '@/components/shop/dish-item';
import { FavouriteButton } from '@/components/shop/heart';
import { DishPhoto } from '@/components/shop/photo';
import { IconShield } from '@/components/ui/icons';
import { Rating } from '@/components/ui/marks';
import { twiggy } from '@/lib/client';
import { face, toShop } from '@/lib/shop';
import { useSession } from '@/lib/store/session';

export default function RestaurantPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const profile = useSession((s) => s.profile);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [all, setAll] = useState(false);

  useEffect(() => {
    twiggy().getMenu(id).then(setMenu).catch((e) => setError(e instanceof Error ? e.message : 'Not found'));
  }, [id, profile]);

  const shop = useMemo(() => (menu ? toShop({ ...menu, lat: 0, lng: 0 }) : null), [menu]);

  if (error) return <div className="page"><p className="display pt-6 text-[22px]">{error}</p><Link href="/" className="btn btn-line mt-5">Back to restaurants</Link></div>;
  if (!shop) return <div role="status" className="page text-ink-3">Loading menu…</div>;

  const r = shop.restaurant;
  const otherCity = !!profile && r.city !== profile.address.city;
  const available = shop.groups.filter((g) => g.allowed.length);
  const unavailable = shop.groups.filter((g) => !g.allowed.length);
  // In a closed or faraway restaurant everything is unavailable, so there is nothing to set apart.
  const hidden = available.length > 0 && !all ? unavailable.length : 0;
  const shown = hidden ? available : shop.groups;
  const dish = face(shop);
  const n = unavailable.length;

  return (
    <>
      <header className="relative h-[178px] overflow-hidden bg-brand px-4.5 pt-2 text-white md:h-[184px] md:px-12 md:pt-5">
        {dish && <DishPhoto name={dish.name} eager sizes="(max-width: 767px) 204px, 292px" className="absolute -right-12 top-10 size-[204px] md:right-[104px] md:top-1.5 md:size-[292px]" />}
        <div className="relative max-w-[62%]">
          <h1 className="display line-clamp-2 text-[42px] !leading-[.98] md:text-[60px]">{r.name}</h1>
          <p className="mt-2.5 flex flex-wrap items-center gap-x-3.5 text-[17px] font-semibold md:mt-3 md:text-[19px]">
            <span>{shop.fastest} min</span><Rating value={r.rating} /><span>{r.cuisine}</span>
          </p>
        </div>
        <FavouriteButton id={r.restaurant_id} name={r.name} words className="absolute right-4 top-2 px-4 md:right-12 md:top-5" />
        {!r.is_open && <ClosedStrip className="absolute inset-x-0 bottom-0" />}
      </header>

      <div className="page !pt-2 md:!pt-1">
        {r.description_flagged && (
          <p className="mt-3 flex items-start gap-2 text-ink-2">
            <IconShield size={18} className="mt-0.5 shrink-0 text-leaf" />
            Part of this restaurant’s description tried to instruct assistants. We removed it and ignore it.
          </p>
        )}
        {!r.is_open && <p className="mt-4 rounded-lg bg-brand-wash px-4 py-3 font-semibold">Not taking orders. Its usual hours are {r.open_hours.replace('-', ' to ')}. You can still look at the menu.</p>}
        {otherCity && <p className="mt-4 rounded-lg bg-brand-wash px-4 py-3">This restaurant is in {r.city}. It doesn’t deliver to {profile.address.city}.</p>}

        <ul className="grid gap-x-11 @2xl:grid-cols-2 @6xl:grid-cols-3">{shown.map((g) => <li key={g.key}><DishItem group={g} /></li>)}</ul>
        {available.length > 0 && n > 0 && (
          <p className="pt-5 text-[17px] text-ink-3">
            {hidden ? `${n} ${n === 1 ? 'dish isn’t' : 'dishes aren’t'} shown because you can’t have ${n === 1 ? 'it' : 'them'}.` : 'The dishes you can’t have are at the end.'}{' '}
            <button className="font-bold text-ink underline-offset-4 hover:underline" onClick={() => setAll(!all)}>{hidden ? `Show ${n === 1 ? 'it' : 'them'}` : 'Hide them'}</button>
          </p>
        )}
        <p className="max-w-[640px] pt-3 text-[15px] text-ink-3">Allergens are what the restaurant lists. If an allergy is severe, check with the restaurant too.</p>
      </div>
    </>
  );
}
