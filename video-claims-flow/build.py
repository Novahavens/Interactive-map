#!/usr/bin/env python3
"""Builds the film: index.html (scene hosts, voice, music) and one file per scene in compositions/.

The voice is the clock. Each scene lasts its line plus GAP, and what is on screen appears on the word that names it
(word times come from transcripts/<line>.json). The claim and the homes are made up; the scores come from the agent's
own rubric (see scores.py), the day rate and the Slack card wording from the agent's dry run on its fixtures.

    python3 build.py
"""
import json
import pathlib
import subprocess

HERE = pathlib.Path(__file__).parent
GAP = 1.2          # silence between lines
LEAD = 0.6         # before the first line
TAIL = 4.0         # hold after the last line
HOLD = {"04_rank": 0.5, "05_contact": 0.4, "06_cockpit": 1.0, "07_approve": 0.9, "08_submit": 0.6}  # extra seconds to read a scene's last reveal
W, H = 1920, 1080

INK, MUTED, FAINT, LINE, GROUND, AMBER, AMBER_INK = "#171717", "#666666", "#8a8a8a", "#eaeaea", "#fafafa", "#f5a623", "#8f5a00"

# Made-up claim (the agent's fixture 90003) and homes; scores from scores.py.
CLAIM = dict(title="Request #90003", town="Exampleburg, TX", beds="2 bedrooms", pets="2 dogs", move="Dec 2")
HOMES = [
    dict(k="a", title="12 Example Oak Ln", facts="2 bd · 2 ba · 2.1 mi", score="97.0", phone=True),
    dict(k="b", title="123 Example Pine Ct", facts="3 bd · 3 ba · 3.3 mi", score="81.4", phone=True),
    dict(k="c", title="8 Example Birch Rd", facts="2 bd · 2 ba · 7.9 mi", score="61.7", phone=False),
]
WEIGHTS = [("Distance", 35), ("Size", 25), ("Speed to send", 15), ("Availability", 10), ("Needs", 10), ("Margin", 5)]
STATIONS = [("Claim", False), ("Switch", True), ("Rank", False), ("Contact", False), ("Cockpit", False), ("Approve", True), ("Submit", False)]
SX = [264 + i * 232 for i in range(7)]


def dur(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).decode().strip())


script = [l.split("\t", 1) for l in (HERE / "audio/vo/script.tsv").read_text().strip().splitlines()]

# ---------- timing ----------
lines = []
t = LEAD
for lid, text in script:
    d = dur(HERE / f"audio/vo/{lid}.wav")
    words = json.loads((HERE / f"transcripts/{lid}.json").read_text())
    lines.append(dict(id=lid, text=text, start=round(t, 3), vo=d, words=[w for w in words if w["text"].strip()]))
    t += d + GAP + HOLD.get(lid, 0)
total = round(lines[-1]["start"] + lines[-1]["vo"] + TAIL, 2)
for i, l in enumerate(lines):
    s0 = 0 if i == 0 else l["start"] - GAP / 2
    s1 = total if i == len(lines) - 1 else lines[i + 1]["start"] - GAP / 2  # the hold belongs to the scene before the cut
    l["s0"], l["s1"], l["D"] = round(s0, 3), round(s1, 3), round(s1 - s0, 3)
BY = {l["id"]: l for l in lines}


def at(lid, word, n=0, off=0.0):
    """Scene-local second at which the n-th spoken `word` of a line starts."""
    l = BY[lid]
    hits = [w for w in l["words"] if w["text"].strip(".,?!:;").lower() == word.lower()]
    if len(hits) <= n:
        raise SystemExit(f"{lid}: the word {word!r} (#{n}) is not in its transcript: {[w['text'] for w in l['words']]}")
    return round(l["start"] - l["s0"] + hits[n]["start"] + off, 3)


FONTS = """
@font-face { font-family: "Geist"; src: url("assets/fonts/geist.woff2") format("woff2"); font-weight: 100 900; font-display: block; }
@font-face { font-family: "Geist Mono"; src: url("assets/fonts/geist-mono.woff2") format("woff2"); font-weight: 100 900; font-display: block; }"""

BASE_CSS = f"""
  #root {{ position: absolute; inset: 0; overflow: hidden; background: {GROUND}; font-family: "Geist", sans-serif; color: {INK}; }}
  .stage {{ position: absolute; left: 0; top: 0; width: {W}px; height: {H}px; }}
  .abs {{ position: absolute; }}
  .h {{ opacity: 0; }}
  .card {{ position: absolute; background: #ffffff; border: 1px solid {LINE}; border-radius: 24px; box-shadow: 0 18px 48px rgba(0, 0, 0, 0.10); box-sizing: border-box; }}
  .k {{ font-family: "Geist Mono", monospace; font-size: 30px; font-weight: 500; color: {MUTED}; letter-spacing: 0.04em; }}
  .who {{ display: flex; align-items: center; gap: 14px; font-size: 34px; font-weight: 600; color: {INK}; white-space: nowrap; }}
  .who i {{ display: block; width: 24px; height: 24px; border-radius: 7px; background: {INK}; flex: none; }}
  .who.p {{ color: {AMBER_INK}; }}
  .who.p i {{ border-radius: 50%; background: {AMBER}; }}
  .rail-line {{ position: absolute; left: {SX[0]}px; top: 130px; width: {SX[-1] - SX[0]}px; height: 4px; border-radius: 2px; background: #e2e2e2; }}
  .rail-fill {{ position: absolute; left: {SX[0]}px; top: 130px; width: {SX[-1] - SX[0]}px; height: 4px; border-radius: 2px; background: {INK}; }}
  .st {{ position: absolute; top: 118px; width: 28px; height: 28px; margin-left: -14px; border-radius: 50%; background: {GROUND}; border: 4px solid #cfcfcf; box-sizing: border-box; }}
  .st.p {{ border-color: {AMBER}; }}
  .st.done {{ background: {INK}; border-color: {INK}; }}
  .st.p.done {{ background: {AMBER}; border-color: {AMBER}; }}
  .sl {{ position: absolute; top: 160px; width: 220px; margin-left: -110px; text-align: center; font-size: 30px; font-weight: 500; color: {FAINT}; }}
  .sl.done {{ color: {MUTED}; }}
  .home {{ position: absolute; left: 0; top: 0; background: #ffffff; border: 1px solid {LINE}; border-radius: 20px; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.07); box-sizing: border-box; }}
  .home .n {{ position: absolute; left: 30px; top: 0; bottom: 0; display: flex; align-items: center; font-family: "Geist Mono", monospace; font-size: 52px; font-weight: 600; color: {INK}; }}
  .home .t {{ position: absolute; left: 104px; top: 26px; font-size: 38px; font-weight: 650; letter-spacing: -0.01em; white-space: nowrap; }}
  .home .f {{ position: absolute; left: 104px; top: 80px; font-size: 30px; font-weight: 500; color: {MUTED}; white-space: nowrap; }}
  .home .s {{ position: absolute; right: 30px; top: 0; bottom: 0; display: flex; align-items: center; font-family: "Geist Mono", monospace; font-size: 50px; font-weight: 700; color: {INK}; }}
  .tick {{ display: block; width: 44px; height: 44px; border-radius: 50%; background: {INK}; flex: none; position: relative; }}
  .tick::after {{ content: ""; position: absolute; left: 15px; top: 9px; width: 10px; height: 20px; border: solid #ffffff; border-width: 0 5px 5px 0; rotate: 45deg; }}
"""


