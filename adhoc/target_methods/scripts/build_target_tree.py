"""What moves the next target, current method against new: the page.

Starts from whether the run beat the target, then harder / same / easier, then the
group and when it occurs, for a 13-run target; then every real run in those groups.
All the arithmetic is target_changes.py's. Writes output/target_tree.html.

    python adhoc/target_methods/scripts/build_target_tree.py
"""
import re
from html import escape

import pandas as pd

import build_report as b
import target_changes as tc

OUT = b.TOPIC / "output" / "target_tree.html"
METHODS = {"M0": "Current method", "M5": "Proposed method"}
WORD = {"H": "Harder", "S": "Same", "E": "Easier"}
RESULT = {True: "Beat the target", False: "Missed the target"}
SIZE = {"both": "Big", "fast": "Medium", "slow": "Small"}   # by typical size in real runs; below 6 runs medium and small are about level
FACETS = [(n, m, n + (" 🛒" if m == "buggy" else "")) for n, m in b.FACETS]
REASONS = {"two or more left": "Two or more runs left in the same week", "equal times": "Equal times",
           "no target before": "No earlier run to base a target on", "two in a day": "Two parkruns in a day",
           "borrowed": "Target set through the buggy handicap"}


# --------------------------------------------------------------------------- words
mmss = tc.mmss


def b_n(k):
    return f"{k:,}"


def whole(k, of):
    """k as a whole % of `of`; a real run never shows as 0%."""
    return "&lt;1%" if 0 < k / of < .005 else f"{round(100 * k / of)}%"


def pct(share):
    return f"{round(100 * float(share), 1):g}%"


def tier(key):
    """Which of the two times behind the proposed target changed: both, fast, slow or ""."""
    fast, slow = key[2] != "same", key[3] != "same"
    return "both" if fast and slow else "fast" if fast else "slow" if slow else ""


def group_label(method, key):
    """The type of change in words."""
    if method == "M0":
        _, direction, places = key
        if direction == "S":
            return "No change"
        if not places:
            return "New run becomes the target"
        return f"{'One place' if abs(places) == 1 else 'Half a place'} {'up' if places < 0 else 'down'}"
    which = tier(key)
    return f"{SIZE[which]} {'increase' if key[1] == 'H' else 'decrease'}" if which else "No change"


def moved(key, n=13):
    """Proposed method: which of its two times moved, and which way. Below 4 runs they are the front and back run."""
    which = tier(key)
    if not which:
        return ""
    front, back = ("2nd", "4th") if n > 3 else ("front run", "back run")
    text = {"both": f"{front} and {back}", "fast": front, "slow": back}[which] + f" {key[2] if which != 'slow' else key[3]}"
    return text[0].upper() + text[1:]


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



# --------------------------------------------------------------------------- what can happen
def totals(sh, beat=None):
    return {d: float(sum(v for k, v in sh.items() if k[1] == d and beat in (None, k[0]))) for d in "HSE"}


def runs_n(n):
    return f"{b_n(n)} run{'' if n == 1 else 's'}"


def bar(tot):
    al = sum(tot.values())
    spans = "".join(f'<span class="{d}" style="width:{100 * tot[d] / al}%"></span>' for d in "HSE" if tot[d])
    nums = " · ".join(f'<span class="{d}">{round(100 * tot[d] / al):g}% {WORD[d].lower()}</span>' for d in "HSE")
    return f'<div class="stack" aria-hidden="true">{spans}</div><div class="tsnum">{nums}</div>'


def tree(method, n, leaving, beat):
    sh, occurs = tc.shares(method, n, leaving), tc.occurs(method, n, leaving)
    keys = sorted((k for k in sh if k[0] == beat), key=lambda k: order(method, k))
    share, of = sum(sh[k] for k in keys), "of beats" if beat else "of misses"
    rows = []
    for d in "HSE":
        ks = [k for k in keys if k[1] == d]
        if not ks:
            continue
        kids = ""
        for k in ks:
            size = f'<span class="tier">{moved(k, n)}</span>' if method == "M5" else ""
            kids += (f'<li><div class="n res {d}"><p class="g"><b>{group_label(method, k)}</b>{size}<span class="c">{pct(sh[k] / share)} {of}</span></p>'
                     f'<ul class="when">{"".join(f"<li>{w}</li>" for w in when(method, n, k, occurs))}</ul></div></li>')
        against = '<span class="odd">against the result</span>' if (beat, d) in ((True, "E"), (False, "H")) else ""
        rows.append(f'<li><div class="n dir"><b class="pill {d}">{WORD[d]}</b>{against}<span class="c">{pct(sum(sh[k] for k in ks) / share)} {of}</span></div><ul>{kids}</ul></li>')
    return f'<p class="who">{METHODS[method]}</p>{bar(totals(sh, beat))}<ul class="tree"><li><div class="n root {"beat" if beat else "miss"}"><b>{RESULT[beat]}</b><span class="c">{pct(share)} of all</span></div><ul>{"".join(rows)}</ul></li></ul>'


