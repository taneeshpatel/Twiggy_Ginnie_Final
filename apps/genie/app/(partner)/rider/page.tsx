'use client';
import Link from 'next/link';
import { useState } from 'react';
import { type City, City as Cities, Vehicle } from '@twiggy/contracts';
import { ApplicationStatus } from '@/components/partner/application-status';
import { PartnerShell } from '@/components/partner/shell';
import { RiderApp } from '@/components/rider/rider-app';
import { twiggy } from '@/lib/client';
import { useRoles } from '@/lib/store/roles';
import { useSession } from '@/lib/store/session';
import { useLive } from '@/lib/use-live';

function Join() {
  const app = useRoles((s) => s.roles!.application);
  const load = useRoles((s) => s.load);
  const [city, setCity] = useState<City>(useSession.getState().profile!.address.city);
  const [vehicle, setVehicle] = useState<Vehicle>('Scooter');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useLive(['roles.changed'], () => void load(), 30);

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await twiggy().applyToDeliver(city, vehicle, '');
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Couldn’t send that.');
    }
    setBusy(false);
  }

  return (
    <PartnerShell title="Partners">
      <div className="page !max-w-[640px]">
        <h1 className="display text-[27px]">Deliver with Twiggy</h1>
        <p className="mt-1 text-[16px] text-ink-2">Go online when you like. You see the restaurant, the distance and the cash to collect before you take a delivery. A Twiggy admin checks every request first.</p>
        <ApplicationStatus app={app} />
        {error && <p role="alert" className="mt-4 rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger">{error}</p>}
        {app?.status !== 'pending' && (
          <>
            <h2 className="mt-5 pb-2 font-bold">City</h2>
            <div className="flex flex-wrap gap-2" role="group" aria-label="City">{Cities.options.map((c) => <button key={c} className="chip h-10" aria-pressed={city === c} onClick={() => setCity(c)}>{c}</button>)}</div>
            <h2 className="mt-4 pb-2 font-bold">Vehicle</h2>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Vehicle">{Vehicle.options.map((v) => <button key={v} className="chip h-10" aria-pressed={vehicle === v} onClick={() => setVehicle(v)}>{v}</button>)}</div>
            <button className="btn btn-brand mt-6 h-12 w-full text-[16px]" disabled={busy} onClick={() => void send()}>Ask to deliver</button>
            <p className="mt-8 border-t border-rule pt-4 text-[16px]">Have a kitchen? <Link href="/partner" className="font-bold text-accent hover:underline">Run your restaurant on Twiggy</Link></p>
          </>
        )}
      </div>
    </PartnerShell>
  );
}

export default function RiderPage() {
  const rider = useRoles((s) => s.roles!.rider);
  return rider ? <RiderApp /> : <Join />;
}
