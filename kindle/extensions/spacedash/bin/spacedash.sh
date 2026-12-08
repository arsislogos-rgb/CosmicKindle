#!/bin/sh
# Pętla kosmicznego pulpitu: pobiera obrazki i co kilka minut je przełącza.
EXT="$(cd "$(dirname "$0")/.." && pwd)"
. "$EXT/spacedash.conf"

TMP=/var/tmp/spacedash
FORCE=$TMP/force
mkdir -p "$TMP"

log() { echo "$(date '+%F %T') $*"; }

# Pobieranie: curl -> wget -> python3 (stare curl/wget mogą nie obsłużyć HTTPS)
fetch() {
    url="$1?t=$(date +%s)"; out="$2"; rm -f "$out.part"
    if command -v curl >/dev/null 2>&1 && curl -fsSL -m 90 -o "$out.part" "$url" 2>/dev/null; then :
    elif wget -q -T 90 -O "$out.part" "$url" 2>/dev/null; then :
    else
        ok=1
        for py in python3 /mnt/us/python3/bin/python3 /mnt/us/python/bin/python3; do
            command -v "$py" >/dev/null 2>&1 || [ -x "$py" ] || continue
            "$py" -c 'import sys,urllib.request as u
open(sys.argv[2],"wb").write(u.urlopen(sys.argv[1],timeout=90).read())' "$url" "$out.part" 2>/dev/null && ok=0 && break
        done
        [ $ok -eq 0 ] || { rm -f "$out.part"; return 1; }
    fi
    # PNG zaczyna się od bajtu 0x89 i "PNG"; odrzucamy strony błędów
    if [ "$(dd if="$out.part" bs=1 skip=1 count=3 2>/dev/null)" = "PNG" ]; then
        mv "$out.part" "$out"; return 0
    fi
    rm -f "$out.part"; return 1
}

wifi_on() {
    lipc-set-prop com.lab126.cmd wirelessEnable 1 2>/dev/null
    i=0
    while [ $i -lt 30 ]; do
        lipc-get-prop com.lab126.wifid cmState 2>/dev/null | grep -q CONNECTED && return 0
        sleep 2; i=$((i + 1))
    done
    return 1
}

refresh() {
    wifi_on || log "brak Wi-Fi"
    ok=0
    for n in 1 2; do
        fetch "$BASE_URL/screen$n.png" "$TMP/screen$n.png" && ok=$((ok + 1))
    done
    log "pobrano $ok/2"
    [ $ok -gt 0 ]
}

show() {
    f="$TMP/screen$1.png"
    if [ -s "$f" ]; then
        eips -c >/dev/null 2>&1
        eips -f -g "$f" >/dev/null 2>&1
        [ "$NET_FAIL" = 1 ] && eips 1 39 " brak sieci - stare dane " >/dev/null 2>&1
    else
        eips -c; eips 5 18 "Kosmiczny pulpit: czekam na obrazki..."; eips 5 20 "Sprawdz Wi-Fi i BASE_URL"
    fi
}

# Kindle ma nie zasypiać i nie wyświetlać wygaszacza
lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
if [ "$STOP_UI" = 1 ]; then
    stop framework 2>/dev/null || /etc/init.d/framework stop 2>/dev/null
    sleep 3
fi

log "start, BASE_URL=$BASE_URL"
screen=1
last=0
NET_FAIL=0
while true; do
    now=$(date +%s)
    if [ $((now - last)) -ge $((REFRESH_MIN * 60)) ] || [ -e "$FORCE" ]; then
        rm -f "$FORCE"
        if refresh; then NET_FAIL=0; else NET_FAIL=1; fi
        last=$now
    fi
    show $screen
    screen=$((3 - screen))
    # czekamy krótkimi krokami, żeby "Odśwież teraz" działało od razu
    w=0
    while [ $w -lt $((SWITCH_MIN * 60)) ] && [ ! -e "$FORCE" ]; do
        sleep 10; w=$((w + 10))
    done
done
