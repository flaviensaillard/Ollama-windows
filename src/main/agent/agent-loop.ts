// src/main/agent/agent-loop.ts
// Legacy VBS agent loop (fallback when the python sidecar cannot start).
// P5: tool results are pushed as first-class role:'tool' messages (same
// encoding as agent-loop-sidecar); adapter-agnostic via LLMAdapter.
//
// P35: two fixes for the degraded path —
//   1. `degradedNotice`: the caller passes the REASON the sidecar could not
//      start; it is emitted as the first text event so the user (and the model,
//      via the system prompt note in handlers) knows the tool set is reduced
//      (no analyze_view, no suppress/unsuppress, no verified results).
//   2. Unique tool-call ids: two same-named calls used to collapse to
//      callId = name, so confirm cards collided and clicking one resolved the
//      other (same bug as P33 on the sidecar path).

import type { LLMAdapter } from '../llm/adapter';
import type { ChatMessage, ToolCall } from '../../shared/types';
import { generateScript } from '../scripts/generators';
import { validateScript } from '../scripts/sanitizer';
import { truncateMessages } from '../llm/context-window';
import type { ScriptEngine } from '../scripts/engine';

export interface AgentEvent {
  type: 'start' | 'text' | 'tool_start' | 'tool_result' | 'confirm_request' | 'done' | 'error';
  requestId?: string;
  backupPath?: string | null;
  text?: string;
  toolCall?: ToolCall;
  error?: string;
}

export interface AgentOptions {
  requestId?: string;
  maxRounds?: number;
  signal?: AbortSignal;
  onEvent?: (ev: AgentEvent) => void;
  /** Pre-execution backup: a wrapper around the existing `backup.ts`; failures do not block but are surfaced to the UI */
  backup?: () => Promise<string | null>;
  /** Tools that require human confirmation; returns Promise<boolean> (UI approve/reject). If omitted, the tool is executed directly */
  confirmTool?: (call: ToolCall) => Promise<boolean>;
  /** Whitelist of tools that need confirmation (defaults to destructive operations) */
  confirmList?: Set<string>;
  /** P35: why we are on the degraded VBS path — surfaced to the user before the first round */
  degradedNotice?: string;
  /** P54: explicit user-configured context-window override (in tokens) */
  contextWindow?: number;
}

const DEFAULT_CONFIRM = new Set(['cut_extrude', 'create_fillet', 'modify_dimensions', 'delete_feature']);
const TOOL_RESULT_MAX_CHARS = 4000;

function clip(s: string): string {
  return s.length > TOOL_RESULT_MAX_CHARS
    ? s.slice(0, TOOL_RESULT_MAX_CHARS) + `\n…(tronqué, ${s.length} caractères au total)`
    : s;
}

function toolMsg(call: ToolCall, resultText: string): ChatMessage {
  return { role: 'tool', toolCallId: call.id || call.name, content: resultText };
}

async function executeTool(engine: ScriptEngine, call: ToolCall): Promise<string> {
  let gen;
  try {
    gen = generateScript(call.name, call.parameters);
  } catch (err) {
    return `L'outil ${call.name} n'a pas pu générer le script : ${err instanceof Error ? err.message : String(err)}`;
  }
  const check = validateScript(gen.code, gen.language);
  if (!check.safe) return `L'outil ${call.name} a échoué au contrôle de sécurité : ${check.issues.join('; ')}`;
  const result = await engine.run(gen.code, gen.language);
  return result.success
    ? `✅ ${call.name} exécuté avec succès. ${clip(result.output || '')}`.trim()
    : `❌ ${call.name} a échoué : ${clip(result.error || 'erreur inconnue')}`;
}

export async function runAgentLoop(
  adapter: LLMAdapter,
  messages: ChatMessage[],
  engine: ScriptEngine,
  opts: AgentOptions = {},
): Promise<string> {
  const maxRounds = opts.maxRounds ?? 8;
  const confirmList = opts.confirmList ?? DEFAULT_CONFIRM;
  let history: ChatMessage[] = [...messages];
  let finalText = '';

  // Session-level backup (rollback point for the whole loop)
  let backupPath: string | null = null;
  if (opts.backup) {
    try { backupPath = await opts.backup(); } catch { backupPath = null; }
  }
  opts.onEvent?.({ type: 'start', requestId: opts.requestId, backupPath });

  // P35: never degrade silently — tell the user which engine is running and why
  if (opts.degradedNotice) {
    opts.onEvent?.({ type: 'text', text: opts.degradedNotice });
  }

  for (let round = 0; round < maxRounds; round++) {
    if (opts.signal?.aborted) throw new Error('Annulé');

    history = truncateMessages(history, '', '', opts.contextWindow);

    const resp = await adapter.chatWithTools(history, opts.signal);

    if (resp.content) {
      finalText = resp.content;
      opts.onEvent?.({ type: 'text', text: resp.content });
    }
    if (!resp.toolCalls || resp.toolCalls.length === 0) {
      opts.onEvent?.({ type: 'done', text: finalText });
      return finalText;
    }

    // P35: guarantee a unique id per call before anything keys off it (confirm
    // map, UI cards, tool messages) — two same-named calls otherwise collide.
    resp.toolCalls.forEach((c, i) => {
      if (!c.id) c.id = `${c.name}-r${round}-${i}-${Date.now().toString(36)}`;
    });

    history.push({ role: 'assistant', content: resp.content ?? '', toolCalls: resp.toolCalls });

    for (const call of resp.toolCalls) {
      if (opts.signal?.aborted) throw new Error('Annulé');

      let resultText: string;
      // P44: sole emitter of confirm_request on this path too (see agent-loop-sidecar)
      if (confirmList.has(call.name) && opts.confirmTool) {
        opts.onEvent?.({ type: 'confirm_request', toolCall: call });
        const approved = await opts.confirmTool(call);
        if (!approved) {
          resultText = `⛔ L'utilisateur a refusé ${call.name}. Ajustez le plan ou demandez-lui son intention.`;
          call.result = resultText;
          opts.onEvent?.({ type: 'tool_result', toolCall: call });
          history.push(toolMsg(call, resultText));
          continue;
        }
      }

      opts.onEvent?.({ type: 'tool_start', toolCall: call });
      resultText = await executeTool(engine, call);
      call.result = resultText;
      opts.onEvent?.({ type: 'tool_result', toolCall: call });
      history.push(toolMsg(call, resultText));
    }
  }

  opts.onEvent?.({ type: 'error', error: `Nombre maximal d'appels d'outils (${maxRounds}) atteint — arrêt.` });
  return finalText || `Opérations multiples exécutées sans convergence (limite de ${maxRounds} tours atteinte).`;
}
