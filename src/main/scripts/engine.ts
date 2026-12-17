// src/main/scripts/engine.ts
//
// 脚本执行引擎 v3 (P6)。
//
// 关键修复：超时不再产生孤儿进程。
//   旧版用 `exec("chcp 65001 >nul && cscript ...")` 经 cmd 执行，timeout 只杀得掉
//   cmd 外壳，cscript 子进程继续在后台改 SolidWorks 文档 —— UI 报了"超时失败"，
//   脚本却还在跑，用户重试就是双重执行。
//   现在改用 spawn 直接起 cscript/python 拿真实 pid，超时用 `taskkill /T /F`
//   杀整棵进程树；cscript 用 //U 参数输出 UTF-16 到管道，不再需要 chcp。

import * as fs from 'fs';
import * as os from 'os';
import * as path from 'path';
import { spawn } from 'child_process';
import type { ScriptLanguage, ScriptResult } from '../../shared/types';
import { validateScript } from './sanitizer';
import { vbaToVbs, detectRuntimes, checkVbsCompatibility } from './vba-macro-writer';
import type { SolidWorksBridge } from '../com/sw-bridge';
import { resolvePythonPath } from '../python-path';
import { writeVBSFile, safeUnlink } from '../com/vbs-writer';

const PYTHON_TIMEOUT_MS = 60_000;
const VBS_TIMEOUT_MS = 60_000;

type Runtime = 'python' | 'cscript';

interface SpawnOutcome {
  stdout: string;
  stderr: string;
  exitCode: number | null;
  timedOut: boolean;
  spawnError?: string;
}

/** Kill the entire process tree on Windows (taskkill /T); plain kill elsewhere. */
function killTree(pid: number | undefined): void {
  if (!pid) return;
  if (process.platform === 'win32') {
    try {
      spawn('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true });
    } catch { /* best effort */ }
  } else {
    try { process.kill(pid, 'SIGKILL'); } catch { /* ignore */ }
  }
}

/**
 * Run a child process with hard tree-kill on timeout.
 * `encoding` — how to decode the piped stdout/stderr.
 */
function runProcess(
  cmd: string,
  args: string[],
  timeoutMs: number,
  encoding: 'utf8' | 'utf16le',
): Promise<SpawnOutcome> {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { windowsHide: true });
    const outChunks: Buffer[] = [];
    const errChunks: Buffer[] = [];
    let timedOut = false;
    let settled = false;

    const timer = setTimeout(() => {
      timedOut = true;
      killTree(child.pid);
    }, timeoutMs);

    const finish = (exitCode: number | null, spawnError?: string) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve({
        stdout: Buffer.concat(outChunks).toString(encoding).trim(),
        stderr: Buffer.concat(errChunks).toString(encoding).trim(),
        exitCode,
        timedOut,
        spawnError,
      });
    };

    child.stdout.on('data', (d: Buffer) => outChunks.push(d));
    child.stderr.on('data', (d: Buffer) => errChunks.push(d));
    child.on('error', (e) => finish(null, e.message));
    child.on('close', (code) => finish(code));
  });
}

export class ScriptEngine {
  private preferredRuntime: Runtime | null = null;
  private runtimeDetected = false;

  constructor(private readonly bridge: SolidWorksBridge) {}

  async detectRuntime(): Promise<Runtime> {
    if (this.runtimeDetected && this.preferredRuntime) return this.preferredRuntime;
    const runtimes = await detectRuntimes();
    if (runtimes.includes('cscript')) {
      this.preferredRuntime = 'cscript';
    } else if (runtimes.includes('python')) {
      this.preferredRuntime = 'python';
    } else {
      this.preferredRuntime = 'cscript';
    }
    this.runtimeDetected = true;
    return this.preferredRuntime;
  }

  getRuntime(): Runtime | null {
    return this.preferredRuntime;
  }

  async run(code: string, language: ScriptLanguage): Promise<ScriptResult> {
    const validation = validateScript(code, language);
    if (!validation.safe) {
      return {
        success: false, output: '',
        error: `Contrôle de sécurité échoué : ${validation.issues.join('; ')}`,
        duration: 0,
      };
    }

    if (language !== 'python') {
      const compat = checkVbsCompatibility(code);
      if (compat.length > 0) {
        return {
          success: false, output: '',
          error: `Le script contient de la syntaxe VBA incompatible avec l'exécution arrière-plan : ${compat.join('; ')}`,
          duration: 0,
        };
      }
    }

    const start = Date.now();
    try {
      if (language === 'python') {
        return await this.runPython(code, start);
      }
      return await this.runVBS(code, start);
    } catch (err) {
      return {
        success: false, output: '',
        error: err instanceof Error ? err.message : String(err),
        duration: Date.now() - start,
      };
    }
  }

