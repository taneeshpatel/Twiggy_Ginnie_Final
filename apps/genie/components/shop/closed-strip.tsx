import clsx from 'clsx';

/** Red and white tape, as across the door of a shut shop. */
export function ClosedStrip({ className }: { className?: string }) {
  return (
    <p className={clsx('closed-strip pointer-events-none flex h-7 justify-center text-white', className)}>
      <span className="flex items-center bg-heat px-4 text-[17px] font-extrabold">Closed</span>
    </p>
  );
}
