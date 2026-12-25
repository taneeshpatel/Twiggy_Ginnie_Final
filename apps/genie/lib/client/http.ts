import {
  API_VERSION, type AccessToken, type Address, type AdminRider, type ApplicationForAdmin, type Cart, type ChatSummary, type City, type DishCard, type DishEdit, ErrorCode, type KitchenBoard,
  type KitchenDetails, type KitchenDish, type KitchenOrder, type LiveOrder, type Menu, type MyApplication, type MyRestaurant, type NewDish, type NewRestaurant,
  type Order, type OrderRating, type Preview, type Profile, type RejectReason, type RiderScreen, type Roles, type RunningRestaurant, type SavedAddress, type SavedChat, type SessionConstraints,
  type Storefront, TwiggyError, type Vehicle,
} from '@twiggy/contracts';
import type { GoogleStatus, GroupView, Security, SignupInput, Taste, Usual, Weather } from './types';

/** Base path proxied to the server by next.config.ts, so the session cookie is same-origin. */
const BASE = '/core';

type Listener = () => void;
let signedOut: Listener = () => {};
/** Called when the server no longer accepts this browser's session. */
export const onSignedOut = (listener: Listener) => void (signedOut = listener);

// A request that never ends would leave a page loading for ever.
const GIVE_UP_MS = 20_000;
const NO_ANSWER = 'Twiggy’s server isn’t answering. Please try again in a moment.';

/** Turns an answer that isn't a success into the error the UI shows. */
export async function errorFrom(res: Response): Promise<TwiggyError> {
  const data = await res.json().catch(() => null);
  // The server always explains itself in JSON. Anything else comes from the proxy, which couldn't reach it.
  if (!data?.error) return new TwiggyError(ErrorCode.UNAVAILABLE, NO_ANSWER);
  if (data.message === 'No such endpoint.') return new TwiggyError(ErrorCode.UNAVAILABLE, 'Twiggy’s server is older than this page. Stop it, start it again, and reload.');
  return new TwiggyError(data.error as ErrorCode, data.message, data.hint);
}

/** A request to the server. Throws a TwiggyError for every failure. */
export async function request(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      signal,
      credentials: 'same-origin',
      // A heart tapped just before leaving the page is still saved.
      keepalive: path.startsWith('/api/favourite'),
      headers: body !== undefined ? { 'content-type': body instanceof Blob ? body.type : 'application/json' } : undefined,
      body: body instanceof Blob ? body : body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (signal?.aborted && signal.reason?.name !== 'TimeoutError') throw e;
    throw new TwiggyError(ErrorCode.UNAVAILABLE, NO_ANSWER);
  }
  if (res.ok) return res;
  const error = await errorFrom(res);
  if (error.code === ErrorCode.UNAUTHENTICATED) signedOut();
  throw error;
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await request(method, path, body, AbortSignal.timeout(GIVE_UP_MS));
  try {
    return (await res.json()) as T;
  } catch {
    throw new TwiggyError(ErrorCode.UNAVAILABLE, NO_ANSWER);
  }
}

/** Talks to the FastAPI server (apps/api). */
export class HttpTwiggyClient {
  async me() {
    try {
      return await call<Profile>('GET', '/api/me');
    } catch (e) {
      if (e instanceof TwiggyError && e.code === ErrorCode.UNAUTHENTICATED) return null;
      throw e;
    }
  }
  /** False when the server runs other code than this website, usually because it wasn't restarted after an update. */
  matches = async () => (await call<{ api?: number }>('GET', '/healthz')).api === API_VERSION;
  signup = (i: SignupInput) => call<Profile>('POST', '/api/auth/signup', i);
  login = (email: string, password: string) => call<Profile>('POST', '/api/auth/login', { email, password });
  logout = async () => void (await call('POST', '/api/auth/logout'));
  googleStatus = () => call<GoogleStatus>('GET', '/api/auth/google');
  createGroup = () => call<{ group_id: string; invite_token: string; expires_at: string }>('POST', '/api/groups', {});
  joinGroup = (invite_token: string) => call<GroupView>('POST', '/api/groups/join', { invite_token });
  getGroup = (id: string) => call<GroupView>('GET', `/api/groups/${encodeURIComponent(id)}`);
  getGroupMenu = (id: string) => call<{ dishes: DishCard[] }>('GET', `/api/groups/${encodeURIComponent(id)}/menu`);
  setGroupLine = (id: string, dishId: string, quantity: number) => call<GroupView>('PUT', `/api/groups/${encodeURIComponent(id)}/lines/${encodeURIComponent(dishId)}`, { quantity });
  leaveGroup = async (id: string) => void (await request('DELETE', `/api/groups/${encodeURIComponent(id)}/members/me`));
  stopGroup = async (id: string) => void (await request('DELETE', `/api/groups/${encodeURIComponent(id)}`));
  removeFromGroup = (id: string, member: string) => call<GroupView>('DELETE', `/api/groups/${encodeURIComponent(id)}/members/${member}`);
  security = () => call<Security>('GET', '/api/me/security');
  changePassword = async (current: string, next: string) => void (await call('PUT', '/api/me/password', { current, new: next }));
  signOutOthers = async () => void (await call('POST', '/api/me/sign-out-others'));
  deleteAccount = async (password: string) => void (await call('DELETE', '/api/me', { password }));
  updateProfile = (patch: Partial<Omit<Profile, 'user_id' | 'email'>>) => call<Profile>('PATCH', '/api/me', patch);

