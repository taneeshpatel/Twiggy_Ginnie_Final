'use client';
import { useState } from 'react';

/** Runs something that can fail, one at a time, and keeps the reason so the page can show it. */
export function useAttempt() {
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const attempt = async (step: () => Promise<unknown>): Promise<boolean> => {
    setProblem(null);
    setBusy(true);
    try {
      await step();
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'That didn’t work. Please try again.');
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { problem, busy, attempt };
}