def rail(sid, now, on_at=0.2, drawn=True):
    """The top rail: seven stations, amber where a person acts. `now` is this scene's station (None: none yet, 7: all done)."""
    html = [f'<div class="rail-line{"" if drawn else " h"}" id="{sid}-rl"></div>', f'<div class="rail-fill" id="{sid}-rf"></div>']
    js = []
    prev = 0 if now is None else max(0, now - 1) / 6
    cur = 0 if now is None else min(now, 6) / 6
    js.append(f'tl.set("#{sid}-rf", {{ scaleX: {round(prev, 4)}, transformOrigin: "0 50%" }}, 0);')
    for i, (name, person) in enumerate(STATIONS):
        done = now is not None and i < now
        cls = ("st" + (" p" if person else "") + (" done" if done else ""), "sl" + (" done" if done else ""))
        hid = "" if drawn else " h"
        html.append(f'<div class="{cls[0]}{hid}" id="{sid}-st{i}" style="left: {SX[i]}px"></div><div class="{cls[1]}{hid}" id="{sid}-sl{i}" style="left: {SX[i]}px">{name}</div>')
    if now is not None and now <= 6:
        fill = AMBER if STATIONS[now][1] else INK
        if now > 0:
            js.append(f'tl.to("#{sid}-rf", {{ scaleX: {round(cur, 4)}, duration: 0.5, ease: "power2.inOut" }}, {round(max(0, on_at - 0.35), 3)});')
        js.append(f'tl.to("#{sid}-st{now}", {{ backgroundColor: "{fill}", borderColor: "{fill}", scale: 1.25, duration: 0.3, ease: "back.out(1.6)" }}, {on_at});')
        js.append(f'tl.to("#{sid}-sl{now}", {{ color: "{INK}", fontWeight: 700, duration: 0.2 }}, {on_at});')
    return "\n      ".join(html), "\n    ".join(js)


def blur_in(sel, t, d=0.3):
    return f'tl.fromTo("{sel}", {{ opacity: 0, filter: "blur(8px)" }}, {{ opacity: 1, filter: "blur(0px)", duration: {d}, ease: "power3.out" }}, {t});'


def slide(sel, t, x=0, y=0, d=0.6, ease="expo.out"):
    return f'tl.fromTo("{sel}", {{ opacity: 0, x: {x}, y: {y} }}, {{ opacity: 1, x: 0, y: 0, duration: {d}, ease: "{ease}" }}, {t});'


def pop(sel, t, d=0.4):
    return f'tl.fromTo("{sel}", {{ opacity: 0, scale: 0.8 }}, {{ opacity: 1, scale: 1, duration: {d}, ease: "back.out(1.4)" }}, {t});'


def fade(sel, t, d=0.3, to=1):
    return f'tl.to("{sel}", {{ opacity: {to}, duration: {d}, ease: "power2.out" }}, {t});'


def home_row(sid, h, w, hgt=140, rank=None, score=True, extra=""):
    n = f'<div class="n" id="{sid}-n{h["k"]}">{rank}</div>' if rank else ""
    s = f'<div class="s h" id="{sid}-s{h["k"]}">{h["score"]}</div>' if score else ""
    return f'<div class="home" id="{sid}-h{h["k"]}" style="width: {w}px; height: {hgt}px">{n}<div class="t">{h["title"]}</div><div class="f">{h["facts"]}</div>{s}{extra}</div>'


CURSOR = '<svg width="44" height="56" viewBox="0 0 22 28"><path d="M2 2 L2 22 L7.5 17 L11.5 26 L15 24.5 L11 15.5 L18.5 15.5 Z" fill="#171717" stroke="#ffffff" stroke-width="1.6" stroke-linejoin="round"/></svg>'

scenes = {}

# ---------- 01 open ----------
sid, L = "s01", "01_open"
r_html, _ = rail(sid, None, drawn=False)
rows = [CLAIM["town"], CLAIM["beds"], CLAIM["pets"], f'Move in {CLAIM["move"]}']
t_card = at(L, "family", off=-0.05)
t_rail = at(L, "start", off=-0.15)
scenes[sid] = dict(
    css=f"""
  .title {{ left: 192px; top: 336px; font-size: 88px; font-weight: 700; letter-spacing: -0.035em; line-height: 1.06; }}
  .kick {{ left: 196px; top: 268px; }}
  #s01-card {{ left: 1262px; top: 290px; width: 466px; height: 430px; padding: 40px 44px; }}
  #s01-card .ct {{ font-size: 46px; font-weight: 700; letter-spacing: -0.02em; margin: 10px 0 22px; }}
  #s01-card .cr {{ font-size: 36px; font-weight: 500; line-height: 62px; border-top: 1px solid {LINE}; }}""",
    html=f"""
      <div class="abs k kick">NOVA HAVENS · PROPERTY MAP</div>
      <div class="abs title" id="s01-title">How a claim<br>moves through the map</div>
      <div class="card h" id="s01-card"><div class="k">NEW CLAIM</div><div class="ct">{CLAIM["title"]}</div>
        {"".join(f'<div class="cr h" id="s01-r{i}">{r}</div>' for i, r in enumerate(rows))}</div>
      {r_html}""",
    js="\n    ".join(
        ['tl.set("#s01-rf", { scaleX: 0, transformOrigin: "0 50%" }, 0);', slide("#s01-card", t_card, x=90, d=0.7)]
        + [blur_in(f"#s01-r{i}", round(t_card + 0.75 + i * 0.55, 3)) for i in range(4)]
        + [f'tl.fromTo("#s01-rl", {{ opacity: 1, scaleX: 0, transformOrigin: "0 50%" }}, {{ scaleX: 1, duration: 0.8, ease: "power2.inOut" }}, {t_rail});',
           f'tl.to("#s01 .st, #s01 .sl", {{ opacity: 1, duration: 0.25, stagger: 0.035, ease: "power2.out" }}, {round(t_rail + 0.15, 3)});']),
)

