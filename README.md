# Kosmiczny pulpit na Kindle Touch

Stary Kindle wyświetla na zmianę dwa ekrany (co 5 minut):

1. **Dane**: gdzie jest teraz ISS i kiedy będzie widoczna nad Krosnem, faza Księżyca, planety widoczne tej nocy, najbliższy start rakiety z odliczaniem, indeks Kp i szansa na zorzę.
2. **Zdjęcie dnia**: NASA APOD w 16 odcieniach szarości. Gdy APOD to film, pokazuje się Słońce z sondy SDO.

Obrazki generuje GitHub Actions co ~15 minut, za darmo i bez twojego komputera. Kindle tylko je pobiera.

```
generator/          skrypt Pythona, który rysuje ekrany
.github/workflows/  automat GitHuba (co 15 min)
kindle/extensions/  rozszerzenie KUAL do wgrania na Kindla
```

## 1. GitHub (raz, ok. 10 minut)

1. Załóż **publiczne** repozytorium, np. `kindle-kosmos`, i wrzuć do niego zawartość tego folderu.
2. (Zalecane) Weź darmowy klucz NASA na https://api.nasa.gov (wystarczy e-mail). W repo wejdź w Settings → Secrets and variables → Actions → New repository secret, jako nazwę wpisz `NASA_API_KEY`, a jako wartość swój klucz. Bez klucza też działa, ale na wspólnym limicie DEMO_KEY.
3. W zakładce **Actions** kliknij „Renderuj pulpit” → **Run workflow**. Po minucie powstanie gałąź `images` z plikami `screen1.png` i `screen2.png`.
4. Sprawdź w przeglądarce:
   `https://raw.githubusercontent.com/TWOJ_LOGIN/kindle-kosmos/images/screen1.png`

GitHub wyłącza automaty w repo, w którym przez 60 dni nic się nie działo. Jeśli obrazki przestaną się odświeżać, wejdź w Actions i włącz workflow ponownie.

## 2. Kindle

Wymagania: jailbreak, **KUAL** i **MRPI** (instrukcje na forum MobileRead, Kindle Developer's Corner; metoda zależy od wersji firmware).

1. W `kindle/extensions/spacedash/spacedash.conf` ustaw `BASE_URL` na swój adres (bez `/screen1.png` na końcu).
2. Podłącz Kindla do komputera i skopiuj folder `kindle/extensions/spacedash` do `extensions/` na Kindlu.
3. Odłącz kabel, włącz Wi-Fi, uruchom KUAL → **Kosmiczny pulpit** → **Start**.

Menu: **Start**, **Odśwież teraz**, **Stop**. Logi zapisują się w `extensions/spacedash/spacedash.log`.

Kindle nie usypia, dopóki pulpit działa, więc najlepiej trzymać go na ładowarce.

### Jeśli obrazki się nie pobierają

Kindle z 2011 roku ma stare biblioteki szyfrowania i może nie połączyć się z GitHubem przez HTTPS. Skrypt próbuje kolejno `curl`, `wget` i `python3`. Najpewniejsze rozwiązanie to doinstalować **Pythona 3 od NiLuJe** (MobileRead), który ma nowe biblioteki SSL.

### Jeśli interfejs Kindla przerysowuje obrazek

W `spacedash.conf` ustaw `STOP_UI=1`. Interfejs zostanie wyłączony na czas działania pulpitu. Wtedy wyjście jest tylko przez restart: przytrzymaj przycisk zasilania około 20 sekund.

## Zmiany

- **Lokalizacja**: na górze `generator/render.py` (`LAT`, `LON`, `PLACE`). Teraz ustawione jest lotnisko EPKR.
- **Podgląd na komputerze**: `pip install -r generator/requirements.txt`, a potem `python generator/render.py --out out`.

## Źródła danych

CelesTrak (orbita ISS), The Space Devs / Launch Library 2 (starty), NOAA SWPC (indeks Kp), NASA APOD i SDO (zdjęcia). Pozycje Księżyca i planet liczy lokalnie biblioteka PyEphem. Czcionki DejaVu (licencja w `generator/fonts`).
