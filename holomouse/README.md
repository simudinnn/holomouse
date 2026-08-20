# HoloMouse

HoloMouse koristi kameru i MediaPipe za pracenje 21 karakteristicne tocke jedne sake te ih pretvara u naredbe misa.

## Geste

| Gesta | Akcija |
|---|---|
| Otvorena saka (svi prsti podignuti) | Pomicanje pokazivaca polozajem dlana |
| Spoj palca i kaziprsta | Lijevi klik |
| Spoj palca i srednjeg prsta | Desni klik |
| Palac istodobno dodiruje kaziprst i srednji prst, zatim pokret dlana gore/dolje | Scroll |
| Drzanje klik-geste 0,55 s, zatim pomicanje dlana | Lijevi ili desni click & drag |

Za obican klik spojite prste najmanje 0,06 sekundi pa ih otpustite. Ponovite to brzo dva puta za double-click. Za drag ih nastavite drzati najmanje 0,55 sekundi, pomaknite dlan i otpustite na odredistu.
Tolerancija dodira postavljena je na 72% referentne sirine dlana. Obican kontakt otpusta se vec na 84%, dok aktivni drag koristi stabilniji prag od 95% kako se ne bi slucajno prekinuo.

Za izlaz pritisnite `Q` ili `Esc`. PyAutoGUI sigurnosno zaustavljanje radi pomicanjem pokazivaca u bilo koji kut zaslona.

## Najjednostavnija instalacija (Windows)

Potreban je instalirani Python i kamera. Dvaput kliknite `instaliraj.bat`, a nakon uspjesne instalacije dvaput kliknite `pokreni.bat`.

Pri prvom pokretanju program automatski preuzima MediaPipe model ruke (oko 8 MB), pa je tada potrebna internetska veza.

## Rucna instalacija

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python holomouse.py
```

Ako se otvori pogresna kamera, probajte `python holomouse.py --camera 1`. Za mirniji pokazivac smanjite `--smoothing` (npr. `0.18`), a za brzi povecajte (npr. `0.4`). Aktivno podrucje kamere moze se podesiti s `--margin`. Brzinu scrolla mozete promijeniti s `--scroll-speed 1100` (zadano je 900).

Pokazivac koristi vremenski neovisan filter, pa brzina kamere ne mijenja brzinu misa. Sitni pokreti unutar 9 piksela se ignoriraju. Primjer jos mirnijeg podesavanja:

```powershell
python holomouse.py --dead-zone 14 --smoothing 0.18 --max-speed 1800
```

Kamera daje nove ciljne koordinate svojim FPS-om, ali zasebna petlja pomice mis i interpolira ih na 120 Hz. Aktivno polje je namjerno pomaknuto prema dolje kako bi svi prsti ostali u kadru kada pokazivac ide prema vrhu zaslona. Polozaj se moze dodatno podesiti, primjerice s `--top-margin 0.35 --bottom-margin 0.05`.

Dobro osvjetljenje, jednolicna pozadina i cijela saka u kadru daju najbolje rezultate. Plavi pravokutnik u prozoru predstavlja aktivno podrucje koje se preslikava na cijeli zaslon.

## Provjera

```powershell
python -m unittest -v
```
