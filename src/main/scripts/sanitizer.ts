// src/main/scripts/sanitizer.ts
//
// 脚本安全校验 (P6 加固)。
// 策略:保守黑名单 + 明确风险项清单。
// P6 补上的绕过口：VBS 动态执行(ExecuteGlobal/Execute/Eval —— 一行即可绕过全部
// 规则)、Shell.Application、WScript.CreateObject、WMI、Python 的 eval/exec/
// ctypes/__import__。
// 已知局限：黑名单防呆不防恶，脚本以用户权限运行；文档自定义属性等不可信数据会
// 进入模型上下文(提示注入面)，因此这里必须把"动态执行"类原语全部堵死。

import type { ScriptValidation, ScriptLanguage } from '../../shared/types';

interface BlockedPattern {
  pattern: RegExp;
  reason: string;
  /** 适用的语言,不填表示通用 */
  languages?: ScriptLanguage[];
}

const BLOCKED_PATTERNS: BlockedPattern[] = [
  // —— 进程与系统控制 ——
  { pattern: /\b(kill|taskkill|shutdown|logoff)\b/i, reason: 'Arrêt de processus / extinction système' },
  { pattern: /\bformat\s+[a-z]:\s*[\\/]?/i, reason: 'Formatage de disque' },
  { pattern: /\breg(?:\.exe)?\s+(add|delete|import)\b/i, reason: 'Modification du registre' },
  { pattern: /\bnet\s+(user|localgroup|accounts)\b/i, reason: 'Gestion de comptes utilisateurs' },
  { pattern: /\bset-executionpolicy\b/i, reason: 'Changement de politique d\'exécution PowerShell' },

  // —— 动态执行（P6：黑名单的逃逸门，必须全堵）——
  { pattern: /\b(ExecuteGlobal|Execute|Eval)\s*[(]/i, reason: 'Exécution de code dynamique VBS', languages: ['vba'] },
  { pattern: /\b(eval|exec|compile)\s*\(/, reason: 'Exécution de code dynamique Python', languages: ['python'] },
  { pattern: /\b__import__\s*\(/, reason: 'Import dynamique Python', languages: ['python'] },
  { pattern: /\bimportlib\b/, reason: 'Import dynamique Python (importlib)', languages: ['python'] },
  { pattern: /\bimport\s+ctypes\b|\bctypes\./, reason: 'Appel natif Python (ctypes)', languages: ['python'] },

  // —— 文件系统危险操作(VBA) ——
  {
    pattern: /\b(Kill|DeleteFile|RmDir|FileSystemObject\.DeleteFile|FileSystemObject\.DeleteFolder)\s*\(/i,
    reason: 'Suppression de fichiers/dossiers VBA',
    languages: ['vba'],
  },
  { pattern: /\bShell\s*\(/i, reason: 'Exécution de commande via Shell VBA', languages: ['vba'] },
  { pattern: /\bWScript\.Shell\b/i, reason: 'Exécution de commande via Windows Script Host', languages: ['vba'] },
  { pattern: /\bCreateObject\s*\(\s*["']WScript/i, reason: 'Création d\'objet WScript', languages: ['vba'] },
  // P6: 其余高危 COM 对象
  { pattern: /\bCreateObject\s*\(\s*["']Shell\.Application/i, reason: 'Création d\'objet Shell.Application', languages: ['vba'] },
  { pattern: /\bWScript\.CreateObject\b/i, reason: 'Création d\'objet via WScript.CreateObject', languages: ['vba'] },
  { pattern: /\bwinmgmts:/i, reason: 'Accès WMI (gestion système)', languages: ['vba'] },
  { pattern: /\bGetObject\s*\(\s*["'](?!,)/i, reason: 'GetObject sur objet externe (seule la connexion SolidWorks est autorisée)', languages: ['vba'] },

  // —— 文件系统危险操作(Python) ——
  { pattern: /\bos\.(system|popen|execl?|execvp?|spawnl?)\b/, reason: 'Exécution de commande Python', languages: ['python'] },
  { pattern: /\bsubprocess\.(call|run|Popen|check_output)\b/, reason: 'Appel subprocess', languages: ['python'] },
  { pattern: /\bshutil\.rmtree\b/, reason: 'Suppression récursive shutil', languages: ['python'] },
  { pattern: /\bos\.remove\b/, reason: 'Suppression de fichier (os.remove)', languages: ['python'] },
  { pattern: /\bos\.unlink\b/, reason: 'Suppression de fichier (os.unlink)', languages: ['python'] },

  // —— 网络请求 ——
  { pattern: /\b(Invoke-WebRequest|Invoke-RestMethod)\b/i, reason: 'Requête réseau PowerShell' },
  { pattern: /\b(curl|wget)\s+https?:/i, reason: 'Téléchargement en ligne de commande' },
  { pattern: /\bMSXML2\.(XMLHTTP|ServerXMLHTTP)\b/i, reason: 'Requête HTTP depuis VBA', languages: ['vba'] },
  { pattern: /^\s*import\s+(urllib|requests|httpx|aiohttp|socket)\b/m, reason: 'Bibliothèque réseau Python', languages: ['python'] },
];

export function validateScript(code: string, language: ScriptLanguage): ScriptValidation {
  const issues: string[] = [];
  for (const { pattern, reason, languages } of BLOCKED_PATTERNS) {
    if (languages && !languages.includes(language)) continue;
    if (pattern.test(code)) {
      issues.push(reason);
    }
  }
  const uniq = Array.from(new Set(issues));
  return { safe: uniq.length === 0, issues: uniq };
}
