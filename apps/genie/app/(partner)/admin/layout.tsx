'use client';
import { AdminShell } from '@/components/partner/admin';
import { PartnerShell } from '@/components/partner/shell';
import { useRoles } from '@/lib/store/roles';

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const admin = useRoles((s) => s.roles!.is_admin);
  if (!admin) return <PartnerShell title="Admin"><div className="page"><h1 className="display pt-3 text-[26px]">This page is for Twiggy’s admins</h1></div></PartnerShell>;
  return <AdminShell>{children}</AdminShell>;
}
