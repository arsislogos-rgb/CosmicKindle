#!/bin/sh
EXT="$(cd "$(dirname "$0")/.." && pwd)"
PID=/var/tmp/spacedash.pid
if [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; then
    eips 5 38 "Pulpit juz dziala" >/dev/null 2>&1
    exit 0
fi
mkdir -p /var/tmp/spacedash
nohup sh "$EXT/bin/spacedash.sh" >> "$EXT/spacedash.log" 2>&1 &
echo $! > "$PID"
