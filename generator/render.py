#!/usr/bin/env python3
"""Kosmiczny pulpit dla Kindle Touch (600x800, 16 odcieni szarości).

Generuje dwa obrazki:
  screen1.png - dane: ISS, Księżyc, planety, najbliższy start rakiety, indeks Kp
  screen2.png - zdjęcie: na zmianę NASA APOD i losowe z biblioteki zdjęć NASA (awaryjnie Słońce z SDO)

Uruchomienie:  python render.py --out out
"""
import argparse
import datetime as dt
import io
import json
import math
import os
import random
import sys
import textwrap
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import ephem
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

# --- Ustawienia -------------------------------------------------------------
PLACE = "Krosno"
LAT, LON, ELEV = 49.6778, 21.745, 283          # lotnisko EPKR
TZ = ZoneInfo("Europe/Warsaw")
W, H = 600, 800                                 # Kindle Touch, pion
ISS_MIN_ALT = 10                                # niższe przeloty pomijamy

URL_TLE = "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE"
URL_LAUNCH = "https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=6&mode=normal"
URL_KP = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
URL_APOD = "https://api.nasa.gov/planetary/apod?api_key={key}"
URL_SDO = "https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_0171.jpg"
URL_LIB = "https://images-api.nasa.gov/search?q={q}&media_type=image&page_size=60"
URL_LIB_IMG = "https://images-assets.nasa.gov/image/{id}/{id}~medium.jpg"

# Tematy, z których losujemy zdjęcia (biblioteka zdjęć NASA)
LIB_QUERIES = ["nebula", "galaxy", "hubble space telescope galaxy", "webb telescope nebula",
               "planetary nebula", "star cluster", "supernova remnant", "saturn cassini",
               "jupiter juno", "mars orbiter surface", "comet", "pluto new horizons",
               "moon crater", "earth limb from space", "aurora from space", "solar flare"]
# Odrzucamy zdjęcia, które zwykle nie są kosmosem (ludzie, biura, sprzęt na Ziemi)
LIB_SKIP = ("conference", "briefing", "ceremony", "portrait", "meeting", "award", "visit",
            "training", "press", "speaks", "headshot", "group photo", "employee", "logo",
            "rollout", "interview", "panel", "workshop", "event", "official", "operations",
            "control room", "mission control", "facility", "engineer", "technician", "laboratory",
            "lab ", "test stand", "clean room", "cleanroom", "astronaut", "crew", "students",
            "launch pad", "assembly", "building", "office", "center director", "flight director")


HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")

DNI = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
KIERUNKI = ["Pn", "PnWsch", "Wsch", "PdWsch", "Pd", "PdZach", "Zach", "PnZach"]

BLACK, DARK, MID, LIGHT, PALE, WHITE = 0, 68, 136, 187, 230, 255


def font(size, bold=False, cond=False):
    name = "DejaVuSans" + ("Condensed" if cond else "") + ("-Bold" if bold else "") + ".ttf"
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size)


# --- Pobieranie z pamięcią podręczną ------------------------------------------
class Fetcher:
    def __init__(self, cache_dir, offline=False):
        self.dir = cache_dir
        self.offline = offline
        os.makedirs(cache_dir, exist_ok=True)

    def get(self, name, url, max_age_s, binary=False):
        """Zwraca świeże dane; przy błędzie sieci - ostatnie zapisane (albo None)."""
        path = os.path.join(self.dir, name)
        fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_s
        if not fresh and not self.offline:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "kindle-spacedash/1.0"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                if len(data) < 20:
                    raise ValueError("pusta odpowiedź")
                with open(path, "wb") as f:
                    f.write(data)
            except Exception as e:  # sieć padła - zostajemy przy starych danych
                print(f"[uwaga] {name}: {e}", file=sys.stderr)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            data = f.read()
        return data if binary else data.decode("utf-8", "replace")


# --- Pomocnicze -------------------------------------------------------------
def local(t):
    """ephem.Date / datetime UTC -> datetime w strefie Europe/Warsaw."""
    if isinstance(t, ephem.Date):
        t = t.datetime().replace(tzinfo=dt.timezone.utc)
    return t.astimezone(TZ)


def hm(t):
    return local(t).strftime("%H:%M")


