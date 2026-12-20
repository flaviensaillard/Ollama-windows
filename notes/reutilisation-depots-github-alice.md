# Réutilisation de dépôts GitHub pour Alice — décision d’architecture

**Date : 15 décembre 2026**

**Périmètre :** un seul fichier natif `.SLDDRW`, `.SLDPRT` ou `.SLDASM` par exécution, extraction locale en lecture seule et audit déterministe. Le dessin reste limité à une feuille; aucune extension en scan de dossier, PDF, PDM, agent ou MCP.

## Décision

Réimplémenter dans Alice quelques **motifs d’architecture** observés dans les dépôts examinés; ne pas importer de dépôt tiers ni de code tiers à ce stade. Les sources consultées ne justifient pas une reprise de projet complète pour le périmètre d’Alice.

### Motifs appliqués dans Alice

- **Garde de lecture seule :** `train/snapshot_solidworks.py` fait passer ses appels au pont COM par `guarded_sw_get`, qui n’autorise que les membres de lecture recensés dans `READ_ONLY_SW_API_MEMBERS`. Un membre absent de cette allowlist est refusé avant l’appel au pont. Les opérations de cycle de vie (`OpenDoc6`, fermeture vérifiée, restauration du document actif) restent séparées et contrôlées; aucun appel de sauvegarde n’est présent.
- **Preuves et lacunes explicites :** les snapshots restent versionnés. Le rapport déterministe passe au schéma `alice-solidworks-local-audit-v2`, expose les lacunes de couverture sous `evidence_gaps` et garde les heuristiques au statut de candidats.
- **Disposition humaine :** le rapport et chaque constat commencent avec une disposition `pending`; aucune validation humaine n’est simulée par le code.
- **Normes :** `normative_basis.status` vaut `not_configured`, avec des listes vides. Aucune checklist GB/T, ISO ou exigence client n’est activée avant confirmation de la base applicable.

Cette allowlist est une défense en profondeur, pas une preuve formelle d’absence de tout effet de bord SolidWorks. Les noms de membres et le comportement COM doivent encore être vérifiés sur le poste Windows/SolidWorks réel.

## Sources tierces et licences

- [`coleas33/smart_SW`](https://github.com/coleas33/smart_SW), **AGPL-3.0** : référence d’architecture pour contrôles déterministes, preuves versionnées, lacunes explicites et garde des mutations. Aucun fichier, extrait de code, dépendance ou fournisseur de ce dépôt n’est repris. Le statut d’acceptation d’AGPL par le projet n’a pas été décidé; il n’est donc pas nécessaire de trancher la licence pour cette réimplémentation indépendante.
- [`MaGician330/dsh-slddrw-review`](https://github.com/MaGician330/dsh-slddrw-review), **MIT** : référence de structure pour checklist/rapport de revue de dessin seulement. Ni son extracteur, ni son intégration DSH, ni sa checklist GB/T ne sont adoptés.
- [`leeesooon/Pdm-Reviewer`](https://github.com/leeesooon/Pdm-Reviewer) : piste séparée de comparaison de révisions/PDM, sans licence déclarée dans les métadonnées consultées. Hors du flux Alice actuel; aucune reprise de code.
- Les lecteurs sans SolidWorks et les agents/MCP de création/modification restent hors périmètre. Leur couverture ou leur comportement n’a pas été validé pour Alice.

L’URL configurable observée dans le fournisseur OpenAI de `smart_SW` ne prouve pas la compatibilité Ollama : son adaptateur utilise l’API Responses. Aucun fournisseur ni appel LLM n’est ajouté à Alice.

## Validation et suite

La suite de tests simulés Python passe à **62 tests**. Elle vérifie notamment le refus d’un membre COM non autorisé avant dispatch, les lacunes explicites du rapport, la disposition `pending` et l’absence de référentiel normatif configuré. Cela ne remplace pas un essai COM réel ni la validation du lanceur PowerShell.

Avant toute extension, il reste à effectuer sous Windows : exécuter `train/pilot_solidworks.ps1 -Snapshot` avec SolidWorks, contrôler le comportement de lecture seule et la restauration/fermeture des documents, puis vérifier les noms de membres autorisés sur SolidWorks 2023 SP5. L’utilisateur devra aussi confirmer les normes/exigences applicables avant qu’une règle normative soit ajoutée. Toute future reprise de code AGPL ou sans licence exige une décision distincte et un examen de licence préalable.
