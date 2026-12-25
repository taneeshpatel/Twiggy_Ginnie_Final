/**
 * The server's live stream, shared by all of this browser's tabs.
 *
 * A browser opens at most six connections to one site. With a stream per tab, the seventh request waits for ever and
 * its page never loads. So one tab holds the stream and passes every event on; when it closes, another takes over.
 */
const NAMES = [
  'order.status_changed', 'order.rider_moved', 'cart.updated', 'group.updated',
  'roles.changed', 'kitchen.changed', 'rider.changed', 'admin.changed',
] as const;
export type LiveEvent = (typeof NAMES)[number];

type Listener = (data: string) => void;
const listeners = new Map<string, Set<Listener>>();
let stop: (() => void) | null = null;
let count = 0;

const tell = (name: string, data: string) => listeners.get(name)?.forEach((l) => l(data));

function stream(onEvent: (name: string, data: string) => void): () => void {
  let source: EventSource;
  let retry: ReturnType<typeof setTimeout>;
  const open = () => {
    source = new EventSource('/core/api/events');
    for (const name of NAMES) source.addEventListener(name, (e) => onEvent(name, (e as MessageEvent<string>).data));
    // A dropped line reconnects by itself, but a refusal (too many streams, the server restarting) ends it for good.
    source.onerror = () => { if (source.readyState === EventSource.CLOSED) retry = setTimeout(open, 30_000); };
  };
  open();
  return () => { clearTimeout(retry); source.close(); };
}

function start(userId: string): () => void {
  // Locks need https or localhost. Without them, each tab has its own stream.
  if (!navigator.locks || !window.BroadcastChannel) return stream(tell);
  // Named after the account, so a tab that is still signed in as someone else never passes on their events.
  const name = `twiggy.live.${userId}`;
  const channel = new BroadcastChannel(name);
  channel.onmessage = (e: MessageEvent<{ name: string; data: string }>) => tell(e.data.name, e.data.data);
  const gone = new AbortController();
  navigator.locks.request(name, { signal: gone.signal }, () => new Promise<void>((release) => {
    if (gone.signal.aborted) return release();
    const close = stream((event, data) => {
      tell(event, data);
      channel.postMessage({ name: event, data });
    });
    gone.signal.addEventListener('abort', () => { close(); release(); });
  })).catch(() => {}); // stopped while it waited for its turn
  return () => { gone.abort(); channel.close(); };
}

/** Calls back with an event's data until the returned function is called. */
export function onLive(userId: string, handlers: Partial<Record<LiveEvent, Listener>>): () => void {
  const mine = Object.entries(handlers);
  for (const [name, listener] of mine) {
    if (!listeners.has(name)) listeners.set(name, new Set());
    listeners.get(name)!.add(listener);
  }
  count++;
  stop ??= start(userId);
  return () => {
    for (const [name, listener] of mine) listeners.get(name)!.delete(listener);
    if (--count === 0) { stop?.(); stop = null; }
  };
}
