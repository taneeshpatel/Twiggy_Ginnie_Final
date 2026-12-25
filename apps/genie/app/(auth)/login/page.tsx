'use client';
import Link from 'next/link';
import { Suspense, useState } from 'react';
import { GoogleSignIn } from '@/components/google';
import { AuthFrame, Field } from '@/components/shell/auth-frame';
import { useSkipIfSignedIn } from '@/components/shell/guard';
import { useSession } from '@/lib/store/session';

function LoginForm() {
  const login = useSession((s) => s.login);
  const expired = useSession((s) => s.expired);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await login(String(f.get('email')), String(f.get('password'))); // useSkipIfSignedIn moves on
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Couldn’t sign in.');
      setBusy(false);
    }
  }

  useSkipIfSignedIn();
  return (
    <form method="post" onSubmit={onSubmit} className="space-y-4" noValidate>
      {expired && <p role="status" className="rounded-lg bg-paper-2 px-3.5 py-2.5 text-[14px] text-ink-2">You were signed out. Sign in and you’ll be back where you were.</p>}
      <Field label="Email">
        <input name="email" type="email" autoComplete="email" required className="field" />
      </Field>
      <Field label="Password" error={error}>
        <input name="password" type="password" autoComplete="current-password" required className="field" />
      </Field>
      <button type="submit" disabled={busy} className="btn btn-brand h-[54px] w-full text-[18px]">
        {busy ? 'Signing in…' : 'Sign in'}
      </button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <AuthFrame
      title="Welcome back"
      subtitle="Sign in to pick up where you left off."
      footer={<>New to Twiggy? <Link href="/signup" className="font-medium text-ink underline decoration-rule-2 underline-offset-4 hover:decoration-ink">Create an account</Link></>}
    >
      <Suspense>
        <GoogleSignIn />
        <LoginForm />
      </Suspense>
    </AuthFrame>
  );
}
