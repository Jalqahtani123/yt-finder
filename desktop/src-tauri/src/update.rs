//! Replaces the program with a newer, signed one. The data folder is never involved.

use std::time::Duration;

use tauri::{AppHandle, Manager};
use tauri_plugin_updater::UpdaterExt;

use crate::{server, splash, Shell};

/// For the whole download. Without one, a connection that goes quiet would block updates until a restart.
const LIMIT: Duration = Duration::from_secs(30 * 60);

/// Only builds made with a signing key can check that an update is genuine. See docs/RELEASING.md.
pub fn configured(app: &AppHandle) -> bool {
    app.config().plugins.0.get("updater").is_some_and(|updater| {
        updater["pubkey"].as_str().is_some_and(|key| !key.is_empty())
            && updater["endpoints"].as_array().is_some_and(|list| !list.is_empty())
    })
}

/// Called once the server has made a backup.
pub fn install(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        match run(&app).await {
            Ok(true) => app.restart(),
            Ok(false) => server::report(&app, "current", None, ""),
            Err(error) => {
                let message = format!("The update did not work, and nothing was changed: {error}");
                if app.state::<Shell>().server.lock().unwrap().is_some() {
                    return server::report(&app, "failed", None, &message);
                }
                *app.state::<Shell>().news.lock().unwrap() = Some(message);
                server::start(&app);
            }
        }
    });
}

async fn run(app: &AppHandle) -> Result<bool, Box<dyn std::error::Error + Send + Sync>> {
    let updater = app.updater_builder().timeout(LIMIT).build()?;
    let Some(update) = updater.check().await? else { return Ok(false) };
    let (mut done, mut shown) = (0, 0);
    // The signature is checked here, before anything is stopped or replaced.
    let file = update
        .download(
            |part, total| {
                done += part as u64;
                let percent = total.map_or(0, |total| done * 100 / total.max(1));
                if percent > shown {
                    shown = percent;
                    server::report(app, "downloading", Some(percent), "");
                }
            },
            || {},
        )
        .await?;
    server::report(app, "installing", None, "");
    splash(app, "say", "Installing the update. ScoutOS opens again by itself.");
    let handle = app.clone();
    tauri::async_runtime::spawn_blocking(move || server::stop(&handle)).await?;
    update.install(file)?; // on Windows the installer takes over here and this program ends
    Ok(true)
}
