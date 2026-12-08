#!/bin/sh
EXT="$(cd "$(dirname "$0")/.." && pwd)"
PID=/var/tmp/spacedash.pid
if [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; then
    eips 5 38 "Pulpit juz dziala" >/dev/null 2>&1
    exit 0
fi
mkdir -p /var/tmp/spacedash
# Kindle Touch nie ma nohup; odlaczamy proces przez setsid, a jak brak - zwykle tlo.
if which setsid >/dev/null 2>&1; then
    setsid sh "$EXT/bin/spacedash.sh" >> "$EXT/spacedash.log" 2>&1 &
else
    sh "$EXT/bin/spacedash.sh" >> "$EXT/spacedash.log" 2>&1 &
fi
echo $! > "$PID"