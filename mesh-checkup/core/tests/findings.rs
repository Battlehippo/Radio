//! What the report may claim, and how sure it may sound.

#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::arithmetic_side_effects)]

use checkup_core::findings::{BadRecording, Finding, Node, Report, Sure, Topic, length, read};
use serde_json::{Value, json};

fn listener() -> String {
    "55".repeat(32)
}

fn mine() -> String {
    "aa".repeat(32)
}

/// A line with some fields changed.
fn with(mut line: Value, more: Value) -> Value {
    line.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
    line
}

fn start() -> Value {
    // mesh-privacy's first recordings also had the firmware's version.
    json!({"t": 1000, "format": 1, "listener": listener(), "firmware": "v1.19.0", "radio": "910.525 MHz", "mine": [listener(), mine()]})
}

fn advert(t: i64) -> Value {
    json!({"t": t, "kind": "Advert", "certain": true, "from": mine(), "name": "N0CALL", "location": null, "sent": t, "relays": 0, "again": false})
}

fn message(t: i64) -> Value {
    json!({"t": t, "kind": "Private message", "certain": false, "from": mine(), "to": "other 1", "relays": null, "again": false})
}

fn end() -> Value {
    json!({"t": 1180, "end": true, "others": {"Advert": 2, "Receipt": 1}, "bad_signatures": 0, "unreadable": 0, "not_passed_on": 0})
}

fn text(lines: &[Value]) -> String {
    lines.iter().map(|line| format!("{line}\n")).collect()
}

fn report(lines: &[Value]) -> Report {
    read(&text(lines)).unwrap()
}

/// The report about one node, from these lines between a start and an end.
fn node(lines: &[Value]) -> Node {
    report(&[&[start()], lines, &[end()]].concat()).nodes.remove(0)
}

fn about(node: &Node, topic: Topic) -> &Finding {
    node.findings.iter().find(|f| f.topic == topic).unwrap()
}

#[test]
fn the_listener_is_not_reported_on_because_it_cannot_hear_itself() {
    let r = report(&[start(), advert(1010), end()]);
    assert_eq!(r.nodes.iter().map(|n| n.name.as_str()).collect::<Vec<_>>(), ["N0CALL"]);
    assert_eq!((r.start, r.seconds, r.others), (1000, 180, Some(3)));
}

#[test]
fn name_and_key_are_certain() {
    let n = node(&[advert(1010), advert(1050)]);
    let name = about(&n, Topic::Name);
    assert_eq!((name.sure, about(&n, Topic::Key).sure), (Sure::Certain, Sure::Certain));
    assert!(name.title.contains("“N0CALL”") && name.evidence.contains("2 adverts"));
}

#[test]
fn every_name_it_used_is_told_and_the_latest_is_its_title() {
    let n = node(&[advert(1010), with(advert(1020), json!({"name": "Hilltop"})), with(advert(1030), json!({"name": ""}))]);
    assert_eq!((n.name.as_str(), about(&n, Topic::Name).title.as_str()), ("Hilltop", "Its name is “N0CALL” and “Hilltop”"));
}

#[test]
fn a_call_sign_in_the_name_leads_to_a_person() {
    // KA0XXX cannot be anyone's: amateur call signs never have X as the first letter after the digit.
    let cases = [
        ("KA0XXX", true),
        ("ka0xxx-base", true),
        ("My KA0XXX", true),
        ("AL0X", true),
        ("K0XXX", true),
        ("AM0XXX", false),
        ("KAA0XXX", false),
        ("KA0XXXX", false),
        ("KA0X1", false),
        ("B0XXX", false),
        ("Hilltop", false),
        ("Route 66", false),
        ("K9", false),
    ];
    for (name, warned) in cases {
        let n = node(&[with(advert(1010), json!({"name": name}))]);
        assert_eq!(about(&n, Topic::Name).evidence.contains("FCC"), warned, "{name}");
    }
}

