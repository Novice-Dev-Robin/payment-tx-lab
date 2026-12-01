#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -f .env ]; then
  echo "Local .env is missing. See README.md for local database setup." >&2
  exit 1
fi
export JAVA_HOME="${PAYMENT_LAB_JAVA_HOME:-/Library/Java/JavaVirtualMachines/jdk-21.jdk/Contents/Home}"
export PATH="$JAVA_HOME/bin:$PATH"
export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$PWD/.tools/gradle-home}"
set -a
source .env
set +a
exec ./gradlew bootRun --no-daemon "$@"
