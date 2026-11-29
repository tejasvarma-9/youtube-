# Testing what works: one change per video

Written 2026-11-29 from the niche research prompt's "pilot validation" and "compare against relevant context" rules, adapted to Who Pays Who, which already has published videos.

## The rule

Change ONE thing per video, and compare it with **this channel's own median**, not with a number from the internet. Universal targets like "5% CTR" or "50% retention" mean nothing across channels, topics and ages. Your own median does.

Two cautions:
- **A median of three videos is weak.** Until about five videos are public, treat the "median" as a rough middle, and use the reference channels' last 10 videos (vidIQ, channel videos) as extra context, never as a target.
- **Three videos show a direction, not proof.** One lucky thumbnail or one news event can move a single video by several times. Repeat a result before you rebuild the channel around it.

## What to record (YouTube Studio, same ages for every video)

At 48 hours and again at 7 days, for each video:
- Impressions and impressions click-through rate (CTR)
- Average view duration and average percentage viewed
- Audience retention at 30 seconds and at the halfway mark
- Traffic sources (browse, suggested, search) and the new-viewer share
- Subscribers gained

Write them in `notes/video-results.md`, one block per video, with the one thing that changed. Compare each number with your median at the same age.

## The next three videos

| # | Video | The one thing it tests | How to read it |
|---|---|---|---|
| 1 | Who Gets Rich When a $1.5 Trillion AI Company Goes Public? | **Topic and title:** a named current event with the company left out of the title (vidIQ title score 95), on a channel whose stock-market video got its views from browse and suggested, not search | CTR and 48-hour views against your median. Search is not expected to carry it |
| 2 | The next video, written with the retention rules | **Script:** the new retention rules (open loop at all times, a real change at the halfway mark, no recap, end fast), with title and thumbnail made the same way as before | Retention at 30 seconds, at the halfway mark and average percentage viewed. If CTR is similar to your median but retention is higher, the script change is working |
| 3 | A later video | **Thumbnail look:** `THUMB_LOOK=scene` against your usual classic look, same topic type, same title style | CTR only. Retention should not move |

## Reading a weak result

- **Low CTR, normal retention:** the packaging (title, thumbnail) is the problem. Change one of them first; YouTube lets you swap the thumbnail and title after publishing.
- **Normal CTR, retention drops in the first 30 seconds:** the opening is the problem (hook, question, welcome line).
- **Normal CTR, retention drops near the halfway mark:** the middle is the problem. This is what the halfway-change rule targets.
- **Normal CTR and retention but few impressions:** the topic or audience is the problem, not the video.
- **Reconsider the topic type** only after three videos of that type all land below your median on impressions, after you have tried new packaging.

## Not built

A `stats` command that reads Studio exports and fills `notes/video-results.md` is not built. Ask for it when you have a few videos recorded by hand.
