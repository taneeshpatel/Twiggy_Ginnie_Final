'use client';
import { create } from 'zustand';
import {
  type Cart, type ChatPageState, type ChatSummary, type DishCard, ErrorCode, type Order, type OrderStatus, type Preview, type SavedChat, type StreamEvent, type ToolName, isTwiggyError,
} from '@twiggy/contracts';
import { twiggy } from '@/lib/client';
import { request } from '@/lib/client/http';
import { useCart } from './cart';
import { useOrders } from './orders';
import { useSession } from './session';

/** The order Genie has shown and that can still be placed: nothing in the cart changed since. */
export function waitingOrder(pending: ChatPageState['pending'], cart: Cart | null): string | null {
  if (pending?.kind !== 'preview' || !cart?.items.length || cart.cart_version !== pending.preview.cart.cart_version) return null;
  return Date.parse(pending.preview.expires_at) > Date.now() ? pending.preview.confirmation_id : null;
}

const initialThreadState = (): ChatPageState => ({ constraints: {}, pending: null });

type ChatLine =
  | StreamEvent
  | ({ type: 'conversation' } & ChatSummary)
  | { type: 'agent'; kind: 'llm' | 'rules'; model?: string }
  | { type: 'thread'; state: ChatPageState };

export type Part =
  /** `about` is the order this was said about, and how far that order was at the time. */
  | { kind: 'text'; text: string; about?: { order_id: string; status: OrderStatus } }
  | { kind: 'tool'; id: string; name: ToolName; args: Record<string, unknown>; status: 'running' | 'ok' | 'blocked'; ms?: number; summary?: string; rule?: string; result?: unknown }
  | { kind: 'dishes'; title: string; dishes: DishCard[] }
  | { kind: 'preview'; preview: Preview }
  | { kind: 'order'; order_id: string; status: OrderStatus }
  | { kind: 'clarify'; question: string; options: string[] }
  | { kind: 'notice'; tone: 'info' | 'warn' | 'block'; text: string }
  | { kind: 'status'; order_id: string; status: OrderStatus; at: string; restaurant: string };

export interface ChatMessage {
  id: string;
  role: 'user' | 'genie';
  at: string;
  parts: Part[];
}

interface ChatState {
  userId: string | null;
  /** The saved chat on screen. Null until the first message of a new one. */
  chatId: string | null;
  messages: ChatMessage[];
  thread: ChatPageState;
  busy: boolean;
  /** The server runs other code than this page. Genie would forget everything between messages, so it waits. */
  outdated: boolean;
  checkServer: () => Promise<void>;
  /** Earlier chats, newest first. Null until someone asks for them. */
  chats: ChatSummary[] | null;
  load: (userId: string) => Promise<void>;
  send: (text: string) => Promise<void>;
  pushStatus: (order: Order) => void;
  newChat: () => void;
  /** A new chat for someone who just opened Genie, unless this one is still answering or its order waits for a yes. */
  startFresh: () => Promise<void>;
  listChats: () => Promise<void>;
  openChat: (id: string) => Promise<void>;
  deleteChat: (id: string) => Promise<void>;
}

const uid = () => Math.random().toString(36).slice(2, 10);

/** Which chat this browser had open. The chats themselves are on the server. */
const NEW = 'new';
const key = (user: string) => `twiggy.chat.${user}`;
const keepOpen = (user: string | null, chat: string | null) => { if (user) localStorage.setItem(key(user), chat ?? NEW); };

