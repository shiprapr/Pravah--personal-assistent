"""Enroll a voice for Pravah (Step 4b).

Usage (from the project root):
    uv run python scripts/enroll_voice.py --name ship
    uv run python scripts/enroll_voice.py --list
    uv run python scripts/enroll_voice.py --delete ship

Records ~20 s from the default mic and saves voiceprints/<name>.npy.
Only enroll people who agreed to it: a voiceprint is biometric data.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import numpy as np

from voice_id import RATE, VOICE_DIR, VoiceBook, embed_long, load_model

READ_ALOUD = """Read this out loud in your normal voice (mix Hindi and English if you like):

  "Hi Pravah, this is my voice. I am recording it so you can recognise me
   when I talk to you. Aaj mausam kaafi accha hai, and I am working on my
   voice assistant project. I like music, cricket and building things.
   Ek, do, teen, chaar, paanch. One, two, three, four, five."
"""


def record(seconds: int) -> np.ndarray:
    import sounddevice as sd

    print(READ_ALOUD)
    input("Press Enter, then start speaking...")
    print(f"Recording {seconds} s ...")
    audio = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="float32")
    sd.wait()
    print("Done.")
    return audio[:, 0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", help="who is speaking, e.g. ship (lowercase, no spaces)")
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--delete")
    args = ap.parse_args()

    if args.list:
        names = [p.stem for p in sorted(VOICE_DIR.glob("*.npy"))]
        print("Enrolled:", ", ".join(names) or "nobody yet")
        return
    if args.delete:
        path = VOICE_DIR / f"{args.delete}.npy"
        path.unlink(missing_ok=True)
        print(f"Deleted {path}")
        return
    if not args.name:
        ap.error("give --name")

    name = args.name.strip().lower().replace(" ", "_")
    audio = record(args.seconds)
    loud = float(np.sqrt(np.mean(audio**2)))
    if loud < 0.005:
        sys.exit("That was almost silent. Check the mic and try again.")

    print("Loading the speaker model (first time downloads ~80 MB)...")
    book = VoiceBook(load_model())
    vec = embed_long(book.model, audio)
    if book.prints:
        others = {n: round(float(np.dot(vec, r)), 3) for n, r in book.prints.items()}
        print("Similarity to existing voiceprints:", others)
    print(f"Saved {book.save(name, vec)}")


if __name__ == "__main__":
    main()
