"""Settings for the pipeline. Secrets come from .env; everything else lives here."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
CHANNEL_NAME = "Who Pays Who"
PROMPTS = ROOT / "prompts"
ASSETS = ROOT / "assets"
STYLE_REFS = ASSETS / "style-refs"
LOGO = ASSETS / "brand" / "logo.png"
VOICE_FILE = ROOT / "voice.md"

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # dotenv is optional when running fully on stubs
    pass


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


GOOGLE_API_KEY = env("GOOGLE_API_KEY")
GOOGLE_TTS_API_KEY = env("GOOGLE_TTS_API_KEY") or GOOGLE_API_KEY

# Script writing, fact-checking, shot lists and metadata run through the
# Claude Code CLI on your Mac, so they use your Claude plan instead of API money.
CLAUDE_BIN = env("CLAUDE_BIN", "claude")
CLAUDE_MODEL = env("CLAUDE_MODEL")  # empty = Claude Code's default model
CLAUDE_TIMEOUT_S = int(env("CLAUDE_TIMEOUT_S", "1800"))

# Voiceover. Default is the Gemini API's voice model: same key and same prepaid credits as images.
# Set TTS_PROVIDER=chirp to use Google Cloud Text-to-Speech (Chirp 3 HD) instead; that needs
# Cloud billing, which prepaid Gemini credits do not cover.
TTS_PROVIDER = env("TTS_PROVIDER", "gemini").lower()
GEMINI_TTS_MODEL = env("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
GEMINI_TTS_VOICE = env("GEMINI_TTS_VOICE", "Charon")
GEMINI_TTS_STYLE = env("GEMINI_TTS_STYLE", "Say like a friendly, upbeat YouTube explainer who finds this story fascinating: lively, "
                       "expressive, with real excitement on the surprising parts, and a quick, natural pace")
GEMINI_TTS_CHUNK_CHARS = int(env("GEMINI_TTS_CHUNK_CHARS", "1500"))  # text per voice request; Google caps requests per day
GEMINI_TTS_MIN_INTERVAL_S = float(env("GEMINI_TTS_MIN_INTERVAL_S", "0"))  # raise if you keep hitting rate limits
TTS_VOICE = env("TTS_VOICE", "en-US-Chirp3-HD-Charon")  # chirp only
TTS_LANGUAGE = "en-US"
TTS_PACE = float(env("TTS_PACE", "1.0"))  # chirp only: 0.25 to 2.0
SENTENCE_GAP_S = float(env("SENTENCE_GAP_S", "0.14"))  # silence between sentences
PARAGRAPH_GAP_S = float(env("PARAGRAPH_GAP_S", "0.35"))  # extra silence between paragraphs
# Speed-up applied to the finished voice (pitch stays the same). 1.0 = as recorded. A viewer said the
# voice was slow, so the default is 10% faster; above about 1.2 it starts to sound rushed.
# The recorded audio is cached untouched, so changing this costs nothing: only the next "voice" run uses it.
VOICE_SPEED = min(1.3, max(1.0, float(env("VOICE_SPEED", "1.10"))))

# Images: Gemini 3.1 Flash Lite Image ("Nano Banana 2 Lite"), batch mode.
IMAGE_MODEL = env("IMAGE_MODEL", "gemini-3.1-flash-lite-image")
IMAGE_BATCH_SIZE = 10  # requests per batch job, keeps inline results under 20 MB
IMAGE_STYLE_TEMPLATE = (
    "Style: simple 2D hand-drawn explainer illustration, round-headed stick figures, "
    "thick black outlines, flat colors, light shading, {background}, "
    "16:9 aspect ratio. No photorealism, no 3D, no real logos, no real people. "
    "No text of any kind: no letters, words, numbers, labels, signs, banners or symbols anywhere in the picture; "
    "papers, scrolls, signs, bags and clothing stay plain and blank."
)
# Videos made before section colors (no "background" on a shot) keep the old white look.
DEFAULT_BACKGROUND = "white or light gray-blue background"
IMAGE_STYLE_SUFFIX = IMAGE_STYLE_TEMPLATE.format(background=DEFAULT_BACKGROUND)
# Each section of a video gets its own soft background color so the video feels like it moves
# through parts. Light colors only, so the black outlines stay readable. Money green and warning
# red are kept for costs, profits and risk (voice.md), so they are not in this list.
SECTION_BACKGROUNDS = [
    "plain warm cream background filling the whole frame",
    "plain soft sky-blue background filling the whole frame",
    "plain light peach background filling the whole frame",
    "plain soft lavender background filling the whole frame",
    "plain pale butter-yellow background filling the whole frame",
    "plain light gray-blue background filling the whole frame",
]
SECTION_MIN_SECONDS = float(env("SECTION_MIN_SECONDS", "40"))  # a color lasts at least this long; set 0 to turn section colors off


def style_suffix(background: str = "") -> str:
    """The style text added to every picture request; background is the shot's own color phrase, if it has one."""
    return IMAGE_STYLE_TEMPLATE.format(background=background or DEFAULT_BACKGROUND)


