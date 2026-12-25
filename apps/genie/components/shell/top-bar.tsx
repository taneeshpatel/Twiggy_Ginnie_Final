'use client';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef } from 'react';
import clsx from 'clsx';
import { type Profile, formatINR } from '@twiggy/contracts';
import { IconBag, IconChevron, IconChevronDown, IconPin, IconSearch, IconX } from '@/components/ui/icons';
import { Wordmark } from '@/components/ui/marks';
import { useMenu } from '@/components/ui/use-menu';
import { useCart } from '@/lib/store/cart';
import { isActive, useOrders } from '@/lib/store/orders';
import { roleLinks, useRoles } from '@/lib/store/roles';
import { useSession } from '@/lib/store/session';
import { useSearch } from '@/lib/store/search';
import { useShop } from '@/lib/store/shop';
import { NAV, isCurrent, isDetail } from './nav';

export function useSignOut() {
  const logout = useSession((s) => s.logout);
  return async () => {
    try {
      await logout();
    } catch (e) {
      useShop.getState().say(e instanceof Error ? e.message : 'Couldn’t sign you out.', 'error');
    }
  };
}

const ACCOUNT = [
  ['/settings', 'Diet and allergies'],
  ['/settings/addresses', 'Addresses'],
  ['/orders', 'Orders'],
  ['/settings/security', 'Password and sign-in'],
  ['/settings/connections', 'Connect an assistant'],
  ['/settings/memory', 'What Genie remembers'],
] as const;

/** The same menu on every side of Twiggy. `links` are the current side's own pages. */
export function AccountMenu({ profile, links = ACCOUNT, className = 'hidden md:block', tone = 'orange' }: { profile: Profile; tone?: 'orange' | 'white' | 'split'; links?: readonly (readonly [string, string])[]; className?: string }) {
  const roles = useRoles((s) => s.roles);
  const path = usePathname();
  const { open, setOpen, ref } = useMenu();
  const signOut = useSignOut();

  useEffect(() => { if (open) void useRoles.getState().load(); }, [open]);

  const sides = roleLinks(roles).filter(([href]) => !path.startsWith(href));
  const item = 'block px-4 py-2 text-[16px] text-ink-2 hover:bg-paper-2 hover:text-ink';
  const initials = profile.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
  return (
    <div className={clsx('relative', className)} ref={ref}>
      <button onClick={() => setOpen((v) => !v)} aria-haspopup="menu" aria-expanded={open} className={clsx('grid size-10 place-items-center rounded-full text-[15px] font-bold', tone === 'orange' ? 'bg-white/20 text-white hover:bg-white/30' : 'bg-paper-3 text-ink hover:bg-paper-2', tone === 'split' && '@3xl:bg-white/20 @3xl:text-white @3xl:hover:bg-white/30')}>
        {initials}
        <span className="sr-only">Account menu</span>
      </button>
      {open && (
        <div role="menu" className="animate-rise absolute right-0 top-12 w-64 overflow-hidden rounded-xl border border-rule bg-card py-1 text-ink shadow-[0_8px_24px_-12px_rgba(36,22,15,.35)]">
          <div className="border-b border-rule px-4 py-2.5">
            <div className="truncate text-[17px] font-bold">{profile.name}</div>
            <div className="truncate text-[14px] text-ink-3">{profile.email}</div>
          </div>
          {links.map(([href, label]) => <Link key={href} role="menuitem" href={href} onClick={() => setOpen(false)} className={item}>{label}</Link>)}
          <div className="border-t border-rule">
            {links !== ACCOUNT && <Link role="menuitem" href="/" onClick={() => setOpen(false)} className={item}>Order food</Link>}
            {sides.map(([href, label]) => <Link key={href} role="menuitem" href={href} onClick={() => setOpen(false)} className={item}>{label}</Link>)}
          </div>
          <button role="menuitem" className="block w-full border-t border-rule px-4 py-2.5 text-left text-[16px] text-ink-2 hover:bg-paper-2 hover:text-ink" onClick={() => void signOut()}>Sign out</button>
        </div>
      )}
    </div>
  );
}

/** The search box, on the home page and above the results. Typing anywhere in it opens the results. */
function SearchBox() {
  const path = usePathname();
  const router = useRouter();
  const { q, setQ } = useSearch();
  const here = path === '/search';
  const going = useRef(false);

  useEffect(() => {
    going.current = false;
    if (!here) setQ('');
  }, [here, setQ]);

  function goThere() {
    if (here || going.current) return;
    going.current = true;
    router.push('/search');
  }

  return (
    <div role="search" className="relative">
      <IconSearch size={21} className="pointer-events-none absolute left-5 top-1/2 -translate-y-1/2 text-brand" />
      <input
        id="site-search" aria-label="Search dishes or restaurants" placeholder="Search for a dish or a restaurant" autoComplete="off" maxLength={80}
        value={q} onClick={goThere} onChange={(e) => { setQ(e.target.value); goThere(); }}
        className="h-[50px] w-full rounded-full bg-white pl-[52px] pr-14 text-[17px] text-ink placeholder:text-ink-3 focus:outline-2 focus:outline-offset-1 focus:outline-ink md:h-[58px] md:text-[18px]"
      />
      {q && <button onClick={() => { setQ(''); document.getElementById('site-search')?.focus(); }} aria-label="Clear search" className="absolute right-2.5 top-1/2 grid size-10 -translate-y-1/2 place-items-center rounded-full text-ink-3 hover:bg-paper-2"><IconX /></button>}
    </div>
  );
}

