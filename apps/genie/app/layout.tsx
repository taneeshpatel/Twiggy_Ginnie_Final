import type { Metadata, Viewport } from 'next';
import { GeistMono } from 'geist/font/mono';
import './globals.css';

export const metadata: Metadata = {
  title: { default: 'Twiggy: food delivery', template: '%s · Twiggy' },
  description: 'Order food from restaurants near you. Browse and add, or ask Genie. Dishes you can’t eat never reach your cart.',
};

export const viewport: Viewport = {
  themeColor: '#fc5200',
  width: 'device-width',
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN" className={GeistMono.variable}>
      <body>{children}</body>
    </html>
  );
}
