'use client';
import { useState } from 'react';
import clsx from 'clsx';
import { ALLERGEN_LABEL, type DishCard, formatINR } from '@twiggy/contracts';
import { DishPhoto } from '@/components/shop/photo';
import { FoodMark, Rating, Spice } from '@/components/ui/marks';
import { IconCheck, IconPlus } from '@/components/ui/icons';
import { twiggy } from '@/lib/client';
import { useCart } from '@/lib/store/cart';
import { useChat } from '@/lib/store/chat';

const REASON: Record<string, string> = {
  DIET: 'Not for your diet',
  ALLERGEN: 'Contains your allergen',
  RESTAURANT_CLOSED: 'Restaurant closed',
  SOLD_OUT: 'Sold out',
  OTHER_CITY: 'Other city',
};

/** A dish Genie suggests. */
export function DishRow({ dish }: { dish: DishCard }) {
  const run = useCart((s) => s.run);
  const constraints = useChat((s) => s.thread.constraints);
  const answering = useChat((s) => s.busy);
  const [state, setState] = useState<'idle' | 'busy' | 'added' | 'error'>('idle');
  const [msg, setMsg] = useState<string | null>(null);
  const blocked = !dish.allowed_for_you;

  async function add(replaceRestaurant = false) {
    setState('busy');
    setMsg(null);
    const ok = await run(() => twiggy().addToCart(dish.dish_id, 1, { constraints, replaceRestaurant }));
    if (ok) {
      setState('added');
      setTimeout(() => setState('idle'), 1600);
    } else {
      setState('error');
      setMsg(useCart.getState().error);
    }
  }

  return (
    <div className="flex items-start gap-3 py-2.5">
      <DishPhoto name={dish.name} className={clsx('size-16 shrink-0', blocked && 'grayscale')} />
      <div className={clsx('min-w-0 flex-1', blocked && 'opacity-60')}>
        <div className="flex items-start gap-1.5 font-semibold leading-tight"><FoodMark type={dish.veg_type} className="mt-[3px]" />{dish.name}</div>
        <div className="mt-0.5 truncate text-[15px] text-ink-3">{dish.restaurant_name}</div>
        <div className="flex flex-wrap items-center gap-x-2.5 text-[15px] text-ink-3">
          <span className="font-bold tabular-nums text-ink">{formatINR(dish.price_inr)}</span>
          <span className="tabular-nums">{dish.eta_minutes} min</span>
          <Rating value={dish.rating} />
          <Spice level={dish.spice_level} />
        </div>
        {dish.allergens.length > 0 && <div className="text-[13.5px] text-ink-3">Lists {dish.allergens.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(', ')}</div>}
        {blocked && <div className="text-[13.5px] font-semibold text-danger">{dish.blocked_reasons.map((r) => REASON[r] ?? r).join(' · ')}</div>}
        {msg && (
          <div className="mt-1 text-[14px] text-danger" role="alert">
            {msg}
            {/Your cart has items from/.test(msg) && <button className="ml-1.5 font-semibold underline underline-offset-2" onClick={() => add(true)}>Start a new cart</button>}
          </div>
        )}
      </div>
      {!blocked && (
        <button
          onClick={() => add()} disabled={state === 'busy' || answering} aria-label={`Add ${dish.name} to cart`}
          className={clsx('grid size-10 shrink-0 place-items-center rounded-full transition-colors', state === 'added' ? 'bg-leaf text-white' : 'bg-brand text-on-brand hover:bg-brand-2 disabled:opacity-50')}
        >
          {state === 'added' ? <IconCheck /> : <IconPlus size={18} strokeWidth={2} />}
        </button>
      )}
    </div>
  );
}
