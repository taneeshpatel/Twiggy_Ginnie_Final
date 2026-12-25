import { afterEach, describe, expect, it, vi } from 'vitest';
import { ErrorCode } from '@twiggy/contracts';
import { twiggy } from '.';
import { useSession } from '../store/session';

const answer = (status: number, body: string) => vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status })));
const profile = { user_id: 'u1', onboarded: true } as never;

afterEach(() => {
  vi.unstubAllGlobals();
  useSession.setState({ profile: null, status: 'loading', expired: false });
});

describe('a server that does not answer', () => {
  it('is told apart from a refusal, so the page never waits forever', async () => {
    answer(500, 'Internal Server Error'); // what the proxy says when nothing listens on the server's port
    await expect(twiggy().viewCart()).rejects.toMatchObject({ code: ErrorCode.UNAVAILABLE });
    await useSession.getState().init();
    expect(useSession.getState().status).toBe('offline');
  });
  it('covers a browser that is offline', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    await expect(twiggy().viewCart()).rejects.toMatchObject({ code: ErrorCode.UNAVAILABLE });
  });
  it('keeps the page of someone already using the site', async () => {
    useSession.setState({ profile, status: 'ready' });
    answer(500, '');
    await useSession.getState().init();
    expect(useSession.getState()).toMatchObject({ profile, status: 'ready' });
  });
});

describe('a session that ends', () => {
  it('signs the page out and remembers why', async () => {
    useSession.setState({ profile, status: 'ready' });
    answer(401, JSON.stringify({ error: 'UNAUTHENTICATED', message: 'Please sign in.' }));
    await expect(twiggy().viewCart()).rejects.toMatchObject({ message: 'Please sign in.' });
    expect(useSession.getState()).toMatchObject({ profile: null, expired: true });
  });
  it('is not confused with a wrong password or a refused action', async () => {
    useSession.setState({ profile, status: 'ready' });
    for (const error of ['BAD_CREDENTIALS', 'FORBIDDEN']) {
      answer(403, JSON.stringify({ error, message: 'No.' }));
      await expect(twiggy().clearCart()).rejects.toMatchObject({ code: error });
    }
    expect(useSession.getState().profile).toBe(profile);
  });
});
