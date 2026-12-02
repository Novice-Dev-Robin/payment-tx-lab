#!/bin/sh
set -eu
# Execute after Flyway with the schema owner. Never grant runtime access to Flyway history.
psql --set=ON_ERROR_STOP=1 <<'SQL'
GRANT SELECT, INSERT, UPDATE, DELETE ON wallets, payments, transfers, payment_attempts TO payment_lab_app;
SQL

