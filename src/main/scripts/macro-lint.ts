// src/main/scripts/macro-lint.ts
//
// P58: static checks for agent-written VBA/VBScript macros.
//
// Models write fluent SolidWorks macros — training data is full of them — but fluency
// is not correctness, and VBA is a language where being wrong does not raise. The
// failures we saw in real generated macros were always the same four:
//
//   1. Millimetres passed straight to a metric API. `FeatureExtrusion2(..., 40, ...)`
//      means FORTY METRES. The macro "succeeds" and produces nonsense.
//   2. `On Error Resume Next` at the top, so every subsequent failure is silent and
//      the macro reports success having done nothing.
//   3. Invented entity names — "PinionShaft-1@Assem1/圆柱面" — SelectByID2 returns
//      False, nothing is selected, the next call quietly no-ops.
//   4. Hard-coded API arity (`FeatureCut3` with exactly 25 args), which 400s on a
//      SolidWorks whose signature has one more optional parameter.
//
// These are ERRORS or WARNINGS, not a security matter — sanitizer.ts still runs
// separately for that. Errors block execution; warnings ride along in the result so
// the model learns what to fix.

export interface MacroLintIssue {
  severity: 'error' | 'warning';
  line: number;
  message: string;
}

export interface MacroLintResult {
  ok: boolean;
  issues: MacroLintIssue[];
}

/** Metric SolidWorks APIs whose numeric arguments are METRES / RADIANS, not mm / degrees. */
const METRIC_APIS = [
  'FeatureExtrusion', 'FeatureCut', 'FeatureRevolve', 'FeatureFillet', 'FeatureChamfer',
  'InsertFeatureShell', 'InsertShell', 'InsertRefPlane', 'CreateCornerRectangle',
  'CreateCenterRectangle', 'CreateCircle', 'CreateLine', 'CreateCenterLine', 'CreateArc',
  'CreatePolygon', 'AddComponent', 'AddMate', 'SetSystemValue', 'SetDepth',
  'FeatureLinearPattern', 'FeatureCircularPattern', 'CreateFillet',
];

/** A literal this large can only be a mm value fed to a metre API (1 m = a metre-wide part). */
const SUSPICIOUS_MM = 1.0;

/**
 * P79: a length that big is not a length at all — it is an option bitmask.
 *
 * The check used to flag EVERY large literal near a metric API, so
 * FeatureFillet3(196609, 0.01, …) was rejected for "passing 196609 millimetres" when
 * 196609 is swFilletFeature flags and 0.01 is the actual radius. The model wrote correct
 * code twice and was refused both times, which is worse than not checking: it teaches the
 * model to distrust a guard that is usually right.
 *
 * 10 metres is already an implausible dimension for a SolidWorks part, and every real
 * mm-for-metres slip we have seen was a plain part dimension (40, 80, 194…). Anything
 * beyond this is left alone.
 */
const IMPLAUSIBLE_AS_MM = 10_000;

/** Argument positions that are flags/enums rather than lengths, per API. */
const FLAG_ARGS: Record<string, number[]> = {
  FeatureFillet: [0],        // options bitmask
  FeatureChamfer: [0],
  FeatureExtrusion: [0, 1, 2, 3, 4],   // Sd, Flip, Dir, T1, T2 — lengths start at D1
  FeatureCut: [0, 1, 2, 3, 4],
  FeatureRevolve: [0],
  InsertRefPlane: [0, 2, 4],  // constraint types interleave with values
  SetSystemValue: [],
};

function stripStrings(line: string): string {
  return line.replace(/"(?:[^"]|"")*"/g, '""');
}

