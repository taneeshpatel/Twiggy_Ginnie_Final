import Link from 'next/link';
import { DishPhoto } from '@/components/shop/photo';
import { Wordmark } from '@/components/ui/marks';

export function AuthFrame({ title, subtitle, children, footer }: { title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_minmax(0,560px)]">
      <aside className="relative overflow-hidden bg-brand text-white max-lg:h-[172px]">
        <Link href="/" aria-label="Twiggy home" className="absolute left-4.5 top-4 z-10 lg:left-12 lg:top-9"><Wordmark /></Link>
        <p className="display absolute left-12 top-[128px] max-w-[9ch] text-[clamp(64px,7vw,108px)] !leading-[.92] max-lg:hidden">Good food, near you.</p>
        <DishPhoto name="Veg Thali Coastal" eager sizes="(max-width: 1023px) 210px, 40vw" className="absolute -right-10 top-4 size-[210px] lg:-bottom-[70px] lg:-right-[60px] lg:top-auto lg:size-[min(56vh,40vw)]" />
        <DishPhoto name="Butter Chicken" eager sizes="30vh" className="absolute -bottom-12 left-[-30px] size-[30vh] max-lg:hidden" />
        <DishPhoto name="Gulab Jamun" eager className="absolute bottom-[4vh] left-[29%] size-[21vh] max-lg:hidden" />
      </aside>
      <div className="w-full max-w-[460px] justify-self-center px-5 py-8 lg:self-center">
        <h1 className="display text-[40px] lg:text-[48px]">{title}</h1>
        <p className="mt-2 text-[17px] text-ink-2">{subtitle}</p>
        <div className="mt-7">{children}</div>
        <div className="mt-6 text-ink-2">{footer}</div>
        <p className="mt-6 text-[15px] text-ink-3"><Link href="/privacy" className="underline underline-offset-2 hover:text-ink">Privacy and terms</Link></p>
      </div>
    </div>
  );
}

export function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string | null; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[16px] font-bold">{label}</span>
      {children}
      {error ? <span className="mt-1.5 block text-[15px] text-danger" role="alert">{error}</span> : hint ? <span className="mt-1.5 block text-[15px] text-ink-3">{hint}</span> : null}
    </label>
  );
}
