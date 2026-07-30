#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8899 --loop uvloop --http httptools --log-level info