def states():
    """The 13-run trees, one run joining and one leaving: the usual case under the proposed method."""
    return ("<p>Current target: your 7th best of 13. Proposed target: halfway between your 2nd and 4th best.</p>"
            + "".join(f'<h3>{"If you beat the target" if beat else "If you miss the target"}</h3>'
                      f'<div class="two"><div>{tree("M0", 13, 1, beat)}</div><div>{tree("M5", 13, 1, beat)}</div></div>' for beat in (True, False)))


# --------------------------------------------------------------------------- what did happen
def real_table(h, method):
    """Every run of every runner-mode, in a group or an exception. Returns rows of HTML."""
    h = h[h["method"] == method]
    cols = [h[(h["athlete_name"] == n) & (h["mode"] == m)] for n, m, _ in FACETS] + [h]
    seen = [0] * len(cols)

    def row(label, pick, pill="", cls=""):
        cells = ""
        for i, c in enumerate(cols):
            k = int(pick(c).sum())
            seen[i] += k
            cells += f"<td>{b_n(k)} <small>{whole(k, len(c))}</small></td>" if k else '<td class="nil">–</td>'
        return f'<tr class="{cls}"><th scope="row">{pill}{label}</th>{cells}</tr>'

    keys, rows = sorted(tc.catalogue(method), key=lambda k: order(method, k)), []
    for beat in (True, False):
        rows.append(f'<tr class="sec"><th scope="rowgroup" colspan="{len(cols) + 1}">{RESULT[beat]}</th></tr>')
        for k in (k for k in keys if k[0] == beat):
            label = group_label(method, k) + (f" <small>{moved(k)}</small>" if method == "M5" and tier(k) else "")
            rows.append(row(label, lambda c, k=k: (c["status"] == "in") & (c["group"] == k).astype(bool), f'<b class="pill {k[1]}">{WORD[k[1]]}</b> '))
    for status, title in (("fits", "Exceptions that fit a type of change"), ("none", "Runs that fit no type of change")):
        here = [r for r in REASONS if ((h["status"] == status) & (h["reason"] == r)).any()]
        if here:
            rows.append(f'<tr class="sec"><th scope="rowgroup" colspan="{len(cols) + 1}">{title}</th></tr>')
            rows += [row(REASONS[r], lambda c, r=r: (c["status"] == status) & (c["reason"] == r)) for r in here]
    assert seen == [len(c) for c in cols], (method, seen)      # every run counted once
    rows.append('<tr class="sum"><th scope="row">All runs</th>' + "".join(f"<td>{b_n(len(c))}</td>" for c in cols) + "</tr>")
    return "".join(rows)


def who(r):
    return r.athlete_name + (" 🛒" if r.mode == "buggy" else "")


def targets_cell(r):
    if pd.isna(r.target_before):
        return f"none, then {mmss(r.target_after)}"
    if not r.n_before:
        return f"{mmss(r.target_before)} (via the buggy handicap) to {mmss(r.target_after)}"
    return f"{mmss(r.target_before)} to {mmss(r.target_after)}"


def ungrouped(h):
    out = ""
    for method, name in METHODS.items():
        none = h[(h["method"] == method) & (h["status"] == "none")]
        out += f"<h3>{name}: {runs_n(len(none))}</h3>"
        for reason in (r for r in REASONS if (none["reason"] == r).any()):
            rows = none[none["reason"] == reason].sort_values("run_date")
            out += (f'<div class="scroll" tabindex="0" role="region" aria-label="{name}: {REASONS[reason].lower()}"><table class="why"><caption>{REASONS[reason]}, {len(rows)}</caption><thead><tr><th scope="col">Run</th><th scope="col">Time</th><th scope="col">Target</th><th scope="col">Why it fits no type of change</th></tr></thead><tbody>'
                    + "".join(f'<tr><th scope="row">{who(r)}, {b._day(r.run_date)}<small>{escape(r.short_name)}</small></th><td>{mmss(r.time_seconds)}</td><td>{targets_cell(r)}</td><td>{escape(r.why)}</td></tr>' for r in rows.itertuples())
                    + "</tbody></table></div>")
    return out