function apply(msg: ChatMessage, e: StreamEvent): ChatMessage {
  const parts = [...msg.parts];
  const last = parts[parts.length - 1];
  switch (e.type) {
    case 'text':
      if (last?.kind === 'text') parts[parts.length - 1] = { ...last, text: last.text + e.delta };
      else parts.push({ kind: 'text', text: e.delta, ...(last?.kind === 'order' && { about: { order_id: last.order_id, status: last.status } }) });
      break;
    case 'tool-start':
      parts.push({ kind: 'tool', id: e.id, name: e.name, args: e.args, status: 'running' });
      break;
    case 'tool-end': {
      const i = parts.findIndex((p) => p.kind === 'tool' && p.id === e.id);
      if (i >= 0) parts[i] = { ...(parts[i] as Extract<Part, { kind: 'tool' }>), status: e.ok ? 'ok' : 'blocked', ms: e.ms, summary: e.summary, rule: e.rule, result: e.result };
      break;
    }
    case 'dishes':
      parts.push({ kind: 'dishes', title: e.title, dishes: e.dishes });
      break;
    case 'preview':
      parts.push({ kind: 'preview', preview: e.preview });
      break;
    case 'order':
      parts.push({ kind: 'order', order_id: e.order.order_id, status: e.order.status });
      break;
    case 'clarify':
      parts.push({ kind: 'clarify', question: e.question, options: e.options });
      break;
    case 'notice':
      parts.push({ kind: 'notice', tone: e.tone, text: e.text });
      break;
    default:
      break;
  }
  return { ...msg, parts };
}

function fromSaved(chat: SavedChat): ChatMessage[] {
  return chat.turns.flatMap((t, i) => {
    const user: ChatMessage = { id: `${chat.id}-${i}u`, role: 'user', at: t.at, parts: [{ kind: 'text', text: t.text }] };
    const reply = t.events.reduce(apply, { id: `${chat.id}-${i}g`, role: 'genie', at: t.at, parts: [] } as ChatMessage);
    return [user, reply];
  });
}

/** One Genie turn, streamed from the server's agent as one JSON object per line. */
async function* turnEvents(text: string, chatId: string | null): AsyncGenerator<ChatLine> {
  // The server ends every turn within 55 s and sends blank lines while it waits; this is the browser's own backstop.
  const abort = new AbortController();
  let idle = setTimeout(() => abort.abort(), 70_000);
  const res = await request('POST', '/api/chat', { text, conversation_id: chatId }, abort.signal);
  if (!res.body) throw new Error('empty reply');
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = '';
  for (;;) {
    const { value, done } = await reader.read();
    clearTimeout(idle);
    if (done) break;
    idle = setTimeout(() => abort.abort(), 70_000);
    buf += value;
    let nl: number;
    while ((nl = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) yield JSON.parse(line) as ChatLine;
    }
  }
}

/** The chat being fetched when the page opens. */
let loading: Promise<void> = Promise.resolve();