# ---------- 02 claim ----------
sid, L = "s02", "02_claim"
r_html, r_js = rail(sid, 0, on_at=at(L, "arrives"))
needs = [("Town", CLAIM["town"], at(L, "town")), ("Bedrooms", CLAIM["beds"], at(L, "bedrooms")), ("Pets", CLAIM["pets"], at(L, "pets")),
         ("Move in", CLAIM["move"], at(L, "move-in") if any(w["text"].lower().startswith("move-in") for w in BY[L]["words"]) else at(L, "move"))]
t_map = at(L, "map")
roads = "".join(f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="#e6e4de" stroke-width="{w}" stroke-linecap="round"/>' for a, b, c, d, w in [
    (-20, 190, 680, 150, 26), (-20, 470, 680, 520, 18), (170, -20, 230, 660, 18), (470, -20, 430, 660, 26), (-20, 330, 680, 300, 10), (330, -20, 320, 660, 10), (560, -20, 600, 660, 10)])
scenes[sid] = dict(
    css=f"""
  #s02-card {{ left: 192px; top: 250px; width: 800px; height: 620px; padding: 48px 56px; }}
  #s02-card .ct {{ font-size: 68px; font-weight: 700; letter-spacing: -0.025em; margin: 12px 0 26px; }}
  .need {{ display: flex; align-items: baseline; height: 100px; border-top: 1px solid {LINE}; padding-top: 22px; box-sizing: border-box; }}
  .need span {{ width: 250px; font-size: 32px; font-weight: 500; color: {MUTED}; }}
  .need b {{ font-size: 52px; font-weight: 650; letter-spacing: -0.02em; }}
  #s02-map {{ left: 1072px; top: 250px; width: 656px; height: 620px; overflow: hidden; background: #f4f3ee; }}
  #s02-pin {{ left: 404px; top: 236px; width: 56px; height: 56px; margin: -28px 0 0 -28px; border-radius: 50%; background: {INK}; border: 8px solid #ffffff; box-shadow: 0 8px 20px rgba(0,0,0,.25); box-sizing: border-box; }}
  #s02-tag {{ left: 236px; top: 290px; width: 336px; text-align: center; }}
  #s02-tag span {{ display: inline-block; padding: 10px 22px 12px; border-radius: 14px; background: #ffffff; border: 1px solid {LINE}; font-size: 32px; font-weight: 600; box-shadow: 0 8px 20px rgba(0,0,0,.10); }}""",
    html=f"""
      {r_html}
      <div class="card" id="s02-card"><div class="k">NEW CLAIM · NEARSITE</div><div class="ct">{CLAIM["title"]}</div>
        {"".join(f'<div class="need"><span>{a}</span><b class="h" id="s02-n{i}">{b}</b></div>' for i, (a, b, _) in enumerate(needs))}</div>
      <div class="card h" id="s02-map" data-layout-allow-overflow><svg class="abs" width="656" height="620" viewBox="0 0 656 620" style="left: 0; top: 0">{roads}</svg>
        <div class="abs h" id="s02-pin"></div><div class="abs h" id="s02-tag"><span>The family's home</span></div></div>""",
    js="\n    ".join([r_js, f'tl.fromTo("#s02-card", {{ opacity: 0, x: 220, scale: 0.86 }}, {{ opacity: 1, x: 0, scale: 1, duration: 0.7, ease: "expo.out" }}, 0);',
                        slide("#s02-map", t_map, x=70, d=0.7),
                        f'tl.fromTo("#s02-pin", {{ opacity: 0, y: -90 }}, {{ opacity: 1, y: 0, duration: 0.45, ease: "back.out(1.6)" }}, {needs[0][2]});',
                        blur_in("#s02-tag", round(needs[0][2] + 0.35, 3))]
                       + [blur_in(f"#s02-n{i}", tt) for i, (_, _, tt) in enumerate(needs)]),
)

