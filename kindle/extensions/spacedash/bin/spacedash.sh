#!/bin/sh
# Petla kosmicznego pulpitu: pobiera obrazki i co kilka minut je przelacza.
EXT="$(cd "$(dirname "$0")/.." && pwd)"
. "$EXT/spacedash.conf"

TMP=/var/tmp/spacedash
FORCE=$TMP/force
mkdir -p "$TMP"

log() { echo "$(date '+%F %T') $*"; }

# Pobieranie: curl -> wget -> python3 (stare curl/wget moga nie obsluzyc HTTPS)
fetch() {
    url="$1?t=$(date +%s)"; out="$2"; rm -f "$out.part"; tool=""
    # -k: stary curl Kindla nie wysyla SNI i odrzuca certyfikat GitHuba; obrazek i tak musi byc PNG
    if true; then
        if curl -kfsSL -m 90 -o "$out.part" "$url" 2>/tmp/sd_err; then tool=curl; else log "curl: $(tail -c 140 /tmp/sd_err 2>/dev/null)"; fi
    fi
    if [ -z "$tool" ]; then
        if wget -q -T 90 -O "$out.part" "$url" 2>/tmp/sd_err; then tool=wget; else log "wget: $(tail -c 140 /tmp/sd_err 2>/dev/null)"; fi
    fi
    if [ -z "$tool" ]; then
        for py in python3 /mnt/us/python3/bin/python3 /mnt/us/python/bin/python3; do
            case "$py" in /*) [ -x "$py" ] || continue ;; *) which "$py" >/dev/null 2>&1 || continue ;; esac
            if "$py" -c 'import sys,urllib.request as u
open(sys.argv[2],"wb").write(u.urlopen(sys.argv[1],timeout=90).read())' "$url" "$out.part" 2>/tmp/sd_err; then tool="$py"; break; else log "py: $(tail -c 140 /tmp/sd_err 2>/dev/null)"; fi
        done
    fi
    [ -n "$tool" ] || { rm -f "$out.part"; return 1; }
    # PNG zaczyna sie od bajtu 0x89 i "PNG"; odrzucamy strony bledow
    if [ "$(dd if="$out.part" bs=1 skip=1 count=3 2>/dev/null)" = "PNG" ]; then
        mv "$out.part" "$out"; return 0
    fi
    log "nie-PNG via $tool ($(wc -c <"$out.part" 2>/dev/null) B)"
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
        i=0
        while [ $i -lt 3 ]; do
            fetch "$BASE_URL/screen$n.png" "$TMP/screen$n.png" && { ok=$((ok + 1)); break; }
            i=$((i + 1)); sleep 3
        done
    done
    log "pobrano $ok/2"
    [ $ok -gt 0 ]
}

show() {
    f="$TMP/screen$1.png"
    if [ -s "$f" ]; then
        # Dwa czyszczenia i pelne odswiezenie (-f) usuwaja slady poprzedniego obrazu (ghosting).
        eips -c >/dev/null 2>&1
        eips -c >/dev/null 2>&1
        eips -f -g "$f" >/dev/null 2>&1
        [ "$NET_FAIL" = 1 ] && eips 1 39 " brak sieci - stare dane " >/dev/null 2>&1
    else
        eips -c; eips 5 18 "Kosmiczny pulpit: czekam na obrazki..."; eips 5 20 "Sprawdz Wi-Fi i BASE_URL"
    fi
}

# --- Dotyk (przelacz ekran) i przycisk Home (wyjscie) --------------------------
# Urzadzenia wejscia rozpoznajemy po nazwach z /proc/bus/input/devices.
TOUCH_DEV=""
KEY_DEVS=""
while read ev name; do
    [ -n "$ev" ] || continue
    case "$name" in
        *zforce*|*touch*|*cyttsp*|*_ts*) TOUCH_DEV="/dev/input/$ev" ;;
        *) KEY_DEVS="$KEY_DEVS /dev/input/$ev" ;;
    esac
done <<EOF
$(awk '/^N:/{n=tolower($0)} /^H:/{for(i=1;i<=NF;i++) if($i ~ /^event[0-9]+$/) print $i" "n}' /proc/bus/input/devices 2>/dev/null)
EOF

# Kazde stukniecie przelacza ekran (najwyzej raz na 2 s, bo jedno stukniecie to wiele zdarzen).
listen_touch() {
    while [ ! -e "$TMP/quit" ]; do
        dd if="$TOUCH_DEV" of=/dev/null bs=16 count=1 2>/dev/null || { sleep 1; continue; }
        t=$(date +%s); l=$(cat "$TMP/lasttap" 2>/dev/null || echo 0)
        if [ $((t - l)) -ge 2 ]; then echo "$t" > "$TMP/lasttap"; touch "$TMP/toggle"; fi
    done
}

# Zdarzenie wejscia (32-bit ARM) ma 16 bajtow; bajty 8-15 to typ, kod i wartosc.
# Wcisniecie Home: typ 1 (EV_KEY), kod 102 (KEY_HOME), wartosc 1.
printf '\001\000\146\000\001\000\000\000' > "$TMP/home.ref"
listen_key() {
    evf="$TMP/ev.$(basename "$1")"
    while [ ! -e "$TMP/quit" ]; do
        dd if="$1" of="$evf" bs=16 count=1 2>/dev/null || { sleep 1; continue; }
        dd if="$evf" bs=1 skip=8 count=8 2>/dev/null | cmp -s - "$TMP/home.ref" && touch "$TMP/quit"
    done
}

quit() {
    log "wyjscie przyciskiem Home"
    kill $LPIDS 2>/dev/null
    rm -f "$TMP/quit" "$TMP/toggle" /var/tmp/spacedash.pid
    lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
    eips -c >/dev/null 2>&1
    if [ "$UI_STOPPED" = 1 ]; then
        start framework 2>/dev/null || /etc/init.d/framework start 2>/dev/null
    fi
    exit 0
}

rm -f "$TMP/quit" "$TMP/toggle" "$TMP/lasttap"
LPIDS=""
UI_STOPPED=0
if [ "$TOUCH" = 1 ] && [ -n "$TOUCH_DEV" ] && [ -n "$KEY_DEVS" ]; then
    # Interfejs Kindla musi stanac, inaczej stukniecia otwieralyby ksiazki pod pulpitem.
    STOP_UI=1
    listen_touch & LPIDS="$!"
    for k in $KEY_DEVS; do listen_key "$k" & LPIDS="$LPIDS $!"; done
    log "dotyk: $TOUCH_DEV, przyciski:$KEY_DEVS"
elif [ "$TOUCH" = 1 ]; then
    log "dotyk niedostepny (dotyk='$TOUCH_DEV', przyciski='$KEY_DEVS'), zostaje zwykly tryb"
fi

# Kindle ma nie zasypiac i nie wyswietlac wygaszacza
lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
if [ "$STOP_UI" = 1 ]; then
    stop framework 2>/dev/null || /etc/init.d/framework stop 2>/dev/null
    UI_STOPPED=1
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
    # Czekamy co sekunde, zeby stukniecie, Home i "Odswiez teraz" dzialaly od razu.
    w=0
    while [ $w -lt $((SWITCH_MIN * 60)) ]; do
        [ -e "$FORCE" ] && break
        [ -e "$TMP/quit" ] && quit
        if [ -e "$TMP/toggle" ]; then rm -f "$TMP/toggle"; break; fi
        sleep 1; w=$((w + 1))
    done
done