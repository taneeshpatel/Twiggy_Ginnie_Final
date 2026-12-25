'use client';
import { useState } from 'react';
import clsx from 'clsx';
import { type RiderJob, formatINR } from '@twiggy/contracts';
import { Items } from '@/components/partner/board';
import type { Run } from '@/components/rider/rider-app';
import { Dialog } from '@/components/ui/dialog';
import { twiggy } from '@/lib/client';

const PROBLEMS = ['The customer isn’t answering', 'The address is wrong', 'The customer can’t pay', 'My vehicle broke down'];
const DONE = { ASSIGNED: 1, AT_RESTAURANT: 2, PICKED_UP: 3 } as Record<RiderJob['step'], number>;

function CodeInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="relative">
      <div className="grid grid-cols-4 gap-2" aria-hidden>
        {[0, 1, 2, 3].map((i) => <span key={i} className={clsx('grid h-14 place-items-center rounded-lg border text-[26px] font-bold tabular-nums', value.length > i ? 'border-accent' : 'border-rule-2')}>{value[i]}</span>)}
      </div>
      <input
        aria-label="Delivery code" inputMode="numeric" autoComplete="off" maxLength={4} value={value} onChange={(e) => onChange(e.target.value.replace(/\D/g, ''))}
        className="absolute inset-0 size-full rounded-lg bg-transparent text-transparent caret-transparent outline-offset-4"
      />
    </div>
  );
}

function Directions({ to }: { to: { lat: number; lng: number } }) {
  return <a href={`https://www.google.com/maps/dir/?api=1&destination=${to.lat},${to.lng}`} target="_blank" rel="noreferrer" className="btn btn-line btn-sm shrink-0">Directions</a>;
}

/** One delivery, one step at a time, with one thing to press. */
export function Job({ job, busy, run }: { job: RiderJob; busy: boolean; run: Run }) {
  const [code, setCode] = useState('');
  const [paid, setPaid] = useState(false);
  const [asking, setAsking] = useState<'problem' | 'drop' | null>(null);
  const [other, setOther] = useState('');
  const step = (name: 'arrive' | 'pick-up' | 'drop') => run(() => twiggy().riderStep(job.order_id, name));
  const report = async (text: string) => { if (await run(() => twiggy().reportProblem(job.order_id, text))) setAsking(null); };
  const riding = job.step === 'PICKED_UP';
  const there = job.step === 'AT_RESTAURANT';
  const big = 'btn btn-brand mt-4 h-[52px] w-full text-[17px]';

  return (
    <section aria-label="Your delivery">
      <div className="mb-3.5 grid grid-cols-4 gap-1.5" aria-hidden>{[1, 2, 3, 4].map((n) => <span key={n} className={clsx('h-[5px] rounded-full', n < DONE[job.step] ? 'bg-accent' : n === DONE[job.step] ? 'bg-brand' : 'bg-rule')} />)}</div>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="display text-[26px]">{riding ? `Take the order to ${job.customer}` : there ? 'Collect the order' : `Go to ${job.restaurant.name}`}</h1>
          <p className="mt-1 text-[16px] text-ink-2">{riding ? job.address.line.includes(job.address.city) ? job.address.line : `${job.address.line}, ${job.address.city}` : there ? (job.food_ready ? 'The food is ready.' : 'The kitchen is still cooking.') : job.food_ready ? 'The food is ready and waiting.' : 'The food is still being cooked.'}</p>
        </div>
        {!there && <Directions to={riding ? job.address : job.restaurant} />}
      </div>

      {!riding && (
        <div className="mt-4 flex items-center justify-between gap-3 rounded-lg bg-brand-wash px-4 py-2.5">
          <span>Tell the kitchen this code</span><span className="display text-[28px] tabular-nums tracking-[0.12em]">{job.pickup_code}</span>
        </div>
      )}
      {riding && (
        <>
          <p className="pb-2 pt-4 text-[16px]">Ask {job.customer} for the 4-digit code</p>
          <CodeInput value={code} onChange={setCode} />
          <label className="mt-4 flex cursor-pointer items-center gap-3 border-y border-rule py-3 text-[16px]">
            <input type="checkbox" className="size-5 accent-accent" checked={paid} onChange={(e) => setPaid(e.target.checked)} />
            <span className="flex-1">I collected the cash</span><b className="text-[18px] tabular-nums">{formatINR(job.cash_inr)}</b>
          </label>
        </>
      )}
      <div className={clsx(riding ? 'mt-3' : 'mt-4')}><Items items={job.items} /></div>
      {job.problem && <p role="status" className="mt-4 rounded-lg bg-brand-wash px-3.5 py-2.5"><b>Reported: {job.problem}.</b> An admin will decide what happens. If it sorts itself out, just carry on.</p>}

      {riding
        ? <button className={big} disabled={busy || code.length < 4 || !paid} onClick={() => void run(() => twiggy().handOver(job.order_id, code, job.cash_inr)).then((ok) => { if (!ok) setCode(''); })}>Mark as delivered</button>
        : there
          ? <button className={big} disabled={busy || !job.food_ready} onClick={() => void step('pick-up')}>{job.food_ready ? 'I have the food' : 'Waiting for the kitchen'}</button>
          : <button className={big} disabled={busy} onClick={() => void step('arrive')}>I’m at the restaurant</button>}
      <button className="mt-3 w-full py-2 text-center font-semibold text-ink-2 hover:text-ink" onClick={() => setAsking(riding ? 'problem' : 'drop')}>{riding ? 'Report a problem' : 'I can’t do this delivery'}</button>

      {asking === 'drop' && (
        <Dialog title="Give this delivery back?" onClose={() => setAsking(null)}>
          <div className="space-y-4 p-5">
            <p>The next rider is asked right away. You won’t get this one again.</p>
            <div className="flex gap-2"><button className="btn btn-brand h-11 flex-1" disabled={busy} onClick={() => void step('drop')}>Give it back</button><button className="btn btn-line h-11 flex-1" onClick={() => setAsking(null)}>Keep it</button></div>
          </div>
        </Dialog>
      )}
      {asking === 'problem' && (
        <Dialog title="What’s wrong?" onClose={() => setAsking(null)}>
          <div className="space-y-2 p-5">
            {PROBLEMS.map((p) => <button key={p} className="btn btn-line h-11 w-full !justify-start" disabled={busy} onClick={() => void report(p)}>{p}</button>)}
            <form className="flex gap-2 pt-2" onSubmit={(e) => { e.preventDefault(); void report(other.trim()); }}>
              <input className="field" aria-label="Something else" placeholder="Something else" maxLength={200} value={other} onChange={(e) => setOther(e.target.value)} />
              <button className="btn btn-brand h-auto" disabled={busy || other.trim().length < 3}>Send</button>
            </form>
          </div>
        </Dialog>
      )}
    </section>
  );
}
