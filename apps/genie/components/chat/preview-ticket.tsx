'use client';
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { type Preview, formatINR } from '@twiggy/contracts';
import { DishPhoto } from '@/components/shop/photo';
import { FoodMark } from '@/components/ui/marks';
import { IconCheck, IconPin, IconX } from '@/components/ui/icons';
import { useCart } from '@/lib/store/cart';
import { useChat } from '@/lib/store/chat';

function useCountdown(expiresAt: string) {
  const [left, setLeft] = useState(() => Date.parse(expiresAt) - Date.now());
  useEffect(() => {
    const t = setInterval(() => setLeft(Date.parse(expiresAt) - Date.now()), 1000);
    return () => clearInterval(t);
  }, [expiresAt]);
  return Math.max(0, left);
}

/**
 * The order preview. Its buttons only work while this exact preview is the
 * pending one; any edit, a newer preview or expiry disables them at once.
 */
export function PreviewTicket({ preview }: { preview: Preview }) {
  const pending = useChat((s) => s.thread.pending);
  const busy = useChat((s) => s.busy);
  const send = useChat((s) => s.send);
  const left = useCountdown(preview.expires_at);
  const waiting = pending?.kind === 'preview' && pending.preview.confirmation_id === preview.confirmation_id;
  // The cart can also be changed on the page beside the chat.
  const changed = useCart((s) => !!s.cart && s.cart.cart_version !== preview.cart.cart_version);
  const emptied = useCart((s) => s.cart?.items.length === 0);
  const live = waiting && !changed;
  const approvals = waiting ? pending.approvals : 0;
  const expired = left === 0;
  const total = preview.cart.total_inr;
  const needsSecond = preview.approvals_required === 2 && approvals === 1;
  const several = preview.cart.items.length > 1 || preview.cart.items.some((i) => i.quantity > 1);

  // Replaced or already placed: one line, so the conversation stays short.
  if (!waiting || emptied) return <p className="my-2 text-[14px] text-ink-3">Checked earlier: {preview.cart.restaurant?.name}, {formatINR(total)}</p>;
  return (
    <section
      aria-label="Order preview"
      className="animate-rise my-3 overflow-hidden rounded-xl bg-card"
    >
      <div className="flex items-baseline justify-between gap-3 px-[18px] pt-4">
        <span className="display min-w-0 truncate text-[20px]">{preview.cart.restaurant?.name}</span>
        <span className="shrink-0 text-[16px] text-ink-3">{preview.cart.eta_minutes} min</span>
      </div>
      <div className={clsx('px-[18px] pt-3', !live && 'opacity-55')}>
        <ul className="space-y-2.5">
          {preview.cart.items.map((i) => (
            <li key={i.dish_id} className="flex items-center gap-3">
              <DishPhoto name={i.name} className="h-[58px] w-[62px] shrink-0 !text-[0]" />
              <span className="min-w-0 flex-1 text-[17px] font-bold leading-tight"><FoodMark type={i.veg_type} className="mr-1.5 inline align-[-1px]" />{i.quantity} × {i.name}</span>
              <span className="font-bold tabular-nums">{formatINR(i.line_total_inr)}</span>
            </li>
          ))}
        </ul>
        {several && (
          <div className="mt-3 flex items-baseline justify-between border-t border-rule pt-2.5">
            <span className="text-ink-2">To pay, with free delivery</span>
            <span className="text-[20px] font-extrabold tabular-nums">{formatINR(total)}</span>
          </div>
        )}
        <p className="mt-2 flex items-center gap-1.5 text-[15px] text-ink-3"><IconPin size={15} className="shrink-0" /><span className="truncate">{preview.address.line}</span></p>
        {preview.checks.length > 0 && (
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[15px] font-semibold" aria-label="Checks">
            {preview.checks.map((c) => (
              <li key={c.label} className={clsx('inline-flex items-center gap-1', c.ok ? 'text-leaf' : 'text-danger')}>
                {c.ok ? <IconCheck size={13} /> : <IconX size={13} />}
                {c.label}
              </li>
            ))}
          </ul>
        )}
        {preview.warnings.filter((w) => !w.includes('acknowledge_total_inr')).map((w) => <p key={w} className="mt-2 rounded-lg bg-brand-wash px-2.5 py-1.5 text-[14px]">{w}</p>)}
      </div>
      {live && !expired ? (
        <div className="px-[18px] pb-[18px] pt-3.5">
          <div className="flex gap-2">
            <button className="btn btn-brand flex-1" disabled={busy} onClick={() => send(needsSecond ? `Yes, confirm ${formatINR(total)}` : 'Yes, place it')}>
              {needsSecond ? `Confirm ${formatINR(total)} again` : 'Place order'}
            </button>
            <button className="btn btn-line" disabled={busy} onClick={() => send('No, not yet')}>Not yet</button>
          </div>
          {(preview.approvals_required === 2 || left < 60_000) && (
            <p className="mt-2.5 text-[15px] text-ink-3">{preview.approvals_required === 2 && `${preview.over_budget ? 'Over your usual budget' : 'Large order'}: approval ${approvals + 1} of 2. `}{left < 60_000 && `Good for ${Math.ceil(left / 1000)} more seconds.`}</p>
          )}
        </div>
      ) : (
        <div className="flex items-center gap-3 px-[18px] pb-4 pt-2.5 text-[15px] text-ink-3">
          {changed ? 'Your cart changed after this.' : 'This check ran out.'}
          <button className="btn btn-line btn-sm ml-auto" disabled={busy} onClick={() => send('Preview my order again')}>Check again</button>
        </div>
      )}
    </section>
  );
}
