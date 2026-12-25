'use client';
import { use, useEffect, useState } from 'react';
import type { KitchenDetails } from '@twiggy/contracts';
import { twiggy } from '@/lib/client';

export default function DetailsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [d, setD] = useState<KitchenDetails | null>(null);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [text, setText] = useState('');
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [message, setMessage] = useState<{ text: string; bad?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  const show = (x: KitchenDetails) => {
    setD(x);
    const [a = '', b = ''] = x.open_hours.split('-');
    setFrom(a);
    setTo(b);
    setText(x.description);
  };
  useEffect(() => { twiggy().kitchenDetails(id).then(show, (e) => setMessage({ text: e.message, bad: true })); }, [id]);

  async function run(op: () => Promise<KitchenDetails>, done: string): Promise<boolean> {
    setBusy(true);
    setMessage(null);
    try {
      show(await op());
      setMessage({ text: done });
      return true;
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : 'Couldn’t save that.', bad: true });
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!d) return <div role="status" className="page text-ink-2">{message?.text ?? 'Loading…'}</div>;
  const owner = d.restaurant.role === 'owner';
  return (
    <div className="page !pb-10">
      <h1 className="display pb-3 text-[26px]">Details</h1>
      {message && <p role={message.bad ? 'alert' : 'status'} className={`mb-3 rounded-lg px-3.5 py-2.5 ${message.bad ? 'bg-danger-wash text-danger' : 'bg-leaf-wash'}`}>{message.text}</p>}
      <div className="grid items-start gap-6 @3xl:grid-cols-2 @3xl:gap-10">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void run(() => twiggy().editDetails(id, { open_hours: `${from}-${to}`, description: text }), 'Saved. Customers see it now.'); }}>
          <fieldset disabled={!owner || busy} className="space-y-4">
            <div>
              <p className="text-[14px] font-medium">Usual hours</p>
              <div className="mt-1.5 flex items-center gap-2">
                <input type="time" aria-label="Opens" className="field !w-36" required value={from} onChange={(e) => setFrom(e.target.value)} /> to
                <input type="time" aria-label="Closes" className="field !w-36" required value={to} onChange={(e) => setTo(e.target.value)} />
              </div>
              <p className="mt-1.5 text-[14px] text-ink-3">Shown to customers. The “Take orders” switch decides whether orders come in.</p>
            </div>
            <label className="block text-[14px] font-medium">About the restaurant
              <textarea className="field mt-1.5 !h-24 resize-none py-2.5 font-normal" maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
            {d.description !== d.description_shown && <p className="rounded-lg bg-brand-wash px-3 py-2 text-[14.5px]">Part of this reads like an instruction to an assistant, so customers see only: “{d.description_shown}”</p>}
            {owner && <button className="btn btn-brand h-11 px-6">Save</button>}
          </fieldset>
        </form>
        <section aria-label="Team">
          <h2 className="display text-[19px]">Team</h2>
          <ul className="mt-2 border-t border-rule">
            {d.team.map((p) => (
              <li key={p.user_id} className="flex items-center gap-3 border-b border-rule py-2.5">
                <span className="min-w-0 flex-1"><span className="block truncate font-semibold">{p.name}</span><span className="block truncate text-[14px] text-ink-3">{p.email}</span></span>
                <span className="text-ink-2">{p.role === 'owner' ? 'Owner' : 'Staff'}</span>
                {owner && p.role === 'staff' && <button className="btn btn-line btn-sm" disabled={busy} onClick={() => void run(() => twiggy().removeStaff(id, p.user_id), `${p.name} can no longer open this page.`)}>Remove</button>}
              </li>
            ))}
          </ul>
          {owner && (
            <form className="mt-3 flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => twiggy().addStaff(id, email, code), 'Added. They can run the order board and the menu.')) { setEmail(''); setCode(''); } }}>
              <input type="email" required className="field min-w-[220px] flex-1" aria-label="Email of a new staff member" placeholder="Email of their Twiggy account" value={email} onChange={(e) => setEmail(e.target.value)} />
              <input required maxLength={20} autoComplete="off" autoCapitalize="characters" className="field !w-36" aria-label="Their team code" placeholder="Team code" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className="btn btn-line h-11" disabled={busy}>Add staff</button>
              <p className="basis-full text-[14px] text-ink-3">They find their team code at the bottom of “Partner with Twiggy”. It shows that the account is really theirs.</p>
            </form>
          )}
        </section>
      </div>
    </div>
  );
}
