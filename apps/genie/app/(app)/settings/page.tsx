'use client';
import { Suspense, useState } from 'react';
import { GoogleConnection } from '@/components/google';
import { ProfileForm } from '@/components/profile-form';
import { Problem } from '@/components/ui/problem';
import { useAttempt } from '@/components/ui/use-attempt';
import { twiggy } from '@/lib/client';
import { mergeFood } from '@/lib/profile-draft';
import { useSession } from '@/lib/store/session';
import { useCart } from '@/lib/store/cart';

export default function ProfileSettings() {
  const profile = useSession((s) => s.profile)!;
  const update = useSession((s) => s.update);
  const refreshCart = useCart((s) => s.refresh);
  const { problem, busy, attempt } = useAttempt();
  const [saved, setSaved] = useState(false);

  return (
    <div>
      <p className="pb-4 pt-3 text-ink-2">
        This is the only place your diet can be relaxed or an allergen removed. In chat, Genie can only make these stricter: tell it “I’m allergic to peanuts” and it is added here.
      </p>
      <div role="status" aria-live="polite" className="h-0">
        {saved && <span className="sr-only">Saved</span>}
      </div>
      <Suspense><GoogleConnection /></Suspense>
      <ProfileForm
        key={profile.user_id}
        withAddress={false}
        initial={profile}
        submitLabel={saved ? 'Saved' : 'Save changes'}
        busy={busy}
        onSubmit={async (mine) => {
          const done = await attempt(async () => {
            // Read again first: something may have been added from another tab or an assistant since this page opened.
            const now = await twiggy().me();
            if (now) await update(mergeFood(profile, mine, now));
          });
          if (!done) return;
          void refreshCart();
          setSaved(true);
          setTimeout(() => setSaved(false), 2000);
        }}
      />
      <Problem text={problem && `${problem} Your changes aren’t saved.`} className="mt-3" />
    </div>
  );
}
