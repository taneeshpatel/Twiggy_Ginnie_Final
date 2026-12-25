import clsx from 'clsx';

export type Mood = 'idle' | 'think' | 'listen' | 'happy';

const BODY = 'var(--color-brand)';
const SHADE = '#d64300';
const FACE = 'var(--color-ink)';
const LEAF = 'var(--color-leaf)';

const EYES: Record<Mood, React.ReactNode> = {
  idle: (
    <>
      <g fill="#fff"><rect x="42.5" y="49" width="9" height="16" rx="4.5" /><rect x="68.5" y="49" width="9" height="16" rx="4.5" /></g>
      <path d="M56 66q4 4 8 0" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
    </>
  ),
  think: <g fill="#fff">{[46, 60, 74].map((x, i) => <circle key={x} cx={x} cy="58" r="5" className="pulse-dot" style={{ animationDelay: `${i * 0.2}s` }} />)}</g>,
  listen: <path d="M42 55v6M51 49v18M60 53v10M69 47v22M78 55v6" stroke="#fff" strokeWidth="5" strokeLinecap="round" />,
  happy: <path d="M41 60q6-9 12 0M67 60q6-9 12 0" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" />,
};

/**
 * Genie: a robot with Twiggy's curry leaf on its head and a bowl of rice in its hands. Its face says what it is doing.
 * A white edge, like a sticker's, keeps it readable on white, on orange and on the map.
 */
export function Robot({ mood = 'idle', head, className }: { mood?: Mood; head?: boolean; className?: string }) {
  const leaf = (
    <>
      <path d="M60 33V20" stroke={LEAF} strokeWidth="4.5" strokeLinecap="round" />
      <path fill={LEAF} d="M60 21c-6-5-6-13 0-19 6 6 6 14 0 19ZM58 28c-9 2-17-3-20-12 10-1 18 3 20 12ZM62 28c9 2 17-3 20-12-10-1-18 3-20 12Z" />
    </>
  );
  const body = <path d="M36 90h48l5 34a9 9 0 0 1-9 9H40a9 9 0 0 1-9-9Z" fill={BODY} />;
  const hands = <g fill={SHADE}><circle cx="32" cy="110" r="8" /><circle cx="88" cy="110" r="8" /></g>;
  const skull = (
    <>
      <g fill={SHADE}><rect x="7" y="47" width="16" height="24" rx="8" /><rect x="97" y="47" width="16" height="24" rx="8" /></g>
      <rect x="15" y="29" width="90" height="60" rx="29" fill={BODY} />
    </>
  );
  return (
    <svg viewBox={`-4 -4 128 ${head ? 98 : 144}`} aria-hidden className={clsx('overflow-visible drop-shadow-[0_7px_6px_rgba(36,22,15,.28)]', className)}>
      <g stroke="#fff" strokeWidth="9" strokeLinejoin="round" className="robot-edge">{leaf}{skull}{!head && <>{body}{hands}</>}</g>
      {leaf}
      {!head && body}
      {skull}
      <rect x="27" y="39" width="66" height="39" rx="19.5" fill={FACE} />
      {!head && (
        <>
          <path d="M41 105c2-10 10-13 19-13s17 3 19 13Z" fill="#fff" />
          <g fill={LEAF}><circle cx="54" cy="98" r="2.6" /><circle cx="66" cy="97" r="2.6" /></g>
          <circle cx="60" cy="101" r="2.2" fill={BODY} />
          <path d="M34 104h52c0 13-10 21-26 21s-26-8-26-21Z" fill={FACE} />
          {hands}
        </>
      )}
      {EYES[mood]}
    </svg>
  );
}
