import { IconHome, IconReceipt, IconSearch, IconUser } from '@/components/ui/icons';

/** The phone's bottom bar. Genie has its own button, on every page. */
export const NAV = [
  { href: '/', label: 'Home', Icon: IconHome, match: ['/restaurants'] },
  { href: '/search', label: 'Search', Icon: IconSearch, match: [] },
  { href: '/orders', label: 'Orders', Icon: IconReceipt, match: ['/group', '/join'] },
  { href: '/settings', label: 'Account', Icon: IconUser, match: [] },
];

export const isCurrent = (path: string, n: (typeof NAV)[number]) =>
  path === n.href || (n.href !== '/' && path.startsWith(n.href)) || n.match.some((m) => path.startsWith(m));

/** Pages about one thing: a menu, the cart, an order. On a phone they have a way back in place of the bottom bar. */
export const isDetail = (path: string) => path === '/cart' || /^\/(restaurants|orders)\/./.test(path);
