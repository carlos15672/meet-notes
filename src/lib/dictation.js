export const DICTATION_RATE = 16000;
export const DICTATION_MAX_SECONDS = 180;

/**
 * Splits microphone audio into phrases at natural pauses, so each phrase can be
 * transcribed as soon as the person stops talking. Frames are 20 ms; the noise
 * floor adapts to the room so quiet microphones still trigger speech.
 */
export function createPhraseChunker({ rate = DICTATION_RATE, silenceMs = 700, maxMs = 12000, minSpeechMs = 250, preRollMs = 300 } = {}) {
  const frame = Math.round(rate * 0.02);
  const silenceFrames = Math.round(silenceMs / 20);
  const maxFrames = Math.round(maxMs / 20);
  const minSpeechFrames = Math.round(minSpeechMs / 20);
  const preRollFrames = Math.round(preRollMs / 20);
  let leftover = new Float32Array(0);
  let frames = [];
  let speechFrames = 0;
  let quietFrames = 0;
  let floor = 0.004;

  function take() {
    const chunk = new Float32Array(frames.length * frame);
    frames.forEach((data, index) => chunk.set(data, index * frame));
    frames = []; speechFrames = 0; quietFrames = 0;
    return chunk;
  }
  function push(samples) {
    const ready = [];
    const data = new Float32Array(leftover.length + samples.length);
    data.set(leftover); data.set(samples, leftover.length);
    let offset = 0;
    for (; offset + frame <= data.length; offset += frame) {
      const current = data.slice(offset, offset + frame);
      let energy = 0;
      for (const value of current) energy += value * value;
      const rms = Math.sqrt(energy / frame);
      const voiced = rms > Math.max(0.01, floor * 3);
      if (!voiced) floor = floor * 0.95 + rms * 0.05;
      frames.push(current);
      if (voiced) { speechFrames++; quietFrames = 0; } else quietFrames++;
      if (!speechFrames && frames.length > preRollFrames) frames.shift();
      const pause = speechFrames >= minSpeechFrames && quietFrames >= silenceFrames;
      if (pause || frames.length >= maxFrames) {
        if (speechFrames >= minSpeechFrames) ready.push(take());
        else { frames = frames.slice(-preRollFrames); speechFrames = 0; quietFrames = 0; }
      }
    }
    leftover = data.slice(offset);
    return ready;
  }
  function flush() {
    leftover = new Float32Array(0);
    if (speechFrames >= minSpeechFrames) return take();
    frames = []; speechFrames = 0; quietFrames = 0;
    return null;
  }
  return { push, flush };
}

/** Float samples in [-1, 1] as little-endian 16-bit PCM. */
export function toPcm16(samples) {
  const view = new DataView(new ArrayBuffer(samples.length * 2));
  samples.forEach((value, index) => {
    const clipped = Math.max(-1, Math.min(1, value));
    view.setInt16(index * 2, clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff, true);
  });
  return view.buffer;
}

/** Adds dictated text after the existing note without gluing words together. */
export function appendDictation(note, text) {
  const addition = text.trim();
  if (!addition) return note;
  if (!note.trim()) return addition;
  const sentence = addition[0].toLocaleUpperCase("es") + addition.slice(1);
  return note.replace(/\s+$/, "") + (/[.!?…:]$/.test(note.trim()) ? " " : ". ") + sentence;
}

/** Linear resampling to 16 kHz; microphones usually deliver 44.1 or 48 kHz. */
export function createResampler(fromRate, toRate = DICTATION_RATE) {
  const step = fromRate / toRate;
  let position = 0;
  let previous = 0;
  return samples => {
    if (fromRate === toRate) return samples;
    const output = [];
    // position is measured from the last sample of the previous block (index -1).
    while (position < samples.length - 1 + 1e-9) {
      const index = Math.floor(position);
      const fraction = position - index;
      const left = index < 0 ? previous : samples[index];
      const right = samples[Math.min(index + 1, samples.length - 1)];
      output.push(left + (right - left) * fraction);
      position += step;
    }
    position -= samples.length;
    previous = samples[samples.length - 1] ?? previous;
    return Float32Array.from(output);
  };
}

/** Only one note can listen to the microphone at a time. */
let activeTask = null;
const listeners = new Set();
export const dictationStore = {
  get: () => activeTask,
  set(taskId) { activeTask = taskId; listeners.forEach(listener => listener()); },
  subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
};
