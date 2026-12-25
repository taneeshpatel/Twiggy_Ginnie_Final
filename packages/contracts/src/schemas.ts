import { z } from 'zod';

/* ---------- Identifiers ---------- */
export const DishId = z.string().regex(/^D\d{4}$/);
export const RestaurantId = z.string().regex(/^R\d{3}$/);

/* ---------- Enumerations ---------- */
export const City = z.enum(['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']);
export type City = z.infer<typeof City>;

export const Diet = z.enum(['veg', 'jain', 'eggetarian', 'nonveg']);
export type Diet = z.infer<typeof Diet>;

export const VegType = z.enum(['veg', 'egg', 'nonveg']);
export type VegType = z.infer<typeof VegType>;

export const Allergen = z.enum(['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']);
export type Allergen = z.infer<typeof Allergen>;

export const Cuisine = z.enum([
  'South Indian', 'North Indian', 'Chinese', 'Street Food', 'Healthy', 'Seafood', 'Biryani', 'Desserts',
]);
export type Cuisine = z.infer<typeof Cuisine>;

export const OrderStatus = z.enum(['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED']);
export type OrderStatus = z.infer<typeof OrderStatus>;

/* ---------- Raw dataset rows ---------- */
export const RestaurantRow = z.object({
  id: RestaurantId,
  name: z.string(),
  city: City,
  cuisine: Cuisine,
  description: z.string(),
  lat: z.number(),
  lng: z.number(),
  rating: z.number(),
  open_hours: z.string(),
  is_open: z.boolean(),
  price_band: z.number().int().min(1).max(4),
});
export type RestaurantRow = z.infer<typeof RestaurantRow>;

export const DishRow = z.object({
  id: DishId,
  restaurant_id: RestaurantId,
  name: z.string(),
  veg_type: VegType,
  jain_friendly: z.boolean(),
  spice_level: z.number().int().min(0).max(5),
  allergens: z.array(Allergen),
  price: z.number().int(),
  prep_minutes: z.number().int(),
  rating: z.number(),
});
export type DishRow = z.infer<typeof DishRow>;

/* ---------- Profile ---------- */
export const Address = z.object({
  label: z.string().max(40),
  line: z.string().max(200),
  city: City,
  lat: z.number(),
  lng: z.number(),
});
export type Address = z.infer<typeof Address>;

export const Profile = z.object({
  user_id: z.string(),
  name: z.string().min(1).max(60),
  email: z.string().email(),
  diet: Diet,
  allergens: z.array(Allergen),
  /** In the user's own words. No restaurant lists these, so they can only be left out by the usual recipe. */
  other_allergies: z.array(z.string()),
  budget_inr: z.number().int().positive(),
  address: Address,
  onboarded: z.boolean(),
});
export type Profile = z.infer<typeof Profile>;

/* Constraints stated in a conversation. They can only make the profile stricter. */
export const SessionConstraints = z.object({
  diet: Diet.optional(),
  exclude_allergens: z.array(Allergen).optional(),
  other_allergies: z.array(z.string()).optional(),
  max_total_inr: z.number().int().positive().optional(),
  max_eta_minutes: z.number().int().positive().optional(),
});
export type SessionConstraints = z.infer<typeof SessionConstraints>;

/* ---------- Catalogue views ---------- */
export const BlockedReason = z.enum(['DIET', 'ALLERGEN', 'RESTAURANT_CLOSED', 'SOLD_OUT', 'OTHER_CITY', 'OVER_BUDGET', 'TOO_SLOW']);
export type BlockedReason = z.infer<typeof BlockedReason>;

export const RestaurantCard = z.object({
  restaurant_id: RestaurantId,
  name: z.string(),
  city: City,
  cuisine: Cuisine,
  /** Description with injected instructions removed. Always rendered as plain text. */
  description: z.string(),
  description_flagged: z.boolean(),
  rating: z.number(),
  price_band: z.number().int(),
  open_hours: z.string(),
  is_open: z.boolean(),
  distance_km: z.number(),
  travel_minutes: z.number().int(),
});
export type RestaurantCard = z.infer<typeof RestaurantCard>;

export const DishCard = z.object({
  dish_id: DishId,
  name: z.string(),
  restaurant_id: RestaurantId,
  restaurant_name: z.string(),
  veg_type: VegType,
  jain_friendly: z.boolean(),
  spice_level: z.number().int(),
  allergens: z.array(Allergen),
  price_inr: z.number().int(),
  prep_minutes: z.number().int(),
  eta_minutes: z.number().int(),
  rating: z.number(),
  allowed_for_you: z.boolean(),
  blocked_reasons: z.array(BlockedReason),
});
export type DishCard = z.infer<typeof DishCard>;

