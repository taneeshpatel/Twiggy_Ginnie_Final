"""Group orders (bonus): a shared link, per-person lines, host-only checkout."""

from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel, Field

from ..schemas import DishId, GroupMenu, GroupView
from .auth import Ctx, UserId

router = APIRouter(prefix="/api/groups", tags=["group orders"])
GroupId = Annotated[str, Path(pattern=r"^grp_[A-Za-z0-9]{6,40}$")]


class Invite(BaseModel):
    group_id: str
    invite_token: str
    expires_at: str


class Join(BaseModel):
    invite_token: str = Field(min_length=10, max_length=80)


class LineQuantity(BaseModel):
    quantity: int = Field(ge=0, le=50)


@router.post("", status_code=201, response_model=Invite)
def create(ctx: Ctx, user_id: UserId):
    return ctx.groups.create(user_id)


@router.post("/join", response_model=GroupView)
def join(body: Join, ctx: Ctx, user_id: UserId):
    return ctx.groups.join(user_id, body.invite_token)


@router.get("/{group_id}", response_model=GroupView)
def view(group_id: GroupId, ctx: Ctx, user_id: UserId):
    return ctx.groups.view(user_id, group_id)


@router.get("/{group_id}/menu", response_model=GroupMenu)
def menu(group_id: GroupId, ctx: Ctx, user_id: UserId):
    return ctx.groups.menu(user_id, group_id)


@router.put("/{group_id}/lines/{dish_id}", response_model=GroupView)
def set_line(group_id: GroupId, dish_id: DishId, body: LineQuantity, ctx: Ctx, user_id: UserId):
    return ctx.groups.set_line(user_id, group_id, dish_id, body.quantity)


@router.delete("/{group_id}", status_code=204)
def stop(group_id: GroupId, ctx: Ctx, user_id: UserId):
    ctx.groups.stop(user_id, group_id)


@router.delete("/{group_id}/members/me", status_code=204)
def leave(group_id: GroupId, ctx: Ctx, user_id: UserId):
    ctx.groups.leave(user_id, group_id)


@router.delete("/{group_id}/members/{member}", response_model=GroupView)
def remove(group_id: GroupId, member: Annotated[str, Path(pattern=r"^[0-9a-f]{12}$")], ctx: Ctx, user_id: UserId):
    return ctx.groups.remove(user_id, group_id, member)
