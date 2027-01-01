"""What the report may claim, and how sure it may sound."""
import json

import pytest

from mesh_privacy.findings import BadRecording, read

LISTENER, NODE, NODE2 = "55" * 32, "aa" * 32, "bb" * 32


def start(**more):
    return {"t": 1000, "format": 1, "listener": LISTENER, "firmware": "v1.19.0", "radio": "910.525 MHz", "mine": [LISTENER, NODE], **more}


def advert(t=1010, **more):
    return {"t": t, "kind": "Advert", "certain": True, "from": NODE, "name": "N0CALL", "location": None, "sent": t, "relays": 0, "again": False, **more}


def message(t=1020, **more):
    return {"t": t, "kind": "Private message", "certain": False, "from": NODE, "to": "other 1", "relays": 0, "again": False, **more}


def end(t=1180, **more):
    return {"t": t, "end": True, "others": {"Advert": 3}, "bad_signatures": 0, "unreadable": 0, "not_passed_on": 0, **more}


def report(*lines):
    return read("\n".join(json.dumps(line) for line in lines) + "\n")


def about(node, topic):
    return next(f for f in node.findings if f.topic == topic)


def test_the_listener_is_not_reported_on_because_it_cannot_hear_itself():
    r = report(start(), advert(), end())
    assert [n.name for n in r.nodes] == ["N0CALL"]
    assert (r.seconds, r.others) == (180, 3)


def test_name_and_key_are_certain():
    node = report(start(), advert(), advert(1050), end()).nodes[0]
    assert (about(node, "name").sure, about(node, "key").sure) == ("certain", "certain")
    assert "N0CALL" in about(node, "name").title and "2 adverts" in about(node, "name").evidence


# KA0XXX cannot be anyone's: amateur call signs never have X as the first letter after the digit.
@pytest.mark.parametrize("name, warned", [("KA0XXX", True), ("ka0xxx-base", True), ("My KA0XXX", True), ("Hilltop", False), ("Route 66", False), ("K9", False)])
def test_a_call_sign_in_the_name_leads_to_a_person(name, warned):
    assert ("FCC" in about(report(start(), advert(name=name), end()).nodes[0], "name").evidence) == warned


def test_a_shared_location_is_certain_and_says_how_to_stop_it():
    f = about(report(start(), advert(location=[12.345678, -98.765432]), end()).nodes[0], "location")
    assert f.sure == "certain" and "12.3457, -98.7654" in f.evidence and "Turn off" in f.change


def test_sharing_without_a_position_is_not_called_a_location():
    f = about(report(start(), advert(location=[0.0, 0.0]), end()).nodes[0], "location")
    assert f.sure == "certain" and "no position" in f.title


def test_no_location_heard_is_not_seen_rather_than_private():
    f = about(report(start(), advert(), end()).nodes[0], "location")
    assert f.sure == "not seen" and "1 advert" in f.evidence


def test_without_an_advert_name_key_and_location_are_simply_not_known():
    node = report(start(), message(), end()).nodes[0]
    assert node.name == "Node 1"
    assert {f.topic: f.sure for f in node.findings} == {"name": "not seen", "location": "not seen", "contacts": "possible"}


def test_contacts_are_only_ever_possible():
    lines = [message(1020), message(1030), message(1040, to="other 2"), message(1050, to=LISTENER), message(1060, **{"from": "other 1", "to": NODE})]
    f = about(report(start(), *lines, end()).nodes[0], "contacts")
    assert f.sure == "possible"
    assert "4 packets" in f.evidence and "to 3 nodes" in f.evidence and "1 packet" in f.evidence


def test_a_login_is_certain():
    f = about(report(start(), message(certain=True, kind="Login or anonymous request"), end()).nodes[0], "login")
    assert f.sure == "certain"


def test_relayed_copies_are_not_counted_again():
    node = report(start(), advert(), advert(1011, again=True, relays=1), end()).nodes[0]
    assert "1 advert" in about(node, "name").evidence and len(node.times) == 1


def test_a_node_that_was_not_heard():
    r = report(start(mine=[LISTENER, NODE, NODE2]), advert(), end())
    quiet = r.nodes[1]
    assert (quiet.name, quiet.findings, quiet.times) == ("Node 2", [], [])


def test_times_say_which_are_certain():
    assert report(start(), advert(1010), message(1020), end()).nodes[0].times == [(1010, True), (1020, False)]


def test_an_old_advert_may_be_a_replay():
    assert report(start(), advert(sent=1010 - 7200), end()).limits[0].startswith("An advert was dated 2 hours")
    assert not any("dated" in x for x in report(start(), advert(sent=1000), end()).limits)


def test_limits_of_the_recording_are_told():
    lines = [{"t": 1100, "gap": "start"}, {"t": 1160, "gap": "end"}]
    said = " ".join(report(start(), *lines, end(not_passed_on=4, bad_signatures=2, unreadable=1)).limits)
    for part in ("1 minute", "4 packets", "2 adverts", "1 packet"):
        assert part in said
    assert "not known" in " ".join(report(start(), end(not_passed_on=None)).limits)


def test_a_recording_that_was_cut_off_is_still_read():
    whole = "\n".join(json.dumps(x) for x in (start(), advert(1090)))
    for text in (whole, whole + '\n{"t": 11'):
        r = read(text)
        assert r.nodes[0].name == "N0CALL" and r.others is None
        assert "cut off" in " ".join(r.limits)


@pytest.mark.parametrize("text", ["", "hello", "{}", "[]", json.dumps(start(format=2)), json.dumps(start()) + "\nnonsense\n" + json.dumps(end()),
                                  json.dumps(start()) + '\n{"t": 5}\n', json.dumps(start()) + '\n{"kind": "Advert"}\n', json.dumps(start(mine="x"))])
def test_anything_else_is_refused(text):
    with pytest.raises(BadRecording):
        read(text)