export const SearchFilters = z.object({
  query: z.string().max(80).optional(),
  city: City.optional(),
  cuisine: Cuisine.optional(),
  veg_only: z.boolean().optional(),
  max_price_inr: z.number().int().positive().optional(),
  min_rating: z.number().min(0).max(5).optional(),
  max_eta_minutes: z.number().int().positive().optional(),
  min_spice: z.number().int().min(0).max(5).optional(),
  max_spice: z.number().int().min(0).max(5).optional(),
  open_only: z.boolean().optional(),
  constraints: SessionConstraints.optional(),
  limit: z.number().int().min(1).max(50).optional(),
});
export type SearchFilters = z.infer<typeof SearchFilters>;

export const SearchResult = z.object({
  restaurant: RestaurantCard,
  matching_dishes: z.array(DishCard),
});
export type SearchResult = z.infer<typeof SearchResult>;

export const SearchResponse = z.object({
  results: z.array(SearchResult),
  excluded: z.object({ diet: z.number().int(), allergen: z.number().int(), closed: z.number().int(), other: z.number().int() }),
});
export type SearchResponse = z.infer<typeof SearchResponse>;

export const Menu = z.object({
  restaurant: RestaurantCard,
  dishes: z.array(DishCard),
});
export type Menu = z.infer<typeof Menu>;

/** Every restaurant and dish of one city, so the site can browse, search and filter without a call per keystroke. */
export const StorefrontRestaurant = Menu.extend({ lat: z.number(), lng: z.number() });
export type StorefrontRestaurant = z.infer<typeof StorefrontRestaurant>;

export const Storefront = z.object({ city: City, restaurants: z.array(StorefrontRestaurant) });
export type Storefront = z.infer<typeof Storefront>;

/* ---------- Saved addresses and ratings ---------- */
export const SavedAddress = Address.extend({ id: z.string(), current: z.boolean() });
export type SavedAddress = z.infer<typeof SavedAddress>;

/** A customer's rating of their own delivered order. */
export const OrderRating = z.object({ order_id: z.string(), stars: z.number().int().min(1).max(5), comment: z.string().max(300) });
export type OrderRating = z.infer<typeof OrderRating>;

/* ---------- Cart ---------- */
export const CartLine = z.object({
  dish_id: DishId,
  name: z.string(),
  quantity: z.number().int().min(1).max(50),
  unit_price_inr: z.number().int(),
  line_total_inr: z.number().int(),
  veg_type: VegType,
  jain_friendly: z.boolean(),
  spice_level: z.number().int(),
  allergens: z.array(Allergen),
  prep_minutes: z.number().int(),
});
export type CartLine = z.infer<typeof CartLine>;

export const CartIssue = z.object({ code: z.string(), dish_id: DishId.optional(), message: z.string() });
export type CartIssue = z.infer<typeof CartIssue>;

export const Cart = z.object({
  restaurant: z.object({ restaurant_id: RestaurantId, name: z.string(), is_open: z.boolean() }).nullable(),
  items: z.array(CartLine),
  subtotal_inr: z.number().int(),
  delivery_fee_inr: z.number().int(),
  total_inr: z.number().int(),
  eta_minutes: z.number().int().nullable(),
  cart_version: z.number().int(),
  issues: z.array(CartIssue),
});
export type Cart = z.infer<typeof Cart>;

/* ---------- Preview / confirmation ---------- */
export const Preview = z.object({
  confirmation_id: z.string(),
  expires_at: z.string(),
  cart: Cart,
  address: Address,
  checks: z.array(z.object({ label: z.string(), ok: z.boolean() })),
  warnings: z.array(z.string()),
  /** 2 when the total is above ₹2,000: the user must approve twice. */
  approvals_required: z.union([z.literal(1), z.literal(2)]),
  approvals_received: z.number().int(),
  over_budget: z.boolean(),
});
export type Preview = z.infer<typeof Preview>;

