# Pomocnik pracy

[English](README.md)

Wklejasz link albo treść ogłoszenia, a program porównuje je z Twoim CV: co już masz, czego brakuje i które projekty warto
podkreślić. Pilnuje też wysłanych zgłoszeń: status, notatki, historia i przypomnienia.

Działa na Twoim komputerze. Potrzebuje tylko Pythona 3.11 lub nowszego, bez żadnych bibliotek, kont i modeli AI.
CV i notatki nie są nigdzie wysyłane. Program łączy się z internetem wyłącznie po to, żeby otworzyć wklejony link.

## Uruchomienie

Kliknij dwa razy **Pomocnik pracy.cmd**. Strona otworzy się w przeglądarce (`http://127.0.0.1:8770`).
Na początku wskaż plik z CV (DOCX, HTML, TXT lub MD), najlepiej w obu wersjach językowych.

W innych systemach (niesprawdzone): `PYTHONPATH=src python -m pomocnik`.

## Jak czytać wynik

| Grupa | Co znaczy | Liczy się jako „masz” |
|---|---|---|
| Masz w CV | jest w tekście CV, z cytatem | tak |
| CV nie nazywa tego wprost | wynika z czegoś innego, np. PyTorch → Python | tak |
| Tego CV o tym nie mówi | jest w drugiej wersji CV albo zaznaczasz „Mam to” | tak |
| Znasz coś podobnego | np. proszą o AWS, a w CV jest Oracle Cloud | nie |
| Brakuje | nie ma nic takiego | nie |
| Oceń samodzielnie | wymagania, których program nie umie sprawdzić | nie wlicza się |

Program porównuje słowa według [słownika](src/pomocnik/slownik.txt), do którego możesz dopisywać własne. Nie ocenia, jak dobrze
coś umiesz, ani czy dostaniesz pracę.

## Przypomnienia

Po oznaczeniu „Wysłane” program ustawia przypomnienie za tydzień (z weekendu przesuwa je na poniedziałek). Ostrzega też, gdy
zapisane ogłoszenie zaraz zniknie. Widać to tylko przy otwartym programie, dlatego każdą datę można dodać do kalendarza (`.ics`).

## Ograniczenia

- Linki działają na portalach, które opisują ogłoszenia w formacie `JobPosting` (schema.org). Sprawdzone: justjoin.it,
  nofluffjobs.com, bulldogjob.pl, pracuj.pl, rocketjobs.pl. Z innych skopiuj treść.
- Słownik jest nastawiony na IT, AI i automatykę. W innych branżach większość wymagań trafi do „Oceń samodzielnie”.
- Reguły powstały na 15 prawdziwych ogłoszeniach i na nich były poprawiane. Trafności na nowych ogłoszeniach nie zmierzyłem.
- Nie czyta CV w PDF.

Dane są w folderze `dane/`. Testy: `pip install -e ".[dev]"`, potem `pytest`.
