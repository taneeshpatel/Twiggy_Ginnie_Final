'use client';
import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { type Offer, type RiderScreen, formatINR } from '@twiggy/contracts';
import { dateOf, timeOf } from '@/components/orders/progress';
import { PartnerShell } from '@/components/partner/shell';
import { Job } from '@/components/rider/job';
import { type Point, TileMap } from '@/components/shop/tile-map';
import { Switch } from '@/components/ui/switch';
import { twiggy } from '@/lib/client';
import { ring } from '@/lib/ring';
import { useLiveData, useNow } from '@/lib/use-live';
import { type Source, useRiderPosition } from '@/lib/use-rider-position';

export type Run = (step: () => Promise<RiderScreen>) => Promise<boolean>;

const isToday = (iso: string) => dateOf(iso) === dateOf(new Date().toISOString());

function NewOffer({ offer, busy, run, onExpired }: { offer: Offer; busy: boolean; run: Run; onExpired: () => void }) {
  const now = useNow();
  const left = Math.max(0, Math.ceil((Date.parse(offer.expires_at) - now) / 1000));
  const gone = left === 0;
  useEffect(() => { if (gone) onExpired(); }, [gone, onExpired]);
  return (
    <section aria-label="New delivery" className="animate-rise">
      <div className="flex items-baseline justify-between gap-3"><h1 className="display text-[26px]">New delivery</h1><span className={clsx('font-bold tabular-nums', left <= 10 && 'text-danger')}>{left} s</span></div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-paper-3" aria-hidden><div className="h-full bg-brand transition-[width] duration-1000 ease-linear" style={{ width: `${Math.min(100, (left / 45) * 100)}%` }} /></div>
      <dl className="mt-3 text-[16px] [&>div]:flex [&>div]:justify-between [&>div]:gap-4 [&>div]:border-b [&>div]:border-rule [&>div]:py-2.5 [&_dd]:text-right [&_dd]:font-bold [&_dt]:text-ink-2">
        <div><dt>Pick up from</dt><dd>{offer.restaurant.name}{offer.to_restaurant_km !== null && <span className="block font-normal text-ink-2">{offer.to_restaurant_km} km from you</span>}</dd></div>
        <div><dt>Then ride</dt><dd>{offer.trip_km} km</dd></div>
        <div><dt>Collect in cash</dt><dd>{formatINR(offer.cash_inr)}</dd></div>
        <div><dt>Items</dt><dd>{offer.items}</dd></div>
      </dl>
      <div className="mt-4 flex gap-2.5">
        <button className="btn btn-brand h-[52px] flex-1 text-[17px]" disabled={busy || gone} onClick={() => void run(() => twiggy().riderStep(offer.order_id, 'take'))}>Take it</button>
        <button className="btn btn-line h-[52px] px-6 text-[16px]" disabled={busy || gone} onClick={() => void run(() => twiggy().riderStep(offer.order_id, 'skip'))}>Skip</button>
      </div>
    </section>
  );
}

