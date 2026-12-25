import type { Allergen, Diet, OrderStatus } from './schemas';

const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });

export function formatINR(n: number): string {
  return `₹${inr.format(n)}`;
}

export const ALLERGEN_LABEL: Record<Allergen, string> = {
  peanut: 'Peanut',
  tree_nut: 'Tree nut',
  dairy: 'Dairy',
  gluten: 'Gluten',
  soy: 'Soy',
  egg: 'Egg',
  shellfish: 'Shellfish',
};

export const DIET_LABEL: Record<Diet, string> = {
  veg: 'Vegetarian',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Non-veg',
};

export const STATUS_LABEL: Record<OrderStatus, string> = {
  PLACED: 'Placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
};
