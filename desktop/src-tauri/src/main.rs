//! The ScoutOS window. It starts the server that lives beside it, shows it once it is ready, and stops it again.
//!
//! The page comes from the server on this computer and gets no access to Tauri. An update is asked for through the
//! server, which checks that an administrator did it and makes a backup first.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod server;
mod theme;
mod update;

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use tauri::menu::{CheckMenuItem, MenuBuilder, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_opener::OpenerExt;

const WINDOW: &str = "main";
#[cfg(windows)]
const SPLASH: &str = "http://tauri.localhost/index.html";
#[cfg(not(windows))]
const SPLASH: &str = "tauri://localhost/index.html";

/// What the whole app shares.
#[derive(Default)]
pub struct Shell {
    server: Mutex<Option<server::Server>>,
    address: Mutex<Option<Url>>,
    /// Told to the server once it is up, such as why an update did not work.
    news: Mutex<Option<String>>,
    /// The server is being stopped on purpose.
    stopping: AtomicBool,
    keep_running: AtomicBool,
    has_tray: AtomicBool,
    /// The theme the page uses, if one was chosen.
    look: Mutex<Option<theme::Look>>,
}

/// The same folder the server uses. See `data_dir` in backend/scoutos_sidecar.py.
fn data_dir(app: &AppHandle) -> Option<PathBuf> {
    let name = if cfg!(target_os = "linux") { "scoutos" } else { "ScoutOS" };
    app.path().data_dir().ok().map(|folder| folder.join(name))
}

fn keep_running_file(app: &AppHandle) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|folder| folder.join("keep-running"))
}

