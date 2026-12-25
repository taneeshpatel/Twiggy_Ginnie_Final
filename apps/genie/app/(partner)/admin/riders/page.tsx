'use client';
import clsx from 'clsx';
import type { AdminRider } from '@twiggy/contracts';
import { TakeAway } from '@/components/partner/take-away';
import { twiggy } from '@/lib/client';
import { useLiveData } from '@/lib/use-live';

export default function AdminRiders() {
  const { data, setData, error } = useLiveData<AdminRider[]>(() => twiggy().allRiders(), ['admin.changed']);
  if (!data) return <p role="status" className="page text-ink-2">{error ?? 'Loading…'}</p>;
  const state = (r: AdminRider) => (r.busy ? 'Delivering' : r.is_online ? 'Online' : 'Offline');
  const rows = [...data].sort((a, b) => Number(b.busy) - Number(a.busy) || Number(b.is_online) - Number(a.is_online));
  return (
    <div className="page">
      <h1 className="display pb-3 text-[26px]">Riders <span className="font-medium text-ink-3">{data.length}</span></h1>
      {rows.length ? (
        <ul className="border-t border-rule @3xl:columns-2 @3xl:gap-8">
          {rows.map((r) => (
            <li key={r.user_id} className="flex break-inside-avoid items-center gap-3 border-b border-rule py-2.5">
              <span className={clsx('size-2.5 shrink-0 rounded-full', r.busy ? 'bg-brand' : r.is_online ? 'bg-leaf' : 'bg-rule-2')} />
              <span className="min-w-0 flex-1 truncate"><b>{r.name}</b> <span className="text-ink-2">{r.vehicle}, {r.city}</span></span>
              <span className={r.is_online || r.busy ? 'font-semibold' : 'text-ink-3'}>{state(r)}</span>
              <TakeAway name={r.name} question="They stop delivering at once. They can ask to join again." run={async () => setData(await twiggy().removeRider(r.user_id))} />
            </li>
          ))}
        </ul>
      ) : <p className="text-ink-2">Nobody delivers yet. Requests to join appear under Requests.</p>}
    </div>
  );
}
