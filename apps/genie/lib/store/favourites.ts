'use client';
import { create } from 'zustand';
import { twiggy } from '@/lib/client';
import type { DishGroup } from '@/lib/shop';
import { useSession } from './session';
import { useShop } from './shop';

interface FavouritesState {
  /** What is saved, the latest first. */
  ids: string[];
  /** Why the saved ones couldn't be read. An empty list alone would look as if they were gone. */
  problem: string | null;
  load: () => Promise<void>;
  toggle: (id: string, name: string) => Promise<void>;
}

const put = (ids: string[], id: string, on: boolean) => (on ? [id, ...ids.filter((x) => x !== id)] : ids.filter((x) => x !== id));

/** `where` tells someone who just saved one how to find it again. */
const hearts = (key: string, read: () => Promise<string[]>, write: (id: string, on: boolean) => Promise<unknown>, where: string) => create<FavouritesState>((set, get) => {
  /** Hearts that were tapped and are not saved yet, and what each should become. */
  const saving = new Map<string, boolean>();
  /** The next page has to know them: it may read what is saved before a save from this page has arrived. */
  let kept = '';
  let leaving = false; // the browser then breaks off what is on its way, which says nothing about the save
  const keep = () => {
    if (kept && !leaving) sessionStorage.setItem(kept, JSON.stringify([...saving]));
  };
  /** Saves again what the page before this one may not have finished. Saving the same heart twice changes nothing. */
  const finish = async () => {
    if (kept) return;
    kept = `${key}:${useSession.getState().profile?.user_id}`; // never for the next person at this screen
    window.addEventListener('beforeunload', () => (leaving = true));
    const left = JSON.parse(sessionStorage.getItem(kept) ?? '[]') as [string, boolean][];
    keep();
    await Promise.allSettled(left.map(([id, on]) => write(id, on)));
  };
  return {
    ids: [],
    problem: null,
    load: async () => {
      try {
        await finish();
        const saved = await read();
        // A heart tapped while this was on its way counts more than an answer from before it.
        set({ ids: [...saving].reduce((ids, [id, on]) => (ids.includes(id) === on ? ids : put(ids, id, on)), saved), problem: null });
      } catch (e) {
        set({ problem: e instanceof Error ? e.message : 'Couldn’t load your favourites.' });
      }
    },
    toggle: async (id, name) => {
      const on = !get().ids.includes(id);
      set({ ids: put(get().ids, id, on) });
      const underway = saving.has(id);
      saving.set(id, on);
      leaving = false; // still here: a link to a phone number also says it leaves
      keep();
      if (underway) return; // the save that is running sends this one after it, so the last tap wins
      let sent: boolean | undefined;
      try {
        while (sent !== saving.get(id)) {
          sent = saving.get(id)!;
          await write(id, sent);
        }
        useShop.getState().say(sent ? `${name} is saved. ${where}` : `${name} is no longer a favourite.`);
      } catch {
        // Only this heart goes back. Others may have been saved meanwhile.
        set({ ids: put(get().ids, id, !saving.get(id)) });
        useShop.getState().say(`Couldn’t ${saving.get(id) ? 'save' : 'remove'} ${name}. Please try again.`, 'error');
      } finally {
        saving.delete(id);
        keep();
      }
    },
  };
});

export const useFavourites = hearts('twiggy:hearts', () => twiggy().favourites(), (id, on) => twiggy().setFavourite(id, on), 'Find it with the Favourites filter.');
export const useFavouriteDishes = hearts('twiggy:dish-hearts', () => twiggy().favouriteDishes(), (id, on) => twiggy().setFavouriteDish(id, on), 'Find it on the home page.');

/** All sizes of a dish share one heart. It is kept under one of their ids. */
export const savedAs = (g: DishGroup, ids: string[]) => ids.find((id) => g.options.some((o) => o.dish_id === id));
export const heartId = (g: DishGroup) => g.options.map((o) => o.dish_id).sort()[0]!;
