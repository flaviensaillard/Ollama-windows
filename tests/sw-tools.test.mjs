// tests/sw-tools.test.mjs
//
// sw-tools is pure data; test its invariants:
//   - All tool names are unique (function calling dispatches by name; duplicates will break)
//   - name is a valid snake_case identifier
//   - Every tool has a non-empty description
//   - category is valid
//   - Category grouping covers all tools

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  SW_TOOLS,
  CATEGORY_LABELS,
  getToolNames,
  getToolsByCategory,
} from '../dist/main/shared/sw-tools.js';

const VALID_CATEGORIES = new Set([
  'document', 'sketch', 'feature', 'assembly', 'export', 'batch', 'query',
]);

test('sw-tools: 工具名唯一', () => {
  const names = SW_TOOLS.map((t) => t.name);
  const uniq = new Set(names);
  assert.equal(uniq.size, names.length, `出现重复工具名: ${names.length - uniq.size} 个`);
});

test('sw-tools: name 是 snake_case', () => {
  const re = /^[a-z][a-z0-9_]*$/;
  for (const tool of SW_TOOLS) {
    assert.ok(re.test(tool.name), `非法 name: "${tool.name}"`);
  }
});

test('sw-tools: description 非空', () => {
  for (const tool of SW_TOOLS) {
    assert.ok(
      typeof tool.description === 'string' && tool.description.trim().length > 0,
      `空 description: ${tool.name}`,
    );
  }
});

test('sw-tools: category 合法', () => {
  for (const tool of SW_TOOLS) {
    assert.ok(
      VALID_CATEGORIES.has(tool.category),
      `非法 category: ${tool.name} -> ${tool.category}`,
    );
  }
});

test('sw-tools: CATEGORY_LABELS 覆盖所有分类', () => {
  for (const cat of VALID_CATEGORIES) {
    assert.ok(CATEGORY_LABELS[cat], `缺少分类标签: ${cat}`);
  }
});

test('sw-tools: getToolNames 返回正确长度', () => {
  const names = getToolNames();
  assert.equal(names.length, SW_TOOLS.length);
});

test('sw-tools: getToolsByCategory 分组覆盖全部工具', () => {
  const grouped = getToolsByCategory();
  const totalAfterGroup = Object.values(grouped).reduce((acc, arr) => acc + arr.length, 0);
  assert.equal(totalAfterGroup, SW_TOOLS.length);
});

test('sw-tools: getToolsByCategory 的每条都属于正确分类', () => {
  const grouped = getToolsByCategory();
  for (const [cat, tools] of Object.entries(grouped)) {
    for (const tool of tools) {
      assert.equal(tool.category, cat, `${tool.name} 分组到了 ${cat},但自身 category=${tool.category}`);
    }
  }
});

test('sw-tools: 至少包含几个关键工具', () => {
  // These are shown in both the UI prototype and the docs; they should not be accidentally removed
  const required = ['create_part', 'create_fillet', 'extrude_feature', 'export_pdf', 'export_step'];
  const names = new Set(getToolNames());
  for (const r of required) {
    assert.ok(names.has(r), `缺少关键工具: ${r}`);
  }
});

// v23 : checklist canonique d'analyze_view (stabilisation des rapports)
const { ANALYZE_CHECKLIST, AGENT_SYSTEM_PROMPT, DEFAULT_SYSTEM_PROMPT } =
  await import('../dist/main/main/llm/prompts.js');
test('ANALYZE_CHECKLIST :5 points + sévérités fixes', () => {
  assert.ok(ANALYZE_CHECKLIST.includes("Traits d'axe"));
  assert.ok(ANALYZE_CHECKLIST.includes('Profondeur cotée'));
  assert.ok(ANALYZE_CHECKLIST.includes('Cartouche :'));
  assert.ok(ANALYZE_CHECKLIST.includes('Longueur totale'));
  assert.ok(ANALYZE_CHECKLIST.includes('normal, JAMAIS un finding')); // v24 : traitement vide OK
  assert.ok(ANALYZE_CHECKLIST.includes('NORMAL sur plastique'));      // v24 : croisillons POM OK
  assert.ok((ANALYZE_CHECKLIST.match(/\[BLOQUANT\]/g) || []).length >= 3);
  assert.ok(ANALYZE_CHECKLIST.includes('moletage'));
});

