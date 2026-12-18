# Étapes 4-6 — Entraînement du modèle « alice-sw »

Pipeline complet : **dataset → LoRA (Colab) → GGUF → Ollama → ré-éval**.
Le banc `eval/baseline.mjs` mesure avant/après (référence : **6/18**).

## Étape 4 — Dataset (FAIT, v1)

```bash
node train/build_dataset.mjs            # → train/dataset.jsonl (gitignoré)
node train/build_dataset.mjs --selftest # vérifie le générateur
```

- **128 traces complètes** = 8 formulations ×4 synthèses d'or ×4 paires de
  questions. Chaque trace : prompt système RÉEL + séquence exacte
  `read_guidance → audit_drawing → analyze_view ×2 → synthèse conforme`.
- Les4 synthèses d'or couvrent : verdicts terrain (M-260061-4), matière lue
  sur la capture (règle v41), honnêteté « non vérifié », format bulletin court.
- Amplification possible : ajouter des kickoffs/questions/finals dans
  `build_dataset.mjs` et régénérer.

## Étape 5 — Entraînement (à faire sur Colab, T4 gratuit suffit)

Le script détaillé arrive (fichier `train/colab_qlora.py`) — schéma :

1. **Uploader** `train/dataset.jsonl` dans Colab ;
2. **QLoRA** sur `Qwen/Qwen2.5-3B-Instruct` (unsloth) : ~30-60 min sur T4,
   loss uniquement sur les tours assistant (standard) ;
3. **Export GGUF** quantifié `q4_k_m` (ou merge full pour commencer) ;
4. **Import Ollama** sur ta machine :
   ```powershell
   # Modelfile :  FROM ./alice-sw-q4_k_m.gguf
   ollama create alice-sw -f Modelfile
   ollama list        # → alice-sw présent
   ```

## Étape 6 — Ré-éval (le même banc, le même score)

```powershell
node eval/baseline.mjs --model alice-sw
```

- **Cible** : gain net sur `protocole_*` (audit + captures appelés,
  ordre respecté) et `ligne_*` (6 lignes-verdict) — objectif ≥14/18.
- **Si un bloc stagne** → dataset++ (étape4) : ajouter les traces qui
  ciblent la défaillance, régénérer, ré-entraîner (itérer).

## Limites connues

- Le banc est **textuel** : les points d'image notent l'honnêteté, pas le
  verdict terrain (étape7 = modèle vision dédié).
- Le scoring juge les **lignes-verdict** uniquement (une règle citée n'est
  pas un verdict) — voir `eval/README.md`.
