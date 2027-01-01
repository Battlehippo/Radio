"""Turns a recording into what a stranger could learn about your nodes, and how sure they could be."""
import json
import re
from dataclasses import dataclass, field

CALL_SIGN = re.compile(r"(?<![A-Z0-9])(?:[KNW][A-Z]?|A[A-L])[0-9][A-Z]{1,3}(?![A-Z0-9])", re.IGNORECASE)  # US amateur
CLOCK_OFF = 3600  # seconds: an advert dated further back may be an old one sent again


class BadRecording(Exception):
    pass


@dataclass(frozen=True)
class Finding:
    topic: str
    sure: str  # "certain", "possible" or "not seen"
    title: str
    evidence: str
    change: str = ""


@dataclass
class Node:
    name: str
    findings: list[Finding] = field(default_factory=list)
    times: list[tuple[int, bool]] = field(default_factory=list)  # when it sent something, and whether that is certain


@dataclass
class Report:
    start: int
    seconds: int
    nodes: list[Node]
    others: int | None  # packets about nobody on your list; None when not known
    gaps: list[tuple[int, int]]
    limits: list[str]


def read(text: str) -> Report:
    lines = []
    texts = text.splitlines()
    for number, line in enumerate(texts, 1):
        try:
            lines.append(json.loads(line))
        except ValueError:
            if number == 1 or number < len(texts):
                raise BadRecording(f"line {number} is damaged") from None
            # a last line that was being written when the recording was cut off
    try:
        if lines[0]["format"] != 1:
            raise BadRecording("it was made by another version of mesh-privacy")
        return _report(lines)
    except (IndexError, KeyError, TypeError, AttributeError, ValueError):
        raise BadRecording("it is not a mesh-privacy recording, or it is damaged") from None


def _report(lines: list[dict]) -> Report:
    head, last = lines[0], lines[-1]
    end = last if last.get("end") else None
    heard = [x for x in lines[1:] if "end" not in x and "gap" not in x and not x["again"]]
    keys = [bytes.fromhex(key).hex() for key in head["mine"] if key != head["listener"]]
    names = {key: f"Node {n}" for n, key in enumerate(keys, 1)}
    for x in heard:
        if x["kind"] == "Advert" and x["name"]:
            names[x["from"]] = x["name"]
    gaps, lost = [], None
    for x in lines:
        if x.get("gap") == "start":
            lost = x["t"]
        elif lost is not None and (x.get("gap") == "end" or x is last):
            gaps.append((lost, x["t"]))
            lost = None
    return Report(
        start=head["t"], seconds=last["t"] - head["t"], nodes=[_node(key, names, heard) for key in keys],
        others=sum(end["others"].values()) if end else None, gaps=gaps, limits=_limits(heard, gaps, end),
    )


def _node(key: str, names: dict[str, str], heard: list[dict]) -> Node:
    node = Node(names[key])
    sent = [x for x in heard if x["from"] == key]
    to_it = [x for x in heard if x.get("to") == key and x["from"] != key]
    node.times = [(x["t"], x["certain"]) for x in sent]
    if not sent and not to_it:
        return node
    adverts = [x for x in sent if x["kind"] == "Advert"]
    add = lambda *a: node.findings.append(Finding(*a))
    if adverts:
        called = list(dict.fromkeys(x["name"] for x in adverts if x["name"]))
        evidence = f"Readable in {_n(len(adverts), 'advert')}."
        change = "Anyone in range can read the name. Choose one that doesn't point to you."
        if any(CALL_SIGN.search(name) for name in called):
            evidence += " It looks like a US call sign. The FCC's public license search gives the holder's name and mailing address for one."
            change = ("If this node runs as an unlicensed device (Part 15), it doesn't need a call sign: a name without it gives away less. "
                      "If you run it under your amateur license (Part 97), you must identify, so keep it; encrypted messages are not allowed then (47 CFR 97.113(a)(4)).")
        if called:
            add("name", "certain", "Its name is " + " and ".join(f"“{name}”" for name in called), evidence, change)
        add("key", "certain", "It can be recognized again, even with a new name",
            "Every advert carries the same full public key, and the signature on it is right.",
            "This can't be switched off. Sending fewer adverts gives fewer chances to hear it.")
        places = [x["location"] for x in adverts if x["location"]]
        real = [p for p in places if p != [0, 0]]
        if real:
            lat, lon = real[-1]
            add("location", "certain", "Where it is", f"{_n(len(real), 'advert')} gave a position. Latest: {lat:.4f}, {lon:.4f}.",
                "Turn off sharing your location in adverts, in the MeshCore app.")
        elif places:
            add("location", "certain", "It shares its location, but sent no position yet",
                "The position in its adverts was 0, 0. Once the node knows where it is, it will tell everyone.",
                "Turn off sharing your location in adverts, in the MeshCore app.")
        else:
            add("location", "not seen", "Where it is", f"There was no position in the {_n(len(adverts), 'advert')} heard.")
    else:
        add("name", "not seen", "Its name", "No advert from it was heard. It will show its name and full key when it sends one.")
        add("location", "not seen", "Where it is", "No advert from it was heard, so whether it shares its location is not known.")
    logins = [x for x in sent if x["certain"] and x["kind"] != "Advert"]
    if logins:
        add("login", "certain", "Its key was used to contact another node",
            f"{_n(len(logins), 'login or anonymous request', 'logins or anonymous requests')} carried its full public key. The password is encrypted.",
            "This is how logging in to a repeater or room works. It happens only when you do that.")
    tagged = [x for x in sent if not x["certain"]]
    if tagged or to_it:
        evidence = []
        if tagged:
            to = _n(len({x["to"] for x in tagged}), "node")
            evidence.append(f"{_n(len(tagged), 'packet')} looked like {'it' if len(tagged) == 1 else 'they'} came from this node, to {to}.")
        if to_it:
            evidence.append(f"{_n(len(to_it), 'packet')} looked addressed to it.")
        add("contacts", "possible", "Who it talks to, and when", " ".join(evidence),
            "MeshCore has no setting that hides these tags. The text of private messages is encrypted.")
    return node


def _limits(heard: list[dict], gaps: list[tuple[int, int]], end: dict | None) -> list[str]:
    said = []
    oldest = max((x["t"] - x["sent"] for x in heard if x["kind"] == "Advert"), default=0)
    if oldest > CLOCK_OFF:
        said.append(f"An advert was dated {length(oldest)} before it was heard. The node's clock may be wrong, or someone sent an old advert again.")
    if gaps:
        said.append(f"The connection to the listening node was lost for {length(sum(b - a for a, b in gaps))}. Nothing was recorded then.")
    if end is None:
        return [*said, "The recording was cut off, so the totals at its end are missing."]
    if end["not_passed_on"] is None:
        said.append("How many packets the listening node heard but didn't pass on is not known.")
    elif end["not_passed_on"]:
        said.append(f"The listening node heard {_n(end['not_passed_on'], 'packet')} that it didn't pass on. Some packets are too long for it to pass on.")
    if end["bad_signatures"]:
        said.append(f"{_n(end['bad_signatures'], 'advert')} left out for a wrong signature: forged, or damaged on the way.")
    if end["unreadable"]:
        said.append(f"{_n(end['unreadable'], 'packet')} could not be read.")
    return said


def length(seconds: int) -> str:
    if seconds < 60:
        return _n(seconds, "second")
    return _n(round(seconds / 60), "minute") if seconds < 5400 else _n(round(seconds / 3600), "hour")


def _n(count: int, one: str, many: str = "") -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"
