"""Run as python -m app.flows.detection.trial."""

import argparse
import os
import sqlite3

from app.flows.connectors.synthetic import SAMPLE, canonical, read_sample
from app.flows.detection.knowledge import SCOPE, ingest, lookup, reconcile
from app.flows.detection.schema import offline, postgres


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("up", "down"):
        commands.add_parser(name)
    for name in ("validate", "import"):
        commands.add_parser(name).add_argument("--fixture", default=SAMPLE)
    commands.add_parser("reconcile").add_argument("batch")
    query = commands.add_parser("query")
    query.add_argument("number")
    query.add_argument("snapshot")
    args = parser.parse_args()
    try:
        if os.getenv("FLOWS_ENV") != "dev":
            raise PermissionError
        with offline() if args.action == "validate" else postgres() as db:
            if args.action in ("up", "down"):
                db.migrate(args.action)
                result = {"migration": args.action}
            elif args.action in ("validate", "import"):
                result = ingest(db, read_sample(args.fixture), SCOPE)
            else:
                with db.atomic():
                    db.check()
                    result = reconcile(db, args.batch) if args.action == "reconcile" else lookup(db, SCOPE, args.number, args.snapshot)
        print(canonical(result))
        return 0 if result.get("complete", True) and result.get("status") != "unavailable" else 2
    except (KeyError, ValueError, PermissionError, OSError) as error:
        print(canonical(dict(status="rejected", error=type(error).__name__)))
        return 2
    except (RuntimeError, ImportError, sqlite3.Error) as error:
        print(canonical(dict(status="unavailable", error=str(error))))
        return 3
    except Exception as error:
        # Driver diagnostics can include credentials, statements and source text.
        print(canonical(dict(status="unavailable", operation=args.action, error=type(error).__name__, sqlstate=getattr(error, "sqlstate", None))))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
