"""Decides what is kept of each packet. Everything about other people stops here: only a count goes on."""
from collections import Counter, OrderedDict

from mesh_privacy.packet import read_packet

REMEMBERED = 1000  # packets remembered to spot relayed copies


class Keeper:
    def __init__(self, mine: list[bytes]):
        self._mine = {key: key.hex() for key in mine}
        self._tags = {key[0]: key.hex() for key in mine}
        self._numbers: dict[int, int] = {}
        self._ids: OrderedDict[bytes, None] = OrderedDict()
        self.others: Counter[str] = Counter()
        self.bad_signatures = self.unreadable = 0

    def take(self, raw: bytes, now: int) -> dict | None:
        """What to save about one packet, or None when it isn't about your nodes."""
        p = read_packet(raw)
        if p is None:
            self.unreadable += 1
            return None
        again = p.id in self._ids
        self._ids[p.id] = None
        if len(self._ids) > REMEMBERED:
            self._ids.popitem(last=False)

        kept = {"t": now, "kind": p.kind, "certain": True}
        if p.advert and p.advert.key in self._mine:
            a = p.advert
            kept |= {"from": self._mine[a.key], "name": a.name, "location": a.location and list(a.location), "sent": a.sent}
        elif p.sender_key in self._mine:
            kept |= {"from": self._mine[p.sender_key], "to": self._name(p.to_tag)}
        elif p.to_tag in self._tags or p.from_tag in self._tags:
            sender = "someone else" if p.sender_key else self._name(p.from_tag)
            kept |= {"certain": False, "from": sender, "to": self._name(p.to_tag)}
        else:
            if p.bad_signature:
                self.bad_signatures += 1
            elif not again:
                self.others[p.kind] += 1
            return None
        return kept | {"relays": p.relays, "again": again}

    def _name(self, tag: int) -> str:
        """Your node's key, or a number for anyone else: their tag is not kept."""
        return self._tags.get(tag) or f"other {self._numbers.setdefault(tag, len(self._numbers) + 1)}"
