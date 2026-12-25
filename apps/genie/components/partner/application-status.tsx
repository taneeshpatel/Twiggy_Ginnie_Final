import type { MyApplication } from '@twiggy/contracts';

/** What became of someone's latest request. Nothing once it is approved: they see the real thing instead. */
export function ApplicationStatus({ app }: { app: MyApplication | null }) {
  if (!app || app.status === 'approved') return null;
  const waiting = app.status === 'pending';
  return (
    <p role="status" className={`mt-4 rounded-lg px-3.5 py-3 ${waiting ? 'bg-brand-wash' : 'bg-danger-wash'}`}>
      <span className="font-bold">{app.title}: {waiting ? 'waiting for an admin to check it.' : 'not approved.'}</span> {app.reply || (waiting && 'This page changes by itself when there is an answer.')}
    </p>
  );
}
