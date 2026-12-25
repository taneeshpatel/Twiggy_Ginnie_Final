'use client';
import Link from 'next/link';
import { use, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import clsx from 'clsx';
import { type DishCard, ErrorCode, formatINR, isTwiggyError } from '@twiggy/contracts';
import { type GroupView, twiggy } from '@/lib/client';
import { FoodMark, Spice } from '@/components/ui/marks';
import { Stepper } from '@/components/shop/add-button';
import { timeOf } from '@/components/orders/progress';
import { DishPhoto } from '@/components/shop/photo';
import { Dialog } from '@/components/ui/dialog';
import { Problem } from '@/components/ui/problem';
import { IconCheck, IconCopy, IconPlus } from '@/components/ui/icons';
import { useChat } from '@/lib/store/chat';
import { useCart } from '@/lib/store/cart';
import { useGenie } from '@/lib/store/genie';

const inviteKey = (id: string) => `twiggy.invite.${id}`;

/** Two friends called Asha become "Asha" and "Asha 2". */
function names(split: GroupView['split']): Map<string, string> {
  const seen = new Map<string, number>();
  return new Map(split.map((p) => {
    const n = (seen.get(p.name) ?? 0) + 1;
    seen.set(p.name, n);
    return [p.member, n > 1 ? `${p.name} ${n}` : p.name];
  }));
}

interface Question { title: string; text: string; yes: string; run: () => Promise<void> }

export default function GroupPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const send = useChat((s) => s.send);
  const [group, setGroup] = useState<GroupView | null>(null);
  const [menu, setMenu] = useState<DishCard[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [invite, setInvite] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  /** Stopped by the host, left, or taken out. */
  const [gone, setGone] = useState<string | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);
  // An answer that was asked for before the last change would undo it on screen.
  const changes = useRef(0);

  const load = useCallback(async () => {
    const asked = changes.current;
    try {
      const fresh = await twiggy().getGroup(id);
      if (asked === changes.current) setGroup(fresh);
    } catch (e) {
      if (isTwiggyError(e) && e.code === ErrorCode.NOT_A_MEMBER) setGone((was) => was ?? 'The host stopped sharing it, or you are no longer part of it.');
      else setError(e instanceof Error ? e.message : 'Couldn’t load this group order.');
    }
  }, [id]);

  useEffect(() => {
    if (gone) return;
    void load();
    const raw = sessionStorage.getItem(inviteKey(id));
    if (raw) setInvite(raw);
    // Everyone sees each other's edits within a few seconds.
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [id, load, gone]);

  const restaurantId = group?.restaurant?.restaurant_id;
  useEffect(() => {
    if (!restaurantId) return;
    twiggy().getGroupMenu(id).then((m) => setMenu(m.dishes.filter((d) => d.allowed_for_you))).catch(() => setMenu([]));
  }, [id, restaurantId]);

  const mine = useMemo(() => new Map((group?.lines ?? []).filter((l) => l.mine).map((l) => [l.dish_id, l.quantity])), [group]);

  async function change(op: () => Promise<GroupView | void>) {
    setBusy(true);
    setError(null);
    changes.current++;
    try {
      const fresh = await op();
      changes.current++;
      if (fresh) setGroup(fresh);
      if (group?.is_host) void useCart.getState().refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'That didn’t work.');
    } finally {
      setBusy(false);
    }
  }

  const setQty = (dishId: string, quantity: number) => change(() => twiggy().setGroupLine(id, dishId, quantity));

  const newLink = () => change(async () => {
    const g = await twiggy().createGroup();
    const url = `${window.location.origin}/join/${g.invite_token}`;
    sessionStorage.setItem(inviteKey(id), url);
    setInvite(url);
  });

  const stop = () => change(async () => {
    await twiggy().stopGroup(id);
    sessionStorage.removeItem(inviteKey(id));
    setGone('Your cart is yours alone again, with the dishes you added.');
  });
  const leave = () => change(async () => {
    await twiggy().leaveGroup(id);
    setGone('You left, and your dishes went with you.');
  });
  const remove = (member: string) => change(async () => {
    const fresh = await twiggy().removeFromGroup(id, member);
    // The old link stopped working with this.
    sessionStorage.removeItem(inviteKey(id));
    setInvite(null);
    return fresh;
  });

  if (gone) {
    return (
      <div className="page">
        <h1 className="display pt-4 text-[34px]">This group order is over</h1>
        <p className="mt-2 text-[18px] text-ink-2">{gone}</p>
        <div className="mt-6 flex gap-2"><Link href="/" className="btn btn-brand h-[52px] px-7">Browse restaurants</Link>{group?.is_host && <Link href="/cart" className="btn btn-line h-[52px] px-7">Open my cart</Link>}</div>
      </div>
    );
  }
  if (error && !group) return <div className="page display text-[22px]">{error}</div>;
  if (!group) return <div className="page text-ink-3">Loading group order…</div>;

  const name = names(group.split);
  const expired = Date.parse(group.expires_at) < Date.now();

  return (
    <div className="page grid !max-w-[1160px] gap-6 @3xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="min-w-0">
        <div className="eyebrow">Group order · {group.members} {group.members === 1 ? 'person' : 'people'}</div>
        <h1 className="display text-[27px]">{group.restaurant?.name ?? 'Pick a restaurant'}</h1>
        <p className="mt-1.5 max-w-[620px] text-ink-2">
          {group.is_host
            ? 'Friends add their own dishes from the link. Only you can place the order, and any change after your preview means a fresh preview.'
            : `${group.host_name} is hosting and will place the order. Add what you’d like; you can only change your own dishes.`}
        </p>

        {group.is_host && group.open && (
          <div className="mt-4 rounded-xl border border-rule bg-card p-3.5">
            <h2 className="font-bold">Invite link</h2>
            {invite && !expired ? (
              <div className="mt-2 flex items-center gap-2">
                <code className="min-w-0 flex-1 truncate rounded-sm bg-paper-2 px-2 py-1.5 text-[13px]">{invite}</code>
                <button
                  className="btn btn-line btn-sm"
                  onClick={() => { void navigator.clipboard.writeText(invite); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
                >
                  {copied ? <IconCheck size={13} /> : <IconCopy size={13} />}{copied ? 'Copied' : 'Copy'}
                </button>
              </div>
            ) : (
              <button className="btn btn-line btn-sm mt-2" disabled={busy} onClick={() => void newLink()}>Create a new link</button>
            )}
            <p className="mt-2 text-[14px] text-ink-3">{expired ? 'The last link expired' : 'Expires'} {timeOf(group.expires_at)}. Friends sign in to join; their diet and allergies stay private.</p>
          </div>
        )}

        {group.open && group.restaurant && (
          <section className="mt-5">
            <h2 className="display text-[20px]">Dishes that suit you and the group</h2>
            <ul className="mt-1 divide-y divide-rule border-b border-rule">
              {menu.map((d) => {
                const q = mine.get(d.dish_id) ?? 0;
                return (
                  <li key={d.dish_id} className="flex items-center gap-3 py-2.5">
                    <DishPhoto name={d.name} className="size-12 shrink-0 rounded-lg" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 font-semibold"><FoodMark type={d.veg_type} /><span className="truncate">{d.name}</span></div>
                      <div className="mt-0.5 flex items-center gap-2 text-[14px] text-ink-3"><Spice level={d.spice_level} /><span>{formatINR(d.price_inr)}</span></div>
                    </div>
                    {q > 0 ? (
                      <Stepper name={d.name} quantity={q} busy={busy} onLess={() => void setQty(d.dish_id, q - 1)} onMore={() => void setQty(d.dish_id, q + 1)} />
                    ) : (
                      <button className="btn btn-brand btn-sm" disabled={busy} onClick={() => setQty(d.dish_id, 1)}><IconPlus size={12} />Add</button>
                    )}
                  </li>
                );
              })}
            </ul>
            {menu.length === 0 && <p className="py-6 text-[14px] text-ink-3">Nothing on this menu fits your profile.</p>}
          </section>
        )}
        {!group.restaurant && group.is_host && (
          <p className="mt-8 text-[14px] text-ink-2">Add a first dish from <Link href="/restaurants" className="underline decoration-rule-2 underline-offset-4">a restaurant</Link> or ask Genie, then come back here.</p>
        )}
      </div>

      <aside className="@3xl:sticky @3xl:top-[82px] @3xl:self-start">
        <div className="rounded-xl border border-rule bg-card">
          <div className="border-b border-rule px-4 py-3 display text-[19px]">Who’s having what</div>
          <div className="px-4">
            {group.split.map((p) => (
              <div key={p.member} className="border-b border-rule py-3 last:border-b-0">
                <div className="flex items-baseline justify-between">
                  <span className="min-w-0 truncate"><span className="font-bold">{name.get(p.member)}</span>{p.is_host && !p.mine && <span className="text-[14px] text-ink-3"> (host)</span>}</span>
                  <span className="ml-auto pl-3 font-semibold tabular-nums">{p.total_inr ? formatINR(p.total_inr) : <span className="font-normal text-ink-3">No dishes yet</span>}</span>
                  {group.is_host && group.open && !p.mine && (
                    <button
                      className="ml-3 text-[14px] text-ink-3 underline underline-offset-2 hover:text-ink" disabled={busy} aria-label={`Remove ${name.get(p.member)}`}
                      onClick={() => setQuestion({ title: `Remove ${name.get(p.member)}?`, text: 'Their dishes leave the cart too. The invite link stops working, so nobody can come back with it. You can make a new one for the others.', yes: 'Remove', run: () => remove(p.member) })}
                    >
                      Remove
                    </button>
                  )}
                </div>
                <ul className="mt-1.5 space-y-1">
                  {group.lines.filter((l) => l.member === p.member).map((l) => (
                    <li key={l.dish_id} className={clsx('flex items-center gap-2 text-[14.5px]', !l.mine && 'text-ink-2')}>
                      <span className="min-w-0 flex-1 truncate">{l.quantity} × {l.name}</span>
                      {l.mine && group.open ? (
                        <Stepper name={l.name} quantity={l.quantity} busy={busy} onLess={() => void setQty(l.dish_id, l.quantity - 1)} onMore={() => void setQty(l.dish_id, l.quantity + 1)} className="!h-7 !w-[78px]" />
                      ) : (
                        <span className="text-[13px] tabular-nums text-ink-3">{formatINR(l.line_total_inr)}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="border-t border-rule px-4 pb-4 pt-3">
            <div className="flex items-baseline justify-between">
              <span className="font-bold">Total</span>
              <span className="text-[19px] font-bold tabular-nums">{formatINR(group.total_inr)}</span>
            </div>
            <Problem text={error} className="mt-3 text-[14.5px]" />
            {!group.open && <p className="mt-3 rounded-lg bg-leaf-wash px-3 py-2 text-[14.5px] text-leaf">Placed. {group.is_host ? 'Track it in Orders.' : `${group.host_name} placed the order.`}</p>}
            {group.is_host && group.open && (
              <button
                className="btn btn-brand mt-4 w-full"
                disabled={!group.lines.length || busy}
                onClick={() => { useGenie.getState().open(); void send('Checkout'); }}
              >
                Review and place
              </button>
            )}
            {group.is_host && group.open && (
              <button
                className="mt-3 w-full text-center text-[14.5px] text-ink-3 hover:text-ink" disabled={busy}
                onClick={() => setQuestion({ title: 'Stop sharing your cart?', text: 'Your friends and their dishes leave the order. Your own dishes stay in your cart.', yes: 'Stop sharing', run: stop })}
              >
                Stop sharing
              </button>
            )}
            {!group.is_host && group.open && (
              <button
                className="mt-3 w-full text-center text-[14.5px] text-ink-3 hover:text-ink"
                disabled={busy} onClick={() => void leave()}
              >
                Leave this group order
              </button>
            )}
          </div>
        </div>
      </aside>
      {question && (
        <Dialog title={question.title} onClose={() => setQuestion(null)}>
          <div className="px-5 pb-5 pt-2">
            <p className="text-ink-2">{question.text}</p>
            <div className="mt-5 flex gap-2">
              <button className="btn btn-brand h-11 flex-1" onClick={() => { setQuestion(null); void question.run(); }}>{question.yes}</button>
              <button className="btn btn-line h-11" onClick={() => setQuestion(null)}>Go back</button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}
