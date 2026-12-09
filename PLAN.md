# Munin

Søsterværktøj til Hugin. Hugin er vejviseren til værktøjerne; Munin er hukommelsen: lagring, analyse og overblik over det, man finder.

Status: idé. Intet bygget endnu (oprettet 2026-12-09).

## Forhold til Hugin

- Selvstændigt projekt. Ingen kobling, ingen delt database eller API.
- Samme familie: samme mørke stil, messing-accent og samme måde at køre på (Docker, localhost, let at dele).
- Navnet: Odins to ravne. Hugin = tanke, Munin = hukommelse.

## Kerneidé (fra første samtale)

- Informationslagring: gemme fund, noter, links, skærmbilleder.
- Analyse: se sammenhænge mellem det, der er gemt.
- Hukommelse: kunne finde ting igen senere.

## Mulige retninger (ikke besluttet)

- Sager/undersøgelser som øverste niveau, med fund under hver sag.
- Entiteter: personer, brugernavne, emails, domæner, telefonnumre, med links mellem dem.
- Tidslinje pr. sag.
- Kildeangivelse og tidsstempel på hvert fund (hvor, hvornår, med hvilket værktøj).
- Eksport til rapport (Markdown/PDF).

## Afgrænsninger at huske

- Kører lokalt. Følsomme data forlader ikke maskinen.
- Kræver sandsynligvis lagring (fx SQLite i en volume), så det bliver tungere end Hugin.
- Overvej kryptering af data i hvile.

## Åbne spørgsmål

- Hvad er den vigtigste ene ting Munin skal gøre i første version?
- Én bruger, eller deling med andre?
- Skal data kunne importeres fra eksisterende noter (fx Obsidian)?
- Hvor meget struktur: frie noter eller faste felter?
