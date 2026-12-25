'use client';
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { type Address, CITY_CENTRES, City, type SavedAddress } from '@twiggy/contracts';
import { Dialog } from '@/components/ui/dialog';
import { IconPin, IconPlus } from '@/components/ui/icons';
import { twiggy } from '@/lib/client';
import { useCart } from '@/lib/store/cart';
import { useSession } from '@/lib/store/session';
import { useShop } from '@/lib/store/shop';
import { TileMap } from './tile-map';

const start = (city: City): Address => ({ label: 'Home', line: '', city, lat: CITY_CENTRES[city].lat, lng: CITY_CENTRES[city].lng });

function AddressForm({ city, onSave, onBack }: { city: City; onSave: (a: Address) => Promise<void>; onBack: () => void }) {
  const [a, setA] = useState(() => start(city));
  const [busy, setBusy] = useState(false);
  return (
    <form className="px-5 py-4" onSubmit={async (e) => { e.preventDefault(); setBusy(true); await onSave(a); setBusy(false); }}>
      <label className="block text-[15px] font-medium">City
        <select className="field mt-1.5 font-normal" value={a.city} onChange={(e) => setA({ ...start(e.target.value as City), label: a.label, line: a.line })}>
          {City.options.map((c) => <option key={c}>{c}</option>)}
        </select>
      </label>
      <p className="mb-1.5 mt-4 text-[15px] font-medium">Tap the map to put the pin on your building</p>
      <TileMap key={a.city} points={[a]} labels={[a.label || 'Here']} onPick={(p) => setA((x) => ({ ...x, ...p }))} className="h-[210px] overflow-hidden rounded-lg border border-rule" />
      <label className="mt-4 block text-[15px] font-medium">Flat, building and street
        <input className="field mt-1.5 font-normal" required maxLength={200} value={a.line} onChange={(e) => setA({ ...a, line: e.target.value })} autoComplete="street-address" />
      </label>
      <div className="mt-4" role="group" aria-label="Save as">
        <span className="text-[15px] font-medium">Save as</span>
        <div className="mt-1.5 flex flex-wrap items-center gap-2">
          {['Home', 'Work'].map((l) => <button type="button" key={l} className="chip h-9 px-3.5" aria-pressed={a.label === l} onClick={() => setA({ ...a, label: l })}>{l}</button>)}
          <input className="field !h-9 flex-1" aria-label="Another name" placeholder="Another name" maxLength={40} value={a.label === 'Home' || a.label === 'Work' ? '' : a.label} onChange={(e) => setA({ ...a, label: e.target.value })} />
        </div>
      </div>
      <div className="mt-5 flex gap-2">
        <button type="button" className="btn btn-line h-11" onClick={onBack}>Back</button>
        <button className="btn btn-brand h-11 flex-1" disabled={busy || !a.line.trim() || !a.label.trim()}>{busy ? 'Saving…' : 'Save and deliver here'}</button>
      </div>
    </form>
  );
}

/** Saved addresses, shared by the address dialog and the account page. */
export function AddressList({ onDone }: { onDone?: () => void }) {
  const profile = useSession((s) => s.profile)!;
  const [list, setList] = useState<SavedAddress[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cartCity = useCart((s) => !!s.cart?.items.length);

  useEffect(() => {
    twiggy().addresses().then(setList, () => setError('Couldn’t load your addresses.'));
  }, [profile.address]);

  async function run(op: () => Promise<SavedAddress[]>, moves: boolean) {
    setBusy(true);
    setError(null);
    try {
      setList(await op());
      if (moves) {
        await Promise.all([useSession.getState().init(), useCart.getState().refresh()]);
        setAdding(false);
        onDone?.();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Couldn’t save that.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error && <p role="alert" className="mx-5 mt-4 rounded-lg bg-danger-wash px-3 py-2 text-[16px] text-danger">{error}</p>}
      {adding ? (
        <AddressForm city={profile.address.city} onBack={() => setAdding(false)} onSave={(a) => run(() => twiggy().addAddress(a), true)} />
      ) : (
        <div className="px-5 pb-5">
          <ul>
            {list?.map((a) => (
              <li key={a.id} className="flex items-center gap-3 border-b border-rule">
                <button disabled={busy || a.current} onClick={() => void run(() => twiggy().useAddress(a.id), true)} className="flex min-w-0 flex-1 items-start gap-3 py-3.5 text-left">
                  <IconPin size={18} className={clsx('mt-0.5 shrink-0', a.current ? 'text-accent' : 'text-ink-3')} />
                  <span className="min-w-0">
                    <span className="block text-[15px] font-medium">{a.label}{a.current && <span className="ml-2 text-[15px] font-normal text-accent">Delivering here</span>}</span>
                    <span className="block truncate text-[16px] text-ink-3">{a.line}{a.line.includes(a.city) ? '' : `, ${a.city}`}</span>
                  </span>
                </button>
                {!a.current && <button disabled={busy} onClick={() => void run(() => twiggy().removeAddress(a.id), false)} className="px-2 py-2 text-[15px] text-ink-3 underline-offset-2 hover:text-accent hover:underline" aria-label={`Delete ${a.label}`}>Delete</button>}
              </li>
            ))}
          </ul>
          <button onClick={() => setAdding(true)} className="mt-3 flex items-center gap-2 py-2 text-[15px] font-medium text-accent"><IconPlus /> Add an address</button>
          {cartCity && <p className="mt-1 text-[15px] text-ink-3">Switching to another city empties your cart.</p>}
        </div>
      )}
    </>
  );
}

export function AddressDialog() {
  const close = () => useShop.getState().setAddressOpen(false);
  return <Dialog title="Deliver to" onClose={close}><AddressList onDone={close} /></Dialog>;
}
