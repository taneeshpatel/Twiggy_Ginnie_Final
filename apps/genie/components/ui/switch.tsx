import clsx from 'clsx';

export function Switch({ on, label, onChange, disabled, onDark }: { on: boolean; label: string; onChange: (on: boolean) => void; disabled?: boolean; onDark?: boolean }) {
  return (
    <button
      type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}
      className={clsx('relative h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-50', on ? 'bg-brand' : onDark ? 'bg-white/30' : 'bg-rule-2')}
    >
      <span className={clsx('absolute left-1 top-1 size-5 rounded-full bg-white transition-transform', on && 'translate-x-5')} />
    </button>
  );
}
