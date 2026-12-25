'use client';
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import clsx from 'clsx';
import { IconArrowUp, IconMic, IconX } from '@/components/ui/icons';
import { useGenie } from '@/lib/store/genie';
import { type Listening, LONGEST_S, NOTHING_HEARD, listen, voiceSupported } from '@/lib/voice';

export interface ComposerHandle { focus: (prefill?: string) => void }

type Voice = 'off' | 'starting' | 'listening' | 'writing';

/** `busy`: Genie is still answering. `off`: nothing can be sent at all. */
export const Composer = forwardRef<ComposerHandle, { onSend: (t: string) => void; busy: boolean; off?: boolean }>(function Composer({ onSend, busy, off = false }, ref) {
  const [value, setValue] = useState('');
  const [voice, setVoice] = useState<Voice>('off');
  const [problem, setProblem] = useState<string | null>(null);
  const [canListen, setCanListen] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const ta = useRef<HTMLTextAreaElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const listening = useRef<Listening | null>(null);
  // Goes up when listening is cancelled, so that a late answer is ignored.
  const attempt = useRef(0);

  useImperativeHandle(ref, () => ({
    focus: (prefill) => {
      if (prefill !== undefined) setValue(prefill);
      requestAnimationFrame(() => ta.current?.focus());
    },
  }));

  useEffect(() => setCanListen(voiceSupported()), []);
  useEffect(() => {
    useGenie.setState({ listening: voice === 'listening' });
    return () => useGenie.setState({ listening: false });
  }, [voice]);

  useEffect(() => {
    const el = ta.current;
    if (!el) return;
    el.style.height = '0px';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value, voice]);

  function submit() {
    if (!value.trim() || busy || off) return;
    onSend(value);
    setValue('');
  }

  const cancel = useCallback((message: string | null = null) => {
    attempt.current++;
    listening.current?.cancel();
    listening.current = null;
    setVoice('off');
    setProblem(message);
  }, []);

  async function startListening() {
    const mine = ++attempt.current;
    setProblem(null);
    setSeconds(0);
    setLevel(0);
    setVoice('starting');
    try {
      const l = await listen(setLevel, (message) => cancel(message));
      if (attempt.current !== mine) return l.cancel();
      listening.current = l;
      setVoice('listening');
    } catch (e) {
      if (attempt.current === mine) cancel(e instanceof Error ? e.message : 'The microphone didn’t start.');
    }
  }

  async function sendVoice() {
    const l = listening.current;
    if (!l) return;
    const mine = attempt.current;
    listening.current = null;
    setVoice('writing');
    try {
      const said = await l.stop();
      if (attempt.current !== mine) return;
      setVoice('off');
      if (said) onSend(said);
      else setProblem(NOTHING_HEARD);
    } catch (e) {
      if (attempt.current === mine) cancel(e instanceof Error ? e.message : 'I couldn’t make that out. Try again or type.');
    }
  }

  const sendNow = useRef(sendVoice);
  useEffect(() => { sendNow.current = sendVoice; });
  useEffect(() => {
    if (voice !== 'listening') return;
    const began = Date.now();
    const clock = setInterval(() => {
      // Genie was closed: nobody would see that the microphone is still on.
      if (!box.current?.getClientRects().length) return cancel();
      const s = Math.floor((Date.now() - began) / 1000);
      setSeconds(s);
      if (s >= LONGEST_S) void sendNow.current();
    }, 250);
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); cancel(); } };
    document.addEventListener('keydown', esc, true);
    return () => { clearInterval(clock); document.removeEventListener('keydown', esc, true); };
  }, [voice, cancel]);
  // A suggestion was pressed instead, and one message goes at a time.
  useEffect(() => { if (busy) cancel(); }, [busy, cancel]);
  // Leaving the page turns the microphone off.
  useEffect(() => () => { attempt.current++; listening.current?.cancel(); }, []);

  const round = 'grid size-[42px] shrink-0 place-items-center rounded-full transition-colors';
  return (
    <div ref={box}>
      <div className={clsx('flex items-end gap-1 rounded-[29px] border-2 bg-card p-1.5 transition-colors focus-within:border-brand', voice === 'listening' ? 'border-brand' : 'border-transparent')}>
        {voice === 'off' ? (
          <>
            <label htmlFor="composer" className="sr-only">Message Genie</label>
            <textarea
              id="composer"
              ref={ta}
              rows={1}
              value={value}
              // One message at a time: the next one can be written when the whole answer is there.
              readOnly={busy}
              disabled={off}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder={busy ? 'Genie is answering…' : 'What do you feel like?'}
              className="max-h-40 min-h-[42px] flex-1 resize-none bg-transparent px-3.5 py-[10px] text-[16.5px] leading-snug placeholder:text-ink-3 focus:outline-none"
              maxLength={500}
            />
          </>
        ) : (
          <>
            <button type="button" onClick={() => cancel()} aria-label="Cancel voice message" className={clsx(round, 'text-ink-3 hover:bg-paper-2 hover:text-ink')}><IconX /></button>
            <p role="status" className="flex h-[42px] min-w-0 flex-1 items-center gap-2.5 px-1 text-[15px]">
              {voice === 'listening' ? (
                <>
                  <span className="size-2.5 shrink-0 rounded-full bg-brand-2 transition-transform" style={{ transform: `scale(${1 + level})` }} aria-hidden />
                  <span className="min-w-0 truncate">Listening. Press to send</span>
                  <span className="ml-auto text-[14px] tabular-nums text-ink-3" aria-hidden>{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
                </>
              ) : <span className="text-ink-3">{voice === 'starting' ? 'Turning on the microphone…' : 'Getting your words…'}</span>}
            </p>
          </>
        )}
        {canListen && voice === 'off' && (
          <button
            type="button" onClick={() => void startListening()} disabled={busy || off} aria-label="Speak your order" title="Speak your order"
            className={clsx(round, 'text-ink-3 hover:bg-paper-2 hover:text-ink disabled:opacity-40')}
          >
            <IconMic size={20} />
          </button>
        )}
        {voice === 'off' ? (
          <button
            type="button" onClick={submit} disabled={!value.trim() || busy || off} aria-label="Send"
            className={clsx(round, 'bg-brand text-on-brand hover:bg-brand-2 disabled:bg-paper-3 disabled:text-ink-3')}
          >
            <IconArrowUp size={19} strokeWidth={2} />
          </button>
        ) : (
          <button
            type="button" onClick={() => void sendVoice()} disabled={voice !== 'listening'} aria-label="Stop and send" title="Stop and send"
            className={clsx(round, 'bg-brand text-on-brand hover:bg-brand-2 disabled:bg-paper-3 disabled:text-ink-3')}
          >
            <IconMic size={20} />
          </button>
        )}
      </div>
      {problem && <p role="alert" className="mt-1.5 px-1 text-[13.5px] text-danger">{problem}</p>}
    </div>
  );
});
