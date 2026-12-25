'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Fragment, use, useEffect, useState } from 'react';
import clsx from 'clsx';
import { type Order, STATUS_LABEL, formatINR } from '@twiggy/contracts';
import { RateOrder } from '@/components/orders/rate-order';
import { STEPS, dateOf, timeOf } from '@/components/orders/progress';
import { DishPhoto } from '@/components/shop/photo';
import { type Point, TileMap, kmBetween } from '@/components/shop/tile-map';
import { FoodMark } from '@/components/ui/marks';
import { twiggy } from '@/lib/client';
import { isActive, useOrders } from '@/lib/store/orders';
import { useShop } from '@/lib/store/shop';
import { useStorefront } from '@/lib/store/storefront';
import { useNow } from '@/lib/use-live';

const HEADLINE: Record<Order['status'], (o: Order) => string> = {
  PLACED: (o) => `Waiting for ${o.restaurant.name}`,
  ACCEPTED: (o) => `${o.restaurant.name} has your order`,
  PREPARING: ({ live }) => {
    if (live?.rider && live.delivery_step === 'AT_RESTAURANT') return `${live.rider.name} is picking up your food`;
    return live?.ready_at ? 'Your food is ready' : 'Your food is being cooked';
  },
  OUT_FOR_DELIVERY: ({ live }) => (live?.rider ? `${live.rider.name} is on the way` : 'Your food is on its way'),
  DELIVERED: () => 'Delivered. Enjoy your meal',
  CANCELLED: () => 'Order cancelled',
};

/** Twiggy plays whichever side has nobody online, and says so. */
function whoIsReal({ live }: Order): string {
  if (live?.kitchen !== 'partner') return live?.delivery === 'partner' ? 'The kitchen is simulated. Your rider is real.' : 'These steps are simulated: no real kitchen or rider is involved.';
  if (live.delivery === 'simulated') return 'The restaurant is real. No rider was free, so the delivery is simulated.';
  return live.delivery === 'partner' ? 'A real restaurant and a real rider have your order.' : 'A real restaurant has your order. A rider is found while it cooks.';
}

/** Where the restaurant is. The loaded storefront knows, unless the order went to another city. */
function useRestaurantPoint(order: Order | undefined): Point | null {
  const shops = useStorefront((s) => s.shops);
  const [point, setPoint] = useState<Point | null>(null);
  const id = order?.restaurant.restaurant_id;
  const city = order?.address.city;
  const known = shops.find((s) => s.restaurant.restaurant_id === id);
  const elsewhere = shops.length > 0 && !known;
  useEffect(() => {
    if (!elsewhere || !city) return;
    twiggy().storefront(city).then((d) => {
      const r = d.restaurants.find((x) => x.restaurant.restaurant_id === id);
      if (r) setPoint({ lat: r.lat, lng: r.lng });
    }, () => {});
  }, [elsewhere, city, id]);
  return known ? { lat: known.lat, lng: known.lng } : point;
}

const LEGS = [['ACCEPTED', 'Accepted', 'Accepted'], ['PREPARING', 'Cooking', 'Cooked'], ['OUT_FOR_DELIVERY', 'On the way', 'On the way'], ['DELIVERED', 'Delivered', 'Delivered']] as const;

/** The number people open this page for. */
function Eta({ order }: { order: Order }) {
  const now = useNow();
  const left = Math.ceil((Date.parse(order.arrives_by) - now) / 60_000);
  const [big, small] = order.demo_speed ? ['1–2', 'min'] : left > 0 ? [left, 'min'] : ['Soon', ''];
  return <p className="shrink-0 text-[58px] font-extrabold leading-[.9] tracking-[-.03em] text-brand tabular-nums md:text-[70px]">{big}{small && <span className="text-[.42em] tracking-normal"> {small}</span>}</p>;
}

function Steps({ order }: { order: Order }) {
  const at = LEGS.findIndex(([s]) => s === order.status);
  return (
    <ol aria-label="Order progress" className="mt-5 grid grid-cols-4 gap-1.5 text-[15px] text-ink-3">
      {LEGS.map(([s, doing, done], i) => (
        <li key={s} aria-current={i === at ? 'step' : undefined} className={clsx(i === at && 'font-bold text-ink')}>
          <span className={clsx('mb-1.5 block h-[7px] rounded-full', i <= at ? 'bg-brand' : 'bg-paper-3')} />{i === at ? doing : done}
        </li>
      ))}
    </ol>
  );
}

