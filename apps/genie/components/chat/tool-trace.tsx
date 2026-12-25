'use client';
import { useState } from 'react';
import clsx from 'clsx';
import { IconCheck, IconChevronDown } from '@/components/ui/icons';
import type { Part } from '@/lib/store/chat';

type ToolPart = Extract<Part, { kind: 'tool' }>;

const RULE_LABEL: Record<string, string> = {
  ALLERGEN_VIOLATION: 'allergen rule',
  DIET_VIOLATION: 'diet rule',
  RESTAURANT_CLOSED: 'closed restaurant',
  DISH_UNAVAILABLE: 'sold out',
  OVER_LIMIT: 'price cap',
  TOO_SLOW: 'time limit',
  CART_CONFLICT: 'one restaurant per cart',
  CONFIRMATION_STALE: 'stale preview',
  CONFIRMATION_EXPIRED: 'expired preview',
  CONFIRMATION_INVALID: 'invalid confirmation',
  SECOND_APPROVAL_REQUIRED: 'second approval',
  NOT_CANCELLABLE: 'too late to cancel',
};

function argSummary(args: Record<string, unknown>): string {
  const out: string[] = [];
  for (const [k, v] of Object.entries(args)) {
    if (v === undefined || v === null) continue;
    if (k === 'constraints' && typeof v === 'object') {
      const c = v as Record<string, unknown>;
      if (c.diet) out.push(String(c.diet));
      if (Array.isArray(c.exclude_allergens) && c.exclude_allergens.length) out.push(`no ${c.exclude_allergens.join(', ')}`);
      if (c.max_total_inr) out.push(`≤ ₹${c.max_total_inr}`);
      if (c.max_eta_minutes) out.push(`≤ ${c.max_eta_minutes} min`);
      continue;
    }
    if (k === 'limit' || k === 'open_only') continue;
    if (k === 'confirmation_id') { out.push(`${String(v).slice(0, 8)}…`); continue; }
    if (k === 'query') { out.push(`“${v}”`); continue; }
    out.push(`${k.replace(/_inr$|_minutes$/, '')}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`);
  }
  return out.join(' · ');
}

function Row({ p }: { p: ToolPart }) {
  const [open, setOpen] = useState(false);
  const blocked = p.status === 'blocked';
  return (
    <li className="group">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className={clsx(
          'grid w-full grid-cols-[14px_auto_1fr_auto] items-baseline gap-x-2 rounded-sm px-1.5 py-[3px] text-left hover:bg-paper-2',
          blocked && 'text-danger',
        )}
      >
        <span aria-hidden className={clsx('text-center', p.status === 'running' ? 'pulse-dot text-ink-3' : blocked ? 'text-danger' : 'text-leaf')}>
          {p.status === 'running' ? '•' : blocked ? '✕' : '✓'}
        </span>
        <span className={clsx('font-medium', blocked ? 'text-danger' : 'text-ink')}>{p.name}</span>
        <span className="truncate text-ink-3">
          {argSummary(p.args)}
          {p.summary && (
            <span className={clsx(blocked ? 'text-danger' : 'text-ink-2')}>
              {'  →  '}
              {blocked && p.rule ? `blocked by ${RULE_LABEL[p.rule] ?? p.rule}: ` : ''}
              {p.summary}
            </span>
          )}
        </span>
        <span className="tabular-nums text-ink-3">{p.ms !== undefined ? `${p.ms}ms` : ''}</span>
      </button>
      {open && (
        <pre className="scrollbar-thin mx-1.5 mb-1.5 mt-1 max-h-72 overflow-auto rounded-sm border border-rule bg-card p-3 text-[12px] leading-relaxed text-ink-2">
          {JSON.stringify({ input: p.args, output: p.result }, null, 2)}
        </pre>
      )}
    </li>
  );
}

const DID: Record<ToolPart['name'], string> = {
  search_restaurants: 'Searched the menus near you',
  get_menu: 'Read the menu',
  add_to_cart: 'Updated your cart',
  update_cart_item: 'Updated your cart',
  replace_cart_item: 'Updated your cart',
  remove_cart_item: 'Updated your cart',
  clear_cart: 'Emptied your cart',
  view_cart: 'Looked at your cart',
  preview_order: 'Checked the order',
  place_order: 'Placed the order',
  track_order: 'Looked up your order',
  cancel_order: 'Cancelled the order',
  get_profile: 'Read your profile',
  get_usuals: 'Looked up your usuals',
};

/** A refused step, in the customer's words. The rule's own name is in the opened list. */
const REFUSED: Record<string, string> = {
  ALLERGEN_VIOLATION: 'Kept out for your allergy',
  DIET_VIOLATION: 'Kept out, it doesn’t fit your diet',
  RESTAURANT_CLOSED: 'That restaurant is closed',
  DISH_UNAVAILABLE: 'That dish is sold out',
  OVER_LIMIT: 'Over the price you set',
  TOO_SLOW: 'Slower than you asked for',
  CART_CONFLICT: 'From another restaurant',
};
const refusal = (p: ToolPart) => (p.rule && REFUSED[p.rule]) || 'I couldn’t do that step';

/** What the finished steps amount to, in one line. The last thing that changed or was found says the most. */
function headline(parts: ToolPart[]): string {
  const done = parts.filter((p) => p.status === 'ok');
  const seen = new Set(done.flatMap((p) => (p.result as { results?: { restaurant: { restaurant_id: string } }[] } | undefined)?.results?.map((r) => r.restaurant.restaurant_id) ?? []));
  if (seen.size) return `Checked ${seen.size} restaurant${seen.size === 1 ? '' : 's'} near you`;
  const last = done[done.length - 1];
  const refused = parts.filter((p) => p.status === 'blocked').at(-1);
  if (refused) return refusal(refused);
  return last ? DID[last.name] : 'Looked into it';
}

/** One plain line for the steps Genie took. Opening it shows every call, with what went in and what came back. */
export function ToolTrace({ parts }: { parts: ToolPart[] }) {
  const running = parts.some((p) => p.status === 'running');
  return (
    <details className="group/trace my-1.5 text-ink-3">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-[15px] hover:text-ink [&::-webkit-details-marker]:hidden">
        {running ? <span className="pulse-dot mx-1 size-1.5 rounded-full bg-accent" /> : <IconCheck size={14} />}
        <span>{running ? 'Looking…' : headline(parts)}</span>
        <IconChevronDown size={12} className="transition-transform group-open/trace:rotate-180" />
      </summary>
      <ol className="mt-1 border-l-2 border-rule-2 pl-1.5 font-mono text-[12px] leading-snug" aria-label="Tool calls">
        {parts.map((p) => <Row key={p.id} p={p} />)}
      </ol>
    </details>
  );
}
