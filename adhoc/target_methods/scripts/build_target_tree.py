"""What moves next week's target (2nd/4th-best midpoint): the full tree, for review.

13 runs, no two times equal, target = midpoint of the 2nd and 4th best and never
equal to a run. One new run comes in, one of the 13 leaves. 2 target positions x
15 places to land x 13 runs leaving = 390 scenarios, merged into 30 branches.
Writes output/target_tree.html; check() simulates every scenario first.

    python3 scripts/build_target_tree.py
"""
import random
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "output" / "target_tree.html"
NAMES = ["best", "2nd", "3rd", "4th", "5th"]

# The example. The 3rd best is the only time that differs between the two target positions.
EX = {"1st": 1260, "2nd": 1280, "4th": 1300, "rest": [1310, 1318, 1325, 1333, 1340, 1349, 1358, 1370, 1385]}
THIRD = {"A": 1294, "B": 1286}  # A: target between 2nd and 3rd. B: between 3rd and 4th.

# Runs leaving (ranks) -> direction, [(slower, faster)] gaps whose sum / 2 is the change, why.
SLOW = [
    ((1, 2), "E", [("3rd", "2nd"), ("5th", "4th")], "Old 3rd moves up to 2nd, old 5th moves up to 4th. Both are slower."),
    ((3, 4), "E", [("5th", "4th")], "2nd stays 2nd. Old 5th moves up to 4th, and it is slower."),
    (tuple(range(5, 14)), "S", [], "The new run is outside your top four, and so was the one leaving."),
]
# Landing: label, how many old runs are faster, [(target positions, label, beat?, example, new time)], leaving groups.
TREE = [
    ("Faster than your best", [0], [("AB", "Target in either position", True, "A", 1250)], [
        ((1,), "S", [], "The new run replaces your best. 2nd and 4th are the same runs as before."),
        ((2, 3), "H", [("2nd", "best")], "Old best becomes 2nd. 4th stays 4th."),
        (tuple(range(4, 14)), "H", [("2nd", "best"), ("4th", "3rd")], "Old best becomes 2nd, old 3rd becomes 4th. Both are faster."),
    ]),
    ("Between best and 2nd", [1], [("AB", "Target in either position", True, "A", 1270)], [
        ((1,), "S", [], "The new run becomes your best. 2nd and 4th are the same runs as before."),
        ((2, 3), "H", [("2nd", "new")], "The new run becomes 2nd. 4th stays 4th."),
        (tuple(range(4, 14)), "H", [("2nd", "new"), ("4th", "3rd")], "The new run becomes 2nd, old 3rd becomes 4th. Both are faster."),
    ]),
    ("Between 2nd and 3rd", [2], [
        ("A", "Target between 2nd and 3rd, new run between 2nd and target", True, "A", 1284),
        ("B", "Target between 3rd and 4th", True, "B", 1284),
        ("A", "Target between 2nd and 3rd, new run between target and 3rd", False, "A", 1292)], [
        ((1, 2), "E", [("new", "2nd")], "The new run becomes 2nd, and it is slower than your old 2nd. 4th stays 4th."),
        ((3,), "S", [], "The new run takes 3rd place, which the target does not use."),
        (tuple(range(4, 14)), "H", [("4th", "3rd")], "2nd stays 2nd. Old 3rd becomes 4th, and it is faster."),
    ]),
    ("Between 3rd and 4th", [3], [
        ("B", "Target between 3rd and 4th, new run between 3rd and target", True, "B", 1288),
        ("A", "Target between 2nd and 3rd", False, "A", 1298),
        ("B", "Target between 3rd and 4th, new run between target and 4th", False, "B", 1296)], [
        ((1, 2), "E", [("3rd", "2nd")], "Old 3rd moves up to 2nd, and it is slower. 4th stays 4th."),
        ((3,), "S", [], "The new run takes 3rd place, which the target does not use."),
        (tuple(range(4, 14)), "H", [("4th", "new")], "2nd stays 2nd. The new run becomes 4th, and it is faster than your old 4th."),
    ]),
    ("Between 4th and 5th", [4], [("AB", "Target in either position", False, "A", 1306)], [
        ((1, 2), "E", [("3rd", "2nd"), ("new", "4th")], "Old 3rd moves up to 2nd, the new run becomes 4th. Both are slower."),
        ((3, 4), "E", [("new", "4th")], "2nd stays 2nd. The new run becomes 4th, and it is slower than your old 4th."),
        (tuple(range(5, 14)), "S", [], "The new run is outside your top four, and so was the one leaving."),
    ]),
    ("Slower than your 5th", list(range(5, 14)), [("AB", "Target in either position", False, "A", 1345)], SLOW),
]
for *_, _groups in TREE:
    _groups.sort(key=lambda g: -len(g[0]))  # biggest share first; equal shares stay in rank order
