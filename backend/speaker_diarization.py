"""Conservative, local speaker labels for the separate live audio tracks.

The microphone is a known source. The system loopback may contain several
people, so its labels are anonymous until the user confirms their names.
"""
import logging
from pathlib import Path

import numpy as np

from live_audio import SAMPLE_RATE

logger = logging.getLogger("uvicorn.error")
MODEL_DIR = Path(__file__).resolve().parent / "modelos" / "diarizacion"
SEGMENTATION = MODEL_DIR / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
EMBEDDING = MODEL_DIR / "embedding.onnx"
WINDOW = 10 * SAMPLE_RATE
CLASSES = ((), (0,), (1,), (2,), (0, 1), (0, 2), (1, 2))


def available():
    return SEGMENTATION.is_file() and EMBEDDING.is_file()


def _fbank(samples):
    """80-bin, 25 ms / 10 ms log-mel features for the 3D-Speaker model."""
    samples = np.asarray(samples, dtype=np.float32) * 32768.0
    frame, hop, fft = 400, 160, 512
    if len(samples) < frame:
        samples = np.pad(samples, (0, frame - len(samples)))
    frames = np.lib.stride_tricks.sliding_window_view(samples, frame)[::hop]
    # Kaldi-style pre-emphasis and Povey window.
    frames = np.concatenate((frames[:, :1], frames[:, 1:] - .97 * frames[:, :-1]), axis=1)
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(frame).astype(np.float32), n=fft)) ** 2
    hz_to_mel = lambda hz: 1127.0 * np.log1p(hz / 700.0)
    mel_to_hz = lambda mel: 700.0 * np.expm1(mel / 1127.0)
    points = mel_to_hz(np.linspace(hz_to_mel(20), hz_to_mel(8000), 82))
    bins = np.arange(fft // 2 + 1) * SAMPLE_RATE / fft
    filters = np.zeros((80, len(bins)), dtype=np.float32)
    for i in range(80):
        left = (bins - points[i]) / max(points[i + 1] - points[i], 1)
        right = (points[i + 2] - bins) / max(points[i + 2] - points[i + 1], 1)
        filters[i] = np.maximum(0, np.minimum(left, right))
    features = np.log(np.maximum(spectrum @ filters.T, 1e-10)).astype(np.float32)
    return features - features.mean(axis=0, keepdims=True)


def _embedding(session, samples):
    features = _fbank(samples)
    value = session.run(None, {session.get_inputs()[0].name: features[None]})[0][0]
    norm = np.linalg.norm(value)
    return value / norm if norm else value


def _runs(mask):
    padded = np.pad(mask.astype(np.int8), (1, 1))
    changes = np.diff(padded)
    return zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1))


def diarize_system(samples):
    """Return anonymous voice turns; uncertain overlaps remain unlabeled.

    Pyannote's seven powerset classes describe up to three local voices per
    10-second window. 3D-Speaker embeddings link voices between windows.
    """
    if not available():
        return [], "modelo_no_instalado"
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    segmenter = ort.InferenceSession(str(SEGMENTATION), options, providers=["CPUExecutionProvider"])
    embedder = ort.InferenceSession(str(EMBEDDING), options, providers=["CPUExecutionProvider"])
    samples = np.asarray(samples, dtype=np.float32)
    windows = []
    for start in range(0, len(samples), WINDOW):
        block = samples[start:start + WINDOW]
        if len(block) < SAMPLE_RATE:
            break
        if np.sqrt(np.mean(block ** 2)) < .002:
            continue
        padded = np.pad(block, (0, WINDOW - len(block)))
        scores = segmenter.run(None, {segmenter.get_inputs()[0].name: padded[None, None]})[0][0]
        classes = np.argmax(scores[:round(len(block) / SAMPLE_RATE * len(scores) / 10)], axis=1)
        local = []
        for voice in range(3):
            mask = np.array([CLASSES[index] == (voice,) for index in classes])
            clips = []
            for first, last in _runs(mask):
                begin = max(0, round(first / len(scores) * WINDOW))
                end = min(len(block), round(last / len(scores) * WINDOW))
                if end - begin >= SAMPLE_RATE * .6:
                    clips.append(block[begin:end])
            if sum(map(len, clips)) < SAMPLE_RATE:
                continue
            voice_audio = np.concatenate(clips)
            vector = _embedding(embedder, voice_audio[:SAMPLE_RATE * 15])
            local.append((voice, vector))
        windows.append((start, classes, len(scores), local))

    centroids = []
    turns = []
    for start, classes, frame_count, local in windows:
        mapping = {}
        for voice, vector in local:
            similarities = [float(np.dot(vector, value)) for value in centroids]
            best = int(np.argmax(similarities)) if similarities else -1
            if best >= 0 and similarities[best] >= .70:
                mapping[voice] = best
                centroids[best] = (centroids[best] + vector) / 2
                centroids[best] /= max(np.linalg.norm(centroids[best]), 1e-8)
            else:
                mapping[voice] = len(centroids)
                centroids.append(vector)
        for voice, speaker in mapping.items():
            mask = np.array([CLASSES[index] == (voice,) for index in classes])
            for first, last in _runs(mask):
                begin = (start + first / frame_count * WINDOW) / SAMPLE_RATE
                end = (start + last / frame_count * WINDOW) / SAMPLE_RATE
                if end - begin >= .25:
                    turns.append((begin, end, f"remoto-{speaker + 1}"))
    return turns, "listo"


def label_segments(segments, turns):
    """Only assign a remote label when one voice dominates the whole phrase."""
    for segment in segments:
        if segment.get("hablante_id") == "microfono":
            continue
        overlaps = {}
        for begin, end, speaker in turns:
            overlaps[speaker] = overlaps.get(speaker, 0) + max(0, min(end, segment["fin"]) - max(begin, segment["inicio"]))
        ranked = sorted(overlaps.items(), key=lambda item: item[1], reverse=True)
        duration = max(segment["fin"] - segment["inicio"], .01)
        if ranked and ranked[0][1] >= .6 * duration and (len(ranked) == 1 or ranked[0][1] >= 2 * ranked[1][1]):
            segment["hablante_id"] = ranked[0][0]
    return segments
