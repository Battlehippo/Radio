//! Turns a recording into what a stranger could learn about your nodes, and how sure they could be.

use crate::recording::{Edge, End, FORMAT, Heard, Line, What};
use std::{collections::HashMap, fmt};

/// Seconds: an advert dated further back may be an old one sent again.
const CLOCK_OFF: i64 = 3600;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BadRecording {
    DamagedLine(usize),
    OtherVersion,
    NotARecording,
}

impl fmt::Display for BadRecording {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        match self {
            Self::DamagedLine(number) => write!(f, "line {number} is damaged"),
            Self::OtherVersion => write!(f, "it was made by another version of this app"),
            Self::NotARecording => write!(f, "it is not a recording, or it is damaged"),
        }
    }
}

impl std::error::Error for BadRecording {}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Topic {
    Name,
    Key,
    Location,
    Login,
    Contacts,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Sure {
    Certain,
    Possible,
    NotSeen,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Finding {
    pub topic: Topic,
    pub sure: Sure,
    pub title: String,
    pub evidence: String,
    /// What you can do about it.
    pub change: Option<&'static str>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Node {
    pub name: String,
    pub findings: Vec<Finding>,
    /// When it sent something, and whether that is certain.
    pub times: Vec<(i64, bool)>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Report {
    pub start: i64,
    pub seconds: i64,
    /// Your nodes, without the listener: it cannot hear itself.
    pub nodes: Vec<Node>,
    /// Packets about nobody on your list; `None` when not known.
    pub others: Option<u64>,
    pub gaps: Vec<(i64, i64)>,
    pub limits: Vec<String>,
}

pub fn read(text: &str) -> Result<Report, BadRecording> {
    let lines = parse(text)?;
    let (Some(Line::Start(start)), Some(last)) = (lines.first(), lines.last()) else { return Err(BadRecording::NotARecording) };
    if !start.mine.iter().chain([&start.listener]).all(|key| is_key(key)) {
        return Err(BadRecording::NotARecording);
    }
    let end = if let Line::End(end) = last { Some(end) } else { None };
    // Relayed copies are left out: they say nothing new.
    let heard: Vec<&Heard> =
        lines.iter().filter_map(|l| if let Line::Heard(h) = l { Some(h) } else { None }).filter(|h| !h.again).collect();

    let mut names = HashMap::new();
    for h in &heard {
        if let What::Advert { name, .. } = &h.what
            && !name.is_empty()
        {
            names.insert(&h.from, name);
        }
    }
    let nodes = start.mine.iter().filter(|key| **key != start.listener).zip(1..).map(|(key, number)| {
        let name = names.get(key).map_or_else(|| format!("Node {number}"), |name| (*name).clone());
        node(key, name, &heard)
    });
    let gaps = gaps(&lines, last.time());
    Ok(Report {
        start: start.t,
        seconds: last.time().saturating_sub(start.t),
        nodes: nodes.collect(),
        others: end.map(|end| end.others.values().fold(0_u64, |sum, n| sum.saturating_add(*n))),
        limits: limits(&heard, &gaps, end),
        gaps,
    })
}

fn parse(text: &str) -> Result<Vec<Line>, BadRecording> {
    let mut values: Vec<serde_json::Value> = vec![];
    let mut rest = text.lines().zip(1..).peekable();
    while let Some((line, number)) = rest.next() {
        match serde_json::from_str(line) {
            Ok(value) => values.push(value),
            // The last line may have been cut off while it was being written.
            Err(_) if number > 1 && rest.peek().is_none() => {}
            Err(_) => return Err(BadRecording::DamagedLine(number)),
        }
    }
    let format = values.first().and_then(|v| v.get("format")).ok_or(BadRecording::NotARecording)?;
    if format.as_u64() != Some(FORMAT.into()) {
        return Err(BadRecording::OtherVersion);
    }
    values.into_iter().map(|v| serde_json::from_value(v).map_err(|_| BadRecording::NotARecording)).collect()
}

fn is_key(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(|b| b.is_ascii_hexdigit())
}

fn gaps(lines: &[Line], end: i64) -> Vec<(i64, i64)> {
    let mut gaps = vec![];
    let mut lost = None;
    for line in lines {
        match line {
            Line::Gap { t, gap: Edge::Start } => lost = Some(*t),
            Line::Gap { t, gap: Edge::End } => gaps.extend(lost.take().map(|from| (from, *t))),
            _ => {}
        }
    }
    // Nothing is known after a loss that is the last line.
    if !matches!(lines.last(), Some(Line::Gap { .. })) {
        gaps.extend(lost.map(|from| (from, end)));
    }
    gaps
}

fn node(key: &str, name: String, heard: &[&Heard]) -> Node {
    let sent: Vec<_> = heard.iter().filter(|h| h.from == key).collect();
    let to_it = heard.iter().filter(|h| h.from != key && matches!(&h.what, What::Message { to } if to == key)).count();
    let mut findings = vec![];
    if !sent.is_empty() || to_it > 0 {
        let adverts: Vec<_> = sent
            .iter()
            .filter_map(
                |h| if let What::Advert { name, location, .. } = &h.what { Some((name.as_str(), *location)) } else { None },
            )
            .collect();
        if adverts.is_empty() {
            not_advertised(&mut findings);
        } else {
            advertised(&mut findings, &adverts);
        }
        // To whom, for messages whose sender is certain and those that only look like this node's.
        let to = |certain| {
            let matching = sent.iter().filter(move |h| h.certain == certain);
            matching.filter_map(|h| if let What::Message { to } = &h.what { Some(to.as_str()) } else { None }).collect::<Vec<_>>()
        };
        let logins = to(true).len();
        if logins > 0 {
            findings.push(Finding {
                topic: Topic::Login,
                sure: Sure::Certain,
                title: "Its key was used to contact another node".into(),
                evidence: format!(
                    "{} carried its full public key. The password is encrypted.",
                    count(logins, "login or anonymous request", "logins or anonymous requests")
                ),
                change: Some("This is how logging in to a repeater or room works. It happens only when you do that."),
            });
        }
        findings.extend(contacts(to(false), to_it));
    }
    Node { name, findings, times: sent.iter().map(|h| (h.t, h.certain)).collect() }
}

fn not_advertised(findings: &mut Vec<Finding>) {
    let mut add = |topic, title: &str, evidence: &str| {
        findings.push(Finding { topic, sure: Sure::NotSeen, title: title.into(), evidence: evidence.into(), change: None });
    };
    add(Topic::Name, "Its name", "No advert from it was heard. It will show its name and full key when it sends one.");
    add(Topic::Location, "Where it is", "No advert from it was heard, so whether it shares its location is not known.");
}

fn advertised(findings: &mut Vec<Finding>, adverts: &[(&str, Option<(f64, f64)>)]) {
    let mut add =
        |topic, sure, title: String, evidence: String, change| findings.push(Finding { topic, sure, title, evidence, change });
    let heard = count(adverts.len(), "advert", "adverts");

    let mut called: Vec<&str> = vec![];
    for (name, _) in adverts {
        if !name.is_empty() && !called.contains(name) {
            called.push(name);
        }
    }
    if !called.is_empty() {
        let title = format!("Its name is {}", called.iter().map(|name| format!("“{name}”")).collect::<Vec<_>>().join(" and "));
        let evidence = format!("Readable in {heard}.");
        if called.iter().any(|name| has_call_sign(name)) {
            add(
                Topic::Name,
                Sure::Certain,
                title,
                evidence
                    + " It looks like a US call sign. The FCC's public license search gives the holder's name and mailing address for one.",
                Some(
                    "If this node runs as an unlicensed device (Part 15), it doesn't need a call sign: a name without it gives away less. \
                     If you run it under your amateur license (Part 97), you must identify, so keep it; encrypted messages are not allowed \
                     then (47 CFR 97.113(a)(4)).",
                ),
            );
        } else {
            let change = "Anyone in range can read the name. Choose one that doesn't point to you.";
            add(Topic::Name, Sure::Certain, title, evidence, Some(change));
        }
    }

    add(
        Topic::Key,
        Sure::Certain,
        "It can be recognized again, even with a new name".into(),
        "Every advert carries the same full public key, and the signature on it is right.".into(),
        Some("This can't be switched off. Sending fewer adverts gives fewer chances to hear it."),
    );

    let places: Vec<_> = adverts.iter().filter_map(|(_, place)| *place).collect();
    let real: Vec<_> = places.iter().filter(|place| **place != (0.0, 0.0)).collect();
    let turn_off = Some("Turn off sharing your location in adverts, in the MeshCore app.");
    if let Some((lat, lon)) = real.last() {
        let evidence = format!("{} gave a position. Latest: {lat:.4}, {lon:.4}.", count(real.len(), "advert", "adverts"));
        add(Topic::Location, Sure::Certain, "Where it is".into(), evidence, turn_off);
    } else if !places.is_empty() {
        add(
            Topic::Location,
            Sure::Certain,
            "It shares its location, but sent no position yet".into(),
            "The position in its adverts was 0, 0. Once the node knows where it is, it will tell everyone.".into(),
            turn_off,
        );
    } else {
        let evidence = format!("There was no position in the {heard} heard.");
        add(Topic::Location, Sure::NotSeen, "Where it is".into(), evidence, None);
    }
}

/// `tagged`: to whom each packet went that looked like this node's. `to_it`: how many looked addressed to it.
fn contacts(mut tagged: Vec<&str>, to_it: usize) -> Option<Finding> {
    let mut evidence = vec![];
    let sent = tagged.len();
    if sent > 0 {
        tagged.sort_unstable();
        tagged.dedup();
        let (it, to) = (if sent == 1 { "it" } else { "they" }, count(tagged.len(), "node", "nodes"));
        evidence.push(format!("{} looked like {it} came from this node, to {to}.", count(sent, "packet", "packets")));
    }
    if to_it > 0 {
        evidence.push(format!("{} looked addressed to it.", count(to_it, "packet", "packets")));
    }
    (!evidence.is_empty()).then(|| Finding {
        topic: Topic::Contacts,
        sure: Sure::Possible,
        title: "Who it talks to, and when".into(),
        evidence: evidence.join(" "),
        change: Some("MeshCore has no setting that hides these tags. The text of private messages is encrypted."),
    })
}

/// The shape of a US amateur call sign, anywhere in the name.
fn has_call_sign(name: &str) -> bool {
    name.to_ascii_uppercase().split(|c: char| !c.is_ascii_alphanumeric()).any(|word| {
        let Some((prefix, suffix)) = word.split_once(|c: char| c.is_ascii_digit()) else { return false };
        matches!(prefix.as_bytes(), [b'K' | b'N' | b'W'] | [b'K' | b'N' | b'W', _] | [b'A', b'A'..=b'L'])
            && (1..=3).contains(&suffix.len())
            && suffix.bytes().all(|b| b.is_ascii_uppercase())
    })
}

/// What the recording cannot tell, or may have wrong.
fn limits(heard: &[&Heard], gaps: &[(i64, i64)], end: Option<&End>) -> Vec<String> {
    let mut said = vec![];
    let ages = heard
        .iter()
        .filter_map(|h| if let What::Advert { sent, .. } = h.what { Some(h.t.saturating_sub(sent.into())) } else { None });
    if let Some(oldest) = ages.max().filter(|age| *age > CLOCK_OFF) {
        said.push(format!(
            "An advert was dated {} before it was heard. The node's clock may be wrong, or someone sent an old advert again.",
            length(oldest)
        ));
    }
    if !gaps.is_empty() {
        let lost = gaps.iter().fold(0_i64, |sum, (from, to)| sum.saturating_add(to.saturating_sub(*from)));
        said.push(format!("The connection to the listening node was lost for {}. Nothing was recorded then.", length(lost)));
    }
    let Some(end) = end else {
        said.push("The recording was cut off, so the totals at its end are missing.".into());
        return said;
    };
    match end.not_passed_on {
        None => said.push("How many packets the listening node heard but didn't pass on is not known.".into()),
        Some(0) => {}
        Some(missed) => said.push(format!(
            "The listening node heard {} that it didn't pass on. Some packets are too long for it to pass on.",
            count(missed, "packet", "packets")
        )),
    }
    if end.bad_signatures > 0 {
        said.push(format!(
            "{} left out for a wrong signature: forged, or damaged on the way.",
            count(end.bad_signatures, "advert", "adverts")
        ));
    }
    if end.unreadable > 0 {
        said.push(format!("{} could not be read.", count(end.unreadable, "packet", "packets")));
    }
    said
}

pub fn length(seconds: i64) -> String {
    let in_units = |unit: f64| (seconds as f64 / unit).round_ties_even() as i64;
    match seconds {
        ..60 => count(seconds, "second", "seconds"),
        60..5400 => count(in_units(60.0), "minute", "minutes"),
        _ => count(in_units(3600.0), "hour", "hours"),
    }
}

fn count<N: PartialEq + From<u8> + fmt::Display>(number: N, one: &str, many: &str) -> String {
    let word = if number == N::from(1) { one } else { many };
    format!("{number} {word}")
}
