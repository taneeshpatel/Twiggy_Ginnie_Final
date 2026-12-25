'use client';
import Link from 'next/link';
import { Suspense, useState } from 'react';
import { GoogleSignIn } from '@/components/google';
import { AuthFrame, Field } from '@/components/shell/auth-frame';
import { useSkipIfSignedIn } from '@/components/shell/guard';
import { useSession } from '@/lib/store/session';

export default function SignupPage() {
  const signup = useSession((s) => s.signup);
  useSkipIfSignedIn();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const name = String(f.get('name') ?? '').trim();
    const email = String(f.get('email') ?? '').trim();
    const password = String(f.get('password') ?? '');
    const errs: Record<string, string> = {};
    if (!name) errs.name = 'Enter your name.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) errs.email = 'Enter a valid email.';
    if (password.length < 10) errs.password = 'Use at least 10 characters.';
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      await signup(name, email, password);
    } catch (err) {
      setErrors({ form: err instanceof Error ? err.message : 'Couldn’t create the account.' });
      setBusy(false);
    }
  }

  return (
    <AuthFrame
      title="Create your account"
      subtitle="Two minutes, then order."
      footer={<>Already have an account? <Link href="/login" className="font-medium text-ink underline decoration-rule-2 underline-offset-4 hover:decoration-ink">Sign in</Link></>}
    >
      <Suspense><GoogleSignIn /></Suspense>
      <form method="post" onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field label="Name" error={errors.name}>
          <input name="name" autoComplete="given-name" className="field" />
        </Field>
        <Field label="Email" error={errors.email}>
          <input name="email" type="email" autoComplete="email" className="field" />
        </Field>
        <Field label="Password" hint="At least 10 characters." error={errors.password}>
          <input name="password" type="password" autoComplete="new-password" className="field" />
        </Field>
        {errors.form && <p role="alert" className="text-[13.5px] text-danger">{errors.form}</p>}
        <button type="submit" disabled={busy} className="btn btn-brand h-[54px] w-full text-[18px]">
          {busy ? 'Creating account…' : 'Continue'}
        </button>
      </form>
    </AuthFrame>
  );
}
