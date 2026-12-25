'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import clsx from 'clsx';
import { AccountMenu } from '@/components/shell/top-bar';
import { Wordmark } from '@/components/ui/marks';
import { useSession } from '@/lib/store/session';

export interface PartnerLink { href: string; label: string; count?: number }

/** Dark bar, so nobody mistakes work for ordering; the side's own pages at the left (on top on a small screen), and the page. */
export function PartnerShell({ title, sub, action, links = [], children }: { title: string; sub?: string; action?: React.ReactNode; links?: PartnerLink[]; children: React.ReactNode }) {
  const profile = useSession((s) => s.profile)!;
  const path = usePathname();
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[190px_minmax(0,1fr)] lg:grid-rows-[68px_1fr]">
      <header className="sticky top-0 z-30 flex min-h-14 items-center gap-x-3 bg-night px-4 text-white lg:col-span-2 lg:h-[68px] lg:px-5">
        <Link href="/partner" aria-label="Partner home" className="shrink-0 max-sm:[&_.display]:hidden"><Wordmark /></Link>
        <p className="min-w-0 flex-1 truncate text-[16px] font-bold">{title}{sub && <span className="ml-2 font-normal text-white/75">{sub}</span>}</p>
        {action}
        <AccountMenu profile={profile} links={[]} className="" />
      </header>
      {links.length > 0 && (
        <nav aria-label={title} className="flex overflow-x-auto border-b border-rule bg-card px-3 [scrollbar-width:none] lg:sticky lg:top-[68px] lg:block lg:h-[calc(100dvh-68px)] lg:border-b-0 lg:border-r lg:p-2.5">
          {links.map((l) => (
            <Link
              key={l.href} href={l.href} aria-current={path === l.href ? 'page' : undefined}
              className={clsx('flex shrink-0 items-center justify-between gap-2 px-3 text-[15.5px] font-bold max-lg:border-b-[3px] max-lg:py-2.5 lg:mb-1 lg:h-11 lg:rounded-full lg:px-4', path === l.href ? 'text-accent max-lg:border-accent lg:bg-paper-2' : 'text-ink-2 hover:text-ink max-lg:border-transparent lg:hover:bg-paper-2')}
            >
              {l.label}{!!l.count && <span className="tabular-nums">{l.count}</span>}
            </Link>
          ))}
        </nav>
      )}
      <main className={clsx('@container min-w-0', !links.length && 'lg:col-span-2')}>{children}</main>
    </div>
  );
}
