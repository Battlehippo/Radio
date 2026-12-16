"""The words Matchet uses, each in plain English (next-phase.md 2c item 1): one source for the app's
"Words used here" sections and the README's "The words", so the two can't drift (tests/test_glossary.py).

`pattern` finds the term in text a person sees; a tab that shows it lists it (tests/test_page_words.py).
Worked numbers: SWR 2.0 is |reflection| 1/3, so 20 log10(3) = 9.5 dB return loss; SWR 1.5 is 1/5, 14.0 dB.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Term:
    name: str
    meaning: str
    pattern: re.Pattern


def _term(name: str, meaning: str, pattern: str) -> Term:
    return Term(name, meaning, re.compile(pattern, re.IGNORECASE))


TERMS = [
    _term("SWR", "Standing wave ratio: how well what's connected matches the 50-ohm coax. 1.0 is a perfect match; "
          "the higher it is, the more of the radio's power comes back.", r"\bSWR\b"),
    _term("Return loss", "How far below the outgoing signal the echo is, in dB. Higher is better: SWR 2.0 is 9.5 dB, "
          "SWR 1.5 is 14 dB.", r"\breturn loss\b"),
    _term("Impedance (R + jX)", "What an antenna, cable or part looks like to the radio, in ohms. R, the resistance, "
          "takes power (radiated, or turned into heat); X, the reactance, stores it and hands it back. A perfect "
          "match is 50 ohms with no X.", r"\bimpedance\b|\bR \+ jX\b"),
    _term("Velocity factor", "How fast a signal travels along a cable compared with light in free space: about 0.66 "
          "in solid coax such as RG-58, 0.85 in LMR-400. It makes a cable electrically longer than it measures.",
          r"\bvelocity factor\b"),
    _term("S11", "The part of the NanoVNA's test signal that comes back into PORT 1, and its timing (phase). SWR, "
          "return loss and impedance are all worked out from it.", r"\bS11\b"),
    _term("S21", "The part of the test signal that leaves PORT 1 and arrives at PORT 2: what passes through "
          "something, such as a choke.", r"\bS21\b"),
    _term("Balun", "Balanced to unbalanced: joins coax (unbalanced) to a balanced antenna such as a dipole, "
          "sometimes changing the impedance too.", r"\bbaluns?\b"),
    _term("Unun", "Unbalanced to unbalanced: a transformer that changes the impedance, such as the 49:1 that brings "
          "an end-fed half-wave's few thousand ohms down to about 50.", r"\bununs?\b"),
    _term("Choke", "Also called a current balun: coax wound through ferrite, or coiled, so it blocks current flowing "
          "on the outside of the coax's shield. Without one, the coax can radiate and carry RF back to the radio.",
          r"\bchokes?\b"),
]


def terms_in(text: str) -> list[str]:
    """The names of the terms `text` uses, in TERMS order."""
    return [t.name for t in TERMS if t.pattern.search(text)]


def readme_section() -> str:
    """The README's "The words" section, as it must read."""
    return "## The words\n\n" + "\n".join(f"- **{t.name}:** {t.meaning}" for t in TERMS) + "\n"
