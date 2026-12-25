import hashlib
import secrets
from datetime import datetime, timedelta, timezone

# 32 characters without look-alikes (no I, O, 0, 1).
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# A fixed offset instead of ZoneInfo, which needs an extra package on Windows. India has no DST.
IST = timezone(timedelta(hours=5, minutes=30))


def random_id(prefix: str, length: int = 12) -> str:
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(length))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def clock(value: datetime) -> str:
    """India time such as "7:05 pm"."""
    local = value.astimezone(IST)
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'am' if local.hour < 12 else 'pm'}"


def format_inr(amount: int) -> str:
    """Rupees with Indian digit grouping: ₹1,25,000."""
    digits = str(amount)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail])
