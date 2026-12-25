'use client';
import { useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { twiggy, type GoogleStatus } from '@/lib/client';

const ERRORS: Record<string, string> = {
  google_email_taken: 'That email already has a Twiggy account. Sign in with your password, then connect Google in Settings.',
  google_expired: 'That sign-in took too long or was opened in another tab. Please try again.',
  google_unverified: 'Google hasn’t verified that email address, so it can’t be used here.',
  google_failed: 'Google sign-in didn’t work. Please try again, or use your email and password.',
  google_off: 'Google sign-in isn’t set up here yet. Use your email and password.',
};

const start = (params: Record<string, string>) => `/core/api/auth/google/start?${new URLSearchParams(params)}`;

function useGoogle() {
  const [status, setStatus] = useState<GoogleStatus | null>(null);
  useEffect(() => {
    // Without an answer the button stays hidden, and the password form still works.
    twiggy().googleStatus().then(setStatus, () => {});
  }, []);
  return status;
}

function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" className="size-[18px]" aria-hidden>
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

/** Above the password form. While developing it also says when Google still has to be set up. */
export function GoogleSignIn() {
  const status = useGoogle();
  const params = useSearchParams();
  const error = ERRORS[params.get('error') ?? ''];
  return (
    <>
      {error && <p role="alert" className="mb-5 border-l-2 border-danger pl-3 text-[13.5px] leading-relaxed text-ink">{error}</p>}
      {status?.needs_setup && (
        <div className="mb-6">
          <button type="button" disabled className="btn h-[52px] w-full border-[1.5px] border-rule-2 bg-white hover:border-ink-3"><GoogleMark /> Continue with Google</button>
          <p className="mt-2 text-[13px] leading-relaxed text-ink-3">
            Google sign-in isn’t set up on this server yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to <code className="font-mono text-[13px]">apps/api/.env</code>; the steps are in <code className="font-mono text-[13px]">docs/GOOGLE_SIGN_IN.md</code>. Your email works below.
          </p>
        </div>
      )}
      {status?.enabled && (
        <div className="mb-6">
          <a href={start({ next: params.get('next') ?? '/' })} className="btn h-[52px] w-full border-[1.5px] border-rule-2 bg-white hover:border-ink-3">
            <GoogleMark /> Continue with Google
          </a>
          <div className="mt-6 flex items-center gap-3 text-[13px] text-ink-3">
            <span className="h-px flex-1 bg-rule" /> or use your email <span className="h-px flex-1 bg-rule" />
          </div>
        </div>
      )}
    </>
  );
}

/** In Settings: which Google account signs in here, and a way to connect one. */
export function GoogleConnection() {
  const status = useGoogle();
  const code = useSearchParams().get('error');
  if (!status?.enabled) return null;
  const error = code === 'google_email_taken' ? 'That Google account already belongs to another Twiggy account.' : ERRORS[code ?? ''];
  return (
    <section className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-rule py-5" aria-label="Google sign-in">
      <GoogleMark />
      <p className="min-w-0 flex-1 text-[14px]">
        {status.email ? <>Signs in with <span className="font-medium">{status.email}</span></> : 'Connect Google to sign in without a password.'}
        {error && <span role="alert" className="mt-1 block text-[13px] text-danger">{error}</span>}
      </p>
      <a href={start({ link: 'true' })} className="btn btn-line btn-sm">{status.email ? 'Change' : 'Connect Google'}</a>
    </section>
  );
}
