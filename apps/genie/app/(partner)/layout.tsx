'use client';
import { useEffect } from 'react';
import { FullPageLoader, LoadFailed, useRequireProfile } from '@/components/shell/guard';
import { Toast } from '@/components/shop/dialogs';
import { useRoles } from '@/lib/store/roles';

/** The restaurant's, rider's and admin's pages. No cart and no Genie: people here are at work. */
export default function PartnerLayout({ children }: { children: React.ReactNode }) {
  const profile = useRequireProfile();
  const roles = useRoles((s) => s.roles);
  const error = useRoles((s) => s.error);
  const load = useRoles((s) => s.load);
  useEffect(() => { if (profile) void load(); }, [profile, load]);
  if (profile && !roles && error) return <LoadFailed title="This page couldn’t open" reason={error} onRetry={load} />;
  if (!profile || !roles) return <FullPageLoader />;
  return <>{children}<Toast /></>;
}
