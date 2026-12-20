"""Who is speaking? Voiceprints with SpeechBrain ECAPA (Step 4b).

How it works:
- enroll once: record ~20 s of a person, turn it into a 192-number "voiceprint"
  (an embedding), save it as voiceprints/<name>.npy (local only, never in git).
- every turn: collect the speech audio of that turn, embed it the same way,
  compare it with every saved voiceprint by cosine similarity, and pick the
  best match if it is above THRESHOLD, else "unknown".
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np

log = logging.getLogger("pravah.voice")

ROOT = Path(__file__).resolve().parent.parent  # project folder, whatever the cwd is
VOICE_DIR = Path(os.getenv("PRAVAH_VOICE_DIR", ROOT / "voiceprints"))
MODEL_DIR = Path(os.getenv("PRAVAH_VOICE_MODEL_DIR", ROOT / "models" / "ecapa"))
MODEL_SOURCE = "speechbrain/spkrec-ecapa-voxceleb"
# Settings from .env.local are read when objects are created, NOT at import time:
# agent.py imports this module before load_dotenv() runs (see engineering log #34).
DEFAULT_THRESHOLD = 0.55
DEFAULT_SPEECH_RMS = 0.01  # below this = silence
RATE = 16_000  # the ECAPA model was trained on 16 kHz audio
MIN_SECONDS = 1.0  # shorter turns ("haan", "ok") are too short to judge
MAX_SECONDS = 8.0  # keep only the latest 8 s of speech per turn
UNKNOWN = "unknown"


def load_model():
    """Load the ECAPA speaker model (downloads ~80 MB once into models/ecapa)."""
    from speechbrain.inference.speaker import EncoderClassifier
    from speechbrain.utils.fetching import LocalStrategy

    return EncoderClassifier.from_hparams(
        source=MODEL_SOURCE,
        savedir=str(MODEL_DIR),
        # COPY instead of the default SYMLINK: symlinks need admin rights on Windows
        local_strategy=LocalStrategy.COPY,
        run_opts={"device": "cpu"},
    )


def embed(model, samples: np.ndarray) -> np.ndarray:
    """16 kHz mono float32 audio -> unit-length voiceprint vector."""
    import torch

    with torch.no_grad():
        emb = model.encode_batch(torch.from_numpy(samples.astype(np.float32)))
    vec = emb.squeeze().cpu().numpy().astype(np.float32)
    return vec / (np.linalg.norm(vec) + 1e-9)


def embed_long(model, samples: np.ndarray, chunk_s: float = 3.0) -> np.ndarray:
    """Enrollment: embed 3 s chunks and average them (steadier than one big embed)."""
    step = int(chunk_s * RATE)
    chunks = [samples[i : i + step] for i in range(0, len(samples) - step + 1, step)]
    if not chunks:
        return embed(model, samples)
    mean = np.mean([embed(model, c) for c in chunks], axis=0)
    return mean / (np.linalg.norm(mean) + 1e-9)


def to_mono_16k(pcm: np.ndarray, rate: int) -> np.ndarray:
    """Linear resample to 16 kHz. Good enough for speaker embeddings."""
    if rate == RATE or len(pcm) == 0:
        return pcm.astype(np.float32)
    n_out = int(len(pcm) * RATE / rate)
    x_old = np.linspace(0.0, 1.0, num=len(pcm), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, pcm).astype(np.float32)


class TurnAudio:
    """Collects only the loud (speech) parts of the mic audio for the current turn."""

    def __init__(self) -> None:
        self.speech_rms = float(os.getenv("PRAVAH_VOICE_RMS", DEFAULT_SPEECH_RMS))
        self._chunks: list[np.ndarray] = []
        self._rate = RATE
        self._n = 0

    def feed(self, data, sample_rate: int, num_channels: int) -> None:
        pcm = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
        if num_channels > 1:
            pcm = pcm.reshape(-1, num_channels).mean(axis=1)
        if len(pcm) == 0 or float(np.sqrt(np.mean(pcm**2))) < self.speech_rms:
            return  # silence or background hum
        if sample_rate != self._rate:  # rate changed: start fresh
            self.clear()
            self._rate = sample_rate
        self._chunks.append(pcm)
        self._n += len(pcm)
        while self._n > MAX_SECONDS * self._rate and len(self._chunks) > 1:
            self._n -= len(self._chunks.pop(0))

    def seconds(self) -> float:
        return self._n / self._rate

    def take(self) -> np.ndarray | None:
        """Return this turn's speech as 16 kHz mono and reset. None if too short."""
        if self.seconds() < MIN_SECONDS:
            self.clear()
            return None
        audio = to_mono_16k(np.concatenate(self._chunks), self._rate)
        self.clear()
        return audio

    def clear(self) -> None:
        self._chunks.clear()
        self._n = 0


