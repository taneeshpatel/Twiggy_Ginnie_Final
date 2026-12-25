'use client';
import { useState } from 'react';
import clsx from 'clsx';
import { ALLERGEN_LABEL, formatINR } from '@twiggy/contracts';
import { Dialog } from '@/components/ui/dialog';
import { FoodMark, Rating, Spice } from '@/components/ui/marks';
import { type DishGroup, optionName } from '@/lib/shop';
import { useCart } from '@/lib/store/cart';
import { useShop } from '@/lib/store/shop';
import { AddressDialog } from './address-dialog';
import { Stepper } from './add-button';
import { blockedText } from './dish-item';

function Options({ group }: { group: DishGroup }) {
  const { choose, add } = useShop();
  const busy = useCart((s) => s.busy);
  const [picked, setPicked] = useState(group.allowed[0]?.dish_id);
  const [quantity, setQuantity] = useState(1);
  const dish = group.allowed.find((d) => d.dish_id === picked);
  return (
    <Dialog title={group.name} onClose={() => choose(null)}>
      <fieldset className="px-5 py-2">
        <legend className="sr-only">Choose an option</legend>
        {group.options.map((d) => (
          <label key={d.dish_id} className={clsx('flex items-start gap-3 border-b border-rule py-3.5 last:border-0', d.allowed_for_you ? 'cursor-pointer' : 'opacity-55')}>
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-2 text-[15px] font-medium"><FoodMark type={d.veg_type} />{optionName(d.name)}</span>
              <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[14px] text-ink-3">
                <Rating value={d.rating} /><span>{d.eta_minutes} min</span>
                <Spice level={d.spice_level} />
                {d.jain_friendly && <span className="text-leaf">Jain</span>}
              </span>
              {d.allergens.length > 0 && <span className="block text-[13px] text-ink-3">Lists {d.allergens.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(', ')}</span>}
              {!d.allowed_for_you && <span className="block text-[13px] font-medium text-ink">{blockedText(d)}</span>}
            </span>
            <span className="text-[15px] tabular-nums">{formatINR(d.price_inr)}</span>
            <input type="radio" name="option" checked={picked === d.dish_id} disabled={!d.allowed_for_you} onChange={() => setPicked(d.dish_id)} className="mt-0.5 size-[18px] accent-accent" />
          </label>
        ))}
      </fieldset>
      <div className="sticky bottom-0 flex items-center gap-3 border-t border-rule bg-card px-5 py-3.5">
        <Stepper quantity={quantity} name={group.name} onLess={() => setQuantity(Math.max(1, quantity - 1))} onMore={() => setQuantity(quantity + 1)} className="!h-11" />
        <button
          className="btn btn-brand h-11 flex-1"
          disabled={!dish || busy}
          onClick={async () => {
            if (!dish) return;
            await add({ dish_id: dish.dish_id, name: dish.name, quantity });
            choose(null);
          }}
        >
          {dish ? `Add · ${formatINR(dish.price_inr * quantity)}` : 'Nothing here suits you'}
        </button>
      </div>
    </Dialog>
  );
}

export function Toast() {
  const toast = useShop((s) => s.toast);
  return (
    <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-[190px] z-50 flex justify-center px-4 md:bottom-6">
      {toast && <span className="animate-rise max-w-md rounded-lg bg-ink px-4 py-2.5 text-[14px] text-white">{toast.text}</span>}
    </div>
  );
}

/** Everything that can open over a shopping page. Mounted once, in the app layout. */
export function ShopDialogs() {
  const { choosing, conflict, addressOpen, dismiss, replaceCart } = useShop();
  const current = useCart((s) => s.cart?.restaurant?.name);
  return (
    <>
      {choosing && <Options key={choosing.key} group={choosing} />}
      {addressOpen && <AddressDialog />}
      {conflict && (
        <Dialog title="Start a new cart?" onClose={dismiss}>
          <div className="px-5 py-5">
            <p className="text-[15px] leading-relaxed text-ink-2">Your cart has dishes from {current ?? 'another restaurant'}. One order comes from one restaurant, so adding this clears them.</p>
            <div className="mt-5 flex gap-2">
              <button className="btn btn-line h-11 flex-1" onClick={dismiss}>Keep my cart</button>
              <button className="btn btn-brand h-11 flex-1" onClick={() => void replaceCart()}>Start new cart</button>
            </div>
          </div>
        </Dialog>
      )}
      <Toast />
    </>
  );
}
