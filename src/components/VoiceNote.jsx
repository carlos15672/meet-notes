import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { Check, LoaderCircle, Mic, X } from "lucide-react";
import { DICTATION_MAX_SECONDS, createPhraseChunker, createResampler, dictationStore, toPcm16 } from "../lib/dictation.js";
import { formatClock } from "../lib/time.js";
import { transcribeDictation } from "../services/api.js";

// Collects microphone samples off the main thread and posts them in blocks.
const TAP = `class Tap extends AudioWorkletProcessor {
  constructor() { super(); this.buffer = []; this.size = 0; }
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (channel) { this.buffer.push(channel.slice(0)); this.size += channel.length; }
    if (this.size >= 2048) {
      const block = new Float32Array(this.size); let offset = 0;
      for (const part of this.buffer) { block.set(part, offset); offset += part.length; }
      this.port.postMessage(block); this.buffer = []; this.size = 0;
    }
    return true;
  }
}
registerProcessor("meet-notes-tap", Tap);`;

function microphoneMessage(error) {
  if (error?.name === "NotAllowedError" || error?.name === "SecurityError")
    return "El navegador no tiene permiso para usar el micrófono. Pulsa el candado junto a la dirección, permite el micrófono y vuelve a intentarlo.";
  if (error?.name === "NotFoundError" || error?.name === "OverconstrainedError")
    return "No se encontró un micrófono. Conecta uno y vuelve a intentarlo.";
  if (error?.name === "NotReadableError")
    return "Otra aplicación está usando el micrófono. Ciérrala o libéralo y vuelve a intentarlo.";
  return "No se pudo iniciar el micrófono. Vuelve a intentarlo.";
}

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

/**
 * Dictation for a task note. Speech is cut at natural pauses and each phrase is
 * transcribed locally with Whisper, so the text appears while the person talks.
 * Nothing is added to the note until they choose "Agregar a la nota".
 */
