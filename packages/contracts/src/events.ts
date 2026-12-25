import type { Cart, DishCard, Order, Preview, SessionConstraints } from './schemas';

/** Events streamed from Genie (apps/api/twiggy/agent) to the browser. */
export type ToolName =
  | 'search_restaurants'
  | 'get_menu'
  | 'add_to_cart'
  | 'update_cart_item'
  | 'replace_cart_item'
  | 'remove_cart_item'
  | 'clear_cart'
  | 'view_cart'
  | 'preview_order'
  | 'place_order'
  | 'track_order'
  | 'cancel_order'
  | 'get_profile'
  | 'get_usuals';

export type StreamEvent =
  | { type: 'text'; delta: string }
  | { type: 'tool-start'; id: string; name: ToolName; args: Record<string, unknown> }
  | {
      type: 'tool-end';
      id: string;
      ok: boolean;
      ms: number;
      summary: string;
      /** Set when a guardrail rejected the call. */
      rule?: string;
      result?: unknown;
    }
  | { type: 'dishes'; title: string; dishes: DishCard[] }
  | { type: 'cart'; cart: Cart }
  | { type: 'preview'; preview: Preview }
  | { type: 'order'; order: Order }
  | { type: 'clarify'; question: string; options: string[] }
  | { type: 'notice'; tone: 'info' | 'warn' | 'block'; text: string }
  /** Genie added an allergy to the profile. */
  | { type: 'profile' }
  | { type: 'done' };

/** A saved chat with Genie, as listed. */
export interface ChatSummary { id: string; title: string; updated_at: string }

/** A saved chat, opened. `state` is what the page draws of Genie's memory. */
export interface SavedChat extends ChatSummary {
  turns: { text: string; events: StreamEvent[]; at: string }[];
  state: ChatPageState;
}

export interface ChatPageState {
  constraints: SessionConstraints;
  pending: { kind: 'preview'; preview: Preview; approvals: number } | { kind: 'cancel' | 'switch' | 'suggest' | 'raise' | 'choose' } | null;
}
