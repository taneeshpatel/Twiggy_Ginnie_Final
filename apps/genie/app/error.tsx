'use client';
import { useEffect } from 'react';
import { LoadFailed } from '@/components/shell/guard';

/** When a page breaks while it is drawn. */
export default function PageError({ error, reset }: { error: Error; reset: () => void }) {
  useEffect(() => { console.error(error); }, [error]);
  return <LoadFailed title="Something broke on this page" reason="Your cart and orders are safe. If it happens again, reload the page." onRetry={reset} />;
}
