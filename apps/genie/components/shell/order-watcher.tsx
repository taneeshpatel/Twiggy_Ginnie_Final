'use client';
import { useEffect } from 'react';
import type { Cart, Order } from '@twiggy/contracts';
import { onLive } from '@/lib/live-events';
import { useCart } from '@/lib/store/cart';
import { useChat } from '@/lib/store/chat';
import { isActive, useOrders } from '@/lib/store/orders';

/**
 * Pushes order status changes into the conversation and keeps the cart in step
 * (G3). The server's live stream also brings changes made from another client
 * (Claude Desktop, another tab); polling stays on as a fallback.
 */
export function OrderWatcher({ userId }: { userId: string }) {
  const load = useOrders((s) => s.load);
  const loaded = useOrders((s) => s.loaded);

  useEffect(() => {
    if (!loaded) void load();
  }, [loaded, load]);

  useEffect(() => {
    const t = setInterval(async () => {
      if (!Object.values(useOrders.getState().byId).some(isActive)) return;
      const changed = await useOrders.getState().poll();
      for (const o of changed) useChat.getState().pushStatus(o);
    }, 5000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => onLive(userId, {
    'order.status_changed': (data) => {
      const { order } = JSON.parse(data) as { order: Order };
      const prev = useOrders.getState().byId[order.order_id];
      useOrders.getState().upsert(order);
      if (prev && prev.status !== order.status) useChat.getState().pushStatus(order);
    },
    'order.rider_moved': (data) => {
      const { order_id, lat, lng } = JSON.parse(data) as { order_id: string; lat: number; lng: number };
      useOrders.getState().moveRider(order_id, { lat, lng });
    },
    'cart.updated': (data) => useCart.getState().set((JSON.parse(data) as { cart: Cart }).cart),
  }), [userId]);

  return null;
}
