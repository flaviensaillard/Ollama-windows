# Données et entraînement — Alice / SolidWorks

## Décision calcul : Colab sera probablement utile pour l'entraînement

Matériel communiqué : **SolidWorks 2023 SP5**, Intel Core i7-1360P (12 cœurs /
16 processeurs logiques), **31,7 Go de RAM**, NVIDIA RTX A500 Laptop **4 Go de
VRAM**, 324 Go libres sur C:. Ce PC est bien adapté à l'extraction locale via
SolidWorks et à l'inférence Ollama, mais **je ne recommande pas d'y tenter le
QLoRA de qwen2.5:3b** : 4 Go de VRAM est trop contraignant ; la RAM système ne
remplace pas la VRAM pour un entraînement pratique.

**Conclusion : oui, Colab présente un vrai intérêt comme machine GPU pour le
fine-tuning**, probablement avec une session T4/16 Go si elle est proposée. La
disponibilité GPU/quota varie ; on vérifiera la mémoire réelle au lancement et
on n'achètera aucun abonnement par défaut. En revanche, Colab ne convertit pas
les CAO en données et ne peut pas piloter le SolidWorks Windows local.

Tu peux créer un compte Google si tu veux être prêt, mais **ce n'est pas urgent**
et nous n'y téléverserons rien tant qu'un dataset fiable et autorisé n'existe
pas. Les fichiers SolidWorks/PDF et la première extraction restent sur ton PC.
Ne téléverse aucun fichier CAO/PDF, capture ou export métier vers Google Drive,
Colab, Hugging Face ou un autre service sans autorisation explicite.

Tes centaines de PDF, `.SLDDRW`, `.SLDPRT` et `.SLDASM` sont potentiellement
très utiles, mais **les fichiers natifs ne sont pas directement des exemples
SFT**. Il faut les lire localement via SolidWorks/API, en extraire des faits et
les relier à des réponses validées. Les plans de ton entreprise peuvent aussi
être confidentiels : garder les originaux sur ton PC est le choix prudent.
Ne téléverse aucun fichier CAO/PDF, capture ou export métier vers Google Drive,
Colab, Hugging Face ou un autre service sans autorisation explicite.

## Rectification importante sur le « dataset de 128 traces »

Le générateur précédent a produit **128 dialogues synthétiques**, mais pas
128 exemples indépendants ou validés : ce sont les permutations de 8 textes de
départ ×4 réponses finales ×4 paires de questions, avec **les mêmes résultats
d'outils et le même plan de référence** dans chaque cas. Les réponses finales
ne sont pas toutes liées à des preuves distinctes et peuvent se contredire.
Le selftest vérifiait surtout l'ordre des outils et le format, pas la vérité des
labels ni la diversité réelle.

**Ne pas entraîner un modèle sur ce fichier et ne pas l'envoyer à Colab.** Le
script `build_dataset.mjs` est conservé uniquement comme banc synthétique de
format/protocole. Sa sortie s'appelle désormais `synthetic-smoke.jsonl` pour
éviter de la confondre avec le futur corpus.

## Inventaire local reçu

Dernier inventaire par extension communiqué par l'utilisateur : **312 fichiers**
au total : 77 PDF, 76 DXF, 74 `.SLDDRW`, 62 `.SLDPRT`, 16 `.SLDASM` et
7 STEP, pour environ **0,274 Gio**. Tous sont dans un même dossier, sans
sous-dossiers ; les noms de base visibles semblent regrouper certains exports
et documents d'un même projet. Ce sont des décomptes de fichiers, **pas encore
312 cas indépendants** : les références dessin-modèle devront être confirmées
par SolidWorks. Les noms et chemins ne sont pas enregistrés ici. L'utilisateur a vérifié
manuellement un premier cas : depuis une vue d'un `.SLDDRW`, « Ouvrir la pièce »
a ouvert le `.SLDPRT` homonyme attendu ; la pièce était affichée en lecture
seule. Il indique que la même organisation vaut pour les autres paires. Cela
valide le principe du pilote, mais l'extraction automatisée devra encore vérifier
les références réellement enregistrées dans chaque dessin. La sonde exécutée sur
le cas d'essai a réussi : ouverture confirmée en lecture seule, 1 feuille,
4 entrées de chaîne de vues, 3 références de modèle vues, 0 référence autochargée
laissée ouverte. Ces 3 références comptent des vues ; elles ne signifient pas
nécessairement 3 modèles distincts. Le JSON reste local et n'a pas été partagé.

## Pourquoi les centaines de fichiers sont utiles

Il faut séparer trois choses :

1. **Recherche documentaire locale (RAG)** — retrouver les règles, plans,
   métadonnées et exemples pertinents au moment de la question. C'est le bon
   endroit pour les faits propres à tes pièces et assemblages ; ils n'ont pas
   besoin d'être « mémorisés » dans les poids du modèle.
