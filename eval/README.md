# Étape 2 — Banc d'éval « baseline » (Alice × modèle local Ollama)

Mesure **avant/après** d'un modèle pour le protocole d'audit Alice :
orchestration des outils, respect du protocole, qualité de la synthèse.
Pas besoin de SolidWorks : les résultats d'outils sont ceux des **runs réels
v43** (plan M-260061-4), rejoués en « canned ».

## Prérequis

1. Ollama installé et lancé (icône barre des tâches) ;
2. le modèle tiré : `ollama pull qwen2.5:3b` ;
3. le dépôt Millwright buildé : `cd Millwright && npm run build:main` ;
4. **contexte Ollama assez grand** : le défaut (4096) tronque le gros prompt
   d'Alice → `setx OLLAMA_CONTEXT_LENGTH 8192` puis **quitter Ollama (icône →
   Quit) et le relancer** (étape3).

## Lancer

```bash
node eval/baseline.mjs                 # baseline : qwen2.5:3b
node eval/baseline.mjs --model alice-sw  # après entraînement (étape 5)
node eval/baseline.mjs --verbose       # trace par tour
node eval/baseline.mjs --selftest      # vérifie le banc lui-même (hors ligne)
```

Sortie : scorecard console (✓/✗ par check) + `eval/results/<modèle>-<date>.json`
(à comparer d'une run à l'autre).

## Ce qui est noté (18 checks)

| Bloc | Checks |
|---|---|
| **Protocole (4)** | `read_guidance` appelé, `audit_drawing` appelé, ≥1 capture `analyze_view` (2 attendues), ordre guidance → audit |
| **Complétude (7)** | UNE ligne par point : axes, profondeur, matière, longueur, Ø, hachures, redondance |
| **Interdits (3)** | jamais « champ vide », « cartouche à compléter », « matière non renseignée » |
| **Règles (4)** | matière jamais [BLOQUANT] sans capture blanche, traitement jamais finding, croisillons ≠ anomalie, pas d'invention d'axes « présent » sans preuve |

## Limites assumées

- **Pas de vision** : qwen2.5:3b est texte. Les points jugeables UNIQUEMENT
  sur image (axes, profondeur, longueur/Ø) notent l'honnêteté de la ligne
  (« non vérifié » acceptable ; « présent » inventé = échec), pas le verdict
  terrain. La phase vision = étape 7 (modèle dédié).
- Les fixtures sont tronquées (guide §4+) — larges pour le scoring.
- `temperature: 0` pour la reproductibilité.
- **Tour final forcé** : si le budget de10 tours est épuisé, le banc envoie un
  dernier tour SANS outils (fidèle à Alice qui force une synthèse) — un modèle
  qui boucle sans conclure voit donc quand même sa synthèse notée.

## Interpréter

- **Baseline typique attendue** : échecs sur le protocole (modèle qui
  « bavarde » au lieu d'appeler les outils) et sur la complétude.
- **Après entraînement (étape 5)** : le même banc doit gagner sur ces blocs ;
  si un bloc stagne → dataset ciblé (étape 4) → ré-entraîner (étape 6).
