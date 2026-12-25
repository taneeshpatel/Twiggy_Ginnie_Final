'use client';
import { create } from 'zustand';
import type { Order } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';

interface OrdersState {
  byId: Record<string, Order>;
  loaded: boolean;
  error: string | null;
  load: () => Promise<void>;
  upsert: (o: Order) => void;
  moveRider: (id: string, at: { lat: number; lng: number }) => void;
  /** Re-reads active orders; returns those whose status changed. */
  poll: () => Promise<Order[]>;
}

export const isActive = (o: Order) => o.status !== 'DELIVERED' && o.status !== 'CANCELLED';

export const useOrders = create<OrdersState>((set, get) => ({
  byId: {},
  loaded: false,
  error: null,
  load: async () => {
    try {
      const list = await twiggy().listOrders();
      set({ byId: Object.fromEntries(list.map((o) => [o.order_id, o])), loaded: true, error: null });
    } catch (e) {
      set({ error: e instanceof Error ? e.message : 'Couldn’t load your orders.' });
    }
  },
  // An order from a Genie reply has no `live`: keep what is known until the server's next update.
  upsert: (o) => set((s) => ({ byId: { ...s.byId, [o.order_id]: { ...o, live: o.live ?? s.byId[o.order_id]?.live } } })),
  moveRider: (id, at) => set((s) => {
    const order = s.byId[id];
    if (!order?.live?.rider) return s;
    return { byId: { ...s.byId, [id]: { ...order, live: { ...order.live, rider: { ...order.live.rider, ...at } } } } };
  }),
  poll: async () => {
    const active = Object.values(get().byId).filter(isActive);
    const changed: Order[] = [];
    for (const o of active) {
      try {
        const next = await twiggy().trackOrder(o.order_id);
        if (next.status !== o.status) changed.push(next);
        get().upsert(next);
      } catch {
        /* ignore transient errors; next poll retries */
      }
    }
    return changed;
  },
}));