2. **Fine-tuning supervisé (SFT/LoRA)** — apprendre au modèle un comportement
   répétable : sélectionner les outils, les appeler dans le bon ordre, vérifier
   leurs résultats, puis rédiger la synthèse. Il faut des dialogues réalistes
   avec les vrais résultats d'outils et une réponse cible correcte.
3. **Évaluation** — mesurer sur des documents tenus à l'écart de l'entraînement.
   Une autre formulation du même plan n'est pas un nouveau cas indépendant.

Les sources peuvent s'enrichir mutuellement : le `.SLDDRW` indique les vues,
annotations et cotes ; son PDF permet l'analyse visuelle ; le `.SLDPRT` lié
apporte géométrie, fonctions, propriétés et matière ; le `.SLDASM` apporte
structure, composants et relations d'assemblage. Un export texte sans lien
entre dessin et modèle perd une partie de cette vérité terrain.

## Pipeline prudent proposé

### A. Inventaire local, sans envoyer les fichiers

1. Relever CPU, RAM, GPU/VRAM et espace disque disponibles (fait : RTX A500,
   4 Go VRAM ; Colab probable pour le fine-tuning).
2. Relever la version de SolidWorks (fait : 2023 SP5) et confirmer que l'accès
   à l'API/COM est disponible sur le PC qui ouvre les documents.
3. Compter les extensions et choisir quelques dossiers représentatifs. Le
   script `train/inventory.ps1` ne lit que les métadonnées de fichiers (nom,
   extension, taille), n'affiche ni chemin ni nom et n'enregistre aucun rapport :
   ```powershell
   .\train\inventory.ps1 -Root "D:\Dossier-CAD"
   ```
   Ne partage que les nombres par extension, jamais le chemin. Au départ,
   **ne pas scanner tout le corpus pour en téléverser le contenu**.

### B. Pilote en lecture seule sur un petit échantillon

Ne pas passer directement à 10–20 dossiers : commencer par **un seul dessin
à une feuille**, celui dont le pilote de références a déjà réussi. Le script de
snapshot ne parcourt aucun dossier et n'ouvre que les références directes
réellement exposées par ses vues. Après examen des compteurs et de la couverture
API, on décidera s'il faut compléter l'extraction avant d'élargir l'échantillon.

À terme, l'extracteur local pourra réunir dans des JSON/CSV :

- feuilles, vues, échelles, annotations, cotes et propriétés/cartouche du dessin ;
- références vers le modèle, configurations, matière et propriétés de pièce ;
- fonctions/features et paramètres que l'API expose ;
- composants, quantités, configurations et relations d'assemblage exposés par
  l'API ;
- PDF/captures uniquement si nécessaire pour valider les éléments visuels.

L'extraction exacte dépend des versions des fichiers et de SolidWorks ; on la
validera sur un petit échantillon avant tout lot. Les scripts devront ouvrir en
lecture seule quand l'API le permet et écrire uniquement dans un répertoire de
sortie séparé.

Première sonde (références et structure des vues seulement, **pas un dataset**) :

```powershell
# Garder SolidWorks 2023 lancé et visible ; fermer le dessin ciblé sans enregistrer.
.\train\pilot_solidworks.ps1
# Le script demandera localement le chemin d'un seul .slddrw.
# L'extension peut être omise si Windows la masque.
```