class VoiceBook:
    """All enrolled voiceprints, loaded from voiceprints/*.npy."""

    def __init__(self, model, folder: Path = VOICE_DIR) -> None:
        self.model = model
        self.folder = folder
        self.threshold = float(os.getenv("PRAVAH_VOICE_THRESHOLD", DEFAULT_THRESHOLD))
        # learn from confident live turns only (well above the threshold, >= 2 s of speech)
        self.adapt_margin = float(os.getenv("PRAVAH_VOICE_ADAPT_MARGIN", "0.10"))
        # calibration mode: PRAVAH_VOICE_ENROLL=<name> treats EVERY turn as that person and
        # learns their live voiceprint from it. Only use it when nobody else is talking.
        self.enroll_name = os.getenv("PRAVAH_VOICE_ENROLL", "").strip().lower() or None
        self.prints: dict[str, np.ndarray] = {}  # from enrollment (never changed)
        self.live: dict[str, np.ndarray] = {}  # learned from live turns
        self._live_n: dict[str, int] = {}
        self.reload()

    @property
    def live_dir(self) -> Path:
        return self.folder / "live"

    def reload(self) -> None:
        self.prints = {p.stem: np.load(p) for p in sorted(self.folder.glob("*.npy"))}
        self.live = {p.stem: np.load(p) for p in sorted(self.live_dir.glob("*.npy"))}
        self._live_n = dict.fromkeys(
            self.live, 10
        )  # treat a saved live print as settled
        log.info(
            "voiceprints loaded: %s, live: %s (threshold %.2f)",
            list(self.prints) or "none",
            list(self.live) or "none",
            self.threshold,
        )
        if self.enroll_name:
            log.warning(
                "CALIBRATION MODE: every turn is treated as %s", self.enroll_name
            )

    def match(self, vec: np.ndarray) -> tuple[str, float]:
        """Best (name, score). Score is cosine similarity, -1..1."""
        best, score = UNKNOWN, -1.0
        for name in set(self.prints) | set(self.live):  # live-only people count too
            refs = [
                r for r in (self.prints.get(name), self.live.get(name)) if r is not None
            ]
            s = max(float(np.dot(vec, r)) for r in refs)
            if s > score:
                best, score = name, s
        if score < self.threshold:
            return UNKNOWN, score
        return best, score

    def identify(self, audio: np.ndarray) -> tuple[str, float]:
        """Blocking (runs the model). Call it with asyncio.to_thread."""
        if not self.prints and not self.live and not self.enroll_name:
            return UNKNOWN, 0.0
        vec = embed(self.model, audio)
        name, score = self.match(vec)
        if (
            self.enroll_name
        ):  # calibration: every turn is this person, even with no print yet
            if len(audio) >= 2 * RATE:
                self.adapt(self.enroll_name, vec)
            return self.enroll_name, score
        confident = score >= self.threshold + self.adapt_margin
        if name != UNKNOWN and confident and len(audio) >= 2 * RATE:
            self.adapt(name, vec)
        return name, score

    def adapt(self, name: str, vec: np.ndarray) -> None:
        """Fold a confident live turn into this person's live voiceprint.

        The enrollment print stays untouched as an anchor, so a bad day can't drift
        the identity far; the live print captures the real mic + noise-cancel path.
        """
        n = min(self._live_n.get(name, 0) + 1, 20)  # running mean, then a slow average
        old = self.live.get(name, vec)
        new = old + (vec - old) / n
        new = new / (np.linalg.norm(new) + 1e-9)
        self.live[name], self._live_n[name] = new, n
        self.live_dir.mkdir(parents=True, exist_ok=True)
        np.save(self.live_dir / f"{name}.npy", new.astype(np.float32))
        log.info("voiceprint for %s adapted (%d live turns)", name, n)

    def save(self, name: str, vec: np.ndarray) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{name}.npy"
        np.save(path, vec.astype(np.float32))
        self.prints[name] = vec
        return path
