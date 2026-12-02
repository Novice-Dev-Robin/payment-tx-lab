#!/bin/sh
set -eu
# This hook runs only on a newly initialized, isolated PostgreSQL volume.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=ON_ERROR_STOP=1 \
  --set=app_password="$APP_DB_PASSWORD" --set=migrator_password="$MIGRATOR_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE payment_lab_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'migrator_password') \gexec
SELECT format('CREATE ROLE payment_lab_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_password') \gexec
ALTER DATABASE payment_lab_test OWNER TO payment_lab_migrator;
REVOKE ALL ON DATABASE payment_lab_test FROM PUBLIC;
GRANT CONNECT ON DATABASE payment_lab_test TO payment_lab_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO payment_lab_app;
SQL

