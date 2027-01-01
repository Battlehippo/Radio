//! A whole recording, from a pretend node to the saved file. Time is pretend too, so waiting takes no time.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::arithmetic_side_effects)]

#[path = "../../core/tests/made_up/mod.rs"]
mod made_up;
mod pretend_node;

use checkup_core::findings;
use checkup_core::meshcore::keep::hex;
use checkup_listen::node::{Node, Question};
use checkup_listen::record::{Failed, record};
use made_up::{advert, packet, public_key};
use pretend_node::{LISTENER_KEY, PIN, Pretend, about};
use serde_json::{Value, json};
use std::{cell::Cell, fs, path::Path, time::Duration};
use tokio::{sync::oneshot, time::sleep};

const MOMENT: Duration = Duration::from_millis(10);

/// Runs `play` during a recording, then stops it. Returns the saved lines.
async fn recorded(node: &Pretend, folder: &Path, mine: Vec<[u8; 32]>, play: impl AsyncFnOnce()) -> Result<Vec<Value>, Failed> {
    let (stop, stopped) = oneshot::channel::<()>();
    let (time, mut said) = (Cell::new(999), vec![]);
    let clock = || {
        time.set(time.get() + 1);
        time.get()
    };
    let recording =
        record(node, &mine, folder, async { _ = stopped.await }, clock, |line| said.push(serde_json::to_value(line).unwrap()));
    let playing = async {
        sleep(MOMENT).await;
        play().await;
        sleep(MOMENT).await;
        _ = stop.send(());
    };
    let (path, ()) = tokio::join!(recording, playing);
    let lines: Vec<Value> = fs::read_to_string(path?).unwrap().lines().map(|l| serde_json::from_str(l).unwrap()).collect();
    assert_eq!(said, lines, "what is shown is what is saved");
    Ok(lines)
}

fn folder() -> tempfile::TempDir {
    tempfile::tempdir().unwrap()
}

fn named(name: &str) -> Vec<u8> {
    advert(&[b"\x81", name.as_bytes()].concat(), b"")
}

/// The gaps and names, in order, without the first and last lines.
fn story(lines: &[Value]) -> Vec<&str> {
    lines[1..lines.len() - 1].iter().map(|x| x["gap"].as_str().or(x["name"].as_str()).unwrap()).collect()
}

#[tokio::test(start_paused = true)]
async fn a_recording_says_who_listened_what_was_heard_and_how_it_ended() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![public_key()], async || {
        node.hear(&named("N0CALL"));
        node.hear(&packet(5, b"\x11\x01\x02x"));
        node.hear(b"\xff\xff");
        node.state().received += 2; // heard, but too long for the node to pass on
    });
    let lines = lines.await.unwrap();
    let mine = [hex(&public_key()), hex(&LISTENER_KEY)];
    let radio = "910.525 MHz, 62.5 kHz, SF7, CR5";
    assert_eq!(lines[0], json!({"t": 1000, "format": 1, "listener": hex(&LISTENER_KEY), "radio": radio, "mine": mine}));
    assert_eq!((&lines[1]["kind"], &lines[1]["name"]), (&json!("Advert"), &json!("N0CALL")));
    let end = json!({"t": lines[2]["t"], "end": true, "others": {"Channel message": 1}, "bad_signatures": 0, "unreadable": 1, "not_passed_on": 2});
    assert_eq!((lines.len(), &lines[2]), (3, &end));
}

#[tokio::test(start_paused = true)]
async fn a_recording_can_be_reported_on() {
    let (node, folder) = (Pretend::new(), folder());
    recorded(&node, folder.path(), vec![public_key()], async || node.hear(&named("N0CALL"))).await.unwrap();
    let file = fs::read_dir(folder.path()).unwrap().next().unwrap().unwrap().path();
    assert_eq!(findings::read(&fs::read_to_string(file).unwrap()).unwrap().nodes[0].name, "N0CALL");
}

#[tokio::test(start_paused = true)]
async fn only_the_two_checked_questions_are_ever_asked() {
    // Each was read in MeshCore's source (companion-v1.19.0, MyMesh.cpp) to make nothing transmit and change nothing.
    // Two must never be added: 66 runs typed commands, and the answer to 22 (the firmware version) holds the PIN.
    assert_eq!(Question::Myself.bytes(), b"\x01\0\0\0\0\0\0\0mesh-checkup");
    assert_eq!(Question::Counters.bytes(), [56, 2]);
    let (node, folder) = (Pretend::new(), folder());
    recorded(&node, folder.path(), vec![], async || {}).await.unwrap();
    assert_eq!(node.state().asked, [Question::Myself, Question::Counters, Question::Counters]);
}

#[tokio::test(start_paused = true)]
async fn a_lost_connection_is_a_gap_and_recording_goes_on() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![public_key()], async || {
        node.hear(&named("before"));
        node.drop_connection();
        node.state().reachable = false;
        sleep(Duration::from_secs(12)).await;
        assert_eq!(node.state().open, 0, "the lost connection is let go");
        node.state().received += 2; // during the gap
        node.state().reachable = true;
        sleep(Duration::from_secs(5)).await;
        node.hear(&named("after"));
    });
    let lines = lines.await.unwrap();
    assert_eq!(story(&lines), ["before", "start", "end", "after"]);
    assert_eq!(lines.last().unwrap()["not_passed_on"], 2);
}

#[tokio::test(start_paused = true)]
async fn stopping_while_the_node_is_out_of_range_still_ends_the_file() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![], async || {
        node.state().reachable = false;
        node.drop_connection();
    });
    let lines = lines.await.unwrap();
    assert_eq!(story(&lines), ["start"]);
    assert_eq!((&lines[2]["end"], &lines[2]["not_passed_on"]), (&json!(true), &Value::Null));
}

