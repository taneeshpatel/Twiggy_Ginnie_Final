'use client';
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { dateOf, timeOf } from '@/components/orders/progress';
import { IconX } from '@/components/ui/icons';
import { useChat } from '@/lib/store/chat';

export function EarlierChats({ onDone }: { onDone: () => void }) {
  const { chats, chatId, listChats, openChat, deleteChat } = useChat();
  const [problem, setProblem] = useState<string | null>(null);
  const attempt = async (step: () => Promise<void>) => {
    setProblem(null);
    try {
      await step();
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'That didn’t work. Please try again.');
      return false;
    }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when the list opens
  useEffect(() => { void attempt(listChats); }, []);

  return (
    <section aria-label="Earlier chats" className="py-3.5">
      <h3 className="display pb-2 text-[19px]">Earlier chats</h3>
      {problem && <p role="alert" className="mb-2 rounded-lg bg-danger-wash px-3 py-2 text-danger">{problem}</p>}
      {chats?.length === 0 && <p className="text-ink-2">Your chats with Genie are kept here.</p>}
      <ul className="border-t border-rule empty:hidden">
        {chats?.map((c) => (
          <li key={c.id} className={clsx('flex items-center border-b border-rule', c.id === chatId && 'bg-paper-3')}>
            <button className="min-w-0 flex-1 px-1.5 py-2.5 text-left hover:text-accent" onClick={async () => { if (await attempt(() => openChat(c.id))) onDone(); }}>
              <span className="block truncate font-semibold">{c.title}</span>
              <span className="text-[14px] text-ink-3">{dateOf(c.updated_at)}, {timeOf(c.updated_at)}</span>
            </button>
            <button aria-label={`Delete “${c.title}”`} className="grid size-9 shrink-0 place-items-center rounded-full text-ink-3 hover:bg-paper-3 hover:text-ink" onClick={() => void attempt(() => deleteChat(c.id))}><IconX /></button>
          </li>
        ))}
      </ul>
    </section>
  );
}
