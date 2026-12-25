'use client';
import Link from 'next/link';
import { use, useState } from 'react';
import { PartnerShell } from '@/components/partner/shell';
import { BoardContext, useBoard } from '@/components/partner/board';
import { Switch } from '@/components/ui/switch';
import { twiggy } from '@/lib/client';
import { useRoles } from '@/lib/store/roles';
import { useShop } from '@/lib/store/shop';

export default function KitchenLayout({ children, params }: { children: React.ReactNode; params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const mine = useRoles((s) => s.roles?.restaurants.find((r) => r.restaurant_id === id));
  if (!mine) {
    return (
      <PartnerShell title="Restaurant">
        <div className="page"><h1 className="display pt-3 text-[26px]">You don’t run this restaurant</h1><Link href="/partner" className="btn btn-line mt-5">Partner home</Link></div>
      </PartnerShell>
    );
  }
  return <Kitchen id={id}>{children}</Kitchen>;
}

function Kitchen({ id, children }: { id: string; children: React.ReactNode }) {
  const board = useBoard(id);
  const [switching, setSwitching] = useState(false);
  const mine = useRoles((s) => s.roles!.restaurants.find((r) => r.restaurant_id === id)!);
  const restaurant = board.data?.restaurant ?? mine;
  const base = `/partner/${id}`;

  async function setOpen(on: boolean) {
    setSwitching(true);
    try {
      await twiggy().setOpen(id, on);
      await board.reload();
      void useRoles.getState().load();
    } catch (e) {
      useShop.getState().say(e instanceof Error ? e.message : 'Couldn’t change that.', 'error');
    }
    setSwitching(false);
  }

  return (
    <BoardContext value={board}>
      <PartnerShell
        title={restaurant.name} sub={restaurant.city}
        action={
          <div className="flex items-center gap-2.5">
            <span className="text-[15px] font-semibold max-sm:sr-only">{restaurant.is_open ? 'Taking orders' : 'Closed'}</span>
            <Switch onDark on={restaurant.is_open} label="Take orders" disabled={switching} onChange={(on) => void setOpen(on)} />
          </div>
        }
        links={[
          { href: base, label: 'Orders', count: board.data?.orders.filter((o) => o.status !== 'OUT_FOR_DELIVERY').length },
          { href: `${base}/menu`, label: 'Menu' },
          { href: `${base}/past`, label: 'Past orders' },
          { href: `${base}/details`, label: 'Details' },
        ]}
      >
        {children}
      </PartnerShell>
    </BoardContext>
  );
}
