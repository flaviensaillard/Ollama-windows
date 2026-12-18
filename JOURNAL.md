# JOURNAL DE L'AGENT — index des modifications au dépôt

> **Fichier de travail de l'agent (Arena).** Liste CHAQUE modification que
> l'agent apporte, au moment où il la fait → on y retrouve tout vite.
> Ordre : **du plus récent au plus ancien**. Le détail long (gates, builds,
> leçons, recettes) reste dans `SUIVI.md` ; ici = index : date → fichier → quoi → commit.
> Ce fichier vit sur GitHub (commit à chaque session) : il survit aux wipes
> de conteneur.

## 📜 Permissions permanentes (accord de l'utilisateur)

- **2026-12-15** — L'utilisateur autorise l'agent à **ouvrir toutes les PR
  qu'il souhaite** et à faire **tous les commits** qu'il juge nécessaires
  (dépôt `flaviensaillard/Ollama-windows`, branche `arena/a0dd8251-ollama-windows`
  + `millwright-dev`). **Pas d'accase à demander au préalable** pour un
  commit ou une PR — faire, puis rendre compte dans ce journal.
- **2026-12-15** — L'utilisateur débute avec PowerShell : à chaque procédure,
  fournir toutes les commandes dans l'ordre, y compris le `Set-Location` vers le
  dépôt ; séparer très clairement commandes PowerShell et texte à saisir après
  une invite `Read-Host` ; avancer simplement, une étape à la fois.

## Journal

### 2026-12-15 — Sémantique API du choix « Par défaut » pour la feuille

- La capture de l'utilisateur confirme le champ « Utiliser les valeurs de
  propriété personnalisée pour le modèle montré dans : », réglé sur
  « Par défaut » ; aucune modification du dessin n'est demandée.
- La documentation SOLIDWORKS indique que `ISheet.CustomPropertyView` est le
  nom de la vue source, et que « Par défaut » utilise les propriétés du modèle
  de la première vue insérée. `IDrawingDoc.GetFirstView` renvoie d'abord la
  vue de feuille ; son `GetNextView` est la première vue de dessin.
- Le snapshot traite désormais `Default` et `Par défaut` comme ce choix spécial
  et suit uniquement la première vue de dessin de la chaîne (pas `views[0]` de
  `ISheet.GetViews`, ni une vue choisie arbitrairement). Si cette vue n'a pas
  de référence modèle/configuration lisible, ou si le sentinel est aussi un nom
  de vue réel, la source reste partielle.
- Tests simulés : **35 OK** ; `py_compile` et `git diff --check` OK. Ce n'est
  pas un essai COM réel ; il reste à valider sur Windows avec le snapshot
  minimal et à ne partager que le statut/compteurs/diagnostic sûr, jamais le JSON.

### 2026-12-15 — Windows : dimensions rétablies, seul le source feuille reste ouvert

- Essai Windows après `2993e2b` : toujours `SNAPSHOT_PARTIAL`, mais les
  erreurs COM et la catégorie `dimension_status` ont disparu. La lecture reste
  seule ; les compteurs restent stables et le nouveau diagnostic ne signale plus
  que `drawing_sheet_property_source_status`.
- `drawing_sheet_view_lookup=views:13,names_read:13,matches:0` confirme que la
  collection de vues et leurs noms sont lisibles, mais qu'aucun nom retourné ne
  correspond à `ISheet.CustomPropertyView`. Il n'existe pas de rapprochement
  automatique suffisamment sûr ; aucun fallback vers une vue arbitraire.
- Correction utilisateur : la capture montre bien le champ français « Utiliser
  les valeurs de propriété personnalisée pour le modèle montré dans : » et
  l'option « Par défaut ». L'affirmation précédente selon laquelle le champ
  n'existait pas était erronée ; la question UI est résolue et rien n'est à
  modifier dans le dessin. Ne demander ni nom métier ni JSON.

### 2026-12-15 — Lookup feuille sans correspondance ; éviter le re-parcours COM redondant

- Essai Windows après `2726b7a` : le statut reste `SNAPSHOT_PARTIAL`, avec
  les compteurs de lecture seule et de fermeture inchangés. Le diagnostic sûr
  donne `drawing_sheet_view_lookup=views:13,names_read:13,matches:0` : les
  13 entrées de `ISheet.GetViews` exposent un nom, mais aucune ne correspond
  aux alias de nom comparés avec `CustomPropertyView`. La source feuille reste
  non résolue ; ne pas choisir arbitrairement `views[0]` ni demander le JSON.
- Les 72 erreurs étaient concentrées sur 18 annotations `annotation_type_1` ;
  chaque `GetDimension2`/`GetDimension` comptait l'échec direct et le re-essai
  après flag du membre, d'où 36 occurrences par méthode. `8b99165` ne compte
  plus que l'échec final et n'effectue ce re-parcours de dimensions d'annotation
  que si `GetDisplayDimensions` a échoué ou laissé un problème non résolu.
  Notes et métadonnées d'annotations restent extraites ; le fallback demeure
  disponible quand la liste primaire est vide/incomplète.
- Validation locale à cette étape : **31 tests simulés OK**, `py_compile` et
  `git diff --check` OK. La vérification UI suggérée à l'origine a ensuite été
  satisfaite par la capture ci-dessus ; l'équivalence du choix « Par défaut »
  est traitée dans l'entrée de journal plus récente. Ne communiquer que le
  statut, les compteurs et la ligne agrégée sûre.

### 2026-12-15 — Nouvelle sonde COM : annotation spécifique et diagnostic du lookup feuille

- L'essai Windows après `12cfa2d` est encore `SNAPSHOT_PARTIAL`, avec les
  compteurs d'extraction et de nettoyage inchangés. Le résumé sûr situe les
  erreurs dans `annotation_type_1` : 18 `GetDimension2` + 18 `GetDimension`
  en `AttributeError/no_hresult` et 36 erreurs `CastTo:IDisplayDimension`
  en `TypeError/no_hresult`. Le fallback `CastTo` précédent ne convient donc
  pas à ces objets spécifiques d'annotation ; cela ne prouve pas une erreur
  HRESULT de SolidWorks.
- `a72237b` adapte le repli au type de proxy : late binding → flag explicite
  du membre puis nouvel essai ; binding précoce → `CastTo`, puis repli sur un
  `IDispatch` dynamique si `CastTo` échoue. Le script flagge aussi explicitement
  les méthodes sans argument `IAnnotation.GetSpecificAnnotation` et
  `ISheet.GetViews`, sans dépendre d'une table de méthodes générée.
- Le source feuille demeure `custom_property_view_unmatched`. Le prochain
  diagnostic sûr ajoute uniquement `views`, `names_read` et `matches`, jamais
  les noms de vues ni la valeur `CustomPropertyView`. Aucun premier élément de
  tableau n'est choisi par défaut : la correspondance reste non devinée tant
  que la vue source n'est pas établie.
- Validation locale : **30 tests simulés OK**, `py_compile` et
  `git diff --check` OK. Le COM Windows reste à retester ; aucun JSON n'a été
  demandé ni communiqué.

### 2026-12-15 — Repli COM typé et rapprochement des propriétés de feuille

- L'essai Windows sur `174a85e` est resté `SNAPSHOT_PARTIAL` : les 36 erreurs
  agrégées étaient 18 `GetDimension2` + 18 `GetDimension`, toutes
  `AttributeError/no_hresult`, et la source `ISheet.CustomPropertyView` était
  `custom_property_view_unmatched`. Le proxy COM n'exposait donc pas les membres
  de dimension comme prévu ; aucune preuve n'indiquait un HRESULT SOLIDWORKS.
