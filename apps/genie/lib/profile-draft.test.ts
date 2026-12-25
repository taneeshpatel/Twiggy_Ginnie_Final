import { expect, it } from 'vitest';
import { type Food, mergeFood, otherAllergies } from './profile-draft';

const food = (x: Partial<Food>): Food => ({ diet: 'nonveg', allergens: [], other_allergies: [], budget_inr: 500, ...x });

it('keeps an allergy that Genie added while the form was open', () => {
  const merged = mergeFood(food({}), food({ budget_inr: 800 }), food({ allergens: ['peanut'], other_allergies: ['kiwi'], diet: 'veg' }));
  expect(merged).toEqual(food({ allergens: ['peanut'], other_allergies: ['kiwi'], diet: 'veg', budget_inr: 800 }));
});
it('saves what was added and what was taken off', () => {
  const merged = mergeFood(food({ allergens: ['egg', 'soy'] }), food({ allergens: ['soy', 'dairy'], diet: 'veg' }), food({ allergens: ['egg', 'soy', 'gluten'] }));
  expect(merged.allergens).toEqual(['soy', 'gluten', 'dairy']);
  expect(merged.diet).toBe('veg');
});
it('reads typed allergies, and refuses what isn’t a food', () => {
  expect(otherAllergies('Sesame, kiwi fruit and sesame')).toEqual(['sesame', 'kiwi fruit']);
  expect(otherAllergies('  ')).toEqual([]);
  expect(otherAllergies('eat 5 of <b>')).toBeNull();
});
