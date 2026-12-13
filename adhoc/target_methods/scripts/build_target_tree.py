"""What moves next week's target (2nd/4th-best midpoint): the full tree, for review.

13 runs, no two times equal, target = midpoint of the 2nd and 4th best and never
equal to a run. One new run comes in, one of the 13 leaves. 2 target positions x
15 places to land x 13 runs leaving = 390 scenarios, merged into 30 branches.
The existing method (the median, the 7th best) gets its own tree on the same 390: 8 branches.
Writes output/target_tree.html; check() simulates every scenario first.

    python3 scripts/build_target_tree.py
"""
import random
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "output" / "target_tree.html"
NAMES = ["best", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th"]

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
# The existing method on the same 13 runs, same shape as TREE: the target is the median, your 7th
# best, so a change is one whole gap, and the two target positions above make no difference.
EXISTING = [
    ("Faster than your 6th", range(0, 6), [("AB", "Target is your 7th best", True, "A", 1270)], [
        (tuple(range(1, 7)), "S", [], "One faster run replaces another. Your 7th best is the same run as before."),
        (tuple(range(7, 14)), "H", [("7th", "6th")], "The new run pushes old 6th down to 7th, and it is faster."),
    ]),
    ("Between 6th and 7th", [6], [("AB", "Target is your 7th best", True, "A", 1321)], [
        (tuple(range(1, 7)), "S", [], "The new run becomes 6th. Your 7th best is the same run as before."),
        (tuple(range(7, 14)), "H", [("7th", "new")], "The new run becomes 7th, and it is faster than your old 7th."),
    ]),
    ("Between 7th and 8th", [7], [("AB", "Target is your 7th best", False, "A", 1329)], [
        (tuple(range(1, 8)), "E", [("new", "7th")], "The new run becomes 7th, and it is slower than your old 7th."),
        (tuple(range(8, 14)), "S", [], "The new run is slower than your 7th best, and so was the one leaving."),
    ]),
    ("Slower than your 8th", range(8, 14), [("AB", "Target is your 7th best", False, "A", 1345)], [
        (tuple(range(1, 8)), "E", [("8th", "7th")], "Old 8th moves up to 7th, and it is slower."),
        (tuple(range(8, 14)), "S", [], "The new run is slower than your 7th best, and so was the one leaving."),
    ]),
]
for *_, _groups in TREE + EXISTING:
    _groups.sort(key=lambda g: -len(g[0]))  # biggest share first; equal shares stay in rank order
# Rows of the side-by-side breakdown: fine enough that each method has one set of formulas per row.
LANDINGS = [(label, ps) for label, ps, *_ in TREE[:5]] + [
    ("Between 5th and 6th", [5]), ("Between 6th and 7th", [6]), ("Between 7th and 8th", [7]), ("Slower than your 8th", range(8, 14))]
WORD = {"H": "Harder", "S": "Same", "E": "Easier"}


def target(t):
    s = sorted(t)
    return (s[1] + s[3]) / 2


def median(t):
    return sorted(t)[6]


def named(t, x):
    return dict(zip(NAMES, t), new=x)


def change(dirn, gaps, v, div=2):
    """div: 2 for the new method's midpoint, 1 for the existing median."""
    return {"H": -1, "S": 0, "E": 1}[dirn] * sum(v[a] - v[b] for a, b in gaps) / div


def example(pos):
    return [EX["1st"], EX["2nd"], THIRD[pos], EX["4th"], *EX["rest"]]


def existing(p, k):
    """The existing method's branch, as (landing, variant, leaving group) like the new method's."""
    (hit,) = [(i, 0, g) for i, (_, ps, _, gs) in enumerate(EXISTING) if p in ps for g, grp in enumerate(gs) if k in grp[0]]
    return hit


def mmss(s):
    half = ".5" if s % 1 else ""
    return f"{int(s) // 60}:{int(s) % 60:02d}{half}"


def secs(s):
    return f"{s:g} s"


def check(rounds=400):
    """Simulate every scenario; each must fall in exactly one branch, with that branch's change."""
    rng, seen = random.Random(1), defaultdict(set)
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
                    i, j, g = existing(p, k)
                    _, dirn, gaps, _ = EXISTING[i][3][g]
                    real = median(t[:k - 1] + t[k:] + [x]) - median(t)
                    assert abs(real - change(dirn, gaps, named(t, x), 1)) < 1e-6, (p, k, real)
                    assert dirn == ("H" if real < 0 else "E" if real > 0 else "S") and (x < median(t)) == EXISTING[i][2][j][2]
    assert len(seen) == 390 and all(len(v) == 1 for v in seen.values())
    # The worked example must sit where its branch says, for every run leaving in the group.
    for tree, aim, div in ((TREE, target, 2), (EXISTING, median, 1)):
        for label, ps, vs, gs in tree:
            for where, _, beat, pos, x in vs:
                t = example(pos)
                assert pos in where and sum(r < x for r in t) in ps and (x < aim(t)) == beat, (label, x)
                assert (target(t) < t[2]) == (pos == "A")
                for ranks, dirn, gaps, _ in gs:
                    for k in ranks:
                        assert aim(t[:k - 1] + t[k:] + [x]) - aim(t) == change(dirn, gaps, named(t, x), div)
    return {key: next(iter(v)) for key, v in seen.items()}


def count(n, parent):
    """Scenarios, and their share of the branch before (or of the whole bar)."""
    return f"{n} scenario{'s' if n > 1 else ''} · {round(100 * n / parent, 1):g}%"


def rank(k):
    return NAMES[k - 1] if k <= len(NAMES) else f"{k}th"


def place(p):
    """Where a new run lands when p of the old runs are faster."""
    return "faster than your best" if p == 0 else "slower than 13th" if p == 13 else f"between {rank(p)} and {rank(p + 1)}"


def leaves_label(r):
    a, b = rank(r[0]), rank(r[-1])
    txt = a if len(r) == 1 else f"{a} or {b}" if len(r) == 2 else f"any of {a} to {b}"
    return txt[0].upper() + txt[1:] + " leaves"


def formula(gaps, v, div=2):
    """The change, written out: names or times, whichever v holds."""
    s = " + ".join(f"({v[a]} − {v[b]})" for a, b in gaps)
    return s[1:-1] if div == 1 else (f"[{s}]" if len(gaps) > 1 else s) + " ÷ 2"  # the median's one gap needs no brackets


def bars(seen):
    """Existing and new method side by side on the 390 scenarios: one row for all of them, then
    rows by where the new run lands, and by whether it beat each method's own target."""
    words = dict({k: k for k in NAMES}, new="new run")
    scen = []  # per scenario: landing, then per method (landing label, leaving, direction, formula, beat, target position)
    for (_, p, _, k), (i, j, g) in seen.items():
        ranks, dirn, gaps, _ = TREE[i][3][g]
        a, b, c = existing(p, k)
        r0, d0, g0, _ = EXISTING[a][3][c]
        now = next((words[a] for a in (g0[0] if g0 else ()) if a != "7th"), "")  # the run that takes over as the median
        scen.append((p, {
            "new": (TREE[i][0], leaves_label(ranks), dirn, "By " + formula(gaps, words) if gaps else "No change", TREE[i][2][j][2], (i, j)),
            "old": (EXISTING[a][0], leaves_label(r0), d0, f"{now[0].upper() + now[1:]} is now the target" if g0 else "No change", EXISTING[a][2][b][2], None)}))
    # On 13 runs the existing target is itself a run, so these two never happen; the page says so.
    assert not any((m["old"][4], m["old"][2]) in ((True, "E"), (False, "H")) for _, m in scen)

    def bar(ss, note):
        tot, al = Counter(x[2] for x in ss), len(ss)
        spans = "".join(f'<span class="{o}" style="width:{100 * tot[o] / al}%"></span>' for o in "HSE" if tot[o])
        nums = " · ".join(f'<span class="{o}">{round(100 * tot[o] / al, 1):g}% {WORD[o].lower()}</span>' for o in "HSE")
        return f'<div class="stack" aria-hidden="true">{spans}</div><div class="snum">{nums}</div><small>{note}</small>'

    def formulas(ss, where):
        """One block per formula. where: name the landing places too (rows that cover several)."""
        forms = defaultdict(list)
        for x in ss:
            forms[x[2], x[3]].append(x)
        out = []
        for (dirn, form), xs in sorted(forms.items(), key=lambda kv: ("HSE".index(kv[0][0]), -len(kv[1]))):
            whens = dict.fromkeys((x[0], x[1]) for x in xs)
            txt = "<br>".join(f"{a}: {b[0].lower() + b[1:]}" if where else b for a, b in whens)
            parts = Counter(x[5] for x in xs)
            sub = "".join(f'<div class="part {"beat" if TREE[i][2][j][2] else "miss"}"><div><b>{"Beat" if TREE[i][2][j][2] else "Missed"} the target</b>'
                          f'<span>{TREE[i][2][j][1]}</span></div><div class="num">{count(c, len(ss))}</div></div>'
                          for (i, j), c in sorted(parts.items())) if len(parts) > 1 and not where else ""
            out.append(f'<div class="form"><b class="pill {dirn}">{WORD[dirn]}</b><div><b>{form}</b><span>{txt}</span></div>'
                       f'<div class="num">{count(len(xs), len(ss))}</div></div>{sub}')
        return "".join(out)

    def row(label, small, keep, where=False, cls="", opens=True):
        sides = {m: [x[m] for p, x in scen if keep(p, x[m])] for m in ("old", "new")}
        cells, bodies = "", ""
        for m, name in (("old", "Existing method"), ("new", "New method")):
            ss = sides[m]
            won = sum(x[4] for x in ss)
            note = (f"{len(ss)} scenarios" if where else "" if not opens else "All beat the target" if won == len(ss) else
                    "All missed the target" if not won else f"{won} beat the target, {len(ss) - won} missed")
            cells += f'<div class="side"><span class="who">{name}</span>{bar(ss, note)}</div>'
            bodies += f'<div class="side"><span class="who">{name}</span>{formulas(ss, where)}</div>'
        head = f'<div class="lab"><b>{label}</b><small>{small}</small></div>{cells}'
        return (f'<details class="srow {cls}"><summary>{head}</summary><div class="pair">{bodies}</div></details>' if opens else
                f'<div class="srow flat">{head}</div>')

    rows = [row("All scenarios", "390 scenarios", lambda p, x: True, opens=False)]
    for a, (label, ps) in enumerate(LANDINGS):
        rows.append(row(label, f"{sum(p in ps for p, _ in scen)} scenarios", lambda p, x: p in ps, cls="" if a else "div"))
    rows.append(row("Beat the target", "each method's own target", lambda p, x: x[4], True, "div"))
    rows.append(row("Missed the target", "each method's own target", lambda p, x: not x[4], True))
    return ('<div class="srow flat heads"><div></div><div><b>Existing method</b><small>Median, your 7th best of 13</small></div>'
            '<div><b>New method</b><small>Midpoint of your 2nd and 4th best</small></div></div>' + "".join(rows))


def leaf(group, variant, n, parent, aim, div):
    ranks, dirn, gaps, why = group
    _, _, beat, pos, x = variant
    t = example(pos)
    v, T, d = named(t, x), aim(t), change(dirn, gaps, named(t, x), div)
    odd = {(True, "E"): "Beat it, yet easier", (False, "H"): "Missed it, yet harder"}.get((beat, dirn))
    if gaps:
        sums = (f'<p class="f">{WORD[dirn]} by {formula(gaps, dict(v, new="new run", **{k: k for k in NAMES}), div)}</p>'
                f'<p class="x">Example: new run {mmss(x)}. {formula(gaps, {k: mmss(s) for k, s in v.items()}, div)} = {secs(abs(d))}, so {mmss(T)} becomes <b>{mmss(T + d)}</b></p>')
    else:
        sums = f'<p class="f">No change</p><p class="x">Example: new run {mmss(x)}. Target stays <b>{mmss(T)}</b></p>'
    tag = f'<span class="odd">{odd}</span>' if odd else ""
    return (f'<li><div class="n leave"><b>{leaves_label(ranks)}</b><span class="c">{count(n, parent)}</span></div><ul><li>'
            f'<div class="n res {dirn}"><p><b class="pill">{WORD[dirn]}</b>{tag}</p><p>{why}</p>{sums}</div></li></ul></li>')


def branches(tree, n, aim, div):
    """One method's tree as HTML, and its scenarios by (beat the target, direction)."""
    tot = Counter()
    rows = []
    for i, (label, ps, vs, gs) in enumerate(tree):
        vhtml = []
        cnt = sum(c for (a, _, _), c in n.items() if a == i)
        assert [v[2] for v in vs] == sorted((v[2] for v in vs), reverse=True)  # beat first
        for j, v in enumerate(vs):
            vn = sum(n[i, j, g] for g in range(len(gs)))
            for g, grp in enumerate(gs):
                tot[v[2], grp[1]] += n[i, j, g]
            kids = "".join(leaf(grp, v, n[i, j, g], vn, aim, div) for g, grp in enumerate(gs))
            verdict = "Beat the target" if v[2] else "Missed the target"
            vhtml.append(f'<li><div class="n tgt {"beat" if v[2] else "miss"}"><b>{verdict}</b><span>{v[1]}</span>'
                         f'<span class="c">{count(vn, cnt)}</span></div><ul>{kids}</ul></li>')
        more = f"<span>{len(ps)} places, from {place(ps[0])} to {place(ps[-1])}. All work the same way.</span>" if len(ps) > 1 else ""
        rows.append(f'<li><div class="n land"><b>{label}</b>{more}<span class="c">{count(cnt, 390)}</span></div><ul>{"".join(vhtml)}</ul></li>')
    assert sum(tot.values()) == 390
    return "".join(rows), tot


def build(seen):
    old, _ = branches(EXISTING, Counter(existing(p, k) for _, p, _, k in seen), median, 1)
    new, tot = branches(TREE, Counter(seen.values()), target, 2)
    body = "".join(
        f'<tr><th scope="row">{name}</th>' + "".join(f"<td>{tot[b, o]}</td>" for o in "HSE") + f"<td>{sum(tot[b, o] for o in 'HSE')}</td></tr>"
        for b, name in ((True, "Beat the target"), (False, "Missed the target")))
    body += '<tr class="sum"><th scope="row">All</th>' + "".join(f"<td>{tot[True, o] + tot[False, o]}</td>" for o in "HSE") + "<td>390</td></tr>"
    return (PAGE.replace("__OLD_ROWS__", old).replace("__ROWS__", new).replace("__TOT__", body).replace("__LINES__", lines()).replace("__BARS__", bars(seen))
            .replace("__ODD_E__", str(tot[True, "E"])).replace("__ODD_H__", str(tot[False, "H"])))


def lines():
    """The example on number lines: the runs near the existing target, then near the new one in each position."""
    out = []
    for pos, text, first, aim in (("A", "Existing method: target is your 7th best", 4, median),
                                  ("A", "New method: target between 2nd and 3rd", 0, target),
                                  ("B", "New method: target between 3rd and 4th", 0, target)):
        t = example(pos)
        near = [(rank(first + i + 1), s) for i, s in enumerate(t[first:first + 5])]
        px = lambda s: 315 + (s - (near[0][1] + near[-1][1]) / 2) * 10
        dots = "".join(f'<circle cx="{px(s)}" cy="48" r="6"/><text x="{px(s)}" y="76">{nm}</text><text class="m" x="{px(s)}" y="94">{mmss(s)}</text>'
                       for nm, s in near)
        T = px(aim(t))
        out.append(f'<figure><figcaption>{text}</figcaption><div class="scroll"><svg viewBox="0 0 630 100" role="img" aria-label="{text}: '
                   f'{", ".join(f"{nm} {mmss(s)}" for nm, s in near)}, target {mmss(aim(t))}">'
                   f'<line x1="20" x2="610" y1="48" y2="48"/>{dots}<path d="M{T} 28V{"48" if aim is median else "66"}"/><text class="t" x="{T}" y="20">target {mmss(aim(t))}</text></svg></div></figure>')
    return "".join(out)


PAGE = """<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>What moves next week's target: the trees</title>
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
.srows{border-bottom:1px solid var(--line)}.srow{border-top:1px solid var(--line)}.srow.div{border-top:3px solid var(--line)}
.srow summary,.flat{display:grid;grid-template-columns:1.2em 11.5em minmax(0,1fr) minmax(0,1fr);gap:4px 28px;align-items:center;padding:10px 0}.flat::before{content:""}
.srow summary{cursor:pointer;list-style:none}.srow summary::-webkit-details-marker{display:none}.srow summary::before{content:"+";font:600 22px/1 Barlow,sans-serif;text-align:center}.srow[open] summary::before{content:"−"}
.srow summary:hover{background:var(--soft)}.srow summary:focus-visible{outline:3px solid var(--E);outline-offset:2px}.srow .lab{margin-left:-14px}
.srow small{display:block;color:var(--muted);font-size:14px}.heads{border-top:0;align-items:end}.heads b{font-size:18px}
.stack{display:flex;height:18px;border-radius:3px;overflow:hidden;margin-bottom:3px}.stack .H{background:var(--H)}.stack .S{background:var(--S)}.stack .E{background:var(--E)}
.snum{font-size:15px;font-weight:600}.snum .H{color:var(--H)}.snum .S{color:var(--S)}.snum .E{color:var(--E)}
.pair{display:grid;grid-template-columns:1.2em 11.5em minmax(0,1fr) minmax(0,1fr);gap:28px;padding:0 0 18px}.pair::before{content:"";grid-column:span 2}.who{display:none}
.form{display:grid;grid-template-columns:4.6em minmax(0,1fr) auto;gap:2px 10px;align-items:start;padding:8px 0;border-top:1px solid var(--line);font-size:15px}.form .pill{justify-self:start}
.form span,.part span{display:block;color:var(--muted);font-size:14px}.form .num,.part .num{font-size:14px;white-space:nowrap;text-align:right}
.part{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;margin-left:calc(4.6em + 4px);padding:2px 0 8px 10px;border-left:3px solid var(--ink);font-size:14px}.part.miss{border-left:3px dashed var(--muted)}.part b{font-weight:600}
.pill.H{--o:var(--H)}.pill.S{--o:var(--S)}.pill.E{--o:var(--E)}
@media(max-width:900px){.srow summary,.flat{grid-template-columns:1.2em minmax(0,1fr);gap:8px 14px}.srow summary>div,.flat>div{grid-column:2}.srow .lab{margin:0}.heads{display:none}
 .pair{grid-template-columns:minmax(0,1fr)}.pair::before{display:none}.who{display:block;font-weight:600;font-size:14px;margin-bottom:3px}.form{padding:8px 0}}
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
<p>You have 13 runs, no two the same time. Under the new method your target is the midpoint of your 2nd and 4th best. Under the existing one it is the median, your 7th best. One new run comes in and one of the 13 leaves. Each method has its own tree below, and both cover the same <b>390 scenarios</b>: 2 target positions × 15 places the new run can land × 13 runs that could leave.</p>
<p><b>Harder</b> means the target time gets faster. <b>Easier</b> means it gets slower.</p>
<p>Under the new method:</p>
<ul>
<li>The target changes only when a different run becomes your 2nd or 4th best.</li>
<li>Whether the target sits before or after your 3rd best never alters the change. It only decides whether the new run beat the target.</li>
<li>In __ODD_E__ scenarios you beat the target and it still gets easier, because one of your two best runs left. In __ODD_H__ you miss it and it still gets harder, because your 4th best or a slower run left.</li>
</ul>
<table><thead><tr><th scope="col">New method, scenarios</th><th scope="col">Harder</th><th scope="col">Same</th><th scope="col">Easier</th><th scope="col">All</th></tr></thead><tbody>__TOT__</tbody></table>
<p>These are counts of scenarios, not how often each one happens.</p>
<h2>Harder, same or easier, by where the new run lands</h2>
<p>Each bar splits the scenarios into harder, same and easier, for both methods on the same 13 runs. <b>Tap a row to see the possible formulas side by side.</b> Places in a formula, such as "2nd", are your times before the new run.</p>
<p>On 13 runs, beating the existing target never makes it easier and missing it never makes it harder. Under the new method both can happen: see the last two rows.</p>
<p>In practice the existing method uses every run in the last 91 days, often not 13, so its real figures differ.</p>
<div class="srows">__BARS__</div>
<h2>The example times</h2>
<p>Made-up times for 13 runs. Each line shows the five runs around a target. Only the 3rd best differs between the two new-method lines. Where a branch covers both target positions, its example uses the first of those two.</p>
<div class="lines">__LINES__</div>
<h2>How to read the trees</h2>
<p>Read left to right, or top to bottom on a narrow screen: where the new run lands, whether that beat the target, which run leaves, then what happens to the target. Places such as "2nd" always mean your ranking before the new run, unless the text says a run becomes or moves to that place. Each percentage is the branch's share of the branch before it.</p>
<h2>The tree, existing method</h2>
<p>Your target is one run, your 7th best, so it changes only when a different run becomes 7th. The change is the whole gap between the two runs, not half of it.</p>
<p>Where the new method's target sits makes no difference here. The scenarios are still counted on the same 390, so the shares match the bars above and the other tree.</p>
<ul class="tree"><li><div class="n root"><b>New run lands…</b><span class="c">390 scenarios</span></div><ul>__OLD_ROWS__</ul></li></ul>
<h2>The tree, new method</h2>
<p>Your target is the midpoint of two runs, your 2nd and 4th best, so each gap counts for half.</p>
<ul class="tree"><li><div class="n root"><b>New run lands…</b><span class="c">390 scenarios</span></div><ul>__ROWS__</ul></li></ul>
</main></body></html>
"""

if __name__ == "__main__":
    seen = check()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(build(seen), encoding="utf-8")
    print(f"{len(seen)} scenarios in {len(set(seen.values()))} branches, all checked -> {OUT}")
