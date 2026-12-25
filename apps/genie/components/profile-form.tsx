'use client';
import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { ALLERGEN_LABEL, Allergen, CITY_CENTRES, City, type Diet, type Profile, formatINR } from '@twiggy/contracts';
import { FoodMark } from '@/components/ui/marks';
import { mergeFood, otherAllergies } from '@/lib/profile-draft';

const DIETS: { value: Diet; title: string; body: string; marks: ('veg' | 'egg' | 'nonveg')[] }[] = [
  { value: 'veg', title: 'Vegetarian', body: 'No meat, fish or egg.', marks: ['veg'] },
  { value: 'jain', title: 'Jain', body: 'Vegetarian, and only dishes marked Jain-friendly.', marks: ['veg'] },
  { value: 'eggetarian', title: 'Eggetarian', body: 'Vegetarian plus egg.', marks: ['veg', 'egg'] },
  { value: 'nonveg', title: 'Non-veg', body: 'Everything, minus your allergens.', marks: ['veg', 'egg', 'nonveg'] },
];

const MAX_OTHER = 20;
const BUDGETS = [300, 500, 800, 1200];

export type ProfileDraft = Pick<Profile, 'diet' | 'allergens' | 'other_allergies' | 'budget_inr' | 'address'>;

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <fieldset className="grid gap-3 border-t border-rule py-5 @2xl:grid-cols-[230px_1fr] @2xl:gap-8">
      <legend className="contents">
        <div>
          <div className="display text-[19px]">{title}</div>
          {hint && <p className="mt-1.5 text-[14px] leading-relaxed text-ink-3">{hint}</p>}
        </div>
      </legend>
      <div>{children}</div>
    </fieldset>
  );
}

