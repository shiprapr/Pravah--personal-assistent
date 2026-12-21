import { createAudioAnalyser, type LocalAudioTrack, type RemoteAudioTrack } from 'livekit-client';

/** Frequency ranges (Hz) of the 4 bands: body of the voice, vowels, consonants, hiss. */
const BANDS: [number, number][] = [
  [80, 300],
  [300, 1000],
  [1000, 3000],
  [3000, 8000],
];

/**
 * Reads loudness per band from an audio track, on demand (once per animation frame).
 * Reading it inside the render loop, instead of a React hook, avoids re-rendering
 * React 60 times a second.
 */
export class TrackBands {
  private analyser: AnalyserNode;
  private cleanup: () => Promise<void>;
  private data: Float32Array<ArrayBuffer>;
  private ranges: [number, number][];

  constructor(track: LocalAudioTrack | RemoteAudioTrack) {
    const a = createAudioAnalyser(track, { fftSize: 1024, smoothingTimeConstant: 0.55, cloneTrack: true });
    this.analyser = a.analyser;
    this.cleanup = a.cleanup;
    this.data = new Float32Array(this.analyser.frequencyBinCount);
    const hzPerBin = this.analyser.context.sampleRate / this.analyser.fftSize;
    this.ranges = BANDS.map(([lo, hi]) => [Math.floor(lo / hzPerBin), Math.ceil(hi / hzPerBin)]);
  }

  read = (): number[] => {
    this.analyser.getFloatFrequencyData(this.data); // decibels, about -100 (silence) to -30 (loud)
    return this.ranges.map(([lo, hi]) => {
      let sum = 0;
      for (let i = lo; i < hi; i++) sum += this.data[i];
      const db = sum / Math.max(1, hi - lo);
      const v = Math.min(1, Math.max(0, (db + 85) / 50)); // map -85..-35 dB to 0..1
      return v * v; // squash quiet noise, keep loud syllables
    });
  };

  dispose() {
    void this.cleanup();
  }
}
