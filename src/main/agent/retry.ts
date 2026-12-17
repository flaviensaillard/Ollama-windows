// src/main/agent/retry.ts
//
// P107/v10 : retry des appels LLM sur les pannes TRANSITOIRES (timeout, réseau,
// overload de passerelle, rate-limit,5xx). Extrait d'agent-loop-sidecar.ts pour
// être testable SANS Electron (le graphe d'imports du sidecar charge electron).
//
// v10 :5 tentatives (au lieu de3) + backoff exponentiel1-2-4-8 s — la gratuite
// z.ai renvoie « The service may be temporarily overloaded » aux heures de charge ;
// trois tentatives à0,8/1,6 s s'épuisaient avant que le service se libère.

/** Minimal event sink (mirrors SidecarAgentOptions.onEvent for retry notes). */
export interface RetryOpts {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- AgentEvent (sidecar) assignable ici
  onEvent?: (ev: any) => void;
  signal?: { aborted?: boolean };
}

function errText(e: unknown): string {
  if (e instanceof Error) return e.message;
  if (e && typeof e === 'object') {
    const o = e as any;
    return o.message || o.error?.message || JSON.stringify(o);
  }
  return String(e);
}

/** Wait the PROVIDER itself asks for (Groq429: "Please try again in20.66s"). */
export function suggestedWaitMs(text: string): number {
  const m = /try again in\s*([\d.]+)\s*s/i.exec(text);
  if (!m) return 0;
  const s = parseFloat(m[1]);
  if (!Number.isFinite(s) || s <= 0) return 0;
  return Math.min(45000, Math.round(s * 1000));
}

const TRANSIENT_CODES = new Set(['LLM_TIMEOUT', 'LLM_NETWORK_ERROR']);
const TRANSIENT_MSG =
  /timeout|eai_again|enotfound|econnreset|econnrefused|etimedout|temporarily|overloaded|rate.?limit|too many requests|\b429\b|\b50[0-3]\b|service unavailable|internal server error|bad gateway/;

/**
 * Run `fn` with transient-failure retry. Throws the last error once `retries`
 * is exhausted (or on a non-transient failure). `delay(attempt)` is
 * injectable so tests run without real backoff sleeps.
 */
export async function withRetry<T>(
  fn: () => Promise<T>,
  opts: RetryOpts,
  retries = 4,
  delay: (attempt: number) => number = (a) => Math.min(8000, 1000 * 2 ** a),
): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    try {
      return await fn();
    } catch (e) {
      const code = (e as any)?.code;
      const msg = errText(e).toLowerCase();
      const transient = TRANSIENT_CODES.has(code) || TRANSIENT_MSG.test(msg);
      if (!transient || attempt >= retries || opts.signal?.aborted) throw e;
      // v11 : honore l'attente demandée par le fournisseur (fenêtre TPM Groq ≈20 s)
      // par-dessus notre backoff — sinon les tentatives s'épuisent avant la fenêtre.
      const wait = Math.min(45000, Math.max(delay(attempt), suggestedWaitMs(errText(e))));
      opts.onEvent?.({ type: 'text', text: `(Service momentanément indisponible — nouvelle tentative ${attempt + 1}/${retries}…)` });
      await new Promise((r) => setTimeout(r, wait));
    }
  }
}
