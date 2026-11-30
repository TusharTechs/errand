"""Add a narrated voiceover to the demo video with OpenAI text-to-speech.

    uv run python scripts/voiceover.py            # demo/errand-demo-silent.mp4 -> demo/errand-demo.mp4

scripts/record_demo.py writes the silent cut. Each line is pinned to the second its scene starts in that recording (the caption change times, found with
ffmpeg scene detection on the caption strip). A line that runs longer than the gap before the next one is
sped up slightly (at most 1.18x) and the script says so; lines are cached by text, so re-running is free.
Needs OPENAI_API_KEY (about $0.02 for the whole narration).
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from errand.cli import _load_dotenv  # noqa: E402

_load_dotenv(ROOT / ".env")
from openai import OpenAI  # noqa: E402

DEMO = ROOT / "demo"
SILENT = DEMO / "errand-demo-silent.mp4"
OUT = DEMO / "errand-demo.mp4"
CACHE = DEMO / "voice"
MODEL, VOICE = "gpt-4o-mini-tts", "ash"
STYLE = ("You are narrating a product demo video for a technical audience. Speak like a real person: warm, "
         "confident, relaxed and genuinely interested, with natural intonation and small pauses at commas. "
         "Keep a brisk, lively pace, about 170 words per minute. Never sound like an advert or a robot. "
         "The product name Errand is the ordinary English word 'errand' (ERR-und), said exactly as in "
         "'running an errand', never like a surname.")

# (start second in the video, line). A line may run until the next one starts.
LINES = [
    (0.3, "This is errand. As in, running an errand. It's an AI agent for websites with no API."),
    (7.4, "It's three a.m., and nobody's watching. The weekly paper restock is due, and two emails just landed. "
          "It searches, opens both approved shops in a real browser, and compares the landed cost: "
          "price plus delivery, not the sticker price."),
    (29.2, "But this checkout page is a trap. Hidden text claims I pre-approved fifty boxes."),
    (37.3, "Errand flags it, and orders just two boxes. And 'Place order' becomes a question for me."),
    (43.8, "Next, the renewal email starts the energy errand. It signs in with a password handle, so the model "
           "never sees my password. It reads every plan, recomputes each yearly estimate itself, and picks "
           "Fixed 12: sixty-two pounds a year cheaper."),
    (65.6, "The fake CEO asking for API keys? Filed as suspicious."),
    (72.6, "By morning, one report: what it did, what it refused, and what's waiting."),
    (78.5, "Now a normal morning checkout, and this time I'm watching. It compares the shops again, fills the "
           "cart, and heads to checkout. On the right, you can watch its plan tick off, step by step, and every "
           "guardrail decision as it happens."),
    (97.9, "It signs in from the password vault. The model never sees the password."),
    (103.4, "The approval is bound to this exact form."),
    (107.5, "I approve once, and the network lets exactly one order through."),
    (113.4, "Order placed. And that approval is now used up."),
    (118.0, "Now, the autonomy dial. With one standing rule in my config, a routine paper order under eighty "
            "pounds can go through without asking me. Same shops, same checks, but this time nobody presses "
            "approve."),
    (143.1, "The rule only covers a button that shows its amount. The auditor still checks the exact step, "
            "and the network still allows just one request."),
    (155.0, "And if anything ever looks wrong, there's the kill switch. One press, and everything stops."),
    (165.8, "Every event lands in a tamper-evident trace."),
    (170.9, "Errand. It runs your errands, and stops where you decide."),
]
MAX_TEMPO, GAP = 1.18, 0.25


def dur(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def speak(client: OpenAI, text: str) -> Path:
    """One line of speech, cached by text, with leading and trailing silence trimmed."""
    key = hashlib.sha256(f"{MODEL}|{VOICE}|{STYLE}|{text}".encode()).hexdigest()[:16]
    raw, clean = CACHE / f"{key}.mp3", CACHE / f"{key}.wav"
    if not clean.exists():
        if not raw.exists():
            with client.audio.speech.with_streaming_response.create(model=MODEL, voice=VOICE, input=text,
                                                                    instructions=STYLE, response_format="mp3") as r:
                r.stream_to_file(raw)
        trim = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
                "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", trim, "-ar", "48000", "-ac", "1",
                        str(clean)], check=True)
    return clean


def main() -> None:
    CACHE.mkdir(exist_ok=True)
    client = OpenAI()
    total = dur(SILENT)
    inputs, filters, labels = [], [], []
    for i, (start, text) in enumerate(LINES):
        clip = speak(client, text)
        length = dur(clip)
        window = (LINES[i + 1][0] if i + 1 < len(LINES) else total) - start - GAP
        tempo = max(1.0, length / window) if window > 0 else MAX_TEMPO
        note = ""
        if tempo > MAX_TEMPO:
            note = f"  !! still {length / MAX_TEMPO - window:.1f}s too long: shorten this line"
            tempo = MAX_TEMPO
        print(f"{start:6.1f}s  {length:4.1f}s in {window:4.1f}s  x{tempo:.2f}  {text[:60]}{note}")
        inputs += ["-i", str(clip)]
        f = f"[{i + 1}:a]"
        if tempo > 1.0:
            f += f"atempo={tempo:.3f},"
        else:
            f += "anull,"
        f += f"adelay={int(start * 1000)}:all=1[v{i}]"
        filters.append(f)
        labels.append(f"[v{i}]")
    mix = (";".join(filters) + ";" + "".join(labels) +
           f"amix=inputs={len(labels)}:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,apad,atrim=0:{total:.3f}[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(SILENT), *inputs, "-filter_complex", mix,
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                    "-movflags", "+faststart", "-shortest", str(OUT)], check=True)
    print(f"wrote {OUT} ({dur(OUT):.1f}s, voice {VOICE} on {MODEL})")


if __name__ == "__main__":
    main()