// v31 : identité Alice + nommage des vues (premier angle, jamais américain)
test('v31 identité Alice + nommage des vues', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('Alice'), 'agent: Alice');
  assert.ok(DEFAULT_SYSTEM_PROMPT.includes('Alice'), 'default: Alice');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('je suis Alice, ton assistante IA Solidworks'), 'intro FR');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('LEFT shows the RIGHT side'), 'règle vues premier angle');
});

// v39 : protocole d'audit imposé — captures AVANT synthèse
test('v39 AUDIT PROTOCOL :2 captures avant synthèse', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('AUDIT PROTOCOL'), 'protocole');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('analyze_view(recapture=true)'), 'captures');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('image-only facts'), 'faits image');
});

// v41 : la matière = comme le reste du cartouche — la bannière ne prime
// plus sur la capture : lire la cellule d'abord, « à confirmer » = dernier recours
test('v41 matière : capture d’abord, comme les autres champs', () => {
  assert.ok(ANALYZE_CHECKLIST.includes('LA LIRE SUR LA CAPTURE comme le reste du cartouche'),
    'checklist FR : lire la cellule sur la capture');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('READ the MATIÈRE cell on the audit capture'),
    'prompt EN : lire la cellule d’abord');
  const guide = readFileSync('src/main/agent/agent-loop-sidecar.ts', 'utf8');
  assert.ok(guide.includes('lu sur le plan » (à confirmer seulement si la cellule est absente'),
    'guidance : citer la valeur de la capture comme les autres champs');
});

// v38 : complétude — une ligne PAR point de checklist, jamais d'omission
test('v38 gate complétude : ligne par point', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('ONE explicit line per item'), 'ligne par item');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('never silently drop axes'), 'pas d’omission axes');
});

// v37 : sévérité matière — non-lue API ≠ [BLOQUANT]
test('v37 matière non lue = secondaire, prime sur bible §2', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('MATERIAL SEVERITY'), 'règle sévérité');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('OVERRIDES bible §2'), 'override');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('NEVER report [BLOQUANT] for material'), 'jamais BLOQUANT API');
});

// v35 : échelle/unités/norme de données — ne plus conclure « à compléter »
test('v35 échelle + unités exposées, cartouche_etat honnête', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('infos.echelle_vues'), 'échelle');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('infos.unites'), 'unités');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('cartouche_etat'), 'état honnête');
});

// v34 : cartouche = API first + guidance analyze_view + axe de coupe explicite
test('v34 cartouche API + axes coupe A-A', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('CARTOUCHE = API FIRST'), 'règle API');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('infos.cartouche_feuille'), 'props feuille');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('axes manquants (Vue en coupe A-A)'), 'coupe A-A');
});

// v33 : axes = preuve par vue + étiquettes de vues sans nom positionnel
test('v33 axes par vue + interdiction des noms positionnels', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('AXES = PER-VIEW EVIDENCE'), 'axes par vue');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('VIEW LABELS'), 'étiquettes vues');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('NEVER use positional names'), 'ban position');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('répétée sur Vue de mise en planX'), 'redondance = noms SW');
});

// v32 : la redondance de filetage est vision-only — énumération obligatoire
test('v32 auto-contrôle redondance : énumérer les désignations vue par vue', () => {
  assert.ok(AGENT_SYSTEM_PROMPT.includes('REDUNDANCY SELF-CHECK'), 'règle présente');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('VISION-ONLY'), 'canal assumé');
  assert.ok(AGENT_SYSTEM_PROMPT.includes('naming BOTH views'), 'exiger les 2 vues');
});
