import type { City, DishCard, Order, RestaurantCard, StorefrontRestaurant } from '@twiggy/contracts';
import { PHOTOS } from './photos';

/** "Masala Dosa (Large)" is the Large option of "Masala Dosa". The dataset only uses these four suffixes. */
const OPTION = / \((Regular|Large|Special|Combo)\)$/;
export const baseName = (name: string) => name.replace(OPTION, '');
export const optionName = (name: string) => OPTION.exec(name)?.[1] ?? 'Standard';
export const photoSlug = (name: string) => baseName(name).toLowerCase().replace(/[^a-z]+/g, '-').replace(/^-|-$/g, '');

/** One dish on a menu, with every option the restaurant lists for it. */
export interface DishGroup {
  key: string;
  name: string;
  restaurant: RestaurantCard;
  /** Options you can have first, then cheapest, then best rated. */
  options: DishCard[];
  /** The options you can have. Empty when none suits you. */
  allowed: DishCard[];
  /** What the menu row shows: the best option you can have, or the best one overall. */
  best: DishCard;
  from: number;
  to: number;
}

const byRating = (a: DishCard, b: DishCard) => b.rating - a.rating || a.price_inr - b.price_inr;

export function groupDishes(restaurant: RestaurantCard, dishes: DishCard[]): DishGroup[] {
  const groups = new Map<string, DishCard[]>();
  for (const d of dishes) groups.set(baseName(d.name), [...(groups.get(baseName(d.name)) ?? []), d]);
  return [...groups].map(([name, list]) => {
    const options = [...list].sort((a, b) => Number(b.allowed_for_you) - Number(a.allowed_for_you) || a.price_inr - b.price_inr || b.rating - a.rating);
    const allowed = options.filter((d) => d.allowed_for_you);
    const shown = allowed.length ? allowed : options;
    const prices = shown.map((d) => d.price_inr);
    return {
      key: `${restaurant.restaurant_id}:${name}`, name, restaurant, options, allowed,
      best: [...shown].sort(byRating)[0]!, from: Math.min(...prices), to: Math.max(...prices),
    };
  }).sort((a, b) => Number(b.allowed.length > 0) - Number(a.allowed.length > 0) || byRating(a.best, b.best));
}

/** What a restaurant card shows, worked out from the dishes that suit this customer. */
export interface Shop {
  restaurant: RestaurantCard;
  lat: number;
  lng: number;
  groups: DishGroup[];
  from: number;
  to: number;
  fastest: number;
  slowest: number;
  hasFit: boolean;
}

/** The dishes with these ids, in the same order. Another city's are not on these menus. */
export function dishesOf(shops: Shop[], ids: string[]): DishGroup[] {
  const all = new Map(shops.flatMap((s) => s.groups.flatMap((g) => g.options.map((o) => [o.dish_id, g] as const))));
  return [...new Set(ids.map((id) => all.get(id)).filter((g) => !!g))];
}

export function toShop(entry: StorefrontRestaurant): Shop {
  const { restaurant, dishes, lat, lng } = entry;
  const groups = groupDishes(restaurant, dishes);
  // A closed restaurant blocks every dish, but its prices and times still describe it.
  const fits = dishes.filter((d) => !d.blocked_reasons.some((r) => r === 'DIET' || r === 'ALLERGEN'));
  const shown = fits.length ? fits : dishes;
  return {
    restaurant, lat, lng, groups, hasFit: fits.length > 0,
    from: Math.min(...shown.map((d) => d.price_inr)), to: Math.max(...shown.map((d) => d.price_inr)),
    fastest: Math.min(...shown.map((d) => d.eta_minutes)), slowest: Math.max(...shown.map((d) => d.eta_minutes)),
  };
}

/**
 * Three dishes for a restaurant's card: ones you can have, with a photo, from its best rated. The start is picked by
 * id, so neighbours with the same cuisine don't all show the same three.
 */
