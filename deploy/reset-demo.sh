#!/bin/sh
# Put the demo back to 10 open cases with no decisions. Run from the repository folder,
# by hand or from cron (for example every night at 3:00: 0 3 * * * /path/to/reset-demo.sh).
set -e
cd "$(dirname "$0")/.."
docker compose -f docker-compose.yml -f deploy/compose.server.yml exec -T backend \
  python -m db.seed --reset