#[tokio::test(start_paused = true)]
async fn a_node_that_restarted_lost_its_count() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![], async || {
        node.hear(&named("N0CALL"));
        node.state().received = 0;
    });
    assert_eq!(lines.await.unwrap().last().unwrap()["not_passed_on"], Value::Null);
}

#[tokio::test(start_paused = true)]
async fn a_packet_that_arrives_just_before_an_answer_is_neither_lost_nor_counted_twice() {
    // Asked in this order: itself (1), the count when starting (2) and when stopping (3).
    for (question, others) in [(1, 1), (2, 1), (3, 0)] {
        let (node, folder) = (Pretend::new(), folder());
        node.state().busy_at = Some((question, packet(5, b"\x11\x01\x02x")));
        let end = recorded(&node, folder.path(), vec![], async || {}).await.unwrap().pop().unwrap();
        assert_eq!(end["not_passed_on"], 0, "question {question}");
        assert_eq!(end["others"]["Channel message"].as_u64().unwrap_or(0), others, "question {question}");
    }
}

#[tokio::test(start_paused = true)]
async fn no_connection_or_no_answer_makes_no_file() {
    for (reachable, answers, why) in [(false, true, "out of range"), (true, false, "the node did not answer")] {
        let (node, folder) = (Pretend::new(), folder());
        node.state().reachable = reachable;
        node.state().answers = answers;
        let failed = recorded(&node, folder.path(), vec![], async || {}).await.unwrap_err();
        assert_eq!(failed.to_string(), why);
        assert_eq!((fs::read_dir(folder.path()).unwrap().count(), node.state().open), (0, 0));
    }
}

#[tokio::test(start_paused = true)]
async fn the_node_is_let_go_when_recording_stops() {
    let (node, folder) = (Pretend::new(), folder());
    recorded(&node, folder.path(), vec![], async || assert_eq!(node.state().open, 1)).await.unwrap();
    let state = node.state();
    assert_eq!((state.made, state.open), (1, 0));
}

#[tokio::test(start_paused = true)]
async fn the_listening_node_is_yours_too() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![], async || node.hear(&packet(2, &[LISTENER_KEY[0], 0xbb, 1, 2, 9])));
    assert_eq!(lines.await.unwrap()[1]["to"], hex(&LISTENER_KEY));
}

#[tokio::test(start_paused = true)]
async fn a_node_listed_twice_is_one_node() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![LISTENER_KEY, public_key(), public_key()], async || {}).await.unwrap();
    assert_eq!(lines[0]["mine"], json!([hex(&public_key()), hex(&LISTENER_KEY)]));
}

#[tokio::test(start_paused = true)]
async fn an_earlier_recording_is_never_written_over() {
    let (node, folder) = (Pretend::new(), folder());
    let earlier = folder.path().join("1000.jsonl");
    fs::write(&earlier, "earlier").unwrap();
    let failed = recorded(&node, folder.path(), vec![], async || {}).await.unwrap_err();
    assert!(matches!(failed, Failed::File(_)) && failed.to_string().starts_with("the recording could not be saved"));
    assert_eq!(fs::read_to_string(earlier).unwrap(), "earlier");
}

#[cfg(unix)]
#[tokio::test(start_paused = true)]
async fn only_your_account_can_read_a_recording() {
    use std::os::unix::fs::PermissionsExt;
    let (node, outer) = (Pretend::new(), folder());
    let folder = outer.path().join("new");
    recorded(&node, &folder, vec![], async || {}).await.unwrap();
    let mode = |path: &Path| fs::metadata(path).unwrap().permissions().mode() & 0o777;
    assert_eq!((mode(&folder), mode(&folder.join("1000.jsonl"))), (0o700, 0o600));
}

#[tokio::test(start_paused = true)]
async fn neither_the_pin_nor_strangers_are_in_the_file() {
    let (node, folder) = (Pretend::new(), folder());
    let lines = recorded(&node, folder.path(), vec![], async || {
        node.say(about()); // never asked for, and ignored if it comes
        node.hear(&named("N0CALL"));
        node.hear(&packet(2, b"\xaa\xbb\x01\x02secret"));
    });
    let text = format!("{:?}", lines.await.unwrap());
    for private in [&PIN.to_string()[..], "N0CALL", &hex(&public_key()), "secret"] {
        assert!(!text.contains(private), "{private} is in {text}");
    }
}

#[tokio::test(start_paused = true)]
async fn cut_off_and_unknown_messages_are_ignored() {
    let node = Pretend::new();
    let (mut open, _) = Node::open(&node).await.unwrap();
    for message in [&b""[..], b"\x88", b"\x88\x01\x02", b"\x05\x01", b"\x18\x02\x01", b"\x18\x01\0\0\0\0\0\0\0\0", b"\xff"] {
        node.say(message.to_vec());
    }
    node.say(b"\x88\x01\x02x".to_vec());
    assert_eq!(open.packet().await.unwrap(), b"x");
    assert_eq!(open.received().await, Some(0));
}

#[tokio::test(start_paused = true)]
async fn a_node_that_talks_but_never_answers_is_given_up_on() {
    let node = Pretend::new();
    let (mut open, _) = Node::open(&node).await.unwrap();
    node.state().answers = false;
    let chatter = async {
        for _ in 0..20 {
            sleep(Duration::from_secs(1)).await;
            node.hear(b"x");
        }
    };
    let asked = async {
        let before = tokio::time::Instant::now();
        (open.received().await, before.elapsed())
    };
    let ((answer, took), ()) = tokio::join!(asked, chatter);
    assert_eq!((answer, took.as_secs()), (None, 5));
}
