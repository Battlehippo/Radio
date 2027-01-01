"""The link to the listening node: it can ask its fixed questions and nothing else."""
import asyncio
import pathlib
import re

import pytest

import mesh_privacy
from made_up import advert
from mesh_privacy.node import LinkLost, Node
from pretend_node import LISTENER_KEY, PIN, PretendClient, about, heard_frame, myself

# Checked in MeshCore's companion-v1.19.0 source: none of these makes the node send or change anything.
# Check a new one there before adding it here. 66 must never be added: it runs typed commands.
CHECKED = {bytes([22, 3]), bytes([1, 0, 0, 0, 0, 0, 0, 0]) + b"mesh-privacy", bytes([56, 2])}


def connected(test, **how):
    async def run():
        made = []
        node = Node("device", client=lambda *a, **k: made.append(PretendClient(*a, **k)) or made[0], **how)
        info = await node.open()
        await test(node, info, made[0])
    asyncio.run(run())


def test_it_asks_only_checked_questions_and_tells_which_node_listens():
    async def check(node, info, client):
        await node.received()
        assert set(client.sent) == CHECKED
        assert (info.firmware, info.key, info.radio) == ("v1.19.0", LISTENER_KEY, "910.525 MHz, 62.5 kHz, SF7, CR5")
    connected(check)


def test_the_pin_is_not_passed_on():
    async def check(node, info, client):
        assert str(PIN) not in repr(info) + repr(vars(node))
        assert str(list(PIN.to_bytes(4, "little")))[1:-1] not in repr(info)
    connected(check)


@pytest.mark.parametrize("question", ["advert", b"\x07", bytes([66]) + b"reboot", 7, None, ""])
def test_anything_but_a_fixed_question_is_refused_before_it_is_sent(question):
    async def check(node, info, client):
        before = len(client.sent)
        with pytest.raises((KeyError, TypeError)):
            await node.ask(question)
        assert len(client.sent) == before
    connected(check)


def test_only_one_place_in_the_code_writes_to_a_node():
    code = "".join(p.read_text() for p in pathlib.Path(mesh_privacy.__file__).parent.glob("*.py"))
    assert len(re.findall(r"write_gatt|\.write_\w+\(", code)) == 1


def test_packets_are_passed_on_and_other_messages_are_not():
    async def check(node, info, client):
        client.say(b"")
        client.say(b"\x83")
        client.say(heard_frame(b"")[:3])
        client.say(heard_frame(advert()))
        assert await node.packet() == advert()
    connected(check)


def test_packets_already_heard_come_before_the_news_that_the_link_is_lost():
    async def check(node, info, client):
        client.say(heard_frame(advert()))
        client.drop()
        assert await node.packet() == advert()
        for _ in range(2):
            with pytest.raises(LinkLost):
                await node.packet()
    connected(check)


def test_how_many_packets_the_node_says_it_heard():
    async def check(node, info, client):
        client.received = 7
        assert await node.received() == 7
        client.answers = False
        assert await node.received() is None
    connected(check, patience=0.01)


def test_a_device_that_does_not_answer_is_disconnected_again():
    async def run():
        made = []

        def silent(*a, **k):
            made.append(PretendClient(*a, **k))
            made[0].answers = False
            return made[0]
        with pytest.raises(LinkLost, match="did not answer"):
            await Node("device", client=silent, patience=0.01).open()
        assert not made[0].is_connected
    asyncio.run(run())


def test_control_characters_in_the_firmware_name_are_dropped():
    async def check(node, info, client):
        asking = asyncio.ensure_future(node.ask("about"))
        client.answers = False
        await asyncio.sleep(0)
        client.say(about(b"v1\x1b[2J"))
        assert await asking == "v1[2J"
    connected(check)


@pytest.mark.parametrize("question, whole, shortest", [("about", about(), 80), ("myself", myself(), 58), ("counters", bytes([24, 2, 9]) + bytes(7), 10)])
def test_cut_off_answers_are_ignored(question, whole, shortest):
    async def check(node, info, client):
        client.answers = False
        asking = asyncio.ensure_future(node.ask(question))
        for length in range(shortest):
            await asyncio.sleep(0)
            client.say(whole[:length])
            assert not node._answers[question].done(), f"{length} bytes"
        client.say(whole[:shortest])
        await asking
    connected(check)
