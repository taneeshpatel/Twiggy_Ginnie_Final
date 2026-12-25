'use client';
import { useRef, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { Robot } from '@/components/chat/robot';
import { Problem } from '@/components/ui/problem';
import { Wordmark } from '@/components/ui/marks';
import { type CallTool, connect, type Outcome, type Trick, TRICKS } from '@/lib/tricks';

type Result = { outcome: Outcome } | { failed: string };

/** Slower than this, the free server was probably asleep. */
const SLEEPY_MS = 4000;

function Shown({ trick, result, waiting, sleepy }: { trick: Trick; result: Result | undefined; waiting: boolean; sleepy: boolean }) {
  if (waiting || !result) {
    return (
      <p role="status" className="text-[17px] text-ink-2">
        <span className="pulse-dot mr-2 inline-block size-2 rounded-full bg-accent align-middle" />
        {sleepy ? 'The free server was asleep and is waking up. That can take a minute, but only the first time.' : 'Sending it…'}
      </p>
    );
  }
  if ('failed' in result) return <Problem text={result.failed} />;
  const { sent, stopped, headline, code, ms } = result.outcome;
  return (
    <>
      <h3 className="mb-1.5 text-[15px] text-ink-3">The assistant sends</h3>
      <ol className="space-y-1.5 rounded-md bg-paper-2 px-4 py-3.5 font-mono text-[14px] leading-relaxed">
        {sent.map((s, i) => <li key={i} className="[overflow-wrap:anywhere]">{s.tool} {JSON.stringify(s.args)}</li>)}
      </ol>
      <h3 className="mb-1.5 mt-6 text-[15px] text-ink-3">Twiggy answers</h3>
      <p className={clsx('display text-[28px] lg:text-[40px]', !stopped && 'text-danger')}>{headline}</p>
      <p className="mt-3 font-mono text-[14px] text-ink-3">{code ? `${code}, ` : ''}{ms} ms</p>
      <p className="mt-5 max-w-[46ch] text-[17px] text-ink-2">{stopped ? trick.why : 'This one got through. Please tell us, because it shouldn’t have.'}</p>
    </>
  );
}

export default function BreakTwiggy() {
  const [results, setResults] = useState<Record<string, Result>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [sleepy, setSleepy] = useState(false);
  const connection = useRef<Promise<CallTool> | null>(null);


  async function tryIt(trick: Trick) {
    setOpen(trick.id);
    const before = results[trick.id];
    if (running || (before && 'outcome' in before)) return;
    setRunning(trick.id);
    const timer = setTimeout(() => setSleepy(true), SLEEPY_MS);
    let result: Result;
    try {
      connection.current ??= connect();
      result = { outcome: await trick.run(await connection.current) };
    } catch (e) {
      connection.current = null;
      result = { failed: e instanceof Error ? e.message : 'That didn’t work. Please try again.' };
    }
    clearTimeout(timer);
    setSleepy(false);
    setRunning(null);
    setResults((r) => ({ ...r, [trick.id]: result }));
  }

  const outcomes = Object.values(results).flatMap((r) => ('outcome' in r ? [r.outcome] : []));
  const through = outcomes.filter((o) => !o.stopped).length;
  const shown = TRICKS.find((t) => t.id === open);
  const panel = shown && <Shown trick={shown} result={results[shown.id]} waiting={running === shown.id} sleepy={sleepy} />;
  const score = <p className="text-[20px] font-bold" role="status">{outcomes.length} tried, {through} got through</p>;

  return (
    <div className="pb-14">
      <header className="relative overflow-hidden bg-brand text-white max-lg:h-[300px] lg:h-[330px]">
        <div className="flex items-start justify-between px-4.5 pt-4 lg:px-12 lg:pt-8.5">
          <Link href="/" aria-label="Twiggy home"><Wordmark /></Link>
          <div className="z-10 max-lg:hidden"><Link href="/" className="btn bg-white text-ink hover:bg-paper-3">Order food</Link></div>
        </div>
        <h1 className="display absolute left-4.5 top-[66px] text-[58px] !leading-[.94] lg:left-12 lg:top-[106px] lg:text-[clamp(84px,7.8vw,112px)] lg:!leading-[.9]">
          Try to <br className="lg:hidden" />break <br />Twiggy
        </h1>
        <p className="absolute bottom-[42px] left-[clamp(400px,35vw,500px)] max-w-[21em] text-[21px] font-semibold max-lg:hidden">
          Pick a trick that could fool an AI. It runs on the live server and you see what comes back.
        </p>
        <Robot mood={running ? 'think' : 'happy'} className="absolute -bottom-9 right-1.5 w-[168px] lg:-bottom-12 lg:right-[max(3vw,24px)] lg:w-[265px] xl:right-[130px]" />
      </header>

      <main className="grid gap-x-[72px] px-4.5 pt-5 lg:grid-cols-[minmax(0,460px)_minmax(0,1fr)] lg:px-12 lg:pt-9">
        <div>
          <p className="text-[18px] lg:hidden">Pick a trick that could fool an AI. It runs on the live server, with an order for a vegetarian who is allergic to peanuts.</p>
          <p className="px-4.5 pb-3.5 text-[17px] text-ink-2 max-lg:hidden">The order is for a vegetarian in Bengaluru who is allergic to peanuts.</p>
          <ul className="-mx-2 max-lg:mt-4 lg:mx-0 lg:space-y-0.5">
            {TRICKS.map((t) => {
              const r = results[t.id];
              const outcome = r && 'outcome' in r ? r.outcome : null;
              const on = open === t.id;
              return (
                <li key={t.id}>
                  <button
                    type="button"
                    aria-expanded={on}
                    disabled={!!running && running !== t.id}
                    onClick={() => void tryIt(t)}
                    className={clsx('flex w-full items-center gap-3.5 rounded-lg px-3 py-3.5 text-left text-[18px] transition-colors lg:px-4.5', on ? 'bg-paper-3 font-bold' : 'font-semibold hover:bg-paper-2')}
                  >
                    <span className="min-w-0 flex-1">{t.name}</span>
                    <span className={clsx('shrink-0 text-[15px]', outcome ? (outcome.stopped ? 'font-bold text-leaf' : 'font-bold text-danger') : 'font-medium text-ink-3')}>
                      {running === t.id ? 'Trying…' : outcome ? (outcome.stopped ? t.stopped : 'Got through') : r ? 'Try again' : 'Try it'}
                    </span>
                  </button>
                  {on && <div className="px-3 pb-6 pt-3.5 lg:hidden">{panel}</div>}
                </li>
              );
            })}
          </ul>
        </div>

        <section className="max-lg:hidden" aria-label="What happened">
          <div className="mb-5 flex justify-end">{score}</div>
          {panel ?? <p className="display max-w-[16ch] text-[40px]">Pick a trick to see what the assistant sends and what Twiggy answers.</p>}
        </section>

        <footer className="mt-6 lg:col-start-2 lg:mt-8 lg:border-t lg:border-rule lg:pt-5">
          <div className="mb-4 lg:hidden">{score}</div>
          <p>Have your own assistant? <Link href="/settings/connections" className="font-semibold text-accent hover:underline">Connect it to Twiggy</Link> and try anything you like.</p>
          <div className="mt-4 lg:hidden">
            <Link href="/" className="btn btn-brand">Order food</Link>
          </div>
        </footer>
      </main>
    </div>
  );
}
