-- Read-only administrator inspection. Do not output password hashes.
SELECT jsonb_build_object(
  'server_version', current_setting('server_version'),
  'database', current_database(),
  'database_owner', (SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()),
  'max_connections', current_setting('max_connections')::integer,
  'shared_buffers', current_setting('shared_buffers'),
  'timezone', current_setting('TimeZone'),
  'password_encryption', current_setting('password_encryption'),
  'fsync', current_setting('fsync'),
  'synchronous_commit', current_setting('synchronous_commit'),
  'full_page_writes', current_setting('full_page_writes'),
  'hba_parse_errors', (SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL),
  'roles', (SELECT jsonb_agg(jsonb_build_object(
     'name', rolname, 'superuser', rolsuper, 'create_db', rolcreatedb,
     'create_role', rolcreaterole, 'replication', rolreplication, 'bypass_rls', rolbypassrls,
     'password_is_scram', rolpassword LIKE 'SCRAM-SHA-256$%') ORDER BY rolname)
     FROM pg_authid WHERE rolname IN ('payment_lab_app','payment_lab_migrator')),
  'tables', (SELECT jsonb_agg(jsonb_build_object(
     'name', tablename, 'owner', tableowner,
     'select', has_table_privilege('payment_lab_app', 'public.' || tablename, 'SELECT'),
     'insert', has_table_privilege('payment_lab_app', 'public.' || tablename, 'INSERT'),
     'update', has_table_privilege('payment_lab_app', 'public.' || tablename, 'UPDATE'),
     'delete', has_table_privilege('payment_lab_app', 'public.' || tablename, 'DELETE')) ORDER BY tablename)
     FROM pg_tables WHERE schemaname='public'),
  'runtime_schema_create', has_schema_privilege('payment_lab_app','public','CREATE'),
  'runtime_database_create', has_database_privilege('payment_lab_app',current_database(),'CREATE'),
  'runtime_database_temp', has_database_privilege('payment_lab_app',current_database(),'TEMP'),
  'migration_success_count', (SELECT count(*) FROM flyway_schema_history WHERE success AND version IS NOT NULL),
  'wallets', (SELECT count(*) FROM wallets),
  'payments', (SELECT count(*) FROM payments),
  'transfers', (SELECT count(*) FROM transfers),
  'payment_attempts', (SELECT count(*) FROM payment_attempts)
);
