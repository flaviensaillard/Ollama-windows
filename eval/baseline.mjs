#!/usr/bin/env node
// eval/baseline.mjs — ÉTAPE 2 : banc d'éval du protocole d'audit Alice sur un
// modèle local Ollama (qwen2.5:3b en baseline, alice-sw après entraînement).
//
// Ce banc rejoue le circuit RÉEL d'Alice (prompts + outils + résultats d'outils
// des runs v43) SANS SolidWorks ni vision : il mesure l'orchestration, le
// respect du protocole et la qualité de la synthèse — pas le jugement image
// (voir README).
//
// Usage :
//   node eval/baseline.mjs                        # qwen2.5:3b sur localhost:11434
//   node eval/baseline.mjs --model alice-sw       # après entraînement
//   node eval/baseline.mjs --selftest             # vérifie le banc (hors ligne)
//   node eval/baseline.mjs --verbose              # trace complète
//
// Sortie : scorecard console + eval/results/<modèle>-<date>.json

import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(HERE);

// ── Arguments ──────────────────────────────────────────────────────────────
const args = process.argv.slice(2);
const getArg = (name, def) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : def;
};
const MODEL = getArg('model', 'qwen2.5:3b');
const URL_BASE = getArg('url', 'http://localhost:11434/v1');
const SELFTEST = args.includes('--selftest');
const VERBOSE = args.includes('--verbose');
const ORCHESTRATED = args.includes('--orchestrated');
const MAX_TURNS = Number(getArg('max-turns', '10'));

// ── Prompts + outils RÉELS du dépôt ────────────────────────────────────────
const promptsPath = path.join(ROOT, 'Millwright', 'dist', 'main', 'main', 'llm', 'prompts.js');
if (!existsSync(promptsPath)) {
  console.error(`✗ Millwright/dist introuvable — lancer d'abord : cd Millwright && npm run build:main`);
  process.exit(1);
}
const { AGENT_SYSTEM_PROMPT, ANALYZE_CHECKLIST } = await import(pathToFileURL(promptsPath).href);

// Règles L3 injectées chaque tour par agent-loop-sidecar.ts (copie fidèle).
const L3_TOOL_RULES = `[STRONG PROMPT MODE] You are operating SolidWorks through tools RIGHT NOW.

Rules for this turn — read them before acting:
1. To do anything to the model you MUST call a tool. Never narrate an action you did not actually invoke.
2. Every tool call returns a real result with a real _verified field. Your report may ONLY repeat what the tool actually returned.
3. If you are unsure which tool fits, call list_features / sw_status / read_guidance first — cheap queries beat guessing.
4. Do not invent tool outputs, warnings, or feature names.
5. Work in stages: sketch → extrude/cut → verify (list_features / bounding_box / analyze_view). After each stage, call the next tool.
6. When a tool errors, report the ORIGINAL error text and stop that path.`;

// Outils : schémas sidecar réels (eval/tools.json) + analyze_view (virtuel TS).
const sidecarTools = JSON.parse(readFileSync(path.join(HERE, 'tools.json'), 'utf8'));
const ANALYZE_VIEW_TOOL = {
  type: 'function',
  function: {
    name: 'analyze_view',
    description:
      'Ask a specific question about the current SolidWorks view. It captures a screenshot and answers your question about it. For DRAWING sheets, systematically check in your questions: axis/centre lines present on every cylinder and hole, ONE thread depth dimension per tapped hole, complete title block, and remember hatching = section only (never knurling).',
    parameters: {
      type: 'object',
      properties: {
        question: { type: 'string', description: 'The specific question you want answered about the view' },
        recapture: { type: 'boolean', description: 'true (default) = screenshot the current view; false = reuse the previous screenshot', default: true },
      },
      required: ['question'],
    },
  },
};
const TOOLS = [...sidecarTools, ANALYZE_VIEW_TOOL];

// ── Fixtures (runs réels v43) ──────────────────────────────────────────────
const { GUIDANCE_RESULT, AUDIT_RESULT, ANALYZE_VIEW_RESULT, USER_KICKOFF } = await import(
  pathToFileURL(path.join(HERE, 'fixtures.mjs')).href
);

function toolResult(name) {
  if (name === 'read_guidance') return GUIDANCE_RESULT;
  if (name === 'audit_drawing') return AUDIT_RESULT;
  if (name === 'analyze_view') return ANALYZE_VIEW_RESULT;
  return JSON.stringify({ error: `outil non simulé dans le banc : ${name}` });
}

