import type { Metadata } from 'next';
import Link from 'next/link';
import { Wordmark } from '@/components/ui/marks';

export const metadata: Metadata = { title: 'Page not found' };

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center px-6">
      <div className="w-full max-w-[420px]">
        <Wordmark onLight />
        <h1 className="mt-6 display text-[26px]">There’s no page at this address</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-2">The link may be old or mistyped.</p>
        <div className="mt-5 flex gap-2">
          <Link href="/" className="btn btn-brand h-11">See restaurants</Link>
          <Link href="/orders" className="btn btn-line h-11">Your orders</Link>
        </div>
      </div>
    </main>
  );
}
