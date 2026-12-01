"""Rule checks that need no model: script format and policy, titles, chapters."""

from __future__ import annotations

import json
import re

from . import config
from .common import word_count

BANNED = [
    (r"\b(hit the bell|smash that)\b", "no engagement bait"),
    (r"\bsponsor(ed)? by\b|\btoday'?s sponsor\b", "no sponsor reads"),
    (r"\b(welcome back|hey guys|hi everyone|in this video)\b", "no filler greeting"),
    (r"\byou will (earn|make)\b|\bguaranteed (income|returns?)\b", "never promise viewers income"),
    (r"\b(you should|go) (buy|sell|short)\b|\b(buy|sell|hold) (the|this) stock\b|\bgood investment\b", "no buy/sell/hold advice"),
    (r"\b(the market|stocks?) will (crash|rise|fall|soar)\b", "no market predictions"),
    (r"\bso you want to own\b", "that title format belongs to another channel"),
]

FORMAT = [
    (r"^\s*#", "headings"),
    (r"^\s*([-*•]|\d+[.)])\s", "bullets or numbered list lines"),
    (r"\[(music|sfx|scene|cut|b-?roll)[^\]]*\]", "scene or music tags"),
    (r"\b\d{1,2}:\d{2}\b", "timestamps"),
]

# "$2-5 million", "$2 to5 million", "$2M-$5M": ranges the voice will read badly.
GARBLED_RANGE = re.compile(r"\$\d[\d,.]*\s*(?:-|–|to)\s*\d[\d,.]*\s*(million|billion|thousand|k|m|bn)\b|\$\d[\d,.]*\s*(?:to)\d|\$\d[\d,.]*[kKmMbB]\b")
NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


def _numbers(text: str) -> set[str]:
    out = set()
    for raw in NUMBER.findall(text):
        n = raw.replace(",", "").replace("$", "").rstrip("%").rstrip(".")
        if not n:
            continue
        if re.fullmatch(r"(19|20)\d\d", n):  # years are dates, not figures
            continue
        if re.fullmatch(r"\d", n) and "$" not in raw and "%" not in raw:  # "3 reasons"
            continue
        out.add(n)
    return out


ROADMAP = re.compile(r"\bby the end of (?:this|the) video\b|\byou(?:'ll| will) (?:see|learn|understand|find out)\b|\bwe(?:'ll| will) (?:look at|cover|explore|break down|walk through)\b|\bin today'?s video\b", re.I)


def _opening(script: str) -> tuple[list[str], list[str]]:
    """Hook first, then the question, then ONE short welcome line naming the channel; no roadmap.
    Costco (2026-10-04) gave its answer in the first sentence, then spent about 27 seconds on
    "by the end of this video..." and lost most viewers in the first minute. Tejas asked
    (2026-10-09) for a welcome line in every video, so it is required, but only after the
    hook and question have done their job."""
    name = config.CHANNEL_NAME
    errors, warnings = [], []
    paragraphs = [p for p in script.split("\n\n") if p.strip()]
    body = "\n\n".join(paragraphs[:-1]) if len(paragraphs) > 1 else script
    flat = " ".join(body.split())
    sentences = re.split(r"(?<=[.!?])\s+", flat)
    name_re = re.compile(r"\b" + re.escape(name) + r"\b", re.I)  # "who pays whom" is not the channel name
    named = [i for i, s in enumerate(sentences) if name_re.search(s)]
    first_q = next((i for i, s in enumerate(sentences) if s.rstrip().endswith("?")), None)
    head = " ".join(flat.split()[:150])
    if not named or not name_re.search(head):
        errors.append(f"Opening: right after the opening question, add one short welcome line that names the channel, "
                      f"like \"Welcome to {name}, where we follow the money behind everyday things.\"")
    else:
        if first_q is None or named[0] <= first_q:
            errors.append(f"Opening: the welcome line naming \"{name}\" comes after the hook and the question, never before them.")
        if len(named) > 1:
            errors.append(f"Opening: say \"{name}\" once in the welcome line; after that, only in the final subscribe line.")
        welcome = sentences[named[0]]
        if len(welcome.split()) > 15:
            warnings.append("Opening: keep the welcome line to one short sentence (15 words or fewer), then go straight back into the story.")
        if re.search(r"\bsubscribe\b", welcome, re.I):
            errors.append("Opening: the welcome line doesn't ask for the subscribe; that stays in the final sentence.")
    for m in ROADMAP.finditer(" ".join(script.split()[:250])):
        warnings.append(f"Opening: \"{m.group(0)}\" starts a roadmap of what the video will cover. Cut it and go straight into the story.")
    if "?" not in " ".join(script.split()[:90]):
        warnings.append("Opening: ask the video's core question within the first 90 words (about 30 seconds).")
    return errors, warnings


