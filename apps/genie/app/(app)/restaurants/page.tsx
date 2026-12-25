'use client';
import { CardGridLoading, RestaurantBrowser } from '@/components/shop/restaurant-browser';
import { useSession } from '@/lib/store/session';
import { useStorefront } from '@/lib/store/storefront';

export default function Restaurants() {
  const { shops } = useStorefront();
  const city = useSession((s) => s.profile!.address.city);
  return <div className="page">{shops.length ? <RestaurantBrowser shops={shops} title={`Restaurants in ${city}`} as="h1" /> : <CardGridLoading title={`Restaurants in ${city}`} />}</div>;
}
