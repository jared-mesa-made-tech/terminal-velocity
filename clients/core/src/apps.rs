//! `open "App"`: which installed app a spoken name means. The Windows app writes the Start menu's list (name to app
//! id) to `~/.terminalvelocity/windows-apps.json`; only ids from that list are ever started, never a path, a command or
//! a web address from the model.

use std::collections::BTreeMap;
use std::path::PathBuf;

pub const FILE: &str = "windows-apps.json";

fn plain(s: &str) -> String {
    let s = s.trim().to_lowercase();
    s.trim_end_matches(".exe").to_string()
}

/// The best name for `wanted`: the same, then one that starts with it, then one that holds it as whole words. The
/// shortest wins, so "Word" is Word and not "WordPad Help".
pub fn pick<'a>(wanted: &str, apps: &'a BTreeMap<String, String>) -> Option<(&'a str, &'a str)> {
    let w = plain(wanted);
    if w.is_empty() {
        return None;
    }
    let rank = |name: &str| {
        let n = plain(name);
        if n == w {
            Some(0)
        } else if n.starts_with(&format!("{w} ")) {
            Some(1)
        } else if format!(" {n} ").contains(&format!(" {w} ")) {
            Some(2)
        } else if format!(" {w} ").contains(&format!(" {n} ")) {
            Some(3)
        } else {
            None
        }
    };
    apps.iter()
        .filter(|(_, id)| safe_id(id))
        .filter_map(|(n, id)| rank(n).map(|r| ((r, n.len()), n.as_str(), id.as_str())))
        .min()
        .map(|(_, n, id)| (n, id))
}

/// An app id as Windows writes them; nothing a command line could read as another argument or path step.
pub fn safe_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() < 400
        && !id.contains("..")
        && !id.contains("://")
        && id
            .chars()
            .all(|c| c.is_alphanumeric() || " ._-!{}\\()+&:~#@,'".contains(c))
}

pub fn load() -> BTreeMap<String, String> {
    let home = std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME"));
    let Some(home) = home else { return BTreeMap::new() };
    let path = PathBuf::from(home).join(".terminalvelocity").join(FILE);
    std::fs::read_to_string(path)
        .ok()
        .and_then(|t| serde_json::from_str(&t).ok())
        .unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_spoken_name_finds_its_app() {
        let apps: BTreeMap<String, String> = [
            ("Calculator", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
            ("Google Chrome", "Chrome"),
            ("Chrome Remote Desktop", "crd"),
            ("Word", "Microsoft.Office.WINWORD.EXE.15"),
            ("WordPad Help", "help"),
            ("Evil", "..\\..\\cmd.exe"),
        ]
        .map(|(a, b)| (a.to_string(), b.to_string()))
        .into();
        assert_eq!(pick("calculator", &apps).unwrap().0, "Calculator");
        assert_eq!(pick("Google Chrome", &apps).unwrap().1, "Chrome");
        assert_eq!(pick("word", &apps).unwrap().0, "Word");
        assert_eq!(pick("Microsoft Word", &apps).unwrap().0, "Word");
        assert!(
            pick("evil", &apps).is_none(),
            "an id that leaves the app list never starts"
        );
        assert!(pick("https://example.com", &apps).is_none());
        assert!(pick("", &apps).is_none());
    }
}
