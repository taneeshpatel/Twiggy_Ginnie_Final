'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { useGenie } from '@/lib/store/genie';

/** Genie used to be a page of its own. Old links open it beside the restaurants, with any words they carried. */
export default function ChatPage() {
  const router = useRouter();
  useEffect(() => {
    const ask = new URLSearchParams(window.location.search).get('ask');
    router.replace('/');
    // After the page change, which closes the phone's sheet.
    const t = setInterval(() => {
      if (window.location.pathname !== '/') return;
      clearInterval(t);
      setTimeout(() => useGenie.getState().open(ask?.slice(0, 500) ?? undefined), 50);
    }, 50);
  }, [router]);
  return null;
}