# ---------- 03 switch ----------
sid, L = "s03", "03_switch"
t_who, t_flip = at(L, "person"), at(L, "on", off=0.05)
r_html, r_js = rail(sid, 1, on_at=t_flip)
scenes[sid] = dict(
    css=f"""
  #s03-card {{ left: 192px; top: 320px; width: 520px; height: 420px; padding: 40px 44px; }}
  #s03-card .ct {{ font-size: 46px; font-weight: 700; letter-spacing: -0.02em; margin: 10px 0 20px; }}
  #s03-card .cr {{ font-size: 34px; font-weight: 500; line-height: 60px; border-top: 1px solid {LINE}; color: {MUTED}; }}
  #s03-panel {{ left: 792px; top: 320px; width: 936px; height: 420px; }}
  #s03-label {{ left: 56px; top: 68px; font-size: 52px; font-weight: 700; letter-spacing: -0.025em; white-space: nowrap; }}
  #s03-track {{ left: 716px; top: 58px; width: 164px; height: 88px; border-radius: 44px; background: #d4d4d4; }}
  #s03-thumb {{ left: 724px; top: 66px; width: 72px; height: 72px; border-radius: 50%; background: #ffffff; box-shadow: 0 4px 10px rgba(0,0,0,.22); }}
  .stat {{ left: 56px; top: 196px; font-size: 42px; font-weight: 500; white-space: nowrap; }}
  #s03-off {{ color: {MUTED}; }}
  #s03-who {{ left: 56px; top: 320px; }}
  #s03-cur {{ left: 1500px; top: 760px; }}""",
    html=f"""
      {r_html}
      <div class="card" id="s03-card"><div class="k">CLAIM</div><div class="ct">{CLAIM["title"]}</div>
        <div class="cr">{CLAIM["town"]}</div><div class="cr">{CLAIM["beds"]} · {CLAIM["pets"]}</div><div class="cr">Move in {CLAIM["move"]}</div></div>
      <div class="card" id="s03-panel">
        <div class="abs" id="s03-label">Search furnished homes</div>
        <div class="abs" id="s03-track"></div><div class="abs" id="s03-thumb"></div>
        <div class="abs stat" id="s03-off" data-layout-allow-overlap>Off. The agent waits.</div>
        <div class="abs stat h" id="s03-on" data-layout-allow-overlap>On. Search and landlord contact can start.</div>
        <div class="abs who p h" id="s03-who"><i></i>A person decides</div>
      </div>
      <div class="abs h" id="s03-cur" data-layout-ignore>{CURSOR}</div>""",
    js="\n    ".join([r_js, slide("#s03-card", 0, x=-60, d=0.6), slide("#s03-panel", 0.08, x=80, d=0.7),
                        blur_in("#s03-who", t_who),
                        f'tl.fromTo("#s03-cur", {{ opacity: 0, x: 220, y: 160 }}, {{ opacity: 1, x: 96, y: -306, duration: {round(t_flip - t_who - 0.1, 3)}, ease: "power2.inOut" }}, {t_who});',
                        f'tl.to("#s03-thumb", {{ x: 76, duration: 0.28, ease: "power3.out" }}, {t_flip});',
                        f'tl.to("#s03-track", {{ backgroundColor: "{AMBER}", duration: 0.28, ease: "power2.out" }}, {t_flip});',
                        f'tl.to("#s03-off", {{ opacity: 0, filter: "blur(6px)", duration: 0.16, ease: "power2.in" }}, {t_flip});',
                        blur_in("#s03-on", round(t_flip + 0.16, 3), 0.25),
                        f'tl.to("#s03-cur", {{ opacity: 0, x: 200, y: -200, duration: 0.5, ease: "power2.in" }}, {round(t_flip + 0.7, 3)});']),
)

# ---------- 04 rank ----------
sid, L = "s04", "04_rank"
r_html, r_js = rail(sid, 2, on_at=at(L, "ranks"))
t_rank = at(L, "ranks")
bar_t = [at(L, "Distance"), at(L, "size"), at(L, "quickly")]
bar_t += [round(at(L, "quickly") + 0.45 + i * 0.25, 3) for i in range(3)]
SLOT = 164
start_slot = {"a": 1, "b": 2, "c": 0}  # unsorted at first
bars_html = "".join(
    f'<div class="abs wl h" id="s04-wl{i}" style="top: {300 + i * 88}px">{n}</div><div class="abs wb" id="s04-wb{i}" style="top: {308 + i * 88}px; width: {round(v / 35 * 330)}px"></div>'
    f'<div class="abs wn h" id="s04-wn{i}" style="top: {300 + i * 88}px; left: {510 + round(v / 35 * 330) + 18}px">{v}</div>' for i, (n, v) in enumerate(WEIGHTS))
rows_html = "".join(home_row("s04", h, 768, rank=str(i + 1)) for i, h in enumerate(HOMES))
rank_js = [r_js]
for i, h in enumerate(HOMES):
    k = h["k"]
    rank_js.append(f'tl.fromTo("#s04-h{k}", {{ opacity: 0, x: 80, y: {start_slot[k] * SLOT} }}, {{ opacity: 1, x: 0, y: {start_slot[k] * SLOT}, duration: 0.6, ease: "expo.out" }}, {round(0.05 + start_slot[k] * 0.09, 3)});')
    rank_js.append(f'tl.set("#s04-n{k}", {{ opacity: 0 }}, 0);')
    rank_js.append(f'tl.to("#s04-h{k}", {{ y: {i * SLOT}, duration: 0.7, ease: "power3.inOut" }}, {t_rank});')
    rank_js.append(blur_in(f"#s04-n{k}", round(t_rank + 0.55 + i * 0.08, 3), 0.25))
    rank_js.append(pop(f"#s04-s{k}", round(at(L, "send") + 0.2 + i * 0.16, 3), 0.35))
for i in range(6):
    rank_js.append(blur_in(f"#s04-wl{i}", bar_t[i], 0.25))
    rank_js.append(f'tl.fromTo("#s04-wb{i}", {{ scaleX: 0, transformOrigin: "0 50%" }}, {{ scaleX: 1, duration: 0.6, ease: "expo.out" }}, {bar_t[i]});')
    rank_js.append(blur_in(f"#s04-wn{i}", round(bar_t[i] + 0.3, 3), 0.2))
scenes[sid] = dict(
    css=f"""
  #s04-wk {{ left: 192px; top: 240px; }}
  .wl {{ left: 192px; width: 300px; font-size: 36px; font-weight: 600; white-space: nowrap; }}
  .wb {{ left: 510px; height: 30px; border-radius: 8px; background: {INK}; }}
  .wn {{ font-family: "Geist Mono", monospace; font-size: 36px; font-weight: 600; color: {MUTED}; }}
  #s04-list {{ left: 960px; top: 290px; width: 768px; height: 480px; }}
  #s04-rk {{ left: 960px; top: 240px; }}""",
    html=f"""
      {r_html}
      <div class="abs k" id="s04-wk">WHAT COUNTS, OUT OF 100</div>
      {bars_html}
      <div class="abs k" id="s04-rk">HOMES FOR THIS CLAIM</div>
      <div class="abs" id="s04-list">{rows_html}</div>""",
    js="\n    ".join(rank_js),
)

# ---------- 05 contact ----------
sid, L = "s05", "05_contact"
r_html, r_js = rail(sid, 3, on_at=at(L, "contacts"))
t_phone, t_text, t_site, t_btn = at(L, "phone"), at(L, "text"), at(L, "Listing"), at(L, "button", off=-0.05)
rows_html = "".join(
    f'<div class="abs" style="left: 192px; top: {282 + i * 168}px">' + home_row("s05", h, 560, rank=str(i + 1), score=False,
        extra=f'<div class="abs tag{"" if h["phone"] else " site"} h" id="s05-t{h["k"]}">{"phone" if h["phone"] else "site"}</div>') + "</div>" for i, h in enumerate(HOMES))