export function lintMacro(code: string): MacroLintResult {
  const issues: MacroLintIssue[] = [];
  const lines = (code ?? '').split(/\r?\n/);

  lines.forEach((raw, i) => {
    const n = i + 1;
    const line = stripStrings(raw);
    if (/^\s*'/.test(line)) return; // comment

    // 1. Silent-failure mode
    if (/\bOn\s+Error\s+Resume\s+Next\b/i.test(line)) {
      issues.push({
        severity: 'error',
        line: n,
        message: "On Error Resume Next laisse chaque échec suivant passer silencieusement — la macro « réussit » sans rien faire."
          + "Supprimez-le ; cet outil vous remontera la vraie exception et le numéro de ligne.",
      });
    }

    // 2. mm passed to a metric API
    for (const api of METRIC_APIS) {
      const re = new RegExp(`\\b${api}\\d*\\s*\\(([^)]*)\\)`, 'i');
      const m = re.exec(line);
      if (!m) continue;
      const flagPositions = FLAG_ARGS[api] ?? [];
      const bad = m[1]
        .split(',')
        .map((a, idx) => ({ a: a.trim(), idx }))
        // P79: skip the argument slots that carry flags/enums rather than lengths
        .filter(({ idx }) => !flagPositions.includes(idx))
        .filter(({ a }) => /^-?\d+(\.\d+)?$/.test(a))
        .map(({ a }) => a)
        .filter((a) => {
          const v = Math.abs(parseFloat(a));
          return v > SUSPICIOUS_MM && v < IMPLAUSIBLE_AS_MM;
        });
      if (bad.length) {
        issues.push({
          severity: 'error',
          line: n,
          message: `Le paramètre de longueur de ${api} est en MÈTRES, mais on trouve ${bad.slice(0, 3).join(', ')} — `
            + `on dirait des millimètres passés tels quels (soit ${bad[0]} mètres). Écrivez ${bad[0]}/1000 ou ${bad[0]} * 0.001.`,
        });
        break;
      }
    }

    // 3. Invented entity names — the classic assembly-path guess
    const sel = /SelectByID2?\s*\(\s*"([^"]*)"/i.exec(raw);
    if (sel && /@/.test(sel[1]) && /面|Face|Edge|边/i.test(sel[1])) {
      issues.push({
        severity: 'warning',
        line: n,
        message: `Un nom de face/arête avec @ comme « ${sel[1]} » est quasi impossible à deviner : SelectByID2 renverra False et les appels suivants échoueront en silence.`
          + "Utilisez list_features / list_components pour les vrais noms, ou les outils existants (sélection sémantique des faces/arêtes).",
      });
    }

    // 4. Return values never checked
    if (/\bSet\s+\w+\s*=\s*\w*(FeatureExtrusion|FeatureCut|FeatureRevolve)\d*\s*\(/i.test(line)) {
      // fine — the result is captured; we only warn on the bare-call form below
    } else if (/^\s*\w*\.(FeatureExtrusion|FeatureCut|FeatureRevolve)\d*\s*\(/i.test(line)) {
      issues.push({
        severity: 'warning',
        line: n,
        message: "Le retour de création de fonctionnalité n'est pas capté : un échec passe inaperçu. Écrivez Set f = ... et vérifiez If f Is Nothing.",
      });
    }
  });

  // 5. Hard-coded arity on the APIs known to drift between releases
  if (/\bFeatureCut[34]?\s*\(/i.test(code) || /\bFeatureExtrusion[23]?\s*\(/i.test(code)) {
    issues.push({
      severity: 'warning',
      line: 0,
      message: "Le nombre de paramètres de FeatureCut / FeatureExtrusion change selon la version de SolidWorks (25/26/27 selon les versions),"
        + "un nombre fixe provoque une erreur400 ailleurs. Préférez les outils extrude / cut_extrude — ils cherchent automatiquement le bon nombre de paramètres.",
    });
  }

  return { ok: !issues.some((x) => x.severity === 'error'), issues };
}

/** Render issues for the model: grouped, line-numbered, actionable. */
export function formatLintIssues(issues: MacroLintIssue[]): string {
  if (!issues.length) return '';
  const fmt = (x: MacroLintIssue) =>
    `${x.severity === 'error' ? '✖' : '⚠'} ${x.line ? `Ligne ${x.line}` : 'Global'} : ${x.message}`;
  return issues.map(fmt).join('\n');
}