  storefront = (city?: City) => call<Storefront>('GET', `/api/storefront${city ? `?city=${city}` : ''}`);
  addresses = () => call<SavedAddress[]>('GET', '/api/addresses');
  addAddress = (a: Address) => call<SavedAddress[]>('POST', '/api/addresses', a);
  useAddress = (id: string) => call<SavedAddress[]>('POST', `/api/addresses/${encodeURIComponent(id)}/use`);
  removeAddress = (id: string) => call<SavedAddress[]>('DELETE', `/api/addresses/${encodeURIComponent(id)}`);
  favourites = () => call<string[]>('GET', '/api/favourites');
  setFavourite = (id: string, on: boolean) => call<string[]>(on ? 'PUT' : 'DELETE', `/api/favourites/${encodeURIComponent(id)}`);
  favouriteDishes = () => call<string[]>('GET', '/api/favourite-dishes');
  setFavouriteDish = (id: string, on: boolean) => call<string[]>(on ? 'PUT' : 'DELETE', `/api/favourite-dishes/${encodeURIComponent(id)}`);
  ratings = () => call<OrderRating[]>('GET', '/api/ratings');
  rateOrder = (id: string, stars: number, comment: string) => call<OrderRating>('PUT', `/api/orders/${encodeURIComponent(id)}/rating`, { stars, comment });

  getMenu = (id: string, constraints?: SessionConstraints) =>
    call<Menu>('GET', `/api/restaurants/${encodeURIComponent(id)}/menu${constraints ? `?constraints=${encodeURIComponent(JSON.stringify(constraints))}` : ''}`);

  viewCart = () => call<Cart>('GET', '/api/cart');
  addToCart = (dishId: string, quantity: number, opts?: { constraints?: SessionConstraints; replaceRestaurant?: boolean }) =>
    call<Cart>('POST', '/api/cart/items', { dish_id: dishId, quantity, constraints: opts?.constraints, replace_restaurant: opts?.replaceRestaurant });
  updateCartItem = (dishId: string, quantity: number, constraints?: SessionConstraints) =>
    call<Cart>('PATCH', `/api/cart/items/${dishId}`, { quantity, constraints });
  replaceCartItem = (oldId: string, newId: string, constraints?: SessionConstraints) =>
    call<Cart>('POST', '/api/cart/replace', { old_dish_id: oldId, new_dish_id: newId, constraints });
  removeCartItem = (dishId: string) => call<Cart>('DELETE', `/api/cart/items/${dishId}`);
  clearCart = () => call<Cart>('DELETE', '/api/cart');

  previewOrder = (constraints?: SessionConstraints) => call<Preview>('POST', '/api/checkout/preview', { constraints });
  placeOrder = (confirmationId: string, acknowledgeTotal?: number, kitchenNote?: string) =>
    call<Order>('POST', '/api/checkout/place', { confirmation_id: confirmationId, acknowledge_total_inr: acknowledgeTotal, kitchen_note: kitchenNote });
  trackOrder = (id: string) => call<Order>('GET', `/api/orders/${encodeURIComponent(id)}`);
  cancelOrder = (id: string) => call<Order>('POST', `/api/orders/${encodeURIComponent(id)}/cancel`);
  listOrders = () => call<Order[]>('GET', '/api/orders');

  /** Whether the server can turn speech into text. */
  voiceReady = async () => (await call<{ ready: boolean }>('GET', '/api/voice')).ready;
  hear = async (wav: Blob) => ((await (await request('POST', '/api/voice', wav, AbortSignal.timeout(55_000))).json()) as { text: string }).text;

  chats = () => call<ChatSummary[]>('GET', '/api/conversations');
  chat = (id: string) => call<SavedChat>('GET', `/api/conversations/${encodeURIComponent(id)}`);
  deleteChat = (id: string) => call<ChatSummary[]>('DELETE', `/api/conversations/${encodeURIComponent(id)}`);
  deleteChats = () => call<ChatSummary[]>('DELETE', '/api/conversations');

  weather = () => call<Weather>('GET', '/api/weather');
  usuals = () => call<Usual[]>('GET', '/api/memory/usuals');
  forgetUsuals = async () => void (await call('DELETE', '/api/memory/usuals'));

  tastes = () => call<Taste[]>('GET', '/api/memory/tastes');
  /** One taste, or all of them. */
  forgetTastes = (t?: Taste) =>
    call<Taste[]>('DELETE', `/api/memory/tastes${t ? `?kind=${t.kind}&value=${encodeURIComponent(t.value)}` : ''}`);

