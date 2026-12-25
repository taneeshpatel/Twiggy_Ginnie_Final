'use client';
import { use, useEffect, useState } from 'react';
import clsx from 'clsx';
import { ALLERGEN_LABEL, type Allergen, type KitchenDish, type VegType, formatINR } from '@twiggy/contracts';
import { AllergenPicker } from '@/components/partner/allergen-picker';
import { DishPhoto } from '@/components/shop/photo';
import { Dialog } from '@/components/ui/dialog';
import { IconPlus, IconSearch } from '@/components/ui/icons';
import { FoodMark } from '@/components/ui/marks';
import { Switch } from '@/components/ui/switch';
import { twiggy } from '@/lib/client';
import { matches } from '@/lib/shop';

const KINDS: [VegType, string][] = [['veg', 'Veg'], ['egg', 'Egg'], ['nonveg', 'Non-veg']];
type Save = (op: () => Promise<KitchenDish[]>) => Promise<string | null>;

const digits = (v: string, max: number) => v.replace(/\D/g, '').slice(0, max);
const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <label className="block text-[14px] font-medium">{label}<span className="mt-1.5 block font-normal">{children}</span></label>
);

function DishForm({ restaurantId, dish, save, onClose }: { restaurantId: string; dish: KitchenDish | null; save: Save; onClose: () => void }) {
  const [name, setName] = useState('');
  const [veg, setVeg] = useState<VegType>('veg');
  const [jain, setJain] = useState(false);
  const [spice, setSpice] = useState(1);
  const [price, setPrice] = useState(dish ? String(dish.price_inr) : '');
  const [minutes, setMinutes] = useState(dish ? String(dish.prep_minutes) : '');
  const [allergens, setAllergens] = useState<Allergen[] | null>(dish?.allergens ?? null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const ready = (dish || name.trim().length > 1) && Number(price) > 0 && Number(price) <= 10000 && Number(minutes) > 0 && Number(minutes) <= 90 && allergens;

  async function submit(op: () => Promise<KitchenDish[]>) {
    setBusy(true);
    const problem = await save(op);
    setBusy(false);
    if (problem) setError(problem);
    else onClose();
  }

  return (
    <Dialog title={dish?.name ?? 'Add a dish'} onClose={onClose}>
      <form
        className="space-y-4 px-5 py-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!ready) return;
          const both = { price_inr: Number(price), prep_minutes: Number(minutes), allergens };
          void submit(() => dish
            ? twiggy().editDish(restaurantId, dish.dish_id, both)
            : twiggy().addDish(restaurantId, { ...both, name: name.trim(), veg_type: veg, jain_friendly: veg === 'veg' && jain, spice_level: spice, allergens_declared: true }));
        }}
      >
        {!dish && (
          <>
            <Field label="Name"><input className="field" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} autoComplete="off" /></Field>
            <div role="group" aria-label="Kind" className="flex flex-wrap gap-2">
              {KINDS.map(([k, label]) => <button type="button" key={k} className="chip" aria-pressed={veg === k} onClick={() => setVeg(k)}><FoodMark type={k} />{label}</button>)}
              {veg === 'veg' && <button type="button" className="chip" aria-pressed={jain} onClick={() => setJain(!jain)}>Jain-friendly</button>}
            </div>
            <Field label={`Spice: ${spice} of 5`}><input type="range" min={0} max={5} value={spice} onChange={(e) => setSpice(Number(e.target.value))} className="w-full accent-accent" /></Field>
          </>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Price in rupees"><input className="field" inputMode="numeric" value={price} onChange={(e) => setPrice(digits(e.target.value, 5))} /></Field>
          <Field label="Minutes to cook"><input className="field" inputMode="numeric" value={minutes} onChange={(e) => setMinutes(digits(e.target.value, 2))} /></Field>
        </div>
        <AllergenPicker value={allergens} onChange={setAllergens} />
        <p className="text-[14px] text-ink-3">Customers with these allergies won’t be able to order it, so list everything.</p>
        {error && <p role="alert" className="rounded-lg bg-danger-wash px-3 py-2 text-danger">{error}</p>}
        <div className="flex gap-2">
          {dish && !removing && <button type="button" className="btn btn-line h-11" onClick={() => setRemoving(true)}>Remove</button>}
          {dish && removing && <button type="button" className="btn h-11 bg-danger text-white" disabled={busy} onClick={() => void submit(() => twiggy().removeDish(restaurantId, dish.dish_id))}>Yes, remove it</button>}
          <button className="btn btn-brand h-11 flex-1" disabled={!ready || busy}>{busy ? 'Saving…' : dish ? 'Save' : 'Add to menu'}</button>
        </div>
      </form>
    </Dialog>
  );
}