- `be08b2c` ajoute un repli ciblé : après un `AttributeError`, les appels aux
  membres `IDisplayDimension` sont réessayés sur `win32com.client.CastTo` et le
  proxy typé réutilisé pour les lectures suivantes. Les échecs réels restent
  comptés ; les réussites sont résumées sans détails métier dans
  `com_binding_fallbacks`.
- Le rapprochement feuille consulte maintenant `ISheet.GetViews`, compare
  `CustomPropertyView` à tous les alias de nom de chaque vue, puis résout le
  modèle/la configuration à partir de la vue correspondante. Si les noms d'API
  diffèrent, un appariement modèle+configuration n'est accepté que s'il est
  unique. Vue, modèle ou configuration absent, non apparié ou ambigu reste
  explicitement non résolu ; aucun scope n'est deviné.
- `train/README.md` décrit le nouveau diagnostic et rappelle qu'on ne partage
  que statut, compteurs et ligne sûre — jamais le JSON. **27 tests simulés OK**,
  `py_compile` et `git diff --check` OK. Aucun SolidWorks/COM Windows n'est
  disponible ici : ces tests vérifient les branches logiques, pas le binding
  réel de `CastTo` sur le poste. Ne pas déclarer la résolution confirmée avant
  un essai Windows ; demander uniquement le statut, les compteurs et, si
  présent, le diagnostic agrégé.

### 2026-12-15 — Diagnostic et corrections vérifiables des appels COM du snapshot

