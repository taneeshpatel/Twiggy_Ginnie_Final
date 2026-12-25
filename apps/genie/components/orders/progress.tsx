import clsx from 'clsx';
import { type Order, STATUS_LABEL } from '@twiggy/contracts';

export const STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'] as const;

/** Every city here is in India, so times are too, wherever the reader's clock is set. */
export const timeOf = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
export const dateOf = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });

/** How far an order has come, in one line. */
export function ProgressBar({ order, className }: { order: Order; className?: string }) {
  if (order.status === 'CANCELLED') return <p className={clsx('text-ink-2', className)}>Cancelled. Nothing to pay.</p>;
  const at = STEPS.indexOf(order.status);
  return (
    <div className={className}>
      <div className="grid grid-cols-5 gap-1" aria-hidden>
        {STEPS.map((s, i) => <span key={s} className={clsx('h-[6px] rounded-full', i <= at ? 'bg-brand' : 'bg-paper-3')} />)}
      </div>
      <p className="mt-1.5 font-bold">{STATUS_LABEL[order.status]}</p>
    </div>
  );
}