WORD = {"H": "Harder", "S": "Same", "E": "Easier"}


def target(t):
    s = sorted(t)
    return (s[1] + s[3]) / 2


def named(t, x):
    return dict(zip(NAMES, t), new=x)


def change(dirn, gaps, v):
    return {"H": -1, "S": 0, "E": 1}[dirn] * sum(v[a] - v[b] for a, b in gaps) / 2


def example(pos):
    return [EX["1st"], EX["2nd"], THIRD[pos], EX["4th"], *EX["rest"]]


def mmss(s):
    half = ".5" if s % 1 else ""
    return f"{int(s) // 60}:{int(s) % 60:02d}{half}"


def secs(s):
    return f"{s:g} s"


def check(rounds=400):
    """Simulate every scenario; each must fall in exactly one branch, with that branch's change."""
    rng, seen, old = random.Random(1), defaultdict(set), defaultdict(set)
    while rounds or len({k[0] for k in seen}) < 2:
        t = sorted(rng.sample(range(2, 200000, 2), 13))
        T = target(t)
        if T == t[2]:
            continue
        rounds = max(0, rounds - 1)
        pos, edge = ("A" if T < t[2] else "B"), [t[0] - 9999, *t, t[-1] + 9999]
        for p in range(14):
            lo, hi = edge[p], edge[p + 1]
            for a, b in ([(lo, T), (T, hi)] if lo < T < hi else [(lo, hi)]):
                x, beat = rng.uniform(a, b), b <= T
                for k in range(1, 14):
                    hit = [(i, j, g) for i, (_, ps, vs, gs) in enumerate(TREE) if p in ps
                           for j, v in enumerate(vs) if pos in v[0] and v[2] == beat
                           for g, grp in enumerate(gs) if k in grp[0]]
                    assert len(hit) == 1, (pos, p, beat, k, hit)
                    i, j, g = hit[0]
                    _, dirn, gaps, _ = TREE[i][3][g]
                    real = target(t[:k - 1] + t[k:] + [x]) - T
                    assert abs(real - change(dirn, gaps, named(t, x))) < 1e-6, (hit, real)
                    assert dirn == ("H" if real < -1e-9 else "E" if real > 1e-9 else "S")
                    seen[pos, p, beat, k].add(hit[0])
                    mid = sorted(t[:k - 1] + t[k:] + [x])[6] - t[6]  # the existing method: the median, 7th of 13
                    old[pos, p, beat, k].add("H" if mid < 0 else "E" if mid > 0 else "S")
    assert all(len(m) == 390 and all(len(v) == 1 for v in m.values()) for m in (seen, old))  # one outcome each
    # The worked example must sit where its branch says, for every run leaving in the group.
    for label, ps, vs, gs in TREE:
        for where, _, beat, pos, x in vs:
            t = example(pos)
            assert pos in where and sum(r < x for r in t) in ps and (x < target(t)) == beat, (label, x)
            assert (target(t) < t[2]) == (pos == "A")
            for ranks, dirn, gaps, _ in gs:
                for k in ranks:
                    assert target(t[:k - 1] + t[k:] + [x]) - target(t) == change(dirn, gaps, named(t, x))
    return Counter(next(iter(v)) for v in seen.values()), Counter(next(iter(v)) for v in old.values())


def count(n, parent):
    """Scenarios, and their share of the branch before (or of the whole bar)."""
    return f"{n} scenario{'s' if n > 1 else ''} · {round(100 * n / parent, 1):g}%"


def leaves_label(r):
    n = ["Best", "2nd", "3rd", "4th", "5th"]
    if len(r) == 1:
        return f"{n[r[0] - 1]} leaves"
    return f"{n[r[0] - 1]} or {n[r[1] - 1]} leaves" if len(r) == 2 else f"Any of {n[r[0] - 1]} to 13th leaves"


def halved(gaps, v):
    """The change, written out: names or times, whichever v holds."""
    s = " + ".join(f"({v[a]} − {v[b]})" for a, b in gaps)
    return (f"[{s}]" if len(gaps) > 1 else s) + " ÷ 2"