def _outro(script: str) -> list[str]:
    """One like-and-subscribe line closes the video."""
    name = config.CHANNEL_NAME
    out = []
    paragraphs = [p for p in script.split("\n\n") if p.strip()]
    subs = [i for i, p in enumerate(paragraphs) if re.search(r"\bsubscribe\b", p, re.I)]
    last = len(paragraphs) - 1
    if not subs:
        out.append(f"Outro: end with one sentence asking viewers to like the video and subscribe to {name}.")
    elif subs != [last]:
        out.append("Outro: the like-and-subscribe line belongs only in the final paragraph, not in the middle of the video.")
    elif name.lower() not in paragraphs[last].lower() or not re.search(r"\blike\b", paragraphs[last], re.I):
        out.append(f"Outro: the final line must ask viewers to like the video and subscribe to {name}.")
    elif len(re.findall(r"\bsubscribe\b", script, re.I)) > 1:
        out.append("Outro: ask for the subscribe once, not twice.")
    elif not re.search(r"\bcomments?\b", paragraphs[last], re.I):
        out.append("Outro: the final sentence also asks viewers to suggest the next business to break down in the comments.")
    return out


HOOK_CUE = re.compile(r"\?|\bbut here'?s\b|\bwhat (?:happens|comes) next\b|\bnext\b|\blater\b|\bthe (?:real|hard|catch|twist)\b", re.I)


def _hooks(script: str) -> list[str]:
    """Warn when the middle or the end has no hook cue; the writer is told to add all three."""
    out = []
    paragraphs = [p for p in script.split("\n\n") if p.strip()]
    total = word_count(script)
    if total < 200 or len(paragraphs) < 4:
        return out
    seen, middle = 0, []
    for p in paragraphs:
        w = word_count(p)
        if 0.4 * total <= seen + w / 2 <= 0.65 * total:
            middle.append(p)
        seen += w
    if middle and not any(HOOK_CUE.search(p) for p in middle):
        out.append("Hook: nothing around the halfway mark opens a new question or teases what is coming; add a middle hook: a real change, such as a new party in the money flow or a number that reverses what the viewer assumed.")
    if not HOOK_CUE.search(paragraphs[-2]):
        out.append("Hook: the paragraph before the final subscribe line should end with a hook (a last question or a pointer to the next video).")
    if not re.search(r"\bvideo\b", paragraphs[-2], re.I):
        out.append("Ending: the paragraph before the subscribe line should point to one specific earlier video by name (see Published videos in voice.md); the end screen shows the same video.")
    return out


# A question mark or a phrase that keeps something unresolved. A rough cue, not a judgment: it finds long stretches
# with nothing open, it cannot tell whether a question is a good one.
OPEN_LOOP = re.compile(r"\?|\b(until|unless|not yet|what happens|nobody knows|no one knows|the real (?:question|answer|catch|cost)|the catch|and then|that is when|but then|next)\b", re.I)
RECAP = re.compile(r"^\s*(here is the recap|here'?s the recap|to recap|let'?s recap|in recap|to sum up|in summary|to summarize|so, to summarize)\b", re.I)
OPEN_LOOP_GAP_WORDS = 250     # about 80 seconds at the narrator's pace


def _retention(script: str) -> list[str]:
    """Warnings for the retention rules in voice.md: an open loop at all times, no filler, no recap."""
    out = []
    paragraphs = [p for p in script.split("\n\n") if p.strip()]
    if len(paragraphs) < 4 or word_count(script) < 300:
        return out
    body = paragraphs[:-1]  # the last paragraph is the subscribe line

    # 1. A long stretch with nothing open.
    sentences = [s for p in body for s in re.split(r"(?<=[.!?])\s+", " ".join(p.split())) if s]
    pos, last_cue, gaps = 0, 0, []
    for s in sentences:
        n = len(s.split())
        if OPEN_LOOP.search(s):
            last_cue = pos + n
        elif pos + n - last_cue > OPEN_LOOP_GAP_WORDS and (not gaps or pos - gaps[-1] > OPEN_LOOP_GAP_WORDS):
            gaps.append(pos)
        pos += n
    total = max(pos, 1)
    for start in gaps[:2]:
        if start < 0.9 * total:  # the closing stretch may rightly close loops instead of opening them
            out.append(f"Open loop: about {start / 180:.1f} minutes in, roughly {OPEN_LOOP_GAP_WORDS} words go by with no open question or teaser. "
                       "Each answer should open the next question (see Retention rules in voice.md).")

    # 2. Near-duplicate sentences: filler that restates a point already made.
    # Two sentences with the same wording but different numbers are a worked example in parallel, not filler.
    toks = [(s, set(re.findall(r"[a-z']+", s.lower())), set(re.findall(r"\d[\d,.]*", s))) for s in sentences if len(s.split()) >= 7]
    seen = 0
    for i, (s, a, na) in enumerate(toks):
        for _, b, nb in toks[max(0, i - 6):i]:
            if a and b and na == nb and len(a & b) / len(a | b) >= 0.75:
                out.append(f"Filler: \"{' '.join(s.split()[:10])}...\" nearly repeats an earlier sentence; cut it or give it something new.")
                seen += 1
                break
        if seen >= 3:
            break

    # 3. A recap repeats what the viewer just heard; the closing answer is enough.
    for p in body[-6:]:
        if RECAP.search(p):
            out.append(f"Filler: the paragraph starting \"{' '.join(p.split()[:6])}...\" is a recap of what was just covered. "
                       "Cut it, or fold the one new link into the closing answer, and end sooner.")
            break
    return out


