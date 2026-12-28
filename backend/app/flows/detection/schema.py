"""Explicit, transactional revision 1 for the isolated K1A rehearsal."""

import os
import sqlite3
from contextlib import contextmanager

DDL = """
CREATE TABLE revision (version integer PRIMARY KEY CHECK(version=1), domain text NOT NULL CHECK(domain='synthetic'));
INSERT INTO revision VALUES(1,'synthetic');
CREATE TABLE standard (number text PRIMARY KEY);
CREATE TABLE edition (
    code text PRIMARY KEY, number text NOT NULL REFERENCES standard,
    year integer NOT NULL, amendment text NOT NULL, base_code text REFERENCES edition,
    UNIQUE(number, year, amendment),
    CHECK ((amendment='') = (base_code IS NULL))
);
CREATE TABLE document (id text PRIMARY KEY, code text NOT NULL REFERENCES edition, original_hash text NOT NULL);
CREATE TABLE block (
    id text PRIMARY KEY, document_id text NOT NULL REFERENCES document,
    line_start integer NOT NULL CHECK(line_start>0), page integer, precision_kind text NOT NULL, body text NOT NULL
);
CREATE TABLE structured_row (id text PRIMARY KEY, code text NOT NULL REFERENCES edition, raw_fields text NOT NULL);
CREATE TABLE source_record (
    id text PRIMARY KEY, source_system text NOT NULL, source_key text NOT NULL, source_version text NOT NULL,
    raw_hash text NOT NULL, original_number text NOT NULL, code text NOT NULL, specialty text NOT NULL,
    kind text NOT NULL, publication text NOT NULL, institution text NOT NULL, grant_ref text NOT NULL,
    UNIQUE(source_system,source_key,source_version,raw_hash)
);
CREATE TABLE mapping (
    source_id text NOT NULL REFERENCES source_record, code text NOT NULL REFERENCES edition,
    block_id text REFERENCES block, row_id text REFERENCES structured_row,
    PRIMARY KEY(source_id,code), CHECK(block_id IS NOT NULL OR row_id IS NOT NULL)
);
CREATE TABLE batch (id text PRIMARY KEY, input_hash text NOT NULL, record_count integer NOT NULL);
CREATE TABLE outcome (
    batch_id text REFERENCES batch, position integer, source_id text NOT NULL REFERENCES source_record,
    state text NOT NULL CHECK(state IN ('imported','reused','isolated','outside')),
    PRIMARY KEY(batch_id,position)
);
CREATE TABLE exception_record (
    batch_id text, position integer, reason text NOT NULL, PRIMARY KEY(batch_id,position),
    FOREIGN KEY(batch_id,position) REFERENCES outcome
);
CREATE TABLE snapshot (
    id text PRIMARY KEY, batch_id text UNIQUE NOT NULL REFERENCES batch, previous_id text REFERENCES snapshot,
    schema_version integer NOT NULL REFERENCES revision, visibility text NOT NULL, status text NOT NULL CHECK(status='trial'),
    registry_version text NOT NULL, body_version text NOT NULL, structured_version text NOT NULL,
    indexes text NOT NULL, model text NOT NULL, rules text NOT NULL
);
CREATE TABLE member (
    snapshot_id text REFERENCES snapshot, source_id text, code text,
    PRIMARY KEY(snapshot_id,source_id,code), FOREIGN KEY(source_id,code) REFERENCES mapping
);
CREATE INDEX by_code ON member(snapshot_id,code);
CREATE TABLE active (domain text PRIMARY KEY CHECK(domain='synthetic'), snapshot_id text NOT NULL REFERENCES snapshot);
"""
TABLES = ("active member snapshot exception_record outcome batch mapping source_record structured_row block document edition standard revision").split()


class Store:
    def __init__(self, connection):
        self.conn = connection
        self.memory = isinstance(connection, sqlite3.Connection)

    def sql(self, statement, *args):
        return self.conn.execute(statement if self.memory else statement.replace("?", "%s"), args)

    @contextmanager
    def atomic(self):
        if self.memory:
            with self.conn:
                self.sql("BEGIN")
                yield
        else:
            with self.conn.transaction():
                self.sql("SET LOCAL search_path TO flows_knowledge, pg_catalog")
                if not self.sql("SELECT pg_try_advisory_xact_lock(174201)").fetchone()[0]:
                    raise RuntimeError("knowledge store busy")
                yield

    def check(self):
        if self.sql("SELECT version, domain FROM revision").fetchall() != [(1, "synthetic")]:
            raise RuntimeError("unknown knowledge revision")
        for table in TABLES:
            self.sql(f"SELECT 1 FROM {table} LIMIT 0")

    def migrate(self, direction):
        with self.atomic():
            exists = self.sql("SELECT 1 FROM sqlite_master WHERE name='revision'" if self.memory else "SELECT 1 FROM pg_namespace WHERE nspname='flows_knowledge'").fetchone()
            if exists:
                self.check()
            if direction == "up" and not exists:
                if not self.memory:
                    self.sql("CREATE SCHEMA flows_knowledge")
                for statement in DDL.split(";"):
                    if statement.strip():
                        self.sql(statement)
                self.check()
            elif direction == "down" and exists:
                if any(self.sql(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in TABLES if table != "revision"):
                    raise RuntimeError("nonempty schema: downgrade refused")
                for table in TABLES:
                    self.sql(f"DROP TABLE {table}")
                if not self.memory:
                    self.sql("DROP SCHEMA flows_knowledge RESTRICT")


@contextmanager
def offline():
    with closing_connection(sqlite3.connect(":memory:")) as db:
        db.sql("PRAGMA foreign_keys=ON")
        db.migrate("up")
        yield db


@contextmanager
def closing_connection(conn):
    try:
        yield Store(conn)
    finally:
        conn.close()


@contextmanager
def postgres():
    if os.environ.get("FLOWS_ENV") != "dev":
        raise PermissionError("requires dev")
    import psycopg

    with psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=int(os.environ["K1A_PORT"]),
        dbname="flows_dev_synthetic",
        user="k1a",
        password=os.environ["K1A_PASSWORD"],
        connect_timeout=4,
        autocommit=True,
        options="-c search_path=pg_catalog -c statement_timeout=10000",
    ) as conn:
        target = conn.execute("""SELECT current_database(), current_user, rolsuper, rolcreatedb, rolcreaterole,
                                shobj_description(d.oid,'pg_database')
                                FROM pg_database d JOIN pg_roles ON rolname=current_user WHERE datname=current_database()""").fetchone()
        if target != ("flows_dev_synthetic", "k1a", False, False, False, "flows/dev/K1A/synthetic"):
            raise PermissionError("wrong rehearsal target")
        yield Store(conn)
