//! The lines of a recording, one JSON object each. The same format as mesh-privacy's, so its recordings can be read too.

use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const FORMAT: u32 = 1;

/// Which kind of line it is shows from its fields.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum Line {
    Start(Start),
    Gap { t: i64, gap: Edge },
    End(End),
    Heard(Heard),
}

impl Line {
    /// Unix time.
    pub fn time(&self) -> i64 {
        match self {
            Line::Start(Start { t, .. }) | Line::Gap { t, .. } | Line::End(End { t, .. }) | Line::Heard(Heard { t, .. }) => *t,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Start {
    pub t: i64,
    pub format: u32,
    /// The listening node's key. Keys are written as hex.
    pub listener: String,
    pub radio: String,
    /// Your nodes' keys, the listener's included.
    pub mine: Vec<String>,
}

/// The connection to the listening node was lost (`Start`) or came back (`End`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Edge {
    Start,
    End,
}

/// A packet about one of your nodes.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Heard {
    pub t: i64,
    pub kind: String,
    /// False when it only matches by a 1-byte tag.
    pub certain: bool,
    /// Your node's key, or words for anyone else.
    pub from: String,
    #[serde(flatten)]
    pub what: What,
    pub relays: Option<u8>,
    /// A relayed copy of a packet that was heard before.
    pub again: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum What {
    Advert { name: String, location: Option<(f64, f64)>, sent: u32 },
    Message { to: String },
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct End {
    pub t: i64,
    pub end: bool,
    /// Packets about nobody on your list: how many of each kind, and nothing else.
    pub others: BTreeMap<String, u64>,
    pub bad_signatures: u64,
    pub unreadable: u64,
    /// Packets the listening node counted but didn't pass on; `None` when not known.
    pub not_passed_on: Option<i64>,
}
