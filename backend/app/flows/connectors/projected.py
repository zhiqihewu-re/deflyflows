"""K1B staging contract. Only the disposable synthetic projection is addressable."""

import os
from contextlib import contextmanager
from datetime import UTC, datetime

from app.flows.connectors.synthetic import canonical, digest

# Labels for synthetic projections, never interpolated as SQL identifiers.
CHANNELS = {
    "std.standard_version": "registry",
    "cement": "structured",
    "mineral_admixture": "structured",
    "municipal_engineering_materials": "structured",
    "metra_library_documents_v2": "body",
    "source": "original",
}


class Incomplete(Exception):
    def __init__(self, reason, phase, cursor, total):
        self.diagnostic = dict(synthetic=True, complete=False, reason=reason, phase=phase, last_key=cursor, expected=total, recovery="restart")
        super().__init__(reason)


@contextmanager
def reader():
    if os.getenv("FLOWS_ENV") != "dev" or os.getenv("K1B_TEST_PG") != "1":
        raise PermissionError("synthetic source only")
    import psycopg

    with psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=int(os.environ["K1A_PORT"]),
        dbname="flows_dev_synthetic",
        user="k1b_reader",
        password=os.environ["K1B_PASSWORD"],
        autocommit=True,
        connect_timeout=4,
        options="-c search_path=pg_catalog -c default_transaction_read_only=on -c statement_timeout=3000",
    ) as conn:
        target = conn.execute("""SELECT current_database(),current_user,rolsuper,rolcreatedb,rolcreaterole,
               shobj_description(d.oid,'pg_database'),current_setting('transaction_read_only'),
               has_table_privilege(current_user,'k1b_sample.assets','INSERT,UPDATE,DELETE,TRUNCATE')
               FROM pg_database d JOIN pg_roles ON rolname=current_user WHERE datname=current_database()""").fetchone()
        if target != ("flows_dev_synthetic", "k1b_reader", False, False, False, "flows/dev/K1A/synthetic", "on", False):
            raise PermissionError("wrong source")
        yield conn


@contextmanager
def projection():
    import psycopg

    try:
        with reader() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            where = """ FROM k1b_sample.assets WHERE institution='lab-a' AND grant_ref='synthetic-only' AND synthetic IS TRUE"""
            total = conn.execute("SELECT count(*)" + where).fetchone()[0]

            def page(cursor, limit):
                return conn.execute("SELECT sequence_id, payload" + where + " AND sequence_id>%s ORDER BY sequence_id LIMIT %s", (cursor, limit)).fetchall()

            yield total, page
    except psycopg.errors.QueryCanceled as exc:
        raise TimeoutError from exc
    except psycopg.OperationalError as exc:
        raise ConnectionError from exc


def extract(source=projection, page_size=128):
    """Recheck in a fresh snapshot. A failed attempt never yields a partial prefix."""
    if not 1 <= page_size <= 1000:
        raise ValueError("page size")
    stamps = []
    for phase in ("capture", "recheck"):
        total = None
        cursor = 0
        rows = []
        stamps.append(datetime.now(UTC).isoformat())
        try:
            with source() as (total, page):
                while True:
                    batch = page(cursor, page_size)
                    if not batch:
                        break
                    for key, item in batch:
                        if type(key) is not int or key <= cursor or len(batch) > page_size:
                            raise Incomplete("invalid_cursor", phase, cursor, total)
                        if not isinstance(item, dict) or item.get("synthetic") is not True or not isinstance(item.get("channel"), str) or item["channel"] not in CHANNELS:
                            raise Incomplete("invalid_projection", phase, cursor, total)
                        rows.append((key, item))
                        cursor = key
                if len(rows) != total:
                    raise Incomplete("count_changed", phase, cursor, total)
        except (TimeoutError, ConnectionError) as exc:
            raise Incomplete(type(exc).__name__, phase, cursor, total) from exc
        fingerprint = digest(canonical(rows).encode())
        if phase == "capture":
            baseline = fingerprint
        elif fingerprint != baseline:
            raise Incomplete("source_changed", phase, cursor, total)
    return [item for _, item in rows], dict(synthetic=True, source_hash=baseline, read_starts_utc=stamps, total=total)