  roles = () => call<Roles>('GET', '/api/roles');
  claimRestaurant = (restaurant_id: string, message: string) => call<MyApplication>('POST', '/api/applications/restaurant', { restaurant_id, message });
  addRestaurant = (r: NewRestaurant, message: string) => call<MyApplication>('POST', '/api/applications/new-restaurant', { ...r, message });

  board = (id: string) => call<KitchenBoard>('GET', `/api/kitchen/${id}`);
  setOpen = (id: string, on: boolean) => call<MyRestaurant>('PUT', `/api/kitchen/${id}/open`, { on });
  pastOrders = (id: string) => call<KitchenOrder[]>('GET', `/api/kitchen/${id}/past`);
  acceptOrder = async (orderId: string, cook_minutes: number) => void (await call('POST', `/api/kitchen/orders/${orderId}/accept`, { cook_minutes }));
  startCooking = async (orderId: string) => void (await call('POST', `/api/kitchen/orders/${orderId}/start`));
  foodReady = async (orderId: string) => void (await call('POST', `/api/kitchen/orders/${orderId}/ready`));
  rejectOrder = async (orderId: string, reason: RejectReason) => void (await call('POST', `/api/kitchen/orders/${orderId}/reject`, { reason }));
  kitchenMenu = (id: string) => call<KitchenDish[]>('GET', `/api/kitchen/${id}/menu`);
  addDish = (id: string, dish: NewDish) => call<KitchenDish[]>('POST', `/api/kitchen/${id}/menu`, dish);
  editDish = (id: string, dishId: string, edit: DishEdit) => call<KitchenDish[]>('PATCH', `/api/kitchen/${id}/menu/${dishId}`, edit);
  removeDish = (id: string, dishId: string) => call<KitchenDish[]>('DELETE', `/api/kitchen/${id}/menu/${dishId}`);
  kitchenDetails = (id: string) => call<KitchenDetails>('GET', `/api/kitchen/${id}/details`);
  editDetails = (id: string, edit: { open_hours?: string; description?: string }) => call<KitchenDetails>('PATCH', `/api/kitchen/${id}/details`, edit);
  addStaff = (id: string, email: string, code: string) => call<KitchenDetails>('POST', `/api/kitchen/${id}/team`, { email, code });
  removeStaff = (id: string, userId: string) => call<KitchenDetails>('DELETE', `/api/kitchen/${id}/team/${userId}`);

  applyToDeliver = (city: City, vehicle: Vehicle, message: string) => call<MyApplication>('POST', '/api/applications/rider', { city, vehicle, message });
  rider = () => call<RiderScreen>('GET', '/api/rider');
  setOnline = (on: boolean) => call<RiderScreen>('PUT', '/api/rider/online', { on });
  riderIsHere = async (at?: { lat: number; lng: number }) => void (await call('POST', '/api/rider/ping', at ?? {}));
  riderStep = (orderId: string, step: 'take' | 'skip' | 'arrive' | 'pick-up' | 'drop') => call<RiderScreen>('POST', `/api/rider/orders/${orderId}/${step}`);
  handOver = (orderId: string, code: string, cash_inr: number) => call<RiderScreen>('POST', `/api/rider/orders/${orderId}/hand-over`, { code, cash_inr });
  reportProblem = (orderId: string, problem: string) => call<RiderScreen>('POST', `/api/rider/orders/${orderId}/problem`, { problem });

  applications = () => call<ApplicationForAdmin[]>('GET', '/api/admin/applications');
  decide = (id: string, approve: boolean, reply: string) => call<ApplicationForAdmin[]>('POST', `/api/admin/applications/${id}`, { approve, reply });

  liveOrders = () => call<LiveOrder[]>('GET', '/api/admin/orders');
  allRiders = () => call<AdminRider[]>('GET', '/api/admin/riders');
  removeRider = (userId: string) => call<AdminRider[]>('DELETE', `/api/admin/riders/${userId}`);
  runningRestaurants = () => call<RunningRestaurant[]>('GET', '/api/admin/restaurants');
  closeRestaurant = (id: string) => call<RunningRestaurant[]>('DELETE', `/api/admin/restaurants/${id}`);
  adminStep = async (orderId: string, step: 'cancel' | 'ready' | 'finish') => void (await call('POST', `/api/admin/orders/${orderId}/${step}`));
  /** Null hands the delivery to the simulator. */
  reassign = async (orderId: string, rider_id: string | null) => void (await call('POST', `/api/admin/orders/${orderId}/rider`, { rider_id }));

  listTokens = () => call<AccessToken[]>('GET', '/api/tokens');
  createToken = (label: string) => call<{ token: string; meta: AccessToken }>('POST', '/api/tokens', { label });
  revokeToken = async (id: string) => void (await call('DELETE', `/api/tokens/${id}`));
}
