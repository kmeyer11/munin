//! "Søg efter opdatering": the app's only network call, and only when the user clicks.

use serde::Serialize;
use tauri::ipc::Channel;
use tauri::{AppHandle, State};
use tauri_plugin_updater::{Error, Update, UpdaterExt};
use url::Url;

use crate::AppState;

// GitHub's "latest" skips pre-releases, so it is the stable channel as is.
// Betas go to a rolling pre-release tagged beta-channel, whose manifest always
// points at the newest release of either kind (see .github/workflows/release.yml).
const STABLE: &str = "https://github.com/kmeyer11/munin/releases/latest/download/latest.json";
const BETA: &str = "https://github.com/kmeyer11/munin/releases/download/beta-channel/latest.json";

#[derive(Serialize)]
pub struct Found {
    version: String,
    current: String,
    /// Unix seconds; the page formats it.
    date: Option<i64>,
    notes: Option<String>,
}

#[derive(Clone, Serialize)]
pub struct Progress {
    downloaded: u64,
    total: Option<u64>,
}

#[tauri::command]
pub async fn check_update(
    app: AppHandle,
    state: State<'_, AppState>,
    channel: String,
) -> Result<Option<Found>, String> {
    let endpoint = match channel.as_str() {
        "beta" => BETA,
        "stable" => STABLE,
        other => return Err(format!("Ukendt kanal: {other}")),
    };
    let updater = app
        .updater_builder()
        .endpoints(vec![Url::parse(endpoint).expect("valid url")])
        .map_err(|e| e.to_string())?
        .build()
        .map_err(|e| e.to_string())?;
    let update = match updater.check().await {
        Ok(update) => update,
        Err(Error::ReleaseNotFound) => {
            return Err(if channel == "stable" {
                "Der er ingen stabil version endnu. Vælg Beta for at få den nyeste.".into()
            } else {
                "Der er ingen beta-version at hente endnu.".into()
            })
        }
        Err(e) => return Err(format!("Kunne ikke søge: {e}")),
    };
    let found = update.as_ref().map(|u| Found {
        version: u.version.clone(),
        current: u.current_version.clone(),
        date: u.date.map(|d| d.unix_timestamp()),
        notes: u.body.clone(),
    });
    *state.pending.lock().unwrap() = update;
    Ok(found)
}

#[tauri::command]
pub async fn install_update(
    app: AppHandle,
    state: State<'_, AppState>,
    progress: Channel<Progress>,
) -> Result<(), String> {
    let update: Update = state
        .pending
        .lock()
        .unwrap()
        .take()
        .ok_or("Søg efter opdatering først.")?;
    let mut downloaded = 0u64;
    update
        .download_and_install(
            |chunk, total| {
                downloaded += chunk as u64;
                let _ = progress.send(Progress { downloaded, total });
            },
            || {},
        )
        .await
        .map_err(|e| match e {
            Error::Minisign(_) | Error::SignatureUtf8(_) | Error::Base64(_) => {
                "Signaturen passer ikke. Opdateringen er ikke installeret.".to_string()
            }
            e => format!("Opdateringen mislykkedes: {e}"),
        })?;
    app.restart();
}
