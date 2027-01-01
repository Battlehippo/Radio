//! The conversation with the listening node.
//!
//! Message formats: MeshCore companion-v1.19.0, `examples/companion_radio/MyMesh.cpp`.

use std::{collections::VecDeque, fmt, future::Future, time::Duration};
use tokio::time::timeout;

const PATIENCE: Duration = Duration::from_secs(5);

/// Everything the app can ever say to a node: a connection takes nothing else.
///
/// Read in MeshCore's source: neither makes the node transmit or change a setting. Its firmware version is never asked
/// for, because that answer also holds its Bluetooth PIN.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Question {
    Myself,
    Counters,
}

impl Question {
    pub fn bytes(self) -> &'static [u8] {
        match self {
            Question::Myself => b"\x01\0\0\0\0\0\0\0mesh-checkup",
            Question::Counters => &[56, 2],
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LinkLost(pub &'static str);

impl fmt::Display for LinkLost {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str(self.0)
    }
}

impl std::error::Error for LinkLost {}

/// Makes a connection to one node; called again after it is lost.
pub trait Connect {
    type Link: Link;
    fn connect(&self) -> impl Future<Output = Result<Self::Link, LinkLost>> + Send;
}

/// One open connection. Dropping it must let the node go.
pub trait Link {
    fn ask(&mut self, question: Question) -> impl Future<Output = Result<(), LinkLost>> + Send;
    /// The next message from the node; `None`, every time, once the connection is lost. Must lose nothing when it is
    /// dropped while waiting.
    fn next(&mut self) -> impl Future<Output = Option<Vec<u8>>> + Send;
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Info {
    pub key: [u8; 32],
    pub radio: String,
}

enum Message {
    Packet(Vec<u8>),
    Myself(Info),
    Counters(u32),
}

pub struct Node<L> {
    link: L,
    /// Heard while waiting for an answer.
    packets: VecDeque<Vec<u8>>,
}

impl<L: Link> Node<L> {
    pub async fn open<C: Connect<Link = L>>(connect: &C) -> Result<(Self, Info), LinkLost> {
        let mut node = Node { link: connect.connect().await?, packets: VecDeque::new() };
        let info = node.ask(Question::Myself, |m| if let Message::Myself(info) = m { Some(info) } else { None }).await?;
        Ok((node, info))
    }

    /// How many packets the node itself has counted since it started, or `None` if it doesn't say.
    pub async fn received(&mut self) -> Option<u32> {
        self.ask(Question::Counters, |m| if let Message::Counters(n) = m { Some(n) } else { None }).await.ok()
    }

    /// The next packet the node hears. Loses nothing when it is dropped while waiting.
    pub async fn packet(&mut self) -> Result<Vec<u8>, LinkLost> {
        if let Some(packet) = self.packets.pop_front() {
            return Ok(packet);
        }
        loop {
            if let Some(Message::Packet(packet)) = understand(&self.link.next().await.ok_or(LOST)?) {
                return Ok(packet);
            }
        }
    }

    /// Packets heard before the last answer and not yet taken.
    pub fn waiting(&self) -> usize {
        self.packets.len()
    }

    async fn ask<T>(&mut self, question: Question, answer: impl Fn(Message) -> Option<T>) -> Result<T, LinkLost> {
        let conversation = async {
            self.link.ask(question).await?;
            loop {
                match understand(&self.link.next().await.ok_or(LOST)?) {
                    Some(Message::Packet(packet)) => self.packets.push_back(packet),
                    Some(message) => {
                        if let Some(answer) = answer(message) {
                            return Ok(answer);
                        }
                    }
                    None => {}
                }
            }
        };
        timeout(PATIENCE, conversation).await.unwrap_or(Err(LinkLost("the node did not answer")))
    }
}

const LOST: LinkLost = LinkLost("the Bluetooth connection was lost");

/// `None` for messages the app has no use for, which includes any it never asked for.
fn understand(message: &[u8]) -> Option<Message> {
    match message {
        // A packet, after its signal-to-noise ratio and strength.
        [0x88, _, _, packet @ ..] if !packet.is_empty() => Some(Message::Packet(packet.to_vec())),
        [5, ..] => {
            let (mhz, khz) = (thousandths(message, 48)?, thousandths(message, 52)?);
            let (spreading, coding) = (message.get(56)?, message.get(57)?);
            let radio = format!("{mhz} MHz, {khz} kHz, SF{spreading}, CR{coding}");
            Some(Message::Myself(Info { key: *message.get(4..)?.first_chunk()?, radio }))
        }
        [24, 2, rest @ ..] => Some(Message::Counters(u32::from_le_bytes(*rest.first_chunk()?))),
        _ => None,
    }
}

fn thousandths(message: &[u8], at: usize) -> Option<f64> {
    Some(f64::from(u32::from_le_bytes(*message.get(at..)?.first_chunk()?)) / 1000.0)
}