/** Leaving the cart or a menu goes back to where you were; an address typed by hand goes home. */
function BackButton({ floating }: { floating: boolean }) {
  const router = useRouter();
  return (
    <button onClick={() => (window.history.length > 1 ? router.back() : router.push('/'))} aria-label="Back" className={clsx('-ml-2 grid size-11 shrink-0 place-items-center rounded-full md:hidden', floating && 'pointer-events-auto bg-card shadow-[0_3px_10px_rgba(36,22,15,.25)]')}>
      <IconChevron size={24} className="rotate-180" />
    </button>
  );
}

/**
 * The bar above every page. It takes the colour of the page's top: orange where people choose food, white where they
 * check or follow an order. At the cart it is both, because the orange column there reaches the top of the screen.
 */
export function TopBar({ profile }: { profile: Profile }) {
  const path = usePathname();
  const setAddressOpen = useShop((s) => s.setAddressOpen);
  const cart = useCart((s) => s.cart);
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;
  const searching = path === '/' || path === '/search';
  const menu = path.startsWith('/restaurants/');
  const paying = path === '/cart' && count > 0;
  const tracking = path.startsWith('/orders/');
  const order = useOrders((s) => (tracking ? s.byId[path.split('/')[2]!] : undefined));
  // On a phone the map of an order on its way reaches the top of the screen.
  const overMap = !!order && isActive(order);
  const orange = searching || menu;
  const detail = isDetail(path);
  const hide = detail && 'max-md:hidden';

  return (
    <>
      <header
        className={clsx(
          // Above Genie's pop-up, so the account menu opens over it. A phone's sheet covers everything.
          'sticky top-0 z-30 flex h-[58px] md:z-[45] items-center gap-2.5 px-4.5 md:h-[72px] md:gap-5 md:px-12',
          orange ? 'bg-brand text-white' : 'bg-card text-ink',
          overMap && 'max-md:pointer-events-none max-md:bg-transparent',
          paying && '@3xl:bg-[linear-gradient(to_left,var(--color-brand)_var(--pay),#fff_var(--pay))]',
        )}
      >
        {detail && <BackButton floating={overMap} />}
        {path === '/cart' && <span className="text-[19px] font-bold md:hidden">Your order</span>}
        <Link href="/" aria-label="Twiggy home" className={clsx('shrink-0', hide)}><Wordmark onLight={!orange} /></Link>
        {!tracking && (
          <button onClick={() => setAddressOpen(true)} aria-label={`Delivering to ${profile.address.label}, ${profile.address.line}. Change address`} className={clsx('flex h-11 min-w-0 items-center gap-1.5 rounded-full px-1 text-left text-[16.5px] max-md:ml-auto md:max-w-[300px]', hide)}>
            <IconPin size={19} className="shrink-0" />
            <span className="min-w-0 truncate"><b>{profile.address.label}</b><span className="max-md:hidden"> {profile.address.line}</span></span>
            <IconChevronDown size={15} className="shrink-0" />
          </button>
        )}
        <Link href="/orders" aria-current={path === '/orders' ? 'page' : undefined} className={clsx('ml-auto rounded-full px-1 py-2 text-[16.5px] font-bold underline-offset-[6px] hover:underline aria-[current]:underline max-md:hidden', paying && '@3xl:text-white')}>Orders</Link>
        {count > 0 && path !== '/cart' && !tracking && (
          <Link
            href="/cart" aria-label={`View cart, ${count} item${count === 1 ? '' : 's'}, ${formatINR(cart!.total_inr)}`}
            className={clsx('flex h-11 shrink-0 items-center gap-2 rounded-full px-4 text-[16px] font-bold tabular-nums max-md:h-10 max-md:px-3', orange ? 'bg-white text-accent' : 'bg-brand text-on-brand hover:bg-brand-2', hide)}
          >
            <IconBag size={19} /><span className="max-md:hidden">{count} · {formatINR(cart!.total_inr)}</span><span className="md:hidden">{count}</span>
          </Link>
        )}
        <AccountMenu profile={profile} tone={orange ? 'orange' : paying ? 'split' : 'white'} />
      </header>
      {searching && <div className="bg-brand px-4.5 pb-4 pt-0.5 md:px-12 md:pb-5 md:pt-1"><SearchBox /></div>}
    </>
  );
}

/** Phones only. */
export function BottomNav() {
  const path = usePathname();
  if (isDetail(path)) return null;
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 flex h-[62px] border-t border-rule bg-card pb-[env(safe-area-inset-bottom)] [box-sizing:content-box] md:hidden" aria-label="Main">
      {NAV.map((n) => {
        const on = isCurrent(path, n);
        return (
          <Link key={n.href} href={n.href} aria-current={on ? 'page' : undefined} className={clsx('flex flex-1 flex-col items-center justify-center gap-0.5 text-[14px] font-semibold', on ? 'text-accent' : 'text-ink-3')}>
            <n.Icon size={22} />{n.label}
          </Link>
        );
      })}
    </nav>
  );
}
