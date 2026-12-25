'use client';
import Link from 'next/link';
import { formatINR } from '@twiggy/contracts';
import { ProgressBar, timeOf } from '@/components/orders/progress';
import { useChat } from '@/lib/store/chat';
import { isActive, useOrders } from '@/lib/store/orders';

export function OrderCard({ orderId }: { orderId: string }) {
  const order = useOrders((s) => s.byId[orderId]);
  const send = useChat((s) => s.send);
  const busy = useChat((s) => s.busy);
  if (!order) return null;
  const rider = isActive(order) ? order.live?.rider : null;
  return (
    <section aria-label={`Order ${order.order_id}`} className="animate-rise my-3 rounded-xl bg-card px-[18px] py-4">
      <div className="flex items-baseline justify-between gap-3">
        <span className="display min-w-0 truncate text-[20px]">{order.restaurant.name}</span>
        <span className="font-bold tabular-nums">{formatINR(order.total_inr)}</span>
      </div>
      <p className="truncate text-[15px] text-ink-3">{order.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}</p>
      <ProgressBar order={order} className="mt-3" />
      {isActive(order) && <p className="mt-1 text-[15px] text-ink-3">{order.demo_speed ? 'Demo speed: here in a minute or two' : `Arriving around ${timeOf(order.arrives_by)}`}{rider && `. ${rider.name} is your rider`}</p>}
      {rider && order.live?.delivery_code && <p className="mt-2 flex items-center justify-between rounded-lg bg-brand-wash px-3 py-1.5 text-[15.5px]">Code for {rider.name}<b className="text-[19px] tabular-nums tracking-[0.12em]">{order.live.delivery_code}</b></p>}
      <div className="mt-3 flex items-center justify-between gap-2 border-t border-rule pt-2.5 text-[15.5px]">
        <Link href={`/orders/${order.order_id}`} className="font-bold text-accent hover:underline">Open this order</Link>
        {order.cancellable && <button className="text-ink-2 hover:text-ink disabled:opacity-50" disabled={busy} onClick={() => send('Cancel my order')}>Cancel order</button>}
      </div>
    </section>
  );
}
