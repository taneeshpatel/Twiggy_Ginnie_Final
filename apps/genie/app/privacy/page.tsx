import type { Metadata } from 'next';
import Link from 'next/link';
import { Wordmark } from '@/components/ui/marks';

export const metadata: Metadata = { title: 'Privacy and terms' };

const link = 'underline underline-offset-2 hover:text-ink';

function Part({ id, title, children }: { id?: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} className="mt-9 scroll-mt-6">
      <h2 className="display text-[22px]">{title}</h2>
      <div className="mt-2 space-y-2.5 text-[16px] leading-relaxed text-ink-2">{children}</div>
    </section>
  );
}

/** Google asks every public app that offers its sign-in for these two links. Keep it true when something new is stored or sent. */
export default function Privacy() {
  return (
    <div className="mx-auto max-w-[680px] px-4 pb-20 md:px-8">
      <header className="flex h-[68px] items-center"><Link href="/" aria-label="Twiggy home"><Wordmark onLight /></Link></header>
      <h1 className="pt-2 text-[34px] display">Privacy and terms</h1>
      <p className="mt-2 text-[16px] leading-relaxed text-ink-2">Twiggy is a food ordering demo with an assistant called Genie. Restaurants, orders and deliveries on it are simulated.</p>

      <Part title="What Twiggy keeps">
        <p>Your name, email, food preferences, allergies, budget and addresses. Your carts, orders, ratings and saved dishes. Your chats with Genie, and the tastes it remembers from them. If you have a password, only a scrambled form of it.</p>
        <p>One cookie keeps you signed in, one recognises your browser when you sign in, and one lasts ten minutes while you sign in with Google. There are no advertising or tracking cookies.</p>
      </Part>
      <Part title="Signing in with Google">
        <p>Google tells Twiggy your name, your email address and a number that identifies your Google account. Twiggy uses them only to make your account, sign you in and call you by your name. It can’t see your Google password, mail, contacts or files.</p>
      </Part>
      <Part title="Who else gets something">
        <p>To answer you, Genie sends your message to an AI service, Google Gemini or Groq. With it go the name you gave, your diet, allergies, tastes, budget and city, your cart and your recent orders. Your email and street address are not added, and phone numbers, emails and card numbers that you type are removed first.</p>
        <p>A voice recording goes to the same services to be written down. Twiggy doesn’t keep it.</p>
        <p>The weather services get your city’s position, and OpenStreetMap sends the map pictures you look at to your browser. If someone runs a restaurant or delivers on Twiggy, they see what they need for your order. An assistant that you connect in Settings can use your account until you remove it.</p>
        <p>Twiggy sells nothing about you and shows no ads.</p>
      </Part>
      <Part title="Deleting it">
        <p>In Settings you can delete your chats, tastes and addresses, or your whole account. After that, past orders stay without your name and address.</p>
      </Part>
      <Part id="terms" title="Terms">
        <p>Twiggy is free, and nothing you order is cooked, charged or delivered. It comes as it is, without a guarantee that it is always there.</p>
        <p>Don’t rely on it for a real allergy: what it says about a dish comes from sample data. Please don’t put in other people’s details or anything secret.</p>
      </Part>
      <p className="mt-9 text-[15px] text-ink-3"><Link href="/credits" className={link}>Photo and weather credits</Link></p>
    </div>
  );
}
