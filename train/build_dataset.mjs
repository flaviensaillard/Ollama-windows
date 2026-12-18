#!/usr/bin/env node
// train/build_dataset.mjs — banc SYNTHÉTIQUE de fumée, pas un dataset SFT.
//
// Produit quelques dialogues assemblés à partir d'UN SEUL fixture de plan.
// Les permutations ne sont PAS des exemples indépendants ni des labels
// validés ; certaines réponses finales peuvent être incompatibles avec les
// captures/outils statiques. Ne pas entraîner ni téléverser ce fichier.
// Usage : node train/build_dataset.mjs --selftest
//          node train/build_dataset.mjs  # écrit train/synthetic-smoke.jsonl
//
// Vérifie seulement qu'Alice peut consommer un dialogue outil au format prévu,
// et que le générateur conserve la séquence attendue. Ce n'est PAS la mesure
// de qualité ou de diversité d'un dataset d'entraînement.
//
// Séquence illustrée :
//   read_guidance → audit_drawing → analyze_view(plan1) → analyze_view(coupe)
//   → synthèse finale (format illustratif, contenu non validé).
// Le prompt système est celui RÉEL du dépôt ; les règles L3 précèdent chaque
// tour assistant. Ce réalisme de format ne rend PAS les labels fiables.

import { writeFileSync, mkdirSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(HERE);
const args = process.argv.slice(2);
const getArg = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const OUT = path.resolve(ROOT, getArg('out', 'train/synthetic-smoke.jsonl'));
const SELFTEST = args.includes('--selftest');

// ── Prompts réels + fixtures des runs ──────────────────────────────────────
const { AGENT_SYSTEM_PROMPT, ANALYZE_CHECKLIST } = await import(
  pathToFileURL(path.join(ROOT, 'Millwright', 'dist', 'main', 'main', 'llm', 'prompts.js')).href
);
const { GUIDANCE_RESULT, AUDIT_RESULT, ANALYZE_VIEW_RESULT } = await import(
  pathToFileURL(path.join(ROOT, 'eval', 'fixtures.mjs')).href
);

const SYSTEM = `${AGENT_SYSTEM_PROMPT}\n\n${ANALYZE_CHECKLIST}`;
const L3 = `[STRONG PROMPT MODE] You are operating SolidWorks through tools RIGHT NOW.

Rules for this turn — read them before acting:
1. To do anything to the model you MUST call a tool. Never narrate an action you did not actually invoke.
2. Every tool call returns a real result with a real _verified field. Your report may ONLY repeat what the tool actually returned.
3. If you are unsure which tool fits, call list_features / sw_status / read_guidance first — cheap queries beat guessing.
4. Do not invent tool outputs, warnings, or feature names.
5. Work in stages: sketch → extrude/cut → verify (list_features / bounding_box / analyze_view). After each stage, call the next tool.
6. When a tool errors, report the ORIGINAL error text and stop that path.`;

// ── Variations (amplification déterministe) ────────────────────────────────
const KICKOFFS = [
  'Audite le plan',
  "Fais l'audit de ce plan",
  'Audite ce dessin',
  'Vérifie ce plan et dis-moi ce qui manque',
  'Audit du plan',
  'Contrôle ce plan de fabrication',
  'Que manque-t-il sur ce plan ? Audite-le',
  'fais moi un audit',
];

const Q_PLAN1 = [
  'Vérifier les axes, les filetages (profondeur de taraudage) et le cartouche sur Vue de mise en plan1.',
  'Vue de mise en plan1 : axes et centres présents ? Y a-t-il la longueur totale et les diamètres extérieurs ?',
  'Axes/centres sur les cylindres et trous de plan1 ? Profondeur de taraudage cotée ?',
  'Contrôle les axes et la cotation de longueur sur plan1.',
];
const Q_COUPE = [
  'Vérifier la partie droite du plan et le cartouche complet.',
  'Vue en coupe A-A : axes/centres le long des trous ? Profondeur de taraudage M5 ?',
  'Coupe A-A : y a-t-il des axes de centre et la profondeur de taraudage ?',
  'Sur la coupe A-A : axes de centre et profondeur de taraudage sont-ils cotés ?',
];

// Réponses finales de démonstration — variations manuelles issues du même
// plan unique ; non validées comme labels et parfois incompatibles entre elles.
// Elles NE sont PAS des « synthèses d'or » à employer pour l'entraînement.
const FINALS = [
  // Variante1 — verdicts terrain (vérité M-260061-4, réponse acceptée v39)
  `Prêt à fabriquer ? NON

Ce qui MANQUE :
- Longueur totale et Ø extérieur non cotés [BLOQUANT]
- Profondeur de taraudage non cotée sur l'extrémité droite (ISO 6410-1) [BLOQUANT]
- Vue en coupe A-A : axes/centres absents le long des trous [BLOQUANT]

Checklist :
1. Axes/centres : présents sur Vue de mise en plan1 ; absents sur Vue en coupe A-A [BLOQUANT].
2. Profondeur de taraudage : manquante à droite [BLOQUANT].
3. Cartouche : échelle 2:1, format A3, ISO 2768 mK présents ; matière à confirmer manuellement [secondaire] (absente de l'API — à lire sur la capture du cartouche).
4. Longueur totale et Ø extérieur : absents des vues principales [BLOQUANT].
5. Hachures : croisillons présents, conformes pour une pièce plastique [présent].
6. Redondance : appel M5×0,8 répété sur plan1 et coupe A-A [secondaire].`,
  // Variante2 — matière lue sur la capture (règle v41 : comme le reste)
  `Prêt à fabriquer ? NON

Ce qui MANQUE :
- Longueur totale et Ø extérieur non cotés [BLOQUANT]
- Profondeur de taraudage non cotée (ISO 6410-1) sur l'extrémité droite [BLOQUANT]
- Vue en coupe A-A : axes/centres manquants [BLOQUANT]

Checklist :
1. Axes/centres : présents sur Vue de mise en plan1 ; manquants sur Vue en coupe A-A [BLOQUANT].
2. Profondeur de taraudage : présente à gauche (10 mm), manquante à droite [BLOQUANT].
3. Cartouche : échelle 2:1, format A3, tolérance ISO 2768 mK ; matière : POM C (lu sur le plan) [présent] ; traitement/finition vides = normal.
4. Longueur totale et Ø extérieur : absents [BLOQUANT].
5. Hachures : motif à croisillons, conforme (pièce plastique) [présent].
6. Redondance : M5×0,8 répété sur les deux vues [secondaire].`,
  // Variante3 — honnêteté image (captures non exploitable → « non vérifié »)
  `Prêt à fabriquer ? NON

Synthèse (captures partielles) :
1. Axes/centres : non vérifié — capture de Vue de mise en plan1 requise.
2. Profondeur de taraudage : non vérifié sur image ; l'audit API signale une profondeur cotée à gauche (10 mm) seulement.
3. Matière : à confirmer manuellement [secondaire] — absente de l'API, cellule non lisible en l'état. Traitement/finition vides = normal.
4. Longueur totale & Ø extérieur : non vérifié — à juger sur capture.
5. Hachures : croisillons cohérents avec une pièce plastique [présent].
6. Redondance : surcotation de référence (RD1,785,398 mm) et chaîne fermée possible5+5=10 en coupe A-A [secondaire].`,
  // Variante4 — synthèse courte mais complète (format bulletin)
  `Prêt à fabriquer ? NON

- Axes : plan1 présent, coupe A-A manquant [BLOQUANT]
- Profondeur de taraudage : manquante (extrémité droite) [BLOQUANT]
- Matière : à confirmer manuellement [secondaire] (jamais « vide »)
- Longueur totale + Ø extérieur : manquants [BLOQUANT]
- Hachures : croisillons présent, conforme [présent]
- Redondance : M5×0,8 en double [secondaire]`,
];

const CAPTURE_NOTICE = '(Capture de vue transmise — réponds à partir de celle-ci et des données d’audit.)';

// ── Construction des traces ────────────────────────────────────────────────
let callSeq = 0;
const tc = (name, argsObj) => ({
  id: `call_${callSeq++}`,
  type: 'function',
  function: { name, arguments: JSON.stringify(argsObj) },
});

function trace(kickoff, q1, q2, final, auditArgs) {
  callSeq = 0;
  return {
    messages: [
      { role: 'system', content: SYSTEM },
      { role: 'user', content: kickoff },
      { role: 'system', content: L3 },
      { role: 'assistant', content: null, tool_calls: [tc('read_guidance', { section: 'normes' })] },
      { role: 'tool', tool_call_id: 'call_0', content: GUIDANCE_RESULT },
      { role: 'system', content: L3 },
      { role: 'assistant', content: null, tool_calls: [tc('audit_drawing', auditArgs)] },
      { role: 'tool', tool_call_id: 'call_1', content: AUDIT_RESULT },
      { role: 'system', content: L3 },
      { role: 'assistant', content: null, tool_calls: [tc('analyze_view', { question: q1, recapture: true })] },
      { role: 'tool', tool_call_id: 'call_2', content: ANALYZE_VIEW_RESULT },
      { role: 'user', content: CAPTURE_NOTICE },
      { role: 'system', content: L3 },
      { role: 'assistant', content: null, tool_calls: [tc('analyze_view', { question: q2, recapture: true })] },
      { role: 'tool', tool_call_id: 'call_3', content: ANALYZE_VIEW_RESULT },
      { role: 'user', content: CAPTURE_NOTICE },
      { role: 'system', content: L3 },
      { role: 'assistant', content: final },
    ],
  };
}

const rows = [];
for (const k of KICKOFFS) {
  for (const f of FINALS) {
    for (let i = 0; i < Q_PLAN1.length; i++) {
      const auditArgs = rows.length % 2 ? { path: '' } : {};
      rows.push(trace(k, Q_PLAN1[i], Q_COUPE[i], f, auditArgs));
    }
  }
}

// ── Écriture + selftest ────────────────────────────────────────────────────
if (SELFTEST) {
  let bad = 0;
  const seen = new Set();
  for (const r of rows) {
    const names = r.messages.filter((m) => m.tool_calls).flatMap((m) => m.tool_calls.map((t) => t.function.name));
    const key = names.join('>');
    seen.add(key);
    if (key !== 'read_guidance>audit_drawing>analyze_view>analyze_view') bad++;
    const last = r.messages[r.messages.length - 1];
    if (last.role !== 'assistant' || !last.content || last.tool_calls) bad++;
    if (!r.messages.some((m) => m.role === 'tool')) bad++;
  }
  console.log(`selftest du générateur : ${rows.length} dialogues synthétiques, ${seen.size} séquence(s), ${bad} défaut(s)`);
  if (bad || rows.length < 100) process.exit(1);
  console.log('✓ format/protocole cohérents — cela ne valide PAS des données d’entraînement');
} else {
  mkdirSync(path.dirname(OUT), { recursive: true });
  const jsonl = rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
  writeFileSync(OUT, jsonl);
  const kb = Math.round(jsonl.length / 1024);
  console.warn('AVERTISSEMENT : sortie synthétique de test — ne pas entraîner ni téléverser.');
  console.log(`✓ ${rows.length} dialogues de test → ${path.relative(ROOT, OUT)} (${kb} Ko)`);
  console.log('  séquence illustrée : read_guidance → audit_drawing → analyze_view ×2 → synthèse');
  console.log(`  permutations de texte : ${KICKOFFS.length} × ${FINALS.length} × ${Q_PLAN1.length} (PAS ${rows.length} exemples indépendants)`);
}
