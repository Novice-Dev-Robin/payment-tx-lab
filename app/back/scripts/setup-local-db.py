#!/usr/bin/env python3
"""기존 자원을 변경하지 않고 전용 로컬 DB와 계정을 최초 생성한다."""
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "payment_lab_local"
APP_USER = "payment_lab_app"
MIGRATOR = "payment_lab_migrator"
ENV_FILE = ROOT / ".env"
PSQL = os.environ.get("PG_PSQL") or shutil.which("psql") or "/opt/homebrew/opt/postgresql@18/bin/psql"


def sql(database, statement):
    # 비밀번호를 명령 인자·출력에 넣지 않는다. 오류 SQL에도 비밀값이 있을 수 있어 원문은 출력하지 않는다.
    result = subprocess.run(
        [PSQL, "-X", "-w", "-d", database, "-v", "ON_ERROR_STOP=1", "-At"],
        input=statement, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode:
        raise RuntimeError("PostgreSQL 작업 실패. 접속 권한과 생성된 자원을 확인해야 한다. 비밀 SQL은 출력하지 않는다.")
    return result.stdout.strip()


def main():
    if ENV_FILE.exists():
        raise RuntimeError("기존 .env가 있어 중단했다. 기존 설정과 DB를 덮어쓰지 않는다.")
    exists = sql("postgres", """
        SELECT (SELECT count(*) FROM pg_database WHERE datname='payment_lab_local')
             + (SELECT count(*) FROM pg_roles WHERE rolname IN ('payment_lab_app','payment_lab_migrator'));
    """)
    if exists != "0":
        raise RuntimeError("같은 이름의 DB 또는 계정이 있어 중단했다. 기존 자원을 변경하지 않는다.")

    app_password = secrets.token_hex(24)
    migration_password = secrets.token_hex(24)
    admin_token = secrets.token_hex(32)
    values = {
        "SPRING_PROFILES_ACTIVE": "local",
        "SERVER_ADDRESS": "127.0.0.1",
        "SERVER_PORT": "8080",
        "DB_URL": "jdbc:postgresql://127.0.0.1:5432/" + DATABASE,
        "DB_USER": APP_USER,
        "DB_PASSWORD": app_password,
        "DB_MIGRATION_ENABLED": "true",
        "DB_MIGRATION_USER": MIGRATOR,
        "DB_MIGRATION_PASSWORD": migration_password,
        "DB_POOL_SIZE": "10",
        "APP_INSTANCE_ID": "local-01",
        "LAB_TEST_OPERATIONS_ENABLED": "true",
        "LAB_ADMIN_TOKEN": admin_token,
        "LAB_ADMIN_ADDRESSES": "127.0.0.1,0:0:0:0:0:0:0:1,::1",
        "LAB_TEST_DATABASE_NAME": DATABASE,
    }
    # 비밀값이 있는 파일을 최초 생성 순간부터 소유자만 읽고 쓸 수 있게 한다.
    descriptor = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as output:
        output.write("# 로컬 전용 비밀 설정. Git 제외 대상이다.\n")
        output.write("".join(key + "=" + value + "\n" for key, value in values.items()))

    sql("postgres", f"""
        BEGIN;
        SET LOCAL password_encryption='scram-sha-256';
        CREATE ROLE {APP_USER} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '{app_password}';
        CREATE ROLE {MIGRATOR} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '{migration_password}';
        COMMIT;
    """)
    sql("postgres", f"CREATE DATABASE {DATABASE} OWNER {MIGRATOR};")
    sql("postgres", f"""
        REVOKE ALL ON DATABASE {DATABASE} FROM PUBLIC;
        GRANT CONNECT ON DATABASE {DATABASE} TO {APP_USER};
        ALTER DATABASE {DATABASE} SET timezone TO 'UTC';
    """)
    sql(DATABASE, f"""
        REVOKE ALL ON SCHEMA public FROM PUBLIC;
        GRANT USAGE ON SCHEMA public TO {APP_USER};
    """)
    print("Created dedicated database: " + DATABASE)
    print("Created runtime/migration accounts; credentials saved to owner-only .env (not displayed).")
    print("Next: run Flyway migration, then grant runtime table permissions with grant-local-db.sql.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
