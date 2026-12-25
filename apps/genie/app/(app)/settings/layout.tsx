'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef } from 'react';
import { useSignOut } from '@/components/shell/top-bar';
import { useSession } from '@/lib/store/session';

const TABS = [
  { href: '/settings', label: 'Diet and allergies' },
  { href: '/settings/addresses', label: 'Addresses' },
  { href: '/settings/favourites', label: 'Favourites' },
  { href: '/settings/security', label: 'Password and sign-in' },
  { href: '/settings/connections', label: 'Connect an assistant' },
  { href: '/settings/memory', label: 'Genie’s memory' },
];

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const profile = useSession((s) => s.profile)!;
  const signOut = useSignOut();
  const tabs = useRef<HTMLElement>(null);
  // On a phone the tabs scroll sideways, and the open one can be out of sight.
  // The braces matter: newer browsers return a Promise here, and React takes what an effect returns for its clean-up.
  useEffect(() => { tabs.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' }); }, [path]);
  return (
    <div className="page max-w-[1240px]">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-3 pb-5">
        <div className="min-w-0 flex-1 max-md:basis-full">
          <h1 className="truncate display text-[34px] md:text-[44px]">{profile.name}</h1>
          <p className="truncate text-[16px] text-ink-3">{profile.email}</p>
        </div>
        <Link href="/partner" className="btn btn-line btn-sm">Partner with Twiggy</Link>
        <button className="btn btn-line btn-sm" onClick={() => void signOut()}>Sign out</button>
      </div>
      <nav ref={tabs} className="shelf -mx-4.5 mb-5 gap-2 px-4.5 md:mx-0 md:px-0" aria-label="Account">
        {TABS.map((t) => (
          <Link key={t.href} href={t.href} aria-current={path === t.href ? 'page' : undefined} className="chip shrink-0 aria-[current]:bg-ink aria-[current]:text-white">{t.label}</Link>
        ))}
      </nav>
      {children}
      <p className="pt-10 text-[15px] text-ink-3">Photos show the dish, not the restaurant’s own plate. <Link href="/credits" className="underline underline-offset-2 hover:text-ink">Photo credits</Link>, <Link href="/privacy" className="underline underline-offset-2 hover:text-ink">privacy and terms</Link></p>
    </div>
  );
}
