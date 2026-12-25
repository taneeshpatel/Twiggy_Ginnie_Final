'use client';
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { DishItem } from '@/components/shop/dish-item';
import { DishPhoto } from '@/components/shop/photo';
import { CardGrid, CardGridLoading } from '@/components/shop/restaurant-browser';
import { IconClock } from '@/components/ui/icons';
import { FoodMark } from '@/components/ui/marks';
import { cravings, searchShops } from '@/lib/shop';
import { useGenie } from '@/lib/store/genie';
import { useSearch } from '@/lib/store/search';
import { useSession } from '@/lib/store/session';
import { useStorefront } from '@/lib/store/storefront';

const recentKey = () => `twiggy.recentSearches.${useSession.getState().profile?.user_id}`;
const PAGE = 20;

function readRecent(): string[] {
  try {
    return (JSON.parse(localStorage.getItem(recentKey()) ?? '[]') as string[]).slice(0, 6);
  } catch {
    return [];
  }
}

function Search() {
  const params = useSearchParams();
  const linked = params.get('q') ?? '';
  const { shops } = useStorefront();
  const { q, setQ } = useSearch();
  const meatEater = useSession((s) => ['nonveg', 'eggetarian'].includes(s.profile!.diet));
  const [tab, setTab] = useState<'dishes' | 'restaurants'>('dishes');
  const [veg, setVeg] = useState(false);
  const [count, setCount] = useState(PAGE);
  const [recent, setRecent] = useState<string[]>([]);

  // What this page last put in the address bar. Any other value came from a link or the Back button.
  const written = useRef(linked);
  useEffect(() => {
    setRecent(readRecent());
    // Someone who started typing on another page keeps what they typed.
    if (!useSearch.getState().q) setQ(written.current);
    document.getElementById('site-search')?.focus();
  }, [setQ]);
  useEffect(() => {
    if (linked === written.current) return;
    written.current = linked;
    setQ(linked);
  }, [linked, setQ]);

  /** Keeps the search in the address bar, so Back from a restaurant returns to it. */
  const writeUrl = useCallback(() => {
    const text = q.trim();
    if (text === written.current) return;
    written.current = text;
    window.history.replaceState(null, '', text ? `/search?q=${encodeURIComponent(text)}` : '/search');
  }, [q]);

  useEffect(() => {
    setCount(PAGE);
    const text = q.trim();
    const t = setTimeout(() => {
      writeUrl();
      if (text.length < 3) return;
      const next = [text, ...readRecent().filter((r) => r.toLowerCase() !== text.toLowerCase())].slice(0, 6);
      localStorage.setItem(recentKey(), JSON.stringify(next));
      setRecent(next);
    }, 700);
    return () => clearTimeout(t);
  }, [q, writeUrl]);

  const found = useMemo(() => searchShops(shops, q, veg), [shops, q, veg]);
  const ideas = useMemo(() => cravings(shops, 12), [shops]);
  const typed = q.trim().length > 0;

  return (
    // Written before a click is handled: doing it later would cancel the page change the click starts.
    <div onClickCapture={writeUrl} className="page">
      <h1 className="sr-only">Search</h1>
      {!shops.length ? <CardGridLoading /> : !typed ? (
        <>
          {recent.length > 0 && (
            <section className="pb-5">
              <h2 className="display text-[24px]">Recent searches</h2>
              <ul className="mt-2.5 flex flex-wrap gap-2">
                {recent.map((r) => <li key={r}><button onClick={() => setQ(r)} className="chip"><IconClock size={14} className="text-ink-3" />{r}</button></li>)}
              </ul>
            </section>
          )}
          <section>
            <h2 className="display text-[24px] md:text-[28px]">Popular on menus here</h2>
            <div className="mt-4 grid grid-cols-3 gap-x-4 gap-y-6 @lg:grid-cols-4 @3xl:grid-cols-6">
              {ideas.map((n) => (
                <button key={n} onClick={() => setQ(n)} className="group self-start text-center">
                  <DishPhoto name={n} className="h-[92px] w-full transition-transform duration-200 group-hover:-translate-y-1 md:h-[140px]" />
                  <span className="mt-2 block text-[16px] font-semibold leading-tight group-hover:text-accent">{n}</span>
                </button>
              ))}
            </div>
          </section>
        </>
      ) : (
        <>
          <div className="flex items-center gap-2" role="tablist" aria-label="Results">
            {([['dishes', 'Dishes', found.dishes.length], ['restaurants', 'Restaurants', found.restaurants.length]] as const).map(([id, label, n]) => (
              <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className="chip aria-selected:bg-ink aria-selected:text-white">{label} <span className="tabular-nums">{n}</span></button>
            ))}
            {meatEater && <button aria-label="Veg" aria-pressed={veg} onClick={() => setVeg(!veg)} className="chip ml-auto"><FoodMark type="veg" className="rounded-[3px] bg-white" />Veg</button>}
          </div>
          <div aria-live="polite">
            {tab === 'dishes' && found.dishes.length > 0 && (
              <>
                <ul className="grid gap-x-11 @2xl:grid-cols-2 @6xl:grid-cols-3">{found.dishes.slice(0, count).map((g) => <li key={g.key}><DishItem group={g} showRestaurant /></li>)}</ul>
                {found.dishes.length > count && <button className="btn btn-line mt-6 h-[52px] w-full" onClick={() => setCount(count + PAGE)}>Show more dishes</button>}
              </>
            )}
            {tab === 'restaurants' && found.restaurants.length > 0 && <div className="pt-5"><CardGrid shops={found.restaurants} /></div>}
            {found[tab].length === 0 && (
              <div className="py-8">
                <p className="display text-[28px]">Nothing here for “{q.trim()}”</p>
                <p className="mt-1 text-ink-2">Try a dish such as dosa or paneer, or describe what you want to Genie.</p>
                <button onClick={() => useGenie.getState().tap(q.trim())} className="btn btn-brand mt-4">Ask Genie</button>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default function SearchPage() {
  return <Suspense><Search /></Suspense>;
}