/** Who brings the food, how far they are, and the code that proves it is them. */
function RiderRow({ order }: { order: Order }) {
  const { rider, delivery_code: code, delivery_step: step } = order.live!;
  if (!rider) return null;
  const km = step === 'PICKED_UP' && rider.lat !== null && rider.lng !== null ? kmBetween({ lat: rider.lat, lng: rider.lng }, order.address) : null;
  return (
    <section className={ROW} aria-label="Your rider">
      <div className="min-w-0 flex-1">
        <h2 className="text-[19px] font-bold">{code ? `Tell ${rider.name} this code` : rider.name}</h2>
        <p className="text-ink-3">{rider.vehicle}{km !== null && `, ${km < 0.1 ? 'nearly there' : `${km.toFixed(1)} km away`}`}{step === 'ASSIGNED' && ', going to the restaurant'}{step === 'AT_RESTAURANT' && ', at the restaurant'}</p>
      </div>
      {code && <p className="shrink-0 rounded-[18px] bg-paper-3 px-5 py-2.5 text-[30px] font-extrabold leading-none tracking-[0.22em] tabular-nums [text-indent:.12em]" aria-label={`Delivery code ${code.split('').join(' ')}`}>{code}</p>}
    </section>
  );
}

function Receipt({ order }: { order: Order }) {
  const at = new Map(order.events.map((e) => [e.status, e.at]));
  return (
    <>
      <ul className="space-y-2.5">
        {order.items.map((i) => (
          <li key={i.dish_id} className="flex items-start gap-2.5">
            <FoodMark type={i.veg_type} className="mt-[3px]" />
            <span className="min-w-0 flex-1">{i.quantity} × {i.name}</span>
            <span className="tabular-nums">{formatINR(i.line_total_inr)}</span>
          </li>
        ))}
      </ul>
      <div className="mt-3.5 flex justify-between border-t-[1.5px] border-rule pt-3 text-[18px] font-bold"><span>{order.status === 'DELIVERED' ? 'Total' : 'Pay on delivery'}</span><span className="tabular-nums">{formatINR(order.total_inr)}</span></div>
      <dl className="mt-3.5 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t-[1.5px] border-rule pt-3.5 text-[15px] [&_dt]:text-ink-3">
        <dt>Deliver to</dt><dd>{order.address.label}, {order.address.line}</dd>
        {order.live?.kitchen_note && <><dt>Your note</dt><dd>{order.live.kitchen_note}</dd></>}
        {STEPS.filter((s) => at.has(s)).map((s) => <Fragment key={s}><dt>{STATUS_LABEL[s]}</dt><dd>{s === 'PLACED' && `${dateOf(at.get(s)!)}, `}{timeOf(at.get(s)!)}</dd></Fragment>)}
        <dt>Order</dt><dd>{order.order_id}</dd>
      </dl>
    </>
  );
}

const ROW = 'flex items-center gap-4 border-t-[1.5px] border-rule px-5 py-4 md:px-7';