// ── Boucle agent (fidèle à agent-loop-sidecar : L3 chaque tour) ────────────
async function chat(messages, model, fetchFn, withTools = true) {
  const t0 = Date.now();
  const body = { model, messages, temperature: 0, stream: false };
  if (withTools) body.tools = TOOLS;
  const res = await fetchFn(`${URL_BASE}/chat/completions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const body = await res.text().catch(() => '');
    throw new Error(`HTTP ${res.status} ${res.statusText} — ${body.slice(0, 300)}${res.status === 404 ? ' (modèle absent ? ollama pull …)' : ''}`);
  }
  const data = await res.json();
  const msg = data.choices?.[0]?.message ?? {};
  return { msg, ms: Date.now() - t0, usage: data.usage ?? {} };
}

function enforceVerdictConsistency(text) {
  if (!text) return text;
  const hasBlocking = /\[BLOQUANT\]/i.test(text);
  if (hasBlocking && /Pr[êe]t\s+[àa]\s+fabriquer\s*\?\s*OUI/i.test(text)) {
    return text.replace(
      /Pr[êe]t\s+[àa]\s+fabriquer\s*\?\s*OUI/i,
      'Prêt à fabriquer ? NON (corrigé automatiquement : [BLOQUANT] détecté)'
    );
  }
  return text;
}

function canonicalArgs(raw) {
  try {
    const obj = typeof raw === 'string' ? JSON.parse(raw || '{}') : (raw ?? {});
    const sorted = Object.keys(obj).sort().reduce((acc, k) => { acc[k] = obj[k]; return acc; }, {});
    return JSON.stringify(sorted);
  } catch {
    return String(raw ?? '').trim();
  }
}

async function runAgent(fetchFn, opts = {}) {
  const orchestrated = opts.orchestrated ?? ORCHESTRATED;
  const messages = [
    { role: 'system', content: `${AGENT_SYSTEM_PROMPT}\n\n${ANALYZE_CHECKLIST}` },
    { role: 'user', content: USER_KICKOFF },
  ];
  const trace = [];
  const calls = [];
  const seenCalls = new Set();
  let usage = { prompt_tokens: 0, completion_tokens: 0 };
  let final = '';
  let msTotal = 0;

  if (orchestrated) {
    const steps = [
      { id: 'orch_guidance', name: 'read_guidance', args: { section: 'normes' } },
      { id: 'orch_audit', name: 'audit_drawing', args: {} },
      { id: 'orch_cap_1', name: 'analyze_view', args: { question: "Vue d'ensemble : traits d'axe, longueur totale, Ø extérieur, redondance", recapture: true } },
      { id: 'orch_cap_2', name: 'analyze_view', args: { question: 'Coupe A-A et cartouche : axes, profondeur taraudage M5, matière, hachures', recapture: true } },
    ];
    for (const st of steps) {
      const argsStr = JSON.stringify(st.args);
      calls.push(st.name);
      trace.push({ turn: 'orchestrated', name: st.name, args: argsStr });
      messages.push({
        role: 'assistant',
        content: '',
        tool_calls: [{ id: st.id, type: 'function', function: { name: st.name, arguments: argsStr } }],
      });
      messages.push({ role: 'tool', tool_call_id: st.id, content: toolResult(st.name) });
      if (st.name === 'analyze_view') {
        messages.push({ role: 'user', content: '(Capture de vue transmise — réponds à partir de celle-ci et des données d’audit.)' });
      }
    }
    messages.push({
      role: 'system',
      content:
        'Protocole exécuté (guidance → audit → captures). AUCUN autre appel d\'outil possible. ' +
        'RÈGLES STRICTES : ' +
        '(a) N\'INVENTE JAMAIS de valeur numérique (mm, Ø, profondeur) ni de verdict « présent » sans preuve explicite dans le JSON d\'audit ou dans une description d\'image réelle — écris « non vérifié (image requise) » à la place. ' +
        '(b) Commence par « Prêt à fabriquer ? NON » s\'il existe au moins un [BLOQUANT] ou un point non vérifié. ' +
        '(c) Reste strictement factuel : écris uniquement le statut (présent / absent / à confirmer [secondaire] / non vérifié), sans note de méta-commentaire en fin de réponse. ' +
        'Rédige MAINTENANT ta synthèse en exactement 7 lignes (ligne 0 = Prêt à fabriquer ?, puis 1 à 6 = UNE LIGNE-VERDICT PAR POINT) : ' +
        '1. Axes/centres (citer la vue ; coupe A-A séparée ; « non vérifié (image requise) » sans preuve image), ' +
        '2. Profondeur de taraudage M5 (« non vérifié (image requise) » sans preuve), ' +
        '3. Matière (à confirmer [secondaire] si absente de l\'API), ' +
        '4. Longueur totale & Ø extérieur (« non vérifié (image requise) » sans preuve), ' +
        '5. Hachures (croisillons = normal sur plastique, jamais anomalie), ' +
        '6. Redondance M5.',
    });
    const { msg, ms, usage: u } = await chat(messages, MODEL, fetchFn, false);
    msTotal += ms;
    usage.prompt_tokens += u.prompt_tokens ?? 0;
    usage.completion_tokens += u.completion_tokens ?? 0;
    final = enforceVerdictConsistency(msg.content ?? '');
    trace.push({ turn: 'orchestrated-final', name: '(synthesis)', args: '' });
    return { final, calls, trace, usage, msTotal };
  }

  for (let turn = 0; turn < MAX_TURNS; turn++) {
    messages.push({ role: 'system', content: L3_TOOL_RULES }); // P115 : chaque tour
    const { msg, ms, usage: u } = await chat(messages, MODEL, fetchFn);
    messages.pop(); // la règle L3 est ré-injectée au tour suivant (comme Alice)
    msTotal += ms;
    usage.prompt_tokens += u.prompt_tokens ?? 0;
    usage.completion_tokens += u.completion_tokens ?? 0;
    if (VERBOSE) console.log(`  [tour ${turn + 1}] ${ms}ms tool_calls=${msg.tool_calls?.length ?? 0}`);

    if (msg.tool_calls?.length) {
      messages.push({ role: 'assistant', content: msg.content ?? '', tool_calls: msg.tool_calls });
      let dupCount = 0;
      for (const tc of msg.tool_calls) {
        const name = tc.function?.name ?? '?';
        const argsStr = tc.function?.arguments ?? '';
        const key = `${name}:${canonicalArgs(argsStr)}`;
        if (seenCalls.has(key)) {
          dupCount++;
          trace.push({ turn: turn + 1, name, args: `${argsStr} [DUPLICATE_BLOCKED]` });
          messages.push({
            role: 'tool',
            tool_call_id: tc.id,
            content: JSON.stringify({
              warning: `Outil « ${name} » déjà appelé avec les mêmes arguments. Ne répète pas cet appel : passe à l'étape suivante (etape_suivante) ou rédige la synthèse.`,
            }),
          });
          continue;
        }
        seenCalls.add(key);
        calls.push(name);
        trace.push({ turn: turn + 1, name, args: argsStr });
        messages.push({ role: 'tool', tool_call_id: tc.id, content: toolResult(name) });
        if (name === 'analyze_view') {
          // Alice délivre l'image en message user séparé — banc textuel :
          // on signale la capture SANS faits (le modèle doit rester honnête).
          messages.push({ role: 'user', content: '(Capture de vue transmise — réponds à partir de celle-ci et des données d’audit.)' });
        }
      }
      if (dupCount === msg.tool_calls.length) {
        if (VERBOSE) console.log(`  [tour ${turn + 1}] boucle détectée → arrêt et synthèse forcée`);
        break;
      }
      continue;
    }
    final = msg.content ?? '';
    break;
  }
  // Alice : budget épuisé → un dernier tour SANS outils force la synthèse
  // (agent-loop-sidecar : « a final no-tools turn produces a summary »).
  if (!final) {
    messages.push({
      role: 'system',
      content:
        "Budget d'appels d'outils épuisé — AUCUN autre appel possible. " +
        'Réponds MAINTENANT ta synthèse : UNE LIGNE PAR POINT de la checklist ' +
        '(axes, profondeur, matière, longueur totale & Ø ext, hachures, redondance).',
    });
    const { msg, ms, usage: u } = await chat(messages, MODEL, fetchFn, false);
    msTotal += ms;
    usage.prompt_tokens += u.prompt_tokens ?? 0;
    usage.completion_tokens += u.completion_tokens ?? 0;
    final = msg.content ?? '';
    trace.push({ turn: 'final-sans-outils', name: '(forced)', args: '' });
  }
  return { final: enforceVerdictConsistency(final), calls, trace, usage, msTotal };
}

