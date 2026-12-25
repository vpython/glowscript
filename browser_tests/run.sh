#!/bin/sh
# Run the editor tests in Firefox and Chromium. Needs only Docker.
#   browser_tests/run.sh                 all tests
#   browser_tests/run.sh -k firefox      any pytest options
cd "$(dirname "$0")" || exit 1
trap 'docker compose down -v >/dev/null 2>&1' EXIT
docker compose build -q web && docker compose run --rm tests "$@"
