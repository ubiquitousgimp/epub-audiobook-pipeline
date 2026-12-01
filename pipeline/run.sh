#!/bin/bash
# Detached, sleep-proof, low-priority build.  Usage:  pipeline/run.sh books/<book> all [units...]
cd "$(dirname "$0")/.."
book="$1"; shift
nohup nice -n 10 caffeinate -i .venv/bin/python pipeline/build.py "$book" "$@" >> "$book/build.log" 2>&1 &
echo "started pid $! -> $book/build.log"
