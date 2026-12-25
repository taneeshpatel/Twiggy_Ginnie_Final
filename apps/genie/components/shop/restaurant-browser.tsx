'use client';
import { useMemo, useState } from 'react';
import { Cuisine } from '@twiggy/contracts';
import { Dialog } from '@/components/ui/dialog';
import { IconChevronDown, IconHeart } from '@/components/ui/icons';
import { FoodMark } from '@/components/ui/marks';
import { type DishGroup, type Shop, highlights } from '@/lib/shop';
import { useFavourites } from '@/lib/store/favourites';
import { useSession } from '@/lib/store/session';
import { useStorefront } from '@/lib/store/storefront';
import { RestaurantCard } from './restaurant-card';

/** Filters on the restaurant, and on its dishes: a dish filter also decides which dishes the card shows. */
const RESTAURANT_FILTERS: Record<string, { label: string; test: (s: Shop) => boolean }> = {
  rated: { label: 'Rated 4.0+', test: (s) => s.restaurant.rating >= 4 },
  fast: { label: 'Under 30 min', test: (s) => s.fastest < 30 },
};
const DISH_FILTERS: Record<string, { label: string; test: (g: DishGroup) => boolean }> = {
  veg: { label: 'Veg', test: (g) => g.best.veg_type === 'veg' },
  cheap: { label: 'Under ₹150', test: (g) => g.from < 150 },
};

export function CardGrid({ shops, test }: { shops: Shop[]; test?: (g: DishGroup) => boolean }) {
  return (
    <ul className="grid gap-x-5 gap-y-[18px] @xl:grid-cols-2 @xl:gap-y-6 @4xl:grid-cols-3 @6xl:grid-cols-4 @min-[1700px]:grid-cols-5">
      {shops.map((s, i) => <li key={s.restaurant.restaurant_id}><RestaurantCard shop={s} test={test} eager={i < 8} /></li>)}
    </ul>
  );
}

/** The page's own shape while its restaurants load, so nothing moves when they arrive. */
export function CardGridLoading({ title }: { title?: string }) {
  const error = useStorefront((s) => s.error);
  if (error) return null; // the layout says what went wrong
  return (
    <>
      {title && <p className="display flex h-14 items-center pb-4 text-[24px] md:text-[28px]">{title}</p>}
      <div className="sheen grid gap-x-5 gap-y-[18px] @xl:grid-cols-2 @xl:gap-y-6 @4xl:grid-cols-3 @6xl:grid-cols-4 @min-[1700px]:grid-cols-5" role="status" aria-label="Loading restaurants">
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="grid grid-cols-[124px_1fr] items-center gap-3.5 @xl:block">
            <div className="h-[104px] rounded-[20px] bg-paper-3 @xl:h-[172px] @xl:rounded-xl" />
            <div className="space-y-2.5 @xl:pt-3.5">
              <div className="h-4 w-3/5 rounded-full bg-paper-3" />
              <div className="h-3.5 w-2/5 rounded-full bg-paper-2" />
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

export function RestaurantBrowser({ shops, title, as: Title = 'h2' }: { shops: Shop[]; title: string; as?: 'h1' | 'h2' }) {
  const diet = useSession((s) => s.profile!.diet);
  const saved = useFavourites((s) => s.ids);
  const [cuisine, setCuisine] = useState<Cuisine | ''>('');
  const [on, setOn] = useState<string[]>([]);
  const [choosing, setChoosing] = useState(false);
  const toggle = (id: string) => setOn(on.includes(id) ? on.filter((x) => x !== id) : [...on, id]);
  const meatEater = diet === 'nonveg' || diet === 'eggetarian';

  const test = useMemo(() => (g: DishGroup) => on.every((id) => DISH_FILTERS[id]?.test(g) ?? true), [on]);
  const { open, closed } = useMemo(() => {
    const shown = shops
      .filter((s) => (!on.includes('saved') || saved.includes(s.restaurant.restaurant_id)) && (!cuisine || s.restaurant.cuisine === cuisine) && on.every((id) => RESTAURANT_FILTERS[id]?.test(s) ?? true) && (!on.length || highlights(s, test).length > 0));
    return { open: shown.filter((s) => s.restaurant.is_open), closed: shown.filter((s) => !s.restaurant.is_open) };
  }, [shops, cuisine, on, test, saved]);
  const noneSaved = on.includes('saved') && !shops.some((s) => saved.includes(s.restaurant.restaurant_id));

  const chip = (id: string, label: string, mark?: React.ReactNode) => <button key={id} aria-label={label} className="chip shrink-0" aria-pressed={on.includes(id)} onClick={() => toggle(id)}>{mark}{label}</button>;
  const filters = (
    <>
      {chip('saved', 'Favourites', <IconHeart filled size={17} className="text-heat" />)}
      {/* Someone who eats meat may still want veg today. For everyone else the profile has decided already. */}
      {meatEater && chip('veg', DISH_FILTERS.veg!.label, <FoodMark type="veg" className="rounded-[3px] bg-white" />)}
      {chip('fast', RESTAURANT_FILTERS.fast!.label)}
      {chip('cheap', DISH_FILTERS.cheap!.label)}
      {chip('rated', RESTAURANT_FILTERS.rated!.label)}
      <select aria-label="Cuisine" value={cuisine} onChange={(e) => setCuisine(e.target.value as Cuisine | '')} data-on={!!cuisine} className="chip shrink-0">
        <option value="">Cuisine</option>
        {Cuisine.options.filter((c) => shops.some((s) => s.restaurant.cuisine === c)).map((c) => <option key={c}>{c}</option>)}
      </select>
    </>
  );
  const chosen = on.length + (cuisine ? 1 : 0);
  return (
    <section>
      <div className="flex items-center gap-4 pb-4">
        <Title className="display mr-auto min-w-0 text-[24px] md:text-[28px]">{title}</Title>
        <div className="hidden gap-2 @4xl:flex">{filters}</div>
        <button className="chip shrink-0 @4xl:hidden" data-on={chosen > 0} onClick={() => setChoosing(true)}>Filter{chosen > 0 && ` · ${chosen}`}<IconChevronDown size={14} /></button>
      </div>
      {choosing && (
        <Dialog title="Filter restaurants" onClose={() => setChoosing(false)}>
          <div className="flex flex-wrap gap-2.5 px-5 py-5">{filters}</div>
          <div className="flex gap-2.5 px-5 pb-6">
            {chosen > 0 && <button className="btn btn-line h-[52px]" onClick={() => { setCuisine(''); setOn([]); }}>Clear</button>}
            <button className="btn btn-brand h-[52px] flex-1 text-[17px]" onClick={() => setChoosing(false)}>Show {open.length} restaurant{open.length === 1 ? '' : 's'}</button>
          </div>
        </Dialog>
      )}
      <p className="sr-only" aria-live="polite">{open.length} open, {closed.length} closed</p>
      {open.length > 0 && <CardGrid shops={open} test={test} />}
      {open.length + closed.length === 0 && (
        <div className="py-8">
          <p className="display text-[22px]">{noneSaved ? 'No favourites here yet' : 'No restaurant fits all of that'}</p>
          {noneSaved && <p className="mt-1 text-ink-2">Tap the heart on a restaurant, and you find it here.</p>}
          <button className="btn btn-line mt-3" onClick={() => { setCuisine(''); setOn([]); }}>Clear filters</button>
        </div>
      )}
      {closed.length > 0 && (
        <>
          <h3 className="display pb-4 pt-9 text-[24px]">Closed right now</h3>
          <CardGrid shops={closed} test={test} />
        </>
      )}
    </section>
  );
}