def day_hm(t, now):
    lt, ln = local(t), local(now)
    if lt.date() == ln.date():
        return "dziś " + lt.strftime("%H:%M")
    if lt.date() == ln.date() + dt.timedelta(days=1):
        return "jutro " + lt.strftime("%H:%M")
    return f"{DNI[lt.weekday()]} {lt:%d.%m %H:%M}"


def kierunek(az_rad):
    return KIERUNKI[int((math.degrees(az_rad) + 22.5) % 360 // 45)]


def observer(when, horizon="0"):
    o = ephem.Observer()
    o.lat, o.lon, o.elevation = str(LAT), str(LON), ELEV
    o.date = ephem.Date(when)
    o.horizon = horizon
    o.pressure = 0
    return o


def sun_alt(when):
    o = observer(when)
    s = ephem.Sun(o)
    return math.degrees(s.alt)


def text_fit(draw, xy, txt, size, max_w, bold=False, fill=BLACK, cond=False):
    """Rysuje tekst, zmniejszając czcionkę aż się zmieści."""
    while size > 9:
        f = font(size, bold, cond)
        if draw.textlength(txt, font=f) <= max_w:
            break
        size -= 1
    else:
        f = font(size, bold, cond)
        while txt and draw.textlength(txt + "…", font=f) > max_w:
            txt = txt[:-1]
        txt += "…"
    draw.text(xy, txt, font=f, fill=fill)
    return f


def section(draw, y, title):
    draw.text((16, y), title.upper(), font=font(15, True), fill=BLACK)
    tw = draw.textlength(title.upper(), font=font(15, True))
    draw.line((24 + tw, y + 10, W - 16, y + 10), fill=MID, width=1)
    return y + 24


def to_16_grays(img, dither=False):
    pal = Image.new("P", (1, 1))
    levels = [round(i * 255 / 15) for i in range(16)]
    pal.putpalette(sum(([v, v, v] for v in levels), []) + [0] * (768 - 48))
    q = img.convert("RGB").quantize(
        palette=pal, dither=Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE)
    return q.convert("L")


# --- ISS -------------------------------------------------------------------
def iss_data(tle_text, now):
    if not tle_text:
        return None
    lines = [l.strip() for l in tle_text.strip().splitlines() if l.strip()]
    if len(lines) < 3:
        return None
    sat = ephem.readtle(lines[0], lines[1], lines[2])

    sat.compute(ephem.Date(now))
    pos = (math.degrees(sat.sublat), math.degrees(sat.sublong))
    track = []
    for m in range(0, 93, 2):          # jedna orbita (~92 min) od teraz
        sat.compute(ephem.Date(now + dt.timedelta(minutes=m)))
        track.append((m, math.degrees(sat.sublat), math.degrees(sat.sublong)))

    # Przeloty nad Krosnem w ciągu 7 dni; widoczne = stacja w słońcu, u nas ciemno.
    passes, visible = [], []
    o = observer(now, horizon="10")
    t = ephem.Date(now)
    end = ephem.Date(now + dt.timedelta(days=7))
    for _ in range(80):
        o.date = t
        try:
            rise, raz, tmax, maxalt, sset, saz = o.next_pass(sat)
        except Exception:
            break
        if None in (rise, tmax, sset) or rise > end:
            break
        o.date = tmax
        sat.compute(o)
        # Widoczny = stacja w słońcu, u nas ciemno i wznosi się co najmniej 10° (niżej zasłania horyzont).
        vis = (not sat.eclipsed) and math.degrees(maxalt) >= ISS_MIN_ALT \
            and sun_alt(tmax.datetime().replace(tzinfo=dt.timezone.utc)) < -6
        p = dict(rise=rise, tmax=tmax, set=sset, maxalt=math.degrees(maxalt),
                 raz=raz, saz=saz, visible=vis)
        passes.append(p)
        if vis:
            visible.append(p)
            if len(visible) >= 3:
                break
        t = ephem.Date(sset + 5 * ephem.minute)
    return dict(pos=pos, track=track, passes=passes, visible=visible,
                tle_age_d=(now - local(ephem.Date(sat._epoch))).total_seconds() / 86400)


_LAND = {}


def land_layer(w, h, lat_top, lat_bot):
    key = (w, h, lat_top, lat_bot)
    if key not in _LAND:
        from global_land_mask import globe
        lons = np.linspace(-180 + 180 / w, 180 - 180 / w, w)
        lats = np.linspace(lat_top, lat_bot, h)
        lo, la = np.meshgrid(lons, lats)
        mask = globe.is_land(la, lo)
        arr = np.where(mask, LIGHT, PALE + 15).astype(np.uint8)
        _LAND[key] = Image.fromarray(arr, "L")
    return _LAND[key]


def draw_iss_map(img, draw, box, iss):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    lat_top, lat_bot = 75, -60
    img.paste(land_layer(w, h, lat_top, lat_bot), (x0, y0))
    draw.rectangle(box, outline=MID)

    def xy(lat, lon):
        return (x0 + (lon + 180) / 360 * w, y0 + (lat_top - lat) / (lat_top - lat_bot) * h)

    # siatka co 30°
    for lon in range(-150, 180, 30):
        x = xy(0, lon)[0]
        for yy in range(y0, y1, 4):
            draw.point((x, yy), fill=MID)
    for lat in (60, 30, 0, -30):
        y = xy(lat, 0)[1]
        for xx in range(x0, x1, 4):
            draw.point((xx, y), fill=MID)

    # trasa na najbliższą orbitę (jedna linia; przeszłość na małym ekranie myliła się z przyszłością)
    prev = None
    for m, la, lo in iss["track"]:
        p = xy(max(min(la, lat_top), lat_bot), lo)
        if prev and abs(p[0] - prev[0]) < w / 2:
            draw.line((prev, p), fill=BLACK, width=3)
        prev = p

    # Krosno
    kx, ky = xy(LAT, LON)
    draw.line((kx - 5, ky, kx + 5, ky), fill=BLACK, width=2)
    draw.line((kx, ky - 5, kx, ky + 5), fill=BLACK, width=2)

    # ISS teraz
    ix, iy = xy(*iss["pos"])
    draw.ellipse((ix - 8, iy - 8, ix + 8, iy + 8), fill=WHITE, outline=BLACK, width=3)
    draw.ellipse((ix - 3, iy - 3, ix + 3, iy + 3), fill=BLACK)


# --- Księżyc i planety ------------------------------------------------------
FAZY = ["nów", "sierp, przybywa", "pierwsza kwadra", "przybywa",
        "pełnia", "ubywa", "ostatnia kwadra", "sierp, ubywa"]


def moon_data(now):
    o = observer(now)
    m = ephem.Moon(o)
    illum = m.phase / 100.0
    d = ephem.Date(now)
    nn, nf = ephem.next_new_moon(d), ephem.next_full_moon(d)
    waxing = nf < nn
    # wiek księżyca w cyklu 0..1 (0 = nów, 0.5 = pełnia)
    prev_new = ephem.previous_new_moon(d)
    age = (d - prev_new) / (nn - prev_new)
    idx = int((age * 8 + 0.5) % 8)
    res = dict(illum=illum, waxing=waxing, faza=FAZY[idx], next_new=nn, next_full=nf,
               up=math.degrees(m.alt) > 0)
    for key, fn in (("rise", o.next_rising), ("set", o.next_setting)):
        try:
            res[key] = fn(ephem.Moon())
        except (ephem.AlwaysUpError, ephem.NeverUpError):
            res[key] = None
    return res


def draw_moon(draw, cx, cy, r, illum, waxing):
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=DARK)
    k = 1 - 2 * illum
    for py in range(-r, r + 1):
        yy = py / r
        half = math.sqrt(max(0.0, 1 - yy * yy))
        term = k * half
        for px in range(-r, r + 1):
            xx = px / r
            if xx * xx + yy * yy > 1:
                continue
            lit = xx > term if waxing else -xx > term
            if lit:
                draw.point((cx + px, cy + py), fill=PALE)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=BLACK, width=2)


