'use client';
import { create } from 'zustand';
import type { Profile } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';
import { onSignedOut } from '@/lib/client/http';

/** Loads the site afresh. Nothing of the last person, not even a request still on its way, is left in the page. */
let leaving = false;
export function leaveSite() {
  leaving = true;
  sessionStorage.clear();
  window.location.replace('/login');
}
const never = new Promise<never>(() => {}); // the page is going away

interface SessionState {
  profile: Profile | null;
  /** offline: the server didn't answer when we asked who is signed in. */
  status: 'loading' | 'ready' | 'offline';
  /** The server ended this session while it was in use, so the sign-in page can say why it appeared. */
  expired: boolean;
  init: () => Promise<void>;
  login: (email: string, password: string) => Promise<Profile>;
  signup: (name: string, email: string, password: string) => Promise<Profile>;
  logout: () => Promise<void>;
  update: (patch: Partial<Omit<Profile, 'user_id' | 'email'>>) => Promise<Profile>;
}

export const useSession = create<SessionState>((set, get) => {
  /** Who the page's cart, chats and orders belong to. It outlives an expired session. */
  let owner: string | null = null;
  const signedIn = (profile: Profile): Profile | Promise<never> => {
    if (owner && owner !== profile.user_id) {
      leaving = true;
      window.location.reload();
      return never;
    }
    owner = profile.user_id;
    set({ profile, status: 'ready', expired: false });
    return profile;
  };
  onSignedOut(() => {
    if (get().profile && !leaving) set({ profile: null, expired: true });
  });
  return {
    profile: null,
    status: 'loading',
    expired: false,
    init: async () => {
      try {
        const profile = await twiggy().me();
        if (profile) await signedIn(profile);
        else set({ profile: null, status: 'ready' });
      } catch {
        // Someone already using the site keeps their page; only a first load has nothing to show.
        if (get().status !== 'ready') set({ status: 'offline' });
      }
    },
    login: async (email, password) => signedIn(await twiggy().login(email, password)),
    signup: async (name, email, password) => signedIn(await twiggy().signup({ name, email, password })),
    logout: async () => {
      await twiggy().logout();
      leaveSite();
    },
    update: async (patch) => signedIn(await twiggy().updateProfile(patch)),
  };
});
