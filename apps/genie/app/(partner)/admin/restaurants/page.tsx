'use client';
import type { RunningRestaurant } from '@twiggy/contracts';
import { TakeAway } from '@/components/partner/take-away';
import { twiggy } from '@/lib/client';
import { useLiveData } from '@/lib/use-live';

export default function AdminRestaurants() {
  const { data, setData, error } = useLiveData<RunningRestaurant[]>(() => twiggy().runningRestaurants(), ['admin.changed']);
  if (!data) return <p role="status" className="page text-ink-2">{error ?? 'Loading…'}</p>;
  return (
    <div className="page">
      <h1 className="display text-[26px]">Restaurants <span className="font-medium text-ink-3">{data.length}</span></h1>
      <p className="pb-3 text-ink-2">The ones that people run themselves. Twiggy simulates the rest.</p>
      {data.length ? (
        <ul className="border-t border-rule">
          {data.map((r) => (
            <li key={r.restaurant_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-rule py-2.5">
              <span className="min-w-[200px] flex-1"><b>{r.name}</b> <span className="text-ink-2">{r.city}</span><span className="block text-[14px] text-ink-3">{r.owner}, {r.owner_email}{r.team > 1 && `, and ${r.team - 1} staff`}</span></span>
              <span className={r.is_open ? 'font-semibold' : 'text-ink-3'}>{r.is_open ? 'Taking orders' : 'Closed'}</span>
              <TakeAway name={r.name} question={`${r.owner} and the team lose this restaurant at once.`} run={async () => setData(await twiggy().closeRestaurant(r.restaurant_id))} />
            </li>
          ))}
        </ul>
      ) : <p className="text-ink-2">Nobody runs a restaurant yet. Requests appear under Requests.</p>}
    </div>
  );
}
