'use client';
import { create } from 'zustand';
import type { Roles } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';

interface RolesState {
  roles: Roles | null;
  /** Why the last load failed. */
  error: string | null;
  load: () => Promise<void>;
}

/** What else this account may do. Only for showing the right screens: the server checks every request. */
export const useRoles = create<RolesState>((set) => ({
  roles: null,
  error: null,
  load: async () => {
    try {
      set({ roles: await twiggy().roles(), error: null });
    } catch (e) {
      set({ error: e instanceof Error ? e.message : 'Couldn’t load your account.' });
    }
  },
}));

export function roleLinks(roles: Roles | null): [string, string][] {
  return [
    ...(roles?.restaurants.map((r): [string, string] => [`/partner/${r.restaurant_id}`, r.name]) ?? []),
    ...(roles?.rider ? [['/rider', 'Deliveries'] as [string, string]] : []),
    ...(roles?.is_admin ? [['/admin', 'Admin'] as [string, string]] : []),
    ['/partner', 'Partner with Twiggy'],
  ];
}
