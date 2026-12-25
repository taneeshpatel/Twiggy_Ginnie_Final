"""Every step an order takes after it is placed, whoever takes it.

Customers, restaurants, riders, the admin and the simulator all go through this
file. Each step locks the order, checks who is asking and where the order stands,
saves the change with the name of who made it, and tells everyone involved.

An order has two halves. `Order.kitchen` says who cooks and `Delivery.mode` who
delivers: a partner, or the simulator when nobody is there. The six official
statuses stay as they are; finer steps, such as "food is ready", sit beside them.
"""

from __future__ import annotations

import logging
import math
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..catalog import haversine_km, travel_minutes
from ..db import Delivery, DeliveryOffer, Order, OrderEvent, RestaurantMember, RestaurantSettings, Rider, User
from ..errors import TwiggyError
from ..util import utcnow

if TYPE_CHECKING:
    from .context import Context

log = logging.getLogger("twiggy")

ACTIVE = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY")
CANCELLABLE = ("PLACED", "ACCEPTED")
WITH_RIDER = ("ASSIGNED", "AT_RESTAURANT", "PICKED_UP")

KITCHEN_ANSWER = timedelta(minutes=3)
OFFER_LASTS = timedelta(seconds=45)
# Someone whose screen has been silent for longer than this counts as away. Browsers slow hidden tabs to one check a minute.
AWAY_AFTER = timedelta(minutes=3)
CODE_TRIES = 5
TRY_AGAIN = timedelta(minutes=1)

# What the customer reads. Fixed sentences, because a restaurant's own words would also reach Genie.
CANCEL_REASONS = {
    "CUSTOMER": "You cancelled this order.",
    "NO_ANSWER": "The restaurant didn’t answer in time.",
    "BUSY": "The restaurant is too busy to take this order.",
    "ITEM_OUT": "A dish in this order has run out.",
    "CLOSING": "The restaurant is closing.",
    "KITCHEN_PROBLEM": "The restaurant had a problem in the kitchen.",
    "ADMIN": "Twiggy support cancelled this order.",
}


def step_delays(speed: str, eta: int, prep: int) -> list[int]:
    """Seconds the simulator spends in each status before the next one."""
    if speed == "test":
        return [3600] * 4  # tests advance the clock themselves
    if speed == "demo":
        return [8, 17, 25, 40]
    return [60, 90, max(60, prep * 60 - 150), max(1, eta - prep) * 60]


def is_here(seen_at: datetime | None) -> bool:
    return seen_at is not None and utcnow() - seen_at < AWAY_AFTER


@dataclass
class Actor:
    kind: str  # customer, restaurant, rider, admin, simulator or system
    user_id: str | None = None


SIMULATOR = Actor("simulator")
SYSTEM = Actor("system")  # a time limit that ran out


@dataclass
class Job:
    """One order, locked while a step is taken."""

    s: Session
    order: Order
    delivery: Delivery | None
    for_eval: bool  # placed by a test-token account: no real person may touch it
    riders: set[str] = field(default_factory=set)  # whose screens change
    card: dict = field(default_factory=dict)  # the order as its customer sees it, after the step

    def record(self, actor: Actor, step: str | None = None) -> None:
        self.s.add(OrderEvent(order_id=self.order.id, status=self.order.status, step=step, actor=actor.kind, actor_user_id=actor.user_id))

    def move(self, status: str, actor: Actor) -> None:
        self.order.status = status
        self.record(actor)


