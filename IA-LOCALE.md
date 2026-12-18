# IA LOCALE « alice-sw » — modèle hyper-spécialisé SolidWorks

> **Objectif** : un petit modèle (Ollama, ~2 Go) entraîné UNIQUEMENT sur le
> protocole d'audit/création SolidWorks d'Alice — imbattable sur ce sujet,
> volontairement nul ailleurs. Plan en8 étapes ; cette page = vérité terrain
> du projet (scores, commandes, état). Détail des runs : `JOURNAL.md`.

## État (2026-12-18)

| Étape | Objectif | État |
|---|---|---|
| 0 | Brancher Alice sur Ollama (preset existant `localhost:11434/v1`) | ✅ fait (Réglages → Ollama local) |
| 1 | Choisir le modèle de base | ✅ **qwen2.5:3b** (+ variante1.5b) — `ollama pull qwen2.5:3b` |
| 2 | **Baseline** mesurée (banc `eval/`) | ✅ **6/18** officiel (scoring v3) — trace `read_guidance` → paraphrase, zéro audit |
| 3 | Config strict minimum | ✅ `setx OLLAMA_CONTEXT_LENGTH 8192` + relance Ollama — **plafond atteint** (7→9→6, le modèle ne poursuit pas le protocole) |
| 4 | **Dataset** SFT | ✅ v1 : **128 traces** (`train/build_dataset.mjs` → `dataset.jsonl` gitignoré) |
| 5 | Entraînement (LoRA) | ⬜ Colab T4 + `train/colab_qlora.py` (à livrer) → GGUF → `ollama create alice-sw` |
| 6 | **Ré-éval** | ⬜ `node eval/baseline.mjs --model alice-sw` — cible **≥14/18** (protocole complet +6 lignes-verdict) |
| 7 | Vision (modèle dédié pour les captures) | ⬜ décision sur résultats (Alice a déjà un `visionModel` séparé) |

## Scores du banc (avant/après)

| Modèle | Score | Trace |
|---|---|---|
| qwen2.5:3b — run1 (ctx4096, banc v1) | 7/18 | `analyze_view ×10`, synthèse vide |
| qwen2.5:3b — run2 (ctx8192) | 9/18 | `read_guidance` → s'arrête (faux positifs de scoring) |
| **qwen2.5:3b — officiel (scoring v3)** | **6/18** | `read_guidance` → paraphrase de la bible, zéro audit |
| alice-sw (après étape5) | ⬜ | à mesurer |

## Commandes rapides

```powershell
# baseline / ré-éval (dans Ollama-windows\)
node eval\baseline.mjs                  # défaut : qwen2.5:3b
node eval\baseline.mjs --model alice-sw # après entraînement
node eval\baseline.mjs --selftest       # vérifier le banc

# dataset (étape4)
node train\build_dataset.mjs            # régénérer dataset.jsonl
node train\build_dataset.mjs --selftest
```

## Pourquoi entraîner (diagnostic baseline)

La config ne suffit pas : le modèle appelle `read_guidance` puis **répond**
sans jamais `audit_drawing` ni synthèse à6 lignes. Deux apprentissages ciblés :
1. **sélection/poursuite d'outils** : guidance → audit →2 captures ;
2. **convergence** : synthèse finale « UNE LIGNE PAR POINT ».
Le dataset (étape4) enseigne exactement ces deux choses, avec le prompt
système réel (le modèle mémorise le protocole tel qu'Alice l'exécute).