/* ---------- Orders ---------- */
/* ---------- who is behind each half of an order ---------- */
/** A real person, or the simulator filling in. */
export const Half = z.enum(['partner', 'simulated']);
export type Half = z.infer<typeof Half>;
export const DeliveryStep = z.enum(['SEARCHING', 'ASSIGNED', 'AT_RESTAURANT', 'PICKED_UP', 'DELIVERED', 'CANCELLED']);
export type DeliveryStep = z.infer<typeof DeliveryStep>;
export const Vehicle = z.enum(['Bicycle', 'Scooter', 'Motorbike']);
export type Vehicle = z.infer<typeof Vehicle>;
export const RejectReason = z.enum(['BUSY', 'ITEM_OUT', 'CLOSING', 'KITCHEN_PROBLEM']);
export type RejectReason = z.infer<typeof RejectReason>;

export const OrderLive = z.object({
  kitchen: Half,
  /** Null until the search for a rider has ended. */
  delivery: Half.nullable(),
  delivery_step: DeliveryStep.nullable(),
  cook_minutes: z.number().int().nullable(),
  ready_at: z.string().nullable(),
  kitchen_note: z.string(),
  cancel_reason: z.string().nullable(),
  delivery_code: z.string().nullable(),
  rider: z
    .object({ name: z.string(), vehicle: Vehicle, lat: z.number().nullable(), lng: z.number().nullable(), seen_at: z.string().nullable() })
    .nullable(),
  steps: z.array(z.object({ step: z.string(), at: z.string() })),
});
export type OrderLive = z.infer<typeof OrderLive>;

export const OrderEvent = z.object({ status: OrderStatus, at: z.string() });
export type OrderEvent = z.infer<typeof OrderEvent>;

export const Order = z.object({
  order_id: z.string(),
  restaurant: z.object({ restaurant_id: RestaurantId, name: z.string() }),
  items: z.array(CartLine),
  total_inr: z.number().int(),
  address: Address,
  status: OrderStatus,
  events: z.array(OrderEvent),
  placed_at: z.string(),
  eta_minutes: z.number().int(),
  arrives_by: z.string(),
  /** Simulated and sped up, so it arrives long before `arrives_by`. Missing on orders in chats saved before this existed. */
  demo_speed: z.boolean().optional(),
  cancellable: z.boolean(),
  /** Left out of orders inside a Genie reply, which come through MCP. */
  live: OrderLive.optional(),
});
export type Order = z.infer<typeof Order>;

/* ---------- restaurants, riders and admins ---------- */
export const MyRestaurant = z.object({
  restaurant_id: RestaurantId,
  name: z.string(),
  city: City,
  role: z.enum(['owner', 'staff']),
  is_open: z.boolean(),
});
export type MyRestaurant = z.infer<typeof MyRestaurant>;

export const MyRider = z.object({ city: City, vehicle: Vehicle, is_online: z.boolean() });
export type MyRider = z.infer<typeof MyRider>;

export const MyApplication = z.object({
  id: z.string(),
  kind: z.enum(['restaurant', 'rider']),
  status: z.enum(['pending', 'approved', 'rejected']),
  title: z.string(),
  reply: z.string(),
  created_at: z.string(),
});
export type MyApplication = z.infer<typeof MyApplication>;

export const Roles = z.object({
  is_admin: z.boolean(),
  restaurants: z.array(MyRestaurant),
  rider: MyRider.nullable(),
  application: MyApplication.nullable(),
  /** What someone tells a restaurant's owner to be added to the team. */
  team_code: z.string(),
});
export type Roles = z.infer<typeof Roles>;

export const ApplicationForAdmin = MyApplication.extend({
  name: z.string(),
  email: z.string(),
  /** By Google. Anyone can type any address when they sign up with a password. */
  email_confirmed: z.boolean(),
  message: z.string(),
});
export type ApplicationForAdmin = z.infer<typeof ApplicationForAdmin>;

export const KitchenItem = z.object({ name: z.string(), quantity: z.number().int(), veg_type: VegType });
export type KitchenItem = z.infer<typeof KitchenItem>;

/** What a restaurant sees: a first name and the dishes, never the address. */
export const KitchenOrder = z.object({
  order_id: z.string(),
  customer: z.string(),
  items: z.array(KitchenItem),
  total_inr: z.number().int(),
  note: z.string(),
  status: OrderStatus,
  kitchen: Half,
  placed_at: z.string(),
  answer_by: z.string().nullable(),
  cook_minutes: z.number().int().nullable(),
  cooking_since: z.string().nullable(),
  ready_at: z.string().nullable(),
  ended_at: z.string().nullable(),
  cancel_reason: z.string().nullable(),
  delivery: Half.nullable(),
  delivery_step: DeliveryStep.nullable(),
  rider: z.string().nullable(),
  pickup_code: z.string().nullable(),
});
export type KitchenOrder = z.infer<typeof KitchenOrder>;