PLANETY = [("Merkury", ephem.Mercury), ("Wenus", ephem.Venus), ("Mars", ephem.Mars),
           ("Jowisz", ephem.Jupiter), ("Saturn", ephem.Saturn)]


def night_window(now):
    """Od zmierzchu cywilnego (lub teraz, jeśli już ciemno) do świtu cywilnego."""
    o = observer(now, horizon="-6")
    sun = ephem.Sun()
    if sun_alt(now) < -6:
        start = ephem.Date(now)
    else:
        start = o.next_setting(sun, use_center=True)
    o.date = start
    end = o.next_rising(sun, use_center=True)
    return start, end


def planets_data(now):
    start, end = night_window(now)
    out = []
    for name, cls in PLANETY:
        best, first, last = None, None, None
        t = start
        while t <= end:
            o = observer(t)
            p = cls(o)
            alt = math.degrees(p.alt)
            if alt >= 10:
                first = first or t
                last = t
                if not best or alt > best[0]:
                    best = (alt, t, p.az, p.mag)
            t = ephem.Date(t + 10 * ephem.minute)
        if best:
            out.append(dict(name=name, first=first, last=last, alt=best[0],
                            tbest=best[1], az=best[2], mag=best[3]))
    return out, start, end


def sun_times(now):
    o = observer(now)
    s = ephem.Sun()
    day0 = dt.datetime.combine(local(now).date(), dt.time(0), TZ).astimezone(dt.timezone.utc)
    o.date = ephem.Date(day0)
    return o.next_rising(s), o.next_setting(s)


