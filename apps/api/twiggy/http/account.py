"""Sign-up, sign-in, profile and access tokens (M1)."""

from math import floor, isfinite
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, model_validator

from ..domain import leaving, sessions, tokens, users
from ..domain.context import Context
from ..errors import TwiggyError
from ..policy import city_of, diet_of, split_allergies
from ..schemas import AccessToken, City, Diet, Profile, ProfilePatch
from ..util import random_id
from .auth import DEVICE_COOKIE, SESSION_COOKIE, Caller, Ctx, RateLimit, UserId, WebUserId, current_caller, issue_session, known_device, session_id

router = APIRouter(prefix="/api", tags=["account"])
sign_in_limit = Depends(RateLimit(20))
sign_up_limit = Depends(RateLimit(20, a_day=1_000))
# Higher, so an automated test suite can create a user per case.
eval_limit = Depends(RateLimit(120, a_day=5_000))
password_tries = RateLimit(10)  # per account, wherever the tries come from
TEST_LOGIN = "demo@example.com"  # its password is in the README


class Signup(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    password: str = Field(min_length=10, max_length=200)


class NewPassword(BaseModel):
    current: str = Field("", max_length=200)
    new: str = Field(min_length=10, max_length=200)


class Goodbye(BaseModel):
    password: str = Field("", max_length=200)


class Security(BaseModel):
    has_password: bool  # an account made with Google has none until one is set
    browsers: int  # signed in now, this one included


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class EvalProfile(BaseModel):
    diet: Annotated[Diet, BeforeValidator(lambda v: diet_of(v) or v)] = "veg"
    allergens: Annotated[list[str], BeforeValidator(lambda v: v.split(",") if isinstance(v, str) else v)] = Field(default=[], max_length=10)
    city: Annotated[City, BeforeValidator(lambda v: city_of(v) or v)] = "Bengaluru"
    # Whole rupees. Paise are dropped, never rounded up, so the budget can't become more than what was sent.
    budget: Annotated[int, BeforeValidator(lambda v: floor(v) if isinstance(v, float) and isfinite(v) else v)] = Field(500, gt=0, le=100_000)

    @model_validator(mode="before")
    @classmethod
    def _null_is_left_out(cls, sent: Any) -> Any:
        return {k: v for k, v in sent.items() if v is not None} if isinstance(sent, dict) else sent


class TokenResponse(BaseModel):
    token: str


class EvalToken(TokenResponse):
    unchecked_allergens: list[str] = []


class NewToken(BaseModel):
    label: str = Field(max_length=40)


class CreatedToken(TokenResponse):
    meta: AccessToken


@router.post("/auth/signup", status_code=201, response_model=Profile, dependencies=[sign_up_limit])
def signup(body: Signup, ctx: Ctx, response: Response):
    with ctx.db.tx() as s:
        user = users.create_user(s, name=body.name, email=body.email, password=body.password)
    issue_session(ctx, response, user.id, user.email)
    return users.to_profile(user)


@router.post("/auth/login", response_model=Profile, dependencies=[sign_in_limit])
def login(body: Login, ctx: Ctx, request: Request, response: Response):
    email = body.email.strip().lower()
    password_tries.count(ctx.config, known_device(request, ctx.config, email) or email, password_tries.limit)
    with ctx.db.read() as s:
        user = users.check_password(s, body.email, body.password)
    issue_session(ctx, response, user.id, user.email)
    return users.to_profile(user)


@router.post("/auth/logout")
def logout(ctx: Ctx, request: Request, response: Response):
    if sid := session_id(request, ctx.config):
        with ctx.db.tx() as s:
            sessions.end(s, sid)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/eval/token", status_code=201, response_model=EvalToken, response_model_exclude_defaults=True, dependencies=[eval_limit])
def eval_token(ctx: Ctx, body: EvalProfile | None = None):
    """Creates a fresh, isolated user with the given profile and returns its MCP bearer token."""
    if not ctx.config.eval_token_enabled:
        raise TwiggyError("NOT_FOUND", "Not enabled.")
    p = body or EvalProfile()
    allergens, other = split_allergies(p.allergens)
    with ctx.db.tx() as s:
        user = users.create_user(
            s, name="Eval user", email=f"{random_id('eval+', 16)}@eval.twiggy.local", password=None, diet=p.diet,
            allergens=allergens, other_allergies=other, city=p.city, budget_inr=p.budget, onboarded=True, is_eval=True,
        )
        # Restaurants don't list these. Only dishes that are usually made with them can be left out.
        return {"token": tokens.create_token(s, user.id, "eval")["token"], "unchecked_allergens": other}


@router.get("/me", response_model=Profile)
def me(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        return users.to_profile(users.get_user(s, user_id))


@router.patch("/me", response_model=Profile)
def edit_me(body: ProfilePatch, ctx: Ctx, caller: Annotated[Caller, Depends(current_caller)]):
    user_id = caller.user_id
    with ctx.db.tx() as s:
        if caller.via == "token":
            users.assert_no_looser(users.get_user(s, user_id), body)
        return users.to_profile(users.update_profile(s, user_id, body))


@router.get("/me/security", response_model=Security)
def security(ctx: Ctx, user_id: WebUserId):
    with ctx.db.read() as s:
        return {"has_password": users.get_user(s, user_id).password_hash is not None, "browsers": sessions.count(s, user_id)}


def assert_not_shared(ctx: Context, user_id: str) -> None:
    """Everyone knows the password of the test login, so nobody may take the account away from the others."""
    with ctx.db.read() as s:
        if users.get_user(s, user_id).email == TEST_LOGIN:
            raise TwiggyError("FORBIDDEN", "This is the test login that everyone shares, so its password and account can’t be changed.", "Create your own account to try this.")


@router.put("/me/password")
def new_password(body: NewPassword, ctx: Ctx, request: Request, user_id: WebUserId):
    """Whoever knew the old password is signed out everywhere, except here."""
    assert_not_shared(ctx, user_id)
    password_tries.count(ctx.config, f"own {user_id}", password_tries.limit)
    with ctx.db.tx() as s:
        users.change_password(s, user_id, body.current, body.new)
        sessions.end_all(s, user_id, but=session_id(request, ctx.config))
    return {"ok": True}


@router.post("/me/sign-out-others")
def sign_out_others(ctx: Ctx, request: Request, user_id: WebUserId):
    with ctx.db.tx() as s:
        sessions.end_all(s, user_id, but=session_id(request, ctx.config))
    return {"ok": True}


@router.delete("/me")
def delete_me(body: Goodbye, ctx: Ctx, response: Response, user_id: WebUserId):
    assert_not_shared(ctx, user_id)
    password_tries.count(ctx.config, f"own {user_id}", password_tries.limit)
    leaving.delete_account(ctx, user_id, body.password)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(DEVICE_COOKIE, path="/")
    return {"ok": True}


@router.get("/tokens", response_model=list[AccessToken])
def my_tokens(ctx: Ctx, user_id: WebUserId):
    with ctx.db.read() as s:
        return tokens.list_tokens(s, user_id)


@router.post("/tokens", status_code=201, response_model=CreatedToken)
def new_token(body: NewToken, ctx: Ctx, user_id: WebUserId):
    with ctx.db.tx() as s:
        return tokens.create_token(s, user_id, body.label, tokens.GOOD_FOR)


@router.delete("/tokens/{token_id}")
def delete_token(token_id: str, ctx: Ctx, user_id: WebUserId):
    with ctx.db.tx() as s:
        tokens.revoke_token(s, user_id, token_id)
    return {"ok": True}
