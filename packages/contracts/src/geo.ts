import type { City } from './schemas';

/**
 * Default delivery point per city, used when a profile has no pinned address
 * (for example the fresh users created by POST /api/eval/token).
 * Each is the centroid of that city's restaurants in dataset v1.
 */
export const CITY_CENTRES: Record<City, { lat: number; lng: number; area: string }> = {
  Bengaluru: { lat: 12.968, lng: 77.5871, area: 'Shivajinagar' },
  Mumbai: { lat: 19.059, lng: 72.8782, area: 'Bandra East' },
  Delhi: { lat: 28.6225, lng: 77.2146, area: 'Connaught Place' },
  Hyderabad: { lat: 17.3892, lng: 78.4804, area: 'Abids' },
  Chennai: { lat: 13.0689, lng: 80.2747, area: 'Egmore' },
  Pune: { lat: 18.5116, lng: 73.8745, area: 'Camp' },
};
