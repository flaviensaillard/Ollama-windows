# Note — Alimentation du champ « Matériau » du cartouche (M-260061-4 pièce 33)

> Consigné le17/12/2026 d'après les captures de l'utilisateur (voir `screenshots/`).
> Source : l'utilisateur — la valeur du cartouche est **alimentée directement par la pièce 3D (.sldprt)**.

## Capture1 — `screenshots/proprietes-configuration-Materiau.png`

Fenêtre **Propriétés** du document, onglet **« Propriétés de la configuration »**, config **De base** :

| # | Nom de la propriété | Type | Valeur / Expression de texte | Valeur évaluée |
|---|---|---|---|---|
| 1 | **`Matériau`** | Texte | `"SW-Matériau@De base@Pièce Alp conception.SLDPR…"` | `Matériau <non spécifié>` (tel qu'affiché) |

**Faits clés pour le code :**
- Le nom de la propriété à cibler = **`Matériau`** (avec accent) — déjà couvert par le
  filtre `mat.r` + le balayage `GetNames` du v27.
- La valeur est une **propriété spéciale SW** (`SW-Matériau@<config>@<fichier>`) liée à
  la matière rentrée dans la pièce.
- ⚠️ L'expression référence un nom de fichier **« Pièce Alp conception.SLDPR… »** alors
  que le document s'appelle `M-260061-4 pièce 33.SLDPRT` → possible non-résolution
  (la « Valeur évaluée » affiche `Matériau <non spécifié>` dans la capture) — à
  confronter au libellé réellement visible dans le cartouche du plan.
- ⚠️ **Piège API pour v27+** : `CustomPropertyManager.Get3` renvoie valeur brute **et**
  résolue — il faut retenir la valeur **sans `@` ni guillemets** (l'expression brute
  commence par `"` et contient `@`), sinon `infos.matiere_modele` vaudrait
  `"SW-Matériau@De base@…"` au lieu de `POM C`.

## Capture2 — `screenshots/materiau-dialogue-POMC.png`

Dialogue **Matériau** de la pièce (bibliothèque matériau SolidWorks) :
- Matière **appliquée** : **`POM C`** (Nom : POM C, Catégorie : **Plastiques**,
  bibliothèque SW par défaut, type de modèle linéaire élastique isotrope).
- Confirme : la pièce porte bien POM C → le cartouche (alimenté par la propriété
  spéciale) doit afficher **POM C** ; toute déclaration « matière vide » du rapport
  d'audit est une **erreur de lecture**, pas un défaut du plan.

## Conséquences attendues (prochain run audit-v27+)

1. `GetNames` doit contenir `Matériau` → balayage v27 → `infos.matiere_modele` = valeur
   évaluée (à choisir hors expression `@`).
2. Si `modele_ref.matiere` affiche encore « non lue », le diagnostic contiendra
   l'échantillon de noms réels → on cible la bonne entrée.
3. Le rapport doit écrire « Matière : POM C » — jamais « matière non renseignée ».
