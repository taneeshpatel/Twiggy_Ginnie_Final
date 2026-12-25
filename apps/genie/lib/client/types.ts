export interface SignupInput {
  name: string;
  email: string;
  password: string;
}

export interface Usual {
  dish_id: string;
  name: string;
  restaurant_id: string;
  restaurant_name: string;
  times: number;
  last_ordered_at: string;
  allowed_for_you: boolean;
}

/** Something the user told Genie about what they like. `value` is a food, or mild, medium or hot. */
export interface Taste {
  kind: 'like' | 'dislike' | 'spice';
  value: string;
}

export interface GroupLine {
  dish_id: string;
  name: string;
  quantity: number;
  line_total_inr: number;
  added_by: string;
  /** Tells two people with the same first name apart. */
  member: string;
  mine: boolean;
}

/** A shared cart as one participant sees it. Other people's profiles are never included. */
export interface GroupView {
  group_id: string;
  is_host: boolean;
  host_name: string;
  expires_at: string;
  open: boolean;
  restaurant: { restaurant_id: string; name: string; is_open: boolean } | null;
  lines: GroupLine[];
  split: { member: string; name: string; total_inr: number; mine: boolean; is_host: boolean }[];
  total_inr: number;
  cart_version: number;
  members: number;
}

/** Whether Google sign-in is set up, and which Google account the signed-in user has linked. */
export interface GoogleStatus {
  enabled: boolean;
  /** Only while developing: the server's Google settings are still empty. */
  needs_setup: boolean;
  email: string | null;
}

/** How the signed-in user signs in. */
export interface Security {
  /** False for an account made with Google that never set one. */
  has_password: boolean;
  /** Signed in now, this browser included. */
  browsers: number;
}

/** In the user's city. `kind` is null on an ordinary day. */
export interface Weather {
  city: string;
  kind: 'rain' | 'hot' | 'cold' | null;
  degrees: number | null;
}