# --- Start rakiety ----------------------------------------------------------
def launch_data(raw, now):
    if not raw:
        return []
    try:
        res = json.loads(raw).get("results", [])
    except Exception:
        return []
    out = []
    for L in res:
        try:
            net = dt.datetime.fromisoformat(L["net"].replace("Z", "+00:00"))
        except Exception:
            continue
        if net < now - dt.timedelta(hours=1):
            continue
        g = lambda *ks: _dig(L, ks)
        out.append(dict(
            name=L.get("name", ""), net=net,
            status=g("status", "abbrev") or "",
            rocket=g("rocket", "configuration", "name") or L.get("name", "").split("|")[0].strip(),
            mission=mission_pl(g("mission", "name") or L.get("name", "").split("|")[-1].strip()),
            provider=g("launch_service_provider", "name") or "",
            pad=g("pad", "location", "name") or g("pad", "name") or ""))
    return out


def mission_pl(name):
    """Launch Library nazywa niejawne misje "Unknown Payload"; po polsku brzmi to lepiej."""
    if name.strip().lower() in ("unknown payload", "unknown", "tbd", ""):
        return "Ładunek nieujawniony"
    return name


def _dig(d, ks):
    for k in ks:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def countdown(net, now):
    s = int((net - now).total_seconds())
    if s <= 0:
        return "T−0 · lada chwila"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return f"T− {d} d {h:02d} h" if d else f"T− {h} h {m:02d} min"


STATUS_PL = {"Go": "zielone światło", "TBD": "termin niepewny", "TBC": "do potwierdzenia",
             "Hold": "wstrzymany", "In Flight": "w locie", "Success": "udany"}


# --- Kp / zorza ---------------------------------------------------------------
def kp_data(raw, now):
    if not raw:
        return None
    try:
        rows = json.loads(raw)
    except Exception:
        return None
    pts = []
    for r in rows:
        if isinstance(r, dict):
            t, kp, obs = r.get("time_tag"), r.get("kp"), r.get("observed")
        elif isinstance(r, list) and r and r[0] != "time_tag":   # stary format: tablice
            t, kp, obs = r[0], r[1], r[2]
        else:
            continue
        try:
            tt = dt.datetime.fromisoformat(str(t).replace(" ", "T")).replace(tzinfo=dt.timezone.utc)
            pts.append((tt, float(kp), obs))
        except (TypeError, ValueError):
            continue
    if not pts:
        return None
    pts.sort()
    window = [p for p in pts if now - dt.timedelta(hours=24) <= p[0] <= now + dt.timedelta(hours=48)]
    past = [p for p in pts if p[0] <= now]
    cur = past[-1] if past else pts[0]
    nxt = [p for p in pts if now <= p[0] <= now + dt.timedelta(hours=24)]
    mx = max(nxt, key=lambda p: p[1]) if nxt else cur
    return dict(window=window, cur=cur, max24=mx)


def aurora_text(kp):
    if kp >= 7:
        return "Jest szansa na zorzę – patrz nisko na północ!"
    if kp >= 6:
        return "Zorza możliwa w aparacie, nisko na północy."
    if kp >= 5:
        return "Burza magnetyczna, ale na zorzę u nas za słabo."
    return "Spokojnie – zorzy u nas raczej nie będzie."