  // ===== VBScript 执行（主路径）=====
  private async runVBS(vbaCode: string, startedAt: number): Promise<ScriptResult> {
    const ts = Date.now();
    const resultPath = path.join(os.tmpdir(), `sw_result_${ts}.json`);

    const vbsCode = vbaToVbs(vbaCode, { resultFilePath: resultPath });
    const scriptPath = writeVBSFile(vbsCode, 'sw_macro');

    const cscriptPath = `${process.env.SYSTEMROOT || 'C:\\Windows'}\\System32\\cscript.exe`;
    // //U: force Unicode (UTF-16LE) stdout on pipes — replaces the old chcp-via-cmd hack
    const out = await runProcess(cscriptPath, ['//NoLogo', '//U', scriptPath], VBS_TIMEOUT_MS, 'utf16le');

    const resultData = readResultFile(resultPath);
    safeUnlink(scriptPath);
    safeUnlink(resultPath);

    if (out.spawnError) {
      return { success: false, output: '', error: out.spawnError, duration: Date.now() - startedAt };
    }
    if (out.timedOut) {
      return {
        success: false,
        output: out.stdout,
        error:
          `Délai dépassé pour le script (${VBS_TIMEOUT_MS / 1000} s) — processus forcé à l'arrêt.` +
          `Causes possibles : SolidWorks reconstruit/est occupé, une boîte de dialogue attend une confirmation, ou l'opération est trop complexe.` +
          `Vérifiez l'état de SolidWorks puis réessayez (le script a pu s'exécuter partiellement avant le délai).`,
        duration: Date.now() - startedAt,
        data: resultData ?? undefined,
      };
    }
    if (out.exitCode !== 0) {
      // P81: cscript reports syntax errors on STDOUT, not stderr, so a failing macro used
      // to surface as a bare "脚本退出码 1" with no clue what was wrong — the model then
      // rewrote the macro five times, bisecting blind, and blamed our static checker for
      // rejecting valid code it had never actually rejected. Fall through to stdout.
      const detail =
        (resultData && !resultData.success ? resultData.message : '') ||
        out.stderr?.trim() ||
        out.stdout?.trim().split(/\r?\n/).filter(Boolean).slice(-4).join('\n') ||
        '';
      return {
        success: false,
        output: out.stdout,
        error: detail
          ? `Échec d'exécution du script (code de sortie ${out.exitCode}) :\n${detail}`
          : `Code de sortie ${out.exitCode} du script, sans aucune sortie d'erreur.`,
        duration: Date.now() - startedAt,
        data: resultData ?? undefined,
      };
    }
    if (resultData) {
      const echoOut = out.stdout;
      return {
        success: resultData.success,
        output: echoOut ? `${echoOut}\n${resultData.message || ''}`.trim() : resultData.message || '',
        error: resultData.success ? undefined : resultData.message,
        duration: Date.now() - startedAt,
        data: resultData,
      };
    }
    // 没有结果文件 = 脚本提前退出而未上报，绝不能当作成功
    return {
      success: false,
      output: out.stdout,
      error:
        "Le script n'a pas renvoyé de résultat (arrêt prématuré ou terminé)." +
        (out.stderr ? ` stderr: ${out.stderr}` : '') +
        (out.stdout ? ` Sortie : ${out.stdout}` : ''),
      duration: Date.now() - startedAt,
    };
  }

  // ===== Python 执行 =====
  private async runPython(code: string, startedAt: number): Promise<ScriptResult> {
    const ts = Date.now();
    const resultPath = path.join(os.tmpdir(), `sw_result_${ts}.json`);
    const scriptPath = path.join(os.tmpdir(), `sw_script_${ts}.py`);

    const enrichedCode = `import os as __os__\n__result_path__ = r"${resultPath}"\n\n${code}`;
    fs.writeFileSync(scriptPath, enrichedCode, 'utf8');

    // P12: 与 sidecar 同源的解释器解析（内置运行时优先，零用户安装）
    const pythonCmd = resolvePythonPath();
    const out = await runProcess(pythonCmd, [scriptPath], PYTHON_TIMEOUT_MS, 'utf8');

    const resultData = readResultFile(resultPath);
    safeUnlink(scriptPath);
    safeUnlink(resultPath);

    if (out.spawnError) {
      return { success: false, output: '', error: `Échec du démarrage de Python : ${out.spawnError}`, duration: Date.now() - startedAt };
    }
    if (out.timedOut) {
      return {
        success: false, output: out.stdout,
        error: `Délai dépassé pour le script Python (${PYTHON_TIMEOUT_MS / 1000} s) — arbre de processus terminé.`,
        duration: Date.now() - startedAt, data: resultData ?? undefined,
      };
    }
    if (out.exitCode !== 0) {
      return {
        success: false, output: out.stdout,
        error: resultData?.message || out.stderr || `Code de sortie ${out.exitCode}`,
        duration: Date.now() - startedAt, data: resultData ?? undefined,
      };
    }
    return {
      success: resultData?.success ?? true,
      output: resultData?.message || out.stdout || '',
      error: out.stderr || undefined,
      duration: Date.now() - startedAt, data: resultData ?? undefined,
    };
  }
}

function readResultFile(p: string): { success: boolean; message: string } | null {
  try {
    if (fs.existsSync(p)) {
      const buf = fs.readFileSync(p);
      const text =
        buf.length >= 2 && buf[0] === 0xff && buf[1] === 0xfe
          ? buf.subarray(2).toString('utf16le')
          : buf.toString('utf8');
      return JSON.parse(text);
    }
  } catch { /* ignore */ }
  return null;
}
