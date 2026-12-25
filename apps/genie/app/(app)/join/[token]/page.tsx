'use client';
import Link from 'next/link';
import { use, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { twiggy } from '@/lib/client';

/** Invite links land here. The app layout has already made sure the visitor is signed in. */
export default function JoinGroupPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    twiggy().joinGroup(token)
      .then((g) => live && router.replace(`/group/${g.group_id}`))
      .catch((e) => live && setError(e instanceof Error ? e.message : 'This invite didn’t work.'));
    return () => { live = false; };
  }, [token, router]);

  return (
    <div className="page">
      {error ? (
        <>
          <h1 className="display pt-4 text-[26px]">That invite didn’t work</h1>
          <p className="mt-2 text-ink-2">{error}</p>
          <Link href="/" className="btn btn-line mt-5">See restaurants</Link>
        </>
      ) : (
        <p className="text-ink-3" role="status">Joining the group order…</p>
      )}
    </div>
  );
}
