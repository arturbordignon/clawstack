"""Drop and recreate a throwaway database for end-to-end tests.

Usage: python scripts/reset_test_database.py postgresql://user:pass@host:port/name

Refuses database names that do not end in ``_test`` or ``_e2e``.
"""

import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    url = make_url(sys.argv[1])
    name = url.database or ""
    if not name.endswith(("_test", "_e2e")):
        print(f"Refusing to reset {name!r}: name must end in _test or _e2e", file=sys.stderr)
        return 2
    admin = url.set(drivername="postgresql", database="postgres")
    with psycopg.connect(admin.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    print(f"Reset database {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