PowerShell ne fait ici que lancer `train/pilot_solidworks.py` avec l'interpréteur
pywin32 déjà fourni par Alice/Millwright (ou un Python local qui a pywin32).
La sonde utilise le même wrapper COM/STA que le sidecar, s'attache par
`GetActiveObject` à SolidWorks déjà lancé (n'en démarre pas une instance cachée),
refuse un dessin déjà ouvert, demande Silent + ReadOnly, vérifie le mode lecture
seule et ne sauvegarde jamais. SolidWorks peut charger automatiquement une
pièce référencée pour afficher le plan ; la sonde ne l'ouvre pas elle-même et
referme seulement les documents référencés nouvellement chargés qu'elle confirme
en lecture seule (sinon elle les laisse ouverts et le signale). Elle ferme aussi
le dessin qu'elle a elle-même ouvert. Elle écrit un JSON **local** sous
`%LOCALAPPDATA%\AliceSolidWorksPilot`
avec des identifiants de chemin hachés, indices de vues, échelles, extensions et
présence des références — sans chemin, nom, dimension ni texte de plan. Ne pas
téléverser ce JSON. Le premier essai porte sur un dessin à une feuille ; la
sonde ne prétend pas encore couvrir toutes les feuilles.

#### Snapshot local du dessin et de ses références directes

Après `PILOT_OK`, la commande suivante lance une extraction brute d'**un seul**
`.SLDDRW` (toujours un dessin à exactement une feuille). Alice et l'application
SolidWorks doivent rester ouvertes, mais **aucun document SolidWorks ne doit
rester ouvert** (plans, pièces ou assemblages) :

```powershell
Set-Location "$env:USERPROFILE\Ollama-windows"
git pull
.\train\pilot_solidworks.ps1 -Snapshot
```

Quand le script affiche son invite `Chemin complet...`, colle le chemin complet
du `.slddrw` **à cette invite**, puis appuie sur Entrée. Ne tape pas le chemin
comme une commande après `PS>` ; l'espace dans le chemin sera alors accepté.

Le snapshot suit uniquement les références vues par SolidWorks ; il ne cherche
pas un fichier homonyme et ne scanne pas le dossier plat. Il tente d'extraire
les vues/échelles, cotes et fragments de texte, notes/annotations et propriétés
générales du dessin. `GetDisplayDimensions` est la source primaire des cotes ;
le parcours des annotations ne sert de repli pour ces cotes que si cette source
échoue ou reste incomplète, afin d'éviter une seconde lecture COM redondante.
Les annotations et les notes restent parcourues. Le schéma v4 lit en lecture
seule le nominal par la propriété `IDimension.SystemValue`, et ne tente
`GetSystemValue2(configuration)` qu’en repli si cette propriété est indisponible ;
la source retenue est enregistrée. Ce changement répond au snapshot v3 réel, où
`GetSystemValue2("")` a renvoyé `0.0` avec un état API pourtant valide ; une valeur
retournée par l’API n’est donc pas, à elle seule, une preuve de nominal exploitable.
Le schéma v4 relève aussi le type
(`IDimension.GetToleranceType`) et les extrema absolus (`IDimension.Tolerance` →
`ITolerance.GetMinValue` / `GetMaxValue`). En liaison pywin32 tardive, ces deux
membres sont des propriétés sans argument, pas des méthodes forcées. Ils
représentent les extrêmes complets de la cote, **pas** les écarts inférieur et
supérieur par rapport au nominal. Les nombres restent dans les unités système
SolidWorks (mètres pour les longueurs, radians pour les angles) ; aucun code
d’énumération n’est traduit, aucune norme n’est appliquée et aucune valeur
absente n’est remplacée par zéro. Les états et sources d’API sont conservés.
Le premier essai réel v2 avait retourné `AttributeError` pour
`GetLowerTolValue` / `GetUpperTolValue`. Le nouvel essai v3 a fait disparaître
ces erreurs de tolérance, mais ses nominaux tous nuls empêchent d’exploiter ou de
comparer les extrema. La seule erreur v3 restante est un `GetText` qui peut
laisser le texte de cote incomplet ; un statut partiel n’est pas un verdict sur
le dessin. La source nominale v4 doit encore être validée en COM sur Windows.

Pour les informations associées à une feuille, il rapproche
[`ISheet.CustomPropertyView`](https://help.solidworks.com/2026/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISheet~CustomPropertyView.html)
des vues réellement exposées par
[`ISheet.GetViews`](https://help.solidworks.com/2026/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISheet~GetViews.html),
puis suit la vue vers le modèle et sa configuration ; le nom de feuille n'est
pas passé comme nom de configuration. Une vue, configuration ou référence
absente/ambiguë n'est pas devinée. Pour « Par défaut », il suit la première vue
de dessin de la chaîne `GetFirstView`/`GetNextView` (après la vue de feuille).
L'[aide des propriétés de feuille](https://help.solidworks.com/2025/english/solidworks/sldworks/HIDD_DRAWING1.htm)
définit ce choix par le modèle de la première vue insérée ; la [doc de
`GetFirstView`](https://help.solidworks.com/2026/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDrawingDoc~GetFirstView.html)
précise que le premier élément est la feuille et que le suivant est la première
vue de dessin. Si cette première vue ne fournit pas un modèle ou une
configuration lisible, le snapshot reste partiel ; il ne bascule pas sur une
autre vue. Il relève aussi la matière exposée par l'API, les fonctions/features
et les équations des modèles directs. Il vérifie chaque
ouverture de modèle en lecture seule ; aucune source n'est enregistrée.
Le script ferme le dessin qu'il a ouvert, puis vérifie à nouveau les documents
SolidWorks présents par leur chemin complet. Il ne ferme qu'une référence nouvelle
encore ouverte et confirmée en lecture seule ; si SolidWorks l'a déjà fermée avec
le dessin, il ne réutilise pas son ancien objet COM. Il vérifie ensuite que la
référence n'est plus ouverte avant de compter sa fermeture. Si son état est incertain
ou si elle reste ouverte, le script l'indique ; ne l'enregistre pas et ne force pas
sa fermeture. Garder tous les documents SolidWorks fermés avant l'essai évite aussi
qu'un autre plan ouvert utilise cette même pièce.

Le JSON riche est écrit uniquement sous
`%LOCALAPPDATA%\AliceSolidWorksPilot\snapshots`. Il contient des noms,
textes métier, cotes, fonctions et propriétés : **ne pas l'envoyer ici, dans
Drive, dans Colab ni dans le dépôt**. La console n'affiche que des compteurs et
une ligne de diagnostic agrégée sans données du plan.
Tu peux me communiquer uniquement la ligne `SNAPSHOT_WRITTEN` ou
`SNAPSHOT_PARTIAL`, les compteurs et, si elle apparaît, la ligne `Partial
categories (safe diagnostics)`. Cette ligne contient uniquement des catégories,
états, comptes agrégés, interfaces COM autorisées, méthodes API, types d'erreur
et codes HRESULT numériques ; elle exclut les noms de propriétés, les noms de
feuille/vue, les chemins et les valeurs métier. Un élément
`com_binding_fallbacks=...` indique qu'un appel ayant levé `AttributeError`
sur le proxy COM a réussi après repli vers l'interface ou le dispatch SolidWorks
correspondant ; ce repli réussi n'est pas, à lui seul, une erreur. Si la source
de propriété de feuille reste introuvable, `drawing_sheet_view_lookup` n'affiche
que les nombres de vues renvoyées, de noms lisibles et de correspondances —
jamais les noms eux-mêmes. Ne partage jamais le JSON.

Ce snapshot n'est ni un audit visuel ni un dataset. Il ne tranche pas la présence
d'axes, le sens des hachures, les symboles Ø/longueur, les profondeurs de
filetage ou l'absence de défaut. Ces verdicts restent liés à une capture de la
vue réelle ; il faut aussi lire visuellement la représentation des tolérances
particulières, la note générale de tolérance et la portée des symboles de
rugosité. Une matière absente ou vide dans l'API n'est **jamais** interprétée
comme un cartouche blanc ; traitement/finition vide reste normal. Les captures
et la validation humaine viendront après contrôle de cette extraction.

Si SolidWorks ne confirme pas le mode lecture seule, si le nombre de feuilles
n'est pas confirmé à un, ou si l'ouverture échoue, le script s'arrête sans
inspecter les données et ne doit pas être contourné ; on corrigera avant
d'élargir le pilote.

### C. Étiquettes fiables et banc tenu à l'écart

Pour chaque cas pilote, comparer les faits extraits à la vue du plan et faire
valider les conclusions qui exigent un jugement d'ingénieur (par exemple : une
cote réellement manquante, une incohérence, une hachure normale ou un axe absent
sur une vue précise). Garder une partie des documents **entièrement hors du
fine-tuning** pour une évaluation réaliste, séparée par fichier/projet et non
par reformulation.

Un bon exemple d'entraînement doit contenir la demande, les appels d'outils
réels, leurs retours exacts, puis une réponse cible justifiée par ces retours.
Les images et observations de vue doivent correspondre au même document et à la
même vue. Aucune réponse ne doit affirmer une matière, une cote ou un défaut
que les preuves n'établissent pas.

### D. Choix de la machine, puis entraînement éventuel

- Au vu du matériel communiqué (RTX A500, 4 Go), **la piste locale n'est pas
  recommandée pour ce fine-tuning 3B** ; on pourra la reconsidérer seulement si
  une autre machine/GPU est disponible.
- Colab est la piste GPU la plus simple envisagée, **uniquement avec un corpus
  d'entraînement expurgé et autorisé**. Il faut accepter que ce corpus soit
  transféré dans une session cloud. La disponibilité GPU/quotas dépend du compte
  et du moment ; je ne promets ni T4 gratuit ni durée fixe. Vérifier qu'une
  session propose réellement assez de VRAM avant d'envoyer le moindre fichier.
- Avant entraînement : fixer un split train/validation/test par document,
  dédupliquer et vérifier les labels. Après : exporter/importer le modèle dans
  Ollama, puis l'évaluer sur le même banc et surtout sur des cas réels inédits.

Le but n'est pas d'obtenir un gros nombre de lignes artificiellement ; c'est
d'obtenir des exemples **différents, traçables, vrais et autorisés**. On pourra
commencer par le retrieval et un pilote d'évaluation locale avant de décider si
un LoRA apporte réellement un gain.

## Banc synthétique de format (pas d'entraînement)

```powershell
node train\build_dataset.mjs --selftest # vérifie la séquence/formattage
node train\build_dataset.mjs            # écrit synthetic-smoke.jsonl (test seulement)
```

La référence d'évaluation actuellement mesurée reste `qwen2.5:3b = 6/18` sur
le banc textuel de `eval/`. Ce score mesure l'orchestration/synthèse d'un cas
ciblé ; il ne démontre pas encore la performance sur l'ensemble de tes plans.
