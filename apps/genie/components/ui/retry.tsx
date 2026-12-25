/** Part of a page that couldn't load. */
export function Retry({ reason, onRetry }: { reason: string; onRetry: () => Promise<void> | void }) {
  return (
    <p role="alert" className="page flex flex-wrap items-center gap-3">
      {reason} <button className="btn btn-line btn-sm" onClick={() => void onRetry()}>Try again</button>
    </p>
  );
}