def flow(tab, label):
    """Sankey: current method's harder / same / easier (left) into the proposed method's (right), band width = runs."""
    W, H, L, R, NW, GAP = 720, 300, 175, 175, 14, 12
    total = int(tab.to_numpy().sum())
    k = (H - 2 * GAP) / total
    def stack(sizes):
        y, out = 0, {}
        for d in "HSE":
            out[d] = y
            y += sizes[d] * k + GAP
        return out
    left, right = stack(tab.sum(axis=1)), stack(tab.sum(axis=0))
    lo, ro = dict(left), dict(right)          # where the next band leaves / arrives
    x0, x1 = L + NW, W - R - NW
    bands, nodes = "", ""
    for a in "HSE":
        for c in "HSE":
            v = int(tab.loc[a, c])
            if not v:
                continue
            t = v * k
            ya, yc, xm = lo[a], ro[c], (x0 + x1) / 2
            lo[a] += t
            ro[c] += t
            tip = f"Current {WORD[a].lower()}, proposed {WORD[c].lower()}: {runs_n(v)}, {whole(v, total)}"
            bands += (f'<path class="band {a}" d="M{x0},{ya:.1f}C{xm},{ya:.1f} {xm},{yc:.1f} {x1},{yc:.1f}'
                      f'V{yc + t:.1f}C{xm},{yc + t:.1f} {xm},{ya + t:.1f} {x0},{ya + t:.1f}Z"><title>{tip}</title></path>')
    for side, ys, sums, x in (("Current", left, tab.sum(axis=1), L), ("Proposed", right, tab.sum(axis=0), W - R - NW)):
        for d in "HSE":
            v, y = int(sums[d]), ys[d]
            if not v:
                continue
            hgt = v * k
            tx, anchor = (x - 8, "end") if side == "Current" else (x + NW + 8, "start")
            nodes += (f'<rect class="node {d}" x="{x}" y="{y:.1f}" width="{NW}" height="{max(hgt, 2):.1f}" rx="3"><title>{side} {WORD[d].lower()}: {runs_n(v)}</title></rect>'
                      f'<text x="{tx}" y="{y + hgt / 2 + 5:.1f}" text-anchor="{anchor}"><tspan class="lab">{side}: {WORD[d].lower()}</tspan> {b_n(v)} · {whole(v, total)}</text>')
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{label}, flow chart"><svg class="flow" viewBox="0 0 {W} {H}" role="img" aria-label="{label}: how each run\'s target moved under the current method (left) and the proposed method (right). The table below gives the same numbers.">'
            f'{bands}{nodes}</svg></div>')


def cross(h):
    """The same runs under both methods: which way each target moved."""
    ok = h[h["target_before"].notna() & (h["reason"] != "two in a day")].copy()
    ok["d"] = ["H" if a < t else "E" if a > t else "S" for t, a in zip(ok["target_before"], ok["target_after"])]
    wide = ok.pivot(index=["athlete_name", "mode", "run_date", "short_name"], columns="method", values="d").dropna().reset_index()
    out = ""
    for i, (name, mode, label) in enumerate([(None, None, "Everyone"), *FACETS]):
        w = wide if name is None else wide[(wide["athlete_name"] == name) & (wide["mode"] == mode)]
        tab = pd.crosstab(w["M0"], w["M5"]).reindex(index=list("HSE"), columns=list("HSE"), fill_value=0)
        assert tab.to_numpy().sum() == len(w)
        rows = "".join(f'<tr><th scope="row">Current: {WORD[a].lower()}</th>' + "".join(
            f'<td class="{"agree" if a == c else ""}">{b_n(tab.loc[a, c])} <small>{whole(tab.loc[a, c], len(w))}</small></td>' for c in "HSE") + f"<td>{b_n(tab.loc[a].sum())}</td></tr>" for a in "HSE")
        rows += '<tr class="sum"><th scope="row">All</th>' + "".join(f"<td>{b_n(tab[c].sum())} <small>{whole(tab[c].sum(), len(w))}</small></td>" for c in "HSE") + f"<td>{b_n(len(w))}</td></tr>"
        same = sum(tab.loc[d, d] for d in "HSE")
        out += (f'<div class="xt" data-k="{i}"{" hidden" if i else ""}>{flow(tab, label)}<div class="scroll" tabindex="0" role="region" aria-label="Both methods, {label}"><table><thead><tr><th scope="col">{label}, {b_n(len(w))} runs</th>'
                + "".join(f'<th scope="col">Proposed: {WORD[d].lower()}</th>' for d in "HSE") + f'<th scope="col">All</th></tr></thead><tbody>{rows}</tbody></table></div>'
                f"<p>Both targets moved the same way, or both stayed, in {round(100 * same / len(w))}% of these runs.</p></div>")
    return out, "".join(f'<option value="{i}">{label}</option>' for i, label in enumerate(["Everyone", *(f[2] for f in FACETS)]))


