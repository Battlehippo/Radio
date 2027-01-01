//! Decides what is kept of each packet. Everything about other people stops here: only a count goes on.

use super::packet::{Contents, read_packet};
use crate::recording::{Heard, What};
use std::collections::{BTreeMap, VecDeque};

/// Packets remembered to spot relayed copies.
const REMEMBERED: usize = 1000;

pub struct Keeper {
    mine: Vec<[u8; 32]>,
    /// The tags of other nodes, in the order they were first heard. Only the position is ever passed on.
    numbered: Vec<u8>,
    ids: VecDeque<[u8; 8]>,
    pub others: BTreeMap<String, u64>,
    pub bad_signatures: u64,
    pub unreadable: u64,
}

impl Keeper {
    pub fn new(mine: Vec<[u8; 32]>) -> Self {
        Self { mine, numbered: vec![], ids: VecDeque::new(), others: BTreeMap::new(), bad_signatures: 0, unreadable: 0 }
    }

    /// What to save about one packet, or `None` when it isn't about your nodes.
    pub fn take(&mut self, raw: &[u8], now: i64) -> Option<Heard> {
        let Some(packet) = read_packet(raw) else {
            add_one(&mut self.unreadable);
            return None;
        };
        let again = self.ids.contains(&packet.id);
        if !again {
            self.ids.push_back(packet.id);
            if self.ids.len() > REMEMBERED {
                self.ids.pop_front();
            }
        }
        let (certain, from, what) = match packet.contents {
            Contents::Advert(a) if self.mine.contains(&a.key) => {
                (true, hex(&a.key), What::Advert { name: a.name, location: a.location, sent: a.sent })
            }
            Contents::Login { to, sender } if self.mine.contains(&sender) => {
                (true, hex(&sender), What::Message { to: self.name(to) })
            }
            Contents::Login { to, .. } if self.by_tag(to).is_some() => {
                (false, "someone else".into(), What::Message { to: self.name(to) })
            }
            Contents::Tags { to, from } if self.by_tag(to).or(self.by_tag(from)).is_some() => {
                (false, self.name(from), What::Message { to: self.name(to) })
            }
            Contents::BadAdvert => {
                add_one(&mut self.bad_signatures);
                return None;
            }
            _ => {
                if !again {
                    add_one(self.others.entry(packet.kind.label().into()).or_default());
                }
                return None;
            }
        };
        Some(Heard { t: now, kind: packet.kind.label().into(), certain, from, what, relays: packet.relays, again })
    }

    fn by_tag(&self, tag: u8) -> Option<&[u8; 32]> {
        self.mine.iter().rev().find(|key| key.first() == Some(&tag))
    }

    /// Your node's key, or a number for anyone else: their tag is not kept.
    fn name(&mut self, tag: u8) -> String {
        if let Some(key) = self.by_tag(tag) {
            return hex(key);
        }
        let number = self.numbered.iter().position(|&t| t == tag).unwrap_or_else(|| {
            self.numbered.push(tag);
            self.numbered.len().saturating_sub(1)
        });
        format!("other {}", number.saturating_add(1))
    }
}

fn add_one(count: &mut u64) {
    *count = count.saturating_add(1);
}

pub fn hex(key: &[u8]) -> String {
    key.iter().map(|b| format!("{b:02x}")).collect()
}
