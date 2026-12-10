//! Munin desktop shell. The page gets no file, dialog or network permissions of its own:
//! everything goes through the commands below, which only touch paths the user chose.

mod engine;
mod update;

use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use base64::Engine as _;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use tauri::{AppHandle, Manager, State};
use tauri_plugin_clipboard_manager::ClipboardExt;
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;
use tauri_plugin_updater::Update;

/// Images up to this size are shown in the sidebar. Larger ones would slow the page down.
const PREVIEW_LIMIT: u64 = 30 * 1024 * 1024;
const PREVIEW_TYPES: &[(&str, &str)] = &[
    ("jpg", "image/jpeg"),
    ("jpeg", "image/jpeg"),
    ("png", "image/png"),
    ("gif", "image/gif"),
    ("webp", "image/webp"),
    ("bmp", "image/bmp"),
];

#[derive(Default)]
pub struct AppState {
    /// Files the user dropped or picked. Only these may be previewed.
    analyzed: Mutex<HashSet<PathBuf>>,
    /// Reports Munin wrote. Only these may be opened or shown in Finder/Explorer.
    written: Mutex<HashSet<PathBuf>>,
    pending: Mutex<Option<Update>>,
}

#[derive(Serialize)]
struct Info {
    app: String,
    engine: String,
}

#[tauri::command]
async fn info(app: AppHandle) -> Result<Info, String> {
    let engine = tauri::async_runtime::spawn_blocking({
        let app = app.clone();
        move || engine::version(&app)
    })
    .await
    .map_err(|e| e.to_string())??;
    Ok(Info {
        app: app.package_info().version.to_string(),
        engine,
    })
}

#[tauri::command]
async fn pick_file(app: AppHandle) -> Option<String> {
    let picked = app
        .dialog()
        .file()
        .set_title("Vælg en fil til analyse")
        .blocking_pick_file()?;
    picked.into_path().ok().map(|p| p.to_string_lossy().into_owned())
}

#[tauri::command]
async fn analyze(app: AppHandle, state: State<'_, AppState>, path: String) -> Result<Value, String> {
    let path = PathBuf::from(path);
    if path.is_dir() {
        return Err("Det er en mappe. Munin analyserer én fil ad gangen i denne version.".into());
    }
    let report = tauri::async_runtime::spawn_blocking({
        let (app, path) = (app.clone(), path.clone());
        move || engine::analyze(&app, &path)
    })
    .await
    .map_err(|e| e.to_string())??;
    state.analyzed.lock().unwrap().insert(path);
    Ok(report)
}

/// A data: URL for images the webview can show, so the page needs no file access.
#[tauri::command]
async fn preview(state: State<'_, AppState>, path: String) -> Result<Option<String>, String> {
    let path = PathBuf::from(path);
    if !state.analyzed.lock().unwrap().contains(&path) {
        return Err("Kun analyserede filer kan vises.".into());
    }
    let ext = path.extension().and_then(|e| e.to_str()).unwrap_or("").to_lowercase();
    let Some((_, mime)) = PREVIEW_TYPES.iter().find(|(e, _)| *e == ext) else {
        return Ok(None);
    };
    let size = std::fs::metadata(&path).map_err(|e| e.to_string())?.len();
    if size > PREVIEW_LIMIT {
        return Ok(None);
    }
    let bytes = std::fs::read(&path).map_err(|e| e.to_string())?;
    let b64 = base64::engine::general_purpose::STANDARD.encode(bytes);
    Ok(Some(format!("data:{mime};base64,{b64}")))
}

#[tauri::command]
fn copy_text(app: AppHandle, text: String) -> Result<(), String> {
    app.clipboard().write_text(text).map_err(|e| e.to_string())
}

#[derive(Deserialize)]
struct ExportRequest {
    report: Value,
    format: String,
    case: Option<String>,
    analyst: Option<String>,
    include: Vec<String>,
    file_name: String,
}

/// Asks where to save, then lets the engine write the file. Returns the path, or None if cancelled.
#[tauri::command]
async fn export_report(
    app: AppHandle,
    state: State<'_, AppState>,
    req: ExportRequest,
) -> Result<Option<String>, String> {
    let (ext, label) = match req.format.as_str() {
        "pdf" => ("pdf", "PDF"),
        "md" => ("md", "Markdown"),
        other => return Err(format!("Ukendt format: {other}")),
    };
    let mut dialog = app
        .dialog()
        .file()
        .set_title("Gem rapport")
        .set_file_name(format!("{}.{ext}", safe_name(&req.file_name)))
        .add_filter(label, &[ext]);
    if let Ok(docs) = app.path().document_dir() {
        dialog = dialog.set_directory(docs);
    }
    let Some(target) = dialog.blocking_save_file() else {
        return Ok(None);
    };
    let target = target.into_path().map_err(|e| e.to_string())?;
    let written = tauri::async_runtime::spawn_blocking({
        let app = app.clone();
        move || {
            let opts = engine::RenderOptions {
                format: ext,
                case: req.case.as_deref(),
                analyst: req.analyst.as_deref(),
                include: &req.include,
            };
            engine::render(&app, &req.report, &target, &opts)
        }
    })
    .await
    .map_err(|e| e.to_string())??;
    let shown = written.to_string_lossy().into_owned();
    state.written.lock().unwrap().insert(written);
    Ok(Some(shown))
}

fn safe_name(name: &str) -> String {
    let cleaned: String = name
        .chars()
        .map(|c| {
            if "/\\:*?\"<>|".contains(c) || c.is_control() {
                '_'
            } else {
                c
            }
        })
        .collect();
    let trimmed = cleaned.trim().trim_matches('.');
    if trimmed.is_empty() {
        "rapport".into()
    } else {
        trimmed.into()
    }
}

fn written_path(state: &AppState, path: &str) -> Result<PathBuf, String> {
    let path = PathBuf::from(path);
    if state.written.lock().unwrap().contains(&path) {
        Ok(path)
    } else {
        Err("Kun rapporter, Munin selv har gemt, kan åbnes herfra.".into())
    }
}

#[tauri::command]
fn open_written(app: AppHandle, state: State<'_, AppState>, path: String) -> Result<(), String> {
    let path = written_path(&state, &path)?;
    app.opener()
        .open_path(path.to_string_lossy(), None::<&str>)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn reveal_written(app: AppHandle, state: State<'_, AppState>, path: String) -> Result<(), String> {
    let path = written_path(&state, &path)?;
    app.opener()
        .reveal_item_in_dir(Path::new(&path))
        .map_err(|e| e.to_string())
}

/// Opens OpenStreetMap in the user's browser. The page asks first; Munin itself makes no request.
#[tauri::command]
fn open_map(app: AppHandle, lat: f64, lon: f64) -> Result<(), String> {
    if !(-90.0..=90.0).contains(&lat) || !(-180.0..=180.0).contains(&lon) {
        return Err("Ugyldige koordinater.".into());
    }
    let url = format!("https://www.openstreetmap.org/?mlat={lat:.6}&mlon={lon:.6}#map=16/{lat:.6}/{lon:.6}");
    app.opener().open_url(url, None::<&str>).map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(AppState::default())
        .invoke_handler(tauri::generate_handler![
            info,
            pick_file,
            analyze,
            preview,
            copy_text,
            export_report,
            open_written,
            reveal_written,
            open_map,
            update::check_update,
            update::install_update,
        ])
        .run(tauri::generate_context!())
        .expect("error while running Munin");
}
