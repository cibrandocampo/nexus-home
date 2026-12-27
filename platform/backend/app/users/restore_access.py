"""Lets an administrator who cannot sign in back in, with a password. From the server:

python -m app.users.restore_access <email>
"""

import argparse
import asyncio
import sys

from app.core.db import get_engine, get_sessionmaker
from app.users import accounts
from app.users.password_link import link_path


async def _main(email: str) -> str | None:
    """The path of the link to set the password; None if no administrator has that email."""
    import app.models  # noqa: F401 - every table, for the foreign keys

    try:
        async with get_sessionmaker()() as db:
            user = await accounts.restore_administrator(db, email)
            return link_path(user) if user else None
    finally:
        await get_engine().dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.users.restore_access")
    parser.add_argument("email")
    path = asyncio.run(_main(parser.parse_args(argv).email))
    if path is None:
        sys.exit("No administrator has that email.")
    print("Signing in with a password is on. Open this on the platform's address, within 3 days:")
    print(path)


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    main()