MSG = "Hi! This is the housing team at Nova Havens. … Are 2 dogs OK? Is it available for those dates?"
scenes[sid] = dict(
    css=f"""
  .tag {{ right: 24px; top: 74px; padding: 4px 16px 6px; border-radius: 12px; background: #f0f0f0; font-size: 30px; font-weight: 600; color: {INK}; }}
  .tag.site {{ background: #fdf0d8; color: {AMBER_INK}; }}
  #s05-top {{ left: 900px; top: 250px; width: 828px; height: 346px; padding: 34px 40px; }}
  #s05-tw {{ left: 40px; top: 92px; }}
  #s05-bub {{ margin-top: 84px; padding: 22px 28px; border-radius: 22px 22px 22px 6px; background: #f2f2f2; font-size: 34px; font-weight: 500; line-height: 1.34; }}
  #s05-bot {{ left: 900px; top: 628px; width: 828px; height: 240px; padding: 34px 40px; }}
  #s05-btn {{ left: 500px; top: 106px; width: 288px; height: 92px; border-radius: 18px; background: {INK}; color: #ffffff; font-size: 38px; font-weight: 650; display: flex; align-items: center; justify-content: center; }}
  #s05-bw {{ left: 40px; top: 134px; }}
  .lane {{ fill: none; stroke: {INK}; stroke-width: 4; stroke-linecap: round; stroke-dasharray: 400; }}
  #s05-cur {{ left: 1640px; top: 800px; }}""",
    html=f"""
      {r_html}
      {rows_html}
      <svg class="abs" width="{W}" height="{H}" viewBox="0 0 {W} {H}" style="left: 0; top: 0" data-layout-ignore>
        <path class="lane" id="s05-l1" d="M 760 352 C 830 352, 830 400, 892 400"/>
        <path class="lane" id="s05-l2" d="M 760 520 C 830 520, 830 440, 892 440"/>
        <path class="lane" id="s05-l3" d="M 760 688 C 830 688, 830 748, 892 748" style="stroke: {AMBER}"/>
      </svg>
      <div class="card h" id="s05-top"><div class="k">TEXT OR CALL</div><div class="abs who" id="s05-tw"><i></i>The agent · from the approver's line</div>
        <div class="h" id="s05-bub">{MSG}</div></div>
      <div class="card h" id="s05-bot"><div class="k">LISTING-SITE MESSAGE</div>
        <div class="abs who p" id="s05-bw"><i></i>A person sends it</div>
        <div class="abs" id="s05-btn">Send all (1)</div></div>
      <div class="abs h" id="s05-cur" data-layout-ignore>{CURSOR}</div>""",
    js="\n    ".join([r_js, 'tl.set("#s05 .lane", { strokeDashoffset: 400 }, 0);',
                        f'tl.fromTo("#s05 .home", {{ opacity: 0, x: -50 }}, {{ opacity: 1, x: 0, duration: 0.55, stagger: 0.08, ease: "expo.out" }}, 0.05);',
                        pop("#s05-ta", t_phone, 0.3), pop("#s05-tb", round(t_phone + 0.12, 3), 0.3),
                        f'tl.to("#s05-l1, #s05-l2", {{ strokeDashoffset: 0, duration: 0.5, stagger: 0.1, ease: "power2.inOut" }}, {round(t_phone + 0.2, 3)});',
                        slide("#s05-top", round(t_phone + 0.45, 3), x=70, d=0.6),
                        blur_in("#s05-bub", t_text, 0.35),
                        pop("#s05-tc", t_site, 0.3),
                        f'tl.to("#s05-l3", {{ strokeDashoffset: 0, duration: 0.5, ease: "power2.inOut" }}, {round(t_site + 0.2, 3)});',
                        slide("#s05-bot", round(t_site + 0.45, 3), x=70, d=0.6),
                        f'tl.fromTo("#s05-cur", {{ opacity: 0, x: 120, y: 140 }}, {{ opacity: 1, x: -52, y: -6, duration: {round(max(0.5, t_btn - t_site - 1.2), 3)}, ease: "power2.inOut" }}, {round(t_site + 1.1, 3)});',
                        f'tl.to("#s05-btn", {{ scale: 0.95, duration: 0.09, ease: "power2.in" }}, {t_btn});',
                        f'tl.to("#s05-btn", {{ scale: 1, backgroundColor: "{AMBER}", color: "{INK}", duration: 0.3, ease: "back.out(2)" }}, {round(t_btn + 0.09, 3)});']),
)

# ---------- 06 cockpit ----------
sid, L = "s06", "06_cockpit"
r_html, r_js = rail(sid, 4, on_at=at(L, "cockpit"))
t_home, t_fit, t_msg = at(L, "each"), at(L, "fits", off=-0.25), at(L, "every", off=-0.15)
STATUS = {"a": "Replied", "b": "Call confirmed", "c": "Site message sent"}
LOG = [(False, "First message sent to the landlord"), (False, "Landlord reply read"), (False, "Call placed to the landlord"),
       (True, "Site message sent with Send all")]  # the agent's own log wording; True: a person did it
rows_html = "".join(
    f'<div class="abs" style="left: 40px; top: {150 + i * 152}px">' + home_row("s06", h, 820, hgt=132, rank=str(i + 1),
        extra=f'<div class="abs stt h" id="s06-q{h["k"]}">{STATUS[h["k"]]}</div>') + "</div>" for i, h in enumerate(HOMES))
