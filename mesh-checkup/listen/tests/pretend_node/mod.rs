//! A pretend MeshCore node behind a pretend Bluetooth connection. Nothing transmits.

// A test may stop at the first surprise.
#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::arithmetic_side_effects)]

use checkup_listen::node::{Connect, Link, LinkLost, Question};
use std::sync::{Arc, Mutex, MutexGuard};
use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender, unbounded_channel};

pub const LISTENER_KEY: [u8; 32] = [0x55; 32];
pub const PIN: u32 = 987_654;

/// What a real node says about itself when asked for its firmware version, which the app never does.
pub fn about() -> Vec<u8> {
    let mut m = vec![0; 82];
    m[0] = 13;
    m[4..8].copy_from_slice(&PIN.to_le_bytes());
    m[60..67].copy_from_slice(b"v1.19.0");
    m
}

pub fn myself() -> Vec<u8> {
    let mut m = vec![5, 1, 22, 22];
    m.extend(LISTENER_KEY);
    m.extend([0; 12]);
    m.extend(910_525_u32.to_le_bytes());
    m.extend(62_500_u32.to_le_bytes());
    m.extend([7, 5]);
    m.extend(b"N0CALL");
    m
}

pub struct State {
    /// The node's own count of packets heard.
    pub received: u32,
    pub asked: Vec<Question>,
    pub answers: bool,
    pub reachable: bool,
    /// How many connections were made, and how many are open.
    pub made: u32,
    pub open: u32,
    /// Hears a packet just before it answers this question (by number, from 1).
    pub busy_at: Option<(usize, Vec<u8>)>,
    to_app: Option<UnboundedSender<Vec<u8>>>,
}

#[derive(Clone)]
pub struct Pretend(Arc<Mutex<State>>);

pub struct PretendLink {
    node: Pretend,
    from_node: UnboundedReceiver<Vec<u8>>,
}

impl Pretend {
    pub fn new() -> Self {
        let (answers, reachable) = (true, true);
        Self(Arc::new(Mutex::new(State {
            received: 0,
            asked: vec![],
            answers,
            reachable,
            made: 0,
            open: 0,
            busy_at: None,
            to_app: None,
        })))
    }

    pub fn state(&self) -> MutexGuard<'_, State> {
        self.0.lock().unwrap()
    }

    pub fn say(&self, message: Vec<u8>) {
        if let Some(to_app) = &self.state().to_app {
            to_app.send(message).unwrap();
        }
    }

    pub fn hear(&self, raw: &[u8]) {
        self.state().received += 1;
        self.say([&[0x88, 20, 0xb0], raw].concat());
    }

    pub fn drop_connection(&self) {
        self.state().to_app = None;
    }
}

impl Connect for Pretend {
    type Link = PretendLink;

    async fn connect(&self) -> Result<PretendLink, LinkLost> {
        let mut state = self.state();
        if !state.reachable {
            return Err(LinkLost("out of range"));
        }
        let (to_app, from_node) = unbounded_channel();
        (state.to_app, state.made, state.open) = (Some(to_app), state.made + 1, state.open + 1);
        Ok(PretendLink { node: self.clone(), from_node })
    }
}

impl Link for PretendLink {
    async fn ask(&mut self, question: Question) -> Result<(), LinkLost> {
        self.node.state().asked.push(question);
        if !self.node.state().answers {
            return Ok(());
        }
        let busy = self.node.state().busy_at.clone();
        if let Some((at, raw)) = busy
            && self.node.state().asked.len() == at
        {
            self.node.hear(&raw);
        }
        let answer = match question {
            Question::Myself => myself(),
            Question::Counters => [&[24, 2][..], &self.node.state().received.to_le_bytes(), &[0; 4]].concat(),
        };
        self.node.say(answer);
        Ok(())
    }

    async fn next(&mut self) -> Option<Vec<u8>> {
        self.from_node.recv().await
    }
}

impl Drop for PretendLink {
    fn drop(&mut self) {
        self.node.state().open -= 1;
    }
}
