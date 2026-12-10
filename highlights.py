#!/usr/bin/env python3
"""Programme THE CHANNEL: YouTube channel feeds -> reel.json.

No API key and no AI: public RSS feeds, the rules in reel.yaml, and YouTube's oEmbed endpoint
to prove each clip is allowed to play off YouTube. Runs hourly in GitHub Actions
(.github/workflows/reel.yml) or by hand:

    python3 highlights.py [--prev reel.json] [--out docs/reel.json]

YouTube's feeds only list the 15 newest uploads, so clips already in --prev stay in rotation
until their channel's max_age, even after they scroll off the feed.
"""

import argparse
import concurrent.futures as cf
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
LENGTHS_PER_RUN = 12
NOW = datetime.now(timezone.utc)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def get(url):
    """(status, body). Never raises: one dead feed must not take the channel off air."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


def age_days(stamp):
    return (NOW - datetime.fromisoformat(stamp)).total_seconds() / 86400


def read_feed(ch):
    status, body = get(f"https://www.youtube.com/feeds/videos.xml?channel_id={ch['id']}")
    if status != 200:
        return ch, None
    out = []
    for e in body.split("<entry>")[1:]:
        def g(p):
            m = re.search(p, e)
            return html.unescape(m.group(1)) if m else ""
        vid, title, pub = g(r"<yt:videoId>([\w-]{11})<"), g(r"<title>(.*?)</title>"), g(r"<published>(.*?)<")
        if vid and title and pub and "/shorts/" not in e:
            out.append({"id": vid, "title": title, "published": pub})
    return ch, out


def archive(title, published):
    """True for an old event re-uploaded now ("Australian Open 2011 Quarterfinal", posted today).
    Highlights means what just happened; the Vault is where the old ones live."""
    years = re.findall(r"\b(?:19|20)\d\d\b", title)
    years += ["20" + y for y in re.findall(r"\b20\d\d[/-](\d\d)\b", title)]     # "2026-27 season" is both
    return bool(years) and published[:4] not in years


def wanted(ch, title, published, skip_always):
    if archive(title, published):
        return False
    if skip_always.search(title) or not re.search(ch["want"], title, re.I):
        return False
    return not (ch.get("skip") and re.search(ch["skip"], title, re.I))


def embeddable(vid):
    """True / False, or None = no clear answer, ask again next run."""
    watch = urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}", safe="")
    status, _ = get(f"https://www.youtube.com/oembed?url={watch}&format=json")
    if status == 200:
        return True
    return False if status in (400, 401, 403, 404) else None


def read_lengths(ids, checked):
    """Fill in clip lengths from the watch page, gently.

    YouTube throttles this after a burst (seen 2026-12-09), so: one at a time, a few per run,
    stop after two misses. Until a length is known the clip airs on its title alone; the player
    skips it if it runs past MAX_PLAY (template.html) or never starts.
    """
    misses = 0
    for vid in ids[:LENGTHS_PER_RUN]:
        _, page = get(f"https://www.youtube.com/watch?v={vid}")
        m = re.search(r'"lengthSeconds":"(\d+)"', page)
        if not m:
            misses += 1
            if misses == 2:
                return
            continue
        # live or not yet aired: off for now, asked again tomorrow
        if m.group(1) == "0" or re.search(r'"(?:isLiveNow|isUpcoming)":true|"playableInEmbed":false', page):
            checked[vid]["ok"] = False
        else:
            checked[vid]["seconds"] = int(m.group(1))
        time.sleep(1)


def check(ids, checked):
    """A refusal is only believed for a day, and not at all if YouTube is refusing nearly
    everything: that is a throttle, not a verdict on the clips."""
    today = NOW.strftime("%Y-%m-%d")
    todo = [i for i in ids if i not in checked or (not checked[i]["ok"] and checked[i].get("on") != today)]
    with cf.ThreadPoolExecutor(4) as ex:
        got = dict(zip(todo, ex.map(embeddable, todo)))
    no = sum(v is False for v in got.values())
    throttled = no >= 5 and no > len(got) / 2
    for vid, ok in got.items():
        if ok or (ok is False and not throttled):
            checked[vid] = {"ok": ok, "seconds": (checked.get(vid) or {}).get("seconds"), "on": today}


def programme(clips, vault):
    """Order the rotation: freshest first (stretched by weight), never the same channel or
    sport twice running if there is any alternative, with a Vault classic every sixth slot."""
    # +1.5 days so weight still counts between two clips that both landed this morning
    marquee = iter(sorted((c for c in clips if c["marquee"]), key=lambda c: c["published"], reverse=True))
    pool = sorted((c for c in clips if not c["marquee"]), key=lambda c: (age_days(c["published"]) + 1.5) / c["weight"] ** 2)
    out = []
    while pool:
        recent_ch = {c["channel"] for c in out[-3:]}
        last_cat = out[-1]["category"] if out else None
        window = pool[:14]                        # look ahead, but never bury something fresh
        pick = (next((c for c in window if c["channel"] not in recent_ch and c["category"] != last_cat), None)
                or next((c for c in window if c["channel"] not in recent_ch), None) or pool[0])
        pool.remove(pick)
        out.append(pick)
    # the classics rotate daily, so the filler is not the same ten clips every morning
    shift = NOW.timetuple().tm_yday % max(1, len(vault))
    classics = iter(vault[shift:] + vault[:shift])
    mixed = []
    for i, c in enumerate(out, 1):
        mixed.append(c)
        if i % 8 == 2:                            # rocket footage: third on air, then every eighth
            m = next(marquee, None)
            if m:
                mixed.append(m)
        if i % 5 == 0:
            v = next(classics, None)
            if v:
                mixed.append(v)
    return mixed + list(marquee)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prev", default=str(ROOT / "docs/reel.json"))
    ap.add_argument("--out", default=str(ROOT / "docs/reel.json"))
    args = ap.parse_args()

    cfg = yaml.safe_load((ROOT / "reel.yaml").read_text())
    skip_always = re.compile(re.sub(r"\|\s+", "|", cfg["skip_always"]), re.I)
    channels = [{**cfg["defaults"], **c} for c in cfg["channels"]]
    by_name = {c["name"]: c for c in channels}
    max_s, min_s = cfg["max_minutes"] * 60, cfg["min_seconds"]

    prev = {}
    if Path(args.prev).exists():
        prev = json.loads(Path(args.prev).read_text())
    checked = prev.get("checked", {})             # id -> inspect() verdict, so each clip is asked about once
    found = {c["id"]: c for c in prev.get("clips", []) if c.get("channel") in by_name and not c.get("classic")}

    dead = []
    with cf.ThreadPoolExecutor(6) as ex:
        for ch, entries in ex.map(read_feed, channels):
            if entries is None:
                dead.append(ch["name"])
                continue
            for e in entries:
                found[e["id"]] = {**e, "channel": ch["name"]}
    if len(dead) > len(channels) / 2:
        return print(f"SKIPPED: {len(dead)}/{len(channels)} feeds unreachable; leaving the last reel on air")

    # re-apply every rule to everything, so an edit to reel.yaml takes effect on the next run
    kept = []
    for name, ch in by_name.items():
        mine = [c for c in found.values() if c["channel"] == name
                and 0 <= age_days(c["published"]) <= ch["max_age"] and wanted(ch, c["title"], c["published"], skip_always)]
        mine.sort(key=lambda c: c["published"], reverse=True)
        kept += mine[:ch["cap"] * 3]              # some will fail the checks

    vault = []
    for v in yaml.safe_load((ROOT / "vault.yaml").read_text()):
        m = re.search(r"[?&]v=([\w-]{11})", v["video_url"])
        if m:
            vault.append({"id": m.group(1), "title": v["title"], "published": str(v["date"]), "line": v["one_liner"],
                          "channel": "The Vault", "category": v["category"], "classic": True})

    ids = [c["id"] for c in kept + vault]
    check(ids, checked)
    read_lengths([i for i in ids if i in checked and checked[i]["ok"] and checked[i]["seconds"] is None], checked)

    # kept even when off air, so a too-long classic is not looked up afresh every hour
    clips, per = [], {}
    for c in kept:
        ch, v = by_name[c["channel"]], checked.get(c["id"])
        if not v or not v["ok"] or per.get(c["channel"], 0) >= ch["cap"]:
            continue
        if v["seconds"] is not None and not min_s <= v["seconds"] <= max_s:
            continue
        per[c["channel"]] = per.get(c["channel"], 0) + 1
        clips.append({"id": c["id"], "title": c["title"], "published": c["published"], "channel": c["channel"],
                      "category": ch["category"], "weight": ch["weight"], "marquee": ch["marquee"], "seconds": v["seconds"]})

    # classics obey the same length limit; several Vault links are full broadcasts
    vault = [{**v, "seconds": checked[v["id"]]["seconds"]} for v in vault
             if checked.get(v["id"], {}).get("ok") and min_s <= (checked[v["id"]]["seconds"] or min_s) <= max_s]

    live_ids = set(ids)
    reel = {"updated": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "clips": programme(clips, vault),
            "checked": {k: v for k, v in sorted(checked.items()) if k in live_ids}}
    if not clips:
        return print("SKIPPED: no clips survived; leaving the last reel on air")
    Path(args.out).write_text(json.dumps(reel, ensure_ascii=False, indent=0) + "\n")

    secs = sum(c["seconds"] or 300 for c in reel["clips"])
    unknown = sum(c["seconds"] is None for c in reel["clips"])
    print(f"OK: {len(clips)} clips + {len(reel['clips']) - len(clips)} classics, about {secs / 3600:.1f}h, "
          f"{unknown} of unknown length; dead feeds: {', '.join(dead) or 'none'}")
    for c in reel["clips"]:
        print(f"  {c['published'][:10]} {c['category'][:5]:5} {str(c['seconds']):>5} {c['channel'][:16]:16} {c['title'][:80]}")


if __name__ == "__main__":
    main()
