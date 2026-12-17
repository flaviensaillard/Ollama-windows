// src/main/agent/agent-loop-sidecar.ts
//
// Mature agent loop: the single source of truth for tools is `sidecar.list_tools()`,
// and execution happens via `sidecar.call()`.
//
// P5 changes:
//   - Tool results are pushed as first-class `role:'tool'` messages (toolCallId +
//     content) instead of the role:'system'+toolCalls hack. Adapters map them 1:1
//     to the OpenAI `role:'tool'` / Anthropic `tool_result` wire formats.
//   - Truncation safety moved into truncateMessages (block-aware); the loop only
//     keeps a thin guard against a tool-result-first history.
//   - Adapter-agnostic: accepts any LLMAdapter with chatWithTools (OpenAI AND
//     Anthropic protocols both drive the loop now).
//   - Session backup: `opts.backup` is invoked lazily before the FIRST destructive
//     tool executes, giving the whole session a rollback point (parity with the
//     legacy VBS loop). Surfaced to the UI via a `backup` event.
//   - Convergence nudge: when 3 rounds remain, a system note asks the model to
//     wrap up; on hitting maxRounds a final no-tools turn produces a summary of
//     what was changed instead of a bare "did not converge".
//
// P18 (vision priority reversed): a multimodal MAIN model reads the screenshot
//   DIRECTLY (lossless) — the dedicated vision model is now only the FALLBACK for
//   when the main model can't see images. Old order preferred the vision model even
//   when the main model was multimodal, which threw away detail via image→text.

import type { LLMAdapter } from '../llm/adapter';
import type { ChatMessage, ToolCall, VisionConfig } from '../../shared/types';
import type { SWSidecar } from '../com/sw-sidecar';
import { truncateMessages } from '../llm/context-window';
import { withRetry } from './retry';
import { analyzeImage } from '../llm/vision';
import { stripThinking } from '../llm/thinking';
import { ANALYZE_CHECKLIST } from '../llm/prompts';
import type { LLMResponse } from '../../shared/types';
import { lintMacro, formatLintIssues } from '../scripts/macro-lint';
import { validateScript } from '../scripts/sanitizer';

export interface AgentEvent {
  type: 'start' | 'text' | 'text_delta' | 'reasoning_delta' | 'tool_pending' | 'tool_start'
    | 'tool_result' | 'confirm_request' | 'image' | 'backup' | 'thinking' | 'done' | 'error';
  /** P51: streamed fragment (text_delta / reasoning_delta) or pending tool name */
  chunk?: string;
  name?: string;
  /** P44: 1-based round index, sent with 'thinking' so the UI can show live progress */
  round?: number;
  requestId?: string;
  text?: string;
  toolCall?: ToolCall;
  backupPath?: string | null;
  error?: string;
}

export interface SidecarAgentOptions {
  requestId?: string;
  /** P131: model id + the system prompt the adapter sends — truncation budgets for them */
  model?: string;
  systemPrompt?: string;
  maxRounds?: number;
  signal?: AbortSignal;
  onEvent?: (ev: AgentEvent) => void;
  /** Confirmation gate for destructive tools */
  confirmTool?: (call: ToolCall) => Promise<boolean>;
  /** P43: approval strictness — 'strict' asks for every tool · 'normal' destructive only
   *  (previous behaviour) · 'permissive' irreversible only · 'auto' never asks. */
  approvalMode?: 'strict' | 'normal' | 'permissive' | 'auto';
  /** P115: prompt reinforcement level. L2 = current single system prompt;
   *  L3 injects the tool-calling rules EVERY round (strong nudge for models that
   *  drift into narration instead of calling tools — MiniMax M3 was caught
   *  fabricating tool results without ever invoking them). */
  promptMode?: 'L1' | 'L2' | 'L3';
  /** P107: live reader for the LATEST saved approval mode (settings hot-reload). */
  getApprovalMode?: () => 'strict' | 'normal' | 'permissive' | 'auto' | undefined;
  /** P5: lazy session backup — called once, right before the first destructive tool runs */
  backup?: () => Promise<string | null>;
  /** P18: main model can read images directly (preferred, lossless). */
  mainModelVision?: boolean;
  /** Fallback vision model (image-to-text) for when the main model is not multimodal. */
  visionConfig?: VisionConfig;
  /** Convert a local image path returned by the sidecar into a data URL (handlers implement this via Electron's nativeImage) */
  imageToDataUrl: (imagePath: string, format: string) => string;
  /** P54: explicit user-configured context-window override (in tokens) */
  contextWindow?: number;
  /** P70: tool names the user switched off in the Tools tab — filtered out before the
   *  request is built, so the model never sees them and cannot ask for them. */
  disabledTools?: string[];
  /** P58: VBA/VBScript runner for the run_macro escape hatch. Omit to withhold the tool. */
  runMacro?: (code: string) => Promise<{ success: boolean; output?: string; error?: string }>;
}

const TOOL_RESULT_MAX = 4000;

