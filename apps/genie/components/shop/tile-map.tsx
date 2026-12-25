'use client';
import { useEffect, useRef, useState } from 'react';

export interface Point { lat: number; lng: number }
const TILE = 256;

const project = (p: Point, z: number) => {
  const n = TILE * 2 ** z;
  const s = Math.sin((p.lat * Math.PI) / 180);
  return { x: ((p.lng + 180) / 360) * n, y: (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n };
};
const unproject = (x: number, y: number, z: number): Point => {
  const n = TILE * 2 ** z;
  return { lng: (x / n) * 360 - 180, lat: (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) * 180) / Math.PI };
};

/** Straight-line distance. */
export function kmBetween(a: Point, b: Point) {
  const rad = Math.PI / 180;
  const h = Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lng - a.lng) * rad) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}

/** The closest zoom that fits every point with room for the pins. */
function fit(points: Point[], w: number, h: number, left = 0) {
  for (let z = 15; z > 3; z--) {
    const ps = points.map((p) => project(p, z));
    const xs = ps.map((p) => p.x);
    const ys = ps.map((p) => p.y);
    if (Math.max(...xs) - Math.min(...xs) <= w - left - 130 && Math.max(...ys) - Math.min(...ys) <= h - 130) {
      return { z, x: (Math.max(...xs) + Math.min(...xs) - left) / 2, y: (Math.max(...ys) + Math.min(...ys)) / 2 };
    }
  }
  const p = project(points[0]!, 4);
  return { z: 4, ...p };
}

/**
 * A still map from OpenStreetMap tiles. With `line`, a dashed line joins the
 * points. `rider` is a dot that moves. `covered` is how much of the left side something else lies over. With `onPick`, a click or the arrow keys move the single pin.
 */
export function TileMap({ points, labels, line, rider, onPick, covered = 0, credit = 'bottom-0 right-0', className }: { points: Point[]; labels: string[]; line?: boolean; rider?: Point | null; onPick?: (p: Point) => void; covered?: number; credit?: string; className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  // While picking, the view stays put so the map doesn't jump under the pointer.
  const [view, setView] = useState<{ z: number; x: number; y: number } | null>(null);
  const side = size.w > 900 ? covered : 0;
  const spot = onPick ? null : JSON.stringify(points);

  useEffect(() => {
    const el = box.current!;
    const watch = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  useEffect(() => {
    if (!size.w) return;
    if (onPick) setView({ z: 13, ...project(points[0]!, 13) });
    else setView(fit(rider ? [...points, rider] : points, size.w, size.h, side));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `spot` stands for the points
  }, [size.w, size.h, spot]);

  // The map only moves when the rider is about to leave it.
  useEffect(() => {
    if (!rider || !size.w) return;
    setView((v) => {
      if (!v) return fit([...points, rider], size.w, size.h, side);
      const p = project(rider, v.z);
      const inside = Math.abs(p.x - v.x - side / 2) < (size.w - side) / 2 - 20 && Math.abs(p.y - v.y) < size.h / 2 - 20;
      return inside ? v : fit([...points, rider], size.w, size.h, side);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `spot` stands for the points
  }, [rider?.lat, rider?.lng, spot, size.w, size.h]);

  const left = view ? view.x - size.w / 2 : 0;
  const top = view ? view.y - size.h / 2 : 0;
  const tiles: { x: number; y: number }[] = [];
  if (view) {
    for (let x = Math.floor(left / TILE); x * TILE < left + size.w; x++) for (let y = Math.floor(top / TILE); y * TILE < top + size.h; y++) tiles.push({ x, y });
  }
  const dot = view && rider ? project(rider, view.z) : null;
  const at = view ? points.map((p) => project(p, view.z)).map((p) => ({ x: p.x - left, y: p.y - top })) : [];

  function step(dx: number, dy: number) {
    if (!view || !at[0]) return;
    onPick?.(unproject(at[0].x + left + dx, at[0].y + top + dy, view.z));
  }

  return (
    <div className={className}>
      <div
        ref={box}
        className={`relative h-full w-full overflow-hidden bg-paper-2 ${onPick ? 'cursor-crosshair' : ''}`}
        role={onPick ? 'application' : 'img'}
        tabIndex={onPick ? 0 : undefined}
        aria-label={onPick ? 'Map. Click where you live, or move the pin with the arrow keys.' : `Map${labels.length ? ` from ${labels.join(' to ')}` : ''}${rider ? ', with the rider' : ''}`}
        onClick={(e) => {
          if (!onPick || !view) return;
          const r = box.current!.getBoundingClientRect();
          onPick(unproject(e.clientX - r.left + left, e.clientY - r.top + top, view.z));
        }}
        onKeyDown={(e) => {
          const move = ({ ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, -8], ArrowDown: [0, 8] } as Record<string, [number, number]>)[e.key];
          if (!onPick || !move) return;
          e.preventDefault();
          step(...move);
        }}
      >
        {view && tiles.map((t) => (
          // eslint-disable-next-line @next/next/no-img-element -- map tiles
          <img key={`${view.z}/${t.x}/${t.y}`} src={`https://tile.openstreetmap.org/${view.z}/${t.x}/${t.y}.png`} alt="" width={TILE} height={TILE} draggable={false} className="map-tile absolute max-w-none" style={{ left: t.x * TILE - left, top: t.y * TILE - top }} />
        ))}
        {line && at.length === 2 && (
          <svg className="absolute inset-0 size-full" aria-hidden><line x1={at[0]!.x} y1={at[0]!.y} x2={at[1]!.x} y2={at[1]!.y} stroke="var(--color-brand)" strokeWidth="4" strokeDasharray="2 11" strokeLinecap="round" /></svg>
        )}
        {at.map((p, i) => (
          <span key={i} className="absolute flex -translate-x-1/2 -translate-y-full flex-col items-center" style={{ left: p.x, top: p.y }}>
            <span className="max-w-[180px] truncate rounded-[14px] bg-ink px-3 py-1.5 text-[15px] font-semibold text-white">{labels[i]}</span>
            <span className="h-3 w-[3px] bg-ink" />
          </span>
        ))}
        {dot && <span data-testid="rider-dot" className="absolute left-0 top-0 -ml-[17px] -mt-[17px] size-[34px] rounded-full border-[5px] border-white bg-brand shadow-[0_3px_10px_rgba(36,22,15,.4)] transition-transform duration-1000 ease-linear" style={{ transform: `translate(${dot.x - left}px, ${dot.y - top}px)` }} />}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className={`absolute ${credit} bg-card/90 px-1.5 py-0.5 text-[13px] text-ink-2`}>© OpenStreetMap</a>
      </div>
    </div>
  );
}