export default function MenuPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [dishes, setDishes] = useState<KitchenDish[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState('');
  const [out, setOut] = useState(false);
  const [editing, setEditing] = useState<KitchenDish | 'new' | null>(null);

  useEffect(() => { twiggy().kitchenMenu(id).then(setDishes, (e) => setError(e.message)); }, [id]);

  const save: Save = async (op) => {
    try {
      setDishes(await op());
      setError(null);
      return null;
    } catch (e) {
      return e instanceof Error ? e.message : 'Couldn’t save that.';
    }
  };

  if (!dishes) return <div role="status" className="page text-ink-2">{error ?? 'Loading your menu…'}</div>;
  const soldOut = dishes.filter((d) => d.sold_out).length;
  const shown = dishes.filter((d) => (!q.trim() || matches(q, d.name)) && (!out || d.sold_out));

  return (
    <div className="page !pb-10">
      <header className="flex flex-wrap items-center gap-2 pb-3">
        <h1 className="display mr-2 text-[26px]">Menu <span className="font-medium text-ink-3">{dishes.length}</span></h1>
        <label className="relative min-w-[160px] max-w-[340px] flex-1">
          <span className="sr-only">Search your menu</span>
          <IconSearch className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-ink-3" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search your menu" className="field !h-10 !pl-10" />
        </label>
        <button className="chip h-10" aria-pressed={out} onClick={() => setOut(!out)}>Sold out · {soldOut}</button>
        <button className="btn btn-brand ml-auto" onClick={() => setEditing('new')}><IconPlus />Add a dish</button>
      </header>
      {error && <p role="alert" className="mb-3 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{error}</p>}
      {shown.length > 0 && (
        <ul className="grid border-t border-rule @5xl:grid-cols-2 @5xl:gap-x-8">
          {shown.map((d) => (
            <li key={d.dish_id} className="flex items-center gap-3 border-b border-rule py-2">
              <DishPhoto name={d.name} className={clsx('size-12 shrink-0 rounded-lg', d.sold_out && 'grayscale')} />
              <button className="min-w-0 flex-1 text-left" onClick={() => setEditing(d)} aria-label={`Edit ${d.name}`}>
                <span className="flex items-start gap-1.5 text-[16px] font-bold leading-tight hover:text-accent"><FoodMark type={d.veg_type} className="mt-[3px]" />{d.name}</span>
                <span className="block truncate text-[14px] text-ink-3">{d.prep_minutes} min · {d.allergens.length ? d.allergens.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(', ') : 'no allergens listed'}</span>
              </button>
              <span className="w-14 shrink-0 text-right font-semibold tabular-nums">{formatINR(d.price_inr)}</span>
              <span className={clsx('w-[62px] shrink-0 text-right text-[14px] font-semibold max-sm:sr-only', d.sold_out ? 'text-danger' : 'text-ink-3')}>{d.sold_out ? 'Sold out' : 'In stock'}</span>
              <Switch on={!d.sold_out} label={`${d.name} in stock`} onChange={(on) => void save(() => twiggy().editDish(id, d.dish_id, { sold_out: !on })).then((p) => p && setError(p))} />
            </li>
          ))}
        </ul>
      )}
      {!shown.length && <p className="py-3 text-ink-2">{dishes.length ? 'No dish matches.' : 'Your menu is empty. Customers see your restaurant once it has a dish.'}</p>}
      {editing && <DishForm restaurantId={id} dish={editing === 'new' ? null : editing} save={save} onClose={() => setEditing(null)} />}
    </div>
  );
}