export function ProfileForm({
  initial, submitLabel, onSubmit, busy, withAddress = true,
}: { initial: ProfileDraft; withAddress?: boolean; submitLabel: string; onSubmit: (d: ProfileDraft) => void | Promise<void>; busy?: boolean }) {
  const [d, setD] = useState<ProfileDraft>(initial);
  const [budgetText, setBudgetText] = useState(String(initial.budget_inr));
  const [other, setOther] = useState('');
  const [odd, setOdd] = useState(false);
  const budgetOk = Number.isInteger(Number(budgetText)) && Number(budgetText) >= 100 && Number(budgetText) <= 10000;

  // Genie or another tab may change the profile while this is open. What was edited here stays on top of it.
  const shown = useRef(initial);
  useEffect(() => {
    const before = shown.current;
    shown.current = initial;
    setD((x) => ({ ...x, ...mergeFood(before, { ...x, budget_inr: before.budget_inr }, initial) }));
    if (before.budget_inr !== initial.budget_inr) setBudgetText((t) => (t === String(before.budget_inr) ? String(initial.budget_inr) : t));
  }, [initial]);

  /** Puts what is typed on the list, and returns the list. Null when it can't be read. */
  const addOther = (): string[] | null => {
    const words = otherAllergies(other);
    const all = words && [...new Set([...d.other_allergies, ...words])];
    setOdd(!all || all.length > MAX_OTHER);
    if (!all || all.length > MAX_OTHER) return null;
    setOther('');
    setD((x) => ({ ...x, other_allergies: all }));
    return all;
  };

  const setCity = (city: City) => {
    const c = CITY_CENTRES[city];
    setD((x) => ({ ...x, address: { ...x.address, city, lat: c.lat, lng: c.lng, line: x.address.city === city ? x.address.line : `${c.area}, ${city}` } }));
  };
  const toggleAllergen = (a: Allergen) =>
    setD((x) => ({ ...x, allergens: x.allergens.includes(a) ? x.allergens.filter((y) => y !== a) : [...x.allergens, a] }));

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const other_allergies = addOther();
        if (!budgetOk || !other_allergies) return;
        void onSubmit({ ...d, other_allergies, budget_inr: Number(budgetText) });
      }}
    >
      {withAddress && <Section title="Where should we deliver?" hint="Genie only shows kitchens that deliver here. Delivery time is measured from this point.">
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="City">
          {City.options.map((c) => (
            <button type="button" key={c} role="radio" aria-checked={d.address.city === c} className="chip h-9" onClick={() => setCity(c)}>
              {c}
            </button>
          ))}
        </div>
        <label className="mt-4 block max-w-md">
          <span className="mb-1.5 block text-[14px] font-medium">Address</span>
          <input
            className="field"
            value={d.address.line}
            maxLength={200}
            onChange={(e) => setD((x) => ({ ...x, address: { ...x.address, line: e.target.value } }))}
          />
          <span className="mt-1.5 block text-[14px] text-ink-3">Distance is measured from the centre of {d.address.city} until you put a pin on the map, from the address at the top of any page.</span>
        </label>
      </Section>}

      <Section title="How do you eat?" hint="Applied to every search, menu and cart change. Saying “I’m vegetarian” in chat can make this stricter, never looser.">
        <div className="grid gap-2 @md:grid-cols-2" role="radiogroup" aria-label="Diet">
          {DIETS.map((o) => {
            const on = d.diet === o.value;
            return (
              <button
                type="button"
                key={o.value}
                role="radio"
                aria-checked={on}
                onClick={() => setD((x) => ({ ...x, diet: o.value }))}
                className={clsx('rounded-xl border px-3.5 py-2.5 text-left transition-colors', on ? 'border-accent bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-accent)]' : 'border-rule hover:border-rule-2')}
              >
                <div className="flex items-center gap-2">
                  <span className="text-[16px] font-bold">{o.title}</span>
                  <span className="ml-auto flex gap-1">{o.marks.map((m) => <FoodMark key={m} type={m} />)}</span>
                </div>
                <div className="mt-1 text-[14px] text-ink-3">{o.body}</div>
              </button>
            );
          })}
        </div>
      </Section>

      <Section title="Anything you can’t have?" hint="Dishes listing these never reach your cart. Labels come from the restaurant, so tell them about severe allergies too.">
        <div className="flex flex-wrap gap-2">
          {Allergen.options.map((a) => (
            <button type="button" key={a} aria-pressed={d.allergens.includes(a)} onClick={() => toggleAllergen(a)} className="chip h-9">
              {d.allergens.includes(a) && <span aria-hidden>✕</span>}
              {ALLERGEN_LABEL[a]}
            </button>
          ))}
        </div>
        {d.allergens.length === 0 && d.other_allergies.length === 0 && <p className="mt-3 text-[14px] text-ink-3">None selected.</p>}
        <label className="mt-4 block max-w-md">
          <span className="mb-1.5 block text-[14px] font-medium">Something else?</span>
          <span className="flex gap-2">
            <input
              className="field" placeholder="For example sesame" maxLength={120} value={other}
              onChange={(e) => { setOther(e.target.value); setOdd(false); }}
              onKeyDown={(e) => { if (e.key === 'Enter' && other.trim()) { e.preventDefault(); addOther(); } }}
            />
            <button type="button" className="btn btn-line h-11" disabled={!other.trim()} onClick={addOther}>Add</button>
          </span>
        </label>
        {odd && <p role="alert" className="mt-2 text-[14px] text-danger">Write each food in one to three words, without numbers, and no more than {MAX_OTHER} in all.</p>}
        {d.other_allergies.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {d.other_allergies.map((a) => (
              <button type="button" key={a} aria-pressed aria-label={`Take ${a} off the list`} onClick={() => setD((x) => ({ ...x, other_allergies: x.other_allergies.filter((y) => y !== a) }))} className="chip h-9"><span aria-hidden>✕</span>{a}</button>
            ))}
          </div>
        )}
        <p className="mt-3 max-w-[560px] text-[14px] text-ink-3">Restaurants on Twiggy only list the seven above. For anything else, dishes that are usually made with it are left out, but ask the restaurant before you eat.</p>
      </Section>

      <Section title="Usual budget" hint="Genie points it out when an order goes over this. A limit you state in chat, like “under ₹300”, is a hard cap.">
        <div className="flex flex-wrap items-center gap-2">
          {BUDGETS.map((b) => (
            <button type="button" key={b} aria-pressed={Number(budgetText) === b} onClick={() => setBudgetText(String(b))} className="chip h-9">
              {formatINR(b)}
            </button>
          ))}
          <label className="flex items-center gap-2">
            <span className="text-[14px] text-ink-3">or</span>
            <span className="relative">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[14px] text-ink-3">₹</span>
              <input
                inputMode="numeric"
                aria-label="Custom budget in rupees"
                value={budgetText}
                onChange={(e) => setBudgetText(e.target.value.replace(/\D/g, '').slice(0, 5))}
                className="field !h-9 !w-28 !pl-7 text-[14px]"
              />
            </span>
          </label>
        </div>
        {!budgetOk && <p className="mt-2 text-[14px] text-danger">Pick an amount between ₹100 and ₹10,000.</p>}
      </Section>

      <div className="flex items-center justify-end gap-3 border-t border-rule pt-4">
        <button type="submit" className="btn btn-brand h-11 px-6" disabled={busy || !budgetOk}>
          {busy ? 'Saving…' : submitLabel}
        </button>
      </div>
    </form>
  );
}
