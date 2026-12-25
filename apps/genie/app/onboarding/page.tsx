'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { FullPageLoader, useRequireProfile } from '@/components/shell/guard';
import { ProfileForm } from '@/components/profile-form';
import { Wordmark } from '@/components/ui/marks';
import { takePage } from '@/lib/return-to';
import { useSession } from '@/lib/store/session';

export default function Onboarding() {
  const profile = useRequireProfile({ onboarding: true });
  const update = useSession((s) => s.update);
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!profile) return <FullPageLoader />;

  return (
    <div className="@container mx-auto max-w-[920px] px-4 pb-10 md:px-8">
      <header className="flex h-16 items-center gap-3">
        <Wordmark onLight />
      </header>
      <div className="pb-5 pt-1">
        <h1 className="display text-[28px] md:text-[32px]">Hi {profile.name.split(' ')[0]}. How do you eat?</h1>
        <p className="mt-1.5 text-[16px] text-ink-2">You set this up once. Every search, menu and order follows it, and you can change it in your account.</p>
      </div>
      {error && <p role="alert" className="mb-5 rounded-lg bg-danger-wash px-3 py-2 text-[14px] text-danger">{error}</p>}
      <ProfileForm
        initial={profile}
        submitLabel="Save and start ordering"
        busy={busy}
        onSubmit={async (d) => {
          setBusy(true);
          setError(null);
          try {
            await update({ ...d, onboarded: true });
            window.scrollTo(0, 0); // Next keeps the scroll here, which hid the top of the home page
            router.replace(takePage());
          } catch (e) {
            setError(e instanceof Error ? e.message : 'Couldn’t save that.');
            setBusy(false);
          }
        }}
      />
    </div>
  );
}
