'use client';
import { create } from 'zustand';
import { type Cart, isTwiggyError } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';

interface CartState {
  cart: Cart | null;
  busy: boolean;
  /** Why the cart couldn't be read, as long as there is none to show. */
  missing: string | null;
  error: string | null;
  /** The rule behind the error, for example CART_CONFLICT. */
  code: string | null;
  refresh: () => Promise<void>;
  set: (cart: Cart) => void;
  run: (op: () => Promise<Cart>) => Promise<boolean>;
}

/** The server snapshot is the only source of truth; no optimistic totals. */
export const useCart = create<CartState>((set) => ({
  cart: null,
  busy: false,
  missing: null,
  error: null,
  code: null,
  refresh: async () => {
    try {
      set({ cart: await twiggy().viewCart(), missing: null });
    } catch (e) {
      set({ missing: e instanceof Error ? e.message : 'Couldn’t load your cart.' });
    }
  },
  set: (cart) => set({ cart, error: null, code: null }),
  run: async (op) => {
    set({ busy: true, error: null, code: null });
    try {
      set({ cart: await op(), busy: false });
      return true;
    } catch (e) {
      set({ busy: false, error: e instanceof Error ? e.message : 'Something went wrong.', code: isTwiggyError(e) ? e.code : null });
      return false;
    }
  },
}));
