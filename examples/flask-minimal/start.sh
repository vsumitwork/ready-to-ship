#!/bin/sh
# Start the Expenses example on http://127.0.0.1:5000
#   ./start.sh               run the app
#   ./start.sh create-admin  make the first admin account
#   ./start.sh test          run the tests
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up, about a minute..."
  python3 -m venv .venv
  .venv/bin/python -m pip install -q -r requirements.txt
fi
case "$1" in
  create-admin) exec .venv/bin/python app.py create-admin ;;
  test) exec .venv/bin/python -m pytest -q ;;
  *) echo "Open http://127.0.0.1:5000 - Ctrl+C to stop."; exec .venv/bin/python app.py ;;
esac