def lint_script(script: str, facts: str, others: dict[str, str] | None = None) -> dict:
    errors, warnings = [], []
    words = word_count(script)
    minutes = words / 180
    if words > config.WORDS_HARD_MAX:
        errors.append(f"Length: {words} words is about {minutes:.0f} minutes. Videos stay near 10 minutes "
                      f"({config.WORDS_MIN} to {config.WORDS_MAX} words); cut the weakest section rather than trimming every paragraph.")
    elif words > config.WORDS_MAX:
        warnings.append(f"Length is {words} words (about {minutes:.1f} minutes); the target is {config.WORDS_MIN} to {config.WORDS_MAX}, about 9 to 11 minutes.")
    elif words < config.WORDS_MIN:
        warnings.append(f"Length is {words} words (about {minutes:.1f} minutes); the target is {config.WORDS_MIN} to {config.WORDS_MAX}. "
                        "Under about 8 minutes, YouTube won't place mid-roll ads once the channel is monetized.")
    for sent in re.split(r"(?<=[.!?])\s+", script):
        n = len(sent.split())
        if n > 34:
            errors.append(f"Long sentence ({n} words, split it or cut it; aim for 28 or fewer): \"{' '.join(sent.split()[:12])}...\"")
    for m in re.finditer(r"\bas of ([A-Z][a-z]+ \d{1,2}, \d{4})", script):
        pass
    dates = re.findall(r"\bas of ([A-Z][a-z]+ \d{1,2}, \d{4})", script)
    for d in sorted({d for d in dates if dates.count(d) > 3}):
        warnings.append(f"The date \"{d}\" is repeated {dates.count(d)} times; say it once where the figure first appears.")
    for pat, why in BANNED:
        for m in re.finditer(pat, script, re.I):
            errors.append(f"Policy: \"{m.group(0)}\" ({why}).")
    for pat, what in FORMAT:
        if re.search(pat, script, re.I | re.M):
            errors.append(f"Format: the script contains {what}; it must be clean prose.")
    for m in GARBLED_RANGE.finditer(script):
        errors.append(f"Number format: \"{m.group(0)}\" will be read badly; write it out in full, like \"$2 million to $5 million\".")

    opening_errors, opening_warnings = _opening(script)
    errors += opening_errors + _outro(script)
    warnings += opening_warnings
    warnings += _hooks(script)
    warnings += _retention(script)
    warnings += _skeleton(script, others)

    fact_numbers = _numbers(facts)
    missing = sorted(_numbers(script) - fact_numbers, key=lambda s: float(s) if s.replace(".", "").isdigit() else 0)
    for n in missing:
        errors.append(f"Unchecked figure: {n} appears in the script but not in the fact list.")

    for line in facts.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if line.strip() and (len(parts) < 3 or not re.fullmatch(r"S\d+|ESTIMATE", parts[2], re.I)):
            errors.append(f"Fact line has no source or ESTIMATE tag: {line.strip()[:120]}")
    return {"words": words, "errors": errors, "warnings": warnings}


def _recent(name: str, exclude: str, n: int) -> list[tuple[str, "pathlib.Path"]]:
    """The n most recently built other videos that have this file: (slug, path), newest first."""
    found = []
    for p in config.OUT.glob("*/" + name):
        slug = p.parent.name
        if slug == exclude or slug.startswith(("_", "zz-")):
            continue
        found.append((p.stat().st_mtime, slug, p))
    return [(slug, p) for _, slug, p in sorted(found, reverse=True)[:n]]


