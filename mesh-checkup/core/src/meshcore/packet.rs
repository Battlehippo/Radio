//! Reads one MeshCore packet the way a stranger would: only what is not encrypted.
//!
//! Formats: MeshCore companion-v1.19.0, `docs/packet_format.md`, `docs/payloads.md` and `src/Packet.cpp`.

use ed25519_dalek::{Signature, VerifyingKey};
use sha2::{Digest, Sha256};
use unicode_properties::{GeneralCategoryGroup, UnicodeGeneralCategory};

const MAX_PATH: usize = 64;
const MAX_PAYLOAD: usize = 184;
/// MeshCore signs and reads no more of an advert's details than this.
const SIGNED_DETAILS: usize = 32;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Kind {
    Request,
    Response,
    PrivateMessage,
    Receipt,
    Advert,
    ChannelMessage,
    ChannelData,
    /// Logging in to a repeater or room, or another request from a key the receiver may not know.
    Login,
    RouteReply,
    RouteTrace,
    Multipart,
    Control,
    Custom,
    Unknown,
}

impl Kind {
    pub fn label(self) -> &'static str {
        match self {
            Kind::Request => "Request",
            Kind::Response => "Response",
            Kind::PrivateMessage => "Private message",
            Kind::Receipt => "Receipt",
            Kind::Advert => "Advert",
            Kind::ChannelMessage => "Channel message",
            Kind::ChannelData => "Channel data",
            Kind::Login => "Login or anonymous request",
            Kind::RouteReply => "Route reply",
            Kind::RouteTrace => "Route trace",
            Kind::Multipart => "Multipart",
            Kind::Control => "Control",
            Kind::Custom => "Custom data",
            Kind::Unknown => "Unknown",
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Packet {
    pub kind: Kind,
    /// How many nodes passed it on so far; `None` when the packet doesn't say.
    pub relays: Option<u8>,
    /// The same for every relayed copy.
    pub id: [u8; 8],
    pub contents: Contents,
}

/// What a stranger can read. A tag is the first byte of a public key: about 1 node in 256 shares each, so a match is
/// never proof.
#[derive(Debug, Clone, PartialEq)]
pub enum Contents {
    Tags {
        to: u8,
        from: u8,
    },
    /// The key is not signed here: it shows that the key was used, not by whom.
    Login {
        to: u8,
        sender: [u8; 32],
    },
    Channel {
        tag: u8,
    },
    Advert(Advert),
    /// An advert with a wrong signature: forged, or damaged on the way. Nothing in it is passed on.
    BadAdvert,
    Nothing,
}

/// Only ever made from an advert whose signature is right.
#[derive(Debug, Clone, PartialEq)]
pub struct Advert {
    pub key: [u8; 32],
    /// Unix time by the sender's clock.
    pub sent: u32,
    pub name: String,
    /// Latitude and longitude.
    pub location: Option<(f64, f64)>,
}

/// `None` when the packet is damaged, cut off or in a future format.
pub fn read_packet(raw: &[u8]) -> Option<Packet> {
    let (&header, rest) = raw.split_first()?;
    if header >> 6 != 0 {
        return None; // the top bits are the format's version
    }
    let (route, number) = (header & 3, header >> 2 & 15);
    // Two of the four routes put region codes first.
    let rest = if matches!(route, 0 | 3) { rest.get(4..)? } else { rest };
    let (&length, rest) = rest.split_first()?;
    let (tag_size, count) = (usize::from(length >> 6).checked_add(1)?, length & 63);
    let path = tag_size.checked_mul(usize::from(count))?;
    let payload = rest.get(path..)?;
    if tag_size == 4 || path > MAX_PATH || payload.is_empty() || payload.len() > MAX_PAYLOAD {
        return None;
    }
    let (kind, contents) = match number {
        0 => (Kind::Request, tags(payload)?),
        1 => (Kind::Response, tags(payload)?),
        2 => (Kind::PrivateMessage, tags(payload)?),
        3 => (Kind::Receipt, Contents::Nothing),
        4 => (Kind::Advert, advert(payload)?),
        5 => (Kind::ChannelMessage, channel(payload)?),
        6 => (Kind::ChannelData, channel(payload)?),
        7 => (Kind::Login, login(payload)?),
        8 => (Kind::RouteReply, tags(payload)?),
        9 => (Kind::RouteTrace, Contents::Nothing),
        10 => (Kind::Multipart, Contents::Nothing),
        11 => (Kind::Control, Contents::Nothing),
        15 => (Kind::Custom, Contents::Nothing),
        _ => (Kind::Unknown, Contents::Nothing),
    };
    // A flooded packet collects its relays; a direct one lists those still to come.
    let relays = (route < 2 || count == 0).then_some(count);
    let hash = Sha256::new().chain_update([number]).chain_update(payload).finalize();
    Some(Packet { kind, relays, id: *hash.first_chunk()?, contents })
}

/// Each of these ends with a 2-byte check code and the encrypted part.
fn tags(payload: &[u8]) -> Option<Contents> {
    let &[to, from, _, _, ..] = payload else { return None };
    Some(Contents::Tags { to, from })
}

fn channel(payload: &[u8]) -> Option<Contents> {
    let &[tag, _, _, ..] = payload else { return None };
    Some(Contents::Channel { tag })
}

fn login(payload: &[u8]) -> Option<Contents> {
    let (&to, rest) = payload.split_first()?;
    let (&sender, rest) = rest.split_first_chunk()?;
    (rest.len() >= 2).then_some(Contents::Login { to, sender })
}

fn advert(payload: &[u8]) -> Option<Contents> {
    let (key, rest) = payload.split_first_chunk::<32>()?;
    let (sent, rest) = rest.split_first_chunk::<4>()?;
    let (signature, rest) = rest.split_first_chunk::<64>()?;
    let details = rest.get(..SIGNED_DETAILS).unwrap_or(rest);

    let signed = [&key[..], &sent[..], details].concat();
    // The strict check also refuses keys that fit more than one message.
    let genuine =
        VerifyingKey::from_bytes(key).is_ok_and(|k| k.verify_strict(&signed, &Signature::from_bytes(signature)).is_ok());
    if !genuine {
        return Some(Contents::BadAdvert);
    }
    let (location, name) = read_details(details).unwrap_or_default();
    Some(Contents::Advert(Advert { key: *key, sent: u32::from_le_bytes(*sent), name, location }))
}

/// The place and the name; `None` when the details are missing or cut off.
fn read_details(details: &[u8]) -> Option<(Option<(f64, f64)>, String)> {
    let (&flags, mut rest) = details.split_first()?;
    let mut location = None;
    if flags & 0x10 != 0 {
        let (lat, after) = rest.split_first_chunk()?;
        let (lon, after) = after.split_first_chunk()?;
        location = place(i32::from_le_bytes(*lat), i32::from_le_bytes(*lon));
        rest = after;
    }
    for reserved in [0x20, 0x40] {
        if flags & reserved != 0 {
            rest = rest.get(2..)?;
        }
    }
    let name = if flags & 0x80 != 0 { clean(rest) } else { String::new() };
    Some((location, name))
}

fn place(lat: i32, lon: i32) -> Option<(f64, f64)> {
    let (lat, lon) = (f64::from(lat) / 1e6, f64::from(lon) / 1e6);
    (lat.abs() <= 90.0 && lon.abs() <= 180.0).then_some((lat, lon))
}

/// Strangers choose names: characters that could rewrite a terminal or page become a visible mark.
fn clean(name: &[u8]) -> String {
    let name = name.split(|&b| b == 0).next().unwrap_or_default();
    String::from_utf8_lossy(name)
        .chars()
        .map(|c| {
            let hidden = c.general_category_group() == GeneralCategoryGroup::Other || matches!(c, '\u{2028}' | '\u{2029}');
            if hidden { char::REPLACEMENT_CHARACTER } else { c }
        })
        .collect()
}
