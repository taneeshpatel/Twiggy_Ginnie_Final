'use client';
import { useState } from 'react';
import clsx from 'clsx';
import { type KitchenOrder, type RejectReason, formatINR } from '@twiggy/contracts';
import { Items, useBoardContext } from '@/components/partner/board';
import { Dialog } from '@/components/ui/dialog';
import { twiggy } from '@/lib/client';
import { useNow } from '@/lib/use-live';

const REASONS: [RejectReason, string][] = [
  ['ITEM_OUT', 'A dish has run out'],
  ['BUSY', 'Too busy right now'],
  ['CLOSING', 'We’re closing'],
  ['KITCHEN_PROBLEM', 'A problem in the kitchen'],
];
const TIMES = [10, 15, 20, 30, 45];
const clock = (ms: number) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`;

type Run = (step: () => Promise<void>) => Promise<void>;

function Card({ order, side, urgent, children }: { order: KitchenOrder; side?: React.ReactNode; urgent?: boolean; children?: React.ReactNode }) {
  return (
    <li className={clsx('animate-rise rounded-xl bg-card p-3.5', urgent ? 'border-2 border-brand' : 'border border-rule')}>
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <h3 className="display truncate text-[19px]">{order.customer} <span className="text-[14px] font-medium text-ink-3">{order.order_id.slice(-4)}</span></h3>
        <span className="shrink-0 text-[15px] font-semibold tabular-nums">{side}</span>
      </div>
      <Items items={order.items} />
      {order.note && <p className="mt-2.5 rounded-lg bg-brand-wash px-3 py-1.5 text-[15px]">“{order.note}”</p>}
      {children}
    </li>
  );
}

function NewOrder({ order, now, busy, run, onReject }: { order: KitchenOrder; now: number; busy: boolean; run: Run; onReject: () => void }) {
  const usual = TIMES.find((t) => t >= (order.cook_minutes ?? 15)) ?? 45;
  const [minutes, setMinutes] = useState(usual);
  const left = order.answer_by ? Math.max(0, Date.parse(order.answer_by) - now) : null;
  return (
    <Card order={order} urgent side={left === null ? 'Simulator will accept' : <span className={clsx(left < 60000 && 'text-danger')}>{clock(left)} to accept</span>}>
      <div className="mt-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="Cooking time">
        <span className="mr-0.5 text-[14px] text-ink-3">Ready in</span>
        {TIMES.map((t) => <button key={t} className="chip !px-2.5" aria-pressed={minutes === t} onClick={() => setMinutes(t)}>{t}</button>)}
        <span className="text-[14px] text-ink-3">min</span>
      </div>
      <div className="mt-3 flex gap-2">
        <button className="btn btn-brand h-11 flex-1" disabled={busy} onClick={() => void run(() => twiggy().acceptOrder(order.order_id, minutes))}>Accept · {formatINR(order.total_inr)}</button>
        <button className="btn btn-line h-11" disabled={busy} onClick={onReject}>Reject</button>
      </div>
    </Card>
  );
}

function CookingOrder({ order, now, busy, run, onReject }: { order: KitchenOrder; now: number; busy: boolean; run: Run; onReject: () => void }) {
  const started = order.cooking_since ? Date.parse(order.cooking_since) : null;
  const total = (order.cook_minutes ?? 15) * 60000;
  const left = started ? Math.ceil((started + total - now) / 60000) : null;
  return (
    <Card order={order} side={left === null ? `${order.cook_minutes} min to cook` : left >= 0 ? `${left} min left` : <span className="text-danger">{-left} min late</span>}>
      {started && (
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-paper-3" aria-hidden>
          <div className={clsx('h-full', left! < 0 ? 'bg-danger' : 'bg-brand')} style={{ width: `${Math.min(100, Math.max(3, ((now - started) / total) * 100))}%` }} />
        </div>
      )}
      <div className="mt-3 flex gap-2">
        {started
          ? <button className="btn h-11 flex-1 bg-night text-white hover:bg-night-2" disabled={busy} onClick={() => void run(() => twiggy().foodReady(order.order_id))}>Food is ready</button>
          : <button className="btn h-11 flex-1 bg-night text-white hover:bg-night-2" disabled={busy} onClick={() => void run(() => twiggy().startCooking(order.order_id))}>Start cooking</button>}
        <button className="btn btn-line h-11" disabled={busy} onClick={onReject}>Cancel</button>
      </div>
    </Card>
  );
}

const Line = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="flex items-baseline justify-between border-t border-rule py-2 last:pb-0"><dt className="text-ink-2">{label}</dt><dd className="font-bold">{children}</dd></div>
);

function ReadyOrder({ order }: { order: KitchenOrder }) {
  const here = order.delivery_step === 'AT_RESTAURANT';
  const side = order.delivery_step === 'SEARCHING' ? 'Finding a rider' : here ? <span className="text-accent">Rider is here</span> : order.rider ? 'Rider on the way' : null;
  return (
    <Card order={order} side={side}>
      <dl className="mt-3 text-[15px]">
        <Line label="Rider">{order.rider ?? (order.delivery === 'simulated' ? 'Simulated' : 'Not yet')}</Line>
        {order.pickup_code && <Line label="Pickup code"><span className="text-[22px] leading-none tracking-wide tabular-nums">{order.pickup_code}</span></Line>}
      </dl>
    </Card>
  );
}

function Column({ title, count, empty, children }: { title: string; count: number; empty: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="min-w-0 @3xl:border-l @3xl:border-rule @3xl:px-4 @3xl:first:border-0 @3xl:first:pl-0 @3xl:last:pr-0">
      <h2 className="display pb-2.5 text-[20px]">{title} <span className="font-medium text-ink-3">{count}</span></h2>
      {count ? <ul className="space-y-3">{children}</ul> : <p className="text-ink-3">{empty}</p>}
    </section>
  );
}

export default function OrdersBoard() {
  const { data, error, reload } = useBoardContext();
  const now = useNow();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<KitchenOrder | null>(null);

  const run: Run = async (step) => {
    setBusy(true);
    setProblem(null);
    try {
      await step();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'That didn’t work. Please try again.');
    }
    await reload();
    setBusy(false);
  };

  if (!data) return <div role="status" className="page text-ink-2">{error ?? 'Loading orders…'}</div>;
  const fresh = data.orders.filter((o) => o.status === 'PLACED');
  const cooking = data.orders.filter((o) => o.status === 'ACCEPTED' || (o.status === 'PREPARING' && !o.ready_at));
  const ready = data.orders.filter((o) => o.status === 'PREPARING' && o.ready_at);
  const leaving = data.orders.filter((o) => o.status === 'OUT_FOR_DELIVERY');
  const props = { now, busy, run };

  return (
    <div className="page !pb-8">
      <header className="flex items-baseline justify-between gap-3 pb-3">
        <h1 className="display text-[26px]">Orders</h1>
        <p className="text-ink-3">{data.riders_online === 1 ? '1 rider online' : `${data.riders_online || 'No'} riders online`} in {data.restaurant.city}</p>
      </header>
      {(problem ?? error) && <p role="alert" className="mb-3 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{problem ?? error}</p>}
      {!data.restaurant.is_open && <p className="mb-3 rounded-lg bg-brand-wash px-3.5 py-2.5 font-semibold">You’re closed, so no new orders come in. Turn on “Take orders” at the top to open.</p>}
      <div className="grid gap-x-0 gap-y-7 @3xl:grid-cols-3">
        <Column title="New" count={fresh.length} empty="New orders appear here with a sound.">
          {fresh.map((o) => <NewOrder key={o.order_id} order={o} {...props} onReject={() => setRejecting(o)} />)}
        </Column>
        <Column title="Cooking" count={cooking.length} empty="Nothing on the stove.">
          {cooking.map((o) => <CookingOrder key={o.order_id} order={o} {...props} onReject={() => setRejecting(o)} />)}
        </Column>
        <div className="min-w-0 space-y-7 @3xl:border-l @3xl:border-rule @3xl:pl-4">
          <Column title="Ready for pickup" count={ready.length} empty="Nothing is waiting.">
            {ready.map((o) => <ReadyOrder key={o.order_id} order={o} />)}
          </Column>
          {leaving.length > 0 && (
            <section aria-label="On the way">
              <h2 className="display pb-1 text-[17px]">On the way <span className="font-medium text-ink-3">{leaving.length}</span></h2>
              <ul>{leaving.map((o) => <li key={o.order_id} className="flex justify-between border-b border-rule py-2"><span className="font-semibold">{o.customer}</span><span className="text-ink-2">{o.rider ? `with ${o.rider}` : 'simulated rider'}</span></li>)}</ul>
            </section>
          )}
        </div>
      </div>
      {rejecting && (
        <Dialog title={rejecting.status === 'PLACED' ? `Reject ${rejecting.customer}’s order?` : `Cancel ${rejecting.customer}’s order?`} onClose={() => setRejecting(null)}>
          <div className="px-5 py-4">
            <p className="text-ink-2">The customer sees the reason. This can’t be undone.</p>
            <div className="mt-3 grid gap-2">
              {REASONS.map(([code, label]) => (
                <button key={code} className="btn btn-line h-11 !justify-start" onClick={() => { const o = rejecting; setRejecting(null); void run(() => twiggy().rejectOrder(o.order_id, code)); }}>{label}</button>
              ))}
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}
