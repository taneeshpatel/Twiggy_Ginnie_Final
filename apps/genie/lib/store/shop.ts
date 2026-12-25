'use client';
import { create } from 'zustand';
import { ErrorCode, type Order } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';
import { type PendingDish, rememberDish } from '@/lib/return-to';
import type { DishGroup } from '@/lib/shop';
import { useCart } from './cart';

type Item = PendingDish;

interface ShopState {
  /** The dish whose options are open. */
  choosing: DishGroup | null;
  /** The cart belongs to another restaurant; these items would replace it. */
  conflict: Item[] | null;
  toast: { text: string; tone: 'info' | 'error' } | null;
  addressOpen: boolean;
  choose: (g: DishGroup | null) => void;
  add: (item: Item, replace?: boolean) => Promise<boolean>;
  reorder: (order: Order, replace?: boolean) => Promise<boolean>;
  replaceCart: () => Promise<boolean>;
  dismiss: () => void;
  say: (text: string, tone?: 'info' | 'error') => void;
  setAddressOpen: (open: boolean) => void;
}

let toastTimer: ReturnType<typeof setTimeout>;

export const useShop = create<ShopState>((set, get) => {
  /** Adds one by one: the server checks each dish, so one that no longer suits you doesn't block the rest. */
  async function addAll(items: Item[], replace: boolean): Promise<boolean> {
    const skipped: string[] = [];
    let added = 0;
    for (const item of items) {
      const ok = await useCart.getState().run(() => twiggy().addToCart(item.dish_id, item.quantity, { replaceRestaurant: replace && added === 0 }));
      if (ok) {
        added++;
        continue;
      }
      const { code, error } = useCart.getState();
      if (code === ErrorCode.CART_CONFLICT && !replace && added === 0) {
        set({ conflict: items });
        return false;
      }
      if (code === ErrorCode.UNAUTHENTICATED) {
        // The session ended. The page goes to sign-in, and the dish is added once they're back.
        if (items.length === 1) rememberDish(item);
        set({ choosing: null });
        return false;
      }
      if (items.length === 1) {
        get().say(error ?? 'Couldn’t add that.', 'error');
        return false;
      }
      skipped.push(item.name);
    }
    if (skipped.length) get().say(added ? `Added, except ${skipped.join(', ')}: not available for you right now.` : 'None of those dishes are available for you right now.', 'error');
    return added > 0;
  }

  return {
    choosing: null,
    conflict: null,
    toast: null,
    addressOpen: false,
    choose: (choosing) => set({ choosing }),
    add: (item, replace = false) => addAll([item], replace),
    reorder: (order, replace = false) => addAll(order.items, replace),
    replaceCart: async () => {
      const items = get().conflict;
      set({ conflict: null });
      return items ? addAll(items, true) : false;
    },
    dismiss: () => set({ conflict: null }),
    say: (text, tone = 'info') => {
      clearTimeout(toastTimer);
      set({ toast: { text, tone } });
      toastTimer = setTimeout(() => set({ toast: null }), 4500);
    },
    setAddressOpen: (addressOpen) => set({ addressOpen }),
  };
});