pub fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(WINDOW) {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

pub fn go_to(app: &AppHandle, url: Url) {
    if let Some(window) = app.get_webview_window(WINDOW) {
        let _ = window.navigate(url);
    }
}

/// Show the start page with a message. `kind` is "say" or "fail".
pub fn splash(app: &AppHandle, kind: &str, message: &str) {
    let mut url = Url::parse(SPLASH).expect("a valid address");
    url.set_query(app.state::<Shell>().look.lock().unwrap().map(|look| format!("theme={}", look.name)).as_deref());
    url.set_fragment(Some(&format!("{kind}={}", message.replace('%', "%25"))));
    go_to(app, url);
}

fn same_place(a: &Url, b: &Url) -> bool {
    a.scheme() == b.scheme() && a.host() == b.host() && a.port_or_known_default() == b.port_or_known_default()
}

/// ScoutOS stays in this window. Everything else belongs in the person's own browser.
fn stays_here(app: &AppHandle, url: &Url) -> bool {
    if matches!(url.scheme(), "tauri" | "about" | "blob") || url.host_str() == Some("tauri.localhost") {
        return true;
    }
    app.state::<Shell>().address.lock().unwrap().as_ref().is_some_and(|home| same_place(home, url))
}

fn open_outside(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

/// A name that does not replace a file that is already there.
fn free_name(folder: &Path, name: &str) -> PathBuf {
    let wanted = Path::new(name);
    let stem = wanted.file_stem().and_then(|s| s.to_str()).unwrap_or("scoutos").to_owned();
    let ending = wanted.extension().and_then(|s| s.to_str()).map(|s| format!(".{s}")).unwrap_or_default();
    (0..)
        .map(|n| folder.join(if n == 0 { format!("{stem}{ending}") } else { format!("{stem} ({n}){ending}") }))
        .find(|path| !path.exists())
        .expect("there is always another number")
}

fn create_window(app: &AppHandle) -> tauri::Result<()> {
    let (on_go, on_open) = (app.clone(), app.clone());
    let look = *app.state::<Shell>().look.lock().unwrap();
    let page = look.map_or("index.html".to_owned(), |look| format!("index.html?theme={}", look.name));
    let window = WebviewWindowBuilder::new(app, WINDOW, WebviewUrl::App(page.into()))
        .title("ScoutOS")
        .visible(false) // until it has its colour
        .theme(look.map(theme::Look::bar))
        .inner_size(1320.0, 860.0)
        .min_inner_size(380.0, 560.0)
        .center()
        .on_navigation(move |url| {
            let stays = stays_here(&on_go, url);
            if !stays {
                open_outside(&on_go, url);
            }
            stays
        })
        .on_new_window(move |url, _| {
            open_outside(&on_open, &url);
            NewWindowResponse::Deny
        })
        .on_download(|webview, event| {
            let app = webview.app_handle();
            match event {
                DownloadEvent::Requested { destination, .. } => {
                    let name = destination.file_name().and_then(|n| n.to_str()).unwrap_or("scoutos-download").to_owned();
                    if let Ok(folder) = app.path().download_dir() {
                        let _ = std::fs::create_dir_all(&folder);
                        *destination = free_name(&folder, &name);
                    }
                }
                DownloadEvent::Finished { path: Some(path), success: true, .. } => {
                    let _ = app.opener().reveal_item_in_dir(path);
                }
                _ => {}
            }
            true
        })
        .on_page_load(|window, load| {
            if load.event() == PageLoadEvent::Finished {
                theme::learn(window.app_handle());
            }
        })
        .build()?;
    theme::paint(&window, look);
    window.show()
}

fn create_tray(app: &AppHandle) -> tauri::Result<()> {
    let shell = app.state::<Shell>();
    let item = |id: &str, text: &str| MenuItem::with_id(app, id, text, true, None::<&str>);
    let keep = CheckMenuItem::with_id(
        app,
        "keep",
        "Keep running when the window is closed",
        true,
        shell.keep_running.load(Ordering::Relaxed),
        None::<&str>,
    )?;
    let menu = MenuBuilder::new(app)
        .items(&[&item("show", "Open ScoutOS")?, &item("browser", "Open in browser")?, &item("folder", "Open data folder")?])
        .separator()
        .item(&keep)
        .separator()
        .item(&item("quit", "Quit")?)
        .build()?;
    let mut tray = TrayIconBuilder::with_id("scoutos").tooltip("ScoutOS").menu(&menu);
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.on_menu_event(move |app, event| match event.id().as_ref() {
        "show" => show_window(app),
        "browser" => {
            if let Some(mut url) = app.state::<Shell>().address.lock().unwrap().clone() {
                let _ = url.set_host(Some("localhost"));
                open_outside(app, &url);
            }
        }
        "folder" => {
            if let Some(folder) = data_dir(app) {
                let _ = app.opener().open_path(folder.to_string_lossy(), None::<&str>);
            }
        }
        "keep" => {
            let on = keep.is_checked().unwrap_or(false);
            app.state::<Shell>().keep_running.store(on, Ordering::Relaxed);
            if let Some(file) = keep_running_file(app) {
                let _ = match (on, file.parent()) {
                    (true, Some(folder)) => std::fs::create_dir_all(folder).and_then(|()| std::fs::write(&file, "")),
                    _ => std::fs::remove_file(&file),
                };
            }
        }
        "quit" => quit(app),
        _ => {}
    })
    .build(app)?;
    shell.has_tray.store(true, Ordering::Relaxed);
    Ok(())
}

/// Close the window at once, and leave when the server has finished.
fn quit(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(WINDOW) {
        let _ = window.hide();
    }
    let app = app.clone();
    std::thread::spawn(move || {
        server::stop(&app);
        app.exit(0);
    });
}

fn main() {
    // Some graphics drivers show an empty window with WebKit's faster way of drawing.
    #[cfg(target_os = "linux")]
    if std::env::var_os("WEBKIT_DISABLE_DMABUF_RENDERER").is_none() {
        std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
    }

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show_window(app)))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Shell::default())
        .setup(|app| {
            let app = app.handle();
            let keep = keep_running_file(app).is_some_and(|file| file.exists());
            app.state::<Shell>().keep_running.store(keep, Ordering::Relaxed);
            *app.state::<Shell>().look.lock().unwrap() = theme::saved(app);
            create_window(app)?;
            if let Err(error) = create_tray(app) {
                eprintln!("No tray icon: {error}"); // some Linux desktops have no place for one
            }
            server::start(app);
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::Focused(false) = event {
                theme::learn(window.app_handle()); // it may have been changed in the meantime
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                let (app, shell) = (window.app_handle(), window.state::<Shell>());
                api.prevent_close();
                if shell.keep_running.load(Ordering::Relaxed) && shell.has_tray.load(Ordering::Relaxed) {
                    let _ = window.hide();
                } else {
                    quit(app);
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("ScoutOS could not open a window");
    app.run(|app, event| {
        if let RunEvent::Exit = event {
            server::stop(app);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_exact_server_counts_as_scoutos() {
        let home = Url::parse("http://127.0.0.1:8088").unwrap();
        for (url, same) in [
            ("http://127.0.0.1:8088/queue?x=1", true),
            ("http://127.0.0.1:8089/", false),
            ("https://127.0.0.1:8088/", false),
            ("http://127.0.0.1.evil.test:8088/", false),
            ("http://localhost:8088/", false),
        ] {
            assert_eq!(same_place(&home, &Url::parse(url).unwrap()), same, "{url}");
        }
    }

    #[test]
    fn downloads_never_replace_a_file() {
        let folder = std::env::temp_dir().join(format!("scoutos-test-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        assert_eq!(free_name(&folder, "a.pdf"), folder.join("a.pdf"));
        std::fs::write(folder.join("a.pdf"), "").unwrap();
        assert_eq!(free_name(&folder, "a.pdf"), folder.join("a (1).pdf"));
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
