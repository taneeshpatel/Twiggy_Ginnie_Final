'use client';
import { useEffect, useRef } from 'react';
import clsx from 'clsx';
import { IconX } from './icons';

/** The browser's own modal: focus stays inside and Escape closes it. A bottom sheet on phones. */
export function Dialog({ title, onClose, children, className }: { title: string; onClose: () => void; children: React.ReactNode; className?: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    if (!el.open) el.showModal();
    const { overflow } = document.body.style;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = overflow;
      el.close();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => e.target === ref.current && onClose()}
      className={clsx('sheet m-0 w-full max-w-none rounded-t-[28px] bg-card p-0 text-ink sm:m-auto sm:max-w-[460px] sm:rounded-[28px]', className)}
    >
      <div className="flex max-h-[85dvh] flex-col">
        <div className="flex items-center gap-3 px-5 pb-1 pt-4">
          <h2 className="min-w-0 flex-1 truncate display text-[24px]">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="-mr-2 grid size-10 place-items-center rounded-full text-ink-2 hover:bg-paper-2"><IconX /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
      </div>
    </dialog>
  );
}