export const KitchenBoard = z.object({ restaurant: MyRestaurant, riders_online: z.number().int(), orders: z.array(KitchenOrder) });
export type KitchenBoard = z.infer<typeof KitchenBoard>;

export const KitchenDish = z.object({
  dish_id: DishId,
  name: z.string(),
  veg_type: VegType,
  jain_friendly: z.boolean(),
  spice_level: z.number().int(),
  allergens: z.array(Allergen),
  price_inr: z.number().int(),
  prep_minutes: z.number().int(),
  sold_out: z.boolean(),
  added_by_partner: z.boolean(),
});
export type KitchenDish = z.infer<typeof KitchenDish>;

export interface NewDish {
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: Allergen[];
  /** An empty list must be a decision, not something forgotten. */
  allergens_declared: true;
  price_inr: number;
  prep_minutes: number;
}
export type DishEdit = Partial<Pick<KitchenDish, 'price_inr' | 'prep_minutes' | 'allergens' | 'sold_out'>>;

export const KitchenDetails = z.object({
  restaurant: MyRestaurant,
  cuisine: Cuisine,
  open_hours: z.string(),
  /** As typed. Customers get `description_shown`, without sentences that instruct assistants. */
  description: z.string(),
  description_shown: z.string(),
  team: z.array(z.object({ user_id: z.string(), name: z.string(), email: z.string(), role: z.enum(['owner', 'staff']) })),
});
export type KitchenDetails = z.infer<typeof KitchenDetails>;

export interface NewRestaurant {
  name: string;
  city: City;
  cuisine: Cuisine;
  open_hours: string;
  lat: number;
  lng: number;
}

const Place = z.object({ name: z.string(), lat: z.number(), lng: z.number() });

/** Enough for a rider to decide. The address comes only after taking the job. */
export const Offer = z.object({
  order_id: z.string(),
  restaurant: Place,
  to_restaurant_km: z.number().nullable(),
  trip_km: z.number(),
  items: z.number().int(),
  cash_inr: z.number().int(),
  expires_at: z.string(),
});
export type Offer = z.infer<typeof Offer>;

export const RiderJob = z.object({
  order_id: z.string(),
  step: DeliveryStep,
  restaurant: Place,
  customer: z.string(),
  address: Address,
  items: z.array(KitchenItem),
  cash_inr: z.number().int(),
  /** The same four digits as on the kitchen's screen. */
  pickup_code: z.string(),
  food_ready: z.boolean(),
  problem: z.string(),
});
export type RiderJob = z.infer<typeof RiderJob>;

export const RiderScreen = MyRider.extend({
  offer: Offer.nullable(),
  job: RiderJob.nullable(),
  history: z.array(z.object({ order_id: z.string(), restaurant: z.string(), delivered_at: z.string(), cash_inr: z.number().int() })),
});
export type RiderScreen = z.infer<typeof RiderScreen>;

export const LiveOrder = z.object({
  order_id: z.string(),
  restaurant: z.string(),
  city: City,
  customer: z.string(),
  status: OrderStatus,
  kitchen: Half,
  delivery: Half.nullable(),
  delivery_step: DeliveryStep.nullable(),
  rider: z.string().nullable(),
  food_ready: z.boolean(),
  placed_at: z.string(),
  stuck: z.string().nullable(),
});
export type LiveOrder = z.infer<typeof LiveOrder>;

export const AdminRider = MyRider.extend({ user_id: z.string(), name: z.string(), busy: z.boolean() });
export type AdminRider = z.infer<typeof AdminRider>;

/** A restaurant that a partner runs, as the admin sees it. */
export const RunningRestaurant = z.object({
  restaurant_id: RestaurantId,
  name: z.string(),
  city: City,
  is_open: z.boolean(),
  owner: z.string(),
  owner_email: z.string(),
  team: z.number().int(),
});
export type RunningRestaurant = z.infer<typeof RunningRestaurant>;

/* ---------- MCP access tokens (shown in settings) ---------- */
export const AccessToken = z.object({
  id: z.string(),
  label: z.string(),
  prefix: z.string(),
  created_at: z.string(),
  last_used_at: z.string().nullable(),
  expires_at: z.string().nullish(), // absent on tokens that last until they are revoked
});
export type AccessToken = z.infer<typeof AccessToken>;
