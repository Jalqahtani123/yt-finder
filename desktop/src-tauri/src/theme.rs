//! The look of the window before the page is there, so that a dark theme never starts with a white flash.
//!
//! The page decides on its theme and keeps it in its own storage. This only remembers the name for the next start.
//! The colours are the ones of frontend/src/styles/tokens.css, which scripts/check_contrast.py compares.

use std::path::PathBuf;

use tauri::webview::Color;
use tauri::{AppHandle, Manager, Theme, WebviewWindow};

use crate::{same_place, Shell, WINDOW};

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Look {
    pub name: &'static str,
    canvas: Color,
}

const LOOKS: [Look; 4] = [
    Look { name: "graphite", canvas: Color(0x14, 0x16, 0x1A, 0xFF) },
    Look { name: "paper", canvas: Color(0xF6, 0xF3, 0xEC, 0xFF) },
    Look { name: "forest", canvas: Color(0x11, 0x1A, 0x16, 0xFF) },
    Look { name: "midnight-ink", canvas: Color(0x06, 0x08, 0x0F, 0xFF) },
];

/// What was chosen in the page. Nothing, if it follows the system. The same key as in frontend/public/theme.js.
const ASK: &str = "(() => { try { return localStorage.getItem('scoutos.theme') || '' } catch { return '' } })()";

impl Look {
    fn named(name: &str) -> Option<Look> {
        LOOKS.into_iter().find(|look| look.name == name)
    }

    fn of(system: Theme) -> Look {
        LOOKS[usize::from(system == Theme::Light)]
    }

    /// For the title bar.
    pub fn bar(self) -> Theme {
        if self.name == "paper" { Theme::Light } else { Theme::Dark }
    }
}

fn file(app: &AppHandle) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|folder| folder.join("theme"))
}

pub fn saved(app: &AppHandle) -> Option<Look> {
    Look::named(std::fs::read_to_string(file(app)?).ok()?.trim())
}

fn save(app: &AppHandle, look: Option<Look>) {
    let Some(file) = file(app) else { return };
    let _ = match (look, file.parent()) {
        (Some(look), Some(folder)) => std::fs::create_dir_all(folder).and_then(|()| std::fs::write(&file, look.name)),
        _ => std::fs::remove_file(&file),
    };
}

/// Paint what is behind the page. Without a choice that is the light or the dark look of the system.
pub fn paint(window: &WebviewWindow, look: Option<Look>) {
    let _ = window.set_theme(look.map(Look::bar));
    let shown = look.unwrap_or_else(|| Look::of(window.theme().unwrap_or(Theme::Dark)));
    let _ = window.set_background_color(Some(shown.canvas));
}

/// Look up which theme the page uses now. The answer is only ever one of the four names.
pub fn learn(app: &AppHandle) {
    let Some(window) = app.get_webview_window(WINDOW) else { return };
    let home = app.state::<Shell>().address.lock().unwrap().clone();
    if !matches!((home, window.url()), (Some(home), Ok(url)) if same_place(&home, &url)) {
        return; // the start page has nothing to say about it
    }
    let (app, painted) = (app.clone(), window.clone());
    let _ = window.eval_with_callback(ASK, move |answer| {
        let look = Look::named(answer.trim_matches('"'));
        let shell = app.state::<Shell>();
        let before = std::mem::replace(&mut *shell.look.lock().unwrap(), look);
        if before != look {
            save(&app, look);
            paint(&painted, look);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_four_themes_are_known() {
        for look in LOOKS {
            assert_eq!(Look::named(look.name), Some(look));
        }
        for other in ["", "null", "Graphite", "light", "../../etc/passwd"] {
            assert_eq!(Look::named(other), None, "{other}");
        }
    }

    #[test]
    fn without_a_choice_the_system_decides() {
        assert_eq!(Look::of(Theme::Light).name, "paper");
        assert_eq!(Look::of(Theme::Dark).name, "graphite");
        assert_eq!(Look::of(Theme::Light).bar(), Theme::Light);
        assert!(LOOKS.iter().filter(|look| look.bar() == Theme::Light).count() == 1);
    }
}