// P115 L3: re-injected into history EVERY round. Kept as a standalone constant so
// the strong mode is a one-line toggle — weak/standard modes keep the single
// system prompt and never see this.
const L3_TOOL_RULES = `[STRONG PROMPT MODE] You are operating SolidWorks through tools RIGHT NOW.

Rules for this turn — read them before acting:
1. To do anything to the model you MUST call a tool. Never narrate an action you did not actually invoke. "I will create the plate" is not a result — call build_part or start_sketch + extrude.
2. Every tool call returns a real result with a real _verified field. Your report may ONLY repeat what the tool actually returned. If a tool was not called, you did not do it — say what you intend, then call it.
3. If you are unsure which tool fits, call list_features / sw_status / read_guidance first — cheap queries beat guessing.
4. Do not invent tool outputs, warnings, or feature names. Fabricated results are the worst failure mode: they look done but leave nothing real in the model.
5. Work in stages: sketch → extrude/cut → verify (list_features / bounding_box / analyze_view). After each stage, call the next tool; do not stall waiting for permission.
6. When a tool errors, report the ORIGINAL error text and stop that path — do not silently retry with invented variations.`;
// v14 : le modèle en FR appelait « analyze_vue » (variante inventée) → outil
// inconnu → « Je continue. » à vide. On normalise avant tout dispatch.
const TOOL_ALIASES: Record<string, string> = {
  analyze_vue: 'analyze_view',
  capture_vue: 'capture_view',
  list_vues: 'list_drawing_views',
  list_vues_du_plan: 'list_drawing_views',
  auditer_le_plan: 'audit_drawing',
  audit_le_plan: 'audit_drawing',
};

const VIRTUAL_TOOLS = [
  {
    type: 'function',
    function: {
      name: 'analyze_view',
      description:
        'Ask a specific question about the current SolidWorks view. It captures a screenshot and '
        + 'answers your question about it — call it repeatedly to ask follow-up questions and drill in. '
        + 'To interrogate the SAME snapshot across several questions (so the view cannot drift between them), '
        + 'pass recapture:false to reuse the last screenshot; to look from a new angle first call '
        + 'set_view_orientation / rotate_view, then analyze_view (recapture defaults to true). '
        + 'For DRAWING sheets, systematically check in your questions: axis/centre lines present '
        + 'on every cylinder and hole, ONE thread depth dimension per tapped hole, complete '
        + 'title block, and remember hatching = section only (never knurling).',
      parameters: {
        type: 'object',
        properties: {
          question: { type: 'string', description: 'The specific question you want answered about the view' },
          recapture: {
            type: 'boolean',
            description: 'true (default) = screenshot the current view; false = reuse the previous screenshot to ask a follow-up about the same snapshot',
            default: true,
          },
        },
        required: ['question'],
      },
    },
  },
  {
    type: 'function',
    function: {
      name: 'run_macro',
      description:
        'ESCAPE HATCH — run a raw SolidWorks VBScript macro. Use ONLY for what the dedicated '
        + 'tools do not cover (drawings and detailing, complex swept/lofted surfaces, '
        + 'equation-driven curves, bulk edits across many features). For ordinary modelling the '
        + 'tools are strictly better: they convert mm for you, search the API arity this machine '
        + 'accepts, pick faces and edges by meaning, and report the REAL error instead of '
        + 'silently doing nothing. A static check runs first and REFUSES code that passes '
        + 'millimetres to metre-based APIs or opens with On Error Resume Next. '
        + 'Write the body only — no Sub main() wrapper. swApp (the SolidWorks application), '
        + 'Part and swModel (both = the active document) are bound for you. A runtime error '
        + 'stops the macro and is reported with the line it stopped on; a macro has no other '
        + 'way to return data than WScript.Echo, which comes back as the tool output.',
      parameters: {
        type: 'object',
        properties: {
          code: { type: 'string', description: 'VBScript macro body. Lengths in METRES (40mm = 0.04). No On Error Resume Next.' },
          purpose: { type: 'string', description: 'One line on what this macro does — shown on the approval card' },
        },
        required: ['code'],
      },
    },
  },
];

function errText(e: unknown): string {
  if (e instanceof Error) return e.message;
  if (e && typeof e === 'object') {
    const o = e as any;
    return o.message || o.error?.message || JSON.stringify(o);
  }
  return String(e);
}

function clip(s: string): string {
  return s && s.length > TOOL_RESULT_MAX ? s.slice(0, TOOL_RESULT_MAX) + '…(truncated)' : s;
}

function fmtResult(name: string, r: { ok: boolean; data?: any; error?: string; code?: string; durationMs?: number }): string {
  if (r.ok) return `✅ ${name}: ${clip(JSON.stringify(r.data ?? {}, null, 0))}`;
  const code = r.code ? `[${r.code}] ` : '';
  const hint = r.code === 'NO_DOCUMENT' ? ' → call new_part / open_document first'
    : r.code === 'STALE_STATE' ? ' → the document changed; re-read with list_features / list_faces before acting'
    : r.code === 'NO_CONNECTION' ? ' → SolidWorks is not reachable; ask the user to open it'
    : r.code === 'TIMEOUT' ? ' → the operation may have COMPLETED; call list_features before retrying (a retry would build it twice)'
    : '';
  return `❌ ${name} failed: ${code}${clip(r.error ?? 'unknown error')}${hint}`;
}

/** P5: canonical tool-result message */
function toolMsg(call: ToolCall, resultText: string): ChatMessage {
  return { role: 'tool', toolCallId: call.id || call.name, content: resultText };
}

