/** Remembers what someone was doing, through sign-in, Google and first-time setup. */
const PENDING = 'twiggy.pendingDish';
const NEXT = 'twiggy.next';

export interface PendingDish { dish_id: string; name: string; quantity: number }

/** Only a page of this site: never another host. */
export const safePath = (path: string | null | undefined) => (path && /^\/(?![/\\])/.test(path) ? path : '/');

export function rememberPage(path: string) {
  sessionStorage.setItem(NEXT, path);
}

export function rememberDish(dish: PendingDish) {
  sessionStorage.setItem(PENDING, JSON.stringify(dish));
}

function take(key: string): string | null {
  const value = sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  return value;
}

export const takePage = () => safePath(take(NEXT));

export function takeDish(): PendingDish | null {
  try {
    return JSON.parse(take(PENDING) ?? 'null') as PendingDish | null;
  } catch {
    return null;
  }
}
