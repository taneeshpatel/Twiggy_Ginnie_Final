import type { SVGProps } from 'react';

/* A small, consistent 1.5px-stroke icon set drawn for Twiggy. */
type P = SVGProps<SVGSVGElement> & { size?: number };
const base = ({ size = 16, ...p }: P) => ({
  width: size, height: size, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5,
  strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true, ...p,
});

export const IconArrowUp = (p: P) => <svg {...base(p)}><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5" /></svg>;
export const IconArrowRight = (p: P) => <svg {...base(p)}><path d="M3 8h10M8.5 3.5 13 8l-4.5 4.5" /></svg>;
export const IconPlus = (p: P) => <svg {...base(p)}><path d="M8 3v10M3 8h10" /></svg>;
export const IconMinus = (p: P) => <svg {...base(p)}><path d="M3 8h10" /></svg>;
export const IconX = (p: P) => <svg {...base(p)}><path d="m4 4 8 8M12 4l-8 8" /></svg>;
export const IconCheck = (p: P) => <svg {...base(p)}><path d="m3.5 8.5 3 3 6-7" /></svg>;
export const IconChevron = (p: P) => <svg {...base(p)}><path d="m6 4 4 4-4 4" /></svg>;
export const IconChevronDown = (p: P) => <svg {...base(p)}><path d="m4 6 4 4 4-4" /></svg>;
export const IconClock = (p: P) => <svg {...base(p)}><circle cx="8" cy="8" r="5.5" /><path d="M8 5v3l2 1.5" /></svg>;
export const IconPin = (p: P) => <svg {...base(p)}><path d="M8 14s4.5-4 4.5-7.5a4.5 4.5 0 1 0-9 0C3.5 10 8 14 8 14Z" /><circle cx="8" cy="6.5" r="1.5" /></svg>;
export const IconMic = (p: P) => <svg {...base(p)}><rect x="6" y="2" width="4" height="8" rx="2" /><path d="M3.5 8a4.5 4.5 0 0 0 9 0M8 12.5V14" /></svg>;
export const IconSpeaker = (p: P) => <svg {...base(p)}><path d="M3 6h2l3-2.5v9L5 10H3zM10.5 6a3 3 0 0 1 0 4M12 4.5a5 5 0 0 1 0 7" /></svg>;
export const IconStar = (p: P) => <svg {...base(p)} fill="currentColor" stroke="none"><path d="m8 2 1.8 3.8 4.2.5-3.1 2.9.8 4.1L8 11.3l-3.7 2 .8-4.1L2 6.3l4.2-.5z" /></svg>;
export const IconShield = (p: P) => <svg {...base(p)}><path d="M8 2 3 4v4c0 3 2.2 5.2 5 6 2.8-.8 5-3 5-6V4z" /><path d="m5.8 8 1.6 1.6L10.5 6.5" /></svg>;
export const IconBan = (p: P) => <svg {...base(p)}><circle cx="8" cy="8" r="5.5" /><path d="m4.2 4.2 7.6 7.6" /></svg>;
export const IconCopy = (p: P) => <svg {...base(p)}><rect x="5.5" y="5.5" width="8" height="8" rx="1.5" /><path d="M10.5 3.5V3A1.5 1.5 0 0 0 9 1.5H4A1.5 1.5 0 0 0 2.5 3v5A1.5 1.5 0 0 0 4 9.5h.5" /></svg>;
export const IconBag = (p: P) => <svg {...base(p)}><path d="M3 5.5h10l-.8 8H3.8zM5.5 5.5V4.5a2.5 2.5 0 0 1 5 0v1" /></svg>;
export const IconSearch = (p: P) => <svg {...base(p)}><circle cx="7" cy="7" r="4.5" /><path d="m10.5 10.5 3 3" /></svg>;
export const IconTerminal = (p: P) => <svg {...base(p)}><path d="m3.5 5 3 3-3 3M8.5 11.5h4" /></svg>;
export const IconHome = (p: P) => <svg {...base(p)}><path d="m2.5 7.5 5.5-5 5.5 5M4 6.5v7h8v-7M6.5 13.5V10h3v3.5" /></svg>;
export const IconUser = (p: P) => <svg {...base(p)}><circle cx="8" cy="5.5" r="2.8" /><path d="M2.8 13.8c.7-2.4 2.7-3.8 5.2-3.8s4.5 1.4 5.2 3.8" /></svg>;
export const IconReceipt = (p: P) => <svg {...base(p)}><path d="M3.5 2v12l1.5-1 1.5 1L8 13l1.5 1 1.5-1 1.5 1V2zM6 5.5h4M6 8.5h4" /></svg>;
export const IconMore = (p: P) => <svg {...base(p)} strokeWidth={2.4}><path d="M3.5 8h.01M8 8h.01M12.5 8h.01" /></svg>;
export const IconPencil = (p: P) => <svg {...base(p)}><path d="M3 13h2.6L13 5.600 10.400 3 3 10.400z" /></svg>;
export const IconFriends = (p: P) => <svg {...base(p)}><circle cx="6" cy="5.500" r="2.400" /><path d="M1.800 13c.5-2.200 2.100-3.300 4.200-3.300s3.700 1.100 4.200 3.300M10.700 3.300a2.300 2.300 0 0 1 0 4.400M12 9.900c1.200.4 1.900 1.400 2.200 3.100" /></svg>;
export const IconChat = (p: P) => <svg {...base(p)}><path d="M2.5 3h11v8H8l-3 2.5V11H2.5zM5.5 6h5M5.5 8.3h3" /></svg>;
export const IconHeart = ({ filled, ...p }: P & { filled?: boolean }) => <svg {...base(p)} fill={filled ? 'currentColor' : 'none'}><path d="M8 13.5S2.5 10.3 2.5 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.5 1.3C13.5 10.3 8 13.5 8 13.5Z" /></svg>;