# --- Ekran 1 -----------------------------------------------------------------
def render_data(F, now):
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    ln = local(now)

    # Nagłówek
    d.rectangle((0, 0, W, 46), fill=BLACK)
    d.text((16, 8), "KOSMOS NAD KROSNEM", font=font(24, True), fill=WHITE)
    stamp = f"{DNI[ln.weekday()]} {ln:%d.%m · %H:%M}"
    d.text((W - 16 - d.textlength(stamp, font=font(17)), 13), stamp, font=font(17), fill=PALE)

    # ISS
    y = section(d, 56, "ISS")
    iss = None
    try:
        iss = iss_data(F.get("iss.tle", URL_TLE, 4 * 3600), now)
    except Exception as e:
        print("[uwaga] ISS:", e, file=sys.stderr)
    if iss:
        draw_iss_map(img, d, (16, y, W - 16, y + 160), iss)
        y += 168
        if iss["visible"]:
            for p in iss["visible"][:2]:
                line = (f"{day_hm(p['rise'], now)}  {kierunek(p['raz'])} → {kierunek(p['saz'])}"
                        f"  · max {p['maxalt']:.0f}°  · {round((p['set'] - p['rise']) / ephem.minute)} min")
                text_fit(d, (16, y), "★ " + line, 18, W - 32, bold=True)
                y += 24
        else:
            text_fit(d, (16, y), "Brak widocznych przelotów w ciągu 7 dni.", 17, W - 32)
            y += 24
        if iss["tle_age_d"] > 5:
            warn = f"dane orbity sprzed {iss['tle_age_d']:.0f} dni"
            d.rectangle((W - 24 - d.textlength(warn, font=font(13)), 56, W - 10, 76), fill=WHITE)
            d.text((W - 18 - d.textlength(warn, font=font(13)), 58), warn, font=font(13), fill=DARK)
    else:
        d.text((16, y), "Brak danych o orbicie ISS.", font=font(17), fill=DARK)
        y += 26

    # Księżyc + Słońce
    y = section(d, y + 6, "Księżyc i niebo dziś")
    m = moon_data(now)
    draw_moon(d, 58, y + 42, 38, m["illum"], m["waxing"])
    tx = 116
    d.text((tx, y), f"{m['faza'].capitalize()} · {m['illum'] * 100:.0f}%", font=font(20, True), fill=BLACK)
    rs = []
    if m["up"]:
        rs.append("na niebie teraz")
        if m.get("set"):
            rs.append("zachód " + day_hm(m["set"], now))
    else:
        if m.get("rise"):
            rs.append("wschód " + day_hm(m["rise"], now))
        if m.get("set"):
            rs.append("zachód " + day_hm(m["set"], now))
    text_fit(d, (tx, y + 27), " · ".join(rs), 16, W - tx - 16)
    nxt = ("pełnia " + day_hm(m["next_full"], now)) if m["next_full"] < m["next_new"] \
        else ("nów " + day_hm(m["next_new"], now))
    sr, ss = sun_times(now)
    text_fit(d, (tx, y + 50), f"{nxt} · Słońce {hm(sr)}–{hm(ss)}", 16, W - tx - 16, fill=DARK)
    y += 92

    # Planety
    pl, n0, n1 = planets_data(now)
    if pl:
        for p in pl[:4]:
            d.text((16, y), p["name"], font=font(17, True), fill=BLACK)
            txt = (f"{hm(p['first'])}–{hm(p['last'])}  · najwyżej {p['alt']:.0f}° na "
                   f"{kierunek(p['az'])} o {hm(p['tbest'])}  · {p['mag']:+.1f}m")
            text_fit(d, (110, y + 1), txt, 16, W - 126)
            y += 23
    else:
        d.text((16, y), "Dziś w nocy żadna jasna planeta nie wzejdzie wysoko.", font=font(16), fill=DARK)
        y += 23

    # Start rakiety
    y = section(d, y + 8, "Najbliższy start")
    launches = launch_data(F.get("launches.json", URL_LAUNCH, 3600), now)
    if launches:
        L = launches[0]
        text_fit(d, (16, y), L["mission"] or L["name"], 22, W - 32, bold=True)
        d.text((16, y + 30), countdown(L["net"], now), font=font(26, True), fill=BLACK)
        cdw = d.textlength(countdown(L["net"], now), font=font(26, True))
        st = STATUS_PL.get(L["status"], L["status"])
        text_fit(d, (32 + cdw, y + 38), f"{day_hm(L['net'], now)} · {st}", 16, W - 48 - cdw, fill=DARK)
        text_fit(d, (16, y + 64), f"{L['rocket']} · {L['provider']}", 16, W - 32)
        text_fit(d, (16, y + 85), L["pad"], 15, W - 32, fill=DARK)
        y += 108
        for L2 in launches[1:3]:
            text_fit(d, (16, y), f"potem: {day_hm(L2['net'], now)} · {L2['rocket']} · {L2['mission']}",
                     14, W - 32, fill=DARK)
            y += 19
    else:
        d.text((16, y), "Brak danych o startach.", font=font(17), fill=DARK)
        y += 26

    # Kp
    y = section(d, y + 8, "Pogoda kosmiczna")
    kp = kp_data(F.get("kp.json", URL_KP, 900), now)
    if kp:
        gx0, gx1, gy1 = 16, 300, min(y + 74, H - 14)
        gy0 = gy1 - 70
        n = max(len(kp["window"]), 1)
        bw = (gx1 - gx0) / n
        for i, (t, v, obs) in enumerate(kp["window"]):
            bx = gx0 + i * bw
            bh = (gy1 - gy0) * min(v, 9) / 9
            fill = BLACK if obs == "observed" else (MID if obs == "estimated" else LIGHT)
            d.rectangle((bx + 1, gy1 - bh, bx + bw - 2, gy1), fill=fill,
                        outline=BLACK if obs != "observed" else None)
            if t <= now < t + dt.timedelta(hours=3):
                d.polygon([(bx + bw / 2 - 5, gy0 - 8), (bx + bw / 2 + 5, gy0 - 8), (bx + bw / 2, gy0 - 1)], fill=BLACK)
        y6 = gy1 - (gy1 - gy0) * 6 / 9
        for xx in range(gx0, int(gx1), 6):
            d.line((xx, y6, xx + 3, y6), fill=BLACK)
        d.line((gx0, gy1, gx1, gy1), fill=BLACK)
        tx = 316
        d.text((tx, gy0 - 6), f"Kp teraz {kp['cur'][1]:.1f}", font=font(22, True), fill=BLACK)
        old = (now - kp["cur"][0]).total_seconds() > 12 * 3600
        d.text((tx, gy0 + 22), "dane nieaktualne" if old else f"max 24 h: {kp['max24'][1]:.1f}",
               font=font(16), fill=DARK)
        lines = textwrap.wrap(aurora_text(kp["max24"][1]), 30)
        for i, l in enumerate(lines[:2]):
            d.text((tx, gy0 + 44 + i * 18), l, font=font(14), fill=BLACK)
    else:
        d.text((16, y), "Brak danych z NOAA.", font=font(17), fill=DARK)

    return to_16_grays(img)


