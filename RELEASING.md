# Udgivelse

GitHub Actions bygger Mac (Apple Silicon, `.dmg`) og Windows (NSIS, `.exe`), når der pushes et tag `v*`. Se `.github/workflows/release.yml`.

## Én gang: updater-nøgle

Opdateringer signeres med en nøgle, der er uafhængig af Apple- og Microsoft-signering.

```sh
cd app
npx tauri signer generate -w ~/.tauri/munin.key
```

1. Vælg et kodeord, når du bliver spurgt.
2. Kopiér den offentlige nøgle (indholdet af `~/.tauri/munin.key.pub`) ind i `plugins.updater.pubkey` i `app/src-tauri/tauri.conf.json` og commit.
3. Læg den private nøgle og kodeordet som secrets i repoet:

   ```sh
   gh secret set TAURI_SIGNING_PRIVATE_KEY < ~/.tauri/munin.key
   gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD
   ```

4. Gem `~/.tauri/munin.key` og kodeordet et sikkert sted (fx en adgangskodeboks). Mister du dem, kan installerede apps ikke opdatere længere.

CI-jobbet `updater key` signerer en testfil med de to secrets og tjekker den mod den offentlige nøgle. Fejler det, passer kodeord og nøgle ikke sammen.

## Hver udgivelse

1. Sæt samme version i `app/package.json` og `app/src-tauri/Cargo.toml` (fx `0.1.0-beta.2`). Kør `cargo check` i `app/src-tauri`, så `Cargo.lock` følger med. Commit og push til `main`.
2. Lav et annoteret tag. Brødteksten bliver ændringerne i opdateringsdialogen, én linje pr. punkt med `- `:

   ```sh
   git tag -a v0.1.0-beta.2 -m "Munin 0.1.0-beta.2" -m "- Rettet: ...
   - Nyt: ..."
   git push origin v0.1.0-beta.2
   ```

3. Workflowet stopper, hvis tag og versioner ikke passer sammen.
4. Byggene starter først, når CI på samme commit er færdig (jobbet `wait for CI`). CI og udgivelsen kører begge på `macos-15`, og når de står i kø samtidig, annullerer GitHub ofte den ene efter 15 minutter uden maskine.
5. Bliver Mac-jobbet alligevel annulleret, kør kun det igen: `gh run rerun <run-id> --failed`.

## Kanaler

- **Beta:** version med bindestreg (`0.2.0-beta.1`). Udgives som pre-release.
- **Stabil:** version uden (`0.2.0`). Bliver "latest" på GitHub.
- Stabil-kanalen læser `releases/latest/download/latest.json`.
- Beta-kanalen læser manifestet på den faste pre-release `beta-channel`. Workflowet lægger hver udgivelse dér, beta og stabil, så beta-brugere også får nye stabile versioner.

## Usigneret i dag

Appen er ad hoc-signeret på Mac og usigneret på Windows, indtil der betales for signering (se `PLAN.md`).

- **Mac:** En `.dmg` hentet fra GitHub bliver stoppet af Gatekeeper ("beskadiget" eller "kan ikke åbnes"). Til egen test: træk Munin til Programmer, og kør `xattr -cr /Applications/Munin.app`.
- **Windows:** SmartScreen advarer. Vælg "Flere oplysninger" og "Kør alligevel".
