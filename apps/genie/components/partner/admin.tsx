'use client';
import { createContext, use } from 'react';
import type { ApplicationForAdmin, LiveOrder } from '@twiggy/contracts';
import { PartnerShell } from '@/components/partner/shell';
import { twiggy } from '@/lib/client';
import { useLiveData } from '@/lib/use-live';

/** Loaded once for all of the admin's pages, so the counts beside the links are always right. */
function useAdminData() {
  return {
    requests: useLiveData<ApplicationForAdmin[]>(() => twiggy().applications(), ['admin.changed']),
    orders: useLiveData<LiveOrder[]>(() => twiggy().liveOrders(), ['admin.changed']),
  };
}

const AdminContext = createContext<ReturnType<typeof useAdminData> | null>(null);
export const useAdmin = () => use(AdminContext)!;

export function AdminShell({ children }: { children: React.ReactNode }) {
  const admin = useAdminData();
  const stuck = admin.orders.data?.filter((o) => o.stuck).length;
  return (
    <AdminContext value={admin}>
      <PartnerShell
        title="Admin"
        links={[
          { href: '/admin', label: 'Requests', count: admin.requests.data?.filter((a) => a.status === 'pending').length },
          { href: '/admin/orders', label: stuck ? 'Stuck orders' : 'Orders', count: stuck || admin.orders.data?.length },
          { href: '/admin/riders', label: 'Riders' },
          { href: '/admin/restaurants', label: 'Restaurants' },
        ]}
      >
        {children}
      </PartnerShell>
    </AdminContext>
  );
}
