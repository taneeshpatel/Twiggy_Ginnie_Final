"""Request and response shapes. They mirror packages/contracts/src/schemas.ts, which the web app uses."""

from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, Field, StringConstraints

City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
VegType = Literal["veg", "egg", "nonveg"]
Allergen = Literal["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"]
Cuisine = Literal["South Indian", "North Indian", "Chinese", "Street Food", "Healthy", "Seafood", "Biryani", "Desserts"]
OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
Half = Literal["partner", "simulated"]
DeliveryStep = Literal["SEARCHING", "ASSIGNED", "AT_RESTAURANT", "PICKED_UP", "DELIVERED", "CANCELLED"]
Vehicle = Literal["Bicycle", "Scooter", "Motorbike"]
RejectReason = Literal["BUSY", "ITEM_OUT", "CLOSING", "KITCHEN_PROBLEM"]
BlockedReason = Literal["DIET", "ALLERGEN", "RESTAURANT_CLOSED", "SOLD_OUT", "OTHER_CITY", "OVER_BUDGET", "TOO_SLOW"]

ALLERGENS: tuple[str, ...] = get_args(Allergen)
CUISINES: tuple[str, ...] = get_args(Cuisine)

DishId = Annotated[str, Field(pattern=r"^D\d{4}$")]
RestaurantId = Annotated[str, Field(pattern=r"^R\d{3}$")]
Positive = Annotated[int, Field(gt=0)]
Spice = Annotated[int, Field(ge=0, le=5)]


# ---------- profile ----------


class Address(BaseModel):
    label: str = Field(max_length=40)
    line: str = Field(max_length=200)
    city: City
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


