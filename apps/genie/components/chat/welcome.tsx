'use client';
import { useEffect, useState } from 'react';
import { type Profile, formatINR } from '@twiggy/contracts';
import { DishPhoto } from '@/components/shop/photo';
import { twiggy, type Usual, type Weather } from '@/lib/client';
import { useCart } from '@/lib/store/cart';
import { useChat } from '@/lib/store/chat';

/** Something to ask, with a dish that pictures it. */
type Idea = [text: string, dish: string];

/** When it rains, or on a very hot or cold day. */
const FOR_WEATHER: Record<NonNullable<Weather['kind']>, Idea> = {
  rain: ['A snack for this rain', 'Vada Pav'], hot: ['Something light for this heat', 'Idli Sambar'], cold: ['Something warm for this cold', 'Dal Makhani'],
};

/** By the time of day and the profile. */
function ideas(p: Profile, h: number): Idea[] {
  const veg = p.diet !== 'nonveg';
  const b = Math.min(p.budget_inr, 350);
  if (h < 11) return [['Idli sambar, quick', 'Idli Sambar'], [`A light breakfast under ${formatINR(Math.min(b, 200))}`, 'Rava Upma'], ['Masala dosa in 30 minutes', 'Masala Dosa'], ['Something healthy and filling', 'Millet Khichdi']];
  if (h < 16) return [veg ? [`Veg thali under ${formatINR(b)}`, 'Veg Thali Coastal'] : ['Chicken biryani for two', 'Hyderabadi Chicken Biryani'], ['A light, healthy lunch', 'Quinoa Salad'], ['Something spicy under ₹300 in 30 minutes', 'Chole Bhature'], ['Chinese, not too spicy', 'Veg Hakka Noodles']];
  if (h < 19) return [['Street food snack under ₹150', 'Pav Bhaji'], ['Pani puri', 'Pani Puri'], ['Something sweet under ₹150', 'Gulab Jamun'], ['Kuch teekha, jaldi', 'Mysore Masala Dosa']];
  return [veg ? [`Paneer, nice and spicy, under ${formatINR(b)}`, 'Paneer Butter Masala'] : ['Hyderabadi chicken biryani', 'Hyderabadi Chicken Biryani'], ['A light dinner under ₹350', 'Idli Sambar'], ['Dessert under ₹150', 'Gulab Jamun'], ['Something spicy that arrives in 30 minutes', 'Pav Bhaji']];
}

export function Welcome({ profile, onPick }: { profile: Profile; onPick: (t: string) => void }) {
  const [usual, setUsual] = useState<Usual | null>(null);
  const [weather, setWeather] = useState<Weather | null>(null);
  useEffect(() => {
    twiggy().usuals().then((u) => setUsual(u.find((x) => x.allowed_for_you) ?? null), () => {});
  }, []);
  useEffect(() => { twiggy().weather().then(setWeather, () => {}); }, [profile.address.city]);
  const usually = ideas(profile, new Date().getHours());
  const shown = weather?.kind ? [FOR_WEATHER[weather.kind], ...usually.slice(0, 3)] : usually;

  return (
    <div className="pb-2">
      <p className="display text-[28px]">What would you like to eat, {profile.name.split(' ')[0]}?</p>
      <p className="mt-2.5 text-[16.5px] text-ink-3">I find the dish and fill your cart. You say yes before anything is ordered.</p>
      {weather?.kind && (
        <p className="mt-2 text-[16.5px] text-ink-2">
          {weather.kind === 'rain' ? `It’s raining in ${weather.city}.` : `It’s ${weather.degrees}° in ${weather.city}.`}{' '}
          <a href="/credits" target="_blank" className="whitespace-nowrap text-[14px] text-ink-3 underline underline-offset-2 hover:text-ink">Open-Meteo.com, MET Norway</a>
        </p>
      )}
      {usual && (
        <button onClick={() => onPick('Get me my usual')} className="mt-3.5 flex w-full items-center gap-3 rounded-xl bg-card p-3 text-left hover:bg-paper-3">
          <DishPhoto name={usual.name} className="size-14 shrink-0" />
          <span className="min-w-0 flex-1"><span className="block text-[17px] font-bold">Your usual</span><span className="block truncate text-[15px] text-ink-3">{usual.name}, {usual.restaurant_name}</span></span>
        </button>
      )}
      <ul className="mt-3.5 grid grid-cols-2 gap-3">
        {shown.map(([text, dish]) => (
          <li key={text}>
            <button onClick={() => onPick(text)} className="flex h-full w-full flex-col gap-2.5 rounded-xl bg-card p-3.5 text-left text-[16px] font-semibold leading-[1.2] transition-colors hover:bg-paper-3">
              <DishPhoto name={dish} className="h-[84px] w-full" />{text}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Next things to say, from where the order stands. */
export function Suggestions({ profile }: { profile: Profile }) {
  const { busy, send } = useChat();
  const pending = useChat((s) => s.thread.pending);
  const items = useCart((s) => s.cart?.items.length ?? 0);
  if (busy || (pending && pending.kind !== 'preview')) return null;
  const next = pending && items ? ['Make it two', 'Something less spicy', 'What’s in my cart?'] : items ? ['Checkout', 'What’s in my cart?', 'Clear my cart'] : ideas(profile, new Date().getHours()).slice(0, 2).map(([text]) => text);
  return (
    <div className="shelf -mx-5 mb-2.5 gap-2 px-5" role="group" aria-label="Suggestions">
      {next.map((s) => <button key={s} onClick={() => void send(s)} className="chip shrink-0">{s}</button>)}
    </div>
  );
}
