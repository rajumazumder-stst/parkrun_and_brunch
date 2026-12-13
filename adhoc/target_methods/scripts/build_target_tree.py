"""What moves the next target, existing method against new: the page.

Starts from whether the run beat the target, then harder / same / easier, then the
group and when it occurs, for 1 to 13 runs; then every real run in those groups.
All the arithmetic is target_changes.py's. Writes output/target_tree.html.

    python adhoc/target_methods/scripts/build_target_tree.py
"""
from html import escape

import pandas as pd

import build_report as b
import target_changes as tc

OUT = b.TOPIC / "output" / "target_tree.html"
METHODS = {"M0": "Existing method", "M5": "New method"}
WORD = {"H": "Harder", "S": "Same", "E": "Easier"}
RESULT = {True: "Beat the target", False: "Missed the target"}
TIER = {"both": "Tier 1, biggest", "fast": "Tier 2, middle", "slow": "Tier 3, smallest"}
TIER_FROM = 6   # runs before: below this, tiers 2 and 3 are about the same size or swap over
FACETS = [(n, m, n + (" 🛒" if m == "buggy" else "")) for n, m in b.FACETS]
REASONS = {"two or more left": "Two or more runs left in the same week", "equal times": "Equal times",
           "no target before": "No earlier run to base a target on", "two in a day": "Two parkruns in a day"}


# --------------------------------------------------------------------------- words
def mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}{'.5' if s % 1 else ''}"


def b_n(k):
    return f"{k:,}"


def whole(k, of):
    """k as a whole % of `of`; a real run never shows as 0%."""
    return "&lt;1%" if 0 < k / of < .005 else f"{round(100 * k / of)}%"


def pct(share):
    return f"{round(100 * float(share), 1):g}%"


def tier(key):
    """Which of the two times behind the new target changed: both, fast, slow or ""."""
    fast, slow = key[2] != "same", key[3] != "same"
    return "both" if fast and slow else "fast" if fast else "slow" if slow else ""


def group_label(method, key, n=13):
    """The group in words. n: runs before, as the new method has no 4th best below 4."""
    if method == "M0":
        _, direction, places = key
        if direction == "S":
            return "No change"
        if not places:
            return "New run becomes the target"
        return f"{'One place' if abs(places) == 1 else 'Half a place'} {'up' if places < 0 else 'down'}"
    which = tier(key)
    if not which:
        return "Neither changes"
    word = key[2] if which != "slow" else key[3]
    return f"Both {word}" if which == "both" else f"Only {('2nd' if which == 'fast' else '4th') if n > 3 else 'the front run' if which == 'fast' else 'the back run'} {word}"


def order(method, key):
    """Beat first, then harder / same / easier, then biggest move first."""
    size = ["both", "fast", "slow", ""].index(tier(key)) if method == "M5" else -abs(key[2])
    return (not key[0], "HSE".index(key[1]), size)


def leaves(out, n):
    """Ranks leaving, in words. out is one unbroken run of ranks."""
    if not out:
        return ""
    assert list(out) == list(range(out[0], out[-1] + 1)), out
    first, last = b.ordinal(out[0]), b.ordinal(out[-1])
    if len(out) == 1:
        return f"{first} leaves"
    if len(out) == n:
        return "any run leaves"
    if out[-1] == n:
        return f"{first} or slower leaves"
    return f"{first} or {last} leaves" if len(out) == 2 else f"{last} or faster leaves"


def when(method, n, key, occurs):
    """Where the new run lands and who leaves, for one group: one phrase per line."""
    split = {p for g, by in occurs.items() if g[0] for p in by} & {p for g, by in occurs.items() if not g[0] for p in by}
    middle = tc.slots(method, n)[0] if method == "M0" and n % 2 else None
    name = lambda k: "the target" if k == middle else b.ordinal(k)  # noqa: E731
    zones = []
    for p, out in sorted(occurs[key].items()):
        if zones and zones[-1][2] == out and zones[-1][1] == p - 1:
            zones[-1][1] = p
        else:
            zones.append([p, p, out])
    lines = []
    for lo, hi, out in zones:
        low = "the target" if lo in split and not key[0] else name(lo) if lo else None
        high = "the target" if hi in split and key[0] else name(hi + 1) if hi < n else None
        land = f"Between {low} and {high}" if low and high else f"Faster than {high}" if high else f"Slower than {low}"
        lines.append(land + (f"; {leaves(out, n)}" if out else ""))
    return lines


