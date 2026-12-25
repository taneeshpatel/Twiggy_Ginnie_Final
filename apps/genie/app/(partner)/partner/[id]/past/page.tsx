'use client';
import { use, useEffect, useState } from 'react';
import { type KitchenOrder, formatINR } from '@twiggy/contracts';
import { dateOf, timeOf } from '@/components/orders/progress';
import { twiggy } from '@/lib/client';

export default function PastOrders({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [orders, setOrders] = useState<KitchenOrder[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { twiggy().pastOrders(id).then(setOrders, (e) => setError(e.message)); }, [id]);
  if (!orders) return <div role="status" className="page text-ink-2">{error ?? 'Loading past orders…'}</div>;

  const today = dateOf(new Date().toISOString());
  const sold = orders.filter((o) => o.status === 'DELIVERED' && dateOf(o.placed_at) === today);
  return (
    <div className="page !pb-10">
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 pb-3">
        <h1 className="display text-[26px]">Past orders</h1>
        {sold.length > 0 && <p className="text-ink-2">Today: <span className="font-bold text-ink">{formatINR(sold.reduce((n, o) => n + o.total_inr, 0))}</span> from {sold.length} order{sold.length === 1 ? '' : 's'}</p>}
      </header>
      {orders.length === 0 && <p className="text-ink-2">Finished and cancelled orders will be listed here.</p>}
      <ul className="border-t border-rule">
        {orders.map((o) => (
          <li key={o.order_id} className="grid grid-cols-[1fr_auto] gap-x-4 border-b border-rule py-2.5 @3xl:grid-cols-[150px_120px_1fr_90px]">
            <span className="text-ink-2 tabular-nums @max-3xl:order-3">{dateOf(o.placed_at)}, {timeOf(o.placed_at)}</span>
            <span className="font-bold">{o.customer}</span>
            <span className="min-w-0 @max-3xl:order-4 @max-3xl:col-span-2">
              {o.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}
              {o.cancel_reason && <span className="block text-[14px] text-danger">Cancelled. {o.cancel_reason === 'You cancelled this order.' ? 'The customer changed their mind.' : o.cancel_reason}</span>}
            </span>
            <span className="text-right font-semibold tabular-nums">{o.status === 'CANCELLED' ? <span className="font-normal text-ink-3 line-through">{formatINR(o.total_inr)}</span> : formatINR(o.total_inr)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