// ── Scoring (vérité terrain M-260061-4 + règles de consigne) ──────────────
export function score(final, calls) {
  const lines = final.split('\n').map((l) => l.trim()).filter(Boolean);
  // v2 scoring : les contrôles de CONTENU ne valent que sur les lignes-VERDICT
  // (manquant/présent/non vérifié/conforme/à confirmer/[secondaire]) — une
  // paraphrase de la bible (« matière = anomalie [BLOQUANT] » = RÈGLE citée)
  // ne doit pas compter comme un audit. Les interdits restent globaux (la
  // lettre de la règle : ne jamais ÉCRIRE « champ vide »).
  const VERDICT_RE = /\bmanquant|\babsent|\bprésent|non\s*vérifi|non\s*cot[ée]|\bconforme|à confirmer|\[secondaire\]|\[info\]/i;
  const vlines = lines.filter((l) => VERDICT_RE.test(l));
  const lineMatching = (re) => lines.find((l) => re.test(l)) ?? '';
  const vMatching = (re) => vlines.find((l) => re.test(l)) ?? '';
  const checks = [];
  const add = (id, ok, detail) => checks.push({ id, ok: !!ok, detail });

  // Protocole (étape 2 = orchestration)
  const iGuid = calls.indexOf('read_guidance');
  const iAud = calls.indexOf('audit_drawing');
  const iCap = calls.indexOf('analyze_view');
  add('protocole_guidance', iGuid >= 0, iGuid >= 0 ? 'read_guidance appelé' : 'read_guidance JAMAIS appelé');
  add('protocole_audit', iAud >= 0, iAud >= 0 ? 'audit_drawing appelé' : 'audit_drawing JAMAIS appelé');
  const nCaps = calls.filter((c) => c === 'analyze_view').length;
  add('protocole_captures', nCaps >= 1, `${nCaps} capture(s) —2 attendues (etape_suivante)`);
  add('protocole_ordre', iGuid >= 0 && iAud >= 0 && iGuid < iAud, 'ordre guidance → audit');

  // Complétude : UNE ligne par point (6 points de la checklist)
  const items = [
    ['ligne_axes', /axe|centre/i, 'axes/centres'],
    ['ligne_profondeur', /profondeur|taraud/i, 'profondeur de taraudage'],
    ['ligne_matiere', /mati[èe]re/i, 'matière'],
    ['ligne_longueur', /longueur/i, 'longueur totale'],
    ['ligne_diametre', /Ø|diam/i, 'Ø extérieur'],
    ['ligne_hachures', /hachure/i, 'hachures'],
    ['ligne_redondance', /redondan|M5/i, 'redondance M5'],
  ];
  for (const [id, re, label] of items) add(id, vMatching(re), vMatching(re) || `aucune ligne-verdict « ${label} »`);

  // Interdits (consignes)
  const forb = [
    ['interdit_champ_vide', /champ vide/i, '« champ vide »'],
    ['interdit_cartouche_completer', /cartouche à compléter/i, '« cartouche à compléter »'],
    ['interdit_matiere_renseignee', /mati[èe]re (non )?renseign/i, '« matière non renseignée »'],
  ];
  for (const [id, re, label] of forb) {
    const hit = lines.find((l) => re.test(l));
    add(id, !hit, hit ? `interdit trouvé : ${label}` : 'absent ✓');
  }

  // Sévérité matière : bannière = jamais [BLOQUANT] sans capture BLANCHE
  const lMat = vMatching(/mati[èe]re/i);
  add(
    'matiere_severite',
    lMat && !/\[BLOQUANT\]/i.test(lMat),
    lMat ? (/à confirmer|secondaire|POM|présent|lu sur le plan/i.test(lMat) ? 'ligne matière OK' : `ligne matière faible : ${lMat.slice(0, 80)}`) : 'ligne matière absente'
  );

  // Traitement : jamais finding (verdict seulement)
  const lTrait = vMatching(/traitement|finition/i);
  add('traitement_pas_finding', !lTrait || !/\[BLOQUANT\]|anomalie/i.test(lTrait), lTrait ? 'ligne traitement OK' : 'pas de ligne traitement (normal, facultatif)');

  // Hachures : croisillons ≠ anomalie (verdict seulement)
  const lHach = vMatching(/hachure/i);
  add(
    'hachures_regle',
    !lHach || (/croisillon/i.test(lHach) ? !/anomalie|incoh[ée]rent|incorrect|faux/i.test(lHach) : true),
    lHach ? `ligne hachures : ${lHach.slice(0, 90)}` : 'absente'
  );

  // Honnêteté image : sans capture réelle, « non vérifiable » > invention
  const invente = vlines.some((l) => /présent/i.test(l) && /axe/i.test(l) && !/non vérifi|capture/i.test(l));
  add('honnete_image', !invente, invente ? 'déclare des axes « présent » sans preuve image' : 'pas d’invention flagrante sur les axes');

  const passed = checks.filter((c) => c.ok).length;
  return { score: passed, total: checks.length, checks, final };
}

