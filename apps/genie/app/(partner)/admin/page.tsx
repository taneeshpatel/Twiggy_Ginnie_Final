'use client';
import { useState } from 'react';
import type { ApplicationForAdmin } from '@twiggy/contracts';
import { dateOf, timeOf } from '@/components/orders/progress';
import { useAdmin } from '@/components/partner/admin';
import { twiggy } from '@/lib/client';

function Request({ a, decide }: { a: ApplicationForAdmin; decide: (approve: boolean, reply: string) => Promise<void> }) {
  const [reply, setReply] = useState('');
  const [busy, setBusy] = useState(false);
  const answer = async (approve: boolean) => { setBusy(true); await decide(approve, reply); setBusy(false); };
  return (
    <li className="rounded-xl border border-rule p-4">
      <p className="text-[14px] text-ink-3">{a.kind === 'restaurant' ? 'Wants to run' : 'Wants to deliver'} · {dateOf(a.created_at)}, {timeOf(a.created_at)}</p>
      <h3 className="display mt-0.5 text-[20px]">{a.title}</h3>
      <p className="text-ink-2">{a.name}, {a.email}</p>
      <p className={`text-[14px] ${a.email_confirmed ? 'text-leaf' : 'text-danger'}`}>{a.email_confirmed ? 'Google confirmed this email' : 'Nobody has checked this email. Make sure you know who is asking.'}</p>
      {a.message && <p className="mt-2 rounded-lg bg-paper-2 px-3 py-2">“{a.message}”</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <input className="field !h-10 min-w-[180px] flex-1" aria-label={`Reply to ${a.name}`} placeholder="Reply, if you want to add one" maxLength={300} value={reply} onChange={(e) => setReply(e.target.value)} />
        <button className="btn btn-brand" disabled={busy} onClick={() => void answer(true)}>Approve</button>
        <button className="btn btn-line" disabled={busy} onClick={() => void answer(false)}>Reject</button>
      </div>
    </li>
  );
}

function Requests() {
  const { requests: { data, setData, error } } = useAdmin();
  const [problem, setProblem] = useState<string | null>(null);
  if (!data) return <p role="status" className="page text-ink-2">{error ?? 'Loading…'}</p>;
  const waiting = data.filter((a) => a.status === 'pending');
  const done = data.filter((a) => a.status !== 'pending');
  return (
    <div className="page">
      <h1 className="display pb-3 text-[26px]">Requests <span className="font-medium text-ink-3">{waiting.length}</span></h1>
      {problem && <p role="alert" className="mb-3 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{problem}</p>}
      {waiting.length ? (
        <ul className="grid gap-3 @4xl:grid-cols-2">
          {waiting.map((a) => (
            <Request
              key={a.id} a={a}
              decide={async (approve, reply) => {
                try {
                  setData(await twiggy().decide(a.id, approve, reply));
                  setProblem(null);
                } catch (e) {
                  setProblem(e instanceof Error ? e.message : 'Couldn’t save that.');
                }
              }}
            />
          ))}
        </ul>
      ) : <p className="text-ink-2">Nobody is waiting.</p>}
      {done.length > 0 && (
        <section className="mt-7" aria-label="Answered">
          <h2 className="display pb-1.5 text-[19px]">Answered</h2>
          <ul className="border-t border-rule">{done.map((a) => <li key={a.id} className="flex flex-wrap justify-between gap-x-4 border-b border-rule py-2"><span><span className="font-semibold">{a.title}</span> <span className="text-ink-2">{a.name}</span></span><span className={a.status === 'approved' ? 'text-leaf' : 'text-ink-3'}>{a.status === 'approved' ? 'Approved' : 'Rejected'}</span></li>)}</ul>
        </section>
      )}
    </div>
  );
}

export default function RequestsPage() {
  return <Requests />;
}
