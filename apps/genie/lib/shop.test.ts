import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { expect, it } from 'vitest';
import type { StorefrontRestaurant } from '@twiggy/contracts';
import { PHOTOS } from './photos';
import { dishesOf, face, highlights, matches, photoSlug, searchShops, toShop } from './shop';

const read = (name: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../../data/twiggy_genie_v1/${name}.json`, import.meta.url)), 'utf8'));
const restaurant = read('restaurants')[0];
const dishes = read('dishes').filter((d: { restaurant_id: string }) => d.restaurant_id === restaurant.id).map((d: Record<string, unknown>) => ({
  ...d, dish_id: d.id, price_inr: d.price, eta_minutes: 20, allowed_for_you: d.veg_type === 'veg', blocked_reasons: d.veg_type === 'veg' ? [] : ['DIET'],
}));
const shop = toShop({ restaurant: { ...restaurant, restaurant_id: restaurant.id }, dishes, lat: 0, lng: 0 } as unknown as StorefrontRestaurant);

it('groups sizes of a dish and leads with what suits you', () => {
  expect(shop.groups.reduce((n, g) => n + g.options.length, 0)).toBe(dishes.length);
  const firstUnfit = shop.groups.findIndex((g) => !g.allowed.length);
  if (firstUnfit >= 0) expect(shop.groups.slice(firstUnfit).every((g) => !g.allowed.length)).toBe(true);
});
it('finds a dish by the start of its words, and only ones you can have', () => {
  expect(matches('pan tik', 'Paneer Tikka Salad')).toBe(true);
  expect(matches('ikka', 'Paneer Tikka Salad')).toBe(false);
  const name = shop.groups[0]!.name;
  const found = searchShops([shop], name, false).dishes;
  expect(found[0]!.name).toBe(name);
  expect(found.every((g) => g.allowed.length > 0)).toBe(true);
});
it('finds saved dishes by any of their sizes, once each and in the order saved', () => {
  const [a, b] = shop.groups;
  const ids = [b!.options.at(-1)!.dish_id, a!.options[0]!.dish_id, b!.options[0]!.dish_id, 'D9999'];
  expect(dishesOf([shop], ids)).toEqual([b, a]);
});
it('shows a photo on every restaurant’s card, also where nothing suits the customer', () => {
  for (const r of read('restaurants')) {
    const menu = read('dishes').filter((d: { restaurant_id: string }) => d.restaurant_id === r.id).map((d: Record<string, unknown>) => ({
      ...d, dish_id: d.id, price_inr: d.price, eta_minutes: 20, allowed_for_you: false, blocked_reasons: ['ALLERGEN'],
    }));
    const none = toShop({ restaurant: { ...r, restaurant_id: r.id }, dishes: menu, lat: 0, lng: 0 } as unknown as StorefrontRestaurant);
    expect(highlights(none)).toEqual([]);
    expect(PHOTOS[photoSlug(face(none)!.name)], r.name).toBeDefined();
  }
  expect(face(shop)).toBe(highlights(shop)[0]);
});
