'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { type OrderStatus, type Profile, formatINR } from '@twiggy/contracts';
import { IconBag, IconMore, IconX } from '@/components/ui/icons';
import { useMenu } from '@/components/ui/use-menu';
import { useCart } from '@/lib/store/cart';
import { useChat, waitingOrder } from '@/lib/store/chat';
import { useGenie } from '@/lib/store/genie';
import { Composer, type ComposerHandle } from './composer';
import { EarlierChats } from './earlier-chats';
import { MessageList } from './message-list';
import { type Mood, Robot } from './robot';
import { Suggestions, Welcome } from './welcome';

/** Left of the column with the price and the button, where the page has one. */
const BESIDE_PAY = 'lg:right-[calc(var(--pay)+32px)]';

/**
 * Reads each of Genie's replies aloud once, when it is finished, if asked to. Reopened chats stay silent.
 * Any new message, from either side, ends the reading, and so does leaving the chat: only the newest reply is ever heard.
 */
function useSpeech() {
  const { messages, busy } = useChat();
  const [on, setOn] = useState(false);
  const answering = useRef(busy);

  const newest = messages.at(-1)?.id;

  useEffect(() => { setOn(localStorage.getItem('twiggy.speak') === '1'); }, []);
  // Before the effect that reads, so a finished reply isn't cut off by itself.
  useEffect(() => () => window.speechSynthesis?.cancel(), [newest]);
  useEffect(() => {
    const finished = answering.current && !busy;
    answering.current = busy;
    if (!finished || !on || typeof speechSynthesis === 'undefined') return;
    // An order's news can arrive while Genie is answering, and stands below the answer.
    const reply = messages.filter((m) => m.role === 'genie' && m.parts[0]?.kind !== 'status').at(-1);
    if (!reply) return;
    const text = reply.parts.filter((p) => p.kind === 'text').map((p) => (p as { text: string }).text).join(' ');
    if (!text) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text.replace(/₹/g, 'rupees '));
    u.lang = 'en-IN';
    speechSynthesis.speak(u);
  }, [busy, on, messages]);

  return [on, () => {
    localStorage.setItem('twiggy.speak', on ? '0' : '1');
    if (on) window.speechSynthesis?.cancel();
    setOn(!on);
  }] as const;
}

/** The things people rarely need: earlier chats, and hearing the replies. */
function MoreMenu({ listing, setListing, speak, toggleSpeak, busy }: { listing: boolean; setListing: (v: boolean) => void; speak: boolean; toggleSpeak: () => void; busy: boolean }) {
  const { open, setOpen, ref } = useMenu();
  const item = 'block w-full px-4 py-2.5 text-left text-[16px] hover:bg-paper-2 disabled:opacity-50';
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open} aria-label="More" className="grid size-10 place-items-center rounded-full text-ink-3 hover:bg-paper-3 hover:text-ink"><IconMore size={20} /></button>
      {open && (
        <div role="menu" className="absolute right-0 top-11 z-10 w-56 overflow-hidden rounded-xl bg-card py-1.5 shadow-[0_12px_30px_-10px_rgba(36,22,15,.45)]">
          <button role="menuitem" className={item} disabled={busy} onClick={() => { setListing(!listing); setOpen(false); }}>{listing ? 'Back to this chat' : 'Earlier chats'}</button>
          <button role="menuitemcheckbox" aria-checked={speak} className={item} onClick={() => { toggleSpeak(); setOpen(false); }}>{speak ? 'Stop reading replies aloud' : 'Read replies aloud'}</button>
        </div>
      )}
    </div>
  );
}

function useWaitingOrder(): string | null {
  const pending = useChat((s) => s.thread.pending);
  const cart = useCart((s) => s.cart);
  return waitingOrder(pending, cart);
}

function useMood(): Mood {
  const listening = useGenie((s) => s.listening);
  const busy = useChat((s) => s.busy);
  const waiting = useWaitingOrder();
  return listening ? 'listen' : busy ? 'think' : waiting ? 'happy' : 'idle';
}

/**
 * Genie's chat: a pop-up in the corner of wide screens, over a page that still works, and a sheet from the bottom on
 * phones. It ends low enough for the robot to look over its edge without going under the top bar. Closing only hides it: a
 * waiting order is still there at the next tap on the robot, which otherwise starts a new chat.
 */