# A word or two, such as "sesame". No digits or signs, because it is shown to a model.
OtherAllergy = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[^\W\d_]+(?:[ '-][^\W\d_]+){0,2}$", max_length=30)]


MAX_OTHER_ALLERGIES = 20


class PublicProfile(BaseModel):
    """What an assistant sees: everything except the email."""

    user_id: str
    name: str
    diet: Diet
    allergens: list[Allergen]
    other_allergies: list[str] = []  # no restaurant lists these, so they can't be checked for certain
    budget_inr: int
    address: Address
    onboarded: bool


class Profile(PublicProfile):
    email: str


class ProfilePatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    diet: Diet | None = None
    allergens: list[Allergen] | None = None
    other_allergies: Annotated[list[OtherAllergy], Field(max_length=MAX_OTHER_ALLERGIES)] | None = None
    budget_inr: Annotated[int, Field(gt=0, le=1_000_000)] | None = None
    address: Address | None = None
    onboarded: bool | None = None


class SessionConstraints(BaseModel):
    """Limits stated in a conversation. They can only make the profile stricter."""

    diet: Diet | None = None
    exclude_allergens: list[Allergen] | None = None
    other_allergies: Annotated[list[OtherAllergy], Field(max_length=MAX_OTHER_ALLERGIES)] | None = None
    max_total_inr: Positive | None = None
    max_eta_minutes: Positive | None = None


# ---------- catalogue ----------


class PublicRestaurant(BaseModel):
    """A restaurant without the seller's prose, which can carry injected instructions."""

    restaurant_id: str
    name: str
    city: City
    cuisine: Cuisine
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    distance_km: float
    travel_minutes: int


class RestaurantCard(PublicRestaurant):
    description: str
    description_flagged: bool


class DishCard(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen]
    price_inr: int
    prep_minutes: int
    eta_minutes: int
    rating: float
    allowed_for_you: bool
    blocked_reasons: list[BlockedReason]


class SearchFilters(BaseModel):
    query: Annotated[str, Field(max_length=80)] | None = None
    without: Annotated[list[str], Field(max_length=60)] | None = None
    city: City | None = None
    cuisine: Cuisine | None = None
    veg_only: bool | None = None
    max_price_inr: Positive | None = None
    min_rating: Annotated[float, Field(ge=0, le=5)] | None = None
    max_eta_minutes: Positive | None = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    open_only: bool | None = None
    constraints: SessionConstraints | None = None
    limit: Annotated[int, Field(ge=1, le=50)] | None = None


class Excluded(BaseModel):
    diet: int
    allergen: int
    closed: int
    other: int


class SearchResult(BaseModel):
    restaurant: RestaurantCard
    matching_dishes: list[DishCard]


class SearchResponse(BaseModel):
    results: list[SearchResult]
    excluded: Excluded


class Menu(BaseModel):
    restaurant: RestaurantCard
    dishes: list[DishCard]


class StorefrontRestaurant(Menu):
    lat: float
    lng: float


class Storefront(BaseModel):
    """Every restaurant and dish of one city, so the website can browse, search and filter without a call per keystroke."""

    city: City
    restaurants: list[StorefrontRestaurant]


# ---------- saved addresses, ratings ----------


class NewAddress(Address):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    line: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SavedAddress(Address):
    id: str
    current: bool


class NewRating(BaseModel):
    stars: Annotated[int, Field(ge=1, le=5)]
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class Rating(NewRating):
    order_id: str


# ---------- cart, preview, orders ----------


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price_inr: int
    line_total_inr: int
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen]
    prep_minutes: int


class CartIssue(BaseModel):
    code: str
    dish_id: str | None = None
    message: str


class CartRestaurant(BaseModel):
    restaurant_id: str
    name: str
    is_open: bool


class Cart(BaseModel):
    restaurant: CartRestaurant | None
    items: list[CartLine]
    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int
    eta_minutes: int | None
    cart_version: int
    issues: list[CartIssue]


class Check(BaseModel):
    label: str
    ok: bool


class Preview(BaseModel):
    confirmation_id: str
    expires_at: str
    cart: Cart
    address: Address
    checks: list[Check]
    warnings: list[str]
    approvals_required: Literal[1, 2]
    approvals_received: int
    over_budget: bool


class OrderEvent(BaseModel):
    status: OrderStatus
    at: str


class OrderRestaurant(BaseModel):
    restaurant_id: str
    name: str


class Order(BaseModel):
    order_id: str
    restaurant: OrderRestaurant
    items: list[CartLine]
    total_inr: int
    address: Address
    status: OrderStatus
    events: list[OrderEvent]
    placed_at: str
    eta_minutes: int
    arrives_by: str
    demo_speed: bool  # simulated and sped up, so it arrives long before arrives_by
    cancellable: bool


class OrderStep(BaseModel):
    step: str
    at: str


class RiderOnTheWay(BaseModel):
    name: str
    vehicle: Vehicle
    lat: float | None
    lng: float | None
    seen_at: str | None


class OrderLive(BaseModel):
    """Who is behind each half of an order, and the steps between the official statuses."""

    kitchen: Half
    delivery: Half | None
    delivery_step: DeliveryStep | None
    cook_minutes: int | None
    ready_at: str | None
    kitchen_note: str
    cancel_reason: str | None
    delivery_code: str | None
    rider: RiderOnTheWay | None
    steps: list[OrderStep]


class TrackedOrder(Order):
    """What the website gets. MCP clients get the plain Order."""

    live: OrderLive


class Usual(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    times: int
    last_ordered_at: str
    allowed_for_you: bool


TasteKind = Literal["like", "dislike", "spice"]


class Taste(BaseModel):
    """Something the user told Genie about what they like. `value` is a food, or mild, medium or hot."""

    kind: TasteKind
    value: str


class AccessToken(BaseModel):
    id: str
    label: str
    prefix: str
    created_at: str
    last_used_at: str | None
    expires_at: str | None = None


# ---------- group orders ----------


class GroupLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    line_total_inr: int
    added_by: str
    member: str  # tells two people with the same first name apart
    mine: bool


class GroupShare(BaseModel):
    member: str
    name: str
    total_inr: int
    mine: bool
    is_host: bool


class GroupView(BaseModel):
    group_id: str
    is_host: bool
    host_name: str
    expires_at: str
    open: bool
    restaurant: CartRestaurant | None
    lines: list[GroupLine]
    split: list[GroupShare]
    total_inr: int
    cart_version: int
    members: int


class GroupMenu(BaseModel):
    restaurant: PublicRestaurant | None
    dishes: list[DishCard]


# ---------- restaurants, riders and admins ----------


class MyRestaurant(BaseModel):
    restaurant_id: str
    name: str
    city: City
    role: Literal["owner", "staff"]
    is_open: bool


class MyRider(BaseModel):
    city: City
    vehicle: Vehicle
    is_online: bool


class MyApplication(BaseModel):
    id: str
    kind: Literal["restaurant", "rider"]
    status: Literal["pending", "approved", "rejected"]
    title: str
    reply: str
    created_at: str


class Roles(BaseModel):
    is_admin: bool
    restaurants: list[MyRestaurant]
    rider: MyRider | None
    application: MyApplication | None
    team_code: str  # what someone tells a restaurant's owner to be added to the team


class ApplicationForAdmin(MyApplication):
    name: str
    email: str
    email_confirmed: bool  # by Google. Anyone can type any address when they sign up with a password
    message: str


class RunningRestaurant(BaseModel):
    """A restaurant that a partner runs, as the admin sees it."""

    restaurant_id: str
    name: str
    city: City
    is_open: bool
    owner: str
    owner_email: str
    team: int


class KitchenItem(BaseModel):
    name: str
    quantity: int
    veg_type: VegType


class KitchenOrder(BaseModel):
    """What a restaurant sees: a first name and the dishes, never the address."""

    order_id: str
    customer: str
    items: list[KitchenItem]
    total_inr: int
    note: str
    status: OrderStatus
    kitchen: Half
    placed_at: str
    answer_by: str | None
    cook_minutes: int | None
    cooking_since: str | None
    ready_at: str | None
    ended_at: str | None
    cancel_reason: str | None
    delivery: Half | None
    delivery_step: DeliveryStep | None
    rider: str | None
    pickup_code: str | None


class KitchenBoard(BaseModel):
    restaurant: MyRestaurant
    riders_online: int
    orders: list[KitchenOrder]


class KitchenDish(BaseModel):
    dish_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen]
    price_inr: int
    prep_minutes: int
    sold_out: bool
    added_by_partner: bool


DishName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60, pattern=r"^[\w ()&',.\-+/]+$")]
Price = Annotated[int, Field(ge=1, le=10_000)]
Prep = Annotated[int, Field(ge=1, le=90)]


