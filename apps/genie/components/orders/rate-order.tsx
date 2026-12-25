'use client';
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import type { Order, OrderRating } from '@twiggy/contracts';
import { IconStar } from '@/components/ui/icons';
import { twiggy } from '@/lib/client';

export function Stars({ value, onPick }: { value: number; onPick?: (n: number) => void }) {
  if (!onPick) return <span role="img" aria-label={`You rated it ${value} of 5`} className="inline-flex text-brand">{[1, 2, 3, 4, 5].map((n) => <IconStar key={n} size={18} className={n > value ? 'text-rule-2' : ''} />)}</span>;
  return (
    <span role="radiogroup" aria-label="Stars" className="inline-flex">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} star${n > 1 ? 's' : ''}`} onClick={() => onPick(n)} className={clsx('p-1', n <= value ? 'text-brand' : 'text-rule-2 hover:text-ink-3')}><IconStar size={38} /></button>
      ))}
    </span>
  );
}

export function useRatings() {
  const [ratings, setRatings] = useState<Record<string, OrderRating>>({});
  useEffect(() => {
    twiggy().ratings().then((l) => setRatings(Object.fromEntries(l.map((r) => [r.order_id, r]))), () => {});
  }, []);
  return [ratings, (r: OrderRating) => setRatings((all) => ({ ...all, [r.order_id]: r }))] as const;
}

export function RateOrder({ order }: { order: Order }) {
  const [ratings, save] = useRatings();
  const mine = ratings[order.order_id];
  const [stars, setStars] = useState(0);
  const [comment, setComment] = useState('');
  const [state, setState] = useState<'idle' | 'busy' | 'error'>('idle');
  const [editing, setEditing] = useState(false);

  if (mine && !editing) {
    return (
      <section className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl bg-paper-2 p-5 md:p-6" aria-label="Your rating">
        <span className="text-[15px] font-semibold">Your rating</span><Stars value={mine.stars} />
        <button className="ml-auto text-[14px] font-medium text-accent" onClick={() => { setStars(mine.stars); setComment(mine.comment); setEditing(true); }}>Change</button>
        {mine.comment && <p className="w-full text-[14.5px] text-ink-2">{mine.comment}</p>}
      </section>
    );
  }
  return (
    <form
      className="rounded-xl bg-paper-2 p-5 md:p-6" aria-label="Rate this order"
      onSubmit={async (e) => {
        e.preventDefault();
        setState('busy');
        try {
          save(await twiggy().rateOrder(order.order_id, stars, comment));
          setEditing(false);
          setState('idle');
        } catch {
          setState('error');
        }
      }}
    >
      <h2 className="display text-[24px]">How was {order.restaurant.name}?</h2>
      <div className="-ml-1 mt-2"><Stars value={stars} onPick={setStars} /></div>
      {stars > 0 && (
        <>
          <textarea aria-label="Anything to add?" placeholder="Anything to add? (optional)" maxLength={300} value={comment} onChange={(e) => setComment(e.target.value)} className="field mt-3 !h-20 py-2.5" />
          <div className="mt-3 flex items-center gap-3"><button className="btn btn-brand" disabled={state === 'busy'}>Save rating</button><span className="text-[13px] text-ink-3">Only you can see this.</span></div>
        </>
      )}
      {state === 'error' && <p role="alert" className="mt-2 text-[14px] text-danger">Couldn’t save that. Try again.</p>}
    </form>
  );
}