export const useChat = create<ChatState>((set, get) => ({
  userId: null,
  chatId: null,
  messages: [],
  thread: initialThreadState(),
  busy: false,
  outdated: false,
  chats: null,

  checkServer: async () => {
    try {
      set({ outdated: !(await twiggy().matches()) });
    } catch {
      /* not reachable: other parts of the page say so */
    }
  },

  load: async (userId) => {
    if (get().userId === userId) return;
    set({ userId, chatId: null, messages: [], thread: initialThreadState(), busy: false, chats: null });
    const open = localStorage.getItem(key(userId));
    if (open === NEW) return;
    loading = (async () => {
      try {
        // On a new device, carry on with the latest chat.
        const id = open?.startsWith('cht_') ? open : (await twiggy().chats())[0]?.id;
        if (id && get().userId === userId && !get().messages.length) await get().openChat(id);
      } catch {
        /* an empty chat is a fine start */
      }
    })();
    await loading;
  },

  send: async (text) => {
    const trimmed = text.trim();
    if (!trimmed || get().busy || get().outdated) return;
    const user: ChatMessage = { id: uid(), role: 'user', at: new Date().toISOString(), parts: [{ kind: 'text', text: trimmed }] };
    let reply: ChatMessage = { id: uid(), role: 'genie', at: new Date().toISOString(), parts: [] };
    set((s) => ({ messages: [...s.messages, user, reply], busy: true }));

    const update = (m: ChatMessage) => set((s) => ({ messages: s.messages.map((x) => (x.id === m.id ? m : x)) }));
    let { thread } = get();
    let known = false;
    let touched = false;
    try {
      for await (const e of turnEvents(trimmed, get().chatId)) {
        // Every answer starts by naming its chat. A server that doesn't can't remember this one.
        if (!known && e.type !== 'conversation') {
          set({ outdated: true });
          throw new Error('outdated');
        }
        known = true;
        if (e.type === 'thread') {
          thread = e.state;
          continue;
        }
        if (e.type === 'conversation') {
          set({ chatId: e.id, chats: null });
          keepOpen(get().userId, e.id);
          continue;
        }
        if (e.type === 'agent') continue;
        reply = apply(reply, e);
        update(reply);
        if (e.type === 'profile') void useSession.getState().init();
        if (e.type === 'cart') useCart.getState().set(e.cart);
        if (e.type === 'order') useOrders.getState().upsert(e.order);
        if (e.type === 'tool-end' && e.ok) {
          const name = (reply.parts.find((p) => p.kind === 'tool' && p.id === e.id) as { name?: string } | undefined)?.name;
          touched ||= !!name && /cart|place_order/.test(name);
        }
      }
    } catch (e) {
      const timedOut = e instanceof DOMException && e.name === 'AbortError';
      const refused = isTwiggyError(e) && e.code === ErrorCode.RATE_LIMITED && !reply.parts.length;
      const why = timedOut ? 'That took too long.' : isTwiggyError(e) ? e.message : 'The connection dropped.';
      // The turn may have got as far as the cart or an order, so don't claim otherwise.
      reply = apply(reply, { type: 'text', delta: `${reply.parts.length ? '\n\n' : ''}${why}${refused ? '' : ' Check your cart and orders before you ask again.'}` });
      update(reply);
      // Deleted on another device: the next message starts a new chat.
      if (isTwiggyError(e) && e.code === ErrorCode.NOT_FOUND) { set({ chatId: null }); keepOpen(get().userId, null); }
    } finally {
      // The next message waits until the cart on the page shows what this one did.
      if (touched) await useCart.getState().refresh();
      set({ thread, busy: false });
    }
  },

  /** Live order updates land in the conversation (G3). */
  pushStatus: (order) => {
    const last = order.events[order.events.length - 1];
    if (!last) return;
    // Only orders placed in this conversation; the others have their own page.
    if (!get().messages.some((m) => m.parts.some((p) => p.kind === 'order' && p.order_id === order.order_id))) return;
    // The live stream and the regular check can both bring the same change.
    if (get().messages.some((m) => m.parts.some((p) => p.kind === 'status' && p.order_id === order.order_id && p.status === last.status))) return;
    const part: Part = { kind: 'status', order_id: order.order_id, status: last.status, at: last.at, restaurant: order.restaurant.name };
    const msg: ChatMessage = { id: uid(), role: 'genie', at: last.at, parts: [part] };
    set((s) => ({ messages: [...s.messages, msg] }));
  },

  newChat: () => {
    set({ chatId: null, messages: [], thread: initialThreadState() });
    keepOpen(get().userId, null);
  },

  startFresh: async () => {
    // The saved chat may still be on its way, and only it knows about a waiting order.
    if (!get().messages.length) await loading;
    const { busy, messages, thread } = get();
    if (busy || !messages.length) return;
    const { cart } = useCart.getState();
    // Without the cart nobody can tell yet, so the order is kept.
    if (cart ? waitingOrder(thread.pending, cart) : thread.pending?.kind === 'preview') return;
    get().newChat();
  },

  listChats: async () => set({ chats: await twiggy().chats() }),

  openChat: async (id) => {
    const chat = await twiggy().chat(id);
    if (get().busy) return;
    set({ chatId: id, messages: fromSaved(chat), thread: chat.state });
    keepOpen(get().userId, id);
  },

  deleteChat: async (id) => {
    set({ chats: await twiggy().deleteChat(id) });
    if (get().chatId === id) get().newChat();
  },
}));