export async function runSidecarAgent(
  adapter: LLMAdapter,
  messages: ChatMessage[],
  sidecar: SWSidecar,
  opts: SidecarAgentOptions,
): Promise<string> {
  const maxRounds = opts.maxRounds ?? 24; // P30: 12 was too tight for real modeling sessions
  let history: ChatMessage[] = [...messages];
  let nudged = false;
  // v15: auto-relances quand le fournisseur tronque la sortie (finish_reason=length)
  let autoContinues = 0;
  let lastHadReasoning = false;
  let finalText = '';
  let backupDone = false;
  // P125: surface SolidWorks version advisory once per session
  let advisoryShown = false;
  // P133: "a second, hidden SolidWorks was started" notice — once per session
  let connectionShown = false;
  // P131: op_ids are namespaced per run. The sidecar's idempotency cache outlives a chat
  // session, and some providers restart their tool-call ids every conversation (Kimi's
  // `functions.<name>:<n>`) — a bare call.id could hand a NEW call an OLD session's result.
  const runNonce = Math.random().toString(36).slice(2, 10);

  // P19: cache the most recent screenshot so a (pure-text or multimodal) model can
  // ask several follow-up questions about the SAME snapshot without re-capturing.
  let lastCapture: string | null = null;

  // P47: the user can attach screenshots ("this fillet is on the wrong edge"). A
  // multimodal main model reads them as-is; for a text-only main model we run each
  // image through the configured vision model and fold its description into the text,
  // so pointing at a picture works on every provider.
  if (!opts.mainModelVision) {
    for (const msg of history) {
      if (msg.role !== 'user' || !msg.images?.length) continue;
      const shots = msg.images;
      delete msg.images;
      if (!opts.visionConfig) {
        msg.content = `${msg.content}\n\n（L'utilisateur a joint ${shots.length} image(s) : le modèle principal ne supporte pas les images et aucun modèle visuel de secours n'est configuré. Demandez à l'utilisateur de le faire dans « Réglages → Compréhension visuelle », ou décrivez le problème en texte.）`;
        continue;
      }
      for (let i = 0; i < shots.length; i++) {
        try {
          const desc = await analyzeImage({
            question: msg.content || 'Décrivez en détail le contenu de cette image et les problèmes visibles.',
            imageDataUrl: shots[i],
            config: opts.visionConfig,
            signal: opts.signal,
          });
          msg.content = `${msg.content}\n\n[Analyse visuelle de l'image ${i + 1} jointe par l'utilisateur]${clip(stripThinking(desc) || desc)}`;
        } catch (e) {
          msg.content = `${msg.content}\n\n(Échec de l'analyse de l'image ${i + 1} : ${errText(e)})`;
        }
      }
    }
  }

  await sidecar.start();
  const sidecarTools = await sidecar.listTools(false);
  // P70: withhold what the user switched off. Filtering here rather than in the UI means
  // a disabled tool is genuinely unavailable — the model is never told it exists, which
  // enforces the risk decision AND shortens the list it has to choose from (a shorter
  // list measurably improves tool choice).
  const off = new Set(opts.disabledTools ?? []);
  const tools = [
    // P58: only advertise run_macro when a runner exists — a tool the model can call but
    // that cannot execute is worse than no tool at all.
    ...VIRTUAL_TOOLS.filter((t) => t.function.name !== 'run_macro' || !!opts.runMacro),
    ...sidecarTools,
  ].filter((t: any) => !off.has(t?.function?.name));
  // P131: text that rides along with every request besides the history
  const overhead = (opts.systemPrompt ?? '') + JSON.stringify(tools);
  // P115: every advertised tool name — the audit scans narration for these.
  const toolNames = new Set(tools.map((t: any) => t?.function?.name).filter(Boolean));
  const destructive = new Set(
    sidecarTools.filter((t) => t.x_meta?.destructive).map((t) => t.function.name),
  );

  // P43: which calls stop for approval. 'auto' runs unattended — the lazy session backup
  // below is what makes that safe (the whole run stays rollback-able). 'permissive' still
  // gates operations a feature-tree rollback cannot undo (file writes, deletions).
  // P107: the mode itself is read LIVE per call (opts.getApprovalMode) so a settings
  // change applies to this running session immediately — no session-start snapshot.
  const IRREVERSIBLE = new Set([
    'delete_feature', 'save_as', 'save_document', 'export_file', 'export_stl',
    // P107: shell is opt-in via Settings, and even then EVERY call confirms —
    // arbitrary command execution is the widest blast radius in the toolset.
    'run_shell',
  ]);
  const wantsConfirm = (name: string): boolean => {
    if (!opts.confirmTool) return false;
    // P107: read the LATEST saved approval mode on every call — a settings change
    // made while this session is running applies immediately (issue #1). Falls back
    // to the session-start snapshot when no live cache exists.
    const mode = opts.getApprovalMode?.() ?? opts.approvalMode ?? 'normal';
    if (mode === 'auto') return false;
    if (mode === 'strict') return true;
    // P58: a raw macro bypasses every runtime guard the tools provide, so it asks for
    // approval in every mode except AUTO — regardless of strictness.
    if (name === 'run_macro') return true;
    if (mode === 'permissive') return IRREVERSIBLE.has(name);
    return destructive.has(name) || IRREVERSIBLE.has(name);
  };

  /** Lazy one-shot backup before anything destructive touches the document */
  const ensureBackup = async () => {
    if (backupDone || !opts.backup) return;
    backupDone = true;
    try {
      const p = await opts.backup();
      opts.onEvent?.({ type: 'backup', backupPath: p });
    } catch {
      opts.onEvent?.({ type: 'backup', backupPath: null });
    }
  };

  opts.onEvent?.({ type: 'start', requestId: opts.requestId });

  // P115: tool-call audit trail — every REAL tool invocation is recorded here.
  // When the model's narration claims a tool that was never actually called
  // (MiniMax M3 fabricated results without invoking tools), we catch it and
  // inject a correction instead of letting the lie stand.
  const actualCalls = new Set<string>();
  const addCall = (name: string) => actualCalls.add(name);

  for (let round = 0; round < maxRounds; round++) {
    if (opts.signal?.aborted) throw new Error('Annulé');
    // P131: the request also carries the system prompt and every tool schema — count them
    // (they never were: the prompt slot got '' and the model slot got the request id).
    history = truncateMessages(history, overhead, opts.model ?? '', opts.contextWindow);
    // Thin guard (block-aware truncation should already prevent this)
    while (history.length > 0 && (history[0].role === 'tool' || (history[0].role === 'system' && history[0].toolCalls?.length))) {
      history.shift();
    }

    // P115 L3: inject the tool-calling rules EVERY round. A model that drifts
    // into narration forgets the contract between rounds; re-stating it keeps it
    // in the active context window instead of buried in the first system prompt.
    if (opts.promptMode === 'L3') {
      history.push({
        role: 'system',
        content: L3_TOOL_RULES,
      });
    }

    // Convergence nudge when the budget is nearly spent
    if (round === maxRounds - 3) {
      history.push({
        role: 'system',
        content: `(Plus que ${maxRounds - round} tour(s) d'appels d'outils. Convergez vite : terminez les étapes critiques restantes, ou arrêtez les outils et résumez l'avancement et l'état du modèle.)`,
      });
    }

    // P44: this call blocks for tens of seconds; tell the UI so it can show a live

    // "thinking · round N" indicator instead of freezing after the last tool card.

    opts.onEvent?.({ type: 'thinking', round: round + 1 });

    // P51: stream when the adapter supports it — the model can think for a minute, and a

    // frozen window with no output is indistinguishable from a hang. Reasoning goes to its

    // own channel so it can be collapsed and kept out of the history.

    // P107: a transient network failure (timeout / DNS / connect reset) is NOT a
    // reason to abandon the whole session — the issue reporter watched the loop die
    // on one timeout instead of retrying. Retry the model turn up to 2× with backoff;
    // only a persistent failure propagates.
    const resp = await runTurnWithRetry(adapter, history, tools, opts);

    lastHadReasoning = !!(resp.reasoning ?? '').trim();

    if (resp.content) resp.content = stripThinking(resp.content);

    // P115: audit the narration against the REAL call trail. If the model's text
    // claims a tool was called (past-tense result phrasing) that we never actually
    // invoked, inject a correction so the lie does not stand — this is the
    // MiniMax M3 hallucination case (fabricated warning/result without any call).
    if (opts.promptMode === 'L3' && resp.content && !resp.toolCalls?.length) {
      const claimed = auditClaimedCalls(resp.content, toolNames, actualCalls);
      if (claimed.length > 0) {
        history.push({
          role: 'system',
          content: `[AUDIT] You wrote that ${claimed.join(', ')} was called/returned, but the system has NO record of those calls. You may describe what you INTEND to do, but you must not report tool results that were never invoked. Actually call the tool, or say plainly that it was not executed.`,
        });
        // Feed the corrected history back immediately so the next turn knows.
        continue;
      }
    }

    if (resp.content && !resp.streamed) {
      finalText = resp.content;
      opts.onEvent?.({ type: 'text', text: resp.content });
    }
    if (!resp.toolCalls || resp.toolCalls.length === 0) {
      // v15: the provider cut the output mid-sentence (finish_reason=length) — the
      // user used to type "Continue" by hand after every long answer. Relance the
      // model automatically; cap at 3 so a pathological loop still ends the turn.
      if (resp.finishReason === 'length' && (resp.content ?? '').trim() && autoContinues < 3) {
        autoContinues++;
        history.push({ role: 'assistant', content: resp.content ?? '', reasoning: resp.reasoning });
        history.push({ role: 'user', content: 'Continue.' });
        continue;
      }
      // P80: a reasoning model can spend an entire round thinking and return NO content
      // and NO tool calls. That is a real API outcome, not an error — but the loop had no
      // branch for it, so the turn fell through to "done" with nothing to show, or threw.
      // Nudge once with the reasoning acknowledged, so the model converts its thinking
      // into an action instead of restarting it.
      if (!nudged && !(resp.content ?? '').trim() && (resp.reasoning ?? '').length > 200) {
        nudged = true;
        history.push({
          role: 'user',
          content: "Vous avez déjà réfléchi au plan : appelez directement les outils pour l'exécuter. Ne réanalysez pas, aucune approbation n'est nécessaire ;"
                 + "si un outil est indisponible, exécutez les autres étapes puis dites-moi honnêtement laquelle n'a pas été faite.",
        });
        continue;
      }
      // P46: models habitually write the plan and STOP, waiting for approval that was
      // never asked for — the user then has to type "continue". Nudge once: push the
      // plan into history and tell it to proceed. Only on the first round, and only
      // once, so a genuine "I have a question for you" answer still ends the turn.
      if (round === 0 && !nudged && (resp.content ?? '').length > 80 && !looksLikeQuestion(resp.content ?? '')) {
        nudged = true;
        history.push({
          role: 'assistant',
          content: resp.content ?? '',
          reasoning: resp.reasoning,  // P101: keep continuity for DeepSeek/MiniMax
        });
        history.push({
          role: 'user',
          content: "Continuez selon le plan ci-dessus en appelant les outils maintenant. Aucune approbation n'est nécessaire : le système me demandera automatiquement confirmation pour les opérations destructrices.",
        });
        continue;
      }
      opts.onEvent?.({ type: 'done', text: finalText });
      return finalText;
    }

    // P33: guarantee a unique id per tool call. Without it, two same-named calls
    // (e.g. the model retrying cut_extrude) both collapse to callId=name, so the
    // confirm cards collide and clicking one resolves the other.
    resp.toolCalls.forEach((c, i) => {
      if (!c.id) c.id = `${c.name}-r${round}-${i}-${Date.now().toString(36)}`;
    });

    // P101: retain the reasoning on the assistant message — DeepSeek (tool-call turns)
    // and MiniMax M3 (interleaved thinking) require it back in history for continuity.
    // content is already stripped of <think>; reasoning rides along separately and the
    // request builder re-attaches it in the provider's dialect.
    history.push({
      role: 'assistant',
      content: resp.content ?? '',
      reasoning: resp.reasoning,
      toolCalls: resp.toolCalls,
    });

    for (const call of resp.toolCalls) {
      if (opts.signal?.aborted) throw new Error('Annulé');
      addCall(call.name);  // P115: audit trail — this tool was REALLY invoked
      call.name = TOOL_ALIASES[call.name] ?? call.name;  // v14: FR aliases (analyze_vue → analyze_view)

      // P107: guard EVERY call — an exception here (RPC timeout, SW hiccup) used to
      // abort the whole loop, leaving the remaining tool_calls WITHOUT tool responses
      // in history. The next "继续" then died with "assistant message with 'tool_calls'
      // must be followed by tool messages". A failed tool is an outcome, not a crash:
      // record it and move on so the protocol stays valid.
      try {
        if (off.has(call.name)) {
          // Not advertised, so this is the model recalling a name from elsewhere. Say so
          // plainly instead of executing it.
          const resultText = `⛔ ${call.name} a été désactivé par l'utilisateur dans l'onglet Outils et n'est pas disponible pour cette session. Utilisez un autre outil, ou dites à l'utilisateur de l'activer.`;
          call.result = resultText;
          opts.onEvent?.({ type: 'tool_result', toolCall: call });
          history.push(toolMsg(call, resultText));
          continue;
        }

        // P58: macro escape hatch — lint, confirm, back up, then run through the VBS engine

        if (call.name === 'run_macro') {

          const resultText = await handleRunMacro(call, opts, ensureBackup);

          call.result = resultText;

          opts.onEvent?.({ type: 'tool_result', toolCall: call });

          history.push(toolMsg(call, resultText));

          continue;

        }


        // Vision tool on its own path
        if (call.name === 'analyze_view') {
          const { resultText, imageMessage, capture } = await handleAnalyzeView(call, sidecar, opts, lastCapture);
          if (capture) lastCapture = capture;
          call.result = resultText;
          opts.onEvent?.({ type: 'tool_result', toolCall: call });
          // Tool result must immediately follow assistant.tool_calls; the image goes after as its own user message
          history.push(toolMsg(call, resultText));
          if (imageMessage) history.push(imageMessage);
          continue;
        }

        // Confirmation gate (P43: scope depends on the configured approval mode).
        // P44: the ONLY place confirm_request is emitted — handlers.ts emitted it a SECOND
        // time inside requestUserConfirm, which is why one call produced two identical cards.
        if (wantsConfirm(call.name)) {
          opts.onEvent?.({ type: 'confirm_request', toolCall: call });
          // wantsConfirm() guarantees opts.confirmTool is defined when it returns true
          const ok = await opts.confirmTool!(call);
          if (!ok) {
            const r = `⛔ L'utilisateur a refusé l'exécution de ${call.name}`;
            call.result = r;
            history.push(toolMsg(call, r));
            opts.onEvent?.({ type: 'tool_result', toolCall: call });
            continue;
          }
        }

        // P5: rollback point before the first destructive execution
        if (destructive.has(call.name)) await ensureBackup();

        opts.onEvent?.({ type: 'tool_start', toolCall: call });
        // P125: op_id idempotency — same call.id on retry returns the cached result.
        // P130: onStillRunning callback fires every time the sidecar sends a progress
        // heartbeat; we surface a "still running" note in the chat so the user knows the
        // tool is genuinely progressing instead of just hanging.
        // P131: one note per minute of waiting (heartbeats arrive every 15 s), and Stop
        // abandons the wait instead of leaving the run stuck until the app restarts.
        let lastNote = 0;
        const r = await sidecar.call(call.name, call.parameters, {
          opId: `${runNonce}:${call.id}`,
          signal: opts.signal,
          onStillRunning: (ms) => {
            if (ms - lastNote < 60_000) return;
            lastNote = ms;
            opts.onEvent?.({ type: 'text', text: `\n[${call.name}] toujours en cours (${Math.round(ms / 1000)} s) — SolidWorks travaille, veuillez patienter…\n` });
          },
        });
        // P130: stash the wall-clock duration on the call so the UI card and the session
        // export can show it.
        call.durationMs = r.durationMs;
        // P133: the sidecar is driving a SolidWorks instance the user did not open (COM
        // started a hidden second one) — tell the user once, in plain words
        if (r.data?._connection && !connectionShown) {
          connectionShown = true;
          opts.onEvent?.({ type: 'text', text: `\n⚠️ ${r.data._connection}\n` });
        }
        // P125: surface unverified SolidWorks version advisory once
        if (r.ok && r.data?._advisory && !advisoryShown) {
          advisoryShown = true;
          opts.onEvent?.({ type: 'text', text: `⚠️ ${r.data._advisory.note}` });
        }
        const resultText = fmtResult(call.name, r);
        call.result = resultText;
        opts.onEvent?.({ type: 'tool_result', toolCall: call });
        history.push(toolMsg(call, resultText));
      } catch (e) {
        // P107: never let a tool exception break the tool_calls→tool protocol.
        const resultText = `❌ ${call.name} failed: ${errText(e)}`;
        call.result = resultText;
        opts.onEvent?.({ type: 'tool_result', toolCall: call });
        history.push(toolMsg(call, resultText));
      }
    }
  }

  // Out of rounds — force a final no-tools summary turn so the user learns what actually changed
  try {
    // P107: repair the protocol before the summary turn — if the loop exited with an
    // assistant turn whose tool_calls never got responses (mid-round abort, a throw
    // from a path not covered by the per-call guard above), the API rejects the next
    // request with "assistant message with 'tool_calls' must be followed by tool
    // messages". Scan backwards from the tail and answer any orphaned call_ids.
    history = truncateMessages(history, overhead, opts.model ?? '', opts.contextWindow);
    for (let i = history.length - 1; i >= 0; i--) {
      const m = history[i];
      if (m.role !== 'assistant' || !m.toolCalls?.length) continue;
      const answered = new Set(
        history.slice(i + 1).filter((t) => t.role === 'tool').map((t) => t.toolCallId),
      );
      const orphans = m.toolCalls.filter((c) => !answered.has(c.id ?? c.name));
      if (!orphans.length) break; // this assistant turn is fully answered; nothing older can be orphaned past it
      for (const c of orphans) {
        const resultText = `⚠️ ${c.name} non exécuté (la session s'est terminée en plein appel d'outil) — relancez si nécessaire.`;
        history.push(toolMsg(c, resultText));
      }
      break;
    }
    history.push({
      role: 'system',
      content: "(Nombre maximal d'appels d'outils atteint. N'appelez plus d'outils : résumez ce qui a été fait, l'état actuel du modèle et ce qui reste à faire.)",
    });
    // P131: pass the real tool list — Anthropic rejects a history containing tool_use /
    // tool_result blocks when the request declares no tools, so on every Claude model
    // this summary 400'd and was silently lost. The system note above forbids calls.
    const summary = await adapter.chatWithTools(history, opts.signal, tools);
    if (summary.content) {
      finalText = summary.content;
      opts.onEvent?.({ type: 'text', text: summary.content });
    }
  } catch { /* summary is best-effort */ }

  opts.onEvent?.({ type: 'error', error: `Nombre maximal de tours (${maxRounds}) atteint — arrêt.` });
  // P80: distinguish "ran out of rounds while working" from "produced nothing at all" —
  // they need different responses from the user, and lumping them together as one message
  // hid the second case entirely.
  if (!finalText.trim()) {
    const msg = `Le modèle n'a produit aucune action exécutable pendant ${maxRounds} tours`
      + `（dernier tour : ${lastHadReasoning ? 'seulement de la réflexion, aucun appel d\'outil' : 'réponse vide'}）。`
      + "La tâche est peut-être trop vague ou le niveau de raisonnement trop élevé — divisez la tâche, ou baissez le raisonnement dans les réglages.";
    opts.onEvent?.({ type: 'error', error: msg });
    return msg;
  }
  return finalText;
}

