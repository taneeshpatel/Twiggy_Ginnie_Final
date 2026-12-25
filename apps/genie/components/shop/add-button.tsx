'use client';
import clsx from 'clsx';
import { IconMinus, IconPlus } from '@/components/ui/icons';
import { twiggy } from '@/lib/client';
import type { DishGroup } from '@/lib/shop';
import { useCart } from '@/lib/store/cart';
import { useShop } from '@/lib/store/shop';

export function Stepper({ quantity, name, onLess, onMore, busy, className }: { quantity: number; name: string; onLess: () => void; onMore: () => void; busy?: boolean; className?: string }) {
  return (
    <div className={clsx('inline-flex h-[42px] w-[104px] items-center justify-between rounded-full bg-brand text-on-brand', className)}>
      <button onClick={onLess} disabled={busy} aria-label={`One fewer ${name}`} className="grid h-full flex-1 place-items-center rounded-l-full hover:bg-brand-2"><IconMinus size={17} strokeWidth={2} /></button>
      <span className="min-w-5 text-center text-[17px] font-bold tabular-nums" aria-label={`Quantity ${quantity}`}>{quantity}</span>
      <button onClick={onMore} disabled={busy || quantity >= 50} aria-label={`One more ${name}`} className="grid h-full flex-1 place-items-center rounded-r-full hover:bg-brand-2"><IconPlus size={17} strokeWidth={2} /></button>
    </div>
  );
}

/** Sits on a dish's photo: a plus, then − 1 +. A dish with several options asks which one, every time one is added. */
export function AddButton({ group }: { group: DishGroup }) {
  const { cart, busy, run } = useCart();
  const { add, choose, say } = useShop();
  const ids = new Set(group.options.map((o) => o.dish_id));
  const lines = cart?.items.filter((i) => ids.has(i.dish_id)) ?? [];
  const last = lines[lines.length - 1];
  const quantity = lines.reduce((n, i) => n + i.quantity, 0);

  const sizes = group.options.length > 1;

  async function change(to: number) {
    if (!last) return;
    const ok = await run(() => (to > 0 ? twiggy().updateCartItem(last.dish_id, to) : twiggy().removeCartItem(last.dish_id)));
    if (!ok) say(useCart.getState().error ?? 'Couldn’t change that.', 'error');
    else if (lines.length > 1) say(`Took off one ${last.name}`);
  }

  if (last) return <Stepper quantity={quantity} name={group.name} busy={busy} onLess={() => void change(last.quantity - 1)} onMore={() => (sizes ? choose(group) : void change(last.quantity + 1))} className="absolute bottom-0 right-0" />;
  const only = group.allowed.length === 1 && group.options.length === 1 ? group.allowed[0]! : null;
  return (
    <button
      onClick={() => (only ? void add({ dish_id: only.dish_id, name: only.name, quantity: 1 }) : choose(group))}
      disabled={busy || !group.allowed.length}
      aria-label={`Add ${group.name}`}
      className="absolute bottom-0 right-0 grid size-[42px] place-items-center rounded-full bg-brand text-on-brand transition-colors hover:bg-brand-2"
    >
      <IconPlus size={20} strokeWidth={2} />
    </button>
  );
}