class FulfilmentService:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        # False while nothing is due, so an idle server leaves the database alone (hosted ones sleep then).
        self.moving = True

    # ---------- the frame around every step ----------

    @contextmanager
    def _step(self, order_id: str) -> Iterator[Job]:
        with self.ctx.db.tx() as s:
            job = self._lock(s, order_id)
            if not job:
                raise TwiggyError("NOT_FOUND", f"No order {order_id}.")
            yield job
            s.flush()
            job.card = self.ctx.orders.card(s, job.order)
        self._tell(job)

    def _lock(self, s: Session, order_id: str, skip_locked: bool = False) -> Job | None:
        row = s.execute(
            select(Order, User.is_eval).join(User, User.id == Order.user_id).where(Order.id == order_id)
            .with_for_update(of=Order, skip_locked=skip_locked).execution_options(populate_existing=True)
        ).first()
        return Job(s, row[0], s.get(Delivery, order_id, populate_existing=True), row[1]) if row else None

    def _tell(self, job: Job) -> None:
        """The customer gets the order itself. The other screens are only told to look again."""
        self.moving = True
        publish = self.ctx.events.publish
        publish(job.order.user_id, {"type": "order.status_changed", "order": job.card})
        publish(f"restaurant:{job.order.restaurant_id}", {"type": "kitchen.changed", "restaurant_id": job.order.restaurant_id})
        publish("admin", {"type": "admin.changed"})
        for rider in job.riders | ({job.delivery.rider_id} if job.delivery and job.delivery.rider_id else set()):
            publish(rider, {"type": "rider.changed"})

    def _delay(self, order: Order, stage: int) -> timedelta:
        return timedelta(seconds=step_delays(self.ctx.config.sim_speed, order.eta_minutes, self._cook_minutes(order))[stage])

    def _cook_minutes(self, order: Order) -> int:
        return order.cook_minutes or max(1, order.eta_minutes - self._travel(order))

    def _travel(self, order: Order) -> int:
        r = self.ctx.live.restaurants[order.restaurant_id]
        return travel_minutes(haversine_km(r.lat, r.lng, order.lat, order.lng))

    # ---------- steps, once allowed ----------

    def open(self, s: Session, order: Order, for_eval: bool) -> OrderEvent:
        """Decides who cooks a new order, and starts the clock. Runs inside the checkout's transaction."""
        order.kitchen, order.next_transition_at = "simulated", order.placed_at + self._delay(order, 0)
        if not for_eval and order.restaurant_id in self.ctx.live.partner_run:
            if is_here(s.scalar(select(RestaurantSettings.seen_at).where(RestaurantSettings.restaurant_id == order.restaurant_id))):
                order.kitchen, order.next_transition_at = "partner", order.placed_at + KITCHEN_ANSWER
        return OrderEvent(order_id=order.id, status="PLACED", actor="customer", actor_user_id=order.user_id, at=order.placed_at)

    def announce(self, order: Order, card: dict) -> None:
        """Tells everyone about a new order, after the checkout has been saved."""
        self._tell(Job(None, order, None, False, card=card))

    def _accept(self, job: Job, actor: Actor) -> None:
        job.move("ACCEPTED", actor)
        job.order.next_transition_at = utcnow() + self._delay(job.order, 1)

    def _start_cooking(self, job: Job, actor: Actor) -> None:
        o = job.order
        job.move("PREPARING", actor)
        o.next_transition_at = None if o.kitchen == "partner" else utcnow() + self._delay(o, 2)
        # The rider is found while the food cooks. The search itself runs in tick, one at a time, so two orders can't pick the same rider.
        job.delivery = Delivery(
            order_id=o.id, mode="simulated" if job.for_eval else "partner", step="ASSIGNED" if job.for_eval else "SEARCHING",
            code=_code(), pickup_code=_code(), next_transition_at=None if job.for_eval else utcnow(),
        )
        job.s.add(job.delivery)

    def _ready(self, job: Job, actor: Actor) -> None:
        job.order.ready_at, job.order.next_transition_at = utcnow(), None
        job.record(actor, "READY")
        if self._delivery_simulated(job):
            job.order.next_transition_at = utcnow() + self._delay(job.order, 0)

    def _pick_up(self, job: Job, actor: Actor) -> None:
        now = utcnow()
        job.move("OUT_FOR_DELIVERY", actor)
        simulated = self._delivery_simulated(job)
        job.order.next_transition_at = now + self._delay(job.order, 3) if simulated else None
        if job.delivery:
            job.delivery.step, job.delivery.picked_up_at = "PICKED_UP", now

    def _deliver(self, job: Job, actor: Actor) -> None:
        job.move("DELIVERED", actor)
        job.order.next_transition_at = None
        if job.delivery:
            job.delivery.step, job.delivery.delivered_at, job.delivery.cash_inr = "DELIVERED", utcnow(), job.order.total_inr

    def _cancel(self, job: Job, actor: Actor, reason: str) -> None:
        job.order.cancel_reason, job.order.next_transition_at = reason, None
        job.move("CANCELLED", actor)
        if job.delivery:
            self._close_offer(job, "withdrawn")
            job.delivery.step, job.delivery.next_transition_at = "CANCELLED", None

    @staticmethod
    def _delivery_simulated(job: Job) -> bool:
        # Orders that were already cooking before riders existed have no delivery row.
        return job.delivery is None or job.delivery.mode == "simulated"

    # ---------- finding a rider ----------

    def _close_offer(self, job: Job, state: str) -> None:
        offer = job.s.scalar(select(DeliveryOffer).where(DeliveryOffer.order_id == job.order.id, DeliveryOffer.state == "open"))
        if offer:
            offer.state = state
            job.riders.add(offer.rider_id)
            job.s.flush()

    def _find_rider(self, job: Job) -> None:
        """Offers the delivery to the nearest free rider who hasn't had it yet. With none left, the simulator delivers."""
        s, o, d = job.s, job.order, job.delivery
        self._close_offer(job, "expired")
        busy = select(Delivery.order_id).where(Delivery.rider_id == Rider.user_id, Delivery.step.in_(WITH_RIDER))
        asked = select(DeliveryOffer.order_id).where(
            DeliveryOffer.rider_id == Rider.user_id, or_(DeliveryOffer.order_id == o.id, DeliveryOffer.state == "open"),
        )
        free = s.scalars(select(Rider).where(
            Rider.city == o.city, Rider.is_online, Rider.seen_at > utcnow() - AWAY_AFTER, Rider.lat.is_not(None), ~busy.exists(), ~asked.exists(),
        )).all()
        if not free:
            return self._simulate_delivery(job)
        r = self.ctx.live.restaurants[o.restaurant_id]
        rider = min(free, key=lambda x: haversine_km(x.lat, x.lng, r.lat, r.lng))
        d.next_transition_at = utcnow() + OFFER_LASTS
        s.add(DeliveryOffer(order_id=o.id, rider_id=rider.user_id, expires_at=d.next_transition_at))
        job.riders.add(rider.user_id)

    def _simulate_delivery(self, job: Job) -> None:
        o, d = job.order, job.delivery
        if d.rider_id:
            job.riders.add(d.rider_id)
        d.mode, d.rider_id, d.next_transition_at, d.problem = "simulated", None, None, ""
        if o.status == "OUT_FOR_DELIVERY":
            o.next_transition_at = utcnow() + self._delay(o, 3)
            return
        d.step = "ASSIGNED"
        if o.ready_at:
            o.next_transition_at = utcnow() + self._delay(o, 0)

    def _search_again(self, job: Job) -> None:
        d = job.delivery
        if d.rider_id:
            job.riders.add(d.rider_id)
        d.mode, d.step, d.rider_id, d.problem, d.next_transition_at = "partner", "SEARCHING", None, "", utcnow()

    # ---------- the customer ----------

    def cancel(self, user_id: str, order_id: str) -> dict:
        """Allowed until the kitchen starts cooking. The row lock settles a race with the kitchen."""
        with self._step(order_id) as job:
            # The same answer for missing and foreign orders, so ids can't be probed.
            if job.order.user_id != user_id:
                raise TwiggyError("NOT_FOUND", f"No order {order_id} on this account.")
            if job.order.status not in CANCELLABLE:
                raise TwiggyError(
                    "NOT_CANCELLABLE",
                    "This order is already cancelled." if job.order.status == "CANCELLED"
                    else f"The order is {_words(job.order.status)}, so it can no longer be cancelled.",
                )
            self._cancel(job, Actor("customer", user_id), "CUSTOMER")
        return job.card

    # ---------- the restaurant ----------

    @contextmanager
    def _kitchen_step(self, user_id: str, order_id: str, *statuses: str) -> Iterator[tuple[Job, Actor]]:
        with self._step(order_id) as job:
            if job.for_eval or not job.s.get(RestaurantMember, (job.order.restaurant_id, user_id)):
                raise TwiggyError("NOT_FOUND", f"No order {order_id} at your restaurant.")
            _expect(job.order, *statuses)
            job.order.kitchen = "partner"  # a person who steps in takes over from the simulator
            yield job, Actor("restaurant", user_id)

    def accept(self, user_id: str, order_id: str, cook_minutes: int) -> None:
        with self._kitchen_step(user_id, order_id, "PLACED") as (job, actor):
            o = job.order
            waited = math.ceil((utcnow() - o.placed_at).total_seconds() / 60)
            o.cook_minutes, o.eta_minutes = cook_minutes, waited + cook_minutes + self._travel(o)
            self._accept(job, actor)

    def start_cooking(self, user_id: str, order_id: str) -> None:
        with self._kitchen_step(user_id, order_id, "ACCEPTED") as (job, actor):
            self._start_cooking(job, actor)

    def ready(self, user_id: str, order_id: str) -> None:
        with self._kitchen_step(user_id, order_id, "PREPARING") as (job, actor):
            if job.order.ready_at:
                raise TwiggyError("ORDER_MOVED_ON", "This order is already marked ready.")
            self._ready(job, actor)

    def reject(self, user_id: str, order_id: str, reason: str) -> None:
        """Turning an order down, or giving up on it before it is ready."""
        with self._kitchen_step(user_id, order_id, "PLACED", "ACCEPTED", "PREPARING") as (job, actor):
            if job.order.ready_at:
                raise TwiggyError("ORDER_MOVED_ON", "This order is ready, so it can’t be turned down any more.")
            self._cancel(job, actor, reason)

    # ---------- the rider ----------

    @contextmanager
    def _rider_step(self, user_id: str, order_id: str, *steps: str) -> Iterator[tuple[Job, Actor]]:
        with self._step(order_id) as job:
            if not job.delivery or job.delivery.rider_id != user_id:
                raise TwiggyError("NOT_FOUND", "This delivery isn’t yours.")
            if job.delivery.step not in steps:
                raise TwiggyError("ORDER_MOVED_ON", f"This delivery is already {_words(job.delivery.step)}.")
            yield job, Actor("rider", user_id)

    def _open_offer(self, job: Job, user_id: str) -> DeliveryOffer:
        offer = job.s.get(DeliveryOffer, (job.order.id, user_id))
        if not offer or offer.state != "open" or offer.expires_at < utcnow():
            raise TwiggyError("OFFER_GONE", "This offer has ended.", "Stay online for the next one.")
        return offer

    def take(self, user_id: str, order_id: str) -> None:
        try:
            with self._step(order_id) as job:
                offer = self._open_offer(job, user_id)
                offer.state = "taken"
                d = job.delivery
                d.rider_id, d.step, d.next_transition_at = user_id, "ASSIGNED", None
                job.record(Actor("rider", user_id), "RIDER_ASSIGNED")
        except IntegrityError:  # deliveries_one_per_rider: an admin gave them another one just now
            raise TwiggyError("ORDER_MOVED_ON", "You already have a delivery. Finish that one first.") from None

    def skip(self, user_id: str, order_id: str) -> None:
        with self._step(order_id) as job:
            self._open_offer(job, user_id).state = "skipped"
            job.riders.add(user_id)
            job.delivery.next_transition_at = utcnow()

    def arrive(self, user_id: str, order_id: str) -> None:
        with self._rider_step(user_id, order_id, "ASSIGNED") as (job, actor):
            job.delivery.step = "AT_RESTAURANT"
            job.record(actor, "RIDER_AT_RESTAURANT")

    def pick_up(self, user_id: str, order_id: str) -> None:
        with self._rider_step(user_id, order_id, "ASSIGNED", "AT_RESTAURANT") as (job, actor):
            if not job.order.ready_at:
                raise TwiggyError("NOT_READY", "The restaurant hasn’t marked this order ready yet.")
            self._pick_up(job, actor)

    def hand_over(self, user_id: str, order_id: str, code: str, cash_inr: int) -> None:
        """At the door: the customer's code proves it is the right person, and the cash must be the whole amount."""
        wrong = False
        with self._rider_step(user_id, order_id, "PICKED_UP") as (job, actor):
            o, d = job.order, job.delivery
            if d.code_tries >= CODE_TRIES:
                raise TwiggyError("WRONG_CODE", "Too many wrong codes.", "Report a problem, and support will finish this delivery.")
            if cash_inr != o.total_inr:
                raise TwiggyError("VALIDATION", f"Collect the full ₹{o.total_inr} first.")
            wrong = not secrets.compare_digest(d.code.encode(), code.encode())
            if wrong:
                d.code_tries += 1  # must be saved, so the error is raised after the transaction
            else:
                self._deliver(job, actor)
        if wrong:
            raise TwiggyError("WRONG_CODE", "That code doesn’t match.", "Ask the customer for the four digits on their order page.")

    def drop(self, user_id: str, order_id: str) -> None:
        """Before pickup, a rider can give the delivery back, and the next one is asked."""
        with self._rider_step(user_id, order_id, "ASSIGNED", "AT_RESTAURANT") as (job, actor):
            job.s.get(DeliveryOffer, (order_id, user_id)).state = "dropped"
            self._search_again(job)
            job.record(actor, "RIDER_LEFT")

    def report(self, user_id: str, order_id: str, problem: str) -> None:
        """After pickup the rider has the food, so an admin decides what happens."""
        with self._rider_step(user_id, order_id, "PICKED_UP") as (job, actor):
            job.delivery.problem = problem
            job.record(actor, "PROBLEM")

    # ---------- the admin ----------

    @contextmanager
    def _admin_step(self, admin_id: str, order_id: str) -> Iterator[tuple[Job, Actor]]:
        """The caller has already been checked: every admin route asks for the role."""
        with self._step(order_id) as job:
            _expect(job.order, *ACTIVE)
            yield job, Actor("admin", admin_id)

    def cancel_for_admin(self, admin_id: str, order_id: str) -> None:
        with self._admin_step(admin_id, order_id) as (job, actor):
            self._cancel(job, actor, "ADMIN")

    def finish_for_admin(self, admin_id: str, order_id: str) -> None:
        """For a delivery that happened but couldn't be confirmed at the door."""
        with self._admin_step(admin_id, order_id) as (job, actor):
            _expect(job.order, "OUT_FOR_DELIVERY")
            self._deliver(job, actor)

    def mark_ready_for_admin(self, admin_id: str, order_id: str) -> None:
        """For a kitchen that cooked the food and then went quiet."""
        with self._admin_step(admin_id, order_id) as (job, actor):
            _expect(job.order, "PREPARING")
            if job.order.ready_at:
                raise TwiggyError("ORDER_MOVED_ON", "This order is already marked ready.")
            self._ready(job, actor)

    def reassign(self, admin_id: str, order_id: str, rider_id: str | None) -> None:
        """Gives the delivery to a rider, or to the simulator."""
        try:
            with self._admin_step(admin_id, order_id) as (job, actor):
                o, d = job.order, job.delivery
                if not d:
                    raise TwiggyError("ORDER_MOVED_ON", "Cooking hasn’t started, so there is no delivery yet.")
                self._close_offer(job, "withdrawn")
                if rider_id is None:
                    self._simulate_delivery(job)
                else:
                    rider = job.s.get(Rider, rider_id)
                    if job.for_eval or not rider or rider.city != o.city:
                        raise TwiggyError("NOT_FOUND", f"No such rider in {o.city}.")
                    if d.rider_id:
                        job.riders.add(d.rider_id)
                    d.mode, d.rider_id, d.problem, d.code_tries, d.next_transition_at = "partner", rider_id, "", 0, None
                    d.step = "PICKED_UP" if o.status == "OUT_FOR_DELIVERY" else "ASSIGNED"
                    if d.step == "PICKED_UP" or o.ready_at:
                        o.next_transition_at = None  # the simulator may have been on its way
                    offer = job.s.get(DeliveryOffer, (order_id, rider_id))
                    if offer:
                        offer.state = "taken"
                    else:
                        job.s.add(DeliveryOffer(order_id=order_id, rider_id=rider_id, state="taken", expires_at=utcnow()))
                job.record(actor, "REASSIGNED")
        except IntegrityError:  # deliveries_one_per_rider
            raise TwiggyError("ORDER_MOVED_ON", "That rider already has a delivery.") from None

    # ---------- the simulator and the time limits ----------

    def tick(self, now: datetime | None = None) -> int:
        """Takes every step that is due. State is in the database, so a restart resumes where it left off."""
        due_by = now or utcnow()
        self.moving = False  # before looking, so an order placed meanwhile isn't missed
        try:
            with self.ctx.db.read() as s:
                times = s.execute(select(
                    select(func.min(Order.next_transition_at)).scalar_subquery(), select(func.min(Delivery.next_transition_at)).scalar_subquery(),
                )).one()
            waiting = [t for t in times if t]
            if not waiting:
                return 0
            self.moving = True
            if min(waiting) > due_by:
                return 0  # nothing due: don't take the write lock every second
            with self.ctx.db.read() as s:
                due = s.scalars(
                    select(Order.id).outerjoin(Delivery, Delivery.order_id == Order.id)
                    .where(or_(Order.next_transition_at <= due_by, Delivery.next_transition_at <= due_by)).order_by(Order.placed_at).limit(50)
                ).all()
        except Exception:
            self.moving = True
            raise
        return sum(self._advance(order_id, due_by) for order_id in due)

    def _advance(self, order_id: str, due_by: datetime) -> bool:
        """One order at a time, so one that fails doesn't hold up the rest."""
        try:
            with self.ctx.db.tx() as s:
                job = self._lock(s, order_id, skip_locked=True)
                if not job:
                    return False  # someone is changing it right now: look again on the next tick
                o = job.order
                if o.next_transition_at and o.next_transition_at <= due_by:
                    self._next(job)
                    s.flush()
                d = job.delivery
                if d and d.step == "SEARCHING" and d.next_transition_at and d.next_transition_at <= due_by:
                    self._find_rider(job)
                s.flush()
                job.card = self.ctx.orders.card(s, o)
        except Exception:
            log.exception("order %s couldn’t move on", order_id)
            self._try_later(order_id, due_by)
            return False
        self._tell(job)
        return True

    def _try_later(self, order_id: str, due_by: datetime) -> None:
        """An order that fails every time would otherwise be tried every second, and keep its place among the 50 looked at first."""
        later = due_by + TRY_AGAIN
        try:
            with self.ctx.db.tx() as s:
                s.execute(update(Order).where(Order.id == order_id, Order.next_transition_at <= due_by).values(next_transition_at=later))
                s.execute(update(Delivery).where(Delivery.order_id == order_id, Delivery.next_transition_at <= due_by).values(next_transition_at=later))
        except Exception:
            log.exception("order %s couldn’t be put off either", order_id)

    def _next(self, job: Job) -> None:
        o = job.order
        if o.status == "PLACED":
            if o.kitchen == "partner":
                self._cancel(job, SYSTEM, "NO_ANSWER")
            else:
                self._accept(job, SIMULATOR)
        elif o.status == "ACCEPTED":
            self._start_cooking(job, SIMULATOR if o.kitchen == "simulated" else SYSTEM)
        elif o.status == "PREPARING":
            if not o.ready_at:
                self._ready(job, SIMULATOR)
            if self._delivery_simulated(job):
                self._pick_up(job, SIMULATOR)
        elif o.status == "OUT_FOR_DELIVERY" and self._delivery_simulated(job):
            self._deliver(job, SIMULATOR)
        else:
            o.next_transition_at = None  # waits for a person


def _code() -> str:
    return f"{secrets.randbelow(10_000):04d}"


def _words(status: str) -> str:
    return status.lower().replace("_", " ")


def _expect(order: Order, *statuses: str) -> None:
    if order.status not in statuses:
        raise TwiggyError("ORDER_MOVED_ON", f"This order is already {_words(order.status)}.")


def withdraw_rider(s: Session, rider_id: str) -> None:
    """When a rider goes offline: their open offer goes to the next one."""
    now = utcnow()
    open_offer = select(DeliveryOffer.order_id).where(DeliveryOffer.rider_id == rider_id, DeliveryOffer.state == "open")
    s.execute(update(Delivery).where(Delivery.order_id.in_(open_offer), Delivery.step == "SEARCHING").values(next_transition_at=now))