interface AnalyzeViewResult {
  resultText: string;
  /** Path A: image as a standalone user message; the caller pushes it after the tool result */
  imageMessage?: ChatMessage;
  /** P19: the data URL just captured, so the loop can cache it for follow-up questions */
  capture?: string;
}

/** P58: run_macro — the guarded path for raw VBScript.
 *
 *  Order matters: lint BEFORE the confirmation card, so the user is never asked to
 *  approve a macro that would have silently done nothing (mm-for-metres, or
 *  On Error Resume Next). Then back up, then run, then report the real error. */
async function handleRunMacro(
  call: ToolCall,
  opts: SidecarAgentOptions,
  ensureBackup: () => Promise<void>,
): Promise<string> {
  const code = String(call.parameters?.code ?? '').trim();
  if (!code) return '❌ run_macro failed: no code given.';
  if (!opts.runMacro) return '❌ run_macro failed: the macro engine is unavailable in this build.';

  const lint = lintMacro(code);
  const notes = formatLintIssues(lint.issues);
  if (!lint.ok) {
    return "⛔ La macro a échoué au contrôle statique et n'a pas été exécutée (ces problèmes ne sont pas des erreurs VBA : ils produisent silencieusement une géométrie fausse) :\n"
      + notes
      + "\n\nCorrigez puis réessayez, ou utilisez les outils existants : ils convertissent les unités, cherchent le bon nombre de paramètres API et sélectionnent faces/arêtes par sens.";
  }

  const check = validateScript(code, 'vba');
  if (!check.safe) {
    return `⛔ run_macro blocked by the safety check: ${check.issues.join('; ')}`;
  }

  await ensureBackup();
  try {
    const r = await opts.runMacro(code);
    const tail = notes ? `\n\nAvertissement du contrôle statique :\n${notes}` : '';
    if (!r.success) {
      return `❌ run_macro failed: ${clip(r.error ?? 'unknown error')}${tail}`;
    }
    return `✅ run_macro: ${clip(r.output || 'macro ran with no output')}${tail}`;
  } catch (e) {
    return `❌ run_macro failed: ${errText(e)}`;
  }
}

