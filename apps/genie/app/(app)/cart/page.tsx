'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { ALLERGEN_LABEL, DIET_LABEL, ErrorCode, type Order, formatINR, isTwiggyError } from '@twiggy/contracts';
import { Stepper } from '@/components/shop/add-button';
import { DishPhoto } from '@/components/shop/photo';
import { IconCheck, IconFriends, IconPencil, IconPin } from '@/components/ui/icons';
import { FoodMark } from '@/components/ui/marks';
import { Retry } from '@/components/ui/retry';
import { twiggy } from '@/lib/client';
import { useCart } from '@/lib/store/cart';
import { useGenie } from '@/lib/store/genie';
import { useOrders } from '@/lib/store/orders';
import { useSession } from '@/lib/store/session';
import { useShop } from '@/lib/store/shop';

const STALE: string[] = [ErrorCode.CONFIRMATION_STALE, ErrorCode.CONFIRMATION_EXPIRED, ErrorCode.CONFIRMATION_INVALID];
const NO_ANSWER = 'We couldn’t reach Twiggy, so we don’t know if your order went through. Look in Orders before you try again.';
const CHANGED = 'Something in your order changed, so nothing was placed. Check it and try again.';

/**
 * Places the order even when the answer gets lost on the way. A confirmation places one order at most, so asking again
 * with the same one is safe; if that fails too, a new order in the list says whether it went through.
 */
async function placeSafely(confirmation: string, total: number | undefined, note: string): Promise<Order> {
  const before = new Set((await twiggy().listOrders()).map((o) => o.order_id));
  const lost = (e: unknown) => isTwiggyError(e) && e.code === ErrorCode.UNAVAILABLE;
  try {
    return await twiggy().placeOrder(confirmation, total, note);
  } catch (e) {
    if (!lost(e)) throw e;
  }
  try {
    return await twiggy().placeOrder(confirmation, total, note);
  } catch (e) {
    const placed = (await twiggy().listOrders().catch(() => [])).find((o) => !before.has(o.order_id));
    if (placed) return placed;
    throw lost(e) ? new Error(NO_ANSWER) : e;
  }
}