def bar_cells(tot):
    """The stacked bar and its three percentages."""
    al = sum(tot.values())
    bar = "".join(f'<span class="{o}" style="width:{100 * tot[o] / al}%"></span>' for o in "HSE" if tot[o])
    nums = " · ".join(f'<span class="{o}">{round(100 * tot[o] / al, 1):g}% {WORD[o].lower()}</span>' for o in "HSE")
    return f'<div class="stack" aria-hidden="true">{bar}</div><div class="snum">{nums}</div>'


def bars(n, existing):
    """The proposal's stacked bars on this page's 390 scenarios: this method against the
    existing one over all of them, then a row per landing place that opens to its formulas."""
    words = dict({k: k for k in NAMES}, new="new run")
    beat = lambda i, j: TREE[i][2][j][2]

    def formulas(keep, al, split):
        """Table rows, one per formula, for the scenarios kept. With split (a landing place both
        beat and missed), each formula is followed by its scenarios, grouped by the target's position."""
        forms, parts = defaultdict(lambda: [0, {}]), defaultdict(list)
        for (i, j, g), c in n.items():
            if keep(i, j):
                ranks, dirn, gaps, _ = TREE[i][3][g]
                key = dirn, halved(gaps, words) if gaps else ""
                f = forms[key]
                f[0] += c
                parts[key].append((j, c))
                f[1][i] = leaves_label(ranks)
        one = len({i for _, when in forms.values() for i in when}) == 1  # a single landing place: no need to name it again
        out = []
        for (dirn, form), (c, when) in sorted(forms.items(), key=lambda kv: ("HSE".index(kv[0][0]), -kv[1][0])):
            txt = "<br>".join(who if one else f"{TREE[i][0]}: {who[0].lower() + who[1:]}" for i, who in sorted(when.items()))
            out.append(f'<tr><td><b class="pill {dirn}">{WORD[dirn]}</b></td><td class="f">{"By " + form if form else "No change"}</td>'
                       f'<td>{txt}</td><td class="num">{count(c, al)}</td></tr>')
            if split is not None:
                for j, c2 in sorted(parts[dirn, form]):  # TREE lists beat first
                    _, how, won, *_ = TREE[split][2][j]
                    out.append(f'<tr class="part {"beat" if won else "miss"}"><td colspan="2"></td><td><b>{"Beat" if won else "Missed"} the target</b>'
                               f'<span>{how}</span></td><td class="num">{count(c2, al)}</td></tr>')
        return "".join(out)

    def row(label, keep, note="", cls="", split=None):
        tot = Counter()
        for (i, j, g), c in n.items():
            if keep(i, j):
                tot[TREE[i][3][g][1]] += c
        al = sum(tot.values())
        return (f'<details class="srow {cls}"><summary><div><b>{label}</b><small>{al} scenarios{note}</small></div>{bar_cells(tot)}</summary>'
                f'<div class="scroll"><table class="forms"><thead><tr><th scope="col">Target</th><th scope="col">Formula</th>'
                f'<th scope="col">When</th><th scope="col" class="num">Share of the row</th></tr></thead><tbody>{formulas(keep, al, split)}</tbody></table></div></details>')

    new = Counter()
    for (i, _, g), c in n.items():
        new[TREE[i][3][g][1]] += c
    rows = [f'<div class="srow flat"><div><b>{label}</b><small>{how}</small></div>{bar_cells(tot)}</div>' for label, how, tot in (
        ("All scenarios, this method", "midpoint of your 2nd and 4th best", new),
        ("All scenarios, existing method", "median, your 7th best of 13", existing))]
    for a, (label, _, vs, _) in enumerate(TREE):
        b, m = (sum(c for (i, j, _), c in n.items() if i == a and beat(i, j) == w) for w in (True, False))
        note = f": {b} beat the target, {m} missed" if b and m else ", all beat the target" if b else ", all missed the target"
        rows.append(row(label, lambda i, j: i == a, note, "" if a else "div", a if b and m else None))
    rows.append(row("Beat the target", beat, "", "div"))
    rows.append(row("Missed the target", lambda i, j: not beat(i, j)))
    return "".join(rows)


