'use client';
import clsx from 'clsx';
import { type Order, type OrderStatus, STATUS_LABEL } from '@twiggy/contracts';
import type { ChatMessage, Part } from '@/lib/store/chat';
import { useChat } from '@/lib/store/chat';
import { useOrders } from '@/lib/store/orders';
import { DishRow } from './dish-row';
import { IconBan } from '@/components/ui/icons';
import { timeOf } from '@/components/orders/progress';
import { ToolTrace } from './tool-trace';
import { PreviewTicket } from './preview-ticket';
import { OrderCard } from './order-card';

const NOW: Record<OrderStatus, (o: Order) => string> = {
  PLACED: (o) => `${o.restaurant.name} has your order.`,
  ACCEPTED: (o) => `${o.restaurant.name} has accepted your order.`,
  PREPARING: (o) => `${o.restaurant.name} is preparing your order.`,
  OUT_FOR_DELIVERY: (o) => `Your order from ${o.restaurant.name} is on its way.`,
  DELIVERED: (o) => `Your order from ${o.restaurant.name} was delivered.`,
  CANCELLED: (o) => `Your order from ${o.restaurant.name} was cancelled.`,
};

/** What Genie said under an order's card is true until the order moves on. From then on it says where the order is now, like the card. */
function GenieText({ part, className }: { part: Extract<Part, { kind: 'text' }>; className: string }) {
  const order = useOrders((s) => (part.about ? s.byId[part.about.order_id] : undefined));
  return <p className={className}>{order && order.status !== part.about?.status ? NOW[order.status](order) : part.text}</p>;
}

type ToolPart = Extract<Part, { kind: 'tool' }>;

/** Group consecutive tool calls into one trace block. */
function groupParts(parts: Part[]) {
  const out: (Part | { kind: 'trace'; tools: ToolPart[] })[] = [];
  for (const p of parts) {
    const last = out[out.length - 1];
    if (p.kind === 'tool') {
      if (last?.kind === 'trace') last.tools.push(p);
      else out.push({ kind: 'trace', tools: [p] });
    } else out.push(p);
  }
  return out;
}

function GenieMessage({ m, isLast }: { m: ChatMessage; isLast: boolean }) {
  const busy = useChat((s) => s.busy);
  const send = useChat((s) => s.send);
  const streaming = isLast && busy;

  if (m.parts.length === 1 && m.parts[0]!.kind === 'status') {
    const s = m.parts[0]!;
    return (
      <div className="flex items-center gap-2.5 py-1 pl-[2px] text-[14.5px] text-ink-2" role="status">
        <span className={clsx('size-2 rounded-full', s.status === 'DELIVERED' ? 'bg-leaf' : s.status === 'CANCELLED' ? 'bg-ink-3' : 'bg-accent')} />
        <span className="font-medium text-ink">{STATUS_LABEL[s.status]}</span>
        <span className="text-ink-3">· {s.restaurant} · {timeOf(s.at)}</span>
      </div>
    );
  }

  const groups = groupParts(m.parts);
  return (
    <article className="animate-rise" aria-label="Genie">
      {groups.length === 0 && streaming && <span className="caret text-ink-3" aria-label="Genie is thinking" />}
      {groups.map((g, i) => {
        const lastGroup = i === groups.length - 1;
        switch (g.kind) {
          case 'trace':
            return <ToolTrace key={i} parts={g.tools} />;
          case 'text':
            return <GenieText key={i} part={g} className={clsx('my-1.5 whitespace-pre-wrap text-[16.5px] leading-[1.42]', streaming && lastGroup && 'caret')} />;
          case 'dishes':
            return (
              <div key={i} className="my-3">
                <div className="mb-1 font-bold">{g.title}</div>
                <div className="divide-y divide-rule rounded-xl bg-card px-4">
                  {g.dishes.map((d) => <DishRow key={d.dish_id} dish={d} />)}
                </div>
              </div>
            );
          case 'preview':
            return <PreviewTicket key={i} preview={g.preview} />;
          case 'order':
            return <OrderCard key={i} orderId={g.order_id} />;
          case 'clarify':
            return (
              <div key={i} className="my-2 flex flex-wrap gap-1.5" role="group" aria-label={g.question}>
                {g.options.map((o) => (
                  <button key={o} className="chip" disabled={!isLast || busy} onClick={() => send(o)}>{o}</button>
                ))}
              </div>
            );
          case 'notice':
            return (
              <div
                key={i}
                role={g.tone === 'block' ? 'alert' : 'status'}
                className={clsx(
                  'my-2 flex items-start gap-2 rounded-lg px-4 py-2.5 text-[15.5px]',
                  g.tone === 'block' ? 'bg-danger-wash text-danger' : g.tone === 'warn' ? 'bg-paper-3 text-ink' : 'bg-card text-ink-2',
                )}
              >
                {g.tone === 'block' && <IconBan size={14} className="mt-[2px] shrink-0" />}
                <span>{g.text}</span>
              </div>
            );
          default:
            return null;
        }
      })}
    </article>
  );
}

export function MessageList({ messages }: { messages: ChatMessage[] }) {
  return (
    <div className="space-y-4" aria-live="polite" aria-relevant="additions text">
      {messages.map((m, i) =>
        m.role === 'user' ? (
          <div key={m.id} className="animate-rise flex justify-end">
            <p className="max-w-[84%] whitespace-pre-wrap rounded-[20px] rounded-br-[5px] bg-ink px-4 py-2.5 text-[16.5px] leading-snug text-white">
              {(m.parts[0] as { text: string }).text}
            </p>
          </div>
        ) : (
          <GenieMessage key={m.id} m={m} isLast={i === messages.length - 1} />
        ),
      )}
    </div>
  );
}
