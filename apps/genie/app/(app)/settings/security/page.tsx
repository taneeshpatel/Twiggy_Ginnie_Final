'use client';
import { useEffect, useState } from 'react';
import { Problem } from '@/components/ui/problem';
import { Retry } from '@/components/ui/retry';
import { useAttempt } from '@/components/ui/use-attempt';
import { type Security, twiggy } from '@/lib/client';
import { leaveSite } from '@/lib/store/session';

const label = 'block text-[14px] font-medium';

function Password({ security, reload }: { security: Security; reload: () => Promise<void> }) {
  const { problem, busy, attempt } = useAttempt();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [done, setDone] = useState(false);
  return (
    <form
      className="mt-4 grid max-w-[420px] gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setDone(false);
        if (!(await attempt(() => twiggy().changePassword(current, next)))) return;
        setCurrent('');
        setNext('');
        setDone(true);
        void reload();
      }}
    >
      {security.has_password && (
        <label className={label}>Your password now
          <input type="password" name="current-password" autoComplete="current-password" required maxLength={200} className="field mt-1.5 font-normal" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </label>
      )}
      <label className={label}>New password
        <input type="password" name="new-password" autoComplete="new-password" required minLength={10} maxLength={200} className="field mt-1.5 font-normal" value={next} onChange={(e) => setNext(e.target.value)} />
        <span className="mt-1.5 block font-normal text-ink-3">At least 10 characters.</span>
      </label>
      <Problem text={problem} />
      {done && <p role="status" className="rounded-lg bg-leaf-wash px-3.5 py-2.5">Saved. Every other browser is signed out.</p>}
      <button className="btn btn-brand h-11 justify-self-start px-6" disabled={busy}>{security.has_password ? 'Change password' : 'Set a password'}</button>
    </form>
  );
}

function DeleteAccount({ security }: { security: Security }) {
  const { problem, busy, attempt } = useAttempt();
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState('');
  const [sure, setSure] = useState(false);
  if (!asking) return <button className="btn btn-line btn-sm mt-4" onClick={() => setAsking(true)}>Delete my account</button>;
  return (
    <form className="mt-4 grid max-w-[420px] gap-3" onSubmit={async (e) => { e.preventDefault(); if (await attempt(() => twiggy().deleteAccount(password))) leaveSite(); }}>
      {security.has_password && (
        <label className={label}>Your password
          <input type="password" autoComplete="current-password" required maxLength={200} className="field mt-1.5 font-normal" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
      )}
      <label className="flex items-start gap-2.5"><input type="checkbox" required className="mt-1 size-[18px] accent-accent" checked={sure} onChange={(e) => setSure(e.target.checked)} /> I understand that this can’t be undone.</label>
      <Problem text={problem} />
      <div className="flex gap-2">
        <button className="btn h-11 bg-danger px-6 text-white" disabled={busy || !sure}>Delete for good</button>
        <button type="button" className="btn btn-line h-11" onClick={() => setAsking(false)}>Keep my account</button>
      </div>
    </form>
  );
}

export default function SecuritySettings() {
  const [security, setSecurity] = useState<Security | null>(null);
  const [missing, setMissing] = useState<string | null>(null);
  const { problem, busy, attempt } = useAttempt();
  const load = async () => {
    setMissing(null);
    try {
      setSecurity(await twiggy().security());
    } catch (e) {
      setMissing(e instanceof Error ? e.message : 'Couldn’t load this.');
    }
  };
  useEffect(() => { void load(); }, []);
  if (missing) return <Retry reason={missing} onRetry={load} />;
  if (!security) return <p role="status" className="py-3 text-ink-3">Loading…</p>;

  const others = security.browsers - 1;
  const heading = 'display text-[20px]';
  return (
    <div className="max-w-[640px] py-3">
      <h2 className={heading}>Password</h2>
      {!security.has_password && <p className="mt-2 text-ink-2">You sign in with Google. A password lets you in without it.</p>}
      <Password security={security} reload={load} />

      <h2 className={`${heading} mt-9`}>Where you’re signed in</h2>
      <p className="mt-2 text-ink-2">{others > 0 ? `This browser and ${others} other${others === 1 ? '' : 's'}.` : 'Only in this browser.'}</p>
      <Problem text={problem} className="mt-3" />
      {others > 0 && <button className="btn btn-line btn-sm mt-4" disabled={busy} onClick={() => void attempt(async () => { await twiggy().signOutOthers(); await load(); })}>Sign out the others</button>}

      <h2 className={`${heading} mt-9`}>Delete your account</h2>
      <p className="mt-2 text-ink-2">Your name, email, addresses, allergies, chats and ratings are erased. Restaurants keep the orders they cooked, without your name or address.</p>
      <DeleteAccount security={security} />
    </div>
  );
}
