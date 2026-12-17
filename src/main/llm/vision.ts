// src/main/llm/vision.ts (P7: caption prompt is now locale-aware — English default,
// Chinese when the UI locale is zh; the old version always sent Chinese.)

import type { VisionConfig, LocaleName } from '../../shared/types';
import { toLLMError } from './errors';
import { llmFetch } from './net';
import { isOpenAIReasoningModel } from './thinking';

export interface AnalyzeImageInput {
  question: string;        // Question drafted by the main model = image-to-text prompt
  imageDataUrl: string;    // data:image/png;base64,...
  config: VisionConfig;    // Dedicated vision-model configuration
  signal?: AbortSignal;
  locale?: LocaleName;
}

const CAPTION_SYSTEM: Record<LocaleName, string> = {
  zh:
    'Tu es un assistant d\'analyse de vues 3D SolidWorks. Observe attentivement la capture pièce/assemblage donnée,' +
    'et réponds à la question de l\'utilisateur de façon précise, concrète et structurée : forme géométrique et caractéristiques principales, proportions et symétrie,' +
    'orientation actuelle, anomalies ou défauts visibles. Ne décris que ce que tu vois réellement ; dis clairement « illisible / incertain » pour ce qui ne peut pas être déterminé, sans inventer.',
  en:
    'You are a SolidWorks 3D-view analysis assistant. Examine the given part/assembly screenshot carefully and ' +
    'answer the question accurately, concretely, and in a structured way: geometry and main features, proportions ' +
    'and symmetry, current orientation, visible anomalies or defects. Describe only what you actually see; when ' +
    'something cannot be determined, say so explicitly — never guess.',
  fr:
    "Vous êtes un assistant d'analyse de vues 3D SolidWorks. Examinez attentivement la capture de la pièce ou " +
    "de l'assemblage donnée et répondez à la question de façon précise, concrète et structurée : géométrie et " +
    "fonctionnalités principales, proportions et symétrie, orientation actuelle, anomalies ou défauts visibles. " +
    "Ne décrivez que ce que vous voyez réellement ; si un point n'est pas déterminable, dites-le explicitement — " +
    "ne devinez jamais.",
};

export async function analyzeImage(input: AnalyzeImageInput): Promise<string> {
  const { question, imageDataUrl, config, signal } = input;
  const locale: LocaleName = input.locale === 'zh' ? 'zh' : 'en';
  const base = config.baseURL.replace(/\/+$/, '');
  const body = {
    model: config.model,
    messages: [
      { role: 'system', content: CAPTION_SYSTEM[locale] },
      {
        role: 'user',
        content: [
          { type: 'text', text: question?.trim() || (locale === 'zh' ? '请详细描述这个零件的当前状态。' : 'Describe the current state of this part in detail.') },
          { type: 'image_url', image_url: { url: imageDataUrl } },
        ],
      },
    ],
    // P131: OpenAI reasoning models (GPT-5.x / GPT-6) as the vision model 400'd on
    // max_tokens + temperature. Their cap also covers reasoning tokens, so 1024 would
    // leave an empty caption — give them room.
    ...(isOpenAIReasoningModel(config.baseURL, config.model)
      ? { max_completion_tokens: 8192 }
      : { temperature: 0.2, max_tokens: 1024 }),
    stream: false,
  };
  // P131: a caption is one non-streamed answer — its headers arrive only when it is done, so
  // the connect-stage timer must not apply (it killed and re-sent slow captions at 20 s).
  // VisionConfig.timeoutMs (default 120 s) is the total budget instead.
  const controller = new AbortController();
  const onAbort = () => controller.abort(signal?.reason);
  if (signal?.aborted) controller.abort(signal.reason);
  else signal?.addEventListener('abort', onAbort, { once: true });
  const timer = setTimeout(() => controller.abort(new Error('Délai dépassé pour la réponse du modèle visuel')), config.timeoutMs ?? 120_000);
  let res: Response;
  let text: string;
  try {
    res = await llmFetch(`${base}/chat/completions`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${config.apiKey}`,
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    }, undefined, { connectMs: 0 });
    text = await res.text();
  } catch (err) {
    throw toLLMError(err, 'Échec de la requête réseau du modèle visuel');
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', onAbort);
  }
  if (!res.ok) {
    throw toLLMError(new Error(text), `Échec de la requête du modèle visuel (HTTP ${res.status})`);
  }
  try {
    const data = JSON.parse(text);
    return data.choices?.[0]?.message?.content ?? '（Le modèle visuel n\'a renvoyé aucun texte）';
  } catch {
    return '（Réponse du modèle visuel illisible）';
  }
}

/** Read a local image file and return it as a data URL. The `format` argument comes from `sidecar capture_view`'s return value. */
export async function fileToDataUrl(
  readFileBase64: (p: string) => Promise<string>,
  imagePath: string,
  format: string,
): Promise<string> {
  const mime = format === 'png' ? 'image/png' : format === 'jpg' || format === 'jpeg' ? 'image/jpeg' : 'image/bmp';
  const b64 = await readFileBase64(imagePath);
  return `data:${mime};base64,${b64}`;
}