# --- Ekran 2 -----------------------------------------------------------------
def fetch_direct(url, timeout=40):
    """Pobiera bez zapisywania do cache (zdjęcia z biblioteki zmieniają się co chwilę)."""
    req = urllib.request.Request(url, headers={"User-Agent": "kindle-spacedash/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def pick_apod(F, nasa_key, slot):
    raw = F.get("apod.json", URL_APOD.format(key=nasa_key), 3 * 3600)
    a = json.loads(raw) if raw else {}
    if a.get("media_type") != "image" or not a.get("url"):
        return None, "", ""          # dziś film albo brak danych
    ext = os.path.splitext(a["url"].split("?")[0])[1] or ".jpg"
    data = F.get(f"apod_{a.get('date', 'x')}{ext}", a["url"], 30 * 86400, binary=True)
    if not data:
        return None, "", ""
    cr = " ".join(a.get("copyright", "").split())
    return (Image.open(io.BytesIO(data)), a.get("title", ""),
            f"NASA APOD · {a.get('date', '')}" + (f" · © {cr}" if cr else ""))


def library_pool(F):
    pool, seen = [], set()
    for i, q in enumerate(LIB_QUERIES):
        raw = F.get(f"lib2_{i}.json", URL_LIB.format(q=urllib.parse.quote(q)), 14 * 86400)
        if not raw:
            continue
        try:
            items = json.loads(raw)["collection"]["items"]
        except Exception:
            continue
        for it in items:
            try:
                dd = it["data"][0]
            except (KeyError, IndexError):
                continue
            nid = dd.get("nasa_id")
            text = (dd.get("title", "") + " " + " ".join(dd.get("keywords", []) or [])).lower()
            if not nid or nid in seen or any(w in text for w in LIB_SKIP):
                continue
            seen.add(nid)
            links = [l.get("href") for l in it.get("links", []) if l.get("render") == "image"]
            pool.append(dict(id=nid, title=dd.get("title", ""), center=dd.get("center", ""),
                             date=dd.get("date_created", "")[:4], links=links))
    return pool


def pick_library(F, nasa_key, slot):
    pool = library_pool(F)
    if not pool:
        return None, "", ""
    rnd = random.Random(slot)
    for item in rnd.sample(pool, min(5, len(pool))):
        q = urllib.parse.quote(item["id"])
        urls = [URL_LIB_IMG.format(id=q)] + item["links"]
        for url in urls:
            try:
                data = fetch_direct(url)
                img = Image.open(io.BytesIO(data))
                img.load()
            except Exception:
                continue
            if min(img.size) < 300:          # za mała miniatura
                continue
            sub = " · ".join(x for x in ("Biblioteka zdjęć NASA", item["center"], item["date"]) if x)
            return img, item["title"], sub
    return None, "", ""


def render_photo(F, now, nasa_key):
    img = Image.new("L", (W, H), BLACK)
    d = ImageDraw.Draw(img)
    # Co 15 minut inne zdjęcie: na zmianę zdjęcie dnia (APOD) i losowe z biblioteki NASA.
    slot = int(now.timestamp() // 900)
    order = (pick_apod, pick_library) if slot % 2 == 0 else (pick_library, pick_apod)
    photo, title, sub = None, "", ""
    for pick in order:
        try:
            photo, title, sub = pick(F, nasa_key, slot)
        except Exception as e:
            print(f"[uwaga] {pick.__name__}:", e, file=sys.stderr)
        if photo is not None:
            break

    if photo is None:
        data = F.get("sdo.jpg", URL_SDO, 3600, binary=True)
        if data:
            photo = Image.open(io.BytesIO(data))
            title = "Słońce teraz"
            sub = "NASA SDO · AIA 171 Å · korona ok. 600 000 °C"

    area_h = H - 110
    if photo is not None:
        photo = ImageOps.exif_transpose(photo).convert("L")
        photo = ImageOps.autocontrast(photo, cutoff=0.5)
        photo = ImageOps.contain(photo, (W, area_h), Image.LANCZOS)
        img.paste(photo, ((W - photo.width) // 2, (area_h - photo.height) // 2))
    else:
        d.text((40, 340), "Brak zdjęcia – sprawdź sieć.", font=font(22), fill=WHITE)

    img = to_16_grays(img, dither=True)
    d = ImageDraw.Draw(img)
    d.rectangle((0, area_h, W, H), fill=BLACK)
    d.line((16, area_h + 4, W - 16, area_h + 4), fill=MID)
    lines = textwrap.wrap(title, 34)[:2] or [""]
    yy = area_h + 14
    for l in lines:
        text_fit(d, (16, yy), l, 24, W - 32, bold=True, fill=WHITE)
        yy += 30
    text_fit(d, (16, H - 26), sub, 14, W - 32, fill=LIGHT)
    return img


# --- main --------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--now", help="ISO czas UTC do testów, np. 2026-12-08T19:00")
    ap.add_argument("--offline", action="store_true", help="nie pobieraj, użyj tylko cache")
    a = ap.parse_args()

    now = (dt.datetime.fromisoformat(a.now).replace(tzinfo=dt.timezone.utc) if a.now
           else dt.datetime.now(dt.timezone.utc))
    F = Fetcher(os.path.join(a.out, "cache"), offline=a.offline)
    key = os.environ.get("NASA_API_KEY") or "DEMO_KEY"

    os.makedirs(a.out, exist_ok=True)
    for name, fn in (("screen1.png", lambda: render_data(F, now)),
                     ("screen2.png", lambda: render_photo(F, now, key))):
        im = fn()
        tmp = os.path.join(a.out, name + ".tmp")
        im.save(tmp, "PNG", optimize=True)
        os.replace(tmp, os.path.join(a.out, name))
        print("zapisano", name)
    # stare zdjęcia dnia nie są już potrzebne
    for fn in os.listdir(F.dir):
        p = os.path.join(F.dir, fn)
        if fn.startswith("apod_") and time.time() - os.path.getmtime(p) > 2 * 86400:
            os.remove(p)
    with open(os.path.join(a.out, "status.json"), "w") as f:
        json.dump({"generated_utc": now.isoformat()}, f)


if __name__ == "__main__":
    main()
