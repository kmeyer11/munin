# munin-engine

Munins analysemotor. Læser én fil lokalt og giver en rapport: filtype ud fra indhold, hashes, metadata, fund og entiteter (e-mails, URL'er, IP'er, telefonnumre, IBAN, CPR). Ingen netværkskald.

Desktop-appen kalder motoren som sidecar og læser JSON fra stdout. Den kan også bruges alene fra terminalen.

## Brug

```sh
cd engine
uv sync
uv run munin-engine analyze sti/til/fil.pdf             # JSON
uv run munin-engine analyze sti/til/fil.pdf --format md # Markdown-rapport
uv run munin-engine analyze sti/til/fil.pdf --format pdf --out rapport.pdf --case "Sag 117" --analyst "KM"

# Rapport ud fra JSON, appen allerede har (fil eller - for stdin). Filen læses ikke igen.
uv run munin-engine render rapport.json --format pdf --out rapport.pdf --include findings,file
```

`--include` vælger dele: `findings`, `details` (alle afsnit undtagen filen), `entities`, `file`. Standard er alle.

PDF-rapporten bruger de indbyggede DejaVu-skrifttyper (`src/munin_engine/assets/fonts/`, fri licens), så den ser ens ud på macOS og Windows og kan vise alle tegn fra filen.

## Understøttet

| Type | Hvad der læses |
| --- | --- |
| Billeder (JPEG, PNG, HEIC, TIFF, WebP, GIF, BMP) | EXIF, GPS, kamera og serienumre, software, XMP-historik, PNG-tekst |
| PDF | Metadata, XMP, gemte versioner, JavaScript/handlinger, vedhæftninger, links, tekst |
| Office (.docx/.xlsx/.pptx, .doc/.xls/.ppt) | Forfatter og sidst gemt af, firma, skabelon, sporede ændringer, slettet og skjult tekst, kommentarer, skjulte ark og dias, makroer, eksterne links |
| E-mail (.eml, .msg) | Headers, rute (Received), SPF/DKIM/DMARC, spoofing-tegn, vedhæftninger med hash |
| ZIP | Indholdsliste, krypterede filer, zip-bombe-tegn |
| Alt andet | Type, hashes, entropi, tekst eller strenge til entiteter |

Kendte huller: tekst i gamle .doc/.xls læses kun som strenge. `.msg` er ikke dækket af tests endnu (kræver en rigtig Outlook-fil som testdata). Ingen OCR (fase 2).

## Udvikling

```sh
uv run pytest
```

Koden ligger i `src/munin_engine/`: `detect.py` (filtype), `core.py` (fælles flow), `analyzers/` (én fil pr. type), `entities.py`, `markdown.py`, `pdfreport.py`, `cli.py`.
