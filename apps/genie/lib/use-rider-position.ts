'use client';
import { useEffect, useRef, useState } from 'react';
import { CITY_CENTRES, type City } from '@twiggy/contracts';
import type { Point } from '@/components/shop/tile-map';
import { twiggy } from '@/lib/client';

export type Source = 'phone' | 'simulated';
const KEY = 'twiggy.rider';
const RIDE_STEPS = 20;
const STEP_MS = 1500;
/** The server treats a rider as gone after three minutes of silence. */
const STILL_HERE_MS = 20_000;

interface Saved { source?: Source; city?: City; at?: Point }

function saved(): Saved {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}') as Saved;
  } catch {
    return {};
  }
}

/** Phones know where they are; a laptop on a desk plays the ride instead, so a demo needs no phone. */
const usual = (): Source => (window.isSecureContext && matchMedia('(pointer: coarse)').matches ? 'phone' : 'simulated');

/**
 * Where the rider is, sent to the server while `active`. A simulated ride moves towards `target` in half a minute.
 */
export function useRiderPosition(active: boolean, city: City, target: Point | null) {
  const [source, setSource] = useState<Source>(() => saved().source ?? usual());
  const [at, setAt] = useState<Point | null>(() => {
    const s = saved();
    return s.city === city && s.at ? s.at : null;
  });
  const [problem, setProblem] = useState<string | null>(null);
  const latest = useRef(at);
  useEffect(() => { latest.current = at; });

  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify({ source, city, at }));
  }, [source, city, at]);

  useEffect(() => {
    if (!active || source !== 'phone') return;
    setProblem(null);
    if (!window.isSecureContext) {
      setProblem('A browser only shares its location over https.');
      return;
    }
    const id = navigator.geolocation.watchPosition(
      (p) => { setProblem(null); setAt({ lat: p.coords.latitude, lng: p.coords.longitude }); },
      (e) => setProblem(e.code === e.PERMISSION_DENIED ? 'This browser may not use your location. Allow it in the site settings.' : 'Your location can’t be found right now.'),
      { enableHighAccuracy: true, maximumAge: 5000 },
    );
    return () => navigator.geolocation.clearWatch(id);
  }, [active, source]);

  const goal = target ? `${target.lat},${target.lng}` : null;
  const lastGoal = useRef<Point | null>(null);
  useEffect(() => {
    if (!active || source !== 'simulated') return;
    setProblem(null);
    // Someone may press "I have the food" before the ride there has finished: the next one still starts at the restaurant.
    const from = (goal && lastGoal.current) || latest.current || CITY_CENTRES[city];
    lastGoal.current = target;
    if (!latest.current) setAt({ lat: from.lat, lng: from.lng });
    if (!goal) return;
    const [lat, lng] = goal.split(',').map(Number) as [number, number];
    let n = 0;
    const timer = setInterval(() => {
      n += 1;
      const part = Math.min(1, n / RIDE_STEPS);
      setAt({ lat: from.lat + (lat - from.lat) * part, lng: from.lng + (lng - from.lng) * part });
      if (part === 1) clearInterval(timer);
    }, STEP_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `goal` stands for the target
  }, [active, source, city, goal]);

  // Sent when it changes, at most every 1.5 seconds, and now and then while standing still.
  useEffect(() => {
    if (!active) return;
    let sent: Point | null = null;
    let last = 0;
    const send = async () => {
      const now = latest.current;
      if (now === sent && Date.now() - last < STILL_HERE_MS) return;
      sent = now;
      last = Date.now();
      try {
        await twiggy().riderIsHere(now ?? undefined);
      } catch (e) {
        if (now) setProblem(e instanceof Error ? e.message : 'Your location wasn’t sent.');
      }
    };
    void send();
    const timer = setInterval(() => void send(), STEP_MS);
    return () => clearInterval(timer);
  }, [active, source]);

  // A phone that falls asleep stops sending.
  useEffect(() => {
    if (!active || !('wakeLock' in navigator)) return;
    let lock: WakeLockSentinel | null = null;
    const hold = () => { if (document.visibilityState === 'visible') navigator.wakeLock.request('screen').then((l) => { lock = l; }, () => {}); };
    hold();
    document.addEventListener('visibilitychange', hold);
    return () => {
      document.removeEventListener('visibilitychange', hold);
      void lock?.release();
    };
  }, [active]);

  /** Switching to a simulated ride starts from the city's centre, because the phone may be far away. */
  function choose(next: Source) {
    if (next === source) return;
    setAt(null);
    latest.current = null;
    setSource(next);
  }
  return { at, source, choose, problem };
}
