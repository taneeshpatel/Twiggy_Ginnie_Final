"""Makes an account an admin: python -m twiggy.make_admin you@example.com"""

import sys

from .config import load_config
from .db import Database
from .domain.roles import make_admin
from .errors import TwiggyError


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m twiggy.make_admin you@example.com")
    database = Database(load_config().database_url)
    database.migrate()
    try:
        with database.tx() as s:
            name = make_admin(s, sys.argv[1])
    except TwiggyError as e:
        sys.exit(f"{e.message} {e.hint or ''}")
    print(f"{name} is now an admin of Twiggy, in the {database.label}.")


if __name__ == "__main__":
    main()
