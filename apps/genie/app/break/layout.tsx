import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Try to break Twiggy',
  description: 'Pick a trick that could fool an AI. It runs on Twiggy’s live server, and you see what comes back.',
};

export default function BreakLayout({ children }: { children: React.ReactNode }) {
  return children;
}