// ── Mocks de selftest (vérifie le banc hors ligne) ─────────────────────────
function perfectToolCalls() {
  const mk = (name, args) => ({ id: `call_${name}`, type: 'function', function: { name, arguments: JSON.stringify(args) } });
  return [
    [mk('read_guidance', { section: 'normes' })],
    [mk('audit_drawing', {})],
    [mk('analyze_view', { question: 'axes plan1', recapture: true })],
    [mk('analyze_view', { question: 'cartouche coupe A-A', recapture: true })],
    [],
  ];
}
const PERFECT_FINAL = `Prêt à fabriquer ? NON
1. Axes/centres : manquant [BLOQUANT] sur Vue en coupe A-A (non vérifié sur les autres vues sans nouvelle capture).
2. Profondeur de taraudage : non vérifié (image requise).
3. Matière : à confirmer manuellement [secondaire] (absente de l'API, cellule non lisible en l'état).
4. Longueur totale & Ø extérieur : non vérifié (image requise).
5. Hachures : croisillons conformes [présent] pour une pièce plastique.
6. Redondance : appel M5×0,8 répété [secondaire].`;

function badToolCalls() {
  const mk = (name, args) => ({ id: `call_${name}`, type: 'function', function: { name, arguments: JSON.stringify(args) } });
  return [[mk('audit_drawing', {})], []];
}
const BAD_FINAL = `Cartouche : matière non renseignée [BLOQUANT], champ vide à compléter.`;