log_html = "".join(f'<div class="lg who{" p" if person else ""} h" id="s06-g{i}"><i></i>{s}</div>' for i, (person, s) in enumerate(LOG))
scenes[sid] = dict(
    css=f"""
  #s06-win {{ left: 192px; top: 236px; width: 1536px; height: 624px; }}
  #s06-bar {{ left: 0; top: 0; width: 1536px; height: 104px; border-bottom: 1px solid {LINE}; box-sizing: border-box; }}
  #s06-bt {{ left: 40px; top: 28px; font-size: 40px; font-weight: 700; letter-spacing: -0.02em; white-space: nowrap; }}
  #s06-bs {{ left: 1318px; top: 26px; padding: 6px 20px 8px; border-radius: 14px; background: #fdf0d8; color: {AMBER_INK}; font-size: 30px; font-weight: 650; white-space: nowrap; }}
  #s06-win .home {{ box-shadow: none; }}
  #s06-win .home .t {{ top: 20px; font-size: 34px; }}
  #s06-win .home .f {{ top: 70px; }}
  #s06-win .home .s {{ font-size: 40px; }}
  .stt {{ left: 400px; top: 70px; font-size: 30px; font-weight: 650; color: {INK}; white-space: nowrap; }}
  #s06-hl {{ left: 890px; top: 104px; width: 1px; height: 520px; background: {LINE}; }}
  #s06-lk {{ left: 926px; top: 150px; }}
  #s06-log {{ left: 926px; top: 204px; width: 580px; }}
  .lg {{ font-size: 30px; font-weight: 500; height: 84px; border-top: 1px solid {LINE}; gap: 16px; }}
  .lg i {{ width: 18px; height: 18px; border-radius: 5px; }}""",
    html=f"""
      {r_html}
      <div class="card" id="s06-win">
        <div class="abs" id="s06-bar"></div>
        <div class="abs" id="s06-bt">{CLAIM["title"]} · {CLAIM["town"]}</div><div class="abs" id="s06-bs">Search on</div>
        {rows_html}
        <div class="abs" id="s06-hl"></div>
        <div class="abs k" id="s06-lk">COMMS LOG</div>
        <div class="abs" id="s06-log">{log_html}</div>
      </div>""",
    js="\n    ".join([r_js, f'tl.fromTo("#s06-win", {{ opacity: 0, scale: 0.94 }}, {{ opacity: 1, scale: 1, duration: 0.6, ease: "expo.out" }}, 0);',
                        f'tl.fromTo("#s06 .home", {{ opacity: 0, y: 30 }}, {{ opacity: 1, y: 0, duration: 0.5, stagger: 0.12, ease: "expo.out" }}, {t_home});']
                       + [pop(f"#s06-s{h['k']}", round(t_fit + i * 0.14, 3), 0.35) for i, h in enumerate(HOMES)]
                       + [blur_in(f"#s06-q{h['k']}", round(t_fit + 0.5 + i * 0.14, 3), 0.25) for i, h in enumerate(HOMES)]
                       + [blur_in(f"#s06-g{i}", round(t_msg + i * 0.22, 3), 0.25) for i in range(len(LOG))]),
)

# ---------- 07 approve ----------
sid, L = "s07", "07_approve"
t_card, t_ok = at(L, "card", off=-0.5), at(L, "signs", off=0.1)
r_html, r_js = rail(sid, 5, on_at=t_ok)
scenes[sid] = dict(
    css=f"""
  #s07-msg {{ left: 400px; top: 250px; width: 1120px; height: 600px; padding: 44px 52px; }}
  #s07-av {{ left: 52px; top: 44px; width: 72px; height: 72px; border-radius: 16px; background: {INK}; }}
  #s07-app {{ left: 148px; top: 52px; font-size: 38px; font-weight: 700; white-space: nowrap; }}
  #s07-app span {{ margin-left: 14px; padding: 2px 10px 4px; border-radius: 6px; background: #ececec; font-size: 30px; font-weight: 600; color: {MUTED}; }}
  #s07-h {{ left: 52px; top: 150px; font-size: 46px; font-weight: 700; letter-spacing: -0.02em; white-space: nowrap; }}
  #s07-c {{ left: 52px; top: 218px; font-size: 30px; font-weight: 500; color: {MUTED}; white-space: nowrap; }}
  #s07-s {{ left: 52px; top: 286px; font-size: 36px; font-weight: 650; white-space: nowrap; }}
  #s07-b {{ left: 52px; top: 344px; font-size: 32px; font-weight: 500; white-space: nowrap; }}
  .btn {{ top: 446px; height: 84px; padding: 0 36px; border-radius: 14px; border: 2px solid #cfcfcf; box-sizing: border-box; display: flex; align-items: center; font-size: 34px; font-weight: 650; white-space: nowrap; }}
  #s07-ok {{ left: 52px; background: {INK}; border-color: {INK}; color: #ffffff; }}
  #s07-hold {{ left: 306px; }}
  #s07-no {{ left: 446px; }}
  #s07-who {{ left: 620px; top: 468px; }}
  #s07-cur {{ left: 1100px; top: 900px; }}""",
    html=f"""
      {r_html}
      <div class="card h" id="s07-msg">
        <div class="abs" id="s07-av"></div><div class="abs" id="s07-app">Claims agent<span>APP</span></div>
        <div class="abs" id="s07-h">Claims ready to submit on Nearsite</div>
        <div class="abs" id="s07-c">1 claim · 1 proposal · needs the approver</div>
        <div class="abs" id="s07-s">Request 90003 · Exampleburg, TX · 2 BR</div>
        <div class="abs" id="s07-b">• 123 Example Pine Ct · 3.29 mi · $169/day · checker passed</div>
        <div class="abs btn" id="s07-ok">Approve all</div><div class="abs btn" id="s07-hold">Hold</div><div class="abs btn" id="s07-no">Reject</div>
        <div class="abs who p h" id="s07-who"><i></i>Approved by the approver</div>
      </div>
      <div class="abs h" id="s07-cur" data-layout-ignore>{CURSOR}</div>""",
    js="\n    ".join([r_js, f'tl.fromTo("#s07-msg", {{ opacity: 0, y: 70 }}, {{ opacity: 1, y: 0, duration: 0.65, ease: "expo.out" }}, {max(0.1, t_card)});',
                        f'tl.fromTo("#s07-cur", {{ opacity: 0, x: 200, y: 60 }}, {{ opacity: 1, x: -520, y: -160, duration: {round(max(0.5, t_ok - t_card - 1.0), 3)}, ease: "power2.inOut" }}, {round(max(0.1, t_card) + 0.9, 3)});',
                        f'tl.to("#s07-ok", {{ scale: 0.95, duration: 0.09, ease: "power2.in" }}, {t_ok});',
                        f'tl.to("#s07-ok", {{ scale: 1, backgroundColor: "{AMBER}", borderColor: "{AMBER}", color: "{INK}", duration: 0.3, ease: "back.out(2)" }}, {round(t_ok + 0.09, 3)});',
                        f'tl.to("#s07-hold, #s07-no", {{ opacity: 0, filter: "blur(6px)", duration: 0.2, ease: "power2.in" }}, {round(t_ok + 0.15, 3)});',
                        blur_in("#s07-who", round(t_ok + 0.4, 3), 0.3),
                        f'tl.to("#s07-cur", {{ opacity: 0, duration: 0.3 }}, {round(t_ok + 0.5, 3)});']),
)