def leaf(group, variant, n, parent):
    ranks, dirn, gaps, why = group
    _, _, beat, pos, x = variant
    t = example(pos)
    v, T, d = named(t, x), target(t), change(dirn, gaps, named(t, x))
    odd = {(True, "E"): "Beat it, yet easier", (False, "H"): "Missed it, yet harder"}.get((beat, dirn))
    if gaps:
        sums = (f'<p class="f">{WORD[dirn]} by {halved(gaps, dict(v, new="new run", **{k: k for k in NAMES}))}</p>'
                f'<p class="x">Example: new run {mmss(x)}. {halved(gaps, {k: mmss(s) for k, s in v.items()})} = {secs(abs(d))}, so {mmss(T)} becomes <b>{mmss(T + d)}</b></p>')
    else:
        sums = f'<p class="f">No change</p><p class="x">Example: new run {mmss(x)}. Target stays <b>{mmss(T)}</b></p>'
    tag = f'<span class="odd">{odd}</span>' if odd else ""
    return (f'<li><div class="n leave"><b>{leaves_label(ranks)}</b><span class="c">{count(n, parent)}</span></div><ul><li>'
            f'<div class="n res {dirn}"><p><b class="pill">{WORD[dirn]}</b>{tag}</p><p>{why}</p>{sums}</div></li></ul></li>')


def build(n, existing):
    tot = Counter()
    rows = []
    for i, (label, ps, vs, gs) in enumerate(TREE):
        vhtml = []
        cnt = sum(c for (a, _, _), c in n.items() if a == i)
        assert [v[2] for v in vs] == sorted((v[2] for v in vs), reverse=True)  # beat first
        for j, v in enumerate(vs):
            vn = sum(n[i, j, g] for g in range(len(gs)))
            for g, grp in enumerate(gs):
                tot[v[2], grp[1]] += n[i, j, g]
            kids = "".join(leaf(grp, v, n[i, j, g], vn) for g, grp in enumerate(gs))
            verdict = "Beat the target" if v[2] else "Missed the target"
            vhtml.append(f'<li><div class="n tgt {"beat" if v[2] else "miss"}"><b>{verdict}</b><span>{v[1]}</span>'
                         f'<span class="c">{count(vn, cnt)}</span></div><ul>{kids}</ul></li>')
        more = "<span>9 places, from between 5th and 6th to slower than 13th. All work the same way.</span>" if len(ps) > 1 else ""
        rows.append(f'<li><div class="n land"><b>{label}</b>{more}<span class="c">{count(cnt, 390)}</span></div><ul>{"".join(vhtml)}</ul></li>')
    assert sum(tot.values()) == 390
    body = "".join(
        f'<tr><th scope="row">{name}</th>' + "".join(f"<td>{tot[b, o]}</td>" for o in "HSE") + f"<td>{sum(tot[b, o] for o in 'HSE')}</td></tr>"
        for b, name in ((True, "Beat the target"), (False, "Missed the target")))
    body += '<tr class="sum"><th scope="row">All</th>' + "".join(f"<td>{tot[True, o] + tot[False, o]}</td>" for o in "HSE") + "<td>390</td></tr>"
    return (PAGE.replace("__ROWS__", "".join(rows)).replace("__TOT__", body).replace("__LINES__", lines()).replace("__BARS__", bars(n, existing))
            .replace("__ODD_E__", str(tot[True, "E"])).replace("__ODD_H__", str(tot[False, "H"])))


def lines():
    """The example's fastest five on a number line, once per target position."""
    px = lambda s: 40 + (s - 1255) * 10
    out = []
    for pos, text in (("A", "Target between 2nd and 3rd"), ("B", "Target between 3rd and 4th")):
        t = example(pos)
        dots = "".join(f'<circle cx="{px(s)}" cy="48" r="6"/><text x="{px(s)}" y="76">{nm}</text><text class="m" x="{px(s)}" y="94">{mmss(s)}</text>'
                       for nm, s in zip(NAMES, t))
        T = px(target(t))
        out.append(f'<figure><figcaption>{text}</figcaption><div class="scroll"><svg viewBox="0 0 630 100" role="img" aria-label="{text}: '
                   f'{", ".join(f"{nm} {mmss(s)}" for nm, s in zip(NAMES, t))}, target {mmss(target(t))}">'
                   f'<line x1="20" x2="610" y1="48" y2="48"/>{dots}<path d="M{T} 28V66"/><text class="t" x="{T}" y="20">target {mmss(target(t))}</text></svg></div></figure>')
    return "".join(out)


