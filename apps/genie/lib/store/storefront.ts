'use client';
import { create } from 'zustand';
import type { Profile } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';
import { type Shop, toShop } from '@/lib/shop';

interface StorefrontState {
  shops: Shop[];
  /** Whose view is loaded: diet, allergies and address all change it. */
  key: string | null;
  error: string | null;
  load: (profile: Profile) => Promise<void>;
  /** Prices, stock and opening change during the day. Reads them again when the ones on screen are over a minute old. */
  freshen: (profile: Profile) => Promise<void>;
}

const MAX_AGE_MS = 60_000;
let loadedAt = 0;

export const useStorefront = create<StorefrontState>((set, get) => ({
  shops: [],
  key: null,
  error: null,
  load: async (profile) => {
    const key = JSON.stringify([profile.user_id, profile.diet, profile.allergens, profile.other_allergies, profile.address]);
    if (get().key === key && !get().error) return;
    set((s) => ({ key, error: null, shops: s.key === key ? s.shops : [] }));
    try {
      const data = await twiggy().storefront(profile.address.city);
      if (get().key !== key) return;
      loadedAt = Date.now();
      set({ shops: data.restaurants.map(toShop) });
    } catch (e) {
      if (get().key === key) set({ error: e instanceof Error ? e.message : 'Couldn’t load restaurants.' });
    }
  },
  freshen: async (profile) => {
    const { key, shops } = get();
    if (!shops.length || Date.now() - loadedAt < MAX_AGE_MS) return;
    loadedAt = Date.now(); // one at a time
    try {
      const data = await twiggy().storefront(profile.address.city);
      if (get().key === key) set({ shops: data.restaurants.map(toShop) });
    } catch {
      /* the menu on screen is better than none, and the server checks every dish again */
    }
  },
}));