def picture_prompt(scene: str, setting: str = "", background: str = "") -> str:
    """The full request for one picture: the shot's scene, then the video's one fixed setting (only for shots set in that place), then the style.
    Built at request time from the shot's own fields, so an edited scene or setting in shots.json is what gets drawn."""
    place = f"Setting (the same place in every picture that shows it; do not change the layout, props or lighting): {setting}\n\n" if setting else ""
    return f"{scene}\n\n{place}{style_suffix(background)}"


# Each image stays on screen for at least this long. Lower = more images = more cost.
# 8 s after a fast first minute is roughly 85 to 95 images per 10-minute video, about $1.55.
MIN_SHOT_SECONDS = float(env("MIN_SHOT_SECONDS", "8"))
# Logo end card after the voice ends (seconds). Every video has one: at least 3 s. YouTube end-screen elements sit on top of it.
END_CARD_SECONDS = max(3.0, float(env("END_CARD_SECONDS", "6")))
# The first minute is where viewers leave, so pictures change faster there: a new picture
# about every sentence (at least FAST_START_SHOT_SECONDS each) for the first FAST_START_SECONDS.
# Set FAST_START_SECONDS=0 to turn it off.
FAST_START_SECONDS = float(env("FAST_START_SECONDS", "60"))
FAST_START_SHOT_SECONDS = float(env("FAST_START_SHOT_SECONDS", "3"))
MAX_SHOT_SECONDS = 18.0

# Prices used for the cost line in the review package (USD, checked 2026-10-03).
PRICE_PER_IMAGE_BATCH = 0.0168
PRICE_PER_IMAGE_SYNC = 0.0336
# Which service draws the pictures: "gemini" (default, batch mode) or "openai" (no batch, drawn in parallel).
# Nothing changes until IMAGE_PROVIDER=openai is in .env. Thumbnail art always uses Gemini.
IMAGE_PROVIDER = env("IMAGE_PROVIDER", "gemini").lower()
OPENAI_API_KEY = env("OPENAI_API_KEY")
OPENAI_IMAGE_MODEL = env("OPENAI_IMAGE_MODEL", "gpt-image-2.5-flare")
OPENAI_IMAGE_QUALITY = env("OPENAI_IMAGE_QUALITY", "low")  # low, medium or high
OPENAI_IMAGE_SIZE = env("OPENAI_IMAGE_SIZE", "1536x864")  # 16:9, both edges a multiple of 16
# Estimated USD per 1536x864 picture, from public price trackers checked 2026-11-27 (about 1 megapixel
# prices plus 30% for the larger size). Not OpenAI's own table: your OpenAI usage page has the real bill.
# Thumbnail look: "classic" (dark navy, glossy before/after split; the default) or "flat" (light background,
# thick outlines, big colored-face characters, black headline with the last words in red; inspired by the
# light-background stick-figure explainer channels). "flat" draws its art with OpenAI when IMAGE_PROVIDER=openai.
THUMB_LOOK = env("THUMB_LOOK", "classic").lower()
THUMB_OPENAI_QUALITY = env("THUMB_OPENAI_QUALITY", "medium")  # one picture per video, so worth a better one
PRICE_PER_IMAGE_OPENAI = {"low": 0.008, "medium": 0.0176, "high": 0.07}