- Contrats vérifiés dans le miroir public de SOLIDWORKS API Help : [`GetText`](https://github.com/skarpsill/SWAPI/blob/main/markdown/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayDimension~GetText.md), [`GetDimension2`](https://github.com/skarpsill/SWAPI/blob/main/markdown/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IDisplayDimension~GetDimension2.md), [`CustomPropertyManager`](https://github.com/skarpsill/SWAPI/blob/main/markdown/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IModelDocExtension~CustomPropertyManager.md), [`Get3`](https://github.com/skarpsill/SWAPI/blob/main/markdown/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ICustomPropertyManager~Get3.md) et [`ISheet.CustomPropertyView`](https://github.com/skarpsill/SWAPI/blob/main/markdown/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ISheet~CustomPropertyView.md).
- `IDisplayDimension.GetText` exige un argument `WhichText`; la valeur `swDimensionTextAll` (`0`) n'est pas valide. Le snapshot l'appelait sans argument. Il lit maintenant les fragments `prefix`, `suffix`, `callout_above` et `callout_below`, expose chaque état, et précise qu'il ne reconstruit pas la chaîne affichée complète ni les appels de trou.
- `GetDimension2(0)` est un appel valide (l'index ne sert qu'aux cotes de chanfrein) ; `GetDimension` est le repli obsolète. Le code remplaçait les erreurs réelles par un `RuntimeError` synthétique : il conserve maintenant séparément les erreurs de chaque méthode, leur HRESULT numérique et leur nombre, sans texte COM privé, et marque la couverture cote partielle si un objet reste inaccessible.
- `ICustomPropertyManager` attend un nom de configuration, pas un nom de feuille. Le snapshot n'appelle plus `CustomPropertyManager(sheet_name)` ; il résout `ISheet.CustomPropertyView` vers une vue et le scope du modèle/configuration correspondant. Si le lien est absent ou ambigu, il reste non résolu et le snapshot reste partiel au lieu de deviner.
- Le `Get3` Python en dispatch dynamique était déjà identifié comme sensible aux paramètres ByRef. Le snapshot passe désormais deux `VARIANT(VT_BYREF | VT_BSTR)` et conserve les valeurs brutes/résolues ; un échec ne devient pas une propriété vide.
- `train/README.md` explique le nouveau chemin de portée feuille et confirme que seule la ligne agrégée (comptes, méthodes, types et HRESULT) peut être partagée. 22 tests simulés passent, ainsi que `py_compile` et `git diff --check`. Le sandbox n'a pas SolidWorks/COM Windows : aucune résolution réelle n'est revendiquée avant un essai local unique ; le JSON reste privé et n'a pas été demandé.

### 2026-12-15 — Hypothèse sur les annotations inconnues non confirmée

- L'essai Windows après `89f7059` a rendu exactement les mêmes catégories et comptes
  d'erreurs : le changement sur le type d'annotation `-1` n'a pas résolu les erreurs
  `GetDimension2/GetDimension` ni `GetText` des vues.
- L'hypothèse n'étant pas confirmée, retour du fallback précédent afin de ne pas
  risquer de perdre des cotes/note potentiellement présentes dans les annotations
  de type inconnu. Ne pas faire répéter le même essai ni présenter ce correctif comme
  une résolution.
- Le résultat de l'utilisateur reste une extraction locale utile mais partielle :
  lecture seule confirmée, 1 référence fermée, 0 laissée ouverte ; aucune JSON ni
  valeur métier demandée ou communiquée.

### 2026-12-15 — Diagnostic détaillé confirmé sans données sensibles

- Essai Windows après `f8b3156` : statut toujours `SNAPSHOT_PARTIAL`, mais la
  fermeture est correcte (`1` référence fermée en lecture seule, `0` laissée ouverte).
  La catégorie de dimension générique a disparu après traitement du `None` normal
  de la vue de format de feuille.
- Diagnostic restant : scope propriété `sheet` indisponible ; erreurs API groupées
  sans détail privé : `features/GetText/com_error:1`, `properties/Get3/com_error:1`,
  `view/GetDimension2/GetDimension/RuntimeError:3`, `view/GetText/com_error:3`.
  Aucun JSON demandé ou communiqué.
- Ne pas demander de nouvel essai immédiatement. Analyser/corriger ces limites API
  et le scope feuille dans le code avant de solliciter l'utilisateur.

### 2026-12-15 — Première lecture des erreurs API, affiner le diagnostic de portée

- Nouvel essai Windows : nettoyage toujours confirmé (`closed_read_only: 1`,
  `left_open: 0`). Le rapport signale une vue avec `GetDisplayDimensions=None`,
  un PropertyManager de dessin indisponible et huit erreurs : 1 `Get3`, 3 lectures
  de dimension et 4 `GetText`.
- Le premier `GetFirstView` est la vue de format de feuille ; un résultat `None` sans
  cotes sur cette vue peut être un résultat vide normal. Le statut d'extraction le
  traite désormais ainsi tout en gardant le résultat API brut dans le rapport.
- La ligne de diagnostic distingue maintenant les vues de format/dessin, les scopes
  génériques document/feuille et les sections API, sans nom de feuille, propriété,
  texte métier ni chemin. L'essai Windows suivant a confirmé ces distinctions ;
  15 tests simulés réussissent.

### 2026-12-15 — Diagnostics API enrichis sans exposer les données du plan

- Dernier essai Windows : nettoyage confirmé (`new_references_closed_read_only: 1`,
  `new_references_left_open: 0`), mais statut toujours `SNAPSHOT_PARTIAL` ; catégories
  reçues : `dimension_status`, `drawing_property_status`, `api_errors=8`.
- L'ancien diagnostic ne précisait pas quels appels API étaient concernés. La console
  affichera maintenant des histogrammes de statuts et le regroupement des méthodes
  API/types d'erreur, sans scopes, noms de propriétés, chemins, valeurs métier ni JSON.
- Syntaxe validée et 14 tests simulés réussis, dont un test confirmant que les
  diagnostics n'exposent ni scope ni contenu d'erreur. Le README avertit de ne
  communiquer que cette ligne et les compteurs ; prochain pas : un `git pull` et
  un seul nouvel essai Windows.

### 2026-12-15 — Nettoyage confirmé, diagnostic du statut partiel à préciser

- Le nouvel essai Windows a confirmé `new_references_closed_read_only: 1` et
  `new_references_left_open: 0` ; lecture seule et compteurs d'extraction inchangés.
  Le statut reste `SNAPSHOT_PARTIAL`, donc le problème de fermeture de la référence
  est résolu mais la cause partielle n'est pas identifiable dans l'ancien résumé.
- Ajout d'une ligne `Partial categories (safe diagnostics)` à la console : catégories
  générales et nombres d'erreurs/troncatures seulement, sans noms ni valeurs métier.
  Le JSON reste privé et ne doit pas être demandé ou partagé.
- Syntaxe vérifiée, `git diff --check` propre et 14 tests simulés réussis. Prochaine
  étape : l'utilisateur fera `git pull` puis un seul essai ; nous lirons uniquement
  les catégories de diagnostic et les compteurs.

### 2026-12-15 — Deuxième snapshot partiel : vérification de fermeture à fiabiliser

- L'utilisateur a lancé le snapshot depuis la racine du dépôt avec les commandes
  complètes ; le dessin et le modèle ont de nouveau été inspectés en lecture seule,
  avec les mêmes compteurs, mais le rapport reste `SNAPSHOT_PARTIAL` et indique
  encore `new_references_left_open: 1`.
- Le nettoyage utilisait après fermeture du dessin l'ancien objet COM de la vue,
  potentiellement déjà invalide. `train/snapshot_solidworks.py` réénumère désormais
  les documents ouverts par chemin complet, ne ferme qu'une référence nouvelle
  encore ouverte et confirmée en lecture seule, puis vérifie sa fermeture. Un
  chemin de document illisible est traité comme un état incertain, pas comme une
  fermeture réussie. Le message ne suppose plus qu'un autre plan était ouvert.
- Ajout de tests simulés sur référence déjà déchargée, fermeture confirmée, échec
  de fermeture, chemin illisible et préservation d'une référence préexistante ;
  syntaxe validée, `git diff --check` propre, 13 tests réussis. Aucun SolidWorks/COM
  Windows n'est disponible dans l'environnement : la correction reste à valider par
  un prochain essai local.
- README mis à jour ; ni JSON ni détail métier demandé ou partagé.

### 2026-12-15 — Commandes PowerShell lancées depuis le mauvais dossier

- L'utilisateur a tenté `git pull` et le lanceur depuis son dossier personnel,
  pas depuis le dépôt : PowerShell n'a trouvé ni `.git` ni le script. Le chemin
  avec espaces a ensuite été tapé comme une commande, pas à l'invite du script.
  Le snapshot ne s'est pas lancé et aucun document SolidWorks n'a été ouvert.
- `train/README.md` donne maintenant toute la séquence (`Set-Location`, `git pull`,
  lancement), et précise d'entrer le chemin complet seulement après l'invite.
  Une préférence permanente demande de fournir toutes les lignes PowerShell dans
  l'ordre et d'identifier clairement quand il faut coller une réponse à une invite.

### 2026-12-15 — Premier snapshot Windows : extraction peuplée, nettoyage partiel

- Résultat utilisateur `SNAPSHOT_PARTIAL`, dessin confirmé lecture seule : 1 feuille,
  4 vues, 32 cotes, 2 notes, 94 annotations ; 1 référence de modèle unique,
  inspectée en lecture seule ; 43 features, 0 équation remontée, 19 propriétés.
- Une référence est restée ouverte (`new_references_left_open: 1`). L'utilisateur
  précise qu'une autre mise en plan était restée ouverte pendant cet essai ; elle a
  pu garder la pièce référencée en usage. Ne pas forcer la fermeture ni interpréter
  ceci comme un défaut de lecture seule ; fermer les documents SolidWorks non ciblés
  avant un éventuel nouvel essai. Le dernier rapport reste `SNAPSHOT_PARTIAL`.
- Clarifications ajoutées au lanceur/README : fermer tous les documents SolidWorks
  non ciblés en gardant l'application ouverte ; saisir un chemin complet depuis la
  racine du dépôt ; message de console expliquant qu'un autre plan peut retenir la
  référence. Le script continue de laisser le document ouvert plutôt que forcer.
- Les indicateurs locaux d'intégrité fichier n'ont pas été communiqués ; aucun JSON
  ni détail métier n'a été demandé ou partagé.
- Les compteurs prouvent une extraction structurée non vide, pas l'exactitude
  des labels ni l'exhaustivité ; captures visuelles et validation restent requises.

### 2026-12-15 — Snapshot local v1 des cotes, annotations, propriétés et features

- Ajout de `train/snapshot_solidworks.py`, de son test unitaire, et du mode
  `-Snapshot` au lanceur `train/pilot_solidworks.ps1`. `.gitignore` exclut aussi
  les caches Python. V1 n'accepte qu'un dessin à une feuille ; suit
  uniquement ses références directes, sans scan de dossier ni recherche de
  pièce homonyme. Chaque dessin/modèle inspecté doit être confirmé en lecture
  seule ; aucune sauvegarde n'est appelée. Les nouveaux documents ne sont
  fermés que si la lecture seule est confirmée ; documents préexistants préservés.
- Le JSON local contient les références de vues, échelles, valeurs/textes de
  cotes, notes/annotations, propriétés document/feuille/configuration, données
  matière exposées par l'API, feature tree et équations. Il contient des données
  métier — emplacement `%LOCALAPPDATA%\AliceSolidWorksPilot\snapshots`,
  à ne pas partager/téléverser. Hachages de fichier avant/après pour vérifier
  l'absence de changement ; aucun chemin source brut sérialisé.
- Aucune interprétation visuelle ni label automatique : axes, Ø/longueurs,
  filetages/profondeurs, hachures et matière du cartouche restent à valider sur
  captures de vues réelles. API matière manquante/vide ≠ cartouche blanc ;
  traitement/finition vides ne sont pas signalés.
- Tests déjà passés ici : compilation en mémoire et 8 tests unitaires purs ;
  `git diff --cached --check` passe. Le COM SolidWorks et le parseur PowerShell
  5.1 ne sont pas disponibles ici ; exécution Windows requise avant de déclarer
  l'extraction fonctionnelle.

### 2026-12-15 — Première sonde pywin32 réussie sur SolidWorks 2023 SP5

- Résultat utilisateur `PILOT_OK` : `Opened read-only: True`; 1 feuille;
  4 entrées de chaîne de vues; 3 références de modèle sur les vues; 0 référence
  autochargée fermée / 0 laissée ouverte. Aucune erreur. Le JSON local n'a pas
  été partagé.
- `model references=3` compte les vues qui renvoient un modèle ; ce n'est pas
  le nombre de modèles uniques. Cas visiblement sain et reprise/restauration
  sans document parasite.
- Étape de compatibilité pywin32/STA validée sur le poste utilisateur. Suite :
  extraction locale des cotes, annotations et propriétés (le futur snapshot
  contiendra des données métier — le garder local et ne pas l'envoyer à Colab).

### 2026-12-15 — Sonde bloquée avant COM : runtime pywin32 non détecté

- Cinquième essai utilisateur : PowerShell ne trouve aucun interpréteur Python
  avec pywin32 ; le script n'a pas démarré le pilote Python, ne s'est pas
  connecté à SolidWorks et n'a ouvert/modifié aucun document.
- Le lanceur élargit maintenant la détection aux dossiers d'installation
  Electron usuels, aux entrées de désinstallation (InstallLocation/DisplayIcon),
  aux processus Alice/Millwright et à `vendor/python` local, puis vérifie l'import
  pywin32 avant d'exécuter la sonde. Aucun chemin utilisateur n'est journalisé.
- Si aucun runtime n'est présent, prochaine piste : confirmer si l'app Alice
  installée existe ; sinon préparer localement le runtime sidecar officiel
  (pywin32) plutôt que réessayer le COM PowerShell.

### 2026-12-15 — Abandon du COM PowerShell ; pilote basé sur le sidecar pywin32

- Quatrième essai : `GetDocuments` échoue encore dans PowerShell avec
  `TYPE_E_ELEMENTNOTFOUND` même via `InvokeMember`; toujours avant ouverture du
  dessin, donc aucun document n'a été lu ou modifié.
- On arrête les variantes COM directes en PowerShell. Le pilote utilise désormais
  `train/pilot_solidworks.py` avec le wrapper pywin32/STA déjà présent dans
  `Millwright/sidecar` ; `pilot_solidworks.ps1` ne fait que trouver/lancer un
  Python avec pywin32 (bundled Alice prioritaire). Connexion `GetActiveObject`
  uniquement, ouverture `Silent + ReadOnly`, aucun save; le rapport reste local.
- Vérifications ici : `py_compile` + `git diff --check` OK. Non testable ici avec
  SolidWorks Windows ; on demande maintenant un dernier essai avec le mécanisme
  COM réellement utilisé par Alice, pas de nouveau contournement à la main.

### 2026-12-15 — Correctif sonde : TYPE_E_ELEMENTNOTFOUND sur l'adaptateur COM

- Troisième essai utilisateur : le contrôle `GetDocuments` a échoué avec
  `0x8002802B TYPE_E_ELEMENTNOTFOUND`, avant l'ouverture du dessin. Aucun
  document n'a été ouvert ou modifié.
- Les appels COM du pilote passent maintenant par `System.Type.InvokeMember`
  avec `BindingFlags.InvokeMethod/GetProperty` (IDispatch explicite), au lieu
  de l'adaptateur COM direct PowerShell, qui interrogeait une entrée de typelib
  absente/incompatible. L'ouverture des documents est toujours interrompue si
  l'énumération sûre ou la confirmation ReadOnly échoue.
- Non testable sur le bac Linux ; nouvel essai Windows nécessaire. Si l'erreur
  persiste, récupérer le message détaillé indiquant quelle méthode IDispatch
  bloque et arrêter là plutôt que contourner les garde-fous.

### 2026-12-15 — Correctif sonde : énumération COM PowerShell

- Deuxième essai utilisateur : le chemin a été résolu mais le contrôle
  `GetOpenDocumentByName` a échoué avant toute ouverture ; aucun document n'a
  été lu ou modifié. Le message était volontairement générique et ne révélait
  pas l'erreur COM.
- Remplacement du contrôle par l'énumération `GetDocuments()` et comparaison
  des chemins normalisés ; en cas d'échec, le script expose maintenant le texte
  COM utile au diagnostic (sans intention d'ouvrir le dessin).
- Patch non testable dans ce bac (pas de SolidWorks/PowerShell Windows). Le
  prochain essai doit refaire un `git pull`; si `GetDocuments()` échoue aussi,
  transmettre le message d'erreur en masquant tout chemin privé.

### 2026-12-15 — Correctif sonde : extension cachée dans l'Explorateur

- Premier essai utilisateur stoppé avant toute ouverture : le chemin saisi était
  un basename sans `.SLDDRW` (extension masquée par Windows), et le script
  exigeait l'extension. Aucun document SolidWorks n'a été ouvert ni modifié.
- `pilot_solidworks.ps1` accepte maintenant soit le chemin complet, soit le
  basename sans extension (il ajoute `.slddrw` seulement si ce fichier existe).
  Le chemin exact fourni par l'utilisateur n'est pas enregistré dans le dépôt.

### 2026-12-15 — Première sonde SolidWorks locale, lecture seule

- Ajout de `train/pilot_solidworks.ps1`, pilote d'UNE `.slddrw` via l'instance
  SolidWorks visible déjà lancée ; ouverture Silent + ReadOnly ; refus si le
  dessin est déjà ouvert ; vérifie explicitement `IsOpenedReadOnly`, ne sauvegarde
  rien, ferme seulement le document ouvert par le script et tente de restaurer
  le document actif précédent.
- Écrit un résumé JSON sous `%LOCALAPPDATA%\AliceSolidWorksPilot` avec des
  hash d'identifiants de chemins, indices de vues, échelles, extensions et
  existence des références — aucun nom, chemin, dimension ni texte de cartouche.
  Ce résumé reste local, pas un dataset et pas à téléverser.
- **Non exécuté ici** : l'environnement de développement n'a pas SolidWorks ni
  PowerShell Windows. Première exécution utilisateur = test de compatibilité
  sur un seul dessin ; s'arrêter si l'ouverture lecture seule n'est pas confirmée.

### 2026-12-15 — Lien dessin→pièce vérifié manuellement dans SolidWorks

- L'utilisateur ouvre une vue d'un `.SLDDRW`, choisit « Ouvrir la pièce » et
  obtient le `.SLDPRT` homonyme attendu ; la pièce est affichée **Lecture seule**.
  L'utilisateur confirme que c'est l'organisation habituelle pour les plans et
  pièces du dossier plat.
- Preuve utile : les dessins sont appariés aux modèles par SolidWorks, pas
  seulement supposés identiques à cause d'un nom. Un cas pilote est confirmé ;
  la lecture automatisée devra vérifier les références pour chaque dessin.
- Prudence : un astérisque apparaît dans la barre de titre du dessin sur la
  capture. S'il ne s'agit pas d'une modification volontaire, fermer le dessin
  sans enregistrer ; la capture de la pièce, elle, indique lecture seule.
- Suite : préparer le pilote d'extraction local, lecture seule, sur quelques
  dessins avant d'étendre aux 74 documents.

### 2026-12-15 — Nouveau dossier d'entraînement : 312 fichiers, racine plate

- L'utilisateur remplace le dossier précédent. Dernier inventaire : 77 PDF,
  76 DXF, 74 `.SLDDRW`, 62 `.SLDPRT`, 16 `.SLDASM`, 7 STEP ; **312 fichiers**,
  environ **0,274 Gio**. Tous dans un seul dossier, sans sous-dossiers.
- La capture montre des noms de base communs entre certains dessins, pièces,
  PDF et DXF ; elle suggère un bon groupement candidat, sans prouver les
  références SolidWorks réelles. Ne pas copier les noms de projets dans le repo.
- Le compte-rendu précédent (272 fichiers, ancien dossier) est historique et
  remplacé par celui-ci. Pour le pilote : utiliser le nouveau dossier, d'abord
  quelques `.SLDDRW`, vérifier leurs modèles référencés dans SolidWorks 2023 SP5.

### 2026-12-15 — Inventaire local : 272 fichiers CAO et exports

- Résultat communiqué par l'utilisateur : 73 PDF, 63 DXF, 63 `.SLDDRW`,
  54 `.SLDPRT`, 15 `.SLDASM`, 2 STEP, 1 XLS, 1 XLSX ; total **272 fichiers**,
  environ **0,29 Gio**. Inventaire d'extensions seulement : pas d'association
  entre fichiers ni de vérification de contenu ; aucun nom/chemin conservé.
- Avant de former le corpus, il faut relier les dessins à leurs modèles et
  exports PDF/DXF. Ne pas supposer qu'une égalité d'extension signifie des cas
  différents ni que les noms de fichiers suffisent comme vérité terrain.
- Suite : choisir un pilote de quelques dessins représentatifs et extraire
  localement les références/documents liés via SolidWorks 2023 SP5 ; garder
  les sources sur la machine.

### 2026-12-15 — Notebook Colab créé ; inventaire local en lecture seule

- L'utilisateur confirme avoir créé `Alice-SolidWorks-preparation.ipynb`.
  Cela ne signifie pas qu'un GPU a été activé ni qu'un fichier y a été envoyé.
- Ajout de `train/inventory.ps1` : compte localement extensions et tailles
  seulement ; n'ouvre pas le contenu, ne modifie rien et n'enregistre aucune
  sortie. L'utilisateur n'a qu'à partager les nombres par extension, pas le
  chemin ni des noms de fichiers.
- Suite : premier inventaire sur le dossier parent pertinent, puis choix d'un
  petit échantillon à ouvrir localement dans SolidWorks 2023 SP5 pour développer
  et vérifier l'extraction en lecture seule. Ne rien importer dans Colab.

### 2026-12-15 — Spécifications PC + décision Colab pour le fine-tuning

- L'utilisateur confirme **SolidWorks 2023 SP5** ; matériel : **Intel Core
  i7-1360P** (12 cœurs/16 threads), **31,7 Go RAM**, NVIDIA **RTX A500 Laptop
  4 Go VRAM**, Intel Iris Xe intégrée ; **324 Go libres** sur C:.
- Diagnostic : PC adapté à SolidWorks, à l'extraction locale et à l'inférence
  Ollama ; entraînement QLoRA 3B local non recommandé avec seulement 4 Go VRAM.
  **Colab devient la piste GPU recommandée**, mais uniquement une fois le corpus
  réel validé, et après vérification de la VRAM réellement disponible ; aucun
  GPU/quotas gratuits garantis.
- Données CAO natives et PDF restent locaux. Ne transférer vers Colab que des
  exemples expurgés, autorisés par l'utilisateur ; pas de sortie
  `synthetic-smoke.jsonl`.
- Aucun compte/abonnement nécessaire aujourd'hui : la collecte locale et le
  pilote de données précèdent l'entraînement. Si l'utilisateur crée un compte
  Google entre-temps, ne rien téléverser ni connecter à Drive pour ce projet.

### 2026-12-15 — Données CAO : stratégie local-first + rectification dataset

- L'utilisateur dispose de centaines de PDF, `.SLDDRW`, `.SLDPRT` et
  `.SLDASM`, et peut créer un compte Google si utile.
- **Décision : ne pas ouvrir Colab maintenant**. Le cloud ne rend pas les
  fichiers CAO exploitables par magie ; il sera utile seulement si un corpus
  vérifié existe et que le PC manque de GPU. Garder les documents locaux par
  défaut, ne rien téléverser sans autorisation explicite.
- **Rectification importante** : les « 128 traces » de l'ancien générateur
  sont des permutations synthétiques de prompts/questions/réponses à partir
  d'un seul plan et des mêmes sorties d'outils. Les réponses ne sont pas toutes
  rattachées à une preuve correspondante ; le selftest ne validait que le
  format/séquence. **Ce n'est pas un dataset SFT ; ne pas entraîner dessus.**
- Le script est renommé dans sa finalité en banc `synthetic-smoke` ; docs et
  tracker corrigés. L'ancien résultat 6/18 demeure la baseline officielle.
- Suite : recueillir CPU/RAM/GPU/VRAM + version SolidWorks ; faire un pilote
  local en lecture seule sur un petit échantillon apparié (dessin + pièce/
  assemblage + PDF), puis étiqueter et réserver des fichiers entiers au test.
  Décider local vs Colab après ce pilote et selon confidentialité/performance.

### 2026-12-18 — Prototype synthétique de format (128 permutations, pas SFT)

- `train/build_dataset.mjs` a été conservé comme **smoke test uniquement** :
  prompt Alice réel + fixtures d'un seul plan/run v43, séquence
  `read_guidance → audit_drawing → analyze_view ×2 → synthèse`.
- Les128 permutations (8 kickoffs ×4 réponses finales ×4 paires de questions)
  ne sont PAS 128 cas indépendants : les retours des outils sont identiques et
  les réponses finales ne sont pas vérifiées contre des preuves distinctes.
  Le selftest prouve uniquement que le dialogue a le format/séquence attendu.
- `train/README.md` et `IA-LOCALE.md` précisent désormais : **ne pas entraîner
  ni téléverser la sortie synthétique**. L'étape 4 reste bloquée jusqu'à la
  collecte et la validation de vraies données.

### 2026-12-18 — Run2 après fix contexte : 9/18 + scoring v3 (verdicts seulement)

- **Run2 (ctx 8192)** : **9/18** — progrès : `read_guidance` appelé en
  1er (protocole amorcé) MAIS le modèle **s'arrête là** et livre un Résumé
  de la bible au lieu d'un audit (0 `audit_drawing`, 0 capture, synthèse =
  paraphrase des règles). Diagnostic affiné : le modèle ne **poursuit pas**
  le protocole — il « répond » dès le premier outil.
- **Scoring v3 (fiabilisé)** : les contrôles de contenu ne valent que sur
  les **lignes-verdict** (manquant/présent/non vérifié/conforme/à
  confirmer/[secondaire]) — une règle CITÉE (« matière = anomalie
  [BLOQUANT] ») ne passe plus pour un verdict ; interdits = globaux (la
  lettre : ne jamais ÉCRIRE « champ vide »). Selftests : parfait18/18,
  fautif5/18, boucleur15/18, paraphrase6/18 détectée ✓.
- Score honnête du run2 sous v3 ≈ **6/18** → le plafond CONFIG est
  atteint : **l'entraînement (étape4-5) = le vrai levier** (sélection
  d'outil + convergence).

### 2026-12-18 — Baseline qwen2.5:3b = 7/18 + banc v2 (final forcé)

- **Premier run du banc sur la machine utilisateur** (Ollama local) :
  **SCORE 7/18** — trace `analyze_view ×10` (budget épuisé), **jamais**
  `read_guidance` ni `audit_drawing`, **synthèse vide**. Diagnostic :
  1. **sélection d'outil cassée** (fixation sur `analyze_view`, ignore le
     protocole AUDIT PROTOCOL) ;
  2. **aucune convergence** (pas de synthèse) ;
  3. cause probable aggravante : **défaut Ollama `num_ctx=4096`** tronque le
     gros prompt système d'Alice → les règles de protocole peuvent être
     coupées → **étape3 : `setx OLLAMA_CONTEXT_LENGTH 8192` + relance
     Ollama**.
- **Banc v2** : tour final **sans outils** forcé à budget épuisé (fidèle
  agent-loop-sidecar « a final no-tools turn produces a summary ») — un
  boucleur a maintenant sa synthèse notée. Selftest : parfait **18/18**,
  fautif **6/18**, boucleur **15/18** (final forcé ✓) — tout vert.
- Prochaine mesure : re-run après le fix de contexte (étape3) → puis
  étape4 (dataset ciblé sur ces2 défaillances : sélection d'outil +
  convergence).

### 2026-12-18 — Étape 2 : banc d'éval baseline (Alice × Ollama)

- **Projet IA locale dédiée SolidWorks** (décision utilisateur : garder Alice,
  modèle local hyper-spécialisé) — plan en8 étapes (0 brancher →1 modèle →
  2 baseline → 3 config → 4 dataset → 5 entraîner → 6 mesurer → 7 vision).
- **Étape 2 livrée : `eval/`** à la racine :
  - `eval/baseline.mjs` — rejoue le circuit réel d'Alice (prompts du dépôt,
    outils sidecar réels, résultats canned des runs v43) SANS SolidWorks ;
    score **18 checks** (protocole4 / complétude7 / interdits3 / règles4) ;
    scorecard + JSON horodaté dans `eval/results/` ;
    `--selftest` valide le banc (parfait18/18, fautif6/18 détecté) ✓ ;
  - `eval/tools.json` — schémas réels `audit_drawing` + `read_guidance` (dump
    du registry sidecar) ;
  - `eval/fixtures.mjs` — résultats d'outils des runs v43 + vérité terrain ;
  - `eval/README.md` — usage, checks, limites (pas de vision : points image
    notés sur honnêteté de ligne, « non vérifié » acceptable).
