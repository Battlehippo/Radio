//! What is kept of each packet: facts about your own nodes, and only a count of everyone else's.

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

mod made_up;

use checkup_core::meshcore::keep::{Keeper, hex};
use checkup_core::recording::{Heard, What};
use made_up::{advert, packet, packet_by, public_key};
use std::collections::BTreeMap;

const TAG: u8 = 0x03; // the made-up key's first byte

fn other_key() -> [u8; 32] {
    std::array::from_fn(|i| if i == 0 { TAG ^ 1 } else { i as u8 })
}

fn keeper() -> Keeper {
    Keeper::new(vec![public_key()])
}

fn counts(kind: &str) -> BTreeMap<String, u64> {
    BTreeMap::from([(kind.to_string(), 1)])
}

fn login(to: u8, sender: [u8; 32]) -> Vec<u8> {
    packet(7, &[&[to][..], &sender, b"\x01\x02x"].concat())
}

fn to(heard: &Heard) -> &str {
    if let What::Message { to } = &heard.what { to } else { "" }
}

#[test]
fn the_made_up_key_starts_with_the_tag() {
    assert_eq!(public_key()[0], TAG);
}

#[test]
fn your_advert_is_kept_in_full() {
    let mut details = vec![0x91];
    details.extend(12_345_678_i32.to_le_bytes());
    details.extend((-98_765_432_i32).to_le_bytes());
    details.extend(b"N0CALL");
    let kept = keeper().take(&advert(&details, b"\x05"), 1000).unwrap();
    let what = What::Advert { name: "N0CALL".into(), location: Some((12.345678, -98.765432)), sent: 1_800_000_000 };
    let from = hex(&public_key());
    assert_eq!(kept, Heard { t: 1000, kind: "Advert".into(), certain: true, from, what, relays: Some(1), again: false });
}

#[test]
fn someone_elses_advert_is_only_counted() {
    let mut k = Keeper::new(vec![other_key()]);
    assert_eq!(k.take(&advert(b"\x81N0CALL", b""), 1000), None);
    assert_eq!(k.others, counts("Advert"));
}

#[test]
fn a_forged_advert_with_your_key_is_not_yours() {
    let mut forged = advert(b"\x81N0CALL", b"");
    *forged.last_mut().unwrap() ^= 1;
    let mut k = keeper();
    assert_eq!(k.take(&forged, 1000), None);
    assert_eq!((k.others.len(), k.bad_signatures), (0, 1));
}

#[test]
fn a_message_that_matches_by_tag_is_never_certain() {
    let kept = keeper().take(&packet(2, &[0xaa, TAG, 1, 2, 9]), 1000).unwrap();
    let (from, what) = (hex(&public_key()), What::Message { to: "other 1".into() });
    assert_eq!(
        kept,
        Heard { t: 1000, kind: "Private message".into(), certain: false, from, what, relays: Some(0), again: false }
    );
}

#[test]
fn people_you_talk_to_are_numbered_and_their_tags_are_not_kept() {
    let mut k = keeper();
    for (n, (tag, name)) in [(0xaa, "other 1"), (0xbb, "other 2"), (0xaa, "other 1")].into_iter().enumerate() {
        assert_eq!(to(&k.take(&packet(2, &[tag, TAG, 1, 2, n as u8]), 0).unwrap()), name);
    }
    assert_eq!(k.take(&packet(2, &[TAG, 0xbb, 1, 2, 9]), 0).unwrap().from, "other 2");
}

#[test]
fn a_message_between_strangers_is_only_counted() {
    let mut k = keeper();
    assert_eq!(k.take(&packet(2, &[TAG ^ 1, TAG ^ 2, 1, 2]), 0), None);
    assert_eq!(k.others, counts("Private message"));
}

#[test]
fn a_login_with_your_key_is_certain_and_one_to_your_node_is_not() {
    let (mut k, mine) = (keeper(), hex(&public_key()));
    let sent = k.take(&login(0xaa, public_key()), 0).unwrap();
    assert_eq!((sent.certain, sent.from.as_str(), to(&sent)), (true, mine.as_str(), "other 1"));
    let received = k.take(&login(TAG, other_key()), 0).unwrap();
    assert_eq!((received.certain, received.from.as_str(), to(&received)), (false, "someone else", mine.as_str()));
    assert_eq!(k.take(&login(0xaa, other_key()), 0), None);
}

#[test]
fn a_relayed_copy_is_marked_and_strangers_are_counted_once() {
    let mut k = keeper();
    let again = [&b""[..], b"\x01", b"\x01\x02"].map(|path| k.take(&advert(b"\x81N0CALL", path), 0).unwrap().again);
    assert_eq!(again, [false, true, true]);
    for path in [&b""[..], b"\x01"] {
        k.take(&packet_by(5, b"\x11\x01\x02x", 1, path, 1), 0);
    }
    assert_eq!(k.others, counts("Channel message"));
}

#[test]
fn only_the_last_1000_packets_are_remembered() {
    let mut k = keeper();
    let mut take = |n: u32| k.take(&packet(2, &[&[TAG, 1, 1, 2][..], &n.to_le_bytes()].concat()), 0).unwrap().again;
    for n in 0..1000 {
        assert!(!take(n));
    }
    assert!(take(0));
    assert!(!take(1000));
    assert!(!take(0), "the oldest is forgotten");
}

#[test]
fn unreadable_packets_are_counted() {
    let mut k = keeper();
    assert_eq!((k.take(b"\xff\xff", 0), k.unreadable), (None, 1));
}

#[test]
fn nothing_about_strangers_is_in_what_is_kept() {
    let mut k = keeper();
    let kept = [
        login(TAG, other_key()),
        packet(2, b"\x03\xee\x01\x02secret"),
        packet(3, b"\x01\x02\x03\x04"),
        packet_by(5, b"\x77\x01\x02secret", 1, b"\xcd", 1),
    ]
    .map(|raw| k.take(&raw, 0));
    let text = serde_json::to_string(&(&kept, &k.others)).unwrap();
    for private in [&hex(&other_key())[..], "secret", &hex(b"secret"), "238", "119", "205"] {
        // the last three: tags ee, 77, cd
        assert!(!text.contains(private), "{private} is in {text}");
    }
}