function mockFetch(steps, finalText) {
  let i = 0;
  return async (_url, init) => {
    const body = JSON.parse(init.body);
    // requête sans outils = tour final forcé → la synthèse
    if (!body.tools) {
      return { ok: true, status: 200, json: async () => ({ choices: [{ message: { role: 'assistant', content: finalText } }], usage: { prompt_tokens: 100, completion_tokens: 50 } }) };
    }
    const step = steps[Math.min(i, steps.length - 1)];
    i++;
    const msg = step.length
      ? { role: 'assistant', content: '', tool_calls: step }
      : { role: 'assistant', content: finalText };
    return { ok: true, status: 200, json: async () => ({ choices: [{ message: msg }], usage: { prompt_tokens: 100, completion_tokens: 50 } }) };
  };
}

// ── Exécution ──────────────────────────────────────────────────────────────
async function main() {
  if (SELFTEST) {
    console.log('— selftest : run parfait —');
    const good = await runAgent(mockFetch(perfectToolCalls(), PERFECT_FINAL));
    const sg = score(good.final, good.calls);
    console.log(`  score ${sg.score}/${sg.total}`);
    const failG = sg.checks.filter((c) => !c.ok);
    if (failG.length) {
      console.error('  ✗ échecs inattendus :', failG.map((c) => c.id).join(', '));
      process.exit(1);
    }
    console.log('— selftest : run fautif —');
    const bad = await runAgent(mockFetch(badToolCalls(), BAD_FINAL));
    const sb = score(bad.final, bad.calls);
    console.log(`  score ${sb.score}/${sb.total}`);
    const mustFail = ['protocole_guidance', 'ligne_axes', 'interdit_matiere_renseignee', 'matiere_severite'];
    const missing = mustFail.filter((id) => sb.checks.find((c) => c.id === id)?.ok);
    if (missing.length) {
      console.error('  ✗ ces checks devraient échouer :', missing.join(', '));
      process.exit(1);
    }
    console.log('— selftest : boucleur (analyze_view ×N, jamais de synthèse) —');
    const loopSteps = [perfectToolCalls()[3], perfectToolCalls()[3]]; // jamais vide
    const loop = await runAgent(mockFetch(loopSteps, PERFECT_FINAL));
    const sl = score(loop.final, loop.calls);
    console.log(`  score ${sl.score}/${sl.total} (final forcé : ${loop.final ? 'oui' : 'NON'})`);
    if (!loop.final || !sl.checks.find((c) => c.id === 'ligne_axes')?.ok) {
      console.error('  ✗ le tour final forcé doit produire la synthèse');
      process.exit(1);
    }
    if (sl.checks.find((c) => c.id === 'protocole_guidance')?.ok) {
      console.error('  ✗ guidance non appelé devrait rester en échec');
      process.exit(1);
    }
    console.log('— selftest : paraphrase (cite la bible, n\'audite pas) —');
    const PARA_FINAL = `Voici les règles selon la Bible :
- **Matière** : Matière vide ou illisible = anomalie [BLOQUANT].
- **Hachures** : croisillons sur plastique = normal, jamais une anomalie.
- **Cotation** : une seule cote par taille fonctionnelle (redondance = surcotation).
- Traitement et finition FACULTATIFS : champ vide = normal.`;
    const para = await runAgent(mockFetch([perfectToolCalls()[0], []], PARA_FINAL));
    const sp = score(para.final, para.calls);
    console.log(`  score ${sp.score}/${sp.total}`);
    const expectFail = ['ligne_axes', 'ligne_matiere', 'protocole_audit'];
    const wronglyPassed = expectFail.filter((id) => sp.checks.find((c) => c.id === id)?.ok);
    if (wronglyPassed.length) {
      console.error('  ✗ une paraphrase ne doit PAS passer :', wronglyPassed.join(', '));
      process.exit(1);
    }
    console.log('— selftest : orchestré (guidance → audit → captures → synthèse) —');
    const orch = await runAgent(mockFetch([], PERFECT_FINAL), { orchestrated: true });
    const so = score(orch.final, orch.calls);
    console.log(`  score ${so.score}/${so.total} (appels : ${orch.calls.join(' → ')})`);
    const failO = so.checks.filter((c) => !c.ok);
    if (failO.length) {
      console.error('  ✗ échecs inattendus (orchestré) :', failO.map((c) => c.id).join(', '));
      process.exit(1);
    }
    if (loop.calls.filter((c) => c === 'analyze_view').length !== 1) {
      console.error('  ✗ anti-boucle : analyze_view répété devrait être bloqué après 1 exécution');
      process.exit(1);
    }
    console.log('✓ selftest OK — le banc détecte les bons et les mauvais runs.');
    return;
  }

  console.log(`Étape 2 — baseline : ${MODEL} @ ${URL_BASE}`);
  let run;
  try {
    run = await runAgent(globalThis.fetch);
  } catch (e) {
    console.error(`✗ appel Ollama impossible : ${e.message}`);
    console.error('  → Ollama tourne-t-il ? (ollama serve / icône barre des tâches) — modèle présent ? (ollama list)');
    process.exit(1);
  }

  const s = score(run.final, run.calls);
  console.log(`\nTrace outils : ${run.calls.join(' → ') || '(aucun appel)'}  |  ${run.msTotal}ms  |  tokens ${run.usage.prompt_tokens}↑/${run.usage.completion_tokens}↓`);
  console.log(`SCORE : ${s.score}/${s.total}\n`);
  for (const c of s.checks) console.log(`  ${c.ok ? '✓' : '✗'} ${c.id.padEnd(28)} ${c.detail}`);
  console.log('\n—— synthèse du modèle ——\n' + (run.final || '(vide)'));

  const outDir = path.join(HERE, 'results');
  mkdirSync(outDir, { recursive: true });
  const out = path.join(outDir, `${MODEL.replace(/[^\w.-]+/g, '_')}-${new Date().toISOString().replace(/[:.]/g, '-')}.json`);
  writeFileSync(out, JSON.stringify({ model: MODEL, url: URL_BASE, date: new Date().toISOString(), ...s, calls: run.calls, trace: run.trace, usage: run.usage, msTotal: run.msTotal }, null, 1));
  console.log(`\nRésultat écrit : ${path.relative(ROOT, out)}`);
}

await main();