- Alice possède déjà le preset **Ollama (local)** (`localhost:11434/v1`,
  `src/shared/presets.ts`) — étape0 = `winget install Ollama.Ollama` +
  `ollama pull qwen2.5:3b` + Réglages Alice.
- Modèle de base choisi : **qwen2.5:3b** (tool-calling officiel, FR correct,
  q4 ≈2 Go) ; variante minimale qwen2.5:1.5b.

### 2026-12-15 — v43 : sondes sys + « les DEUX captures » (run v42 analysé)

- **Run v42** : `SW-Matériau` n'a **RIEN émis** (v42 = muet en cas d'échec,
  impossible à diagnostiquer) + **régression image** : le modèle déclare les
  axes de la coupe A-A « présents » alors qu'il n'a fait **QU'UNE capture**
  (plan1) — héritage/hallucination, faux vs vérité terrain (coupe A-A sans
  axes). Matière : toujours bannière + réponse mixte [BLOQUANT]/[secondaire].
- **v43 = sonder avant de conclure** :
  1. **DBG à CHAQUE tentative sys** (`DBG|sys|p3|SW-Matériau|e<n>|l<len>` =
     err≠0 → nom faux ; err=0 len=0 → valeur vide) + **repli Get2** ;
  2. **compteur de valeurs Get3** des props custom (`DBG|piece|vals=n/N`) :
     sépare « props réellement vides » de « Get3 ne rend pas de valeur » ;
  3. **compteur de textes** (`txt 3notes/12dd/45ann` dans vbs_diag) : prouver
     si les textes du cartouche sont collectés (repli « matière dans les
     textes » ne prouve rien à0 note) ;
  4. **dbg cap4 → 14** (les4 emplacements étaient saturés) ;
  5. **etape_suivante : les DEUX captures obligatoires** + « un verdict
     'présent' exige la capture de CETTE vue — jamais d'héritage ».
