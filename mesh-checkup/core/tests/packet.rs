//! What a stranger can read from one packet. Expected values are from MeshCore's docs/payloads.md and packet_format.md.
//! Every packet is made up: no real node, name or place.

// A test may stop at the first surprise.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::arithmetic_side_effects)]

use checkup_core::meshcore::packet::{Advert, Contents, Kind, Packet, read_packet};
use ed25519_dalek::{Signer, SigningKey};
use proptest::prelude::*;

/// Signed with the Ed25519 library in MeshCore's own source (companion-v1.19.0, lib/ed25519), not the one used here.
/// Seed 00 01 02 ... 1f, name "N0CALL test", a spot in the Pacific, time 1800000000.
const SIGNED_BY_MESHCORE: &str = include_str!("signed_by_meshcore.hex");

fn signed_by_meshcore() -> Vec<u8> {
    let hex = SIGNED_BY_MESHCORE.trim();
    (0..hex.len()).step_by(2).map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap()).collect()
}

fn key() -> SigningKey {
    SigningKey::from_bytes(&std::array::from_fn(|i| i as u8))
}

fn packet_by(number: u8, payload: &[u8], route: u8, path: &[u8], tag_size: u8) -> Vec<u8> {
    let mut raw = vec![(number << 2) | route];
    if route == 0 || route == 3 {
        raw.extend([1, 2, 3, 4]);
    }
    raw.push(((tag_size - 1) << 6) | (path.len() as u8 / tag_size));
    raw.extend(path);
    raw.extend(payload);
    raw
}

fn packet(number: u8, payload: &[u8]) -> Vec<u8> {
    packet_by(number, payload, 1, &[], 1)
}

fn advert_payload(details: &[u8]) -> Vec<u8> {
    let mut signed = key().verifying_key().to_bytes().to_vec();
    signed.extend(1_800_000_000_u32.to_le_bytes());
    let mut payload = signed.clone();
    // MeshCore signs and reads at most 32 bytes of details.
    signed.extend(&details[..details.len().min(32)]);
    payload.extend(key().sign(&signed).to_bytes());
    payload.extend(details);
    payload
}

fn read(raw: &[u8]) -> Packet {
    read_packet(raw).expect("readable")
}

fn advert(details: &[u8]) -> Advert {
    match read(&packet(4, &advert_payload(details))).contents {
        Contents::Advert(advert) => advert,
        other => panic!("not an advert: {other:?}"),
    }
}

#[test]
fn private_packets_show_one_byte_tags_for_receiver_and_sender() {
    for (number, kind) in [(0, Kind::Request), (1, Kind::Response), (2, Kind::PrivateMessage), (8, Kind::RouteReply)] {
        let p = read(&packet(number, b"\xaa\xbb\x01\x02secret"));
        assert_eq!((p.kind, p.contents), (kind, Contents::Tags { to: 0xaa, from: 0xbb }));
    }
}

#[test]
fn a_login_shows_the_senders_whole_key() {
    let mut payload = vec![0xaa];
    payload.extend(0..32);
    payload.extend(b"\x01\x02secret");
    let sender: [u8; 32] = std::array::from_fn(|i| i as u8);
    let p = read(&packet(7, &payload));
    assert_eq!((p.kind, p.contents), (Kind::Login, Contents::Login { to: 0xaa, sender }));
}

#[test]
fn channel_packets_show_the_channel_tag_and_no_sender() {
    for (number, kind) in [(5, Kind::ChannelMessage), (6, Kind::ChannelData)] {
        let p = read(&packet(number, b"\x11\x01\x02secret"));
        assert_eq!((p.kind, p.contents), (kind, Contents::Channel { tag: 0x11 }));
    }
}

#[test]
fn other_kinds_are_named_and_nothing_more() {
    let kinds = [
        (3, Kind::Receipt),
        (9, Kind::RouteTrace),
        (10, Kind::Multipart),
        (11, Kind::Control),
        (15, Kind::Custom),
        (13, Kind::Unknown),
    ];
    for (number, kind) in kinds {
        let p = read(&packet(number, b"x"));
        assert_eq!((p.kind, p.contents), (kind, Contents::Nothing));
    }
}