#[test]
fn a_shared_location_is_certain_and_says_how_to_stop_it() {
    let n = node(&[with(advert(1010), json!({"location": [12.345678, -98.765432]}))]);
    let f = about(&n, Topic::Location);
    assert_eq!(f.sure, Sure::Certain);
    assert!(f.evidence.contains("12.3457, -98.7654") && f.change.unwrap().contains("Turn off"));
}

#[test]
fn the_latest_position_is_told() {
    let at = |t, lat| with(advert(t), json!({"location": [lat, 5.0]}));
    let n = node(&[at(1010, 1.0), at(1020, 2.0), at(1030, 0.0), with(advert(1040), json!({"location": [0.0, 0.0]}))]);
    assert_eq!(about(&n, Topic::Location).evidence, "3 adverts gave a position. Latest: 0.0000, 5.0000.");
    let n = node(&[at(1010, 1.0), at(1020, 2.0)]);
    assert!(about(&n, Topic::Location).evidence.ends_with("Latest: 2.0000, 5.0000."));
}

#[test]
fn sharing_without_a_position_is_not_called_a_location() {
    let n = node(&[with(advert(1010), json!({"location": [0.0, 0.0]}))]);
    let f = about(&n, Topic::Location);
    assert!(f.sure == Sure::Certain && f.title.contains("no position"));
}

#[test]
fn no_location_heard_is_not_seen_rather_than_private() {
    let n = node(&[advert(1010)]);
    let f = about(&n, Topic::Location);
    assert!(f.sure == Sure::NotSeen && f.evidence.contains("1 advert "));
}

#[test]
fn without_an_advert_name_key_and_location_are_simply_not_known() {
    let n = node(&[message(1020)]);
    assert_eq!(n.name, "Node 1");
    let found: Vec<_> = n.findings.iter().map(|f| (f.topic, f.sure)).collect();
    assert_eq!(found, [(Topic::Name, Sure::NotSeen), (Topic::Location, Sure::NotSeen), (Topic::Contacts, Sure::Possible)]);
}

#[test]
fn contacts_are_only_ever_possible() {
    let n = node(&[
        message(1020),
        message(1030),
        with(message(1040), json!({"to": "other 2"})),
        with(message(1050), json!({"to": listener()})),
        with(message(1060), json!({"from": "other 1", "to": mine()})),
    ]);
    let f = about(&n, Topic::Contacts);
    assert_eq!(f.sure, Sure::Possible);
    assert_eq!(f.evidence, "4 packets looked like they came from this node, to 3 nodes. 1 packet looked addressed to it.");
}

#[test]
fn a_node_that_only_received_is_reported_on() {
    let n = node(&[with(message(1060), json!({"from": "other 1", "to": mine()}))]);
    assert_eq!(about(&n, Topic::Contacts).evidence, "1 packet looked addressed to it.");
    assert_eq!(n.times, []);
}

#[test]
fn a_packet_to_itself_is_told_once() {
    let n = node(&[with(message(1060), json!({"to": mine()}))]);
    assert_eq!(about(&n, Topic::Contacts).evidence, "1 packet looked like it came from this node, to 1 node.");
}

#[test]
fn a_login_is_certain_and_not_counted_as_a_contact() {
    let n = node(&[with(message(1020), json!({"certain": true, "kind": "Login or anonymous request"}))]);
    let f = about(&n, Topic::Login);
    assert!(f.sure == Sure::Certain && f.evidence.starts_with("1 login or anonymous request carried"));
    assert!(n.findings.iter().all(|f| f.topic != Topic::Contacts));
}

#[test]
fn relayed_copies_are_not_counted_again() {
    let n = node(&[advert(1010), with(advert(1011), json!({"again": true, "relays": 1}))]);
    assert!(about(&n, Topic::Name).evidence.contains("1 advert"));
    assert_eq!(n.times, [(1010, true)]);
}

#[test]
fn a_node_that_was_not_heard() {
    let r = report(&[with(start(), json!({"mine": [listener(), mine(), "bb".repeat(32)]})), advert(1010), end()]);
    assert_eq!(r.nodes[1], Node { name: "Node 2".into(), findings: vec![], times: vec![] });
}