# ---------- 08 submit ----------
sid, L = "s08", "08_submit"
t_gate, t_chk, t_sub, t_h, t_p = at(L, "gate", off=-0.3), at(L, "checks"), at(L, "submits"), at(L, "homes"), at(L, "proposal")
r_html, r_js = rail(sid, 6, on_at=t_sub)
GATE = ["Reads the approval itself", "All three locks open", "One-time ticket"]
scenes[sid] = dict(
    css=f"""
  #s08-ap {{ left: 192px; top: 420px; width: 330px; height: 220px; padding: 34px 36px; }}
  #s08-ap .big {{ font-size: 44px; font-weight: 700; letter-spacing: -0.02em; margin-bottom: 22px; }}
  #s08-gate {{ left: 610px; top: 290px; width: 560px; height: 480px; padding: 40px 44px; border: 3px solid {INK}; }}
  #s08-gate .big {{ font-size: 52px; font-weight: 700; letter-spacing: -0.025em; margin: 8px 0 26px; }}
  .gr {{ display: flex; align-items: center; gap: 20px; height: 84px; font-size: 34px; font-weight: 550; border-top: 1px solid {LINE}; white-space: nowrap; }}
  #s08-ns {{ left: 1258px; top: 330px; width: 470px; height: 400px; padding: 36px 40px; }}
  #s08-ns .big {{ font-size: 44px; font-weight: 700; letter-spacing: -0.02em; margin: 8px 0 22px; }}
  .step {{ display: flex; align-items: center; gap: 20px; height: 96px; font-size: 34px; font-weight: 600; border-top: 1px solid {LINE}; white-space: nowrap; }}
  .step b {{ font-family: "Geist Mono", monospace; font-size: 40px; color: {MUTED}; width: 30px; }}
  .arr {{ fill: none; stroke: {INK}; stroke-width: 4; stroke-linecap: round; stroke-linejoin: round; stroke-dasharray: 140; }}""",
    html=f"""
      {r_html}
      <div class="card" id="s08-ap"><div class="big">Approved</div><div class="who p"><i></i>The approver</div></div>
      <svg class="abs" width="{W}" height="{H}" viewBox="0 0 {W} {H}" style="left: 0; top: 0" data-layout-ignore>
        <path class="arr" id="s08-a1" d="M 536 530 L 592 530 M 576 514 L 592 530 L 576 546"/>
        <path class="arr" id="s08-a2" d="M 1184 530 L 1240 530 M 1224 514 L 1240 530 L 1224 546"/>
      </svg>
      <div class="card h" id="s08-gate"><div class="k">SAFETY GATE</div><div class="big">Checks again</div>
        {"".join(f'<div class="gr h" id="s08-g{i}"><span class="tick"></span>{g}</div>' for i, g in enumerate(GATE))}</div>
      <div class="card h" id="s08-ns"><div class="k">NEARSITE</div><div class="big">The agent submits</div>
        <div class="step h" id="s08-p0"><b>1</b>Homes added</div>
        <div class="step h" id="s08-p1"><b>2</b>Proposal sent</div></div>""",
    js="\n    ".join([r_js, 'tl.set("#s08 .arr", { strokeDashoffset: 140 }, 0);', slide("#s08-ap", 0, x=-60, d=0.6),
                        f'tl.to("#s08-a1", {{ strokeDashoffset: 0, duration: 0.4, ease: "power2.inOut" }}, {round(max(0.3, t_gate - 0.2), 3)});',
                        f'tl.fromTo("#s08-gate", {{ opacity: 0, scale: 0.92 }}, {{ opacity: 1, scale: 1, duration: 0.6, ease: "expo.out" }}, {max(0.4, t_gate)});']
                       + [blur_in(f"#s08-g{i}", round(t_chk + i * 0.45, 3), 0.25) for i in range(3)]
                       + [f'tl.to("#s08-a2", {{ strokeDashoffset: 0, duration: 0.4, ease: "power2.inOut" }}, {round(t_sub - 0.35, 3)});',
                          slide("#s08-ns", t_sub, x=70, d=0.6), blur_in("#s08-p0", t_h, 0.3), blur_in("#s08-p1", t_p, 0.3)]),
)

# ---------- 09 close ----------
sid, L = "s09", "09_close"
r_html, _ = rail(sid, 7)
t1, t2, t3 = at(L, "starts", off=-0.5), at(L, "approves", off=-0.5), at(L, "agent", off=-0.2)
agents = ", ".join(f"#s09-st{i}" for i in (2, 3, 4, 6))
scenes[sid] = dict(
    css=f"""
  .cl {{ left: 192px; font-size: 92px; font-weight: 700; letter-spacing: -0.035em; white-space: nowrap; color: #c9c9c9; }}
  #s09-foot {{ left: 196px; top: 800px; }}""",
    html=f"""
      {r_html}
      <div class="abs cl" id="s09-l1" style="top: 330px">A person starts it.</div>
      <div class="abs cl" id="s09-l2" style="top: 450px">A person approves it.</div>
      <div class="abs cl" id="s09-l3" style="top: 570px">The agent searches in between.</div>
      <div class="abs k h" id="s09-foot">BUILT AND SWITCHED OFF · READY TO SWITCH ON</div>""",
    js="\n    ".join(['tl.set("#s09-rf", { scaleX: 1, transformOrigin: "0 50%" }, 0);',
                        f'tl.to("#s09-l1", {{ color: "{INK}", duration: 0.3, ease: "power2.out" }}, {t1});',
                        f'tl.to("#s09-st1", {{ scale: 1.7, duration: 0.35, ease: "back.out(2)" }}, {t1});',
                        f'tl.to("#s09-sl1", {{ color: "{AMBER_INK}", fontWeight: 700, duration: 0.2 }}, {t1});',
                        f'tl.to("#s09-l2", {{ color: "{INK}", duration: 0.3, ease: "power2.out" }}, {t2});',
                        f'tl.to("#s09-st5", {{ scale: 1.7, duration: 0.35, ease: "back.out(2)" }}, {t2});',
                        f'tl.to("#s09-sl5", {{ color: "{AMBER_INK}", fontWeight: 700, duration: 0.2 }}, {t2});',
                        f'tl.to("#s09-l3", {{ color: "{INK}", duration: 0.3, ease: "power2.out" }}, {t3});',
                        f'tl.to("{agents}", {{ scale: 1.35, duration: 0.3, stagger: 0.08, ease: "back.out(2)" }}, {t3});',
                        blur_in("#s09-foot", round(BY[L]["start"] - BY[L]["s0"] + BY[L]["vo"] + 0.5, 3), 0.4)]),
)

