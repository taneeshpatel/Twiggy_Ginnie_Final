'use client';
import { useState } from 'react';
import { Dialog } from '@/components/ui/dialog';
import { Problem } from '@/components/ui/problem';
import { useAttempt } from '@/components/ui/use-attempt';

/** For the admin: takes a restaurant or a rider's job away, after asking once. */
export function TakeAway({ name, question, run }: { name: string; question: string; run: () => Promise<void> }) {
  const [asking, setAsking] = useState(false);
  const { problem, busy, attempt } = useAttempt();
  return (
    <>
      <button className="btn btn-line btn-sm" aria-label={`Remove ${name}`} onClick={() => setAsking(true)}>Remove</button>
      {asking && (
        <Dialog title={`Remove ${name}?`} onClose={() => setAsking(false)}>
          <div className="px-5 pb-5 pt-2">
            <p className="text-ink-2">{question}</p>
            <Problem text={problem} className="mt-3" />
            <div className="mt-5 flex gap-2">
              <button className="btn btn-brand h-11 flex-1" disabled={busy} onClick={async () => { if (await attempt(run)) setAsking(false); }}>Remove</button>
              <button className="btn btn-line h-11" onClick={() => setAsking(false)}>Keep</button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
