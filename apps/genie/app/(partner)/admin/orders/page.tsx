'use client';
import { useState } from 'react';
import clsx from 'clsx';
import { type AdminRider, type LiveOrder, STATUS_LABEL } from '@twiggy/contracts';
import { timeOf } from '@/components/orders/progress';
import { useAdmin } from '@/components/partner/admin';
import { Dialog } from '@/components/ui/dialog';
import { twiggy } from '@/lib/client';

const riding = (o: LiveOrder) =>
  o.delivery_step === 'SEARCHING' ? 'Finding a rider' : o.rider ? `${o.rider}${o.delivery_step === 'AT_RESTAURANT' ? ', at the restaurant' : o.delivery_step === 'PICKED_UP' ? ', has the food' : ''}` : o.delivery === 'simulated' ? 'Simulated' : 'Not yet';

/** Everything an admin may do to an order at this step. Each one is final, so it is asked for by name. */
function Fix({ order, onClose }: { order: LiveOrder; onClose: () => void }) {
  const { orders } = useAdmin();
  const [riders, setRiders] = useState<AdminRider[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const cooking = order.status === 'PREPARING';
  const leaving = order.status === 'OUT_FOR_DELIVERY';

  async function run(step: () => Promise<void>) {
    setBusy(true);
    setProblem(null);
    try {
      await step();
      await orders.reload();
      onClose();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'That didn’t work. Please try again.');
      setBusy(false);
    }
  }
  const line = 'btn btn-line h-11 w-full !justify-start';

  return (
    <Dialog title={`${order.customer}, ${order.restaurant}`} onClose={onClose}>
      <div className="space-y-2 p-5">
        {order.stuck && <p className="mb-3 rounded-lg bg-brand-wash px-3.5 py-2.5 font-semibold">{order.stuck}</p>}
        {problem && <p role="alert" className="mb-3 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{problem}</p>}
        {riders ? (
          <>
            <p className="pb-1 font-bold">Who takes it over?</p>
            {riders.map((r) => <button key={r.user_id} className={line} disabled={busy} onClick={() => void run(() => twiggy().reassign(order.order_id, r.user_id))}>{r.name}, {r.vehicle.toLowerCase()}</button>)}
            {!riders.length && <p className="pb-1 text-ink-2">No free rider is online in {order.city}.</p>}
            <button className={line} disabled={busy} onClick={() => void run(() => twiggy().reassign(order.order_id, null))}>Let the simulator deliver it</button>
          </>
        ) : (
          <>
            {cooking && !order.food_ready && <button className={line} disabled={busy} onClick={() => void run(() => twiggy().adminStep(order.order_id, 'ready'))}>The food is ready</button>}
            {(cooking || leaving) && <button className={line} disabled={busy} onClick={async () => { try { setRiders((await twiggy().allRiders()).filter((r) => r.city === order.city && r.is_online && !r.busy)); } catch (e) { setProblem(e instanceof Error ? e.message : 'Couldn’t load the riders.'); } }}>Give it to another rider</button>}
            {leaving && <button className={line} disabled={busy} onClick={() => void run(() => twiggy().adminStep(order.order_id, 'finish'))}>It was delivered</button>}
            <button className={clsx(line, 'text-danger')} disabled={busy} onClick={() => void run(() => twiggy().adminStep(order.order_id, 'cancel'))}>Cancel the order</button>
          </>
        )}
      </div>
    </Dialog>
  );
}

export default function AdminOrders() {
  const { orders: { data, error } } = useAdmin();
  const [open, setOpen] = useState<string | null>(null);
  if (!data) return <p role="status" className="page text-ink-2">{error ?? 'Loading…'}</p>;
  const stuck = data.filter((o) => o.stuck);
  const moving = data.filter((o) => !o.stuck);
  const chosen = data.find((o) => o.order_id === open);

  return (
    <div className="page">
      <h1 className="display pb-3 text-[26px]">Stuck orders <span className="font-medium text-ink-3">{stuck.length}</span></h1>
      {stuck.length ? (
        <ul className="grid gap-3 @3xl:grid-cols-2 @6xl:grid-cols-3">
          {stuck.map((o) => (
            <li key={o.order_id} className="rounded-xl border-2 border-brand p-3.5">
              <p className="flex justify-between gap-3 text-[14px] text-ink-3"><span>{STATUS_LABEL[o.status]}</span><span>Placed {timeOf(o.placed_at)}</span></p>
              <h2 className="display mt-0.5 text-[19px]">{o.customer}, {o.restaurant}</h2>
              <p className="mt-1.5 rounded-lg bg-brand-wash px-3 py-2">{o.stuck}</p>
              <p className="mt-2 text-ink-2">{o.city}. Rider: {riding(o)}</p>
              <button className="btn btn-brand mt-3 w-full" onClick={() => setOpen(o.order_id)}>Sort it out</button>
            </li>
          ))}
        </ul>
      ) : <p className="text-ink-2">Every order is moving.</p>}

      <h2 className="display pb-2 pt-7 text-[20px]">On their way <span className="font-medium text-ink-3">{moving.length}</span></h2>
      {moving.length > 0 && (
        <ul className="border-t border-rule">
          {moving.map((o) => (
            <li key={o.order_id} className="grid grid-cols-[1fr_auto] items-center gap-x-4 border-b border-rule py-2 @3xl:grid-cols-[70px_1.4fr_1fr_1.4fr_auto]">
              <span className="tabular-nums text-ink-3 @max-3xl:hidden">{timeOf(o.placed_at)}</span>
              <span className="min-w-0"><b>{o.customer}</b>, {o.restaurant} <span className="text-ink-3">{o.city}</span></span>
              <span className="@max-3xl:col-start-1 @max-3xl:text-[14px] @max-3xl:text-ink-2">{STATUS_LABEL[o.status]}{o.food_ready && o.status === 'PREPARING' && ', food ready'}</span>
              <span className="text-ink-2 @max-3xl:hidden">{o.kitchen === 'simulated' ? 'Simulated kitchen' : 'Real kitchen'}. Rider: {riding(o)}</span>
              <button aria-label={`Change ${o.customer}’s order from ${o.restaurant}`} className="btn btn-line btn-sm @max-3xl:col-start-2 @max-3xl:row-span-2 @max-3xl:row-start-1" onClick={() => setOpen(o.order_id)}>Change</button>
            </li>
          ))}
        </ul>
      )}
      {chosen && <Fix order={chosen} onClose={() => setOpen(null)} />}
    </div>
  );
}
