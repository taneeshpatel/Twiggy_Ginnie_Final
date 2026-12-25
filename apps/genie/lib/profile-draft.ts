import type { Allergen, Diet } from '@twiggy/contracts';

/** The part of a profile the diet form edits. */
export interface Food { diet: Diet; allergens: Allergen[]; other_allergies: string[]; budget_inr: number }

const mergeList = <T,>(before: T[], mine: T[], now: T[]): T[] => [
  ...now.filter((x) => mine.includes(x) || !before.includes(x)),
  ...mine.filter((x) => !before.includes(x) && !now.includes(x)),
];

/**
 * What someone changed in the form, on top of what the profile is by now. Genie or another tab may have added an
 * allergy while the form was open, and saving the form must not take it away again.
 */
export function mergeFood(before: Food, mine: Food, now: Food): Food {
  return {
    diet: mine.diet === before.diet ? now.diet : mine.diet,
    allergens: mergeList(before.allergens, mine.allergens, now.allergens),
    other_allergies: mergeList(before.other_allergies, mine.other_allergies, now.other_allergies),
    budget_inr: mine.budget_inr === before.budget_inr ? now.budget_inr : mine.budget_inr,
  };
}

/** "Sesame, kiwi fruit" typed in one go. Null when a word has signs or numbers, which the server refuses. */
export function otherAllergies(text: string): string[] | null {
  const words = [...new Set(text.toLowerCase().split(/[,;\n]| and /).map((w) => w.trim()).filter(Boolean))];
  return words.every((w) => w.length <= 30 && /^\p{L}+(?:[ '-]\p{L}+){0,2}$/u.test(w)) ? words : null;
}