#[test]
fn relays_so_far() {
    let cases: [(u8, &[u8], u8, Option<u8>); 6] = [
        (1, b"", 1, Some(0)),
        (1, b"\x01\x02", 1, Some(2)),
        (0, b"\x01\x02\x03\x04\x05\x06", 3, Some(2)), // with region codes and 3-byte relay tags
        (2, b"", 1, Some(0)),
        (2, b"\x01\x02", 1, None), // a direct route lists the relays still to come, so the number so far is not known
        (3, b"\x01\x02", 2, None),
    ];
    for (route, path, tag_size, relays) in cases {
        let p = read(&packet_by(2, b"\xaa\xbb\x01\x02x", route, path, tag_size));
        assert_eq!((p.relays, p.contents), (relays, Contents::Tags { to: 0xaa, from: 0xbb }), "route {route}");
    }
}

#[test]
fn a_relayed_copy_has_the_same_id_and_another_packet_has_not() {
    let id = |number, payload: &[u8], path: &[u8]| read(&packet_by(number, payload, 1, path, 1)).id;
    assert_eq!(id(2, b"\xaa\xbb\x01\x02x", b""), id(2, b"\xaa\xbb\x01\x02x", b"\x05\x06"));
    assert_ne!(id(2, b"\xaa\xbb\x01\x02x", b""), id(2, b"\xaa\xbb\x01\x02y", b""));
    assert_ne!(id(2, b"\xaa\xbb\x01\x02x", b""), id(1, b"\xaa\xbb\x01\x02x", b""));
}

#[test]
fn damaged_and_future_packets_are_not_read() {
    let mut future = packet(2, b"\xaa\xbb\x01\x02x");
    future[0] |= 0x40;
    let mut no_such_tag_size = vec![0x09, 0xc1];
    no_such_tag_size.extend([0; 20]);
    let mut path_over_64_bytes = vec![0x09, 0x7f];
    path_over_64_bytes.extend([0; 200]);
    let cases: [(&str, Vec<u8>); 14] = [
        ("empty", vec![]),
        ("only a header", vec![0x09]),
        ("no payload", vec![0x09, 0]),
        ("no payload, of a kind with no set size", vec![0x0d, 0]),
        ("cut off in the region codes", vec![0x08, 1, 2]),
        ("path longer than the packet", vec![0x09, 5, 1, 2]),
        ("future format", future),
        ("4-byte relay tags", no_such_tag_size),
        ("path over 64 bytes", path_over_64_bytes),
        ("payload over 184 bytes", packet(2, &[0; 185])),
        ("short message", packet(2, b"\xaa\xbb\x01")),
        ("short login", packet(7, &[0; 34])),
        ("short channel message", packet(5, b"\x11\x01")),
        ("short advert", packet(4, &[0; 99])),
    ];
    for (what, raw) in cases {
        assert_eq!(read_packet(&raw), None, "{what}");
    }
}

#[test]
fn the_largest_and_smallest_allowed_packets_are_read() {
    assert_eq!(read(&packet_by(2, &[0; 184], 1, &[0; 64], 2)).relays, Some(32));
    for (number, size) in [(2, 4), (7, 35), (5, 3), (4, 100), (3, 1)] {
        assert!(read_packet(&packet(number, &vec![0; size])).is_some(), "kind {number}");
    }
}

#[test]
fn an_advert_signed_by_meshcores_own_library_is_read_in_full() {
    let Contents::Advert(a) = read(&signed_by_meshcore()).contents else { panic!("not believed") };
    assert_eq!(a.key, key().verifying_key().to_bytes());
    assert_eq!((a.sent, a.name.as_str(), a.location), (1_800_000_000, "N0CALL test", Some((12.345678, -98.765432))));
}

#[test]
fn any_changed_bit_in_the_signed_part_means_no_advert_at_all() {
    let whole = signed_by_meshcore();
    for bit in 2 * 8..whole.len() * 8 {
        let mut raw = whole.clone();
        raw[bit / 8] ^= 1 << (bit % 8);
        assert_eq!(read(&raw).contents, Contents::BadAdvert, "bit {bit}");
    }
}