/** analyze_view: answer a question about the SW view.
 *  P18 priority: multimodal main model reads the screenshot directly (lossless);
 *  otherwise fall back to a dedicated vision model (image→text).
 *  P19: recapture=false reuses `lastCapture` so the model can ask follow-up
 *  questions about the same snapshot (openclaw-style visual Q&A). */
async function handleAnalyzeView(
  call: ToolCall,
  sidecar: SWSidecar,
  opts: SidecarAgentOptions,
  lastCapture: string | null,
): Promise<AnalyzeViewResult> {
  const question = String(call.parameters?.question ?? "Décrivez l'état actuel de la pièce");
  const recapture = call.parameters?.recapture !== false; // default true

  // P19: resolve the image — fresh capture, or reuse the cached snapshot for a follow-up question
  let dataUrl: string;
  let reused = false;
  if (!recapture && lastCapture) {
    dataUrl = lastCapture;
    reused = true;
  } else {
    const cap = await sidecar.call('capture_view', {});
    if (!cap.ok) return { resultText: `Échec de la capture d'écran : ${cap.error}` };
    try {
      dataUrl = opts.imageToDataUrl(cap.data.image_path, cap.data.format);
    } catch (e) {
      return { resultText: `Échec de la lecture de l'image : ${errText(e)}` };
    }
  }

  // Path A (preferred): main model is multimodal → feed the screenshot straight to it (no image→text loss)
  if (opts.mainModelVision) {
    opts.onEvent?.({ type: 'image' });
    if (reused) {
      // The image is already in history from the earlier call — just steer the model to it
      return { resultText: `Répondez en vous référant à la capture de vue précédente : ${question}\n${ANALYZE_CHECKLIST}`, capture: dataUrl };
    }
    return {
      resultText: "Capture de la vue actuelle effectuée ; l'image est dans le message suivant, continuez à partir d'elle."
        + " AVANT d'écrire un rapport d'audit : appelle read_guidance('normes') — source autoritaire sur "
        + "hachures vs moletage, profondeurs de filetage et complétude ; ne juge jamais ces points sur l'image seule."
        + " Cartouche (matière, traitement) : ne conclus JAMAIS « champ vide » d'une capture qui ne montre "
        + "pas le cartouche — les valeurs API sont dans le dernier audit_drawing (infos.cartouche / "
        + "infos.cartouche_feuille / infos.props_piece) : cite-les ; si l'API ne porte pas la matière "
        + "mais que la capture montre la cellule MATIÈRE, cite sa valeur comme les autres champs "
        + "« lu sur le plan » (à confirmer seulement si la cellule est absente de l'image) ; "
        + "traitement incompatible avec la matière (bible §12) = anomalie [BLOQUANT]."
        + " RÉPONSE OBLIGATOIRE : UNE LIGNE PAR POINT de la checklist (axes, profondeur, matière, "
        + "longueur totale & Ø ext, hachures, redondance) avec verdict présent ou manquant — aucun "
        + "point ne peut être omis, même si la question ne demande que « ce qui manque ».",
      imageMessage: { role: 'user', content: `(Capture de vue — répondez à partir de celle-ci : ${question}\n${ANALYZE_CHECKLIST})`, images: [dataUrl] },
      capture: dataUrl,
    };
  }

  // Path B (fallback): main model can't see images → a dedicated vision model answers the question.
  // Each call forwards the main model's specific question, so a pure-text model can interrogate the
  // image (and, with recapture:false, keep asking about the same snapshot).
  if (opts.visionConfig) {
    try {
      const raw = await analyzeImage({ question: `${question}\n${ANALYZE_CHECKLIST}`, imageDataUrl: dataUrl, config: opts.visionConfig, signal: opts.signal });
      const desc = stripThinking(raw) || raw;  // P50: vision models emit <think> too
      opts.onEvent?.({ type: 'image' });
      const tag = reused ? '[Analyse visuelle · même capture]' : '[Analyse visuelle]';
      return { resultText: `${tag}${clip(desc)}`, capture: dataUrl };
    } catch (e) {
      // P29: e may be an LLMErrorInfo object — String(e) printed "[object Object]" and hid the real cause
      return { resultText: `Échec de l'analyse par le modèle visuel : ${errText(e)}` };
    }
  }

  return {
    resultText: "Le modèle principal n'a pas la vision et aucun modèle visuel de secours n'est configuré. Cochez « Le modèle principal gère les images » dans les Réglages (recommandé), ou configurez un modèle visuel de secours.",
  };
}

