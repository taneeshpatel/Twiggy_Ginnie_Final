import { ALLERGEN_LABEL, Allergen } from '@twiggy/contracts';

/** `value` is null until someone has decided, because "none" has to be said, not assumed. */
export function AllergenPicker({ value, onChange }: { value: Allergen[] | null; onChange: (v: Allergen[]) => void }) {
  const picked = value ?? [];
  return (
    <fieldset>
      <legend className="text-[14px] font-medium">Contains</legend>
      <div className="mt-1.5 flex flex-wrap gap-2">
        {Allergen.options.map((a) => (
          <button type="button" key={a} className="chip" aria-pressed={picked.includes(a)} onClick={() => onChange(picked.includes(a) ? picked.filter((x) => x !== a) : [...picked, a])}>{ALLERGEN_LABEL[a]}</button>
        ))}
        <button type="button" className="chip" aria-pressed={value !== null && picked.length === 0} onClick={() => onChange([])}>None of these</button>
      </div>
    </fieldset>
  );
}
