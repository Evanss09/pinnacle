# PINNACLE

A one-stop system for tracking and watching the highest level of human competition.
Finals, elimination games, world championships, one-off world-class feats — nothing else.
Most days nothing qualifies. That's correct behavior, not a bug.

**Dashboard:** https://evanss09.github.io/pinnacle/

## Subscribe to the calendars

Both feeds are silent by design: no alarms, no busy-blocking, all times UTC (your calendar client converts automatically).

| Feed | What's in it | URL |
|---|---|---|
| 🔒 Locked | Confirmed finals/eliminations with dates & times | `https://evanss09.github.io/pinnacle/pinnacle-locked.ics` |
| 🟡 Radar | Announced but unscheduled/tentative | `https://evanss09.github.io/pinnacle/pinnacle-radar.ics` |

- **Google Calendar:** Settings → *Add calendar* → *From URL* → paste a URL above.
- **Apple Calendar (Mac/iPhone):** File → *New Calendar Subscription* (or just open `webcal://evanss09.github.io/pinnacle/pinnacle-locked.ics`).

> Google refreshes subscribed feeds on its own schedule (typically every 12–48 h). A just-pushed change not appearing yet is latency, not a bug.

## How it works

```
events.yaml  ──┐
vault.yaml   ──┼──▶  python3 build.py  ──▶  docs/ (index.html + both .ics)
channels.yaml ─┘
```

