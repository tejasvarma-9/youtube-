# Who Pays Who: video pipeline

Turns a topic into a finished, fact-checked video for [@WhoPaysWhoOfficial](https://www.youtube.com/@WhoPaysWhoOfficial), plus a review package. Nothing is uploaded: Tejas watches every video and approves it first. The uploader is planned in [docs/UPLOADER_PLAN.md](docs/UPLOADER_PLAN.md) and not built yet.

Everything runs on your Mac. The channel's voice, structure and visual rules live in [voice.md](voice.md).

## Every new video, in order

Do these steps in this order. Paste one line at a time in Terminal. Replace `<slug>` with the name the pipeline prints (for example `how-costco-makes-money`).

**Step 1. Get ready (2 minutes)**

```bash
cd ~/who-pays-who
source .venv/bin/activate
git pull
pip install -r requirements.txt
python -m pipeline doctor
```

`doctor` should end with "Everything is set up." A line starting with `!` is a note, not a problem. A line starting with `✗` must be fixed first.

**Step 2. Pick the business and one insight**

The insight (`--angle`) is the one idea that makes the video yours. It must be something the numbers show. "Fees are about half of operating profit" is fine. "The card is the profit" is not, because it overstates. Claims in the angle, the title and the thumbnail text must all be safe to say out loud.

Every Sunday the topic scout posts three ideas in the project, each with a checked angle and the exact command to paste (see `docs/TOPIC_SCOUT.md`). Reply with the number you want, or use your own topic.

**Step 3. Make the video with one command (mostly waiting)**

```bash
python -m pipeline auto "How <business> makes money" --angle "<your insight>"
```

This is the producer. It writes the script, fact-checks it and fixes what the fact-check flags (up to 3 rounds), then makes the voice, pictures, video, title, description and thumbnail, and finally runs the quality check. If it stops, read the line that starts with `STOPPED:`:

- Fact-check still failing after 3 rounds: read `out/<slug>/factcheck.md`, then `python -m pipeline revise <slug> --notes my-notes.txt`, then run the same `auto` command again.
- Voice quota used up, or a Claude login error: run the same `auto` command again later, or run `claude` and then `/login` first. Finished steps are skipped, nothing is lost.

Replace everything in `<...>` and the quotes with a real business and a real insight. The command refuses the README's own placeholders ("How X makes money", "...").

The step-by-step commands (`new`, then `run <slug>`) still work if you prefer them.

**Step 3b. Check the script with vidIQ before recording (do this for every video)**

`auto` does not pause: once the fact-check passes it goes straight on to record the voice, and a script change after that means paying for the recording again. So to put the vidIQ check before the voice, make the script first and stop:

```bash
python -m pipeline new "Who Really Pays for <thing>?" --slug <slug> --angle "<insight>" --notes "$(cat notes/<notes-file>.md)"
python -m pipeline script <slug>
python -m pipeline factcheck <slug>
```

If the fact-check fails, fix `out/<slug>/script.txt` and `facts.txt` by hand, or run `python -m pipeline revise <slug>`, then run `factcheck` again. When it passes, open `out/<slug>/script.txt` and:

1. Paste the script into vidIQ (AI Coach) and ask for the title options. Prefer a title vidIQ scores well **only if it is still accurate**: no "profit" for operating income, no "free users paid nothing" if ads pay for them, nothing the fact list does not support. The title, thumbnail text and description opening are all checked against the fact list by the quality check.
2. Do **not** add `[VISUAL]` or any other bracketed note to `script.txt`. The voice reads that file aloud, and the pictures are drawn from it automatically. To change a picture, edit that shot's `scene` and `prompt` in `out/<slug>/shots.json` after the `shots` stage.
3. Length is measured by the pipeline at about 180 words a minute (1,650 to 1,950 words is about 10 minutes). Ignore a coach's minute estimate if it disagrees.
4. Any new sentence or claim you add because of the coach needs its own line in `facts.txt` and a fresh `python -m pipeline factcheck <slug>`.
5. Put the title you pick into `out/<slug>/metadata.json` after the metadata stage runs (edit `"title"`), or tell Claude which one you chose.

Then record everything: `python -m pipeline run <slug>`.

**Step 4. Read the quality check, then watch it**

```bash
open out/<slug>/qc.md
open out/<slug>/review/REVIEW.md
open out/<slug>/video.mp4
```

The quality check runs on its own at the end of `auto`. It listens to the finished video again and flags caption lines more than half a second off the voice, words the voice skipped or garbled, loudness, long silences, black frames and soft pictures. Claude also looks at every picture and the thumbnail (garbled text, real logos or people, wrong style) and checks the title, thumbnail text and description opening against the fact list. "Must fix" items block `approve`. To re-run it after a fix: `python -m pipeline qc <slug>`.

Then check yourself:

- Does the script open on "you" and a surprising number, ask its question within about 30 seconds, never say the channel name until the last line, and end with one like-and-subscribe line? (The rule check enforces this.)
- Do the captions match the voice? Do the pictures look sharp?
- Does the thumbnail text claim only what the numbers show (the quality check also checks this)? To change it, edit `"thumbnail_text"` in `out/<slug>/metadata.json`, then run `python -m pipeline thumbnail <slug>`. To change the description opening, edit `"description_intro"` there and run `python -m pipeline metadata <slug>`. Your edits survive rebuilds as long as the script is unchanged; delete `metadata.json` to have Claude write fresh ones.

**Step 5. Approve**

```bash
python -m pipeline approve <slug>
```

`approve` refuses if the quality check failed or hasn't run on this exact video. If you've checked a flagged problem yourself and it's fine, `python -m pipeline approve <slug> --force`.

**Step 6. Upload by hand in YouTube Studio**

The upload steps are in the section "Upload to YouTube, step by step" below. Always save as Private first, check it on your phone, then make it Public.

## 1. One-time setup

```bash
git clone -b claude/video-pipeline-jnnk29 https://github.com/tejasvarma-9/youtube-.git ~/who-pays-who
cd ~/who-pays-who
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

ffmpeg and Claude Code are already on your Mac. Check that everything is ready:

```bash
python -m pipeline doctor
```

Homebrew's regular ffmpeg can't draw captions onto the video. The pipeline still works without that: you get `captions.srt` but no on-screen captions, and `doctor` shows a `!` note instead of an error. To burn captions in, install the full build (it is large, and the pipeline finds it automatically), then re-run the assembly:

```bash
brew install ffmpeg-full
python -m pipeline run <video> --from assemble
```

### Sharper images (free, optional)

The image model only makes 1K pictures, smaller than the 1920x1080 video, so frames look a little soft on a laptop. Real-ESRGAN, a free upscaler (BSD license) that suits flat 2D drawings, doubles each picture on your Mac before the video is built. Install it once, from the `who-pays-who` folder:

```bash
mkdir -p tools/realesrgan
curl -L -o tools/realesrgan.zip https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-macos.zip
unzip -o tools/realesrgan.zip -d tools/realesrgan && rm tools/realesrgan.zip
chmod +x tools/realesrgan/realesrgan-ncnn-vulkan
xattr -dr com.apple.quarantine tools/realesrgan
python -m pipeline doctor
```

`doctor` stops showing the upscaler note once it's found. The assembly then upscales each new picture (cached in `images/upscaled/`, a few minutes per video). If the upscaler ever fails, the video is still made from the original pictures and the log says so.

### Captions in sync with the voice

The voice model returns audio without timestamps, so caption timing used to be estimated and could drift in places. `pip install -r requirements.txt` now also installs faster-whisper, a small speech recognizer that runs on your Mac for free. After each voiceover it listens to the audio and times every caption line to the moment its words are spoken. The first run downloads its model (about 150 MB). If it isn't installed or doesn't match the script well, the old timing is used and the log says so.

To fix the timing of a video that's already made, without making new audio or pictures:

```bash
python -m pipeline align <video>
python -m pipeline run <video> --from assemble
```

## 2. The Google key (do this once, never paste it in chat)

One key covers images and the voiceover.

1. Go to https://aistudio.google.com/apikey. Under **Projects** choose **Create a new project** and name it `who-pays-who`, then **Create API key** and pick that project.
2. Set up billing for that project from the AI Studio **Projects** page. Prepaid credits work: they pay for both images and voice, and the balance is a hard spending cap. Turn **auto-reload** off. About 1,000 rupees covers roughly the first month.
3. Open the `.env` file and paste the key after `GOOGLE_API_KEY=`:

```bash
open -e .env
```

Prepaid Gemini credits only pay for the Gemini API, not for other Google Cloud services. That is why the voice defaults to the Gemini voice model. To use Google Cloud's Chirp 3 HD voice instead, set `TTS_PROVIDER=chirp` in `.env`, turn on Cloud Text-to-Speech, and link a regular Google Cloud billing account.

## 3. Try it with no keys

This runs every stage on placeholders (silent audio, text cards instead of images) to show that the plumbing works:

```bash
python -m pipeline --stub new "How vending machines make money" --run
open out/how-vending-machines-make-money/review/REVIEW.md
```

## 4. Pick the style frames (once)

```bash
python -m pipeline style-frames
open assets/style-refs/candidates
```

Move the 2 or 3 frames you like into `assets/style-refs/` and commit them. Every image request sends them along, so all images share one look. This costs about $0.14.

## 4b. Choose the narrator voice (once)

```bash
python -m pipeline voice-test
open out/voice-samples
```

Play the five samples. Put the winner in `.env` as `GEMINI_TTS_VOICE=Orus` (or whichever you chose). This costs about a cent. Listen for numbers read correctly: "$1,500 to $3,000" and "10% to 20%".

### More lively delivery (optional)

The first video used "a calm, confident ... voice at a steady pace", which sounded slow and flat. The default is now the upbeat, quick "energetic" style. To compare other styles in your chosen voice (about 3 cents):

```bash
python -m pipeline style-test
open out/voice-samples
```

Play `style-current`, `style-engaged` and `style-energetic`. To use one, copy its wording from `STYLE_PRESETS` in `pipeline/s3_voiceover.py` after `GEMINI_TTS_STYLE=` in `.env`. Existing videos keep their old audio; new videos use the new style.

## 5. Make a video

```bash
python -m pipeline new "How Costco makes money" --angle "About half of Costco's operating profit is membership fees, so shoppers pay for the low prices before they buy anything"
python -m pipeline run how-costco-makes-money
```

`--angle` is the one original insight that keeps the channel clear of YouTube's "inauthentic content" rule. Leave it out and the writer has to find one. Only claim what the numbers show: an angle that overstates them makes the writer overstate too, and the fact-check will fail it.

If the run stops at the fact-check, let Claude fix what it flagged. This rewrites only the flagged sentences, then fact-checks again:

```bash
python -m pipeline revise how-costco-makes-money
open out/how-costco-makes-money/changes.md
python -m pipeline run how-costco-makes-money
```

`changes.md` lists every change. The previous version is kept in `raw/v1/`. After a revision the fact-check only re-checks the facts and sentences that changed; add `--full` to `factcheck` to check everything again.

**Independent audit.** Once the normal fact-check is clean, a second Claude reads only the script (never the writer's fact list or sources), finds the primary source for each figure itself, and also checks that parts add up to totals, that the hook and the body don't contradict each other, that the worked examples' arithmetic is right, and that nothing is stated more strongly than its source. Mismatches block the video and go back to the writer in the same way as any fact-check failure; figures it simply couldn't find are listed as UNVERIFIED and don't block. It runs once per version of the script, so after you edit `script.txt` the next `factcheck` audits again (a few extra minutes). The result is in the "Independent audit" section of `factcheck.md`.

To make your own edits through the writer (or apply someone's review), put the notes in a text file and pass it:

```bash
python -m pipeline revise how-costco-makes-money --notes my-notes.txt
```

If it still fails, run `revise` once more, or fix `script.txt` and `facts.txt` yourself and run `python -m pipeline factcheck how-costco-makes-money`.

If the quality check says the voice skipped or garbled a sentence, re-record just that part (use a few words from the sentence):

```bash
python -m pipeline redo-voice how-costco-makes-money "a way to fail"
python -m pipeline voice how-costco-makes-money
python -m pipeline run how-costco-makes-money --from assemble
```

Don't use `--from voice` for this: it would also write a new shot list, and the pictures you already have would no longer match it.

To change one image, edit its `scene` in `shots.json`, delete `images/shot_NNN.png`, then:

```bash
python -m pipeline run how-costco-makes-money --from images
```

**One fixed place per video.** When a video keeps returning to one physical place (the warehouse, the hotel lobby, a bank branch), the shot writer also writes one `setting` (layout, two or three fixed props, lighting; no people, no words, no colour) and marks each shot set in that place with `"place": true`. The setting is saved to `out/<slug>/setting.txt` and `shots.json`, and added to the picture request of only those shots, so the room stops changing between pictures. Shots about a number, a money flow or a comparison get none. To control it yourself, edit `setting.txt` and run `python -m pipeline shots <slug>`, or put `"setting"` in `brief.json` (it wins over the file). Delete `setting.txt` to have a new one written. Videos built before this have no setting and are drawn as before.

## 6. Review and approve

```bash
open out/how-costco-makes-money/review/REVIEW.md
python -m pipeline approve how-costco-makes-money
```

Approving records a fingerprint of the exact video, thumbnail and description you watched. Nothing is uploaded.

```bash
python -m pipeline status
```

## Upload to YouTube, step by step

The pipeline does not upload for you. Videos uploaded through YouTube's API from an unverified project are locked private permanently and cannot be appealed, so upload by hand until the project passes YouTube's API audit.

**Once only:** verify the channel's phone number at https://www.youtube.com/verify. Without it, custom thumbnails and links in descriptions are locked.

For each video:

1. In Terminal: `open out/<slug>`. You need `video.mp4`, `thumbnail.png`, `description.txt` and `metadata.json`.
2. Open https://studio.youtube.com, signed in as Who Pays Who. Click **Create**, then **Upload videos**, and drag in `video.mp4`.
3. **Title:** copy the `"title"` line from `metadata.json` (open it with TextEdit). Use a plain apostrophe.
4. **Description:** paste all of `description.txt`. It already has the intro, chapters and sources.
5. **Thumbnail:** click **Upload file** and pick `thumbnail.png`. Check that it shows the new text, not an old one.
6. **Audience:** choose "No, it's not made for kids".
7. Click **Show more**, set the category to **Education**. Do not upload `captions.srt` (the captions are already in the video).
8. **Altered content:** choose **No**. The narrator is a synthetic voice but doesn't pretend to be a real person, and the pictures are illustrations. If a scene ever looks like realistic footage of a real person or event, choose Yes.
9. On **Video elements**, skip subtitles. Click **End screen**, choose a template with one video, set it to **Choose specific video**, and pick the video the script names in its last paragraph. Give it the last 15 to 20 seconds. Then click **Next** through Checks. (Costco and Netflix had no end screen, so 0% of viewers clicked on to another video.)
10. **Visibility:** choose **Private** and click **Save**.
11. Watch it on your phone in the YouTube app: the sound, the captions, the chapters on the timeline and the thumbnail.
12. In Studio, open **Content**, click the Private lock on that row, choose **Public** (or **Schedule**), and save.
13. Open the video link in a private browser window to confirm it plays when signed out.

To replace a video that is already public, delete it in Studio and upload the new file. The old link stops working, so upload the new one as Private first and make it Public after checking.

## Shorts (optional, from a finished video)

Shorts are a separate command with their own folder. They never touch the full video's files.

```bash
python -m pipeline shorts <slug>                 # 3 Shorts (choose with --count 2, 3 or 4)
python -m pipeline shorts <slug> --plan-only     # only choose them, so you can read the plan first
python -m pipeline shorts <slug> --replan        # choose again
python -m pipeline shorts <slug> --only 2        # rebuild just Short 2
```

- **What a Short is:** sentences taken word for word from the approved script, in order, cut from the existing voiceover, over the video's own pictures in a vertical 1080x1920 frame. A short line of text sits above the picture for the whole Short (the "text hook": it sets up the question the narration answers), with big word-by-word captions below. 20 to 58 seconds each. No end card and no "watch the full video" line: Shorts that work as trailers stop being shown.
- **The text check:** before anything is built, a separate Claude check that did not write them reads each Short's on-screen line, title and description against its narration and the full script. It passes them, rewrites them (and checks the rewrite again), or rejects the Short. A rejected Short is not built; REVIEW.md says why. If you edit a line in `shorts/plan.json` by hand, the next run checks it again.
- **Why it's safe:** no new narration is written, so the fact-check carries over. The command refuses to run until the full video's fact-check has passed. The on-screen line, title and description may only use numbers that are in the Short's own sentences.
- **Cost:** nothing extra. Claude's choice and the text check use your Claude plan; no new voice or pictures are made.
- **Shorts come from the middle of the video.** The picker may not use sentences from the first 30 seconds (`SHORT_SKIP_OPENING_S` in `config.py`), so the full video's opening is still new to anyone who taps through from a Short. Hotel video retention showed returning viewers leaving the full video about twice as fast in its first 16 seconds, which fits (but does not prove) people hearing the opening twice. Compare returning-viewer retention on the next full videos before treating this as settled.
- **Output:** `out/<slug>/shorts/REVIEW.md` lists each Short with its on-screen line, the text check's verdict, its narration and quality check. Each `short_N/` folder has `short.mp4`, `description.txt` (with sources, disclaimer and #shorts) and `metadata.json` (title, tags). Only upload Shorts that REVIEW.md marks PASS.
- **You don't have to publish them all.** Watch them and pick, and post them a few days apart. If a Short uses a picture the full video's quality check flagged, REVIEW.md says so.
- **Upload:** Studio, Create, Upload videos, drag in `short.mp4` (YouTube treats a vertical video under 3 minutes as a Short). Title from `metadata.json`, description from `description.txt`, not made for kids, altered content No. Under **Related video**, pick the full video so viewers can tap through to it.

## The crew (one command, ending in a GO / NO-GO recommendation)

```bash
python -m pipeline crew                                   # topic scout first: it proposes 3 to 5 topics, you pick one
python -m pipeline crew --pick-top                        # take the scout's first topic
python -m pipeline crew --topic "How X makes money" --angle "..."   # skip the scout
python -m pipeline crew --slug <slug>                     # resume: finished agents skip themselves
python -m pipeline crew --slug <slug> --from-agent images # run that agent and every later one again
python -m pipeline crew ... --yes                         # don't ask before spending (the estimate is still printed)
python -m pipeline shorts-results <slug> <n>              # 48 hours after a Short goes up: record how it did
```

Seven agents run in order. Each writes `out/<slug>/agents/<agent>.md` (what it checked, what it fixed, what it could not fix) and a `.json` copy for the overseer.

| Agent | What it does | Retries |
|---|---|---|
| topic_scout (new) | 3 to 5 topics, each with demand seen on the web, one angle and at least 3 primary sources. Skips topics already in `out/`. Lists go to `out/_crew/`. Web search only (no vidIQ). | 1 re-ask |
| script_factcheck | script, then fact-check with the independent audit; a failed check is revised | 3 revisions |
| voice_captions | voice, then a speech recognizer listens: caption lines far off the voice and runs of words it never heard (garbled or skipped speech) get those lines re-recorded | 2 |
| images | shot list and pictures, then Claude looks at every picture; pictures with a serious problem are moved aside and redrawn, with the problem added to their scene | 2 |
| packaging | assemble, metadata, thumbnail, the full quality check and the review package; fixes the quality check gives for the title, thumbnail text or description are applied, then it checks again | 2 rounds |
| shorts | the Shorts command, plus: a REJECTED Short is chosen again with the reviewer's reasons (never reusing another Short's sentences or its own rejected ones), then a Short QC (20 to 58 s, captions incl. the spoken question vs what is heard, loudness, the on-screen text fitting, and a frame sheet Claude checks for cut-off pictures and unreadable text), one rebuild at most, and `shorts/short_N/upload.md` | 2 re-picks, 1 rebuild |
| overseer (new) | a fresh Claude call that saw none of the above reads every report, re-checks the 3 to 5 riskiest claims at their sources, and writes `agents/VERDICT.md`: GO or NO-GO for the full video and for each Short, with exact fixes | none |

- **Nobody approves but you.** No agent runs `approve`, uploads or posts. The overseer only recommends. Some things are never GO whatever it says: a stub run, a failed fact-check or quality check, a claim it found overstated at its source, a Short that was not built or failed its QC, or any Short while the full video is NO-GO.
- **Nothing is deleted.** Anything an agent replaces (a picture, a recording, metadata.json, a rejected Short's file) moves to `out/<slug>/_replaced_<date>/` under the same path.
- **Money:** before anything that costs money, the crew prints what it will spend now and the most extra if every retry is used, and asks. With no one to ask it stops unless you gave `--yes`. Claude steps use your Claude plan.
- **When an agent can't fix something** the crew stops there, says what is wrong and how to fix it, and writes a NO-GO verdict. Fix it, then run `python -m pipeline crew --slug <slug>`.
- **A re-run re-checks and fixes; it never rewrites a script or redraws pictures that exist and passed.** For that, use `run --from` as before.
- **Dashboard:** `python -m pipeline dashboard` opens `out/_crew/dashboard.html`, one page for every video the crew has worked on. For each video it shows the seven agents in order (waiting, running, passed, stopped or already done), how long each took, what it checked, fixed and couldn't fix, what it spent, the Shorts, the overseer's GO / NO-GO with its fixes, and the live log of the run. While a run is going it reloads itself every few seconds; the crew opens it when you start a run. It only shows: nothing on it approves or uploads.
- **Notes never reach viewers:** the packaging agent stops if the public description contains notes meant for the pipeline ("the fact-checker should confirm it", "TODO", "placeholder"). Source lines must be just publisher, title and URL.
- **Shorts, after the first real trial:** a rejected Short is chosen again without the other Shorts' sentences, but it may keep some of its own (often the fix is the same claim plus the sentence stating its limits); only an exact repeat is refused. A Short whose rewritten lines weren't confirmed gets one more rewrite round. The spoken question's captions are timed from what is heard. The channel's own readings ("one way to read this") keep their framing in a Short.
- **Shorts results:** `shorts-results` asks for views, average view duration, length, % swiped away and subscribers (or pass `--views --avg --length --swiped --subs`). It saves `out/<slug>/shorts/results.json` and writes `out/SHORTS_RESULTS.md`, every Short on the channel ranked by how much of it people watched. The Shorts picker reads these results every time it chooses Shorts.

## Trends: what is working for similar channels (weekly)

```bash
python -m pipeline trends              # search, measure, compare, propose; changes nothing
python -m pipeline trends --apply 2    # apply proposal 2 from the latest report to its prompt file
```

- **What it measures:** it searches YouTube for business and money explainers (long videos and Shorts from the last 150 days), reads each channel's recent uploads, and scores every video against its own channel's median views. An outlier got at least 2x, a flop at most 0.5x. Raw views mostly measure how big a channel is; the ratio measures the video.
- **What Claude compares:** titles, thumbnails (it opens the images), length, topic and age of the outliers against the flops on the same channels. A pattern counts only if the outliers share it and the flops lack it. It can't watch videos, so it says nothing about hooks or scripts.
- **What changes:** nothing, until you say so. The report's short notes for writers go to the topic scout, the title and thumbnail writer and the Shorts picker as background for 21 days. Concrete edits to `prompts/` or `voice.md` are shown as before and after with their evidence; `--apply N` makes one, keeps the old file in `out/_crew/_replaced_<date>/prompts/`, and you commit it yourself.
- **Stay distinct:** every proposal must say how it keeps Who Pays Who recognisably itself. A proposal that copies another channel's title formula, thumbnail layout or character is dropped: YouTube's inauthentic-content policy demonetizes templated, mass-produced videos.
- **Setup (once): Google sign-in.** Google now gives many accounts only "AQ." keys, which the YouTube Data API refuses, so trends signs in with your Google account instead (read-only YouTube access):
  1. Turn on "YouTube Data API v3": https://console.cloud.google.com/apis/library/youtube.googleapis.com
  2. https://console.cloud.google.com/auth/overview in the same project. Get started: app name "Who Pays Who pipeline", your email, audience External, add your own Gmail as a test user.
  3. Clients, Create client, type **Desktop app**, Create, Download JSON. Save it in this folder as `client_secret.json` (git ignores it).
  4. `python -m pipeline trends --login` opens your browser once. The token is saved in `token_youtube.json` (git ignores it). While the app is in Testing mode Google asks you to sign in again about every 7 days; trends says when.
  A classic `AIza...` key in `.env` as `YOUTUBE_API_KEY` also works, if your account can still make one. Free either way: one run uses about 1,500 of the 10,000 quota units a day. Never paste keys or tokens in chat.
- **Output:** `out/_crew/trends_<date>.md` (read this), `trends_<date>.json`, and the thumbnails and raw data in `out/_crew/trends/<date>/`.

## Keeping the channel original (for monetization)

Checked against YouTube's own help pages on 2026-12-01; re-check before relying on it, because the rules change.

- **Thresholds.** Ads need 1,000 subscribers and 4,000 public long-form watch hours in the last 12 months. For new creators the watch-hour bar becomes 8,000 on 1 February 2027 (existing partners are not affected). The 500-subscriber tier (3,000 watch hours, 3 uploads in 90 days) unlocks fan funding and shopping, not ad revenue. Studio's Earn tab shows your progress.
- **The policy risk is repetition, not AI.** YouTube asks that monetized content is not "mass-produced, generic, repetitive or manipulative", and says this applies regardless of how it was made. AI voices and faceless videos are allowed; many videos with the same title formula and the same layout are what a reviewer would flag.
- **What the pipeline does about it.**
  - Titles rotate between shapes (`voice.md`, Titles). The rule check warns when a title has the same shape as two of your last three, or reuses a closing phrase like "(It's Not What You Think)". The metadata writer is told your recent titles and asked for three different shapes.
  - Scripts choose a story shape (`voice.md`, Story shapes). The rule check warns when four or more middle paragraphs open the same way as a recent video's. The start hook, the welcome line, the middle hook, the original element and the ending stay the same on purpose.
  - `REVIEW.md` reminds you to answer YouTube's "altered or synthetic content" upload question honestly (this channel uses an AI voice and AI-drawn pictures).
- **Pace.** A new video every two or three days with the same look is the pattern to avoid. If you have to choose, publish fewer, more different videos, and keep one clearly original element in each (a calculation, a comparison, a conclusion the sources support).
- **Not checked by code:** whether a video is original enough in substance. That stays your judgement at review.

## Rules to remember

- **Script shape:** a hook about the viewer ("you") with a surprising number, the video's question within about 30 seconds, no channel intro, the video, and one like-and-subscribe sentence naming the channel as the last line. Never ask for the subscribe in the middle.
- **Three hooks:** every script has a hook at the start, in the middle (about the halfway mark, a question or twist the second half pays off) and at the end (a last question or pointer to the next video, just before the subscribe line). The rule check warns when the middle or end hook is missing.
- **Retention rules** (from the niche research prompt, see Retention rules in `voice.md`): a real question stays open at all times and each answer opens the next, something real changes at the halfway mark, no filler, no recap, and the video ends right after the closing answer. The rule check warns, and never blocks, when about 80 seconds pass with nothing open, when two sentences say the same thing, or when a paragraph is a "here is the recap". It is a rough cue (a question mark or a phrase like "until" counts as open), so it finds long dead stretches; it cannot judge whether a question is a good one.
- **Claims:** no figure without a source or an "estimate" tag. The title, thumbnail text and angle must not claim more than the numbers show. The fact-check covers the script; the quality check covers the title, thumbnail text and description opening.
- **Never** paste an API key into chat. Keys live only in `.env` on your Mac.
- **Approve** only after you have watched the exact video. If you change any file after approving, approve again.
- **Costs:** about $1 per video for voice and images. Script, fact-check, shot list and metadata use your Claude plan and cost nothing extra.

## What each stage does

| Stage | Command | Uses | Output in `out/<video>/` |
|---|---|---|---|
| Script | `script` | Claude Code with web research | `script.txt`, `facts.txt`, `sources.txt` |
| Fact-check | `factcheck` | Claude Code fetches every source; rule checks; then an independent audit that reads only the script and looks the figures up itself | `factcheck.md`, `sources.md` (blocks the rest if it fails) |
| Voiceover | `voice` | Gemini voice model, about 7 requests per video (a few paragraphs each) | `voiceover.wav`, `timeline.json` |
| Shots | `shots` | Claude Code writes one scene per 10+ seconds | `shots.json` |
| Images | `images` | Gemini 3.1 Flash Lite Image, batch mode | `images/` |
| Assembly | `assemble` | ffmpeg: slow zoom and pan, burned-in captions | `video.mp4`, `captions.srt` |
| Metadata | `metadata` | Claude Code; title and chapter checks | `metadata.json`, `description.txt` |
| Thumbnail | `thumbnail` | Gemini draws the subject, code adds the headline and logo | `thumbnail.png` |
| Quality check | `qc` | faster-whisper re-listens; ffmpeg measures sound and picture; Claude checks pictures and claims | `qc.md`, `qc.json` |
| Review | `review` | | `review/REVIEW.md` |

Every script opens with a hook about the viewer, asks its question within about 30 seconds, and never says the channel name until the final like-and-subscribe sentence. (Changed 2026-10-06: Costco lost about 60% of viewers in the first minute, right where the old channel intro sat.) The rule check (`script_lint.json`) fails a script that names the channel in its opening, that lacks the closing subscribe line, or that asks for the subscribe anywhere else; it warns when the first two sentences are not about "you" or the question comes late.

`run` skips stages that are already done. Each stage also runs on its own, for example `python -m pipeline voice how-costco-makes-money`.

## Costs at 3 videos a week (prices checked 2026-10-03)

| Item | Per video | Per month |
|---|---|---|
| Images, about 70 per video at $0.0168 (batch) | about $1.20 | about $15 |
| Thumbnail art, 1 image | $0.03 | $0.40 |
| Voice, about 14 minutes of audio (Gemini, $6 per million audio tokens; doubles in January 2027) | about $0.13 | about $1.70 |
| Script, fact-check, shots, metadata | $0 | $0 (your Claude plan) |

The image count is the cost lever. In the first minute, where most viewers decide to leave, a new picture appears about every sentence (`FAST_START_SECONDS=60`, `FAST_START_SHOT_SECONDS=3`). After that, `MIN_SHOT_SECONDS=8` keeps each picture on screen for at least 8 seconds. A 10-minute video gets roughly 85 to 95 pictures, about $1.55 in batch images. Pictures are one idea each, with expressive faces and no drawn words or numbers (changed 2026-10-06 after comparing with Ink Explainer, which shows about 30 pictures in its first minute).

## Draw the pictures with OpenAI instead of Gemini (optional, off by default)

Nothing changes unless you add `IMAGE_PROVIDER=openai` to `.env`. The OpenAI look is bolder: thick outlines, brighter colors, stick-figure bodies. It is not the Gemini look, so decide by looking at `python -m pipeline.image_compare <video>` first (next section).

- Needs `OPENAI_API_KEY` in `.env`. Quality defaults to `low` (`OPENAI_IMAGE_QUALITY=medium` costs about twice as much and looked almost the same in the first test).
- Estimated cost: about $0.008 per picture at low, so about $0.70 for 90 pictures, against about $1.51 for Gemini batch. These are estimates from price trackers, not OpenAI's own table. Check your OpenAI usage page for the real bill.
- OpenAI has no batch mode here. The stage draws 4 pictures at a time, about 4 minutes for 90. Re-running draws only the missing ones.
- Style frames in `assets/style-refs/` are not sent to OpenAI. Thumbnail art still uses Gemini, so you still need `GOOGLE_API_KEY`.
- Go back any time by deleting the `IMAGE_PROVIDER` line.

## Thumbnail look: flat (optional, off by default)

The default thumbnail is dark navy with a glossy before/after split. `THUMB_LOOK=flat` in `.env` switches to a lighter look: pale background, thick black outlines, one or two big characters with blue or red faces, the same stickmen and pastel background as the video (the art is drawn with the video's own style text), a big black headline on top with the last line in red, the drawing cropped and fitted under it, small logo bottom right. The headline is placed first and the art fitted into the space left, so they cannot overlap. The art is drawn into its own file, `thumbnail_art_flat.png`, so the classic art is kept and `THUMB_LOOK=classic` goes back.

- With `IMAGE_PROVIDER=openai` the art is drawn by OpenAI at `THUMB_OPENAI_QUALITY` (default `medium`, about 2 cents for the one picture). Otherwise Gemini draws it.
- It reads `thumbnail_subject_flat` in `metadata.json` (one scene, not a split). If that is missing it reuses `thumbnail_subject` and asks for one scene.
- Run `python -m pipeline thumbnail <video>`, then `qc` and `review`.

## Test another image provider (Gemini vs OpenAI)

Only if you want to see whether a cheaper image model can match your look. It spends about 12 cents and never touches a video's real pictures.

1. Add `OPENAI_API_KEY=...` to `.env` on your Mac (never paste it in chat).
2. Run: `python -m pipeline.image_compare stock-market-lost-trillions`
3. It prints the estimated cost and asks `Spend this? [y/N]`. It refuses above $0.50.
4. Open `out/_image_compare/stock-market-lost-trillions/index.html`. Each of 6 shots shows Gemini | OpenAI low | OpenAI medium, from the exact same prompt.

Prices in the script are estimates from public trackers, not OpenAI's own table. The model name and size can be changed with `COMPARE_OPENAI_MODEL` and `COMPARE_OPENAI_SIZE`.

## Settings you can put in `.env`

| Setting | Default | |
|---|---|---|
| `GEMINI_TTS_VOICE` | `Charon` | Other voices to try: Orus, Iapetus, Fenrir, Puck |
| `GEMINI_TTS_STYLE` | calm, confident, slightly wry narrator | The delivery instruction sent with every sentence |
| `TTS_PROVIDER` | `gemini` | `chirp` for Google Cloud Chirp 3 HD (needs Cloud billing) |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-lite-tts` | The voice model. Each model has its own daily request limit; `gemini-2.5-flash-preview-tts` is a paid fallback ($10 per million audio tokens, about $0.17 a video) |
| `GEMINI_TTS_CHUNK_CHARS` | `1500` | Text per voice request. Google limits requests per day (100 on the default model), so the script goes out in chunks. Lower it (800) if the voice cuts passages short |
| `GEMINI_TTS_MIN_INTERVAL_S` | `0` | Seconds to wait between voice requests. Set to `7` if the voice step keeps hitting rate limits |
| `IMAGE_PROVIDER` | `gemini` | `openai` draws the video pictures with OpenAI (needs `OPENAI_API_KEY`); see the section above |
| `OPENAI_IMAGE_QUALITY` | `low` | `low`, `medium` or `high`; only used when `IMAGE_PROVIDER=openai` |
| `MIN_SHOT_SECONDS` | `8` | Lower means more images and more cost |
| `FAST_START_SECONDS` | `60` | How long the opening gets faster pictures; `0` turns it off |
| `FAST_START_SHOT_SECONDS` | `3` | Shortest picture in the opening (in practice about one per sentence) |
| `END_CARD_SECONDS` | `6` | Logo end card after the voice ends (from `assets/brand/logo.png`). Every video has one, at least 3 s; the quality check fails without it. Put the YouTube end screen on top of it |
| `CLAUDE_MODEL` | Claude Code's default | |

## Tests

```bash
python -m unittest discover tests
```

## Credits

The title, thumbnail-text and chapter checks follow the approach of [youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill) by Jake Schincariol (MIT). No code was copied from it, so its license does not apply here. Its `/yt-*` skills can still be installed on the Mac separately, for research and post-publish analysis.


## Autopilot: no commands

Double-click **Start Crew.command** in this folder. It opens the dashboard with a **Start** box in your browser. Type a topic (or leave it empty and the topic scout picks one) and press Start. That is the only thing you do.

The autopilot (`python -m pipeline autopilot`, which Start runs for you) runs the crew, reads the verdict and every agent's report, fixes what is safe to fix, and runs again from the first agent the fix touches. It stops when:

- everything is GO: the dashboard says "Ready for your review". You watch the video and run `approve` yourself;
- what is left needs a decision from you: the dashboard lists it in plain words, and "Run it again" restarts after you have fixed it;
- it has spent the limit ($2.00 per video, `--cap`) or used its 4 cycles (`--max-cycles`).

What it may change by itself: a picture the checker rejected twice (Claude writes a new scene, at most 2 times per picture, old picture moved to `_replaced_<date>/`), a note to the pipeline that landed in `sources.txt` (the id, publisher, title and URL are kept exactly), and a Short that was rejected (chosen again, then from scratch). It never edits a fact, a number, a claim, a source or the script. It never runs `approve`, never uploads, never posts.

The Start button works through a small server that only answers on this Mac (127.0.0.1) and needs a one-time token from the page it served. Leave the Start Crew window open while you use the page; a run keeps going if you close it, but the page cannot show it. Notes are in `out/<slug>/agents/AUTOPILOT.md`.

### Section colors in the pictures

From the next video made with `shots`, each section of a video (a color lasts at least `SECTION_MIN_SECONDS`, default 40, and changes at a paragraph break) gets its own soft background color instead of plain white. The color is stored as `background` on each shot in `shots.json`, so you can edit it by hand before running `images`. Videos made earlier have no `background` and keep the white look. Set `SECTION_MIN_SECONDS=0` to turn it off. The main object is also asked to be larger so it reads on a phone. Pictures still carry no words or numbers; on-screen labels, numbered section tags and number bars (as on the Plain Paisa channel) would need an overlay step in `assemble` and are not built yet.

### Voice speed

A viewer said the voice was slow, so the finished voice is now played 10% faster (pitch unchanged, using ffmpeg) and the pauses between sentences and paragraphs are a little shorter. Change it with `VOICE_SPEED` in `.env` (default 1.10, range 1.0 to 1.3; above about 1.2 it sounds rushed) and `SENTENCE_GAP_S` / `PARAGRAPH_GAP_S`. The recorded audio in `audio/` is cached untouched, so trying another speed costs nothing: run `python -m pipeline voice <slug>` again. The picture timings are made from the voice timeline, so for a video whose pictures already exist, re-run from `shots` (or accept the old pace).