def all_runs(h):
    """Every run, with what each method made of it. Returns (rows, options per method)."""
    keys = {m: sorted(tc.catalogue(m), key=lambda k: order(m, k)) for m in METHODS}
    options = {m: "".join(f'<option value="g{i}">{"Beat" if k[0] else "Missed"}, {WORD[k[1]].lower()}: {group_label(m, k).lower()}</option>' for i, k in enumerate(keys[m]))
               + '<option value="fits">Exceptions that fit a type of change</option><option value="none">Fits no type of change</option>' for m in METHODS}
    key = ["athlete_name", "mode", "run_date", "short_name"]
    both = h[h["method"] == "M0"].merge(h[h["method"] == "M5"], on=key, suffixes=("_M0", "_M5"), validate="1:1").sort_values("run_date", ascending=False, kind="stable")
    rows = ""
    for r in both.itertuples():
        cells, tags = "", ""
        for m in METHODS:
            f = {c: getattr(r, f"{c}_{m}") for c in ("n_before", "target_before", "target_after", "group", "status", "reason", "equals_target")}
            part = pd.Series(f)
            if f["status"] == "none":
                text, g = f"No type of change: {REASONS[f['reason']].lower()}", ""
            else:
                g, d = keys[m].index(f["group"]), f["group"][1]
                text = f'{"Beat" if f["group"][0] else "Missed"} <b class="pill {d}">{WORD[d]}</b> {group_label(m, f["group"])}'
                text += f"<small>Exception: {REASONS[f['reason']].lower()}</small>" if f["reason"] else ""
                text += "<small>Level with the target, counted as missed</small>" if f["equals_target"] else ""
            move = f["target_after"] - f["target_before"]
            cells += f"<td>{targets_cell(part)}<small>{f'{round(abs(move), 1):g} s ' + ('harder' if move < 0 else 'easier') if pd.notna(f['target_before']) and move else 'same' if pd.notna(f['target_before']) else ''}</small></td><td>{text}</td>"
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
                names = [(k[0], k[1], group_label(m, k)) for k in sh]
                assert len(set(names)) == len(names), (m, n, leaving)
                assert all(when(m, n, k, occurs) for k in sh)
    occ = tc.occurs("M5", 13, 1)
    assert when("M5", 13, (True, "H", "same", "faster"), occ) == ["Between 2nd and the target; 4th or slower leaves"]
    assert when("M5", 13, (False, "S", "same", "same"), occ) == ["Between the target and 4th; 3rd leaves", "Slower than 4th; 5th or slower leaves"]
    assert when("M0", 13, (True, "H", -1), tc.occurs("M0", 13, 1)) == ["Faster than the target; 7th or slower leaves"]
    assert [group_label("M5", k) for k in [(True, "H", "faster", "faster"), (True, "H", "faster", "same"), (False, "E", "same", "slower")]] == \
        ["Big increase", "Medium increase", "Small decrease"]
    assert moved((False, "E", "same", "slower"), 3) == "Back run slower" and moved((True, "H", "faster", "faster")) == "2nd and 4th faster"


def handicaps(handicap, runs):
    """The buggy handicap each method uses, in words: the database's, with the method's overrides."""
    ids = dict(zip(runs["athlete_name"], runs["athlete_id"]))
    hc = {m: b.method_handicap(m, handicap, runs) for m in METHODS}
    return "Buggy handicaps: " + "; ".join(
        f"{name.lower()} George {hc[m][ids['George']]:.0%}, Duncan {hc[m][ids['Duncan']]:.0%}" for m, name in METHODS.items())


def fitting(h, method):
    """Runs that fit a type of change, exceptions that fit one included, in words."""
    s = h.loc[h["method"] == method, "status"]
    fit, exc = int(s.isin(["in", "fits"]).sum()), int((s == "fits").sum())
    return b_n(fit) + (f" ({b_n(exc)} of them exceptions)" if exc else "")


