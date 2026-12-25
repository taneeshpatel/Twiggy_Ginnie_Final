'use client';
import { DishItem } from '@/components/shop/dish-item';
import { CardGrid, CardGridLoading } from '@/components/shop/restaurant-browser';
import { Retry } from '@/components/ui/retry';
import { dishesOf } from '@/lib/shop';
import { useFavouriteDishes, useFavourites } from '@/lib/store/favourites';
import { useSession } from '@/lib/store/session';
import { useStorefront } from '@/lib/store/storefront';

export default function Favourites() {
  const places = useFavourites();
  const plates = useFavouriteDishes();
  const shops = useStorefront((s) => s.shops);
  const city = useSession((s) => s.profile!.address.city);
  if (!shops.length) return <div className="pt-2"><CardGridLoading /></div>;
  const dishes = dishesOf(shops, plates.ids);
  const restaurants = places.ids.map((id) => shops.find((s) => s.restaurant.restaurant_id === id)).filter((s) => !!s);
  const elsewhere = (n: number) => n > 0 && <p className="mt-4 text-[15px] text-ink-3">{n} in other cities. You see {n === 1 ? 'it' : 'them'} here when you deliver outside {city}.</p>;
  return (
    <div className="pt-2">
      <section aria-label="Favourite dishes">
        <h2 className="display text-[24px]">Dishes</h2>
        {plates.problem && !plates.ids.length ? <Retry reason={plates.problem} onRetry={plates.load} /> : !plates.ids.length && <p className="mt-2 text-[16px] text-ink-2">Tap the heart on a dish to keep it here.</p>}
        {dishes.length > 0 && <ul className="grid gap-x-11 @2xl:grid-cols-2 @6xl:grid-cols-3">{dishes.map((g) => <li key={g.key}><DishItem group={g} showRestaurant /></li>)}</ul>}
        {elsewhere(plates.ids.length - dishes.length)}
      </section>
      <section aria-label="Favourite restaurants" className="pt-9">
        <h2 className="display text-[24px]">Restaurants</h2>
        {places.problem && !places.ids.length ? <Retry reason={places.problem} onRetry={places.load} /> : !places.ids.length && <p className="mt-2 text-[16px] text-ink-2">Tap the heart on a restaurant to keep it here.</p>}
        {restaurants.length > 0 && <div className="pt-4"><CardGrid shops={restaurants} /></div>}
        {elsewhere(places.ids.length - restaurants.length)}
      </section>
    </div>
  );
}