def recent_titles(exclude: str = "", n: int = 3) -> list[str]:
    """Titles of the last n other videos (from their metadata.json, hand edits included)."""
    out = []
    for _, p in _recent("metadata.json", exclude, n):
        try:
            title = json.loads(p.read_text()).get("title", "")
        except (OSError, ValueError):
            continue
        if title:
            out.append(title)
    return out


def recent_scripts(exclude: str = "", n: int = 2) -> dict[str, str]:
    """Scripts of the last n other videos, by slug."""
    out = {}
    for slug, p in _recent("script.txt", exclude, n):
        try:
            out[slug] = p.read_text()
        except OSError:
            continue
    return out


def _shape(title: str) -> str:
    """A title's shape: its first word ("how", "where", "the"), or the first two for "who ..." titles."""
    w = re.findall(r"[a-z']+", title.lower())
    if not w:
        return ""
    return " ".join(w[:2]) if w[0] == "who" else w[0]


_FORMULA = re.compile(r"it'?s not (?:what|who) you think", re.I)


def _title_repeats(title: str, recent: list[str]) -> list[str]:
    """Warn when a title copies the shape or the stock closing phrase of recent ones."""
    me = title.strip().lower()
    recent = [t for t in recent if t and t.strip().lower() != me]
    out = []
    same = [t for t in recent if _shape(t) == _shape(title)]
    if len(same) >= 2:
        out.append(f"Same shape as {len(same)} of your last {len(recent)} titles (\"{same[0]}\"): vary it "
                   "(see Titles in voice.md).")
    if _FORMULA.search(title) and any(_FORMULA.search(t) for t in recent):
        out.append("The closing phrase \"it's not what/who you think\" was used in a recent title; "
                   "say something specific about this video instead.")
    return out


def _openers(script: str) -> set[str]:
    """First three words of each middle paragraph (the fixed opening and ending paragraphs are left out)."""
    paras = [p for p in script.split("\n\n") if p.strip()]
    return {" ".join(re.findall(r"[a-z']+", p.lower())[:3]) for p in paras[2:-2]} - {""}


def _skeleton(script: str, others: dict[str, str] | None) -> list[str]:
    """Warn when four or more middle paragraphs open the same way as a recent video's."""
    mine = _openers(script)
    out = []
    for slug, text in (others or {}).items():
        shared = mine & _openers(text)
        if len(shared) >= 4:
            out.append(f"Structure: {len(shared)} middle paragraphs open the same way as '{slug}' "
                       f"({', '.join(sorted(shared)[:3])}...). Use a different story shape (see Story shapes in voice.md).")
    return out


def lint_title(title: str, thumb_text: str, recent: list[str] | None = None) -> list[str]:
    """Title and thumbnail text checked as a pair. `recent` is the last few titles, to catch repeats."""
    problems = []
    if len(title) > 60:
        problems.append(f"Title is {len(title)} characters; keep it under 60 so it isn't cut off.")
    if len(title) > 40 and not re.search(r"\b[A-Z][a-z]+", title[:40]):
        problems.append("The subject should appear in the first 40 characters.")
    problems += _title_repeats(title, recent or [])
    if re.search(r"so you want to own", title, re.I):
        problems.append("\"So You Want to Own\" is another channel's format.")
    if re.search(r"[!]{2,}|\b(SHOCKING|INSANE|YOU WON'T BELIEVE)\b", title, re.I):
        problems.append("Clickbait wording; the channel's tone is dry and confident.")
    tw = len(thumb_text.split())
    if not 2 <= tw <= 6:
        problems.append(f"Thumbnail text has {tw} words; aim for 2 to 4.")
    stop = {"the", "a", "an", "of", "to", "how", "why", "is", "for", "who", "does", "and", "in", "on"}
    title_words = {w.lower() for w in re.findall(r"[A-Za-z']+", title)} - stop
    thumb_words = {w.lower() for w in re.findall(r"[A-Za-z']+", thumb_text)} - stop
    overlap = title_words & thumb_words
    if len(overlap) >= 2:
        problems.append(f"Thumbnail text repeats the title ({', '.join(sorted(overlap))}); it should add something new.")
    return problems


def validate_chapters(chapters: list[dict], duration: float) -> list[str]:
    """YouTube's rules: first at 0:00, at least 3, each at least 10 seconds long."""
    problems = []
    if len(chapters) < 3:
        problems.append("YouTube needs at least 3 chapters.")
    if chapters and chapters[0]["start"] != 0:
        problems.append("The first chapter must start at 0:00.")
    for a, b in zip(chapters, chapters[1:] + [{"start": duration}]):
        if b["start"] - a["start"] < 10:
            problems.append(f"Chapter \"{a['title']}\" is shorter than 10 seconds.")
    return problems
