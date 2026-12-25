'use client';
import { create } from 'zustand';

/** What is typed in the search box, which sits in the top bar while its results fill the page. */
export const useSearch = create<{ q: string; setQ: (q: string) => void }>((set) => ({ q: '', setQ: (q) => set({ q }) }));