export function GeniePanel({ profile }: { profile: Profile }) {
  const { docked, sheet, draft, restore, close, takeDraft } = useGenie();
  const { messages, busy, send, newChat, outdated, checkServer } = useChat();
  const [listing, setListing] = useState(false);
  const cart = useCart((s) => s.cart);
  const [speak, toggleSpeak] = useSpeech();
  const mood = useMood();
  const path = usePathname();
  const panel = useRef<HTMLElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const composer = useRef<ComposerHandle>(null);
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;

  useEffect(restore, [restore]);
  useEffect(() => {
    // Also when coming back to the tab, which is when someone has just updated or restarted something.
    const check = () => { if (document.visibilityState === 'visible') void checkServer(); };
    check();
    document.addEventListener('visibilitychange', check);
    return () => document.removeEventListener('visibilitychange', check);
  }, [checkServer]);
  // At checkout and in a group order the pop-up would lie over the page's own button. It opens again from the robot.
  useEffect(() => { useGenie.setState(path === '/cart' || path.startsWith('/group/') ? { sheet: false, docked: false } : { sheet: false }); }, [path]);

  // Tapping Genie shows a chat, not the list that was open last time.
  useEffect(() => { if (docked || sheet) setListing(false); }, [docked, sheet]);

  useEffect(() => {
    if (draft !== null) composer.current?.focus(takeDraft() ?? undefined);
  }, [draft, takeDraft]);

  // Follow the conversation as it grows, unless the reader scrolled up. Sending something always goes to the end.
  const follow = useRef(true);
  const sent = messages.filter((m) => m.role === 'user').length;
  useEffect(() => { follow.current = true; }, [sent]);
  useEffect(() => {
    const el = scroller.current;
    if (el && follow.current) el.scrollTo({ top: messages.length ? el.scrollHeight : 0 });
  }, [messages, busy, docked, sheet, listing]);

  useEffect(() => {
    if (!sheet) return;
    const { overflow } = document.body.style;
    document.body.style.overflow = 'hidden';
    // Not the text box: the phone's keyboard would cover the ideas.
    panel.current?.focus();
    return () => { document.body.style.overflow = overflow; };
  }, [sheet]);

  return (
    <>
      {sheet && <div onClick={close} className="fixed inset-0 z-40 bg-ink/55 md:hidden" aria-hidden />}
      <aside
        ref={panel} tabIndex={-1}
        aria-label="Genie" role={sheet ? 'dialog' : undefined} aria-modal={sheet || undefined} data-busy={busy} aria-busy={busy}
        onKeyDown={(e) => { if (e.key === 'Escape') close(); }}
        className={clsx(
          'on-peach fixed z-40 focus:outline-none max-md:inset-x-0 max-md:bottom-0 max-md:h-[min(700px,100dvh-84px)] md:bottom-7 md:right-8 md:h-[min(660px,100dvh-168px)] md:w-[404px]',
          sheet ? 'max-md:animate-rise' : 'max-md:hidden',
          docked ? 'md:animate-rise' : 'md:hidden',
          path === '/cart' && BESIDE_PAY,
        )}
      >
        <Robot head mood={mood} className="absolute -top-[62px] left-4 w-[88px]" />
        <div className="relative flex h-full flex-col rounded-t-[30px] bg-paper-2 shadow-[0_22px_60px_-14px_rgba(36,22,15,.5),0_2px_10px_rgba(36,22,15,.12)] md:rounded-[30px]">
          <div className="flex h-[66px] shrink-0 items-center gap-1 pl-5 pr-4">
            <h2 className="display mr-auto text-[25px]">Genie</h2>
            {messages.length > 0 && <button className="rounded-full px-3 py-2 text-[16px] font-semibold text-ink-3 hover:bg-paper-3 hover:text-ink" disabled={busy} onClick={() => { newChat(); setListing(false); }} title="Start a new conversation. Your cart stays.">New chat</button>}
            <MoreMenu listing={listing} setListing={setListing} speak={speak} toggleSpeak={toggleSpeak} busy={busy} />
            <button onClick={close} aria-label="Close Genie" className="ml-1 grid size-10 place-items-center rounded-full bg-card hover:bg-paper-3"><IconX size={18} strokeWidth={2} /></button>
          </div>

          <div ref={scroller} onScroll={(e) => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }} className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-5">
            {listing ? <EarlierChats onDone={() => setListing(false)} /> : messages.length === 0 ? <Welcome profile={profile} onPick={(t) => void send(t)} /> : <div className="pb-4 pt-1"><MessageList messages={messages} /></div>}
          </div>

          <div className="shrink-0 px-5 pb-5 pt-2 max-md:pb-[max(16px,env(safe-area-inset-bottom))]">
            {outdated && (
              <div role="alert" className="mb-2.5 rounded-lg bg-card px-4 py-3 text-[15px]">
                <p className="font-bold">Restart Twiggy’s server</p>
                <p className="mt-0.5">It is still running older code than this page, so Genie would forget your order between messages. In the server’s terminal press Ctrl+C, then run <code className="font-mono text-[13px]">python -m twiggy</code> again.</p>
                <button className="btn btn-line btn-sm mt-2" onClick={() => void checkServer()}>I restarted it</button>
              </div>
            )}
            {messages.length > 0 && !listing && !outdated && <Suggestions profile={profile} />}
            {count > 0 && (
              <Link href="/cart" className="mb-2.5 flex items-center gap-2 rounded-full bg-paper-3 px-4 py-2.5 text-[15px] font-semibold md:hidden">
                <IconBag size={17} /><span className="min-w-0 flex-1 truncate">{count} item{count === 1 ? '' : 's'} · {cart!.restaurant?.name}</span>
                <span className="font-bold tabular-nums">{formatINR(cart!.total_inr)}</span>
              </Link>
            )}
            <Composer ref={composer} busy={busy} off={outdated} onSend={(t) => { setListing(false); void send(t); }} />
          </div>
        </div>
      </aside>
    </>
  );
}

