/** Why something didn't work, next to where it was tried. */
export function Problem({ text, className = '' }: { text: string | null; className?: string }) {
  return text ? <p role="alert" className={`rounded-lg bg-danger-wash px-3.5 py-2.5 text-danger ${className}`}>{text}</p> : null;
}
