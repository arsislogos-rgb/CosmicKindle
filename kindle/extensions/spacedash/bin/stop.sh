#!/bin/sh
EXT="$(cd "$(dirname "$0")/.." && pwd)"
. "$EXT/spacedash.conf"
PID=/var/tmp/spacedash.pid
if [ -f "$PID" ]; then
    kill "$(cat "$PID")" 2>/dev/null
    rm -f "$PID"
fi
pkill -f "spacedash/bin/spacedash.sh" 2>/dev/null
rm -f /var/tmp/spacedash/quit /var/tmp/spacedash/toggle
lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
if [ "$STOP_UI" = 1 ] || [ "$TOUCH" = 1 ]; then
    start framework 2>/dev/null || /etc/init.d/framework start 2>/dev/null
fi
eips -c >/dev/null 2>&1
eips 5 38 "Pulpit zatrzymany" >/dev/null 2>&1
