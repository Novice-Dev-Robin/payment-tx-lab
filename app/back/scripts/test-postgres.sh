#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# 기존 5432 DB를 사용하지 않고 새 임시 클러스터에서만 테스트한다.
PG_BIN="${PG_BIN:-/opt/homebrew/opt/postgresql@18/bin}"
for tool in initdb pg_ctl createdb; do
  test -x "$PG_BIN/$tool" || { echo "Missing PostgreSQL tool: $PG_BIN/$tool" >&2; exit 1; }
done
export JAVA_HOME="${PAYMENT_LAB_JAVA_HOME:-/Library/Java/JavaVirtualMachines/jdk-21.jdk/Contents/Home}"
export PATH="$JAVA_HOME/bin:$PATH"
export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$PWD/.tools/gradle-home}"
mkdir -p .tools
PG_TEST_DIR=$(mktemp -d "$PWD/.tools/pg-test.XXXXXX")
PG_TEST_PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
PG_TEST_NAME="payment_lab_test_$(date +%s)_$$"
cleanup() { "$PG_BIN/pg_ctl" -D "$PG_TEST_DIR/data" -m fast -w stop >/dev/null 2>&1 || true; }
trap cleanup EXIT INT TERM
"$PG_BIN/initdb" -D "$PG_TEST_DIR/data" -U lab_test --auth=trust --encoding=UTF8 --locale=C > "$PG_TEST_DIR/initdb.log"
# 한글 저장소 경로는 macOS Unix socket의 103바이트 제한을 넘을 수 있어 TCP만 연다.
"$PG_BIN/pg_ctl" -D "$PG_TEST_DIR/data" -l "$PG_TEST_DIR/server.log" -o "-h 127.0.0.1 -p $PG_TEST_PORT -c unix_socket_directories=''" -w start
"$PG_BIN/createdb" -h 127.0.0.1 -p "$PG_TEST_PORT" -U lab_test "$PG_TEST_NAME"
export PAYMENT_TEST_DB_URL="jdbc:postgresql://127.0.0.1:$PG_TEST_PORT/$PG_TEST_NAME"
export PAYMENT_TEST_DB_USER=lab_test
export PAYMENT_TEST_DB_PASSWORD=''
export PAYMENT_TEST_DB_NAME="$PG_TEST_NAME"
echo "Isolated PostgreSQL test database: $PG_TEST_NAME, port $PG_TEST_PORT"
./gradlew test "$@" bootJar --write-locks --no-daemon
echo "PostgreSQL cluster stopped on exit. Test artifacts: build/reports/tests/test/index.html"
