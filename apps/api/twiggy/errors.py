"""Typed errors shared by REST, MCP and the agent. Codes match packages/contracts/src/errors.ts."""

STATUS = {
    "UNAUTHENTICATED": 401,
    "BAD_CREDENTIALS": 401,
    "FORBIDDEN": 403,
    "NOT_A_MEMBER": 403,
    "NOT_FOUND": 404,
    "INVITE_INVALID": 404,
    "VALIDATION": 400,
    "EMAIL_TAKEN": 409,
    "CART_CONFLICT": 409,
    "GROUP_LOCKED": 409,
    "CONFIRMATION_INVALID": 409,
    "CONFIRMATION_STALE": 409,
    "NOT_CANCELLABLE": 409,
    "ORDER_MOVED_ON": 409,
    "NOT_READY": 409,
    "ALREADY_DONE": 409,
    "OFFER_GONE": 410,
    "WRONG_CODE": 422,
    "CONFIRMATION_EXPIRED": 410,
    "INVITE_EXPIRED": 410,
    "SECOND_APPROVAL_REQUIRED": 428,
    "RATE_LIMITED": 429,
    "DIET_VIOLATION": 422,
    "ALLERGEN_VIOLATION": 422,
    "RESTAURANT_CLOSED": 422,
    "DISH_UNAVAILABLE": 422,
    "OTHER_CITY": 422,
    "CART_EMPTY": 422,
    "OVER_LIMIT": 422,
    "TOO_SLOW": 422,
    "UNAVAILABLE": 503,
}


class TwiggyError(Exception):
    def __init__(self, code: str, message: str, hint: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint

    @property
    def status(self) -> int:
        return STATUS.get(self.code, 422)

    def body(self) -> dict:
        out = {"error": self.code, "message": self.message}
        if self.hint:
            out["hint"] = self.hint
        return out