/**
 * P51: one model turn. Uses `chatWithToolsStream` when the adapter has it, forwarding
 * text and reasoning fragments as they arrive; otherwise falls back to the one-shot
 * call so protocols can adopt streaming independently.
 */
async function runTurn(
  adapter: any,
  history: ChatMessage[],
  tools: any[],
  opts: SidecarAgentOptions,
): Promise<LLMResponse & { streamed?: boolean }> {
  if (typeof adapter.chatWithToolsStream !== 'function') {
    return adapter.chatWithTools(history, opts.signal, tools);
  }
  let final: LLMResponse | undefined;
  for await (const ev of adapter.chatWithToolsStream(history, opts.signal, tools)) {
    switch (ev.kind) {
      case 'text':
        opts.onEvent?.({ type: 'text_delta', chunk: ev.chunk });
        break;
      case 'reasoning':
        opts.onEvent?.({ type: 'reasoning_delta', chunk: ev.chunk });
        break;
      case 'tool':
        opts.onEvent?.({ type: 'tool_pending', name: ev.name });
        break;
      case 'done':
        final = ev.response;
        break;
    }
  }
  if (!final) throw new Error("Le flux n'a pas renvoyé de résultat");
  return { ...final, streamed: true };
}

/**
 * P107: one model turn with transient-failure retry. The issue reporter watched the
 * whole session die when a single API call timed out — a transient network error
 * (timeout / DNS / reset / 5xx) should not abandon the session. Retry up to
 * `retries` times with backoff; only a persistent failure propagates.
 */
