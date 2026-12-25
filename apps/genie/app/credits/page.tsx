import type { Metadata } from 'next';
import Link from 'next/link';
import { Wordmark } from '@/components/ui/marks';
import { PHOTOS } from '@/lib/photos';

export const metadata: Metadata = { title: 'Photo credits' };

export default function Credits() {
  return (
    <div className="mx-auto max-w-[760px] px-4 pb-20 md:px-8">
      <header className="flex h-[68px] items-center"><Link href="/" aria-label="Twiggy home"><Wordmark onLight /></Link></header>
      <h1 className="pt-2 text-[28px] display">Photo credits</h1>
      <p className="mt-2 text-[15px] leading-relaxed text-ink-2">Thank you to the photographers who share their work on Pexels and Unsplash. The photos are cropped, and show what a dish usually looks like, not a plate from a restaurant on Twiggy.</p>
      <p className="mt-2 text-[15px] leading-relaxed text-ink-2">Weather data by <a href="https://open-meteo.com/" target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-ink">Open-Meteo.com</a> and <a href="https://api.met.no/" target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-ink">MET Norway</a>, both under the <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-ink">CC BY 4.0</a> licence.</p>
      <ul className="mt-6 divide-y divide-rule border-y border-rule">
        {Object.entries(PHOTOS).map(([slug, p]) => (
          <li key={slug} className="flex items-center gap-4 py-3">
            {/* eslint-disable-next-line @next/next/no-img-element -- already sized */}
            <img src={`/dishes/${slug}.webp`} alt="" width={64} height={48} loading="lazy" className="h-12 w-16 rounded-md object-cover" />
            <p className="min-w-0 text-[14px]">
              <span className="block font-medium first-letter:uppercase">{slug.replaceAll('-', ' ')}</span>
              <span className="text-ink-3">{p.author}, <a href={p.source} target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-ink">{p.from}</a></span>
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