def example(method, n, leaving, key):
    """One worked example from the made-up times, in whole seconds."""
    old = tc.T13[:n]
    target = sum(old[k - 1] for k in tc.slots(method, n)) / 2
    edge, found = [old[0] - 20, *old, old[-1] + 20], []
    for p in range(n + 1):
        cuts = [edge[p], target, edge[p + 1]] if edge[p] < target < edge[p + 1] else [edge[p], edge[p + 1]]
        for lo, hi in zip(cuts, cuts[1:]):
            x = int((lo + hi) // 2)
            assert lo < x < hi
            for out in [(k,) for k in range(1, n + 1)] if leaving else [()]:
                e = tc.effect(method, old, x, out)
                if tc.group(method, e) == key:
                    found.append((x, out, e))
    x, out, e = found[len(found) // 2]
    after = sorted([(t, f"old {b.ordinal(i)}") for i, t in enumerate(old, 1) if i not in out] + [(x, "the new run")])
    (i, j), (i2, j2) = tc.slots(method, n), tc.slots(method, len(after))
    intro = f"New run {mmss(x)}" + (f", {b.ordinal(out[0])} ({mmss(old[out[0] - 1])}) leaves" if out else "") + ". "
    if method == "M0":
        a, c = after[i2 - 1][1], after[j2 - 1][1]
        work = "" if e.direction == "S" else f"The target becomes {a if a == c else f'halfway between {a} and {c}'}. "
    else:
        was, now = [(b.ordinal(k), old[k - 1]) for k in (i, j)], [(b.ordinal(k), after[k - 1][0]) for k in (i2, j2)]
        if (i, j) == (i2, j2):
            work = ", ".join(f"{nm} {mmss(t)} to {mmss(t2)}" if t != t2 else f"{nm} stays {mmss(t)}" for (nm, t), (_, t2) in zip(was, now))
        else:
            one = lambda rs: f"{rs[0][0]} {mmss(rs[0][1])}" if rs[0] == rs[1] else " and ".join(f"{nm} {mmss(t)}" for nm, t in rs)  # noqa: E731
            work = f"Uses {one(now)}, was {one(was)}"
        work = work[0].upper() + work[1:] + ". "
    move = (f"Target stays <b>{mmss(target)}</b>." if e.direction == "S" else
            f"Target {mmss(target)} to <b>{mmss(target + e.seconds)}</b>, {abs(e.seconds):g} s {WORD[e.direction].lower()}.")
    return intro + work + move


# --------------------------------------------------------------------------- what can happen
def totals(sh, beat=None):
    return {d: float(sum(v for k, v in sh.items() if k[1] == d and beat in (None, k[0]))) for d in "HSE"}


def bar(tot):
    al = sum(tot.values())
    spans = "".join(f'<span class="{d}" style="width:{100 * tot[d] / al}%"></span>' for d in "HSE" if tot[d])
    nums = " · ".join(f'<span class="{d}">{round(100 * tot[d] / al):g}% {WORD[d].lower()}</span>' for d in "HSE")
    return f'<div class="stack" aria-hidden="true">{spans}</div><div class="snum">{nums}</div>'


def tree(method, n, leaving, beat):
    sh, occurs = tc.shares(method, n, leaving), tc.occurs(method, n, leaving)
    keys = sorted((k for k in sh if k[0] == beat), key=lambda k: order(method, k))
    rows = []
    for d in "HSE":
        ks = [k for k in keys if k[1] == d]
        if not ks:
            continue
        kids = ""
        for k in ks:
            size = f'<span class="tier">{TIER[tier(k)]}</span>' if method == "M5" and tier(k) and n >= TIER_FROM else ""
            kids += (f'<li><div class="n res {d}"><p class="g"><b>{group_label(method, k, n)}</b>{size}<span class="c">{pct(sh[k])} of all</span></p>'
                     f'<ul class="when">{"".join(f"<li>{w}</li>" for w in when(method, n, k, occurs))}</ul>'
                     f'<p class="x">Example: {example(method, n, leaving, k)}</p></div></li>')
        against = '<span class="odd">against the result</span>' if (beat, d) in ((True, "E"), (False, "H")) else ""
        rows.append(f'<li><div class="n dir"><b class="pill {d}">{WORD[d]}</b>{against}<span class="c">{pct(sum(sh[k] for k in ks))} of all</span></div><ul>{kids}</ul></li>')
    share = sum(sh[k] for k in keys)
    return f'<p class="who">{METHODS[method]}</p>{bar(totals(sh, beat))}<ul class="tree"><li><div class="n root {"beat" if beat else "miss"}"><b>{RESULT[beat]}</b><span class="c">{pct(share)} of all</span></div><ul>{"".join(rows)}</ul></li></ul>'


def uses(n):
    """What each target is made of, with n runs."""
    i, j = tc.slots("M0", n)
    old = f"your {b.ordinal(i)} best of {n}" if i == j and n > 1 else "that one run" if n == 1 else f"halfway between your {b.ordinal(i)} and {b.ordinal(j)} best of {n}"
    i, j = tc.slots("M5", n)
    return old.replace("best best", "best"), "that one run" if n == 1 else f"halfway between your {b.ordinal(i)} and {b.ordinal(j)} best".replace("best and 2nd best", "best and 2nd best")


def states():
    out = []
    for n in range(1, 14):
        for leaving in (1, 0):
            old, new = uses(n)
            capped = n == 13 and not leaving
            small = ('<p>The new target has no 4th best to use yet. <b>Front run</b> and <b>back run</b> are the faster and the slower of the two runs it sits between'
                     + (", here the same run." if n == 1 else ".") + "</p>") if n < 4 else ""
            blocks = ""
            for beat in (True, False):
                right = ('<p class="who">New method</p><p>This cannot happen. The new method never uses more than 13 runs, so one always leaves.</p>'
                         if capped else tree("M5", n, leaving, beat))
                blocks += f'<h3>{"If you beat the target" if beat else "If you miss the target"}</h3><div class="two"><div>{tree("M0", n, leaving, beat)}</div><div>{right}</div></div>'
            out.append(f'<div class="state" data-k="{n}-{leaving}"{"" if (n, leaving) == (13, 1) else " hidden"}>'
                       f'<p>Existing target: {old}. New target: {new}.</p>{small}{blocks}</div>')
    return "".join(out)


def counts_table():
    cell = lambda t: " / ".join(f'<span class="{d}">{round(100 * t[d]):g}</span>' for d in "HSE")  # noqa: E731
    rows = ""
    for n in range(13, 0, -1):
        one = {m: tc.shares(m, n, 1) for m in METHODS}
        none = {m: tc.shares(m, n, 0) for m in METHODS if not (m == "M5" and n == 13)}
        beat = sum(v for k, v in one["M5"].items() if k[0])
        rows += (f'<tr><th scope="row">{n}</th>' + "".join(f"<td>{cell(totals(one[m]))}</td>" for m in METHODS)
                 + "".join(f"<td>{cell(totals(none[m])) if m in none else '–'}</td>" for m in METHODS) + f"<td>{round(100 * float(beat))}%</td></tr>")
    return rows


# --------------------------------------------------------------------------- what did happen
def real_table(h, method):
    """Every run of every runner-mode, in a group or an exception. Returns rows of HTML."""
    h = h[h["method"] == method]
    cols = [h[(h["athlete_name"] == n) & (h["mode"] == m)] for n, m, _ in FACETS] + [h]
    seen = [0] * len(cols)

    def row(label, pick, pill="", seconds=True, cls=""):
        cells = ""
        for i, c in enumerate(cols):
            k = int(pick(c).sum())
            seen[i] += k
            cells += f"<td>{b_n(k)} <small>{whole(k, len(c))}</small></td>" if k else '<td class="nil">–</td>'
        d = (h["target_after"] - h["target_before"])[pick(h)].abs()
        return f'<tr class="{cls}"><th scope="row">{pill}{label}</th>{cells}<td>{f"{round(d.median(), 1):g} s" if seconds and len(d) else ""}</td></tr>'

    keys, rows = sorted(tc.catalogue(method), key=lambda k: order(method, k)), []
    for beat in (True, False):
        rows.append(f'<tr class="sec"><th scope="rowgroup" colspan="{len(cols) + 2}">{RESULT[beat]}</th></tr>')
        for k in (k for k in keys if k[0] == beat):
            rows.append(row(group_label(method, k), lambda c, k=k: (c["status"] == "in") & (c["group"] == k).astype(bool), f'<b class="pill {k[1]}">{WORD[k[1]]}</b> '))
    for status, title in (("fits", "Exceptions that fit a group"), ("none", "Runs that fit no group")):
        here = [r for r in REASONS if ((h["status"] == status) & (h["reason"] == r)).any()]
        if here:
            rows.append(f'<tr class="sec"><th scope="rowgroup" colspan="{len(cols) + 2}">{title}</th></tr>')
            rows += [row(REASONS[r], lambda c, r=r: (c["status"] == status) & (c["reason"] == r), seconds=False) for r in here]
    assert seen == [len(c) for c in cols], (method, seen)      # every run counted once
    rows.append('<tr class="sum"><th scope="row">All runs</th>' + "".join(f"<td>{b_n(len(c))}</td>" for c in cols) + "<td></td></tr>")
    return "".join(rows)


def who(r):
    return r.athlete_name + (" 🛒" if r.mode == "buggy" else "")


def targets_cell(r):
    if not r.n_before:
        return f"none, then {mmss(r.target_after)}"
    return f"{mmss(r.target_before)} to {mmss(r.target_after)}"


def ungrouped(h):
    out = ""
    for method, name in METHODS.items():
        none = h[(h["method"] == method) & (h["status"] == "none")]
        out += f"<h3>{name}: {len(none)} runs</h3>"
        for reason in (r for r in REASONS if (none["reason"] == r).any()):
            rows = none[none["reason"] == reason].sort_values("run_date")
            out += (f'<div class="scroll" tabindex="0" role="region" aria-label="{name}: {REASONS[reason].lower()}"><table class="why"><caption>{REASONS[reason]}, {len(rows)}</caption><thead><tr><th scope="col">Run</th><th scope="col">Time</th><th scope="col">Target</th><th scope="col">Why it fits no group</th></tr></thead><tbody>'
                    + "".join(f'<tr><th scope="row">{who(r)}, {b._day(r.run_date)}<small>{escape(r.short_name)}</small></th><td>{mmss(r.time_seconds)}</td><td>{targets_cell(r)}</td><td>{escape(r.why)}</td></tr>' for r in rows.itertuples())
                    + "</tbody></table></div>")
    return out


def cross(h):
    """The same runs under both methods: which way each target moved."""
    ok = h[(h["n_before"] > 0) & (h["reason"] != "two in a day")].copy()
    ok["d"] = ["H" if a < t else "E" if a > t else "S" for t, a in zip(ok["target_before"], ok["target_after"])]
    wide = ok.pivot(index=["athlete_name", "mode", "run_date", "short_name"], columns="method", values="d").dropna().reset_index()
    out = ""
    for i, (name, mode, label) in enumerate([(None, None, "Everyone"), *FACETS]):
        w = wide if name is None else wide[(wide["athlete_name"] == name) & (wide["mode"] == mode)]
        tab = pd.crosstab(w["M0"], w["M5"]).reindex(index=list("HSE"), columns=list("HSE"), fill_value=0)
        assert tab.to_numpy().sum() == len(w)
        rows = "".join(f'<tr><th scope="row">Existing: {WORD[a].lower()}</th>' + "".join(
            f'<td class="{"agree" if a == c else ""}">{b_n(tab.loc[a, c])} <small>{whole(tab.loc[a, c], len(w))}</small></td>' for c in "HSE") + f"<td>{b_n(tab.loc[a].sum())}</td></tr>" for a in "HSE")
        same = sum(tab.loc[d, d] for d in "HSE")
        out += (f'<div class="xt" data-k="{i}"{" hidden" if i else ""}><div class="scroll" tabindex="0" role="region" aria-label="Both methods, {label}"><table><thead><tr><th scope="col">{label}, {b_n(len(w))} runs</th>'
                + "".join(f'<th scope="col">New: {WORD[d].lower()}</th>' for d in "HSE") + f'<th scope="col">All</th></tr></thead><tbody>{rows}</tbody></table></div>'
                f"<p>Both targets moved the same way, or both stayed, in {round(100 * same / len(w))}% of these runs.</p></div>")
    return out, "".join(f'<option value="{i}">{label}</option>' for i, label in enumerate(["Everyone", *(f[2] for f in FACETS)]))


def all_runs(h):
    """Every run, with what each method made of it. Returns (rows, options per method)."""
    keys = {m: sorted(tc.catalogue(m), key=lambda k: order(m, k)) for m in METHODS}
    options = {m: "".join(f'<option value="g{i}">{"Beat" if k[0] else "Missed"}, {WORD[k[1]].lower()}: {group_label(m, k).lower()}</option>' for i, k in enumerate(keys[m]))
               + '<option value="fits">Exceptions that fit a group</option><option value="none">Fits no group</option>' for m in METHODS}
    key = ["athlete_name", "mode", "run_date", "short_name"]
    both = h[h["method"] == "M0"].merge(h[h["method"] == "M5"], on=key, suffixes=("_M0", "_M5"), validate="1:1").sort_values("run_date", ascending=False, kind="stable")
    rows = ""
    for r in both.itertuples():
        cells, tags = "", ""
        for m in METHODS:
            f = {c: getattr(r, f"{c}_{m}") for c in ("n_before", "target_before", "target_after", "group", "status", "reason", "equals_target")}
            part = pd.Series(f)
            if f["status"] == "none":
                text, g = f"No group: {REASONS[f['reason']].lower()}", ""
            else:
                g, d = keys[m].index(f["group"]), f["group"][1]
                text = f'{"Beat" if f["group"][0] else "Missed"} <b class="pill {d}">{WORD[d]}</b> {group_label(m, f["group"], f["n_before"])}'
                text += f"<small>Exception: {REASONS[f['reason']].lower()}</small>" if f["reason"] else ""
                text += "<small>Level with the target, counted as missed</small>" if f["equals_target"] else ""
            move = f["target_after"] - f["target_before"]
            cells += f"<td>{targets_cell(part)}<small>{f'{abs(move):g} s ' + ('harder' if move < 0 else 'easier') if f['n_before'] and move else 'same' if f['n_before'] else ''}</small></td><td>{text}</td>"
            tags += f' data-{m.lower()}="{f"g{g}" if f["status"] == "in" else f["status"]}"'
        rows += f'<tr data-w="{who(r)}"{tags}><th scope="row">{b._day(r.run_date)}</th><td>{who(r)}</td><td>{escape(r.short_name)}</td><td>{mmss(r.time_seconds_M0)}</td>{cells}</tr>'
    return rows, options


# --------------------------------------------------------------------------- page
def check():
    for m in METHODS:
        for n in range(1, 14):
            for leaving in (0, 1):
                sh, occurs = tc.shares(m, n, leaving), tc.occurs(m, n, leaving)
                assert sum(sh.values()) == 1
                names = [(k[0], k[1], group_label(m, k, n)) for k in sh]
                assert len(set(names)) == len(names), (m, n, leaving)
                assert all(when(m, n, k, occurs) for k in sh)
    occ = tc.occurs("M5", 13, 1)
    assert when("M5", 13, (True, "H", "same", "faster"), occ) == ["Between 2nd and the target; 4th or slower leaves"]
    assert when("M5", 13, (False, "S", "same", "same"), occ) == ["Between the target and 4th; 3rd leaves", "Slower than 4th; 5th or slower leaves"]
    assert when("M0", 13, (True, "H", -1), tc.occurs("M0", 13, 1)) == ["Faster than the target; 7th or slower leaves"]
    assert example("M5", 13, 1, (True, "H", "same", "faster")).endswith("2nd stays 21:20, 4th 21:40 to 21:34. Target 21:30 to <b>21:27</b>, 3 s harder.")


def build(h):
    sh = {m: tc.shares(m, 13, 1) for m in METHODS}
    glance = "".join(f'<tr><th scope="row">{label}</th>' + "".join(
        f"<td>{bar(totals(sh[m], beat))}<small>{'' if beat is None else pct(sum(v for k, v in sh[m].items() if k[0] == beat)) + ' of scenarios'}</small></td>" for m in METHODS) + "</tr>"
        for label, beat in (("Any result", None), ("Beat the target", True), ("Missed the target", False)))
    head = "".join(f'<th scope="col">{f[2]}</th>' for f in FACETS) + '<th scope="col">All</th><th scope="col">Typical change</th>'
    xt, xt_opts = cross(h)
    rows, options = all_runs(h)
    parts = {"GLANCE": glance, "STATES": states(), "NS": "".join(f"<option{' selected' if n == 13 else ''}>{n}</option>" for n in range(13, 0, -1)), "COUNTS": counts_table(),
             "REAL": "".join(f'<h3>{name}</h3><div class="scroll" tabindex="0" role="region" aria-label="{name}, real runs by group"><table class="real"><thead><tr><th scope="col">Next target</th>{head}</tr></thead><tbody>{real_table(h, m)}</tbody></table></div>' for m, name in METHODS.items()),
             "UNGROUPED": ungrouped(h), "XTOPTS": xt_opts, "XT": xt, "WHO": "".join(f"<option>{f[2]}</option>" for f in FACETS),
             "OPT0": options["M0"], "OPT5": options["M5"], "RUNS": rows, "N": b_n(len(h) // 2), "TO": b._day(h["run_date"].max()),
             "IN0": b_n(((h["method"] == "M0") & (h["status"] == "in")).sum()), "IN5": b_n(((h["method"] == "M5") & (h["status"] == "in")).sum())}
    page = PAGE
    for k, v in parts.items():
        page = page.replace(f"__{k}__", v)
    return page


PAGE = """<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>What moves the next target</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Barlow:wght@400;600&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#121314);--ink:light-dark(#17191b,#eceae6);--muted:light-dark(#5d6166,#a3a6aa);
 --line:light-dark(#b9b7b2,#4a4d52);--soft:light-dark(#f4f3f0,#1e2022);--H:light-dark(#b4234b,#f0668a);--S:light-dark(#5f6469,#9a9ea3);--E:light-dark(#1f6fb2,#5fa8e6);--g:20px}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 Barlow,system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1400px;margin:0 auto;padding:32px max(2vw,16px) 64px}
h1,h2,h3{font-family:"Barlow Condensed",sans-serif;line-height:1.05;margin:0 0 .4em}h1{font-size:clamp(34px,5vw,48px)}h2{font-size:30px;margin-top:1.6em}h3{font-size:24px;margin-top:1.2em}
p,main>ul{max-width:74ch}main>ul{padding-left:1.2em}small{display:block;color:var(--muted);font-size:14px}td small,.real small{display:inline}
.scroll{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;margin:8px 0 16px}th,td{padding:7px 18px 7px 0;text-align:right;border-bottom:1px solid var(--line);vertical-align:top}th{font-weight:600}
th:first-child{text-align:left}caption{text-align:left;font-weight:600;padding:6px 0}.sum>*{border-bottom:0;font-weight:600}.sec th{padding-top:18px;font-size:18px}.nil{color:var(--muted)}
.real td,.counts td{white-space:nowrap}.real tr:not(.sec) th:first-child{font-weight:400;min-width:15em}.agree{font-weight:600}
.H{color:var(--H)}.S{color:var(--S)}.E{color:var(--E)}
.glance{width:100%;table-layout:fixed}.glance th,.glance td{text-align:left}.glance th:first-child{width:10em}
.stack{display:flex;height:18px;border-radius:3px;overflow:hidden;margin-bottom:3px}.stack .H{background:var(--H)}.stack .S{background:var(--S)}.stack .E{background:var(--E)}
.snum{font-size:15px;font-weight:600}
.pill{display:inline-block;color:var(--bg);border-radius:10px;padding:1px 10px;font-size:14px;font-weight:600}.pill.H{background:var(--H)}.pill.S{background:var(--S)}.pill.E{background:var(--E)}
.bar{display:flex;flex-wrap:wrap;gap:10px 24px;align-items:center;margin:12px 0}.bar fieldset{border:0;padding:0;margin:0;display:flex;gap:16px}label{font-weight:600}
select{font:inherit;color:inherit;background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:8px 10px;max-width:100%}input{width:18px;height:18px;vertical-align:-3px;accent-color:var(--E)}
select:focus-visible,input:focus-visible,.scroll:focus-visible{outline:3px solid var(--E);outline-offset:2px}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 40px}.who{font-weight:600;font-size:18px;margin:0 0 6px}
/* The tree: every li is a node with its children beneath, indented; the li draws the connectors. */
.tree,.tree ul{list-style:none;margin:0;padding:0}.tree{margin-top:12px}.tree ul:not(.when){padding-left:10px}
.tree li{position:relative}.tree ul:not(.when)>li{padding:5px 0 5px var(--g)}
.tree ul:not(.when)>li::before{content:"";position:absolute;left:0;top:24px;width:var(--g);border-top:2px solid var(--line)}
.tree ul:not(.when)>li::after{content:"";position:absolute;left:0;top:0;bottom:0;border-left:2px solid var(--line)}.tree ul:not(.when)>li:last-child::after{bottom:auto;height:24px}
.n{background:var(--soft);border-radius:6px;padding:8px 10px;font-size:15px;line-height:1.35;display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline}.c{margin-left:auto;color:var(--muted);font-size:14px;font-weight:600;white-space:nowrap}
.root.beat{outline:2px solid var(--ink)}.root.miss{outline:2px dashed var(--muted)}.odd{font-size:14px;font-weight:600}
.res{display:block;background:none;border:2px solid var(--S);color:var(--ink)}.res.H{border-color:var(--H)}.res.E{border-color:var(--E)}.res p{margin:0 0 3px}
.g{display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline}.g b{font-size:16px}.tier{font-size:14px;color:var(--muted)}.tree .when{list-style:disc;padding-left:1.2em;margin:0 0 4px}.x{color:var(--muted);font-size:14px}.x b{color:var(--ink)}
.why td,.why th{text-align:left}.why td:last-child{min-width:340px;max-width:70ch}.why th[scope=row]{min-width:190px;font-weight:600}.why td:nth-child(3){white-space:nowrap}
.runs{max-height:75vh;overflow:auto;border-top:1px solid var(--line)}.runs table{margin:0}.runs thead th{position:sticky;top:0;background:var(--bg);z-index:1}.runs td,.runs th{text-align:left;white-space:nowrap}.runs td small{display:block}.runs td:nth-child(6),.runs td:nth-child(8){white-space:normal;min-width:235px}.runs td:nth-child(3){white-space:normal}
@media(max-width:900px){.two{grid-template-columns:minmax(0,1fr);gap:20px}}
@media(max-width:700px){.glance,.glance tbody,.glance tr,.glance th,.glance td{display:block;width:100%!important;border:0;padding:2px 0}.glance thead{display:none}.glance td:nth-child(2)::before{content:"Existing method"}.glance td:nth-child(3)::before{content:"New method"}.glance th{padding-top:14px;font-size:18px}}
</style></head><body><main>
<h1>What moves the next target</h1>
<p>One run changes the target you face next. This page starts from whether that run beat the target, then shows whether the next target gets harder, stays the same or gets easier, under the existing method and the new one.</p>
<ul>
<li><b>Harder</b> means a faster target time. <b>Easier</b> means a slower one.</li>
<li><b>Next target</b> is the target for that runner's next run in the same mode, supposing it takes place in a week's time.</li>
<li><b>Mode</b> is regular or with a buggy (🛒). Each has its own target, based only on runs in that mode.</li>
<li><b>Existing method:</b> the median of your runs in the last 91 days. <b>New method:</b> halfway between the 2nd and 4th best of your latest 13 runs in the last 182 days.</li>
<li>A run level with the target counts as a miss.</li>
</ul>
<h2>At a glance: 13 runs, one joins and one leaves</h2>
<table class="glance"><thead><tr><th></th><th scope="col">Existing method</th><th scope="col">New method</th></tr></thead><tbody>__GLANCE__</tbody></table>
<p>If your form is steady, harder and easier are equally likely under both methods. The new target is beaten less often, but a beat makes it harder 87% of the time.</p>
<h2>What can happen</h2>
<p>Choose how many runs the target is based on, and whether an old run leaves when the new one joins. Places such as "2nd" are your ranking before the new run. In the examples, "2nd 21:20 to 21:10" is your 2nd best time before and after it.</p>
<div class="bar"><label>Runs before <select id="n">__NS__</select></label>
<fieldset aria-label="Does an old run leave?"><label><input type="radio" name="k" value="1" checked> One leaves</label><label><input type="radio" name="k" value="0"> None leaves</label></fieldset></div>
<div id="states">__STATES__</div>
<h3>How the shares are counted</h3>
<p>Each place the new run can land, and each run that can leave, counts equally, with no two times the same. If the target sits between two of your runs, landing between them counts half as a beat and half as a miss. Example times are made up. Tiers rank the new method's changes by average size. In a single week a tier 3 change can be bigger than a tier 2 one, and below 6 runs the two are about level, so they are not shown.</p>
<h2>Fewer than 13 runs</h2>
<p>Each cell is harder / same / easier, in % of scenarios. While your run count is growing and nothing leaves, the new target <b>cannot get easier</b> from 4 runs up. The existing one still goes either way.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Shares by run count"><table class="counts"><thead><tr><th scope="col">Runs before</th><th scope="col">Existing, one leaves</th><th scope="col">New, one leaves</th><th scope="col">Existing, none leaves</th><th scope="col">New, none leaves</th><th scope="col">Chance of beating the new target</th></tr></thead><tbody>__COUNTS__</tbody></table></div>
<h2>What did happen: every real run</h2>
<p>All __N__ runs up to __TO__. Under the existing method __IN0__ are in a group, and under the new method __IN5__. Percentages are of that runner's runs. Typical change is the median. George 🛒 and Duncan 🛒 have few runs, so read their percentages with care. Below 4 runs, 2nd and 4th stand for the faster and the slower of the two runs the new target uses; the list of every run calls them the front run and the back run.</p>
__REAL__
<ul>
<li><b>Two or more runs left in the same week:</b> an earlier week held two or more parkruns, so they expired together. It fits a group if the overall move is one that a single run leaving can cause.</li>
<li><b>Equal times:</b> the target passed to another run with the same time. It fits by position, but the target time did not change.</li>
</ul>
<h2>Why some runs fit no group</h2>
<p>Each of these runs has its own reason. Most had no earlier run to base a target on, because they were a first run in that mode or a return after a long break. In a head-to-head, such a run borrows the target from the runner's other mode, if there is one, adjusted for the buggy. Borrowed targets are not used here.</p>
__UNGROUPED__
<h2>The same run under both methods</h2>
<p>Which way each target moved after the same run. Runs with no target of their own, and days with two parkruns, are left out.</p>
<div class="bar"><label>Runner <select id="x">__XTOPTS__</select></label></div>
__XT__
<h2>Every run</h2>
<div class="bar"><label>Runner <select id="fw"><option value="">Everyone</option>__WHO__</select></label><label>Existing <select id="f0"><option value="">Any group</option>__OPT0__</select></label><label>New <select id="f5"><option value="">Any group</option>__OPT5__</select></label></div>
<p id="count" aria-live="polite"></p>
<div class="runs" tabindex="0" role="region" aria-label="Every run"><table><thead><tr><th scope="col">Date</th><th scope="col">Runner</th><th scope="col">Parkrun</th><th scope="col">Time</th><th scope="col">Existing target</th><th scope="col">Existing group</th><th scope="col">New target</th><th scope="col">New group</th></tr></thead><tbody id="runs">__RUNS__</tbody></table></div>
</main><script>
const $=i=>document.getElementById(i),show=(sel,k)=>document.querySelectorAll(sel).forEach(e=>e.hidden=e.dataset.k!==k);
const pick=()=>show('.state',$('n').value+'-'+document.querySelector('[name=k]:checked').value);
$('n').onchange=pick;document.querySelectorAll('[name=k]').forEach(e=>e.onchange=pick);
$('x').onchange=()=>show('.xt',$('x').value);
const has=(t,v)=>!v||t.split(' ').includes(v);
const filter=()=>{let k=0;const all=$('runs').rows;for(const r of all){r.hidden=!((!$('fw').value||r.dataset.w===$('fw').value)&&has(r.dataset.m0,$('f0').value)&&has(r.dataset.m5,$('f5').value));k+=!r.hidden}
 $('count').textContent=k.toLocaleString('en-GB')+' of '+all.length.toLocaleString('en-GB')+' runs'};
['fw','f0','f5'].forEach(i=>$(i).onchange=filter);pick();$('x').onchange();filter();
</script></body></html>
"""

if __name__ == "__main__":
    tc.self_check()
    check()
    runs, series, *_ = b.load(b.resolve_db())
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(build(tc.history(runs, series)), encoding="utf-8")
    print(f"{len(runs)} runs -> {OUT}")