- `events.yaml` is the single source of truth. Schema + the elimination-only filter rules live in [PINNACLE.md](PINNACLE.md).
- **Event lifecycle:** a locked event stays in `events.yaml` for 7 days after it ends (feeding the dashboard's *Just Ended* section); the vault intake fills its `result:`, appends its highlight to `vault.yaml` (linked via `event_id:`), and prunes it once it's more than 7 days past **and** it has a result plus a vault entry, a `✅ NO HIGHLIGHT` note or a `✅ NOT VAULTED` note (fights). Until then it stays, however old it is.
- `build.py` validates everything, hand-writes the two ICS feeds (RFC 5545 folding, CRLF, zero VALARMs), and bakes the event data into `docs/index.html`.
- `channels.yaml` maps YouTube `@handles` to raw `UC…` channel IDs for the dashboard's live embeds — run `python3 resolve_channels.py` after adding a new handle.

```bash
# setup (once)
python3 -m venv .venv && .venv/bin/pip install pyyaml

# rebuild outputs
.venv/bin/python build.py          # or build.py --check to validate only
```

Dashboard tip: append `?now=2026-07-19T19:30:00Z` to the URL to preview what the page looks like at any moment (e.g. mid-final).

## Refresh workflow

> **Run these by hand.** The cloud routines that used to run them no longer exist (found 2026-12-09). Paste a prompt into a Claude Code session in this folder. The Channel refreshes itself every hour and does not need them.

**Vault intake (after an event ends):**

> Run the Pinnacle vault intake. An event leaves `events.yaml` only after its highlight is in the Vault or it is marked as having none.
>
> 1. **List** every locked event that ended more than 12 hours ago, however long ago. If there are none, reply "Nothing ended — no changes" and stop.
> 2. **Result.** For each one with no `result:`, web-search it and fill it in (short form, e.g. "Spain 1-0 Argentina"). Keep the `# source:` comment convention.
> 3. **Highlight.** For each one with no vault.yaml entry carrying its `event_id`, and no `✅ NO HIGHLIGHT` or `✅ NOT VAULTED` note:
>    - **Boxing and UFC** stay out of the Vault (Brad, 2026-12-09). Don't look for a video. Write `# ✅ NOT VAULTED <date>: fights stay out of the Vault — free to prune` above the event.
>    - **Everything else:** find the single best highlight, official channel preferred, and run both checks:
>      - Title and channel: `curl "https://www.youtube.com/oembed?url=<VIDEO_URL>&format=json"` returns JSON with a matching title and author.
>      - Length: `curl -s "https://www.youtube.com/watch?v=<ID>" | grep -o '"lengthSeconds":"[0-9]*"' | head -1`. Always record it in the entry's `# oembed title:` comment. Under about 4 minutes is a judgment call, not a reject. A single-effort moment (a goal, a vault, a launch catch) is legitimately short: the vault holds 10 s, 51 s and 208 s entries, and IFSC and Diamond League uploads often run 60-180 s. A multi-hour event cut to under 4 minutes is a teaser, so reject it and keep looking.
>    - **It passes:** append a vault.yaml entry with id, title, subject, date (the event date), category copied from the event, video_url, one_liner, event_id (the event's id) and verified (today).
>    - **There is a candidate but the check itself failed** (network block, tool error): write `# ⚠️ HOLD <date>:` above the event with what failed, the candidate URL and "do not prune". Update an existing HOLD comment in place, never add a second. Report it under "⚠️ VERIFICATION BLOCKED" at the top of the summary.
>    - **No official free highlight seems to exist:** first prove the checker works with a control: `curl -s -o /dev/null -w "%{http_code}" "https://www.youtube.com/oembed?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3Dk-XgKRJUEgQ&format=json"`. If it returns 200, and the event ended more than 7 days ago, write `# ✅ NO HIGHLIGHT <date>: searched with working egress (control oEmbed k-XgKRJUEgQ = 200), no official free highlight exists — free to prune`. If the event is newer than that, leave it for the next run, since the video may not be up yet. If the control fails, it is a HOLD.
> 4. **Prune.** Delete an event only if it ended more than 7 days ago AND it has a `result:` AND it has a matching vault.yaml entry, a `✅ NO HIGHLIGHT` note or a `✅ NOT VAULTED` note. Everything else stays, whatever its age. Delete its leading comment block with it: only the contiguous comment lines directly above its `- id:`, stopping at the first blank line. Never delete a `# ==== category ====` banner.
> 5. **Finish.** Run build.py and fix any validation errors. Show Brad which events would be deleted and why. After he agrees, commit ("vault intake: ...") and push. Summarize in up to 5 bullets.

**Weekly refresh (~10 min):**

> Run the Pinnacle weekly refresh: (1) Verify every locked event in events.yaml in the next 21 days — confirm date/time/UTC and watch links via web search; fix drift. (2) Check active playoff/knockout series in tracked leagues; add newly-confirmed elimination games per the rules in PINNACLE.md §5; remove events that were cancelled or can no longer occur — but keep every locked event that has already finished (only the vault intake prunes those). (3) Promote any radar items that now have confirmed dates. For a radar item whose window has passed: if it happened, lock it with its real dates so the intake picks it up; if it slipped, update the window; if it was cancelled, remove it. (4) Run the vault intake above on every locked event that has ended, then sweep held events — `grep -niE "⚠|\b(hold|held)\b" events.yaml` (tolerant on purpose: the 08-17 routine wrote "HELD", which a plain "⚠️ HOLD" or "-i hold" search misses; a ✅ anywhere in the comment block means handled) — and for each real one verify the held candidate → vault it → REPLACE the whole ⚠️ HOLD block with a ✅ HOLD RESOLVED note. If verification still fails, say so at the top of the summary and leave the hold in place. (5) Run build.py. Show Brad any events to be deleted, and commit and push after he agrees. Summarize changes in 5 bullets.

**Monthly deep scan (~20 min):**

> Run the Pinnacle monthly scan: everything in the weekly refresh, plus (1) search for newly announced one-off feats and specials — free solo projects, record attempts (marathon, altitude, depth, speed), first-of-kind rocket missions, big-wave green lights, exhibition matches between world #1s; add qualifying items to radar. (2) Verify next-quarter dates for all recurring events in PINNACLE.md §5's master list. (3) Sanity-check all YouTube channel IDs in channels.yaml still resolve. (4) Ask Brad (in the summary) about any borderline new event before adding it.
