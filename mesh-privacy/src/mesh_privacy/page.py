"""The report as one HTML page: no scripts, nothing loaded from elsewhere, no keys."""
import time
from html import escape

from mesh_privacy.findings import Node, Report, length

# Like a printed lab result: one plain sans, black on white, ruled lines. How sure a finding is shows in words and in the
# line beside it (solid, dashed, none), so color is never the only sign.
STYLE = """
:root { color-scheme: light dark; --ink: #16201c; --soft: #55615b; --paper: #fff; --rule: #c9d0cc; --sure: #a63a00; --maybe: #1f5f8b; }
@media (prefers-color-scheme: dark) { :root { --ink: #e9eeeb; --soft: #a5b1ab; --paper: #141917; --rule: #3a443f; --sure: #ff9a62; --maybe: #8cc4ea; } }
body { margin: 0 auto; padding: 2.5rem 1.25rem 4rem; max-width: 46rem; background: var(--paper); color: var(--ink); font: 1.0625rem/1.5 "Helvetica Neue", Helvetica, Arial, sans-serif; }
h1 { margin: 0 0 .75rem; font-size: clamp(1.6rem, 5vw, 2.3rem); line-height: 1.18; letter-spacing: -.015em; text-wrap: balance; overflow-wrap: anywhere; }
h2 { margin: 3rem 0 .25rem; padding-top: .6rem; border-top: 3px solid var(--ink); font-size: 1.25rem; overflow-wrap: anywhere; }
h3 { margin: 0; font-size: 1.0625rem; overflow-wrap: anywhere; }
p { margin: .25rem 0; }
.soft { color: var(--soft); }
.finding { display: grid; grid-template-columns: 6.5rem 1fr; gap: 0 1rem; padding: 1rem 0; border-bottom: 1px solid var(--rule); }
.sure { padding-left: .6rem; border-left: 4px solid transparent; font-weight: 700; align-self: start; }
.finding.certain .sure { border-left: 4px solid var(--sure); color: var(--sure); }
.finding.possible .sure { border-left: 4px dashed var(--maybe); color: var(--maybe); }
.finding.unseen .sure { color: var(--soft); font-weight: 400; }
.change::before { content: "What you can do: "; font-weight: 700; }
svg { display: block; width: 100%; height: 2.25rem; margin-top: 1rem; }
.base { stroke: var(--rule); } .gap { fill: var(--rule); }
.tick.certain { stroke: var(--sure); stroke-width: 3; } .tick.possible { stroke: var(--maybe); stroke-width: 3; stroke-dasharray: 4 3; }
.ends { display: flex; justify-content: space-between; font-size: .875rem; color: var(--soft); }
li { margin: .35rem 0; } ul { padding-left: 1.2rem; }
@media (max-width: 30rem) { .finding { grid-template-columns: 1fr; gap: .3rem; } }
@media print { body { padding: 0; } .finding { break-inside: avoid; } }
"""
SURE = {"certain": ("certain", "Certain"), "possible": ("possible", "Possible"), "not seen": ("unseen", "Not seen")}


def page(r: Report) -> str:
    results = _results(r)
    when = time.strftime("%Y-%m-%d, %H:%M", time.localtime(r.start))
    nodes = "".join(_node(node, r) for node in r.nodes)
    others = "How many other packets were heard is not known." if r.others is None else (
        f"Other packets heard: {r.others}. Only these totals were kept, nothing about who sent them.")
    notes = "".join(f"<li>{escape(x)}</li>" for x in [*r.limits, others])
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>What a stranger could learn, {when}</title>
<style>{STYLE}</style>
</head>
<body>
<main>
<h1>{escape(results[0])}</h1>
{"".join(f"<p>{escape(x)}</p>" for x in results[1:])}
<p class="soft">Recorded {when}, for {length(r.seconds)}. The listening node isn't covered: it can't hear itself.</p>
{nodes}
<h2>About this recording</h2>
<ul>{notes}</ul>
<h2>How to read this</h2>
<p><b>Certain</b> means the packet carried your node's full key. For adverts, the signature was checked too.</p>
<p><b>Possible</b> means only a one-byte tag matched, and about 1 node in 256 has the same one. With 50 other nodes around, the chance that at least one shares it is about 18%. One match proves nothing, but a stranger who sees many, at the times you are around, can make a good guess.</p>
<p><b>Not seen</b> means it didn't come up in this recording. It isn't a promise that it stays private.</p>
</main>
</body>
</html>
"""


def _results(r: Report) -> list[str]:
    """One sentence or two for each node."""
    if not r.nodes:
        return ["No node to report on. Add the one you want to check, then record again."]
    told = []
    for n in r.nodes:
        certain, possible = (sum(f.sure == sure for f in n.findings) for sure in ("certain", "possible"))
        if certain:
            guess = f", and guess {possible} more" if possible else ""
            told.append(f"In {length(r.seconds)}, a stranger could learn {certain} thing{'s' * (certain > 1)} about {n.name} for certain{guess}.")
        elif possible:
            told.append(f"In {length(r.seconds)}, a stranger could guess {possible} thing{'s' * (possible > 1)} about {n.name}, and learn nothing for certain.")
        else:
            told.append(f"{n.name} was not heard in {length(r.seconds)}. That doesn't mean it is hidden.")
    return told


def _node(node: Node, r: Report) -> str:
    if not node.findings:
        return ""
    found = "".join(
        f'<section class="finding {SURE[f.sure][0]}"><div class="sure">{SURE[f.sure][1]}</div><div><h3>{escape(f.title)}</h3><p>{escape(f.evidence)}</p>'
        + (f'<p class="change">{escape(f.change)}</p>' if f.change else "") + "</div></section>\n" for f in node.findings)
    return f"<h2>{escape(node.name)}</h2>\n{found}{_strip(node, r) if node.times else ''}"


def _strip(node: Node, r: Report) -> str:
    """When the node sent something, along the length of the recording."""
    def x(t: int) -> float:
        return round(10 + 980 * (t - r.start) / max(r.seconds, 1), 1)
    gaps = "".join(f'<rect class="gap" x="{x(a)}" y="4" width="{max(x(b) - x(a), 2):.1f}" height="28"/>' for a, b in r.gaps)
    ticks = "".join(f'<line class="tick {"certain" if sure else "possible"}" x1="{x(t)}" x2="{x(t)}" y1="4" y2="32"/>' for t, sure in node.times)
    clock = lambda t: time.strftime("%H:%M:%S", time.localtime(t))
    certain = sum(sure for _, sure in node.times)
    label = f"Heard {len(node.times)} time{'s' * (len(node.times) != 1)}, {certain} certain"
    return (f'<svg viewBox="0 0 1000 36" preserveAspectRatio="none" role="img" aria-label="{label}"><line class="base" x1="0" x2="1000" y1="32" y2="32"/>'
            f'{gaps}{ticks}</svg>\n<p class="ends"><span>{clock(r.start)}</span><span>{clock(r.start + r.seconds)}</span></p>'
            f'<p class="soft">When it sent something: solid is certain, dashed is possible'
            f'{", gray is not recorded" if r.gaps else ""}.</p>')