export default function CartPage() {
  const profile = useSession((s) => s.profile)!;
  const { cart, busy, missing, error: cartError, code, run } = useCart();
  const setAddressOpen = useShop((s) => s.setAddressOpen);
  const router = useRouter();
  const [placing, setPlacing] = useState(false);
  // The check that the server answered with "ask once more". The next press is the second yes to exactly this one.
  const [asked, setAsked] = useState<{ confirmation: string; total: number } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [note, setNote] = useState('');

  const items = cart?.items ?? [];
  const blocked = !!cart?.issues.length;
  const total = cart?.total_inr ?? 0;
  const second = asked?.total === total;

  useEffect(() => { setAsked(null); }, [cart?.cart_version]);

  /**
   * The server checks the order once more when the button is pressed, and it is only placed if that check matches what
   * is on this page. Checking any earlier would cancel an order Genie is showing next to it: only the newest check counts.
   */
  async function place() {
    setNotice(null);
    setPlacing(true);
    try {
      let order: Order;
      if (asked && second) {
        order = await placeSafely(asked.confirmation, total, note);
      } else {
        const preview = await twiggy().previewOrder();
        if (preview.cart.cart_version !== cart!.cart_version || preview.cart.total_inr !== total) {
          await useCart.getState().refresh();
          setNotice(CHANGED);
          return setPlacing(false);
        }
        try {
          order = await placeSafely(preview.confirmation_id, undefined, note);
        } catch (e) {
          if (!isTwiggyError(e) || e.code !== ErrorCode.SECOND_APPROVAL_REQUIRED) throw e;
          setAsked({ confirmation: preview.confirmation_id, total });
          return setPlacing(false);
        }
      }
      useOrders.getState().upsert(order);
      router.push(`/orders/${order.order_id}`);
      await useCart.getState().refresh();
    } catch (e) {
      setPlacing(false);
      setAsked(null);
      await useCart.getState().refresh();
      setNotice(isTwiggyError(e) && STALE.includes(e.code) ? CHANGED : e instanceof Error ? e.message : NO_ANSWER);
    }
  }

  async function shareWithFriends() {
    try {
      const g = await twiggy().createGroup();
      sessionStorage.setItem(`twiggy.invite.${g.group_id}`, `${window.location.origin}/join/${g.invite_token}`);
      router.push(`/group/${g.group_id}`);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : 'Couldn’t share this cart.');
    }
  }

  if (!cart && missing) return <Retry reason={missing} onRetry={() => useCart.getState().refresh()} />;
  if (!cart || (placing && !items.length)) return <div role="status" className="page text-ink-3">{placing ? 'Order placed' : 'Loading your cart…'}</div>;
  if (!items.length) {
    return (
      <div className="page">
        <h1 className="display pt-4 text-[34px] md:text-[48px]">Your cart is empty</h1>
        {notice && <p role="alert" className="mt-4 rounded-lg bg-danger-wash px-4 py-3 text-danger">{notice} <Link href="/orders" className="font-bold underline underline-offset-2">Open Orders</Link></p>}
        <p className="mt-2 text-[18px] text-ink-2">Add a dish and it will wait here until you’re ready.</p>
        <div className="mt-6 flex gap-2"><Link href="/" className="btn btn-brand h-[52px] px-7">Browse restaurants</Link><button onClick={() => useGenie.getState().tap()} className="btn btn-line h-[52px] px-7">Ask Genie</button></div>
      </div>
    );
  }

  const checks = blocked ? [] : [`Suits your ${DIET_LABEL[profile.diet].toLowerCase()} diet`, ...profile.allergens.map((a) => `No ${ALLERGEN_LABEL[a].toLowerCase()} in any dish`), ...profile.other_allergies.map((a) => `Nothing usually made with ${a}. Ask the restaurant to be sure`)];
  const line = 'flex items-center gap-3.5 border-b-[1.5px] border-rule py-5 text-[17px]';
  return (
    <div className="flex min-h-[calc(100dvh-58px)] flex-col justify-between @3xl:grid @3xl:min-h-[calc(100dvh-72px)] @3xl:grid-cols-[minmax(0,1fr)_var(--pay)]">
      <div className="px-4.5 pb-8 pt-1 md:px-12 md:pt-8 @3xl:pr-16">
        <h1 className="display text-[34px] md:text-[48px]"><Link href={`/restaurants/${cart.restaurant?.restaurant_id}`} className="hover:text-accent">{cart.restaurant?.name}</Link></h1>
        <section aria-label="Items" className="@container mt-1.5 md:mt-3">
          <ul>
            {items.map((i) => (
              <li key={i.dish_id} className="grid grid-cols-[74px_minmax(0,1fr)_auto] items-center gap-3 border-b-[1.5px] border-rule py-3.5 @xl:grid-cols-[104px_minmax(0,1fr)_auto_84px] @xl:gap-[18px] @xl:py-5">
                <DishPhoto name={i.name} className="h-[66px] w-full @xl:h-[100px]" />
                <div className="min-w-0">
                  <h2 className="display text-[18.5px] @xl:text-[23px]">{i.name}</h2>
                  <p className="mt-1.5 flex items-center gap-2 text-ink-3"><FoodMark type={i.veg_type} /><span className="tabular-nums">{formatINR(i.unit_price_inr)}</span></p>
                </div>
                <Stepper
                  quantity={i.quantity} name={i.name} busy={busy || placing}
                  onLess={() => void run(() => (i.quantity > 1 ? twiggy().updateCartItem(i.dish_id, i.quantity - 1) : twiggy().removeCartItem(i.dish_id)))}
                  onMore={() => void run(() => twiggy().updateCartItem(i.dish_id, i.quantity + 1))}
                />
                <b className="hidden text-right text-[19px] tabular-nums @xl:block">{formatINR(i.line_total_inr)}</b>
              </li>
            ))}
          </ul>
          {cartError && <p role="alert" className="mt-3 rounded-lg bg-danger-wash px-4 py-3 text-danger">{cartError}{code === ErrorCode.GROUP_LOCKED && <button className="ml-2 font-bold underline underline-offset-2" onClick={() => void shareWithFriends()}>Open the group order</button>}</p>}
          {cart.issues.map((x) => <p key={x.code + (x.dish_id ?? '')} role="alert" className="mt-3 rounded-lg bg-danger-wash px-4 py-3 text-danger">{x.message} Remove it to continue.</p>)}
        </section>
        <label className={line}>
          <IconPencil size={21} className="shrink-0 text-brand" />
          <span className="sr-only">Note for the kitchen</span>
          <input className="-my-2 min-w-0 flex-1 rounded-md bg-transparent py-2 placeholder:text-ink-3 focus:outline-none" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} disabled={placing} placeholder="Add a note for the kitchen" />
        </label>
        <section aria-label="Delivery address" className={line}>
          <IconPin size={21} className="shrink-0 text-brand" />
          <p className="min-w-0 flex-1"><b>{profile.address.label}</b>, {profile.address.line}{profile.address.line.includes(profile.address.city) ? '' : `, ${profile.address.city}`}</p>
          <button onClick={() => setAddressOpen(true)} disabled={placing} className="-my-2 rounded-md py-2 font-bold text-accent underline-offset-4 hover:underline">Change</button>
        </section>
        <button aria-label="Order with friends" className="group flex w-full items-center gap-3.5 py-5 text-left text-[17px]" disabled={busy || placing} onClick={() => void shareWithFriends()}>
          <IconFriends size={22} className="shrink-0 text-brand" />
          <span><b className="group-hover:text-accent">Order with friends</b><span className="block text-ink-3">Share a link so they add their own dishes</span></span>
        </button>
        {checks.length > 0 && <ul className="grid gap-2 font-semibold text-leaf @3xl:hidden" aria-label="Checked against your profile">{checks.map((c) => <li key={c} className="flex items-center gap-2"><IconCheck size={17} strokeWidth={2} className="shrink-0" />{c}</li>)}</ul>}
      </div>

      <aside aria-label="To pay" className="sticky bottom-0 z-10 rounded-t-[30px] bg-brand px-[22px] pb-[max(24px,env(safe-area-inset-bottom))] pt-6 text-white md:px-12 @3xl:static @3xl:rounded-none @3xl:px-[clamp(28px,4.4cqw,64px)] @3xl:pt-14">
        <div className="@3xl:sticky @3xl:top-[128px]">
          <p className="text-[58px] font-extrabold leading-none tracking-[-.03em] tabular-nums @3xl:text-[clamp(76px,7.8cqw,112px)]">{formatINR(total)}</p>
          <p className="mt-2 text-[18px] font-medium @3xl:mt-3.5 @3xl:text-[20px]">To pay on delivery. {cart.delivery_fee_inr ? `It includes ${formatINR(cart.delivery_fee_inr)} for delivery.` : 'Delivery is free.'}</p>
          {cart.eta_minutes != null && <p className="text-[18px] font-medium @3xl:mt-3 @3xl:text-[20px]">Here in about {cart.eta_minutes} minutes.</p>}
          {total > profile.budget_inr && <p className="mt-3 text-[17px] font-semibold">This is over your usual {formatINR(profile.budget_inr)} budget.</p>}
          {notice && <p role="alert" className="mt-4 rounded-lg bg-white px-4 py-3 font-semibold text-danger">{notice}</p>}
          {second && <p role="alert" className="mt-4 rounded-lg bg-white px-4 py-3 font-semibold text-ink">That’s more than usual. Press again to confirm {formatINR(total)}.</p>}
          <button className="mt-[18px] flex h-[58px] w-full items-center justify-center rounded-full bg-white text-[20px] font-bold text-accent transition-colors hover:bg-paper-3 disabled:opacity-60 @3xl:mt-7 @3xl:h-[66px] @3xl:text-[21px]" disabled={blocked || busy || placing} onClick={() => void place()}>
            {placing ? 'Placing…' : second ? `Yes, place it for ${formatINR(total)}` : 'Place order'}
          </button>
          <p className="mt-3 text-center font-semibold">You can cancel until cooking starts</p>
          {checks.length > 0 && <ul className="mt-6 hidden gap-2.5 border-t-[1.5px] border-white/40 pt-6 text-[17.5px] font-semibold @3xl:grid" aria-label="Checked against your profile">{checks.map((c) => <li key={c} className="flex items-center gap-2.5"><IconCheck size={18} strokeWidth={2} className="shrink-0" />{c}</li>)}</ul>}
        </div>
      </aside>
    </div>
  );
}
