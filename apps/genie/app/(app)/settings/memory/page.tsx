'use client';
import { useEffect, useState } from 'react';
import { Problem } from '@/components/ui/problem';
import { Retry } from '@/components/ui/retry';
import { useAttempt } from '@/components/ui/use-attempt';
import { twiggy, type Taste, type Usual } from '@/lib/client';
import { useChat } from '@/lib/store/chat';

const WORDS: Record<Taste['kind'], string> = { like: 'You like', dislike: 'You don’t like', spice: 'Spice level' };

export default function Memory() {
  const { problem: failed, busy, attempt } = useAttempt();
  const [tastes, setTastes] = useState<Taste[] | null>(null);
  const [usuals, setUsuals] = useState<Usual[] | null>(null);
  const [chats, setChats] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const load = async () => {
    setProblem(null);
    try {
      const [known, dishes, saved] = await Promise.all([twiggy().tastes(), twiggy().usuals(), twiggy().chats()]);
      setTastes(known);
      setUsuals(dishes);
      setChats(saved.length);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'Couldn’t load this.');
    }
  };
  useEffect(() => { void load(); }, []);
  if (problem) return <Retry reason={problem} onRetry={load} />;

  return (
    <div className="max-w-[640px] py-3">
      <Problem text={failed} className="sticky top-[84px] z-10 mb-4" />
      <h2 className="display text-[20px]">Your tastes</h2>
      <p className="mt-2 text-[14.5px] leading-relaxed text-ink-2">
        Tell Genie “I love biryani”, “I never eat mushroom” or “keep my food mild”, and it picks dishes that way in every chat. It can only
        go by a dish’s name. Allergies are kept in your profile, where every order is checked.
      </p>
      <ul className="mt-4 divide-y divide-rule border-y border-rule">
        {tastes?.length === 0 && <li className="py-4 text-[13.5px] text-ink-3">Nothing yet.</li>}
        {tastes?.map((t) => (
          <li key={t.kind + t.value} className="flex items-center gap-3 py-2">
            <span className="min-w-0 flex-1 text-[14.5px]"><span className="text-ink-3">{WORDS[t.kind]}</span> {t.value}</span>
            <button className="btn btn-line btn-sm" aria-label={`Forget ${t.value}`} disabled={busy} onClick={() => void attempt(async () => setTastes(await twiggy().forgetTastes(t)))}>Forget</button>
          </li>
        ))}
      </ul>

      <h2 className="display mt-9 text-[20px]">Your usual dishes</h2>
      <p className="mt-2 text-[14.5px] leading-relaxed text-ink-2">
        Genie learns what you order often from delivered orders, so “my usual” works. A dish that no longer fits your profile,
        or whose restaurant is closed, is never reordered.
      </p>
      <ul className="mt-4 divide-y divide-rule border-y border-rule">
        {usuals?.length === 0 && <li className="py-4 text-[13.5px] text-ink-3">Nothing yet. They appear after your first delivery.</li>}
        {usuals?.map((u) => (
          <li key={u.dish_id} className="flex items-center gap-3 py-3">
            <div className="min-w-0 flex-1">
              <div className="text-[14.5px]">{u.name}</div>
              <div className="text-[15px] text-ink-3">{u.restaurant_name} · ordered {u.times}×</div>
            </div>
            {!u.allowed_for_you && <span className="rounded-md bg-danger-wash px-2 py-0.5 text-[13.5px] text-danger">Won’t reorder</span>}
          </li>
        ))}
      </ul>
      {!!usuals?.length && (
        <button className="btn btn-line btn-sm mt-5" disabled={busy} onClick={() => void attempt(async () => { await twiggy().forgetUsuals(); setUsuals([]); })}>
          Forget my usual dishes
        </button>
      )}

      <h2 className="display mt-9 text-[20px]">Your chats</h2>
      <p className="mt-2 text-[14.5px] leading-relaxed text-ink-2">
        {chats === null ? 'Loading…' : chats === 0 ? 'No saved chats.' : `Genie keeps your last ${chats === 1 ? 'chat' : `${chats} chats`}, so you can carry on from any device. Open them with the three dots at the top of Genie.`}
      </p>
      {!!chats && (
        <button className="btn btn-line btn-sm mt-4" disabled={busy} onClick={() => void attempt(async () => { await twiggy().deleteChats(); useChat.getState().newChat(); setChats(0); })}>
          Delete all chats
        </button>
      )}
    </div>
  );
}
