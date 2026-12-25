'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { type LiveEvent, onLive } from '@/lib/live-events';
import { useSession } from '@/lib/store/session';

/** Runs `reload` now, whenever the server announces one of these events, and every `seconds` in case an announcement was missed. */
export function useLive(events: LiveEvent[], reload: () => void, seconds: number) {
  const latest = useRef(reload);
  useEffect(() => { latest.current = reload; });
  const names = events.join();
  const userId = useSession((s) => s.profile?.user_id);
  useEffect(() => {
    if (!userId) return;
    const run = () => latest.current();
    run();
    const stop = onLive(userId, Object.fromEntries(names.split(',').map((name) => [name, run])));
    const timer = setInterval(run, seconds * 1000);
    window.addEventListener('focus', run);
    return () => {
      stop();
      clearInterval(timer);
      window.removeEventListener('focus', run);
    };
  }, [names, seconds, userId]);
}

/** Something loaded from the server that stays up to date. An error leaves the last good copy on screen. */
export function useLiveData<T>(load: () => Promise<T>, events: LiveEvent[], seconds = 15) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loader = useRef(load);
  useEffect(() => { loader.current = load; });
  const reload = useCallback(async () => {
    try {
      setData(await loader.current());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Couldn’t load this.');
    }
  }, []);
  useLive(events, reload, seconds);
  return { data, setData, error, reload };
}

/** The current time, every second, for countdowns. */
export function useNow() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
