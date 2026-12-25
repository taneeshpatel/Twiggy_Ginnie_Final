'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import clsx from 'clsx';
import { formatINR } from '@twiggy/contracts';
import { useCart } from '@/lib/store/cart';
import { isDetail } from './nav';

/** Phones only, while picking dishes: the cart within thumb's reach, beside Genie's button. */
export function CartBar() {
  const path = usePathname();
  const cart = useCart((s) => s.cart);
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;
  if (!count || !/^\/(restaurants|search)/.test(path)) return null;
  return (
    <Link
      href="/cart"
      className={clsx(
        'animate-rise fixed left-3 right-[92px] z-20 flex h-[62px] items-center justify-between gap-3 rounded-full bg-brand px-6 text-[18px] font-bold text-on-brand shadow-[0_8px_20px_-8px_rgba(36,22,15,.6)] md:hidden',
        isDetail(path) ? 'bottom-[calc(14px+env(safe-area-inset-bottom))]' : 'bottom-[calc(74px+env(safe-area-inset-bottom))]',
      )}
    >
      <span className="truncate tabular-nums">{count} item{count === 1 ? '' : 's'} · {formatINR(cart!.total_inr)}</span>
      <span className="shrink-0">View cart</span>
    </Link>
  );
}
