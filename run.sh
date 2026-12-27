#!/bin/sh
# Collects the source data with posture, then runs the metrics over it: see collect.py.
# Both read their settings from .env: see .env.example.
# The exit status reports a failure in either step.
cd "$(dirname "$0")" || exit 1
exec python ./collect.py "$@"
