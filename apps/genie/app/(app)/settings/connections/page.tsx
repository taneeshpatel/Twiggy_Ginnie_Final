'use client';
import { useEffect, useState } from 'react';
import type { AccessToken } from '@twiggy/contracts';
import { Problem } from '@/components/ui/problem';
import { Retry } from '@/components/ui/retry';
import { useAttempt } from '@/components/ui/use-attempt';
import { twiggy } from '@/lib/client';
import { IconCheck, IconCopy } from '@/components/ui/icons';

const CORE = process.env.NEXT_PUBLIC_CORE_URL;

function CopyBlock({ label, text }: { label: string; text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="overflow-hidden rounded-md border border-rule bg-card">
      <div className="flex items-center justify-between border-b border-rule px-3 py-1.5">
        <span className="font-mono text-[13px] text-ink-3">{label}</span>
        <button
          className="inline-flex items-center gap-1 text-[15px] text-ink-3 hover:text-ink"
          onClick={async () => { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
        >
          {copied ? <IconCheck size={12} /> : <IconCopy size={12} />} {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="scrollbar-thin overflow-x-auto p-3 font-mono text-[13px] leading-relaxed text-ink-2">{text}</pre>
    </div>
  );
}

export default function Connections() {
  const [tokens, setTokens] = useState<AccessToken[]>([]);
  const { problem: failed, busy, attempt } = useAttempt();
  const [fresh, setFresh] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const load = async () => {
    setProblem(null);
    try {
      setTokens(await twiggy().listTokens());
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'Couldn’t load your tokens.');
    }
  };
  const [label, setLabel] = useState('Claude Desktop');

  useEffect(() => {
    void load();
  }, []);

  const token = fresh ?? '<your token>';
  const desktop = JSON.stringify({ mcpServers: { twiggy: { command: 'npx', args: ['-y', 'mcp-remote', `${CORE}/mcp`, '--header', `Authorization: Bearer ${token}`] } } }, null, 2);
  const cursor = JSON.stringify({ mcpServers: { twiggy: { url: `${CORE}/mcp`, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);

  return (
    <div className="grid gap-6 py-3 @3xl:grid-cols-2">
      <section className="min-w-0">
        <h2 className="display text-[20px]">Order from any assistant</h2>
        <p className="mt-2 text-[14.5px] leading-relaxed text-ink-2">
          Twiggy’s tools work in Claude, Cursor or any MCP client. Create a personal token, paste it into the client, and your
          diet, allergens and budget come along. The same rules apply there as here, and orders still need a preview and your yes.
        </p>

        <form
          className="mt-4 flex gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            await attempt(async () => {
              setFresh((await twiggy().createToken(label)).token);
              await load();
            });
          }}
        >
          <label className="flex-1">
            <span className="sr-only">Token name</span>
            <input className="field" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={40} />
          </label>
          <button className="btn btn-brand h-11" disabled={busy}>Create token</button>
        </form>
        <Problem text={failed} className="mt-3" />

        {fresh && (
          <div className="mt-4 rounded-xl border border-accent bg-card p-3" role="status">
            <div className="text-[15px] font-medium">Copy it now. You won’t see it again.</div>
            <code className="mt-2 block break-all font-mono text-[13px]">{fresh}</code>
          </div>
        )}

        <ul className="mt-4 divide-y divide-rule border-y border-rule">
          {problem && <li><Retry reason={problem} onRetry={load} /></li>}
          {!problem && tokens.length === 0 && <li className="py-4 text-[13.5px] text-ink-3">No tokens yet.</li>}
          {tokens.map((t) => (
            <li key={t.id} className="flex items-center gap-3 py-3">
              <div className="min-w-0 flex-1">
                <div className="text-[15px]">{t.label}</div>
                <div className="font-mono text-[13px] text-ink-3">{t.prefix}… · created {new Date(t.created_at).toLocaleDateString('en-IN')}{t.expires_at && ` · works until ${new Date(t.expires_at).toLocaleDateString('en-IN')}`}</div>
              </div>
              <button
                className="text-[15px] text-ink-3 hover:text-accent"
                disabled={busy}
                onClick={() => void attempt(async () => { await twiggy().revokeToken(t.id); await load(); })}
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      </section>
      <section className="min-w-0 space-y-3">
        <CopyBlock label="Claude Desktop · claude_desktop_config.json" text={desktop} />
        <CopyBlock label="Cursor · .cursor/mcp.json" text={cursor} />
        <CopyBlock label="MCP Inspector" text={`npx @modelcontextprotocol/inspector\n# Transport: Streamable HTTP\n# URL: ${CORE}/mcp\n# Header: Authorization: Bearer ${token}`} />
      </section>
    </div>
  );
}