export function highlights(shop: Shop, test: (g: DishGroup) => boolean = () => true): DishGroup[] {
  const suits = (g: DishGroup) => g.allowed.length > 0 || g.options.some((d) => d.blocked_reasons.every((r) => r === 'RESTAURANT_CLOSED'));
  const fits = shop.groups.filter((g) => suits(g) && test(g));
  const pictured = fits.filter((g) => PHOTOS[photoSlug(g.name)]);
  const best = (pictured.length >= 3 ? pictured : [...pictured, ...fits.filter((g) => !pictured.includes(g))]).slice(0, 6);
  if (best.length <= 3) return best;
  const start = Number(shop.restaurant.restaurant_id.replace(/\D/g, '')) % best.length;
  return [0, 1, 2].map((i) => best[(start + i) % best.length]!);
}

/**
 * The dish on a restaurant's card. When nothing there suits this customer, or what does has no photo, it still shows
 * what they cook, veg first.
 */
export function face(shop: Shop, test?: (g: DishGroup) => boolean): DishGroup | undefined {
  const hasPhoto = (g: DishGroup) => !!PHOTOS[photoSlug(g.name)];
  const pictured = shop.groups.filter(hasPhoto);
  return highlights(shop, test).find(hasPhoto) ?? pictured.find((g) => g.best.veg_type === 'veg') ?? pictured[0] ?? shop.groups[0];
}

const words = (s: string) => s.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);

/** Every word typed must start a word of the text. */
export function matches(query: string, text: string): boolean {
  const have = words(text);
  return words(query).every((t) => have.some((w) => w.startsWith(t)));
}

export function searchShops(shops: Shop[], query: string, vegOnly: boolean): { dishes: DishGroup[]; restaurants: Shop[] } {
  if (!words(query).length) return { dishes: [], restaurants: [] };
  const wanted = (g: DishGroup) => g.allowed.length > 0 && (!vegOnly || g.best.veg_type === 'veg');
  const dishes = shops.flatMap((s) => s.groups.filter((g) => wanted(g) && matches(query, `${g.name} ${s.restaurant.cuisine}`)));
  // A dish named in the query beats one that only shares its cuisine.
  dishes.sort((a, b) => Number(matches(query, b.name)) - Number(matches(query, a.name)) || byRating(a.best, b.best));
  const restaurants = shops.filter(
    (s) => matches(query, `${s.restaurant.name} ${s.restaurant.cuisine}`) || s.groups.some((g) => wanted(g) && matches(query, g.name)),
  );
  return { dishes, restaurants };
}

/** Dish names to browse by: what this city sells and this customer can have, a different cuisine each time. */
export function cravings(shops: Shop[], count = 9): string[] {
  const byCuisine = new Map<string, Map<string, number>>();
  for (const s of shops) {
    const tally = byCuisine.get(s.restaurant.cuisine) ?? new Map<string, number>();
    for (const g of s.groups) if (g.allowed.length && PHOTOS[photoSlug(g.name)]) tally.set(g.name, (tally.get(g.name) ?? 0) + 1);
    byCuisine.set(s.restaurant.cuisine, tally);
  }
  const queues = [...byCuisine.values()].map((t) => [...t].sort((a, b) => b[1] - a[1]).map(([n]) => n));
  const out: string[] = [];
  for (let i = 0; out.length < count && queues.some((q) => q.length > i); i++) for (const q of queues) if (q[i]) out.push(q[i]!);
  return out.slice(0, count);
}

/** The latest delivered order from each restaurant in this city. */
export function reorderable(orders: Order[], city: City): Order[] {
  const seen = new Set<string>();
  return [...orders]
    .sort((a, b) => b.placed_at.localeCompare(a.placed_at))
    .filter((o) => o.status === 'DELIVERED' && o.address.city === city && !seen.has(o.restaurant.restaurant_id) && !!seen.add(o.restaurant.restaurant_id));
}
