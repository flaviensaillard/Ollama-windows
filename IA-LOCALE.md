# IA LOCALE « alice-sw » — spécialisation SolidWorks

> **But** : spécialiser Alice sur les tâches SolidWorks choisies. La priorité
> est la fiabilité, pas d'affirmer qu'un modèle est « imbattable » ou de
> maximiser un nombre d'exemples. Tracker des étapes : `JOURNAL.md` ; état des
> données/entraînement : `train/README.md`.

## État du projet

| Étape | Objectif | État |
|---|---|---|
| 0 | Brancher Alice à Ollama local | ✅ fait (Réglages → Ollama local) |
| 1 | Modèle de base | ✅ qwen2.5:3b (`ollama pull qwen2.5:3b`) |
| 2 | Mesurer la baseline | ✅ **6/18** officiel (banc `eval/`, scoring v3) |
| 3 | Configurer le contexte | ✅ `OLLAMA_CONTEXT_LENGTH 8192` + relance ; le modèle s'arrête encore après `read_guidance` |
| 4 | Constituer un corpus fiable | 🟡 **pas prêt** : l'ancien générateur donne 128 permutations synthétiques d'un seul cas, non validées ; ne pas entraîner avec |
| 5 | Fine-tuning LoRA | ⏸ bloqué jusqu'à corpus fiable + inventaire du matériel ; pas de compte Colab nécessaire aujourd'hui |
| 6 | Ré-évaluer | ⬜ après un entraînement justifié, sur le même banc et des documents indépendants |
| 7 | Vision des plans | ⬜ décision après le pilote ; garder distinct le traitement des images et le modèle texte/outils |

## Scores mesurés

| Modèle | Score | Observation |
|---|---:|---|
| qwen2.5:3b — run 1, contexte par défaut | 7/18 | `analyze_view ×10`, synthèse vide |
| qwen2.5:3b — run 2, contexte 8192 | 9/18 sous l'ancien scoring | `read_guidance`, puis arrêt ; faux positifs de contenu |
| **qwen2.5:3b — officiel, scoring v3** | **6/18** | `read_guidance`, paraphrase de la bible, zéro audit |
| alice-sw après fine-tuning | — | pas entraîné |

Ces résultats viennent d'un cas et du banc textuel ; ils ne représentent pas
encore une évaluation exhaustive de centaines de plans.

## Décision de calcul et données

**Ne pas créer de compte Google Colab maintenant.** Colab pourrait aider plus
tard si le PC n'a pas de GPU adapté, mais seulement après la construction et la
validation d'un corpus d'entraînement expurgé et autorisé. Les PDF et fichiers
SolidWorks natifs restent locaux par défaut. Voir `train/README.md` pour le
pipeline de collecte/extraction et les conditions de décision.

Le fichier parfois appelé « 128 traces » n'est **pas** un dataset SFT : les
128 lignes sont des permutations de texte avec les mêmes retours d'outils et
un seul plan source. Le selftest vérifie le format, pas la justesse des réponses.

## Commandes actuelles

```powershell
node eval\baseline.mjs                  # baseline : qwen2.5:3b
node eval\baseline.mjs --selftest       # vérifier le banc d'évaluation
node train\build_dataset.mjs --selftest # banc synthétique de format seulement
```

Ne pas utiliser le `synthetic-smoke.jsonl` éventuellement généré pour
l'entraînement, et ne pas le téléverser vers un service cloud.
