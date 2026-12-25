'use client';
import { useEffect, useRef, useState } from 'react';

/** Open or closed, for a small menu: a press outside it or Escape closes it. Put `ref` around the button and the menu. */
export function useMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const press = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    // Before anything around the menu hears it: Escape closes one thing at a time.
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); } };
    document.addEventListener('mousedown', press);
    document.addEventListener('keydown', esc, true);
    return () => {
      document.removeEventListener('mousedown', press);
      document.removeEventListener('keydown', esc, true);
    };
  }, [open]);
  return { open, setOpen, ref };
}