#[test]
fn times_say_which_are_certain() {
    assert_eq!(node(&[advert(1010), message(1020)]).times, [(1010, true), (1020, false)]);
}

#[test]
fn an_old_advert_may_be_a_replay() {
    let limits = |sent: i64| report(&[start(), with(advert(100_000), json!({"sent": sent})), end()]).limits;
    assert!(limits(100_000 - 7200)[0].starts_with("An advert was dated 2 hours before"));
    assert!(limits(100_000 - 3601)[0].starts_with("An advert was dated"));
    assert_eq!(limits(100_000 - 3600), [""; 0]);
}

#[test]
fn limits_of_the_recording_are_told() {
    let gap = |t, edge| json!({"t": t, "gap": edge});
    let counts = json!({"not_passed_on": 4, "bad_signatures": 2, "unreadable": 1});
    let r = report(&[start(), gap(1100, "start"), gap(1160, "end"), with(end(), counts)]);
    assert_eq!(r.gaps, [(1100, 1160)]);
    for (said, part) in r.limits.iter().zip(["lost for 1 minute", "heard 4 packets", "2 adverts left out", "1 packet could not"])
    {
        assert!(said.contains(part), "{said}");
    }
    assert_eq!(r.limits.len(), 4);
    let r = report(&[start(), with(end(), json!({"not_passed_on": null}))]);
    assert!(r.limits[0].contains("not known"));
}

#[test]
fn a_connection_that_never_came_back_is_a_gap_until_the_end() {
    let lost = |t| json!({"t": t, "gap": "start"});
    assert_eq!(report(&[start(), lost(1100), end()]).gaps, [(1100, 1180)]);
    assert_eq!(report(&[start(), lost(1180), end()]).gaps, [(1180, 1180)], "lost in the last second");
    assert_eq!(report(&[start(), lost(1100)]).gaps, [], "cut off right after");
}

#[test]
fn a_recording_that_was_cut_off_is_still_read() {
    let whole = text(&[start(), advert(1090)]);
    for text in [whole.clone(), whole + "{\"t\": 11"] {
        let r = read(&text).unwrap();
        assert_eq!((r.nodes[0].name.as_str(), r.others, r.seconds), ("N0CALL", None, 90));
        assert!(r.limits[0].contains("cut off"));
    }
}

#[test]
fn anything_else_is_refused_and_says_why() {
    use BadRecording::*;
    let after_start = |line: &str| text(&[start()]) + line + "\n";
    let cases = [
        (String::new(), NotARecording),
        ("hello".into(), DamagedLine(1)),
        ("{}".into(), NotARecording),
        ("[]".into(), NotARecording),
        (text(&[with(start(), json!({"format": 2}))]), OtherVersion),
        (after_start("nonsense") + &text(&[end()]), DamagedLine(2)),
        (after_start("{\"t\": 5}"), NotARecording),
        (after_start("{\"kind\": \"Advert\"}"), NotARecording),
        (text(&[with(start(), json!({"mine": "x"}))]), NotARecording),
        (text(&[with(start(), json!({"mine": ["<b>"]}))]), NotARecording),
        (text(&[with(start(), json!({"mine": ["aa"]}))]), NotARecording),
        (text(&[with(start(), json!({"listener": "zz".repeat(32)}))]), NotARecording),
    ];
    for (text, why) in cases {
        assert_eq!(read(&text), Err(why), "{text}");
    }
}

#[test]
fn times_at_the_very_edge_do_not_crash() {
    let lines = [
        start(),
        json!({"t": i64::MIN, "gap": "start"}),
        json!({"t": i64::MAX, "gap": "end"}),
        with(advert(i64::MAX), json!({"sent": 0})),
    ];
    assert_eq!(report(&lines).gaps, [(i64::MIN, i64::MAX)]);
}

#[test]
fn lengths_are_in_words() {
    let cases =
        [(1, "1 second"), (59, "59 seconds"), (60, "1 minute"), (5399, "90 minutes"), (5400, "2 hours"), (7200, "2 hours")];
    for (seconds, words) in cases {
        assert_eq!(length(seconds), words);
    }
}