const NEWS: Record<OrderStatus, string | null> = {
  PLACED: null,
  ACCEPTED: 'The restaurant has your order',
  PREPARING: 'Your food is being cooked',
  OUT_FOR_DELIVERY: 'Your food is on its way',
  DELIVERED: 'Your food is here',
  CANCELLED: 'Your order was cancelled',
};
const HELLO = 'twiggy.genie.hello';
const NEEDS_YES = 'Your order needs a yes';

/** What the robot says while the chat is closed, for a few seconds: an order waits for a yes, some news, or one hello ever. */
function useSpeechBubble(closed: boolean): string | null {
  const path = usePathname();
  const busy = useChat((s) => s.busy);
  const last = useChat((s) => s.messages[s.messages.length - 1]);
  const waiting = useWaitingOrder();
  const [said, setSaid] = useState<string | null>(null);
  const was = useRef(busy);

  useEffect(() => {
    if (closed && was.current && !busy) {
      setSaid('I have an answer for you');
      useGenie.setState({ unread: true });
    }
    was.current = busy;
  }, [closed, busy]);
  // An answer stays unread until the chat opens; order news only while the robot says it.
  useEffect(() => { if (!closed) useGenie.setState({ unread: false }); }, [closed]);
  useEffect(() => setSaid(null), [path]);

  const part = last?.parts[0];
  const news = part?.kind === 'status' && Date.now() - Date.parse(part.at) < 60_000 ? NEWS[part.status] : null;
  useEffect(() => { if (news && closed) setSaid(news); }, [news, closed, last?.id]);

  // Once on every page, except where the order can be placed on the page itself.
  useEffect(() => {
    if (waiting && closed && path !== '/cart') setSaid(NEEDS_YES);
    else setSaid((now) => (now === NEEDS_YES ? null : now));
  }, [waiting, closed, path]);

  useEffect(() => {
    if (path !== '/' || !closed || localStorage.getItem(HELLO)) return;
    const t = setTimeout(() => { localStorage.setItem(HELLO, '1'); setSaid('Hungry? Ask me.'); }, 1200);
    return () => clearTimeout(t);
  }, [path, closed]);

  useEffect(() => {
    if (!said) return;
    if (!closed) return setSaid(null);
    const t = setTimeout(() => setSaid(null), 9000);
    return () => clearTimeout(t);
  }, [said, closed]);

  return closed ? said : null;
}

/**
 * The robot in the corner, which opens the chat. On phones it stands above the bottom bar or beside the cart; at
 * checkout and tracking it moves to the top, far from the button that places the order.
 */
export function GenieButton() {
  const { docked, sheet, open, tap } = useGenie();
  const path = usePathname();
  const mood = useMood();
  const [wide, setWide] = useState(true);
  useEffect(() => {
    const q = window.matchMedia('(min-width: 768px)');
    const read = () => setWide(q.matches);
    read();
    q.addEventListener('change', read);
    return () => q.removeEventListener('change', read);
  }, []);
  const says = useSpeechBubble(!(wide ? docked : sheet));
  // Its news stands in the chat that the order was placed in.
  const telling = !!says && Object.values(NEWS).includes(says);
  const onTop = path === '/cart' || path.startsWith('/orders/');
  const place = onTop ? 'max-md:right-3 max-md:top-1.5' : path.startsWith('/restaurants/') ? 'max-md:right-3.5 max-md:bottom-[calc(12px+env(safe-area-inset-bottom))]' : 'max-md:right-3.5 max-md:bottom-[calc(74px+env(safe-area-inset-bottom))]';
  return (
    <>
      <button
        id="genie-robot" onClick={() => (telling ? open() : tap())} aria-label="Ask Genie"
        className={clsx('fixed z-30 rounded-[28px] md:bottom-6 md:right-8 md:transition-transform md:hover:-translate-y-1', place, path === '/cart' && BESIDE_PAY, docked && 'md:hidden', sheet && 'max-md:hidden')}
      >
        <Robot mood={says ? 'happy' : mood} className={clsx('w-[66px] md:w-[88px]', onTop && 'max-md:hidden')} />
        {onTop && <Robot head mood={says ? 'happy' : mood} className="w-[50px] md:hidden" />}
        {says && (
          <span aria-hidden className={clsx('animate-rise absolute right-0 whitespace-nowrap rounded-[20px] bg-ink px-4 py-2.5 text-[16px] font-semibold text-white md:text-[17px]', onTop ? 'max-md:top-[52px] max-md:rounded-tr-[5px] md:bottom-full md:mb-2 md:rounded-br-[5px]' : 'bottom-full mb-2 rounded-br-[5px]')}>
            {says}
          </span>
        )}
      </button>
      <span role="status" className="sr-only">{says && `Genie: ${says}`}</span>
    </>
  );
}