async function runTurnWithRetry(
  adapter: any,
  history: ChatMessage[],
  tools: any[],
  opts: SidecarAgentOptions,
  retries = 4,
  delay?: (attempt: number) => number,
): Promise<LLMResponse & { streamed?: boolean }> {
  return withRetry(() => runTurn(adapter, history, tools, opts), opts, retries, delay);
}

/**
 * P115: audit a narration turn against the REAL tool-call trail.
 *
 * Returns the names of advertised tools that the text CLAIMS were called/returned
 * (past-tense result phrasing: "✅ build_part …", "sketch_circle returned …",
 * "调用了 X", "X 返回") but that are NOT in `actualCalls`. This catches the
 * MiniMax M3 hallucination: it wrote a fabricated warning/result without ever
 * invoking the tool. No match = empty array (no intervention needed).
 */
function auditClaimedCalls(
  content: string,
  toolNames: Set<string>,
  actualCalls: Set<string>,
): string[] {
  const text = content ?? '';
  const claimed: string[] = [];
  // Claim signals: result-prefix (✅/❌/✓/✗ + tool), "调用了 X", "called X",
  // "X 返回", "X returned", "X succeeded", "invoked X", "ran X".
  const patterns = [
    /[✅❌✓✗]\s*([a-z_]+)/gi,
    /调用了\s*([a-z_]+)/gi,
    /(?:called|invoked|ran|used)\s+([a-z_]+)/gi,
    /([a-z_]+)\s+(?:返回|returned|succeeded|completed)/gi,
  ];
  for (const re of patterns) {
    for (const m of text.matchAll(re)) {
      const name = (m[1] || '').toLowerCase().replace(/[^a-z0-9_]/g, '');
      if (!name || !toolNames.has(name)) continue;
      if (actualCalls.has(name)) continue;  // genuinely invoked — fine
      if (!claimed.includes(name)) claimed.push(name);
    }
  }
  return claimed;
}

