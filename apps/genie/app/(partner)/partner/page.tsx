'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { CITY_CENTRES, City, Cuisine } from '@twiggy/contracts';
import { ApplicationStatus } from '@/components/partner/application-status';
import { PartnerShell } from '@/components/partner/shell';
import { TileMap } from '@/components/shop/tile-map';
import { IconChevron, IconSearch } from '@/components/ui/icons';
import { twiggy } from '@/lib/client';
import { matches } from '@/lib/shop';
import { useRoles } from '@/lib/store/roles';
import { useSession } from '@/lib/store/session';
import { useLive } from '@/lib/use-live';

type Send = (op: () => Promise<unknown>) => Promise<void>;

function CityPicker({ city, onChange }: { city: City; onChange: (c: City) => void }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="City">
      {City.options.map((c) => <button type="button" key={c} className="chip" aria-pressed={city === c} onClick={() => onChange(c)}>{c}</button>)}
    </div>
  );
}

function Claim({ send, busy }: { send: Send; busy: boolean }) {
  const [city, setCity] = useState<City>(useSession.getState().profile!.address.city);
  const [list, setList] = useState<{ id: string; name: string; cuisine: string }[]>([]);
  const [q, setQ] = useState('');
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => {
    setPicked(null);
    twiggy().storefront(city).then((s) => setList(s.restaurants.map(({ restaurant: r }) => ({ id: r.restaurant_id, name: r.name, cuisine: r.cuisine })).sort((a, b) => a.name.localeCompare(b.name))), () => setList([]));
  }, [city]);
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (picked) void send(() => twiggy().claimRestaurant(picked, '')); }}>
      <CityPicker city={city} onChange={setCity} />
      <label className="relative block">
        <span className="sr-only">Find your restaurant</span>
        <IconSearch className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-ink-3" />
        <input className="field !pl-10" placeholder="Find your restaurant" value={q} onChange={(e) => setQ(e.target.value)} />
      </label>
      <ul className="scrollbar-thin max-h-[300px] overflow-y-auto rounded-lg border border-rule @2xl:grid @2xl:max-h-none @2xl:grid-cols-2 @5xl:grid-cols-3" aria-label="Restaurants">
        {list.filter((r) => !q.trim() || matches(q, `${r.name} ${r.cuisine}`)).map((r) => (
          <li key={r.id}>
            <label className="flex cursor-pointer items-center gap-3 border-b border-rule px-3 py-2.5 hover:bg-paper-2 has-checked:bg-paper-2">
              <input type="radio" name="restaurant" className="size-4 accent-accent" checked={picked === r.id} onChange={() => setPicked(r.id)} />
              <span className="flex-1 font-semibold">{r.name}</span><span className="text-[14px] text-ink-3">{r.cuisine}</span>
            </label>
          </li>
        ))}
      </ul>
      <button className="btn btn-brand h-11 w-full @2xl:w-72" disabled={!picked || busy}>Ask to run this restaurant</button>
    </form>
  );
}

function AddNew({ send, busy }: { send: Send; busy: boolean }) {
  const start = useSession.getState().profile!.address.city;
  const [r, setR] = useState({ name: '', city: start as City, cuisine: 'North Indian' as Cuisine, from: '10:00', to: '22:00', lat: CITY_CENTRES[start].lat, lng: CITY_CENTRES[start].lng });
  return (
    <form
      className="grid gap-x-6 gap-y-3 @3xl:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        const { from, to, ...rest } = r;
        void send(() => twiggy().addRestaurant({ ...rest, name: r.name.trim(), open_hours: `${from}-${to}` }, ''));
      }}
    >
      <div className="space-y-3">
      <input className="field" aria-label="Restaurant name" placeholder="Restaurant name" required minLength={2} maxLength={60} value={r.name} onChange={(e) => setR({ ...r, name: e.target.value })} />
      <CityPicker city={r.city} onChange={(city) => setR({ ...r, city, lat: CITY_CENTRES[city].lat, lng: CITY_CENTRES[city].lng })} />
      <div className="flex flex-wrap items-center gap-2">
        <select className="field !w-44" aria-label="Cuisine" value={r.cuisine} onChange={(e) => setR({ ...r, cuisine: e.target.value as Cuisine })}>{Cuisine.options.map((c) => <option key={c}>{c}</option>)}</select>
        <input type="time" aria-label="Opens" className="field !w-32" required value={r.from} onChange={(e) => setR({ ...r, from: e.target.value })} /> to
        <input type="time" aria-label="Closes" className="field !w-32" required value={r.to} onChange={(e) => setR({ ...r, to: e.target.value })} />
      </div>
      <button className="btn btn-brand h-11 w-full @max-3xl:hidden" disabled={busy || r.name.trim().length < 2}>Ask to add this restaurant</button>
      </div>
      <div>
      <p className="mb-2 text-[14px] font-medium">Tap the map to put the pin on your kitchen</p>
      <TileMap key={r.city} points={[r]} labels={[r.name || 'Here']} onPick={(p) => setR((x) => ({ ...x, ...p }))} className="h-[170px] @3xl:h-[320px] overflow-hidden rounded-lg border border-rule" />
      </div>
      <button className="btn btn-brand h-11 w-full @3xl:hidden" disabled={busy || r.name.trim().length < 2}>Ask to add this restaurant</button>
    </form>
  );
}