def image_price(sync: bool = False) -> float:
    """Estimated dollars for one video picture with the chosen provider (thumbnail art is separate)."""
    if IMAGE_PROVIDER == "openai":
        return PRICE_PER_IMAGE_OPENAI.get(OPENAI_IMAGE_QUALITY, PRICE_PER_IMAGE_OPENAI["medium"])
    return PRICE_PER_IMAGE_SYNC if sync else PRICE_PER_IMAGE_BATCH


def image_price_label(sync: bool = False) -> str:
    if IMAGE_PROVIDER == "openai":
        return f"OpenAI {OPENAI_IMAGE_QUALITY}"
    return "normal" if sync else "batch"


TTS_FREE_CHARS_PER_MONTH = 1_000_000  # chirp
PRICE_PER_TTS_CHAR = 0.00003  # chirp
GEMINI_TTS_USD_PER_M_AUDIO_TOKENS = 6.00  # flash-lite-tts; doubles from 2027-01-01
GEMINI_AUDIO_TOKENS_PER_SECOND = 25


def voice_cost(provider: str, seconds: float, chars: int) -> float:
    if provider == "chirp":
        return chars * PRICE_PER_TTS_CHAR  # free under 1M characters a month
    if provider == "gemini":
        return seconds * GEMINI_AUDIO_TOKENS_PER_SECOND * GEMINI_TTS_USD_PER_M_AUDIO_TOKENS / 1e6
    return 0.0

# Video.
WIDTH, HEIGHT, FPS = 1920, 1080, 30
# The image model makes 1K pictures (about 1376x768), smaller than the 1920x1080 video. If the free
# Real-ESRGAN upscaler is installed (README: "Sharper images"), each picture is upscaled 2x first.
UPSCALER_BIN = env("UPSCALER_BIN") or str(ROOT / "tools" / "realesrgan" / "realesrgan-ncnn-vulkan")
UPSCALE_MODEL = env("UPSCALE_MODEL", "realesr-animevideov3")
# Caption timing: a local speech recognizer (faster-whisper) finds when each word is said.
ALIGN_MODEL = env("ALIGN_MODEL", "base.en")
# About 10 minutes at the narrator's measured pace (about 180 words a minute).
TARGET_WORDS = 1800
WORDS_MIN, WORDS_MAX = 1650, 1950  # about 9 to 11 minutes
WORDS_HARD_MAX = 2100  # about 11.5 minutes; longer scripts must be cut

# Shorts: vertical clips cut from a finished video (python -m pipeline shorts <slug>).
SHORT_WIDTH, SHORT_HEIGHT = 1080, 1920
SHORT_MIN_S, SHORT_MAX_S = 20.0, 58.0   # YouTube allows up to 3 minutes; under a minute holds attention best
SHORT_END_CARD_S = 0.0                   # no end card: a Short that points viewers elsewhere stops being shown
SHORT_SKIP_OPENING_S = 30.0              # Shorts are cut from the middle: the full video's opening stays new to anyone who clicks through
SHORTS_COUNT = 3                         # per video; the command accepts 2 to 4

DISCLAIMER = (
    "Sources are listed above. Figures marked as estimates are our own calculations "
    "or industry estimates.\n"
    "For education and entertainment only. Not financial, investment, legal or tax advice."
)
