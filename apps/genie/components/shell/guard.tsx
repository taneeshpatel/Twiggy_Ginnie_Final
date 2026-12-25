'use client';
import { useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { Robot } from '@/components/chat/robot';
import { Wordmark } from '@/components/ui/marks';
import { rememberPage, safePath, takePage } from '@/lib/return-to';
import { useSession } from '@/lib/store/session';

/** Someone may have signed out, or in as another person, in another tab. */
function useSameUser() {
  const { profile, init } = useSession();
  const signedIn = !!profile;
  useEffect(() => {
    if (!signedIn) return;
    const check = () => { if (document.visibilityState === 'visible') void init(); };
    const back = (e: PageTransitionEvent) => { if (e.persisted) void init(); };
    document.addEventListener('visibilitychange', check);
    window.addEventListener('pageshow', back);
    return () => {
      document.removeEventListener('visibilitychange', check);
      window.removeEventListener('pageshow', back);
    };
  }, [signedIn, init]);
}

/**
 * Every page except sign-in needs an account with a finished profile. Someone without one is sent to sign in or set
 * up, and comes back to the page they asked for. This is for the visitor's convenience; the server checks every request.
 */
export function useRequireProfile({ onboarding = false }: { onboarding?: boolean } = {}) {
  const { profile, status, init } = useSession();
  const router = useRouter();
  const path = usePathname();
  useSameUser();

  useEffect(() => {
    if (status === 'loading') void init();
    if (status !== 'ready') return;
    if (!profile) {
      const here = path + window.location.search;
      if (!onboarding) rememberPage(here);
      router.replace(onboarding ? '/login' : `/login?next=${encodeURIComponent(here)}`);
    } else if (!onboarding && !profile.onboarded) router.replace('/onboarding');
  }, [status, profile, init, onboarding, router, path]);

  return status === 'ready' && profile && (onboarding || profile.onboarded) ? profile : null;
}

/** For the sign-in pages: once there is an account, whether it was just made or was there all along, go on to the app. */
export function useSkipIfSignedIn() {
  const { profile, status, init } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (status === 'loading') void init();
    if (!profile) return;
    if (!profile.onboarded) return router.replace('/onboarding');
    const next = new URLSearchParams(window.location.search).get('next');
    router.replace(next ? safePath(next) : takePage());
  }, [status, profile, init, router]);
}

/**
 * What to show until useRequireProfile has a profile: Genie at work, or why there is nothing to wait for. It never holds a page back:
 * it is part of the first HTML, moves by CSS alone, and is gone the moment the profile is there. */
export function FullPageLoader() {
  const { status, init } = useSession();
  const path = usePathname();

  useEffect(() => {
    if (status !== 'offline') return;
    const timer = setInterval(() => void init(), 3000);
    return () => clearInterval(timer);
  }, [status, init]);

  if (status === 'offline') return <ServerDown onRetry={() => void init()} />;
  return (
    <div className="grid min-h-dvh place-items-center" role="status">
      {/* The top of the home and search pages, exactly where it will be, so it doesn't jump. */}
      {(path === '/' || path === '/search') && (
        <div className="absolute inset-x-0 top-0 bg-brand px-4.5 pb-4 md:px-12 md:pb-5">
          <div className="flex h-[58px] items-center md:h-[72px]"><Wordmark /></div>
          <div className="mt-0.5 h-[50px] rounded-full bg-white md:mt-1 md:h-[58px]" />
        </div>
      )}
      <div className="loader text-center">
        <Robot mood="think" className="bob mx-auto w-[104px]" />
        <p className="display mt-5 text-[20px]">Loading</p>
        <p className="late mt-1.5 text-ink-3">The first visit can take up to a minute.</p>
      </div>
    </div>
  );
}

/** A whole page that couldn't load: why, and a way to try again. */
export function LoadFailed({ title, reason, onRetry }: { title: string; reason: string; onRetry: () => Promise<void> | void }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="grid min-h-dvh place-items-center px-6">
      <div role="alert" className="w-full max-w-[460px]">
        <Wordmark onLight />
        <h1 className="mt-6 display text-[26px]">{title}</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{reason}</p>
        <div className="mt-5 flex gap-2">
          <button className="btn btn-brand h-11" disabled={busy} onClick={async () => { setBusy(true); await onRetry(); setBusy(false); }}>Try again</button>
          {/* A plain link on purpose: it loads the page afresh, which is what helps when something is stuck. */}
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
          <a href="/" className="btn btn-line h-11">Go to the home page</a>
        </div>
      </div>
    </div>
  );
}

function ServerDown({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="grid min-h-dvh place-items-center px-6">
      <div role="alert" className="w-full max-w-[460px]">
        <Wordmark onLight />
        <h1 className="mt-6 display text-[26px]">Twiggy’s server isn’t answering</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-2">Your account, cart and orders are safe. This page opens by itself as soon as the server is back.</p>
        {process.env.NODE_ENV === 'development' && (
          <div className="mt-5 rounded-xl bg-paper-2 px-4 py-3.5 text-[14px] leading-relaxed text-ink-2">
            Running Twiggy on this computer? Start the server in a second terminal, inside <code className="font-mono text-[13px]">apps/api</code>:
            <code className="mt-2 block rounded-lg bg-card px-3 py-2 font-mono text-[13px] text-ink">python -m twiggy</code>
            <span className="mt-2 block">If it stops with an error, <code className="font-mono text-[13px]">python -m twiggy.check</code> says which setting is wrong.</span>
          </div>
        )}
        <button className="btn btn-line mt-5 h-11" onClick={onRetry}>Try again now</button>
      </div>
    </div>
  );
}