function SourceChoice({ source, choose }: { source: Source; choose: (s: Source) => void }) {
  return (
    <fieldset className="mt-4">
      <legend className="pb-2 font-bold">Your location</legend>
      <div className="grid gap-2">
        {([['phone', 'Use this device’s location', 'For a real ride. The customer sees it only during their delivery.'], ['simulated', 'Simulate the ride', 'Moves you along by itself, to try Twiggy without leaving your desk.']] as const).map(([value, label, about]) => (
          <label key={value} className="flex cursor-pointer gap-3 rounded-lg border border-rule px-3.5 py-2.5 has-checked:border-accent has-checked:bg-paper-2">
            <input type="radio" name="source" className="mt-1 size-4 accent-accent" checked={source === value} onChange={() => choose(value)} />
            <span><span className="block font-semibold">{label}</span><span className="text-[14px] text-ink-2">{about}</span></span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Today({ data }: { data: RiderScreen }) {
  const today = data.history.filter((h) => isToday(h.delivered_at));
  return (
    <section className="mt-6" aria-label="Deliveries">
      <div className="flex items-baseline justify-between gap-3 pb-1.5">
        <h2 className="display text-[20px]">Deliveries</h2>
        <p className="text-ink-2">Today: <b className="text-ink">{today.length}</b>, cash <b className="text-ink">{formatINR(today.reduce((sum, h) => sum + h.cash_inr, 0))}</b></p>
      </div>
      {data.history.length ? (
        <ul className="border-t border-rule">
          {data.history.map((h) => (
            <li key={h.order_id} className="flex items-baseline justify-between gap-3 border-b border-rule py-2">
              <span className="min-w-0 truncate font-semibold">{h.restaurant}</span>
              <span className="shrink-0 text-[14.5px] tabular-nums text-ink-2">{!isToday(h.delivered_at) && `${dateOf(h.delivered_at)}, `}{timeOf(h.delivered_at)}<b className="ml-3 text-ink">{formatINR(h.cash_inr)}</b></span>
            </li>
          ))}
        </ul>
      ) : <p className="border-t border-rule pt-2 text-ink-3">Your finished deliveries appear here.</p>}
    </section>
  );
}

export function RiderApp() {
  const { data, setData, error, reload } = useLiveData<RiderScreen>(() => twiggy().rider(), ['rider.changed'], 10);
  if (!data) return <PartnerShell title="Deliveries"><div role="status" className="page text-ink-2">{error ?? 'Loading…'}</div></PartnerShell>;
  return <Loaded data={data} setData={setData} error={error} reload={reload} />;
}

function Loaded({ data, setData, error, reload }: { data: RiderScreen; setData: (d: RiderScreen) => void; error: string | null; reload: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { job, offer } = data;
  const target: Point | null = job ? (job.step === 'PICKED_UP' ? job.address : job.restaurant) : null;
  const position = useRiderPosition(data.is_online || !!job, data.city, target);

  const offered = offer?.order_id;
  const known = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (offered && offered !== known.current) ring();
    known.current = offered;
    document.title = offered ? '(1) New delivery' : 'Twiggy';
    return () => { document.title = 'Twiggy'; };
  }, [offered]);

  const run: Run = async (step) => {
    setBusy(true);
    setProblem(null);
    try {
      setData(await step());
      return true;
    } catch (e) {
      await reload();
      setProblem(e instanceof Error ? e.message : 'That didn’t work. Please try again.');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const points = job ? [job.restaurant, job.address] : offer ? [offer.restaurant] : [];
  const labels = job ? [job.restaurant.name, job.customer] : offer ? [offer.restaurant.name] : [];
  const map = data.is_online || job;

  return (
    <PartnerShell
      title="Deliveries" sub={data.city}
      action={
        <div className="flex items-center gap-2.5">
          <span className="text-[15px] font-semibold">{data.is_online ? 'Online' : 'Offline'}</span>
          <Switch onDark on={data.is_online} label="Online" disabled={busy} onChange={(on) => void run(() => twiggy().setOnline(on))} />
        </div>
      }
    >
      <div className={clsx(map && 'lg:grid lg:h-[calc(100dvh-68px)] lg:grid-cols-[minmax(0,1fr)_440px]')}>
        {map && (points.length > 0 || position.at) && <TileMap points={points} labels={labels} line={!!job} rider={position.at} className="h-[34dvh] min-h-[210px] border-b border-rule lg:h-full lg:border-b-0 lg:border-r" />}
        <div className={clsx('mx-auto w-full max-w-[560px] px-4 pb-10 pt-4 lg:overflow-y-auto lg:px-6', map && 'lg:max-w-none')}>
          {(problem ?? error) && <p role="alert" className="mb-3 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{problem ?? error}</p>}
          {map && position.problem && (
            <div role="alert" className="mb-3 rounded-lg bg-brand-wash px-3.5 py-2.5">
              {position.problem} {position.source === 'phone' && <button className="font-bold text-accent underline" onClick={() => position.choose('simulated')}>Simulate the ride instead</button>}
            </div>
          )}
          {job ? <Job key={job.order_id} job={job} busy={busy} run={run} /> : offer ? <NewOffer key={offer.order_id} offer={offer} busy={busy} run={run} onExpired={reload} /> : data.is_online ? (
            <>
              <h1 className="display text-[26px]">Waiting for a delivery</h1>
              <p className="mt-1 text-[16px] text-ink-2">Keep this page open. A sound tells you when a restaurant in {data.city} needs a rider.</p>
            </>
          ) : (
            <>
              <h1 className="display text-[26px]">You’re offline</h1>
              <button className="btn btn-brand mt-3 h-[52px] w-full text-[17px]" disabled={busy} onClick={() => void run(() => twiggy().setOnline(true))}>Go online</button>
            </>
          )}
          {!job && !offer && <><SourceChoice source={position.source} choose={position.choose} /><Today data={data} /></>}
        </div>
      </div>
    </PartnerShell>
  );
}
