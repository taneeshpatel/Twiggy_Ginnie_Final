'use client';
import { createContext, use, useEffect, useRef } from 'react';
import type { KitchenBoard, KitchenItem } from '@twiggy/contracts';
import { FoodMark } from '@/components/ui/marks';
import { twiggy } from '@/lib/client';
import { ring } from '@/lib/ring';
import { useLiveData } from '@/lib/use-live';

/**
 * The orders in progress. The restaurant's layout keeps them loaded on every one of its pages, so a new order is
 * heard while someone edits the menu. Loading also tells the server that a person is at the board.
 */
export function useBoard(id: string) {
  const board = useLiveData<KitchenBoard>(() => twiggy().board(id), ['kitchen.changed'], 20);
  const waiting = board.data?.orders.filter((o) => o.status === 'PLACED') ?? [];
  const known = useRef<Set<string> | null>(null);
  const ids = waiting.map((o) => o.order_id).join();

  useEffect(() => {
    if (!board.data) return;
    const now = ids ? ids.split(',') : [];
    if (known.current && now.some((x) => !known.current!.has(x))) ring();
    known.current = new Set([...(known.current ?? []), ...now]);
    document.title = now.length ? `(${now.length}) New order` : 'Twiggy';
  }, [ids, board.data]);
  useEffect(() => () => { document.title = 'Twiggy'; }, []);
  return board;
}

export const BoardContext = createContext<ReturnType<typeof useBoard> | null>(null);
export const useBoardContext = () => use(BoardContext)!;

export function Items({ items }: { items: KitchenItem[] }) {
  return (
    <ul className="space-y-1.5">
      {items.map((i, n) => (
        <li key={n} className="flex items-start gap-2 text-[16px]">
          <span className="w-7 shrink-0 font-bold tabular-nums">{i.quantity}×</span>
          <FoodMark type={i.veg_type} className="mt-[4px]" />
          <span className="min-w-0">{i.name}</span>
        </li>
      ))}
    </ul>
  );
}
