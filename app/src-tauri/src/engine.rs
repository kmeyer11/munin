//! Runs the Python engine that ships as a bundle resource (see scripts/build-sidecar.py).

use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use serde_json::Value;
use tauri::{AppHandle, Manager};

const EXE: &str = if cfg!(windows) {
    "munin-engine.exe"
} else {
    "munin-engine"
};

fn exe(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app
        .path()
        .resource_dir()
        .map_err(|e| format!("Kan ikke finde appens ressourcer: {e}"))?;
    let path = dir.join("engine").join(EXE);
    if path.is_file() {
        Ok(path)
    } else {
        Err(format!("Motoren mangler: {}", path.display()))
    }
}

fn command(app: &AppHandle) -> Result<Command, String> {
    let mut cmd = Command::new(exe(app)?);
    cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // CREATE_NO_WINDOW: no console flashes up for each analysis.
        cmd.creation_flags(0x0800_0000);
    }
    Ok(cmd)
}

/// The engine always answers with one JSON object; `{"error": ...}` means it failed.
fn parse(stdout: &[u8], stderr: &[u8]) -> Result<Value, String> {
    let value: Value = serde_json::from_slice(stdout).map_err(|_| {
        let err = String::from_utf8_lossy(stderr);
        let line = err.lines().rev().find(|l| !l.trim().is_empty()).unwrap_or("intet svar");
        format!("Motoren gav et uventet svar: {line}")
    })?;
    match value.get("error").and_then(Value::as_str) {
        Some(msg) => Err(msg.to_string()),
        None => Ok(value),
    }
}

pub fn version(app: &AppHandle) -> Result<String, String> {
    let out = command(app)?.arg("--version").output().map_err(|e| e.to_string())?;
    Ok(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

pub fn analyze(app: &AppHandle, path: &Path) -> Result<Value, String> {
    let out = command(app)?
        .arg("analyze")
        .arg(path)
        .output()
        .map_err(|e| format!("Kunne ikke starte motoren: {e}"))?;
    parse(&out.stdout, &out.stderr)
}

pub struct RenderOptions<'a> {
    pub format: &'a str,
    pub case: Option<&'a str>,
    pub analyst: Option<&'a str>,
    pub include: &'a [String],
}

/// Renders a report the app already holds. The JSON goes in on stdin, so the file is not read again.
pub fn render(app: &AppHandle, report: &Value, out_path: &Path, opts: &RenderOptions) -> Result<PathBuf, String> {
    let mut cmd = command(app)?;
    cmd.stdin(Stdio::piped())
        .args(["render", "-", "--format", opts.format, "--out"])
        .arg(out_path)
        .args(["--include", &opts.include.join(",")]);
    if let Some(case) = opts.case.filter(|s| !s.trim().is_empty()) {
        cmd.args(["--case", case.trim()]);
    }
    if let Some(analyst) = opts.analyst.filter(|s| !s.trim().is_empty()) {
        cmd.args(["--analyst", analyst.trim()]);
    }
    let mut child = cmd.spawn().map_err(|e| format!("Kunne ikke starte motoren: {e}"))?;
    let json = serde_json::to_vec(report).map_err(|e| e.to_string())?;
    child
        .stdin
        .take()
        .expect("stdin is piped")
        .write_all(&json)
        .map_err(|e| format!("Kunne ikke sende rapporten til motoren: {e}"))?;
    let out = child.wait_with_output().map_err(|e| e.to_string())?;
    let value = parse(&out.stdout, &out.stderr)?;
    value
        .get("written")
        .and_then(Value::as_str)
        .map(PathBuf::from)
        .ok_or_else(|| "Motoren skrev ikke filen.".to_string())
}
