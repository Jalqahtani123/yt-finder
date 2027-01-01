//! Starts, follows and stops the server. See backend/scoutos_sidecar.py for the other side.

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::Ordering;
use std::time::{Duration, Instant};

use serde_json::Value;
use tauri::{AppHandle, Manager, Url};

use crate::{go_to, splash, update, Shell};

/// A large database can take a while to back up and convert after an update.
const START_LIMIT: Duration = Duration::from_secs(600);
/// Longer than the server itself allows for its work to end.
const STOP_LIMIT: Duration = Duration::from_secs(25);

pub struct Server {
    child: Child,
    /// Closing this asks the server to stop. That also happens if this program crashes.
    input: Option<ChildStdin>,
}

pub fn start(app: &AppHandle) {
    let shell = app.state::<Shell>();
    shell.stopping.store(false, Ordering::SeqCst);
    *shell.address.lock().unwrap() = None;
    match spawn(app) {
        Ok((server, output)) => {
            *shell.server.lock().unwrap() = Some(server);
            let app = app.clone();
            std::thread::spawn(move || follow(&app, output));
        }
        Err(error) => splash(app, "fail", &format!("ScoutOS could not start its server: {error}")),
    }
}

fn spawn(app: &AppHandle) -> std::io::Result<(Server, ChildStdout)> {
    let name = if cfg!(windows) { "scoutos-sidecar.exe" } else { "scoutos-sidecar" };
    let mut command = Command::new(tauri::utils::platform::current_exe()?.with_file_name(name));
    command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
    command.env("SCOUTOS_UPDATER", if update::configured(app) { "1" } else { "0" });
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // no console window
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    let mut child = command.spawn()?;
    let output = child.stdout.take().expect("a piped output");
    let input = child.stdin.take();
    Ok((Server { child, input }, output))
}

fn follow(app: &AppHandle, output: ChildStdout) {
    let mut failed = false;
    for line in BufReader::new(output).lines().map_while(Result::ok) {
        let Ok(message) = serde_json::from_str::<Value>(&line) else { continue };
        match message["event"].as_str() {
            Some("listening") => {
                if let Some(url) = message["url"].as_str().and_then(|url| Url::parse(url).ok()) {
                    let app = app.clone();
                    std::thread::spawn(move || open_when_ready(&app, url));
                }
            }
            Some("error") => {
                failed = true;
                splash(app, "fail", message["message"].as_str().unwrap_or("ScoutOS could not start"));
            }
            Some("install_update") => update::install(app),
            _ => {}
        }
    }
    if !failed && !app.state::<Shell>().stopping.load(Ordering::SeqCst) {
        splash(app, "fail", "ScoutOS stopped unexpectedly. Close this window and open it again. Your data is safe.");
    }
}

fn open_when_ready(app: &AppHandle, url: Url) {
    let shell = app.state::<Shell>();
    let port = url.port_or_known_default().unwrap_or(80);
    let end = Instant::now() + START_LIMIT;
    while !healthy(port) {
        let gone = shell.server.lock().unwrap().as_mut().is_none_or(|s| !matches!(s.child.try_wait(), Ok(None)));
        if gone {
            return; // `follow` says why
        }
        if Instant::now() > end {
            return splash(app, "fail", "ScoutOS is taking too long to start. Close this window and try again.");
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    *shell.address.lock().unwrap() = Some(url.clone());
    go_to(app, url);
    let news = shell.news.lock().unwrap().take();
    if let Some(news) = news {
        report(app, "failed", None, &news);
    }
}

fn healthy(port: u16) -> bool {
    let ask = || -> std::io::Result<bool> {
        let address = SocketAddr::from(([127, 0, 0, 1], port));
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_secs(1))?;
        stream.set_read_timeout(Some(Duration::from_secs(5)))?;
        stream.write_all(format!("GET /api/health HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n").as_bytes())?;
        let mut answer = [0; 12];
        stream.read_exact(&mut answer)?;
        Ok(answer.ends_with(b" 200"))
    };
    ask().unwrap_or(false)
}

/// Tell the server, and so the person in Settings, how an update is going.
pub fn report(app: &AppHandle, state: &str, percent: Option<u64>, message: &str) {
    let line = serde_json::json!({ "event": "update", "state": state, "percent": percent, "message": message });
    if let Some(input) = app.state::<Shell>().server.lock().unwrap().as_mut().and_then(|s| s.input.as_mut()) {
        let _ = writeln!(input, "{line}").and_then(|()| input.flush());
    }
}

/// Ask the server to finish and wait until its files are closed. Safe to call twice.
pub fn stop(app: &AppHandle) {
    let shell = app.state::<Shell>();
    shell.stopping.store(true, Ordering::SeqCst);
    let Some(mut server) = shell.server.lock().unwrap().take() else { return };
    drop(server.input.take());
    let end = Instant::now() + STOP_LIMIT;
    while Instant::now() < end {
        if !matches!(server.child.try_wait(), Ok(None)) {
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    kill_all(&mut server.child);
}

/// The server is two processes: one that unpacked it, and the one that does the work.
fn kill_all(child: &mut Child) {
    let id = child.id();
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = Command::new("taskkill").args(["/T", "/F", "/PID", &id.to_string()]).creation_flags(0x0800_0000).status();
    }
    #[cfg(unix)]
    let _ = Command::new("kill").args(["-KILL", "--", &format!("-{id}")]).status();
    let _ = child.kill();
    let _ = child.wait();
}
