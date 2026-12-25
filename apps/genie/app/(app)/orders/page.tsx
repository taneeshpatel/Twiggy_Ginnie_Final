'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { type Order, STATUS_LABEL, formatINR } from '@twiggy/contracts';
import { Stars, useRatings } from '@/components/orders/rate-order';
import { ProgressBar, dateOf, timeOf } from '@/components/orders/progress';
import { DishPhoto } from '@/components/shop/photo';
import { Retry } from '@/components/ui/retry';
import { isActive, useOrders } from '@/lib/store/orders';
import { useShop } from '@/lib/store/shop';

function OrderRow({ order: o, stars }: { order: Order; stars?: number }) {
  const router = useRouter();
  const reorder = useShop((s) => s.reorder);
  const active = isActive(o);
  return (
    <li className="relative flex gap-4 border-b-[1.5px] border-rule py-5">
      <DishPhoto name={o.items[0]!.name} className="size-[88px] shrink-0 md:size-[112px]" />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-3">
          <h3 className="display min-w-0 flex-1 truncate text-[20px] md:text-[23px]"><Link href={`/orders/${o.order_id}`} className="after:absolute after:inset-0 hover:text-accent">{o.restaurant.name}</Link></h3>
          <b className="text-[18px] tabular-nums">{formatINR(o.total_inr)}</b>
        </div>
        <p className="mt-1.5 line-clamp-2 text-ink-2">{o.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}</p>
        {active && <ProgressBar order={o} className="mt-3 [&>p]:hidden" />}
        <p className="mt-1.5 text-ink-3">
          <span className={active ? 'font-bold text-ink' : ''}>{STATUS_LABEL[o.status]}</span>
          {active ? o.demo_speed ? ', here in a minute or two (demo speed)' : `, due around ${timeOf(o.arrives_by)}` : `, ${dateOf(o.placed_at)}, ${timeOf(o.placed_at)}`}
        </p>
        <div className="relative mt-3 flex items-center gap-4 font-bold">
          {active ? <Link href={`/orders/${o.order_id}`} className="btn btn-brand btn-sm">Track order</Link> : <button className="btn btn-line btn-sm" onClick={async () => { if (await reorder(o)) router.push('/cart'); }}>Reorder</button>}
          {o.status === 'DELIVERED' && (stars ? <Stars value={stars} /> : <Link href={`/orders/${o.order_id}`} className="text-accent underline-offset-4 hover:underline">Rate it</Link>)}
        </div>
      </div>
    </li>
  );
}

export default function OrdersPage() {
  const { byId, load, loaded, error } = useOrders();
  const [ratings] = useRatings();
  useEffect(() => {
    void load();
  }, [load]);
  const orders = Object.values(byId).sort((a, b) => b.placed_at.localeCompare(a.placed_at));
  const groups = [['On the way', orders.filter(isActive)], ['Past orders', orders.filter((o) => !isActive(o))]] as const;

  return (
    <div className="page">
      <h1 className="display text-[34px] md:text-[48px]">Orders</h1>
      {!loaded && error && <Retry reason={error} onRetry={load} />}
      {loaded && orders.length === 0 && (
        <div className="py-4">
          <p className="display text-[24px]">No orders yet</p>
          <p className="mt-1 text-[17px] text-ink-3">Your orders will be here to track, repeat and rate.</p>
          <Link href="/" className="btn btn-brand mt-5 h-[52px] px-7">Find something to eat</Link>
        </div>
      )}
      {groups.map(([title, list]) => list.length > 0 && (
        <section key={title} className="pt-6">
          <h2 className="display text-[24px]">{title}</h2>
          <ul className="grid gap-x-11 @3xl:grid-cols-2">{list.map((o) => <OrderRow key={o.order_id} order={o} stars={ratings[o.order_id]?.stars} />)}</ul>
        </section>
      ))}
    </div>
  );
}
