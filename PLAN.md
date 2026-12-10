# Munin

Søsterværktøj til Hugin. Hugin er vejviseren til værktøjerne; Munin er hukommelsen: analyse, lagring og overblik over filer og fund.

Status: fase 1 bygget som app (2026-12-10). Mangler updater-nøgle og første release (se `RELEASING.md`).

## Forhold til Hugin

- Selvstændigt projekt. Ingen kobling, ingen delt database eller API.
- Samme familie: samme mørke stil og samme messing-accent (`#d4b07a`) som Hugin, selvom Munins logo er sølv. Sølv som accent blev afprøvet og fravalgt 2026-12-09. Brugerfladen er HTML/CSS/JS, så Hugins stil kan genbruges.
- Logo: `assets/brand/munin-original.jpeg`, beskåret som Hugins af `assets/brand/make_icons.py` (ikon, favicon, fuld udgave, app-ikon til Dock/proceslinje og en lys udgave til PDF).
- Ikke samme driftsform: Munin er en desktop-app, ikke Docker på localhost (se Beslutninger).
- Navnet: Odins to ravne. Hugin = tanke, Munin = hukommelse.

## Kerneidé

- Filanalyse: træk en fil ind, få alt at vide om den.
- Overblik: peg på en mappe, se hvad der er i den, og hvad der går igen på tværs.
- Hukommelse: gemme fund og noter, finde dem igen, se sammenhænge.

## Beslutninger (2026-12-09)

- **Desktop-app til macOS og Windows** med samme oplevelse på begge. Skal kunne sendes til andre, ikke kun bruges selv.
- **Målmaskiner:** Apple Silicon M4 med 16 GB RAM, og Windows-maskiner med cirka samme kraft.
- **Alt kører lokalt.** Filer og fund forlader ikke maskinen.
- **AI kommer senere** (fase 3), men skal køre lokalt på målmaskinerne.
- **Ingen Docker.** Tungt på Windows og forkert til en app, andre skal installere.

## Arkitektur

- **Skal:** Tauri 2. Giver .dmg og en NSIS-installer (.exe), lille app og en tilladelsesmodel, hvor netværk kan slås helt fra.
- **Windows-installer: NSIS, ikke .msi** (besluttet 2026-12-10). WiX/.msi afviser versioner som `0.2.0-beta.1`, og beta-kanalen har brug for dem.
- **Brugerflade:** HTML/CSS/JS i Tauri-vinduet. Ingen eksterne ressourcer.
- **Analysemotor:** Python, pakket med PyInstaller pr. platform. Kan også køres alene som CLI, hvilket gør den let at teste.
  - Pakkes som mappe og lægges i appen som ressource. Rust starter den direkte (besluttet 2026-12-10). Én fil (`--onefile`) pakker sig selv ud ved hvert kald: 1,6 s pr. analyse mod 0,2 s.
  - Eksport sender den viste rapport til motoren (`render`), så PDF'en er præcis det, brugeren så.
- **Lager:** SQLite krypteret med SQLCipher, låst med adgangskode. Ligger i brugerens app-datamappe.
- **Lokal AI (fase 3):** llama.cpp (`llama-server`) pakket med som sidecar, så brugeren ikke skal installere Ollama eller andet. Metal på Mac, Vulkan eller CUDA på Windows.
- **Build:** Tauri krydskompilerer ikke godt. GitHub Actions bygger på `macos-latest` og `windows-latest`.
- Fallback, hvis Tauri + sidecar bliver for tungt: Python + pywebview (samme brugerflade, ét sprog, større app).

## Fortrolighed

- Ingen netværkskald fra appen. Håndhæves i Tauri-konfiguration og CSP, ikke kun som løfte. Skal kunne verificeres med Little Snitch eller Windows Firewall.
- Originalfiler åbnes kun til læsning. Hash ved import, så det kan vises, at filen er uændret.
- Ingen telemetri.
- Opdateringer: kun når brugeren trykker "Søg efter opdatering" (se Opdateringer). Det er appens eneste netværkskald.
- AI-model hentes én gang, når brugeren selv beder om det. Skal også kunne indlæses fra en fil til maskiner uden net.

## Opdateringer (besluttet 2026-12-09)