def section(h, hc_text):
    """Everything below the standalone title, filled in. hc_text: handicaps(...)."""
    sh = {m: tc.shares(m, 13, 1) for m in METHODS}
    glance = "".join(f'<tr><th scope="row">{label}</th>' + "".join(
        f"<td>{bar(totals(sh[m], beat))}<small>{'' if beat is None else pct(sum(v for k, v in sh[m].items() if k[0] == beat)) + ' of all'}</small></td>" for m in METHODS) + "</tr>"
        for label, beat in (("Any result", None), ("Beat the target", True), ("Missed the target", False)))
    head = "".join(f'<th scope="col">{f[2]}</th>' for f in FACETS) + '<th scope="col">All</th>'
    xt, xt_opts = cross(h)
    rows, options = all_runs(h)
    parts = {"GLANCE": glance, "STATES": states(), 
             "REAL": "".join(f'<h3>{name}</h3><div class="scroll" tabindex="0" role="region" aria-label="{name}, real runs by type of change"><table class="real"><thead><tr><th scope="col">Next target</th>{head}</tr></thead><tbody>{real_table(h, m)}</tbody></table></div>' for m, name in METHODS.items()),
             "UNGROUPED": ungrouped(h), "XTOPTS": xt_opts, "XT": xt, "WHO": "".join(f"<option>{f[2]}</option>" for f in FACETS),
             "OPT0": options["M0"], "OPT5": options["M5"], "RUNS": rows, "N": b_n(len(h) // 2), "TO": b._day(h["run_date"].max()),
             "HC": hc_text, "IN0": fitting(h, "M0"), "IN5": fitting(h, "M5")}
    body = BODY
    for k, v in parts.items():
        body = body.replace(f"__{k}__", v)
    return body


def build(h, hc_text):
    """The standalone page."""
    return PAGE.replace("__CSS__", CSS).replace("__BODY__", section(h, hc_text)).replace("__JS__", JS)


def embed(h, hc_text):
    """The same content for proposal.html's "What moves next week's target": headings one level down, styles scoped to .tt,
    and the host's own colours for text, lines and surfaces and its heading sizes."""
    body = re.sub(r"<(/?)h([23])\b", lambda m: f"<{m.group(1)}h{int(m.group(2)) + 1}", section(h, hc_text))
    body = body.replace("the buggy handicap section", '<a href="#handicap">the buggy handicap section</a>')
    css = re.sub(r"--(bg|ink|muted|line|soft):light-dark\([^)]*\);", "", CSS, count=5) + (
        '.tt h3{font-family:"Barlow Condensed",Barlow,sans-serif;font-size:22px;margin-top:1.4em;text-wrap:balance}.tt h4{font-size:18px;text-wrap:balance}')
    assert css.count("--line:") == 0
    return f'<style>{css}</style><div class="tt">{body}</div><script>{JS}</script>'


CSS = """.tt{line-height:1.45;--bg:light-dark(#fff,#121314);--ink:light-dark(#17191b,#eceae6);--muted:light-dark(#5d6166,#a3a6aa);
 --line:light-dark(#b9b7b2,#4a4d52);--soft:light-dark(#f4f3f0,#1e2022);--H:light-dark(#b4234b,#f0668a);--S:light-dark(#5f6469,#9a9ea3);--E:light-dark(#1f6fb2,#5fa8e6);--g:20px}
/* Scoped to .tt so the same block can sit inside proposal.html. The tree: every li is a node with its children beneath, indented; the li draws the connectors. */
.tt *{box-sizing:border-box}.tt [hidden]{display:none!important}
.tt h1,.tt h2,.tt h3{font-family:"Barlow Condensed",sans-serif;line-height:1.05;margin:0 0 .4em}.tt h1{font-size:clamp(34px,5vw,48px)}.tt h2{font-size:30px;margin-top:1.6em}.tt h3{font-size:24px;margin-top:1.2em}
.tt p,.tt>ul{max-width:74ch}.tt>ul{padding-left:1.2em}.tt li{max-width:none}.tt small{display:block;color:var(--muted);font-size:14px}.tt td small,.tt .real small{display:inline}
.tt .scroll{overflow-x:auto;max-width:100%}
.tt table{border-collapse:collapse;margin:8px 0 16px}.tt th,.tt td{padding:7px 18px 7px 0;text-align:right;border-bottom:1px solid var(--line);vertical-align:top}.tt th{font-weight:600}
.tt th:first-child{text-align:left}.tt caption{text-align:left;font-weight:600;padding:6px 0}.tt .sum>*{border-bottom:0;font-weight:600}.tt .sec th{padding-top:18px;font-size:18px}.tt .nil{color:var(--muted)}
.tt .real td{white-space:nowrap}.tt .real tr:not(.sec) th:first-child{font-weight:400;min-width:15em}.tt .agree{font-weight:600}
.tt .H{color:var(--H)}.tt .S{color:var(--S)}.tt .E{color:var(--E)}
.tt .glance{width:100%;table-layout:fixed}.tt .glance th,.tt .glance td{text-align:left}.tt .glance th:first-child{width:10em}
.tt .stack{display:flex;height:18px;border-radius:3px;overflow:hidden;margin-bottom:3px}.tt .stack .H{background:var(--H)}.tt .stack .S{background:var(--S)}.tt .stack .E{background:var(--E)}
.tt .tsnum{font-size:15px;font-weight:600}
.tt .pill{display:inline-block;color:var(--bg);border-radius:10px;padding:1px 10px;font-size:14px;font-weight:600}.tt .pill.H{background:var(--H)}.tt .pill.S{background:var(--S)}.tt .pill.E{background:var(--E)}
.tt .ctl{display:flex;flex-wrap:wrap;gap:10px 24px;align-items:center;margin:12px 0}.tt label{font-weight:600}
.tt select{font:inherit;color:inherit;background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:8px 10px;max-width:100%}
.tt select:focus-visible,.tt .scroll:focus-visible,.tt .runs:focus-visible{outline:3px solid var(--E);outline-offset:2px}
.tt .two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 40px}.tt .who{font-weight:600;font-size:18px;margin:0 0 6px}

.tt .tree,.tt .tree ul{list-style:none;margin:0;padding:0}.tt .tree{margin-top:12px}.tt .tree ul:not(.when){padding-left:10px}
.tt .tree li{position:relative}.tt .tree ul:not(.when)>li{padding:5px 0 5px var(--g)}
.tt .tree ul:not(.when)>li::before{content:"";position:absolute;left:0;top:24px;width:var(--g);border-top:2px solid var(--line)}
.tt .tree ul:not(.when)>li::after{content:"";position:absolute;left:0;top:0;bottom:0;border-left:2px solid var(--line)}.tt .tree ul:not(.when)>li:last-child::after{bottom:auto;height:24px}
.tt .n{background:var(--soft);border-radius:6px;padding:8px 10px;font-size:15px;line-height:1.35;display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline}.tt .c{margin-left:auto;color:var(--muted);font-size:14px;font-weight:600;white-space:nowrap}
.tt .root.beat{outline:2px solid var(--ink)}.tt .root.miss{outline:2px dashed var(--muted)}.tt .odd{font-size:14px;font-weight:600}
.tt .res{display:block;background:none;border:2px solid var(--S);color:var(--ink)}.tt .res.H{border-color:var(--H)}.tt .res.E{border-color:var(--E)}.tt .res p{margin:0 0 3px}
.tt .g{display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline}.tt .g b{font-size:16px}.tt .tier{font-size:14px;color:var(--muted)}.tt .tree .when{list-style:disc;padding-left:1.2em;margin:0 0 4px}
.tt .why td,.tt .why th{text-align:left}.tt .why td:last-child{min-width:340px;max-width:70ch}.tt .why th[scope=row]{min-width:190px;font-weight:600}.tt .why td:nth-child(3){white-space:nowrap}
.tt .runs{max-height:75vh;overflow:auto;border-top:1px solid var(--line)}.tt .runs table{margin:0}.tt .runs thead th{position:sticky;top:0;background:var(--bg);z-index:1}.tt .runs td,.tt .runs th{text-align:left;white-space:nowrap}.tt .runs td small{display:block}.tt .runs td:nth-child(6),.tt .runs td:nth-child(8){white-space:normal;min-width:235px}.tt .runs td:nth-child(3){white-space:normal}
.tt .flow{width:100%;max-width:820px;height:auto;display:block;margin:8px 0 4px;font-size:14px}.tt .flow text{fill:var(--ink)}.tt .flow .lab{font-weight:600}
.tt .flow .node.H{fill:var(--H)}.tt .flow .node.S{fill:var(--S)}.tt .flow .node.E{fill:var(--E)}
.tt .flow .band{opacity:.35;stroke:var(--bg);stroke-width:1}.tt .flow .band.H{fill:var(--H)}.tt .flow .band.S{fill:var(--S)}.tt .flow .band.E{fill:var(--E)}.tt .flow .band:hover{opacity:.7}
@media(max-width:600px){.tt .flow{min-width:600px}.tt .runs{max-height:60vh}}
@media(max-width:900px){.tt .two{grid-template-columns:minmax(0,1fr);gap:20px}}
@media(max-width:700px){.tt .glance,.tt .glance tbody,.tt .glance tr,.tt .glance th,.tt .glance td{display:block;width:100%!important;border:0;padding:2px 0}.tt .glance thead{display:none}.tt .glance td:nth-child(2)::before{content:"Current method"}.tt .glance td:nth-child(3)::before{content:"Proposed method"}.tt .glance th{padding-top:14px;font-size:18px}}
.tt table{width:auto}.tt th{color:inherit;font-size:inherit}.tt .glance{width:100%}.tt h4{font-family:"Barlow Condensed",sans-serif;font-size:20px;line-height:1.05;margin:1.2em 0 .4em}"""

BODY = """<ul>
<li><b>Harder</b> means a faster target time. <b>Easier</b> means a slower one.</li>
<li>Regular runs and buggy runs (🛒) each have their own target, based only on runs of that kind.</li>
<li>A run level with the target counts as a miss.</li>
</ul>
<h2>How each method sets the target</h2>
<p><b>Current method.</b> The target is the median of your runs in the last 91 days: the middle time, or halfway between the two middle times when the count is even. It moves when a new run joins on either side of it, or when a run passes 91 days and leaves.</p>
<p><b>Proposed method.</b> The target is halfway between the 2nd and 4th best of your latest 13 runs in the last 182 days. It moves only when your 2nd or 4th best time changes. Three things can do that, alone or together:</p>
<ul>
<li><b>The new run</b> is faster than your 4th best, so it takes a place in your top four.</li>
<li><b>A run drops out of the latest 13.</b> The new run makes it the 14th latest, so it leaves. If it was in your top four, the 2nd or 4th best changes.</li>
<li><b>A run passes 182 days</b> and leaves. Again, it changes the target only if it was in your top four.</li>
</ul>
<p>A new run and a leaving run can cancel out, leaving the target where it was.</p>
<p><b>Next target</b> is the target for your next run of the same kind, regular or buggy, supposing it takes place a week later. It counts your runs up to and including this one, less any that will have passed 91 days (current) or 182 days (proposed) by then, and for the proposed method only the latest 13.</p>
<h2>At a glance: 13 runs, one joins and one leaves</h2>
<table class="glance"><thead><tr><th></th><th scope="col">Current method</th><th scope="col">Proposed method</th></tr></thead><tbody>__GLANCE__</tbody></table>
<p>If your form is steady, harder and easier are equally likely under both methods. The proposed target is beaten less often, but a beat makes it harder 87% of the time.</p>
<h2>What can happen</h2>
<p>These are hypothetical scenarios for a runner whose target is based on 13 runs, the usual case for someone who runs most weekends. With 12 or fewer, under the proposed method a run leaves only when it passes 182 days; see Other ways the target moves. Places such as "2nd" are your ranking before the new run.</p>
<ul>
<li>The next run is equally likely to land in any of 14 places: faster than all 13 earlier runs, between any two of them, or slower than all.</li>
<li>It never equals an earlier time exactly, which keeps the arithmetic simple.</li>
<li>One run joins and one leaves. The one that leaves is the oldest, which is equally likely to be any of the 13 places.</li>
</ul>
<p>That makes 14 × 13 = 182 scenarios, all equally likely.</p>
<p>Under the current method a beat never makes the target easier, and a miss never makes it harder. Under the proposed method both can happen, and the result is not the cause. A run slower than your target but faster than your 4th best becomes your new 4th best, so a miss can make the target harder. And if your best or 2nd best is the run that leaves, the target can get easier even after a beat. The trees mark these "against the result".</p>
<h3>What the changes are called</h3>
<p><b>Current method</b>, by how far the target moves in your ranking, counting the new run:</p>
<ul>
<li><b>One place up:</b> the target passes to the next faster time, so it gets harder. <b>One place down:</b> to the next slower time, so it gets easier.</li>
<li><b>Half a place up or down:</b> the target moves from a run to halfway between it and its neighbour, or from halfway between two runs onto one of them. This happens only when the target is set from an even number of runs, before or after this one, because an even count has no single middle run: the median is halfway between the two middle runs.</li>
<li><b>New run becomes the target:</b> the target was halfway between two runs, and the new run lands between them.</li>
<li><b>No change:</b> the target stays on the same time.</li>
</ul>
<p><b>Proposed method</b>, by which of the two times behind it changed. An increase makes the target harder, a faster time; a decrease makes it easier, a slower time.</p>
<ul>
<li><b>Big increase or decrease:</b> the 2nd and the 4th best both change.</li>
<li><b>Medium increase or decrease:</b> only the 2nd best changes.</li>
<li><b>Small increase or decrease:</b> only the 4th best changes.</li>
<li><b>No change:</b> neither changes.</li>
</ul>
<p>Big, medium and small rank the changes by their typical size in real runs. In a single week a small change can be bigger than a medium one, and below 6 runs the two are about the same size.</p>
<div id="states">__STATES__</div>
<h3>How the shares are counted</h3>
<p>Each of the 182 scenarios counts equally. If the target sits between two of your runs, landing between them counts half as a beat and half as a miss. Below beat and missed, each share is of that branch, so the shares under each add up to 100%.</p>
<h2>What did happen: every real run</h2>
<p>All __N__ runs up to __TO__. Under the current method __IN0__ fit one of its types of change, and under the proposed method __IN5__. Percentages are of that runner's runs. George 🛒 and Duncan 🛒 have few runs, so read their percentages with care. Below 4 runs, 2nd and 4th stand for the faster and the slower of the two runs the proposed target uses.</p>
__REAL__
<ul>
<li><b>Two or more runs left in the same week:</b> an earlier week held two or more parkruns, so they expired together. It fits a type of change if the overall move is one that a single run leaving can cause.</li>
<li><b>Equal times:</b> the target passed to another run with the same time. It fits by position, but the target time did not change.</li>
</ul>
<h2>Why some runs fit no type of change</h2>
<p>Each of these runs has its own reason. A buggy run with no earlier buggy run in the look-back takes its target from your regular target plus the buggy handicap, as in a head-to-head: George's and Duncan's first buggy runs. The next buggy target is based on buggy runs alone, so the change fits no type of change. __HC__ (see the buggy handicap section). A run with no earlier run of either kind, such as a very first run or a return after a long break, has no target at all.</p>
__UNGROUPED__
<h2>The same run under both methods</h2>
<p>Which way each target moved after the same run. In the chart each band runs from the current method's verdict on the left to the proposed method's on the right, its width the number of runs, coloured by the current verdict. Hover a band for its count. Runs with no target under one of the methods, and days with two parkruns, are left out. Targets set through the buggy handicap are included.</p>
<div class="ctl"><label>Runner <select id="tt-x">__XTOPTS__</select></label></div>
__XT__
<h2>Every run</h2>
<div class="ctl"><label>Runner <select id="tt-fw"><option value="">Everyone</option>__WHO__</select></label><label>Current <select id="tt-f0"><option value="">Any type</option>__OPT0__</select></label><label>Proposed <select id="tt-f5"><option value="">Any type</option>__OPT5__</select></label></div>
<p id="tt-count" aria-live="polite"></p>
<div class="runs" tabindex="0" role="region" aria-label="Every run"><table><thead><tr><th scope="col">Date</th><th scope="col">Runner</th><th scope="col">Parkrun</th><th scope="col">Time</th><th scope="col">Current target</th><th scope="col">Current change</th><th scope="col">Proposed target</th><th scope="col">Proposed change</th></tr></thead><tbody id="tt-runs">__RUNS__</tbody></table></div>
"""

# Wrapped so its names cannot meet the host page's ($, filter ...) when embedded.
JS = """(()=>{
const $=i=>document.getElementById(i),show=(sel,k)=>document.querySelectorAll(sel).forEach(e=>e.hidden=e.dataset.k!==k);
$('tt-x').onchange=()=>show('.xt',$('tt-x').value);
const has=(t,v)=>!v||t.split(' ').includes(v);
const filter=()=>{let k=0;const all=$('tt-runs').rows;for(const r of all){r.hidden=!((!$('tt-fw').value||r.dataset.w===$('tt-fw').value)&&has(r.dataset.m0,$('tt-f0').value)&&has(r.dataset.m5,$('tt-f5').value));k+=!r.hidden}
 $('tt-count').textContent=k.toLocaleString('en-GB')+' of '+all.length.toLocaleString('en-GB')+' runs'};
['tt-fw','tt-f0','tt-f5'].forEach(i=>$(i).onchange=filter);$('tt-x').onchange();filter();
})();
"""

PAGE = """<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>What moves the next target</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Barlow:wght@400;600&display=swap" rel="stylesheet">
<style>__CSS__
:root{color-scheme:light dark;--bg:light-dark(#fff,#121314);--ink:light-dark(#17191b,#eceae6)}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 Barlow,system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1400px;margin:0 auto;padding:32px max(2vw,16px) 64px}

</style></head><body><main><div class="tt">
<h1>What moves the next target</h1>
<p>One run changes the target you face next. This page starts from whether that run beat the target, then shows whether the next target gets harder, stays the same or gets easier, under the current method and the proposed one.</p>
__BODY__</div></main><script>__JS__</script></body></html>
"""

if __name__ == "__main__":
    tc.self_check()
    check()
    runs, series, _, _, handicap = b.load(b.resolve_db())
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(build(tc.history(runs, series, handicap), handicaps(handicap, runs)), encoding="utf-8")
    print(f"{len(runs)} runs -> {OUT}")