PAGE = """<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>What moves next week's target: the tree</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Barlow:wght@400;600&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#121314);--ink:light-dark(#17191b,#eceae6);--muted:light-dark(#5d6166,#a3a6aa);
 --line:light-dark(#b9b7b2,#4a4d52);--soft:light-dark(#f4f3f0,#1e2022);--H:light-dark(#b4234b,#f0668a);--S:light-dark(#5f6469,#9a9ea3);--E:light-dark(#1f6fb2,#5fa8e6);--g:20px}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 Barlow,system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1400px;margin:0 auto;padding:32px max(2vw,16px) 64px}
h1,h2{font-family:"Barlow Condensed",sans-serif;line-height:1.05;margin:0 0 .4em}h1{font-size:clamp(34px,5vw,48px)}h2{font-size:28px;margin-top:1.4em}
main>p,main>ul:not(.tree){max-width:74ch}main>ul:not(.tree){padding-left:1.2em}
table{border-collapse:collapse;margin:16px 0}th,td{padding:6px 16px 6px 0;text-align:right;border-bottom:1px solid var(--line)}th:first-child{text-align:left}.sum>*{font-weight:600;border-bottom:0}
.srows{max-width:1100px;border-bottom:1px solid var(--line)}.srow{border-top:1px solid var(--line)}.srow.div{border-top:3px solid var(--line)}
.srow summary,.flat{display:grid;grid-template-columns:1.2em 17em minmax(0,1fr) 17.5em;gap:4px 14px;align-items:center;min-height:56px;padding:8px 0}.flat::before{content:""}
.srow summary{cursor:pointer;list-style:none}
.srow summary::-webkit-details-marker{display:none}.srow summary::before{content:"+";font:600 22px/1 Barlow,sans-serif;text-align:center}.srow[open] summary::before{content:"−"}
.srow summary:hover{background:var(--soft)}.srow summary:focus-visible{outline:3px solid var(--E);outline-offset:2px}
.srow small{display:block;color:var(--muted);font-size:14px}.stack{display:flex;height:20px;border-radius:3px;overflow:hidden}
.stack .H{background:var(--H)}.stack .S{background:var(--S)}.stack .E{background:var(--E)}.snum{font-size:15px;font-weight:600}.snum .H{color:var(--H)}.snum .S{color:var(--S)}.snum .E{color:var(--E)}
.srow .scroll{padding:0 0 14px calc(1.2em + 14px)}.forms{margin:0;width:100%;table-layout:fixed}.forms thead th:nth-child(1){width:6em}.forms thead th:nth-child(2){width:19em}.forms thead th:nth-child(4){width:11em}.forms th,.forms td{text-align:left;vertical-align:top;font-size:15px;padding:7px 16px 7px 0}.forms .num{text-align:right;white-space:nowrap;padding-right:0}.forms .f{font-weight:600}.forms tr:has(+.part) td,.forms .part:has(+.part) td{border-bottom:0}.forms .part td{font-size:14px;padding-top:2px}.forms .part td:nth-child(2){padding-left:10px;border-left:3px solid var(--ink)}.forms .part.miss td:nth-child(2){border-left:3px dashed var(--muted)}.part b{font-weight:600}.part span{display:block;color:var(--muted)}
.pill.H{--o:var(--H)}.pill.S{--o:var(--S)}.pill.E{--o:var(--E)}
@media(max-width:760px){.srow summary,.flat{grid-template-columns:1.2em minmax(0,1fr)}.srow summary>div,.flat>div{grid-column:2}.srow .scroll{padding-left:0}
 .forms,.forms tbody,.forms tr,.forms td{display:block}.forms thead{display:none}.forms tr{padding:8px 0;border-top:1px solid var(--line)}.forms td,.forms .num{border:0;padding:2px 0;text-align:left}
 .forms .part{border:0;padding:4px 0}.forms .part td:first-child{display:none}.forms .part .num{padding-left:13px}}
.lines{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:16px 32px}figure{margin:0;min-width:0}figcaption{font-weight:600}
.scroll{overflow-x:auto}svg{display:block;width:100%;min-width:460px}svg text{font:600 15px Barlow,sans-serif;fill:var(--ink);text-anchor:middle}svg .m{font-weight:400;fill:var(--muted)}
svg line{stroke:var(--line);stroke-width:2}svg circle{fill:var(--ink)}svg path{stroke:var(--E);stroke-width:3}svg .t{fill:var(--E)}
/* The tree: every li is a node plus its children to the right; connectors are drawn by the li. */
.tree,.tree ul{list-style:none;margin:0;padding:0}
.tree li{display:flex;align-items:center;position:relative;padding:5px 0 5px var(--g)}
.tree ul{flex:1;min-width:0;position:relative;padding-left:var(--g)}
.tree ul::before{content:"";position:absolute;left:0;top:50%;width:var(--g);border-top:2px solid var(--line)}
.tree li::before{content:"";position:absolute;left:0;top:50%;width:var(--g);border-top:2px solid var(--line)}
.tree li::after{content:"";position:absolute;left:0;top:0;bottom:0;border-left:2px solid var(--line)}
.tree li:first-child::after{top:50%}.tree li:last-child::after{bottom:50%}.tree li:only-child::after{display:none}
.tree>li{padding-left:0}.tree>li::before,.tree>li::after{display:none}
.n{flex:none;background:var(--soft);border-radius:6px;padding:8px 10px;font-size:15px;line-height:1.3}
.n>b,.n>span{display:block}.n>span{color:var(--muted);font-size:14px;margin-top:3px}
.n .c{font-weight:600}
.root{width:110px}.land{width:165px}.tgt{width:195px}.leave{width:172px}
.tgt.beat{outline:2px solid var(--ink)}.tgt.miss{outline:2px dashed var(--line)}
.tree ul:has(>li>.res){flex:1}.tree li:has(>.res){padding-top:0;padding-bottom:0}
.res{flex:1;min-width:0;background:none;border:2px solid var(--o)}.res.H{--o:var(--H)}.res.S{--o:var(--S)}.res.E{--o:var(--E)}
.res p{margin:0 0 3px}.res .f{font-weight:600}.res .x{color:var(--muted);font-size:14px}.res .x b{color:var(--ink)}
.pill{display:inline-block;background:var(--o);color:var(--bg);border-radius:10px;padding:1px 10px;font-size:14px}
.odd{display:inline-block;margin-left:8px;font-weight:600;color:var(--o)}
@media(max-width:1080px){ /* too narrow for five columns: children go beneath, indented */
 .tree li{display:block;padding:5px 0 5px var(--g)}.tree ul{padding-left:10px}.tree ul::before{display:none}
 .tree li::before{top:26px}.tree li:first-child::after{top:0}.tree li:last-child::after{bottom:auto;height:26px}
 .tree li li:only-child::after{display:block}.tree>li{padding-left:0}.n{width:auto!important}}
</style></head><body><main>
<h1>What moves next week's target</h1>
<p>You have 13 runs, no two the same time. Your target is the midpoint of your 2nd and 4th best. One new run comes in and one of the 13 leaves. The tree covers all <b>390 scenarios</b>: 2 target positions × 15 places the new run can land × 13 runs that could leave.</p>
<p><b>Harder</b> means the target time gets faster. <b>Easier</b> means it gets slower.</p>
<ul>
<li>The target changes only when a different run becomes your 2nd or 4th best.</li>
<li>Whether the target sits before or after your 3rd best never alters the change. It only decides whether the new run beat the target.</li>
<li>In __ODD_E__ scenarios you beat the target and it still gets easier, because one of your two best runs left. In __ODD_H__ you miss it and it still gets harder, because your 4th best or a slower run left.</li>
</ul>
<table><thead><tr><th scope="col">Scenarios</th><th scope="col">Harder</th><th scope="col">Same</th><th scope="col">Easier</th><th scope="col">All</th></tr></thead><tbody>__TOT__</tbody></table>
<p>These are counts of scenarios, not how often each one happens.</p>
<h2>Harder, same or easier, by where the new run lands</h2>
<p>Each bar splits a row's scenarios into harder, same and easier. <b>Tap a landing place to see the possible formulas.</b> Places in a formula, such as "2nd", are your times before the new run.</p>
<p>The first two rows compare the methods on the same 390 scenarios. In practice the existing method uses every run in the last 91 days, often not 13, so its real figures differ.</p>
<div class="srows">__BARS__</div>
<h2>The example times</h2>
<p>Made-up times, the five fastest of 13. Only the 3rd best differs between the two lines. Where a branch covers both target positions, its example uses the first line.</p>
<div class="lines">__LINES__</div>
<h2>The tree</h2>
<p>Read left to right, or top to bottom on a narrow screen: where the new run lands, whether that beat the target, which run leaves, then what happens to the target. Places such as "2nd" always mean your ranking before the new run, unless the text says a run becomes or moves up to that place. Each percentage is the branch's share of the branch before it.</p>
<ul class="tree"><li><div class="n root"><b>New run lands…</b><span class="c">390 scenarios</span></div><ul>__ROWS__</ul></li></ul>
</main></body></html>
"""

if __name__ == "__main__":
    counts, existing = check()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(build(counts, existing), encoding="utf-8")
    print(f"{sum(counts.values())} scenarios in {len(counts)} branches, all checked -> {OUT}")