/** P130: does this reply hand the turn back to the user (a question / a request for parameters)?
 *  Used by the auto-nudge gate: if the model's first-round reply is a question, we MUST NOT
 *  push it forward with "proceed" — the 16:15 gear session asked for module/teeth, got
 *  auto-nudged, and built a gear from the example values the user never confirmed. */
export function looksLikeQuestion(text: string): boolean {
  const t = text.trim();
  if (!t) return false;
  if (/[?？]\s*[)）"”'」]*\s*$/.test(t)) return true;                     // ends with a question mark
  if ((t.match(/[?？]/g) || []).length >= 2) return true;                 // several questions inside
  // P131: judge the ENDING. The P130 pattern matched generic words anywhere (which / 多少 /
  // 几个 / 哪个 / 你想), so ordinary plans read as questions and the nudge never fired; and
  // "我还缺少以下参数…" / "I need a few values from you" were missed.
  const tail = t.slice(-300);
  if (PLAN_CLOSE.test(tail)) return false;
  return ASKS_USER.test(tail);
}

/** "…Starting now." / "…现在开始执行。" — the reply commits to acting. */
const PLAN_CLOSE = /(现在开始|开始执行|开始建模|马上开始|立即开始|接下来(我)?(会|将)?(调用|执行|开始)|starting now|let me (start|begin)|i(?:'ll| will) (?:now )?(?:start|begin|proceed)|proceeding now)[^。.!！\n]*[。.!！]?\s*$/i;

/** The reply hands the turn back: it asks for input the user has not given. */
const ASKS_USER = /(请(告诉|提供|给出|确认|回复|选择|补充|说明)|需要(你|您)?(提供|确认|告诉|补充)|告诉我|还?缺少?(以下|这些|下列)?(参数|尺寸|信息|数值)|需要以下|请问|(你|您)希望|是否需要|please (provide|tell|confirm|specify|let me know)|let me know|i need (a few|some|the following|these|you to|more)|(could|can) you (tell|confirm|provide|specify)|do you want|would you like|what (size|module|value|diameter|dimensions?) (do|would|should))/i;

