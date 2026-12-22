//! `open "App"` on Windows: bring its window forward when it has one, else start it from the Start menu's list
//! (`terminal_velocity_client_core::apps`).

use std::process::Command;

use terminal_velocity_client_core::apps;
use windows::Win32::Foundation::HWND;
use windows::Win32::System::Threading::{AttachThreadInput, GetCurrentThreadId};
use windows::Win32::UI::WindowsAndMessaging::{
    BringWindowToTop, GetForegroundWindow, GetWindowThreadProcessId, IsIconic, IsWindowVisible, SW_RESTORE,
    SetForegroundWindow, ShowWindow,
};

use super::probe;
use crate::winlist;

pub fn open(name: &str) -> Result<String, String> {
    let list = apps::load();
    let (app, id) = apps::pick(name, &list).ok_or_else(|| format!("bad_command: no installed app called {name:?}"))?;
    if let Some(h) = window_of(app)
        && bring_forward(h)
    {
        return Ok(app.to_string());
    }
    Command::new("explorer.exe")
        .arg(format!("shell:AppsFolder\\{id}"))
        .spawn()
        .map_err(|e| format!("bad_command: could not start {app}: {e}"))?;
    Ok(app.to_string())
}

/// The topmost window of `app`: titled exactly so, or "document - App" as most apps do.
fn window_of(app: &str) -> Option<HWND> {
    let want = app.to_lowercase();
    probe::raw_windows().iter().find_map(|w| {
        let h = probe::hwnd(w.hwnd);
        // SAFETY: a stale handle only makes this false.
        if !unsafe { IsWindowVisible(h) }.as_bool() || winlist::is_shell_window(&probe::class_name(h)) {
            return None;
        }
        let t = probe::title(w.hwnd).to_lowercase();
        (t == want || t.ends_with(&format!(" - {want}"))).then_some(h)
    })
}

fn bring_forward(h: HWND) -> bool {
    // SAFETY: plain window calls on a handle from the live list; the input queues are detached again below.
    unsafe {
        if IsIconic(h).as_bool() {
            let _ = ShowWindow(h, SW_RESTORE);
        }
        let front = GetForegroundWindow();
        if front == h {
            return true;
        }
        // Windows lets only the program in front hand the front over: join its input queue for the moment.
        let (me, other) = (GetCurrentThreadId(), GetWindowThreadProcessId(front, None));
        let joined = other != 0 && other != me && AttachThreadInput(me, other, true).as_bool();
        let _ = BringWindowToTop(h);
        let _ = SetForegroundWindow(h);
        if joined {
            let _ = AttachThreadInput(me, other, false);
        }
        GetForegroundWindow() == h
    }
}