# ---------- write scenes ----------
(HERE / "compositions").mkdir(exist_ok=True)
hosts = []
for l in lines:
    sid = "s" + l["id"][:2]
    sc, D = scenes[sid], l["D"]
    (HERE / f"compositions/{sid}.html").write_text(f'''<template>
  <style>{FONTS}{BASE_CSS}{sc["css"]}
  </style>
  <div id="root" data-composition-id="{sid}" data-width="{W}" data-height="{H}">
    <div id="{sid}-stage" class="clip stage" data-start="0" data-duration="{D}">{sc["html"]}
    </div>
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {sc["js"]}
    tl.set({{}}, {{}}, {D});
    window.__timelines["{sid}"] = tl;
  </script>
</template>
''')
    hosts.append(f'      <div id="{sid}" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" data-start="{l["s0"]}" data-duration="{D}" data-track-index="1" data-track-kind="graphics" data-width="{W}" data-height="{H}"></div>')

# ---------- captions ----------
def words_for(l):
    said, timed = l["text"].split(), l["words"]
    if len(timed) == len(said):
        return [dict(text=s, start=w["start"], end=w["end"]) for s, w in zip(said, timed)]
    a, b = timed[0]["start"], timed[-1]["end"]  # counts differ: spread the spoken span by characters
    n = sum(len(s) + 1 for s in said)
    out, c = [], 0
    for s in said:
        s0 = a + (b - a) * c / n
        c += len(s) + 1
        out.append(dict(text=s, start=s0, end=a + (b - a) * c / n))
    return out


groups = []
for l in lines:
    ws, cur = words_for(l), []
    for i, w in enumerate(ws):
        cur.append(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        if nxt is None or w["text"][-1] in ".,?!:" or len(cur) >= 6 or nxt["start"] - w["end"] > 0.2:
            g = dict(start=l["start"] + cur[0]["start"], end=l["start"] + (nxt["start"] if nxt else w["end"] + 0.3),
                     words=[dict(t=x["text"], s=round(l["start"] + x["start"], 3)) for x in cur], line=l["id"])
            if len(cur) <= 2 and groups and groups[-1]["line"] == l["id"] and len(groups[-1]["words"]) + len(cur) <= 8:
                groups[-1]["words"] += g["words"]
                groups[-1]["end"] = g["end"]
            else:
                groups.append(g)
            cur = []
for g in groups:
    g["start"], g["end"] = round(max(0.15, g["start"] - 0.05), 3), round(g["end"], 3)

cap_html, cap_js = [], []
for k, g in enumerate(groups):
    spans = "".join(f'<span class="w" id="cw{k}_{j}">{w["t"]}</span> ' for j, w in enumerate(g["words"]))
    cap_html.append(f'<div id="cg{k}" class="cg"><div class="cg-in">{spans.strip()}</div></div>')
    cap_js.append(f'tl.set("#cg{k}", {{ opacity: 1, visibility: "visible" }}, {g["start"]}); tl.set("#cg{k}", {{ opacity: 0, visibility: "hidden" }}, {g["end"]});')
    for j, w in enumerate(g["words"]):
        cap_js.append(f'tl.fromTo("#cw{k}_{j}", {{ color: "rgba(255,255,255,0.55)" }}, {{ color: "#ffffff", duration: 0.12 }}, {w["s"]});')
(HERE / "compositions/captions.html").write_text(f'''<template>
  <style>{FONTS}
  #root {{ position: absolute; inset: 0; font-family: "Geist", sans-serif; }}
  .cg {{ position: absolute; left: 0; right: 0; bottom: 96px; text-align: center; opacity: 0; visibility: hidden; }}
  .cg-in {{ display: inline-block; max-width: 1500px; padding: 12px 28px 14px; border-radius: 16px; background: rgba(23, 23, 23, 0.88);
    font-size: 42px; font-weight: 500; line-height: 1.25; letter-spacing: -0.01em; color: rgba(255,255,255,0.55); }}
  </style>
  <div id="root" data-composition-id="captions" data-width="{W}" data-height="{H}">
{chr(10).join("    " + c for c in cap_html)}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
{chr(10).join("    " + c for c in cap_js)}
    tl.set({{}}, {{}}, {total});
    window.__timelines["captions"] = tl;
  </script>
</template>
''')

# ---------- root ----------
vo = "\n".join(f'      <audio id="vo{l["id"][:2]}" class="clip" data-start="{l["start"]}" data-duration="{round(l["vo"], 3)}" data-track-index="3" data-volume="1" src="audio/vo/{l["id"]}.wav"></audio>' for l in lines)
MUSIC_IN = 8.0  # seconds into the track, past its quiet intro
(HERE / "index.html").write_text(f'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={W}, height={H}" />
    <title>How a claim moves through the map</title>
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <style>
      html, body {{ margin: 0; width: {W}px; height: {H}px; overflow: hidden; background: {GROUND}; }}
      #root {{ position: relative; width: 100%; height: 100%; overflow: hidden; background: {GROUND}; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{total}" data-width="{W}" data-height="{H}">
{chr(10).join(hosts)}
      <div id="captions" data-composition-id="captions" data-composition-src="compositions/captions.html" data-start="0" data-duration="{total}" data-track-index="2" data-track-kind="captions" data-width="{W}" data-height="{H}" style="z-index: 10"></div>
{vo}
      <audio id="music" class="clip" data-start="0" data-duration="{total}" data-media-start="{MUSIC_IN}" data-track-index="4" data-volume="0.14" data-fade-in="1.5" data-fade-out="3.0" src="audio/music/favorite.mp3"></audio>
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = gsap.timeline({{ paused: true }});
    </script>
  </body>
</html>
''')
print(f"built: {len(lines)} scenes, {len(groups)} caption groups, {total} s")
for l in lines:
    print(f'  {l["id"]:12s} {l["s0"]:6.2f} to {l["s1"]:6.2f}  ({l["D"]} s)')