export default function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const order = useOrders((s) => s.byId[id]);
  const upsert = useOrders((s) => s.upsert);
  const reorder = useShop((s) => s.reorder);
  const router = useRouter();
  const from = useRestaurantPoint(order);
  const [missing, setMissing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [details, setDetails] = useState(false);

  useEffect(() => {
    twiggy().trackOrder(id).then(upsert).catch((e) => setMissing(e instanceof Error ? e.message : 'Not found'));
  }, [id, upsert]);

  if (!order) return <div role="status" className="page text-ink-2">{missing ?? 'Loading your order…'}</div>;
  const active = isActive(order);
  const rider = order.live?.rider;
  const riderAt = active && rider && rider.lat !== null && rider.lng !== null ? { lat: rider.lat, lng: rider.lng } : null;
  const dishes = order.items.reduce((n, i) => n + i.quantity, 0);

  const problem = error && <p role="alert" className="rounded-lg bg-danger-wash px-4 py-3 text-danger">{error}</p>;
  const cancel = order.cancellable && (confirmCancel ? (
    <div className="flex flex-wrap items-center gap-2.5">
      <span className="mr-auto font-semibold">Cancel this {formatINR(order.total_inr)} order?</span>
      <button
        className="btn btn-brand btn-sm" disabled={cancelling}
        onClick={async () => {
          setCancelling(true);
          setError(null);
          try { upsert(await twiggy().cancelOrder(order.order_id)); } catch (e) { setError(e instanceof Error ? e.message : 'Couldn’t cancel.'); }
          setCancelling(false);
          setConfirmCancel(false);
        }}
      >
        Yes, cancel it
      </button>
      <button className="btn btn-line btn-sm" onClick={() => setConfirmCancel(false)}>Keep it</button>
    </div>
  ) : <button className="font-bold text-ink-2 underline-offset-4 hover:underline" onClick={() => setConfirmCancel(true)}>Cancel order</button>);

  // On its way: the map is the page, and one card says the rest.
  if (active) {
    return (
      <div className="max-md:-mt-[58px] md:relative md:h-[calc(100dvh-72px)] md:min-h-[640px]">
        <div className="h-[46dvh] min-h-[320px] bg-paper-2 md:absolute md:inset-0 md:h-full">
          {from && <TileMap points={[from, order.address]} labels={[order.restaurant.name, order.address.label]} line rider={riderAt} covered={500} credit="max-md:bottom-7 max-md:right-0 md:bottom-0 md:left-0" className="h-full" />}
        </div>
        <div className="scrollbar-thin relative -mt-7 rounded-t-[28px] bg-card md:absolute md:bottom-9 md:left-12 md:mt-0 md:max-h-[calc(100%-72px)] md:w-[470px] md:overflow-y-auto md:rounded-[28px] md:shadow-[0_12px_34px_-10px_rgba(36,22,15,.4)]">
          <section className="px-5 pb-[18px] pt-6 md:px-7" aria-label="Progress">
            <div className="flex items-center gap-5 md:gap-6">
              <Eta order={order} />
              <div className="min-w-0">
                <h1 className="display text-[23px] md:text-[27px]">{HEADLINE[order.status](order)}</h1>
                <p className="mt-1 text-ink-3">{order.demo_speed ? `Demo speed. A real order would come by ${timeOf(order.arrives_by)}` : `Arriving around ${timeOf(order.arrives_by)}`}</p>
              </div>
            </div>
            <Steps order={order} />
          </section>
          {order.live && <RiderRow order={order} />}
          <section className={clsx(ROW, 'flex-wrap')} aria-label="Receipt">
            <div className="min-w-0 flex-1 text-[17px]"><p className="truncate font-bold">{dishes} dish{dishes === 1 ? '' : 'es'} from {order.restaurant.name}</p><p className="text-ink-3">Pay {formatINR(order.total_inr)} on delivery</p></div>
            <button aria-expanded={details} onClick={() => setDetails(!details)} className="shrink-0 rounded-md py-1 text-[17px] font-bold text-accent underline-offset-4 hover:underline">{details ? 'Hide details' : 'See details'}</button>
            {details && <div className="w-full"><Receipt order={order} /></div>}
          </section>
          <div className="space-y-3 px-5 pb-6 text-[15px] md:px-7">
            {problem}
            {cancel}
            <p className="text-ink-3">{whoIsReal(order)}{from && ' The dotted line isn’t the road route.'}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page grid gap-x-16 gap-y-8 !pt-2 md:!pt-8 @3xl:grid-cols-[minmax(0,1fr)_minmax(0,460px)]">
      <div>
        <h1 className="display text-[38px] md:text-[56px]">{HEADLINE[order.status](order)}</h1>
        <p className="mt-2.5 text-[18px] text-ink-2">{order.status === 'CANCELLED' ? `${order.live?.cancel_reason ?? ''} Nothing to pay.` : `From ${order.restaurant.name}`}</p>
        <div className="mt-6 flex flex-wrap gap-4" aria-hidden>{order.items.slice(0, 4).map((i) => <DishPhoto key={i.dish_id} name={i.name} className="size-[104px] md:size-[150px]" />)}</div>
        <div className="mt-7 flex flex-wrap items-center gap-5">
          <button className="btn btn-brand h-[52px] px-8 text-[18px]" onClick={async () => { if (await reorder(order)) router.push('/cart'); }}>Reorder</button>
          <Link href="/orders" className="font-bold text-accent underline-offset-4 hover:underline">All orders</Link>
        </div>
        {problem}
      </div>
      <div className="space-y-4">
        {order.status === 'DELIVERED' && <RateOrder order={order} />}
        <section className="rounded-xl bg-paper-2 p-5 md:p-6" aria-label="Receipt">
          <h2 className="display mb-4 text-[22px]">{order.restaurant.name}</h2>
          <Receipt order={order} />
        </section>
      </div>
    </div>
  );
}
