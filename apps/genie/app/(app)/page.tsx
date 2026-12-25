'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useMemo } from 'react';
import { formatINR } from '@twiggy/contracts';
import { AddButton } from '@/components/shop/add-button';
import { DishPhoto } from '@/components/shop/photo';
import { CardGridLoading, RestaurantBrowser } from '@/components/shop/restaurant-browser';
import { cravings, dishesOf, reorderable } from '@/lib/shop';
import { useFavouriteDishes } from '@/lib/store/favourites';
import { useOrders } from '@/lib/store/orders';
import { useSession } from '@/lib/store/session';
import { useShop } from '@/lib/store/shop';
import { useStorefront } from '@/lib/store/storefront';

export default function Home() {
  const city = useSession((s) => s.profile!.address.city);
  const { shops, error } = useStorefront();
  const orders = useOrders((s) => s.byId);
  const reorder = useShop((s) => s.reorder);
  const router = useRouter();

  const again = useMemo(() => reorderable(Object.values(orders), city).slice(0, 6), [orders, city]);
  const loved = useFavouriteDishes((s) => s.ids);
  const favourites = useMemo(() => dishesOf(shops, loved).filter((g) => g.allowed.length).slice(0, 12), [shops, loved]);
  const names = useMemo(() => cravings(shops, 8), [shops]);

  return (
    <>
      <h1 className="sr-only">Food near you</h1>
      {names.length > 0 && (
        // The orange ends behind the plates, so they stand half on it.
        <nav aria-label="Popular dishes" className="shelf gap-3 bg-[linear-gradient(var(--color-brand)_52px,#fff_52px)] px-4.5 md:gap-[18px] md:bg-[linear-gradient(var(--color-brand)_66px,#fff_66px)] md:px-12">
          {names.map((n) => (
            <Link key={n} href={`/search?q=${encodeURIComponent(n)}`} className="group w-[104px] min-w-[104px] flex-1 snap-start pb-1 text-center md:min-w-[124px]">
              <DishPhoto name={n} eager className="h-[92px] w-full transition-transform duration-200 group-hover:-translate-y-1 md:h-[126px]" />
              <span className="mt-2 block font-semibold leading-tight group-hover:text-accent md:text-[16.5px]">{n}</span>
            </Link>
          ))}
        </nav>
      )}
      {!shops.length && !error && (
        <div aria-hidden className="shelf gap-3 bg-[linear-gradient(var(--color-brand)_52px,#fff_52px)] px-4.5 md:gap-[18px] md:bg-[linear-gradient(var(--color-brand)_66px,#fff_66px)] md:px-12">
          {Array.from({ length: 8 }, (_, i) => (
            <div key={i} className="w-[104px] min-w-[104px] flex-1 pb-1 md:min-w-[124px]">
              <div className="mx-auto size-[92px] rounded-full bg-paper-3 md:size-[126px]" />
              <div className="mx-auto mb-7 mt-3 md:mb-2 h-3.5 w-3/4 rounded-full bg-paper-3" />
            </div>
          ))}
        </div>
      )}
      <div className="page md:!pt-5">
        {shops.length === 0 ? <CardGridLoading title="Restaurants near you" /> : (
          <>
            {again.length > 0 && (
              <section className="pb-7">
                <h2 className="display text-[24px] md:text-[28px]">Order again</h2>
                <ul className="shelf -mx-4.5 mt-3.5 gap-3 px-4.5 md:-mx-12 md:px-12">
                  {again.map((o) => (
                    <li key={o.order_id} className="flex w-[370px] max-w-[86vw] shrink-0 snap-start items-center gap-3.5 rounded-xl bg-paper-2 p-3.5">
                      <DishPhoto name={o.items[0]!.name} className="size-[68px] shrink-0" />
                      <div className="min-w-0 flex-1">
                        <h3 className="display truncate text-[19px]">{o.restaurant.name}</h3>
                        <p className="truncate text-ink-3">{o.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}</p>
                      </div>
                      <button aria-label={`Reorder from ${o.restaurant.name}, ${formatINR(o.total_inr)}`} className="btn btn-brand btn-sm" onClick={async () => { if (await reorder(o)) router.push('/cart'); }}>{formatINR(o.total_inr)}</button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {favourites.length > 0 && (
              <section className="pb-7">
                <div className="flex items-baseline justify-between gap-4">
                  <h2 className="display text-[24px] md:text-[28px]">Your favourite dishes</h2>
                  <Link href="/settings/favourites" className="shrink-0 font-bold text-accent hover:underline">See all</Link>
                </div>
                <ul className="shelf -mx-4.5 mt-3.5 gap-3 px-4.5 md:-mx-12 md:px-12">
                  {favourites.map((g) => (
                    <li key={g.key} className="flex w-[330px] max-w-[86vw] shrink-0 snap-start items-center gap-3 rounded-xl bg-paper-2 p-3.5">
                      <div className="min-w-0 flex-1">
                        <h3 className="display truncate text-[19px]">{g.name}</h3>
                        <Link href={`/restaurants/${g.restaurant.restaurant_id}`} className="block truncate text-ink-3 hover:underline">{g.restaurant.name}</Link>
                        <p className="mt-0.5 font-bold tabular-nums">{g.from !== g.to && 'From '}{formatINR(g.from)}</p>
                      </div>
                      <div className="relative h-[84px] w-[112px] shrink-0"><DishPhoto name={g.name} className="size-full" /><AddButton group={g} /></div>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <RestaurantBrowser shops={shops} title="Restaurants near you" />
          </>
        )}
      </div>
    </>
  );
}
