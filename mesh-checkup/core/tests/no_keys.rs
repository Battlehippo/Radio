//! This repo is public: no real node's key may be in it.

#![allow(clippy::unwrap_used, clippy::expect_used)]

use std::{fs, path::Path};

const MADE_UP: &str = include_str!("signed_by_meshcore.hex");

/// Runs of 64 or more hex digits, as a key would be, other than the made-up one.
fn keys_in(text: &str) -> Vec<&str> {
    text.split(|c: char| !c.is_ascii_hexdigit()).filter(|run| run.len() >= 64 && !MADE_UP.contains(&run.to_lowercase())).collect()
}

fn check(folder: &Path, seen: &mut u32) {
    for entry in fs::read_dir(folder).unwrap() {
        let path = entry.unwrap().path();
        let name = path.file_name().unwrap().to_string_lossy().into_owned();
        if path.is_dir() {
            if !matches!(name.as_str(), "target" | "node_modules" | "data" | "dist") {
                check(&path, seen);
            }
        } else if name != "Cargo.lock" {
            // Cargo.lock is made of checksums.
            *seen = seen.saturating_add(1);
            let text = String::from_utf8_lossy(&fs::read(&path).unwrap()).into_owned();
            assert!(keys_in(&text).is_empty(), "{} has something that looks like a node's key", path.display());
        }
    }
}

#[test]
fn only_the_made_up_key_is_in_the_project() {
    let mut seen = 0;
    check(Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap(), &mut seen);
    assert!(seen > 8, "only {seen} files were checked");
}

#[test]
fn a_key_would_be_noticed() {
    assert_eq!(keys_in(&format!("mine = {}", "A1".repeat(32))).len(), 1);
}