export default function VoiceNote({ taskId, noteId, disabled, onInsert }) {
  const id = useId();
  const active = useSyncExternalStore(dictationStore.subscribe, dictationStore.get);
  const [status, setStatus] = useState("idle"); // idle | starting | listening | finishing
  const [parts, setParts] = useState([]);
  const [pending, setPending] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const capture = useRef(null);
  const queue = useRef([]);
  const working = useRef(false);
  const idleWaiters = useRef([]);
  const partsRef = useRef([]);
  const cancelled = useRef(false);
  const controller = useRef(null);
  const startedAt = useRef(0);
  const firstPhrase = useRef(true);
  const onInsertRef = useRef(onInsert);
  const finishButton = useRef(null);
  const startButton = useRef(null);
  onInsertRef.current = onInsert;
  const busyElsewhere = active !== null && active !== taskId;
  const open = status !== "idle";

  useEffect(() => () => { cancelled.current = true; stopCapture(); controller.current?.abort(); release(); }, []);
  useEffect(() => {
    if (status !== "listening") return;
    finishButton.current?.focus();
    const timer = setInterval(() => {
      const elapsed = (performance.now() - startedAt.current) / 1000;
      setSeconds(elapsed);
      if (elapsed >= DICTATION_MAX_SECONDS) void finish("Se alcanzó el máximo de 3 minutos por dictado.");
    }, 500);
    return () => clearInterval(timer);
  }, [status]);

  function release() { if (dictationStore.get() === taskId) dictationStore.set(null); }
  function stopCapture() {
    const current = capture.current;
    if (!current) return;
    capture.current = null;
    current.node.port.onmessage = null;
    current.stream.getTracks().forEach(track => track.stop());
    void current.context.close().catch(() => {});
    const rest = current.chunker.flush();
    if (rest) enqueue(rest);
  }
  function enqueue(samples) { queue.current.push(toPcm16(samples)); void pump(); }
  async function transcribe(pcm) {
    for (let attempt = 0; ; attempt++) {
      try { return (await transcribeDictation(pcm, controller.current.signal)).texto; }
      catch (failure) {
        // Whisper may be finishing another short job; give it a moment.
        if (failure.status === 409 && attempt < 3 && !cancelled.current) { await wait(1500); continue; }
        throw failure;
      }
    }
  }
  async function pump() {
    if (working.current) return;
    working.current = true;
    while (queue.current.length && !cancelled.current) {
      setPending(queue.current.length);
      const pcm = queue.current.shift();
      try {
        const text = await transcribe(pcm);
        if (!cancelled.current && text) { partsRef.current = [...partsRef.current, text]; setParts(partsRef.current); }
      } catch (failure) {
        if (failure.name !== "AbortError" && !cancelled.current) setError(failure.message + " Lo dictado hasta ahora se conserva.");
      }
      firstPhrase.current = false;
    }
    working.current = false;
    setPending(0);
    idleWaiters.current.splice(0).forEach(resolve => resolve());
  }
  function whenIdle() {
    return working.current || queue.current.length ? new Promise(resolve => idleWaiters.current.push(resolve)) : Promise.resolve();
  }

  async function start() {
    if (busyElsewhere || open) return;
    dictationStore.set(taskId);
    cancelled.current = false; partsRef.current = []; queue.current = []; firstPhrase.current = true;
    controller.current = new AbortController();
    setParts([]); setError(""); setMessage(""); setSeconds(0); setStatus("starting");
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) throw new Error("unsupported");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (cancelled.current) { stream.getTracks().forEach(track => track.stop()); return; }
      const context = new AudioContext();
      const url = URL.createObjectURL(new Blob([TAP], { type: "application/javascript" }));
      try { await context.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
      const source = context.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(context, "meet-notes-tap");
      const mute = context.createGain(); mute.gain.value = 0;
      source.connect(node); node.connect(mute); mute.connect(context.destination);
      const chunker = createPhraseChunker();
      const resample = createResampler(context.sampleRate);
      node.port.onmessage = event => { chunker.push(resample(event.data)).forEach(enqueue); };
      capture.current = { stream, context, node, chunker };
      startedAt.current = performance.now();
      setStatus("listening");
    } catch (failure) {
      stopCapture(); release(); setStatus("idle");
      setError(failure.message === "unsupported" ? "Este navegador no permite dictar. Usa Chrome o Edge actualizados." : microphoneMessage(failure));
      startButton.current?.focus();
    }
  }
  async function finish(reason = "") {
    if (status !== "listening" || capture.current === null) return;
    setStatus("finishing");
    stopCapture();
    await whenIdle();
    if (cancelled.current) return;
    const text = partsRef.current.join(" ").trim();
    release(); setStatus("idle"); setParts([]);
    if (text) {
      onInsertRef.current(text);
      setMessage((reason ? reason + " " : "") + "Se agregó lo dictado a tu nota; se guardará automáticamente.");
      document.getElementById(noteId)?.focus();
    } else {
      setMessage((reason ? reason + " " : "") + "No se reconoció voz. Habla cerca del micrófono y vuelve a intentarlo.");
      startButton.current?.focus();
    }
  }
  function cancel() {
    cancelled.current = true;
    controller.current?.abort();
    stopCapture();
    queue.current = []; partsRef.current = [];
    idleWaiters.current.splice(0).forEach(resolve => resolve());
    release(); setStatus("idle"); setParts([]); setPending(0); setError("");
    setMessage("Dictado cancelado. Tu nota no cambió.");
    requestAnimationFrame(() => startButton.current?.focus());
  }

  if (!open) return <div className="voice-note">
    <button ref={startButton} type="button" className="button secondary" disabled={disabled || busyElsewhere} onClick={start}
      aria-describedby={id + "-help"}><Mic size={18} aria-hidden="true" />Dictar nota</button>
    <p id={id + "-help"} className="help">{busyElsewhere ? "Hay otro dictado en curso. Termínalo para dictar aquí." : "Habla y verás el texto antes de agregarlo. Se procesa en esta computadora."}</p>
    {message && <p className="help voice-message" role="status">{message}</p>}
    {error && <p className="error-message" role="alert">{error}</p>}
  </div>;

  const text = parts.join(" ");
  return <section className="voice-panel" aria-labelledby={id + "-title"} onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); cancel(); } }}>
    <div className="voice-heading">
      <span className={"voice-dot" + (status === "listening" ? " live" : "")} aria-hidden="true" />
      <h4 id={id + "-title"}>{status === "starting" ? "Activando el micrófono…" : status === "finishing" ? "Terminando de transcribir…" : "Escuchando"}</h4>
      {status !== "starting" && <span className="voice-time">{formatClock(seconds)} / {formatClock(DICTATION_MAX_SECONDS)}</span>}
    </div>
    <p className="help">Habla con normalidad; el texto aparece después de cada pausa. Pulsa Esc para cancelar.</p>
    <div className="voice-transcript" aria-live="polite" aria-label="Texto dictado">
      {text ? <p>{text}</p> : <p className="muted">{status === "starting" ? "Si el navegador lo pide, permite el uso del micrófono." : "Empieza a hablar…"}</p>}
      {pending > 0 && <p className="voice-pending"><LoaderCircle className="spinner" size={16} aria-hidden="true" />
        {firstPhrase.current ? "Preparando el reconocimiento de voz; la primera frase tarda unos segundos…" : "Transcribiendo…"}</p>}
    </div>
    {error && <p className="error-message" role="alert">{error}</p>}
    <div className="voice-actions">
      <button ref={finishButton} type="button" className="button primary" disabled={status !== "listening"} onClick={() => finish()}>
        <Check size={18} aria-hidden="true" />{status === "finishing" ? "Agregando…" : "Agregar a la nota"}</button>
      <button type="button" className="button secondary" onClick={cancel}><X size={18} aria-hidden="true" />Cancelar dictado</button>
    </div>
  </section>;
}