class NewDish(BaseModel):
    name: DishName
    veg_type: VegType
    jain_friendly: bool = False
    spice_level: Spice
    allergens: list[Allergen]
    allergens_declared: Literal[True]  # an empty list must be a decision, not something forgotten
    price_inr: Price
    prep_minutes: Prep


class DishEdit(BaseModel):
    price_inr: Price | None = None
    prep_minutes: Prep | None = None
    allergens: list[Allergen] | None = None
    sold_out: bool | None = None


Hours = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")]


class TeamMember(BaseModel):
    user_id: str
    name: str
    email: str
    role: Literal["owner", "staff"]


class KitchenDetails(BaseModel):
    restaurant: MyRestaurant
    cuisine: Cuisine
    open_hours: str
    description: str
    description_shown: str
    team: list[TeamMember]


class DetailsEdit(BaseModel):
    open_hours: Hours | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class NewRestaurant(BaseModel):
    name: DishName
    city: City
    cuisine: Cuisine
    open_hours: Hours
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Place(BaseModel):
    name: str
    lat: float
    lng: float


class Offer(BaseModel):
    """Enough to decide. The address comes only after taking the job."""

    order_id: str
    restaurant: Place
    to_restaurant_km: float | None
    trip_km: float
    items: int
    cash_inr: int
    expires_at: str


class RiderJob(BaseModel):
    order_id: str
    step: DeliveryStep
    restaurant: Place
    customer: str
    address: Address
    items: list[KitchenItem]
    cash_inr: int
    pickup_code: str
    food_ready: bool
    problem: str


class PastJob(BaseModel):
    order_id: str
    restaurant: str
    delivered_at: str
    cash_inr: int


class RiderScreen(MyRider):
    offer: Offer | None
    job: RiderJob | None
    history: list[PastJob]


class LiveOrder(BaseModel):
    order_id: str
    restaurant: str
    city: City
    customer: str
    status: OrderStatus
    kitchen: Half
    delivery: Half | None
    delivery_step: DeliveryStep | None
    rider: str | None
    food_ready: bool
    placed_at: str
    stuck: str | None


class AdminRider(BaseModel):
    user_id: str
    name: str
    city: City
    vehicle: Vehicle
    is_online: bool
    busy: bool


JsonDict = dict[str, Any]