- Knappen "Søg efter opdatering" skal være let at finde og let at bruge: ét klik viser ny version og ændringer, ét klik mere installerer og genstarter.
- Ingen automatisk tjek ved opstart. Kaldet sender kun version og platform og går kun til release-stedet.
- To kanaler: **Stabil** (standard) og **Beta** (til at prøve nyt af). Kanal vælges i indstillinger.
- Tauri updater-plugin. Opdateringer signeres med en updater-nøgle, som er uafhængig af Apple/Microsoft-signering, så det virker allerede under egen test.
- Releases bygges af GitHub Actions og lægges på GitHub Releases; betaversioner som pre-releases med et separat manifest.

## Distribution til andre

- macOS: kræver Apple Developer Program (99 USD/år) for signering og notarisering. Ellers blokerer Gatekeeper.
- Windows: kræver kodesignering for at undgå SmartScreen-advarsel. Billigste vej er Azure Trusted Signing; alternativt et OV-certifikat.
- Uden signering kan appen bruges, men andre får advarsler. Godt nok til egen test, ikke til udsendelse.

## Faser

### Fase 1: Fil ind, rapport ud (ingen AI)

Fire filtyper først (besluttet 2026-12-09): billeder, PDF, Office, e-mail. Andre filer får grundinfo (type, hashes, entropi, tekstudtræk).

- Filtype ud fra indhold (magic bytes), ikke endelse. Hashes (SHA-256, MD5), størrelse, tidsstempler.
- Billeder: EXIF, GPS, kamera, redigeringssoftware.
- PDF: forfatter, oprettet/ændret, producer-program, inkrementelle versioner, indlejret JavaScript, vedhæftninger.
- Office (.docx/.xlsx/.pptx og gamle .doc/.xls/.ppt): forfatter, sidst gemt af, firma, skabelon, kommentarer, sporede ændringer, skjulte ark, makroer, eksterne links.
- E-mail (.eml/.msg): headers, rute, vedhæftninger.
- Arkiver: indholdsliste.
- Tekst: udtræk af e-mails, telefonnumre, URL'er, domæner, IP'er, IBAN, CPR-numre.
- Entropi og strenge (tegn på kryptering eller skjult indhold).
- Rapport i appen. Eksport som **PDF er standard** (forhåndsvisning af PDF'en i dialogen er udskudt) (det format, man oftest arbejder med): én knap eller ⌘E/Ctrl+E, valgfri sag og "udarbejdet af", A4 med logo, sidetal, motorversion og SHA-256. Markdown som sekundært format. PDF'en laves af motoren med indbygget skrifttype, så den er ens på Mac og Windows.
- "Søg efter opdatering" med stabil- og beta-kanal, så nye versioner er lette at prøve fra start.

### Fase 2: Overblik og hukommelse

- Peg på en mappe: indeksér alt.
- Fordeling på filtyper, dubletter via hash, tidslinje fra metadata, forfattere.
- Entiteter på tværs af filer (samme e-mail, person eller domæne i flere filer).
- Fritekstsøgning (SQLite FTS5).
- OCR af scanninger og skærmbilleder med en motor, der kan pakkes med på begge platforme.
- Krypteret lager.

### Fase 3: Lokal AI

- Resumé af en fil og spørgsmål til indholdet.
- Semantisk søgning med en lille lokal embedding-model.
- Model i størrelsen 7–8B, kvantiseret (ca. 5 GB). Kører fint på M4 med 16 GB; skal testes på Windows-målmaskinen.
- Lokale modeller er svagere end de store cloud-modeller. Gode til resumé og udtræk, svagere til dybere ræsonnement.

### Fase 4: Sager og rapport

- Sager som øverste niveau, med filer og fund under hver sag.
- Tidslinje pr. sag.
- Kildeangivelse og tidsstempel på hvert fund (hvor, hvornår, med hvilket værktøj).
- Eksport til rapport (Markdown/PDF).

## Udskudt

- Notefunktion (frie noter, faste felter, import fra Obsidian): venter til der er en klar idé. Byg ikke noget til noter indtil da.

## Åbne spørgsmål

- Repoet er offentligt (tjekket 2026-12-10), så updateren henter fra GitHub Releases. Bliver det privat, skal releases ligge et andet sted.
- Hvornår betales for signering: før første udsendelse til andre, ikke før.