#[test]
fn a_key_that_fits_any_signature_is_not_believed() {
    // An all-zero key and signature part pass Ed25519's loosest check for some messages: only the strict check is safe.
    let mut identity = [0; 32];
    identity[0] = 1;
    let mut payload = identity.to_vec();
    payload.extend([0; 4]);
    payload.extend(identity);
    payload.extend([0; 32]);
    payload.extend(b"\x81N0CALL");
    assert_eq!(read(&packet(4, &payload)).contents, Contents::BadAdvert);
}

#[test]
fn details_of_an_advert() {
    assert_eq!((advert(b"\x81N0CALL").name.as_str(), advert(b"\x81N0CALL").location), ("N0CALL", None));
    let extra = advert(b"\xf1\0\0\0\0\0\0\0\0\x01\x02\x03\x04N0CALL"); // a place and both reserved fields come before the name
    assert_eq!((extra.name.as_str(), extra.location), ("N0CALL", Some((0.0, 0.0))));
    assert_eq!(advert(b"\x01N0CALL").name, "", "bytes that are not said to be a name");
    for cut in [&b""[..], b"\x01", b"\x91\x01\x02"] {
        assert_eq!((advert(cut).name.as_str(), advert(cut).location), ("", None));
    }
}

#[test]
fn only_the_32_bytes_meshcore_signs_are_read() {
    let mut details = vec![0x81];
    details.extend([b'a'; 31]);
    details.extend(b"unsigned");
    assert_eq!(advert(&details).name, "a".repeat(31));
}

#[test]
fn a_place_that_cannot_exist_is_no_location() {
    let cases = [
        (90_000_000, -180_000_000, Some((90.0, -180.0))),
        (90_000_001, 0, None),
        (-90_000_001, 0, None),
        (0, 180_000_001, None),
        (i32::MIN, i32::MIN, None),
    ];
    for (lat, lon, location) in cases {
        let mut details = vec![0x91];
        details.extend(i32::to_le_bytes(lat));
        details.extend(i32::to_le_bytes(lon));
        details.extend(b"N0CALL");
        assert_eq!(advert(&details).location, location, "{lat}, {lon}");
    }
}

#[test]
fn control_characters_in_names_never_get_through() {
    let cases: [(&[u8], &str); 6] = [
        (b"N0\x1b[31mCALL", "N0\u{fffd}[31mCALL"),                 // terminal color code
        ("N0\u{202e}CALL".as_bytes(), "N0\u{fffd}CALL"),           // reverses the text after it
        ("N0\u{2028}CALL\n".as_bytes(), "N0\u{fffd}CALL\u{fffd}"), // fake line breaks
        (b"N0CALL\0hidden", "N0CALL"),
        (b"N0\xff\xfe", "N0\u{fffd}\u{fffd}"), // not valid text
        ("Zoë 山".as_bytes(), "Zoë 山"),
    ];
    for (sent, shown) in cases {
        let mut details = vec![0x81];
        details.extend(sent);
        assert_eq!(advert(&details).name, shown);
    }
}

proptest! {
    #[test]
    fn random_packets_never_crash_and_never_become_an_advert(raw in prop::collection::vec(any::<u8>(), 0..300)) {
        if let Some(p) = read_packet(&raw) {
            prop_assert!(!matches!(p.contents, Contents::Advert(_)));
        }
    }

    #[test]
    fn any_signed_details_are_read_without_control_characters(details in prop::collection::vec(any::<u8>(), 0..84)) {
        prop_assert!(!advert(&details).name.chars().any(char::is_control));
    }

    #[test]
    fn a_cut_off_advert_is_never_believed(length in 0_usize..125) {
        let whole = signed_by_meshcore();
        prop_assume!(length < whole.len());
        if let Some(p) = read_packet(&whole[..length]) {
            prop_assert!(!matches!(p.contents, Contents::Advert(_)));
        }
    }
}
