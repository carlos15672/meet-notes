"""Incremental previews and a complete final transcript from aligned live PCM tracks."""
import re
import threading
import wave
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from live_audio import SAMPLE_RATE, mixed_samples, read_track, sample_count
from whisper_service import TranscriptionBusyError, transcribe_samples, transcribir_audio
from speaker_diarization import diarize_system, label_segments
from name_matching import fold

ECHO_MARGIN = 2.0
ECHO_SIMILARITY = .6
ECHO_ALL_WORDS = .7


def _words(text):
    return re.findall(r"\w+", fold(text))


def _word_heard(word, heard):
    if word in heard:
        return True
    if len(word) < 4:
        return any(word in other for other in heard)
    return any(SequenceMatcher(None, word, other).ratio() >= .75 for other in heard)


def remove_echo(microphone, system):
    """Drop microphone segments that repeat what the speakers played at the same time.

    Without headphones the microphone hears the remote voices again. The system
    track is the clean digital copy, so the microphone version is discarded.
    """
    kept, removed = [], 0
    for segment in microphone:
        words = _words(segment["texto"])
        heard = {word for other in system
                 if other["inicio"] < segment["fin"] + ECHO_MARGIN and other["fin"] > segment["inicio"] - ECHO_MARGIN
                 for word in _words(other["texto"])}
        if not words or not heard:
            kept.append(segment)
            continue
        def share(candidates):
            return sum(_word_heard(word, heard) for word in candidates) / len(candidates)
        # Short words ("y", "yo", "la") appear in almost any reply, so they only decide
        # when nearly the whole phrase repeats; content words decide otherwise.
        long_words = [word for word in words if len(word) >= 4]
        if (len(long_words) >= 2 and share(long_words) >= ECHO_SIMILARITY) or share(words) >= ECHO_ALL_WORDS:
            removed += 1
            continue
        kept.append(segment)
    return kept, removed

WINDOW = 12 * SAMPLE_RATE
TAIL = int(1.5 * SAMPLE_RATE)


class LiveTranscriber:
    def __init__(self, directory, on_segments, on_error=None):
        self.directory = Path(directory)
        self.on_segments = on_segments
        self.on_error = on_error or (lambda error: None)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._cursor = 0
        self._committed_until = 0
        self._segments = []
        self.error = ""

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join()

    def _run(self):
        while not self._stop.wait(1):
            available = min(sample_count(self.directory, "sistema"), sample_count(self.directory, "microfono"))
            if available - self._cursor < WINDOW:
                continue
            end = self._cursor + WINDOW
            samples = mixed_samples(self.directory, self._cursor, end)
            try:
                segments, _, _ = transcribe_samples(samples)
            except TranscriptionBusyError:
                continue
            except Exception as exc:
                self.error = str(exc)
                self.on_error(self.error)
                continue
            stable = end - TAIL
            additions = [{"inicio": round(self._cursor / SAMPLE_RATE + item["inicio"], 2),
                          "fin": round(self._cursor / SAMPLE_RATE + item["fin"], 2),
                          "texto": item["texto"]} for item in segments
                         if self._committed_until < self._cursor + round(item["fin"] * SAMPLE_RATE) <= stable]
            self._segments.extend(additions)
            self._committed_until = stable
            self._cursor = max(0, stable - SAMPLE_RATE)
            self.on_segments(list(self._segments))


def final_transcription(directory, user_name=None):
    directory = Path(directory)
    total = max(sample_count(directory, "sistema"), sample_count(directory, "microfono"))
    if not total:
        raise ValueError("No se capturó audio. Comprueba los dispositivos y vuelve a intentarlo.")
    if user_name is not None:
        # Transcribing each source separately keeps an overlapping remote voice
        # from being mistaken for the person at this microphone.
        tracks = {}
        language, model = "es", ""
        for track in ("microfono", "sistema"):
            samples = read_track(directory, track, 0, total)
            if np.sqrt(np.mean(samples ** 2)) < .002:
                tracks[track] = []
                continue
            segments, language, model = transcribe_samples(samples)
            tracks[track] = segments
        system = tracks["sistema"]
        tracks["microfono"], _ = remove_echo(tracks["microfono"], system)
        segments = [{**item, "hablante_id": "microfono"} for item in tracks["microfono"]]
        status = "sin_audio_remoto"
        if system:
            try:
                turns, status = diarize_system(read_track(directory, "sistema", 0, total))
                label_segments(system, turns)
            except Exception:
                import logging
                logging.getLogger("uvicorn.error").exception("No se pudo identificar a los hablantes remotos.")
                status = "error"
        segments.extend(system)
        segments.sort(key=lambda item: (item["inicio"], item["fin"]))
        if not segments:
            raise ValueError("No se reconoció voz. Comprueba los dispositivos y vuelve a intentarlo.")
        speaker_ids = sorted({item["hablante_id"] for item in system if item.get("hablante_id")})
        return {"texto": " ".join(item["texto"] for item in segments), "idioma": language,
                "duracion_segundos": round(total / SAMPLE_RATE, 2), "segmentos": segments,
                "modelo": model, "estado_hablantes": status,
                "hablantes": ([{"id": "microfono", "nombre": user_name, "origen": "microfono", "confirmado": True}]
                    if tracks["microfono"] else []) +
                    [{"id": speaker, "nombre": None, "origen": "sistema", "confirmado": False} for speaker in speaker_ids]}
    path = directory / "mezcla.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        for start in range(0, total, SAMPLE_RATE * 10):
            samples = mixed_samples(directory, start, min(total, start + SAMPLE_RATE * 10))
            output.writeframes((np.clip(samples * 32767, -32768, 32767).astype("<i2")).tobytes())
    return transcribir_audio(path)
