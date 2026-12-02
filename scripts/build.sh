#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
docker build --platform linux/amd64 -f app/back/Dockerfile -t payment-lab-back:local .
docker build --platform linux/amd64 -f app/front/Dockerfile --build-arg VITE_ENABLE_TEST_ACTIONS=true -t payment-lab-web:local .
mkdir -p .tools/images
docker save -o .tools/images/payment-lab-back.tar payment-lab-back:local
docker save -o .tools/images/payment-lab-web.tar payment-lab-web:local
shasum -a 256 .tools/images/payment-lab-back.tar .tools/images/payment-lab-web.tar

