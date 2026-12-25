'use client';
import { create } from 'zustand';
import { useChat } from './chat';

const KEY = 'twiggy.genie.popup';

interface GenieState {
  /** The pop-up in the corner of a wide screen. Remembered. */
  docked: boolean;
  /** The sheet from the bottom on phones. It covers the page, so it closes when a page opens. */
  sheet: boolean;
  /** The microphone is on. The robot's face shows it. */
  listening: boolean;
  /** An answer came while the chat was closed, and nobody has opened it yet. */
  unread: boolean;
  /** Words from another page, waiting in the box. Only a person sends them. */
  draft: string | null;
  restore: () => void;
  /** Shows the chat as it was left. */
  open: (draft?: string) => void;
  /** Genie was tapped: opens a new chat, or the one that is on screen or has an answer nobody has seen. */
  tap: (draft?: string) => void;
  close: () => void;
  takeDraft: () => string | null;
}

/** Matches Tailwind's `md`. */
export const isWide = () => window.matchMedia('(min-width: 768px)').matches;

export const useGenie = create<GenieState>((set, get) => ({
  docked: false,
  sheet: false,
  listening: false,
  unread: false,
  draft: null,
  restore: () => set({ docked: localStorage.getItem(KEY) === 'open' }),
  open: (draft) => {
    if (isWide()) {
      localStorage.setItem(KEY, 'open');
      set({ docked: true, draft: draft ?? null });
    } else set({ sheet: true, draft: draft ?? null });
  },
  tap: (draft) => {
    const { docked, sheet, unread, open } = get();
    const shown = isWide() ? docked : sheet;
    open(draft);
    if (!shown && !unread) void useChat.getState().startFresh();
  },
  close: () => {
    if (isWide()) {
      localStorage.setItem(KEY, 'closed');
      set({ docked: false });
    } else set({ sheet: false });
    // Back to the robot, which has just reappeared.
    requestAnimationFrame(() => document.getElementById('genie-robot')?.focus());
  },
  takeDraft: () => {
    const { draft } = get();
    if (draft !== null) set({ draft: null });
    return draft;
  },
}));
