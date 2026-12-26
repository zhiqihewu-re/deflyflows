#!/bin/sh
set -eu
# Runs on the first initialization of a fresh PostgreSQL volume only.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set ON_ERROR_STOP=1 <<'SQL'
\getenv role FLOWS_DB_ROLE
\getenv pass FLOWS_APP_PASSWORD
\getenv db POSTGRES_DB
CREATE ROLE :"role" LOGIN PASSWORD :'pass' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT CONNECT, TEMPORARY ON DATABASE :"db" TO :"role";
GRANT USAGE, CREATE ON SCHEMA public TO :"role";
SQL
