import { twiggy } from '@/lib/client';

/**
 * One spoken message: `start` listens, through pauses, until `stop`, which gives back what was said.
 *
 * The recording goes to the server, where a speech model writes it down. That hears Hindi mixed with English and dish
 * names better than the browser does. Without an AI key on the server, the browser's own recognition is used.
 */
export interface Listening {
  stop: () => Promise<string>;
  cancel: () => void;
}

/** Longer recordings are sent by themselves. */
export const LONGEST_S = 120;
const RATE = 16_000;
/** Quieter than this from start to end means that nobody spoke, or the microphone is off. */
const SILENCE = 0.01;

export const NOTHING_HEARD = 'I didn’t catch that. Say it again close to the microphone, or type it.';
export const BLOCKED = 'Microphone access is blocked. Allow it next to the page’s address, then try again.';

type Recognition = {
  lang: string; interimResults: boolean; continuous: boolean;
  start(): void; stop(): void; abort(): void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null;
};
const recognition = () => {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
};
const canRecord = () => !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined';

export const voiceSupported = () => canRecord() || !!recognition();

/** `onLevel` gets how loud it is, from 0 to 1. `onProblem` is called when listening ends by itself. */
export async function listen(onLevel: (level: number) => void, onProblem: (message: string) => void): Promise<Listening> {
  // Genie reading its last answer aloud would be part of the recording.
  window.speechSynthesis?.cancel();
  const server = canRecord() && (await twiggy().voiceReady().catch(() => false));
  if (server) return record(onLevel);
  const Ctor = recognition();
  if (!Ctor) throw new Error('This browser can’t listen without an AI key on the server. You can type instead.');
  return recognise(new Ctor(), onProblem);
}

async function record(onLevel: (level: number) => void): Promise<Listening> {
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  } catch (e) {
    const denied = e instanceof DOMException && e.name === 'NotAllowedError';
    throw new Error(denied ? BLOCKED : 'No microphone found. Connect one and try again.');
  }
  const context = new AudioContext();
  const meter = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(meter);
  const wave = new Float32Array(meter.fftSize);
  const timer = setInterval(() => {
    meter.getFloatTimeDomainData(wave);
    onLevel(Math.min(1, Math.max(...wave) * 3));
  }, 80);

  const recorder = new MediaRecorder(stream);
  const pieces: Blob[] = [];
  recorder.ondataavailable = (e) => { if (e.data.size) pieces.push(e.data); };
  recorder.start();
  const release = () => {
    clearInterval(timer);
    stream.getTracks().forEach((t) => t.stop());
    void context.close();
  };
  return {
    stop: async () => {
      const ended = new Promise<void>((done) => { recorder.onstop = () => done(); });
      // Unplugging the microphone ends a recording too.
      if (recorder.state !== 'inactive') {
        recorder.stop();
        await ended;
      }
      release();
      if (!pieces.length) return '';
      const sound = await toMono(new Blob(pieces, { type: recorder.mimeType }));
      return loudest(sound) < SILENCE ? '' : (await twiggy().hear(toWav(sound))).trim();
    },
    cancel: () => {
      if (recorder.state !== 'inactive') recorder.stop();
      release();
    },
  };
}

/** Browsers record in different formats. The speech models all take WAV, and 16 kHz is what they work with. */
async function toMono(blob: Blob): Promise<Float32Array> {
  const data = await blob.arrayBuffer();
  const decoded = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(data);
  const mixer = new OfflineAudioContext(1, Math.max(1, Math.ceil(decoded.duration * RATE)), RATE);
  const source = mixer.createBufferSource();
  source.buffer = decoded;
  source.connect(mixer.destination);
  source.start();
  return (await mixer.startRendering()).getChannelData(0);
}

export function loudest(sound: Float32Array): number {
  let top = 0;
  for (const v of sound) top = Math.max(top, Math.abs(v));
  return top;
}

export function toWav(sound: Float32Array, rate = RATE): Blob {
  const view = new DataView(new ArrayBuffer(44 + sound.length * 2));
  const text = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, 'RIFF');
  view.setUint32(4, 36 + sound.length * 2, true);
  text(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // plain samples
  view.setUint16(22, 1, true); // one channel
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, 'data');
  view.setUint32(40, sound.length * 2, true);
  sound.forEach((v, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 0x7fff, true));
  return new Blob([view], { type: 'audio/wav' });
}

/** The browser's recognition stops at every pause, so it is started again until the user is done. */
function recognise(r: Recognition, onProblem: (message: string) => void): Listening {
  const said: string[] = [];
  let unfinished = '';
  let done = false;
  let finish: (() => void) | null = null;
  let ended = false;
  r.lang = 'en-IN';
  r.interimResults = true;
  r.continuous = true;
  r.onresult = (e) => {
    unfinished = '';
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const words = e.results[i]![0]!.transcript.trim();
      if (e.results[i]!.isFinal) said.push(words);
      else unfinished = `${unfinished} ${words}`.trim();
    }
  };
  r.onerror = (e) => {
    if (done || e.error === 'no-speech' || e.error === 'aborted') return;
    done = true;
    onProblem(e.error === 'not-allowed' ? BLOCKED : 'The browser stopped listening. Try again or type.');
  };
  r.onend = () => {
    if (unfinished) said.push(unfinished);
    unfinished = '';
    if (!done) {
      try { r.start(); return; } catch { /* ended for good */ }
    }
    ended = true;
    finish?.();
  };
  r.start();
  return {
    stop: () => new Promise((resolve) => {
      done = true;
      finish = () => resolve(said.join(' ').trim());
      if (ended) return finish();
      r.stop();
      setTimeout(() => finish?.(), 3000); // some browsers never say that they ended
    }),
    cancel: () => { done = true; r.abort(); },
  };
}