export default function PartnerHome() {
  const roles = useRoles((s) => s.roles)!;
  const load = useRoles((s) => s.load);
  const [fresh, setFresh] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useLive(['roles.changed'], () => void load(), 30);

  const send: Send = async (op) => {
    setBusy(true);
    setError(null);
    try {
      await op();
      await load();
      window.scrollTo({ top: 0 });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Couldn’t send that.');
    }
    setBusy(false);
  };

  const app = roles.application;
  const waiting = app?.status === 'pending';
  const places: [string, string, string][] = [
    ...roles.restaurants.map((r): [string, string, string] => [`/partner/${r.restaurant_id}`, r.name, r.is_open ? 'Taking orders' : 'Closed']),
    ...(roles.rider ? [['/rider', 'Deliveries', `${roles.rider.vehicle}, ${roles.rider.city}`] as [string, string, string]] : []),
    ...(roles.is_admin ? [['/admin', 'Admin', 'Requests, orders, riders and restaurants'] as [string, string, string]] : []),
  ];

  return (
    <PartnerShell title="Partners">
      <div className="page !max-w-[1080px]">
        {places.length > 0 && (
          <ul className="mb-7 mt-1 grid gap-3 @2xl:grid-cols-2 @5xl:grid-cols-3">
            {places.map(([href, name, state]) => (
              <li key={href}><Link href={href} className="flex items-center gap-3 rounded-xl border border-rule p-4 hover:border-accent"><span className="min-w-0 flex-1"><span className="display block truncate text-[19px]">{name}</span><span className="text-ink-2">{state}</span></span><IconChevron size={20} className="text-accent" /></Link></li>
            ))}
          </ul>
        )}
        <h1 className="display text-[27px]">{places.length ? 'Run another restaurant' : 'Run your restaurant on Twiggy'}</h1>
        <p className="mt-1 max-w-[640px] text-[16px] text-ink-2">Take orders on your own board, set prices and stock, and see your rider arrive. A Twiggy admin checks every request first.</p>
        <ApplicationStatus app={app} />
        {error && <p role="alert" className="mt-4 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{error}</p>}
        {!waiting && (
          <section className="mt-5" aria-label="Your request">
            <div className="mb-4 flex gap-2" role="group" aria-label="Which restaurant">
              <button className="chip h-10" aria-pressed={!fresh} onClick={() => setFresh(false)}>It’s already on Twiggy</button>
              <button className="chip h-10" aria-pressed={fresh} onClick={() => setFresh(true)}>Add a new one</button>
            </div>
            {fresh ? <AddNew send={send} busy={busy} /> : <Claim send={send} busy={busy} />}
          </section>
        )}
        <p className="mt-8 border-t border-rule pt-4 text-[16px] text-ink-2">Joining someone’s team? Give the owner your email and your team code: <b className="font-mono tracking-wider text-ink" data-testid="team-code">{roles.team_code}</b></p>
        {!roles.rider && !waiting && <p className="mt-4 text-[16px]">No restaurant? <Link href="/rider" className="font-bold text-accent hover:underline">Deliver with Twiggy</Link></p>}
      </div>
    </PartnerShell>
  );
}