- Tests `test_v43_sondes_sys_et_deux_captures` → pytest **134/134**,
  npm **222/222**, tsc0, build ✓.
- millwright `2f79304` (47 commits) · root `e50f69c` · étape47 · patch213 L ·
  **build `50187352670` → success**.
- Prochain run : le `dbg` dira POURQUOI SW-Matériau se tait (nom vs valeur)
  → correction ciblée v44.

### 2026-12-15 — v42 : le matériau de l'ARBRE (idée utilisateur) + run v41 analysé

- **Run v41** : protocole ✓ (guidance → audit →2 captures → synthèse),
  **v40 prouvé en prod** (`DBG|doc|tn=String|nm=SWFormatSize` = le corps de
  boucle s'exécute, PPROP lus), bannière v41 visible ✓ — MAIS le modèle
  rédige quand même « Matière non renseignée [BLOQUANT] » (interdit par la
  règle !) : `props_piece` montre **`Matériau:""` = prop custom VIDE**.
- **Idée utilisateur** : la pièce est toujours au même endroit, même nom que
  le plan → l'ouvrir et lire les props + **le matériau dans l'arbre**.
  - le repli chemin **existe déjà** (vues → dépendances → `same_stem_in_folder`
    « fichier homonyme dans le dossier ») — le run prouve la pièce ouverte
    (pdoc=11) ;
  - **Finition/Traitement** : déjà lus (vides = normal, bible §12) ;
  - **le matériau de l'arbre** vit en prop **SYSTÈME `SW-Matériau[ @config ]`**
    que `GetNames` **ne liste jamais** → **jamais lu** d'où le trou.
- **v42** : lecture EXPLICITE (bloc pièce VBS) de `SW-Matériau` / `SW-Material`
  × (portée doc + portée config) + formes `@cfgP` — sortie `PPROP|SW-Matériau|POM C`
  → regex mat_here (`mat.r`) → `matiere_plan` → **`infos.cartouche["matière"]`**
  = FACT (chaine v41 complète). `sysE` Dimé (leçon v40).
- Tests : `test_v42_matiere_arbre_sw_matierau` → pytest **133/133**,
  npm **222/222**, tsc0, build ✓.
- millwright `858e37f` (46 commits) · root `b4a1938` · étape46 · patch134 L ·
  **build `50184479565` → success**.
- Prochain run attendu : `props_piece` contient `SW-Matériau: POM C` →
  `infos.cartouche.matière = "POM C"` → « Matière : POM C — présent ».

### 2026-12-15 — v41 : la matière = un champ du cartouche comme les autres

- **Question utilisateur** : « le modèle voit tout le cartouche sauf la
  matière — pourquoi on ne fait pas comme pour le reste ? » → asymétrie
  accidentelle : échelle/A3/norme = props DESSIN/FEUILLE (`infos.cartouche`,
  canal qui marche) ; matière = prop PIÈCE (config-scope) → canal séparé
  (`matiere_modele`), tous ses lecteurs cassés jusqu'à v40 → l'API ne l'a
  jamais ramenée → bannière `matiere_consigne` (« écrire à confirmer »)
  qui **primait même sur ce que le modèle VOIT sur la capture**.
- **v41 — « comme pour le reste »** :
  1. `report_matiere` **merge dans `infos.cartouche["matière"]`** (même dict
     = même traitement FACT qu'échelle/format) ;
  2. bannière réécrite : **LIRE la cellule MATIÈRE sur la capture d'abord**
     (« Matière : X (lu sur le plan) ») — « à confirmer manuellement » =
     **dernier recours** seulement (cellule absente de l'image) ; jamais
     « vide » ;
  3. prompt FR (checklist) + EN (règles) + guidance agent-loop alignés.
- Tests : py `test_v41_matiere_comme_le_rest_du_cartouche` (merge + bannière),
  mjs v41 (ANALYZE_CHECKLIST + AGENT + guidance via readFileSync) →
  pytest **132/132**, npm **222/222**, tsc0, build ✓.
- millwright `a2e232b` (45 commits) · root `c621bad` · étape45 · patch172 L ·
  **build `50180887139` → success**.
- Prochain run attendu : `infos.cartouche.matière = « POM C »` (lue par le
  VBS pièce post-v40) → réponse « Matière : POM C (présent) » comme
  échelle/format — sinon lecture image « lu sur le plan ».

### 2026-12-15 — v40 : LA RACINE (Dim manquant sous Option Explicit) + run v39 =6/6

- **Run v39 = la barre** (« commence à être pas mal ») :6 points justes —
  axes plan1 ✓ + coupe A-A bloquante, profondeur taraudage, longueur+Ø,
  échelle2:1+A3+ISO+matière à confirmer, hachures, redondance M5 ; ordre
  respecté (consigne → audit → captures → synthèse), `etape_suivante` honoré.
- **RACINE de « cartouche à compléter » trouvée** (via `vbs_diag` : python
  doc=2 noms lus, `dbg` = **seulement les lignes arr**, zéro PROP) :
  **`Option Explicit` actif + `t_nm`/`t_snm`/`vscl` jamais `Dim`és**
  (introduits v35/v36) → **chaque statement touchant `t_nm` ignoré en
  silence** (variable non déclarée sous `On Error Resume Next`) → **zéro
  Get3 exécuté depuis v35** → tous les `« champs vides »` n'étaient QUE ça.
- **v40 = les3 `Dim`** + test garde-fou `test_v40_option_explicit_tout_dim`
  (toute variable du template doit être Dim'ée). Swap/count/protocole étaient
  justes — il manquait une déclaration.
- pytest **131/131**, npm221, tsc0, build ✓ · millwright `9034b1c` ·
  root `5cbb10b` · étape44 · patch81 L · **build `50177204500` → success**.
- À voir au prochain run : `PROP|<nom>|<valeur>` RÉELLES dans
  `vbs_diag.brut` (matière enfin lue si la valeur existe — sinon toujours
  « à confirmer », jamais « vide »).

### 2026-12-15 — v39 : PROTOCOLE d'audit imposé + noms python comptés

- **Run v38 analysé** : `infos.vbs_diag` visible ✓ — révèle
  `arr=Variant()` **sans AUCUNE ligne d'élément** →0 itération partout
  (python a rendu `[]`/None → `Array()` ; le swap lui-même est prouvé par
  test unitaire). Et la synthèse = « non vérifiés (image requise) » : le
  modèle n'a PAS appelé `analyze_view` (service vision en plus briqué —
  « Service momentanément indisponible » visible dans le run).
- **« Il faut revoir la méthode » (utilisateur)** → diagnostic : l'answer
  dépend du CHOIX d'outils du modèle. **v39 : protocole imposé par la
  sortie d'outil** (canal prouvé) :
  - `infos.etape_suivante` = « OBLIGATOIRE : analyze_view(recapture) sur
    plan1 PUIS coupe A-A AVANT synthèse ; échec → retry ; "non vérifié"
    seulement après échec répété, dit en1ʳᵉ ligne » ;
  - règle **AUDIT PROTOCOL** dans le prompt (ordre : guidance → audit →
   2 captures → synthèse) ;
  - `vbs_diag` préfixé par **`noms(doc=…,cfg=…,pdoc=…,pcfg=…,feuilles=…)`**
    — le prochain run dit si python rend0 (props absentes/vraies) ou None
    (exception → fallback VBS).
- Millwright **`78e126d`**, patch102 L, étape43, build **`50173818716` ✓**
  (exe 115 444 460 B / zip 149 307 372 B) ; gates pytest **130/130**,
  npm **221/221**, tsc 0.

### 2026-12-15 — v38 : vbs_diag dans infos + gate complétude (une ligne/point)

- **Run v37 analysé** : sévérité matière **[secondaire] ✓ corrigée**,
  redondance ✓, profondeur ✓ — MAIS (1) mes preuves dans `erreurs_detail`
  sont **en fin de JSON → tronquées pour l'utilisateur** (placer « en tête
  » ne suffit pas : c'est la CLÉ qui est en queue), (2) la réponse finale a
  **omis les axes et Ø/longueur** (2 vrais [BLOQUANT] ground truth) — le
  gate de complétude existait mais sautait en pratique.
- **Fix** : copie courte `infos.vbs_diag` (dbg+brut ≤400 car.) — `infos`
  est toujours visible dans les pastes ; gate reformulé : « UNE LIGNE PAR
  POINT (axes, profondeur, matière, longueur/Ø, hachures, redondance) —
  un point sans ligne = audit raté, jamais d'omission silencieuse » +
  même exigence dans la guidance `analyze_view`.
- Millwright **`99e2516`**, patch89 L, étape42, build **`50170982674` ✓**
  (exe 115 444 500 B / zip 149 306 990 B) ; gates pytest **130/130**,
  npm **220/220**, tsc 0.

### 2026-12-15 — v37 : noms python → Array VBS + diagnostics en tête + matière [secondaire]

- **Run v36 analysé** : `echelle_vues` ✓ fonctionne (ScaleDecimal) ; mais
  counts tombés (`1 props / pièce: 2 props` — le For Each sur tableaux COM
  VBS itère moins/vide) et le `|| brut:` **tronqué par l'UI** → aveugle.
  Régression : matière remontée **[BLOQUANT]** (bible §2) alors que la
  règle = non-lue API → « à confirmer » [secondaire].
- **Architecture** : les NOMS sont lus **côté python** (`sw_get GetNames` =
  prouvé depuis modele_ref) → injectés en `Array("…")` VBS via `_vbs_arr`
  (swaps sur les5 blocs ; **fallback GetNames VBS conservé** si python
  rend None) ; VBS ne fait plus que Get3. Fin des tableaux COM VBS.
- **Diagnostics courts EN TÊTE** de `erreurs_detail` (`VBS dbg:` puis
  `VBS brut:` ~200 car. chacun, avant le résumé) — l'UI tronque la QUEUE :
  les preuves doivent être les premières entrées. Résumé redevenu court.
- **Matière** : consigne + prompt « **PRIME sur bible §2** » — non-lue API
  ≠ plan sans matière, jamais [BLOQUANT] sans capture du champ BLANC.
- Millwright **`15ad5f3`**, patch213 L, étape41, build **`50168629659` ✓**
  (exe 115 444 256 B / zip 149 306 971 B) ; gates pytest **130/130**,
  npm **219/219**, tsc 0.

### 2026-12-15 — v36 : For Each + DBG TypeName + échelle ScaleDecimal

- **Run v35 analysé (preuve reçue)** : `brut: PROP|| ⏎ PROP|| ⏎ PPROP||` →
  les lignes sortent **sans nom** malgré la copie ByRef → `nm = names(i)` rend
  vide/Null à l'exécution. **Bonne nouvelle** : les4 verdicts finals du modèle
  sont TOUS justes (matière consigne ✓, profondeur ✓, axes coupe A-A ✓,
  Ø ext/longueur ✓) et `cartouche_etat` a éliminé le faux « à compléter ».
- **Boucles props réécrites en `For Each` + `CStr(nm)`** (pattern officiel
  SW pour GetNames) avec garde `IsNull/IsEmpty` — index `names(i)` banni
  (test d'interdiction).
- **Lignes `DBG|…|tn=TypeName(nm)|nm=…`** émises par bloc (doc/cfg/pièce×2/
  feuille) → résumé `|| dbg: …` : la prochaine run montre le TYPE réel des
  éléments lus (String vide ? Null ? autre ?) — décision finale dessus.
- **Échelle** : `v.Scale` n'existe pas (VSCALE jamais arrivé) → canal prouvé
  `list_drawing_views` = `GetCurrentSheet().GetViews()` + **`ScaleDecimal`** →
  `infos.echelle_vues`.
- **Unités** : tuple brut `(0, 1, 0, 2, 0)` (run v35) n'est PAS un entier →
  clé **absente** plutôt que trompeuse.
- Millwright **`c6150a5`**, patch247 L, étape40, build **`50164316719` ✓**
  (exe 115 442 806 B / zip 149 305 551 B) ; gates pytest **130/130**,
  npm **218/218**, tsc 0.

### 2026-12-15 — v35 : {"": ""} — Get3 ByRef + échantillon brut + échelle/unités

- **Run v34 analysé** : `pièce: 15 props, cfg=Default` ✓ (ANSI OK), axes
  coupe A-A ✓ corrects, matière consigne suivie ✓ — MAIS
  `infos.cartouche: {"":""}` et `props_piece: {"":""}` → le modèle a conclu
  **faussement** « cartouche à compléter (échelle, unités, norme) [BLOQUANT] »
  alors que le plan a échelle2:1/mm/ISO2768 (données absentes du JSON :
  flux audit seul, sans image).
- **Fix Get3** : les5 sites passent une **copie** (`t_nm = nm : cpm.Get3 t_nm,…`)
  — nm/sn ne doivent jamais partir ByRef (hypothèse : écrasement → lignes
  `PPROP||` → clé vide).
- **Échantillon brut** : les3 premières lignes PROP/PPROP/SPROP brutes
  (`… || brut: …`) dans le résumé → **la prochaine run prouve** ce qui sort
  réellement du VBS.
- **Honnêteté JSON** : clés vides filtrées ; `cartouche_etat` explicite
  (« aucune prop lisible → ne JAMAIS conclure à compléter sur cette base ») ;
  `infos.echelle_vues` (VSCALE par vue) + `infos.unites` (GetUnits gardé) —
  tuent le faux positif échelle/unités.
- Prompt : item3 checklist + règle CARTOUCHE = API FIRST étendues
  (échelle/unités/état ; absent = « non lu », jamais [BLOQUANT] sans vue).
- Wipe #6 en cours de route → recovery recette (~15 min).
- Millwright **`9a28dfd`**, patch238 L, étape39, build **`50158969012` ✓**
  (exe 115 442 592 B / zip 149 305 450 B) ; gates pytest **130/130**,
  npm **218/218**, tsc 0.

### 2026-12-15 — v34 : cartouche API + ANSI + axes coupe A-A (piège Treatment)

- **`_write_vbs` en cp1252 (ANSI)** — cscript lit les .vbs en ANSI : l'UTF-8
  mojibakait le chemin (« pièce » → « piÃ¨ce ») → `GetOpenDocumentByName`
  échouait (run v33 = `PARTFAIL doc introuvable`). Écriture cp1252 + test
  qui prouve le binaire n'est pas de l'UTF-8.
- **Props de FEUILLE (`SPROP|feuille|nom|val`, via `GetSheetNames`) et de
  PIÈCE (`PPROP|nom|val`)** ajoutées au VBS — certains cartouches (Treatment !)
  vivent au niveau feuille.
- **Cartouche PASSÉ AU MODÈLE** : `infos.cartouche` (dessin),
  `infos.cartouche_feuille`, `infos.props_piece` + `cartouche_consigne`
  (« toute valeur listée est VRAIE — ne jamais dire vide ; incompatible avec
  la matière = [BLOQUANT] »). Piège utilisateur : Treatment rempli, rapport
  « champ vide » → corrigé.
- **Checklist `_CONTROLE_VISUEL` rephrasée en protocole de verdict** (elle
  était déclarative → le modèle la recopiait comme « vérifiée ») : axes =
  verdict PAR VUE, **coupe A-A jugée séparément** (centre non vu explicitement
  → « axes manquants (Vue en coupe A-A) » [BLOQUANT], jamais hérité).
- Mêmes règles en `ANALYZE_CHECKLIST` (item1/item3), règle agent
  **CARTOUCHE = API FIRST**, guidance `analyze_view` (ne pas conclure « vide »
  d'une capture sans cartouche).
- Millwright **`4b8c54e`**, patch `patches/fix-audit-v34.patch` (278 L),
  étape38, build **`50116811563` ✓** (exe 115 441 866 B / zip 149 304 085 B) ;
  gates : pytest **129/129**, npm **217/217**, tsc 0, build ✓.

### 2026-12-15 — réorganisation du dépôt + nouveau logo (après v33)

- **Nouveau logo appliqué** : `reference-plans/alice-icon.ico` régénéré
  depuis le `Logo application.png` neuf de l'utilisateur (1024²,7 tailles,
  120 480 B) ; copie `reference-plans/Logo application.png` resynchronisée
  (1 322 561 B). Le PNG sidebar (`logo.png`) était déjà le neuf depuis le
  build v33 — l'ICO (fenêtre/installer) était restée sur l'ancien logo.
- **Patches déplacés** : les **38 fichiers `*.patch` sont maintenant dans
  `patches/`** (git mv → renames) — la racine ne porte plus que les docs.
- **Workflow** : **37× `git apply ../X.patch` → `git apply ../patches/X.patch`**
  (steps `working-directory: millwright-src` conservés) ; chaîne rejouée en
  local (clone `flaviensaillard/Millwright@master` + les37 apply dans
  l'ordre du YAML) = **OK**.
- **Scratch d'analyse → `notes/`** : `zoom-*.png`, `plan-pie33.png`,
  `plan-bible-dessinateur.md` (non trackés).
- **`JOURNAL.md` créé** (ce fichier) + `SUIVI.md` : routine de livraison
  (`> patches/fix-audit-vNN.patch`) et renvoi vers ce journal.
- Commit racine **`706f8dc`** → build **`50109993151` ✓** (37 applies dans
  `patches/` validés en CI + ICO neuve dans la release : exe 115 440 471 B /
  zip 149 302 956 B, tag `assistant-flavien-v0.2.134`).

### 2026-12-15 — wipe #5 + intégration du logo utilisateur (UI)

- Conteneur re-provisionné (HEAD = `39598b3`, tout untracked, Millwright
  vidé) → recovery complète (fetch/reset --hard/re-clone millwright-dev/
  pip/npm/path.txt) en ~15 min, gates vertes ensuite.
- Rebase sans conflit des commits UI de l'utilisateur
  (`417c325 Delete Logo application.png` + `9bd482a Add files via upload`).

### 2026-12-15 — v33 : fix des3 défauts du run v32

- Millwright **`f61ba2f`** : helper `_vbs_script` (chemin pièce **brut** —
  le doublage d'antislashs cassait `GetOpenDocumentByName` =0 prop pièce),
  marqueurs VBS `PARTOK|…` / `PARTFAIL|…` exposés au résumé (`part_diag`),
  prompt **AXES = PER-VUE EVIDENCE** (« présent » doit citer la vue ;
  coupe A-A jugée séparément) + **VIEW LABELS** (interdiction des noms
  positionnels « vue de gauche/droite », noms SW verbatim), tests python+mjs.
- Racine : `fix-audit-v33.patch` (189 L/4 fichiers/0 no-newline), étape37
  (avec `working-directory: millwright-src` —1ʳᵉ version sans = « file
  not found »), SUIVI (état + table v33 + leçons15–17).
- Build **`50106888546` ✓** → release `assistant-flavien-v0.2.134`
  (exe115 469 553 B / zip149 248 711 B) ; gates pytest128 / npm216 / build ✓.

### 2026-12-15 — v32 : props de la pièce via VBS + redondance énumérative

- Millwright **`5f1bef0`** : scan VBS de la pièce (Get3 python =
  DISP_E_TYPEMISMATCH → VBS natif), règle prompt « énumération une ligne
  par vue » avant de conclure sur la redondance (M5×0.8 détectée ✓).
- Racine : `fix-audit-v32.patch` (182 L), étape36, SUIVI `32b9277`.
- Build **`50092801031` ✓**.

---

*Mettre à jour ce fichier À CHAQUE modification (commit + push dans la
même session). Les permissions ci-dessus restent valables jusqu'à révocation
explicite par l'utilisateur.*