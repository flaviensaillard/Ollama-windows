# SUIVI — Assistant Solidworks Flavien (branche `arena/a0dd8251-ollama-windows`)

> **But** : ce fichier rend les « resets de conteneur » non-events.
> Tout état important est sur GitHub ; la recette ci-dessous restaure en ~1 min.
> L'agent tient aussi **`JOURNAL.md`** : index rapide de CHAQUE modification
> au moment où elle est faite + les permissions accordées (PR et commits libres).

## État courant (2026-12-15)

- **Version livrée** : `audit-v43` (étape47) — build **50187352670** ✓ (**sondes** : DBG err/len à chaque tentative sys + repli Get2, compteur valeurs Get3, compteur textes, dbg cap14 ; etape = **DEUX captures obligatoires** + « présent » exige la capture de CETTE vue)
- **Tag release** : `assistant-flavien-v0.2.134` (assets écrasés à chaque ship)
- **Gates** : pytest **134/134**, `tsc` **0**, `npm test` **222/0**, `build` ✓
- **Dépôt Millwright complet** : branche **`millwright-dev`** de ce dépôt (dernier = `2f79304`)
- **Workflow** : `.github/workflows/build-flavien.yml` = **47 étapes** `git apply` (fix-gemini-xmeta … fix-audit-v43) + étape **« Logo Alice »** (cp du logo PNG + `alice-icon.ico` vers `assets/` et `src/renderer/assets/`) juste avant Node.js

### Versions récentes (tampon `audit-vNN` = preuve du run)
| N° | Contenu | Build |
|---|---|---|
| v43 | Run v42 : sys muet + axes coupe A-A « présent » avec1 capture → **sondes** (DBG err/len par tentative, repli Get2, `vals=n/N`, `txt=notes/dd/ann`, dbg cap14) + etape = **DEUX captures obligatoires**, « présent » = capture de CETTE vue | 50187352670 ✓ |
| v42 | **Idée utilisateur — matériau de l'arbre** : prop custom `Matériau` = vide (run v41) → lecture explicite `SW-Matériau`/`SW-Material` × (doc/cfg) + `@cfgP` (props SYSTÈMES absentes de GetNames) → `PPROP\|SW-Matériau\|POM C` → cartouche["matière"] = FACT ; repli chemin homonyme déjà en place | 50184479565 ✓ |
| v41 | Question « pourquoi pas comme le reste ? » → asymétrie accidentelle (matière = prop PIÈCE, canal séparé + bannière aveuglante) : **merge dans `infos.cartouche[matière]`** + bannière = **lire la capture d'abord** (« lu sur le plan »), « à confirmer » = dernier recours ; prompt FR/EN + guidance alignés | 50180887139 ✓ |
| v40 | **LA RACINE** : `Option Explicit` + `t_nm`/`t_snm`/`vscl` non Dimés → statements t_nm ignorés en silence → **zéro Get3 depuis v35** (cause unique des « champs vides ») ; les3 `Dim` + test garde-fou tout-Dim ; run v39 =6/6 la barre | 50177204500 ✓ |
| v39 | « Revoir la méthode » : **AUDIT PROTOCOL** imposé (guidance → audit →2 captures analyze_view → synthèse) via `infos.etape_suivante` + prompt ; `vbs_diag` préfixé `noms(doc=…,pdoc=…)` (0 = props absentes, None = exception) | 50173818716 ✓ |
| v38 | Run v37 : sévérité matière ✓ mais preuves en queue JSON tronquées + axes/Ø omis → `infos.vbs_diag` (visible) + gate « UNE LIGNE PAR POINT » (prompt + guidance analyze_view) | 50170982674 ✓ |
| v37 | Counts v36 (1/2) + `brut` tronqué + matière [BLOQUANT] → **noms python → `_vbs_arr` Array() VBS** (fallback GetNames), `VBS dbg:`/`VBS brut:` **en tête** d'erreurs_detail (UI = troncature en queue), matière consigne **PRIME sur bible §2** | 50168629659 ✓ |
| v36 | Preuve v35 = `brut: PROP||` (nm vide en index) → boucles **For Each + CStr** (garde IsNull) + **`DBG|tn=…|nm=…`** au résumé ; échelle = **ScaleDecimal** via GetCurrentSheet (canal list_drawing_views) ; unités entier sinon clé absente | 50164316719 ✓ |
| v35 | Run v34 : `cartouche {"": ""}` → **Get3 sur copie** (nm jamais ByRef,5 sites) + **échantillon brut** des lignes props dans erreurs_detail (preuve terrain) + `infos.echelle_vues`/`infos.unites` + `cartouche_etat` (fin du faux « cartouche à compléter [BLOQUANT] ») | 50158969012 ✓ |
| v34 | Piège Treatment : cartouche **lu par API et passé au modèle** (`infos.cartouche` + feuille + pièce, consigne « jamais vide ») ; VBS écrit en **ANSI cp1252** (cscript = ANSI, UTF-8 mojibakait « pièce » → PARTFAIL) ; props feuille (`SPROP`/`GetSheetNames`) ; checklist axes = **verdict par vue, coupe A-A séparée** | 50116811563 ✓ |
| v33 | Fix run v32 : chemin pièce **brut** dans le VBS (doublage = GetOpenDocumentByName introuvable →0 prop) + `PARTOK/PARTFAIL` dans le résumé ; prompt **AXES = PER-VUE** (« présent » doit citer la vue + centre, coupe A-A jugée séparément) + **VIEW LABELS** (interdiction « vue de gauche/droite », noms SW verbatim) | 50106888546 ✓ |
| v32 | VBS scanne les props de la PIÈCE (Get3 python = DISP_E_TYPEMISMATCH, out-params ByRef) → Matériau/POM C lu ; prompt : énumération des désignations vue par vue avant de conclure sur la redondance | 50092801031 ✓ |
| v31 | **Alice** : renommage « Alice Solidworks assistante » (yml+src+i18n), icône/logo, persona (« je suis Alice… »), règle vues premier angle, Matériau config-scope (VBS+python) | 50085392154 ✓ |
| v30 | infos.symboles_cotes (Ø/filetage structurels) + infos.ann_types (histogramme → axes) | 50058778559 ✓ |
| v29 | enrichissement VBS (cscript) : props du .SLDDRW, notes, textes cotes, annotations — résumé dans erreurs_detail | 50050010149 ✓ |
| v28 | GetNames/Get3 via sw_get (tuple late-binding P133), tri valeur sans @, bannière matiere_consigne, erreurs GetNotes visibles | 50044600353 ✓ |
| v27 | balayage GetNames matière (SW FR « Matériau »), erreurs traverse visibles, règles « non lible ≠ vide » + avertissement=caveat | 50041511118 ✓ |
| v26 | notes collectées même si cotes OK (bug repli), diagnostic matière visible + repli notes, « un seul outil par tour » (provider fusionne les parallèles) | 50037783393 ✓ |
| v25 | matière structurelle (infos.matiere_modele), redondance d'appels (notes [vue]), notes cartouche (walk document), MANQUE discipline, premier angle | 50033556279 ✓ |
| v24 | bible §12 matières↔traitements ; croisillons POM = normal ; traitement vide = normal ; réparation N-outils | 50027399374 ✓ |
| v23 | checklist canonique ANALYZE_CHECKLIST + sévérités fixes (stabilisation rapports) | 50020266221 ✓ |
| v22 | KeyError `erreurs_detail` (setdefault) + probe segments dans `_state` | 50013721118 ✓ |
| v21 | repli EquationMgr + sonde dd + réparation noms corrompus + règle moletage | 49999489643 ✓ |
| v20 | probe croquis (segments) + conseil honnête + règle OUI/NON | 49832207037 ✓ |
| v19 | analyse plan PDF + axes flaggés | 49825536371 ✓ |

## Routine de livraison (après chaque version)

1. Dev dans `Millwright/` → gates : `python3 -m pytest sidecar/tests/ -q`, `npx tsc -p tsconfig.main.json --noEmit`, `npm run build:main`, `npm test`.
2. `git commit` dans Millwright → `git format-patch -1 --stdout > patches/fix-audit-vNN.patch` (dossier `patches/` — la racine reste propre).
3. Étape `git apply` ajoutée au workflow (ordre = ordre des patches).
4. Commit + `git push origin arena/a0dd8251-ollama-windows`.
5. **`git push arena HEAD:millwright-dev --force-with-lease`** (backup complet Millwright).
6. `gh workflow run build-flavien.yml --ref arena/a0dd8251-ollama-windows` → watcher → si échec à « Publier la release » : `gh run rerun <id> --failed` (un rerun rejoue le MÊME sha — après correction, lancer un build NEUF).
7. **YAML : jamais de « : » (colon+space) dans un `name:` non quoté** — rejet silencieux de tout le workflow (runs0s sans jobs + dispatch HTTP422 « no workflow_dispatch »). Valider avec `python3 -c "import yaml; yaml.safe_load(open('...'))"` (pip pyyaml installé).
8. **Jamais de binaire dans un patch** (`git apply` CI échoue sur `GIT binary patch`) — les PDF/ images vivent dans `reference-plans/` de la racine, côté dépôt Ollama-windows.
8. **Plan de référence** : `reference-plans/M-260061-4_piece33-3.pdf` (vérité terrain du plan de test).
9. **JAMAIS de champ `build` dans package.json** — il ÉCRASE `electron-builder.yml` (read_config_file : packageKey prioritaire). Toute la config electron-builder (productName, directories.output=release, files, icon, nsis) vit dans le yml ; le yml porte aussi `productName`/`shortcutName`/`uninstallDisplayName` à renommer en cas de renommage.
10. **git 2.56 Windows (autocrlf=true) échoue sur les hunk `\ No newline at end of file`** — régénérer le fichier AVEC newline final (ou déplacer le changement en milieu de fichier) avant de générer le patch ; vérifier `grep -c "No newline" fix-audit-vNN.patch` = 0.
11. **Le trigger push du workflow = chemins `.github/workflows/build-flavien.yml` SEUL** — un commit qui ne touche que le patch ne déclenche rien : `gh workflow run build-flavien.yml --ref arena/a0dd8251-ollama-windows`.
12. **Logs CI = signatures Azure ~10 min (EOF)** — pour diagnostiquer, émettre `echo "::error title=X::…"` dans les steps et lire via `gh api .../check-runs/<id>/annotations` (fiable).
13. **`Get3` python = DISP_E_TYPEMISMATCH** (out-params ByRef en dispatch dynamique pywin32) — JAMAIS lu en conditions réelles ; les mocks de tests le masquaient (v25–v31). Le canal qui marche = VBS (`cpm.Get3 nm, False, raw, res` natif) — et il doit viser la PIÈCE (GetOpenDocumentByName + config active), pas seulement le dessin.
14. **Redondance de filetage = canal vision unique** (0 textes cote/annotations en VBS) → prompt impose l'énumération « une ligne par vue » avant de conclure (run v29 = détectée, v30/v31 = ratée sans énumération).
15. **Wipe #5** (2026-12-15) : re-provision (HEAD = base, tout untracked, Millwright vidé) — recovery = `fetch` + `reset --hard origin/arena/…` + re-clone millwright-dev + pip/npm/`path.txt` → ~15 min, tout vert (128/128, 216/216).
16. **Step `git apply` sans `working-directory: millwright-src`** = patch lu hors checkout CI (« file not found » au step fautif, log job tronqué) — diagnostique : rejouer la chaîne en local (clone `flaviensaillard/Millwright@master` + apply dans l'ordre du YAML).
18. **cscript = ANSI** : un .vbs écrit en UTF-8 sans BOM est lu en codepage système — les accents du chemin (« pièce ») deviennent « piÃ¨ce » et la recherche de document échoue. Écrire les .vbs en **cp1252** (`_write_vbs`), jamais en UTF-8.
19. **Une checklist déclarative est recopiée comme « vérifiée »** (run v33 : « traits d'axe présents » alors que la coupe A-A n'en a pas) — la reformuler en **protocole de verdict** : « citer la vue ; sinon manquant [BLOQUANT] ; coupe A-A jugée séparément ».
20. **Le cartouche se lit par l'API, pas par l'image** : props de dessin + de feuille (`GetSheetNames`) + de pièce passées dans `infos.cartouche*` avec consigne « toute valeur listée est VRAIE — jamais 'vide' » (piège Treatment de l'utilisateur).
21. **ByRef = classe d'erreurs mortelles** (python DISP_E_TYPEMISMATCH ET VBS) : ne JAMAIS passer une variable réelle en1er param de Get3 — toujours `t = nm : cpm.Get3 t, …` ; et toujours un **échantillon brut** des lignes lues dans le résumé (un dict `{"": ""}` au JSON = mensonge qui induit le modèle en faux finding).
22. **Indexation VBS d'un tableau COM = `names(i)` rendu vide** (preuve `brut: PROP||`) → **`For Each` + `CStr()`** (pattern officiel SW) + garde IsNull ; et toujours un **DBG TypeName** des éléments pour trancher (String/Null/autre) sans deviner.
23. **Canal échelle = `ScaleDecimal` sur `GetCurrentSheet().GetViews()`** — `IView.Scale` n'existe pas (VSCALE silencieusement mort). Une clé JSON dont on n'est pas sûr (tuple d'unités) : **l'omettre** vaut mieux que la montrer fausse.
24. **L'UI tronque la FIN du JSON** (tool results) — toute preuve doit être la PREMIÈRE entrée de `erreurs_detail` et courte (~200 car.), jamais appendée à la fin d'un résumé long.
25. **Noms de props = lecture PYTHON** (`sw_get GetNames`, prouvé) injectés en VBS `Array()` ; les tableaux COM rendus par GetNames VBS itèrent mal (counts fantômes). Get3 reste VBS. Sévérité : une consigne tool-output [secondaire] doit **primer sur la bible** dans le prompt (sinon le modèle rechoit le [BLOQUANT] biblique).
26. **« En tête de erreurs_detail » ne suffit pas** : c'est la CLÉ `erreurs_detail` qui est en fin de JSON et tronquée — toute preuve destinée à l'humain doit vivre dans **`infos`** (toujours visible dans les pastes). Et un gate de complétude doit énumerer les points EXPLICITEMENT (« une ligne par point »), sinon le modèle saute les items sans finding « évident » pour lui.
27. **L'orchestration ne doit pas dépendre du choix du modèle** : sans `analyze_view`, les faits image (axes/profondeur/Ø) sont non jugeables et la synthèse finit en « non vérifié ». Imposer l'ordre par **`infos.etape_suivante` dans la sortie de l'outil** (le consigne-in-tool-output est le canal qui marche) + règle AUDIT PROTOCOL dans le prompt ; « non vérifié » = seulement après échecs répétés du service vision, dit en1ʳᵉ ligne.
21. **Un correctif muet en cas d'échec = inguérissable** (v42 : SW-Matériau n'émet rien, on ne sait pas si le nom est faux ou la valeur vide) → toujours une **sonde** : DBG avec code d'erreur + longueur à chaque tentative. Et côté modèle : **un verdict « présent » exige la capture de CETTE vue** (run v42 : UNE capture → coupe A-A « présente » = héritage faux).
20. **Le matériau d'une pièce n'est PAS dans les props custom** (run v41 : `Matériau:""` alors que POM C est sur le plan) — il vit dans la **configuration**, exposé en prop **SYSTÈME `SW-Matériau`/`SW-Material` (+ forme `@config`) que `GetNames` ne liste JAMAIS** : il faut un Get3 EXPLICITE sur ces noms. Idem pour tout ce qui vit dans l'arbre : l'API ne le « liste » pas, on le demande par son nom exact.
19. **Une valeur « non lisible par l'API » ne doit pas devenir un bandeau qui aveugle** : la bannière matière (« écrire à confirmer ») primait MÊME sur la capture où le modèle VOIT la cellule → asymétrie visible (tout le cartouche sauf la matière). Une valeur manquante à l'API = lire la SOURCE SUIVANTE (ici l'image, comme échelle/format), et le repli « à confirmer » = DERNIER recours seulement. Et la valeur lue = même dict, même traitement que les voisines (pas de canal parallèle avec ses propres règles).
18. **`Option Explicit` + variable non Dimée = statements ignorés en SILENCE** (variable non déclarée sous `On Error Resume Next`) : depuis v35, **zéro Get3 ne tournait** (`t_nm` non Dimé) → « cartouche à compléter », matière « vide », `PROP||` — tout s'expliquait sans jamais voir une erreur. Le compteur python ne prouve que la LECTURE ; il faut aussi la preuve d'exécution (lignes `PROP|nom|valeur` réelles dans `vbs_diag.brut`). Test garde-fou : toute variable du template doit être Dim'ée.
19. **Antislashs des templates VBS** : le chemin de SORTIE est doublé (toléré par CreateTextFile) mais le chemin de la PIÈCE doit rester **brut** — GetOpenDocumentByName compare littéralement (doublage = Nothing + OpenDoc échoue, bloc pièce silencieux à0 prop). Le résumé expose `part_diag` : la prochaine run dira `part: pièce N props, cfg=…` ou `pièce: ÉCHEC (…)`. Tests : `chr(92)` dans le test = zéro ambiguïté d'échappement.

## Recette de recovery (conteneur re-provisionné)

```bash
cd /home/user/Ollama-windows
git fetch origin && git reset --hard origin/arena/a0dd8251-ollama-windows
# Millwright complet :
git clone https://github.com/flaviensaillard/Ollama-windows.git /tmp/mw && \
  git -C /tmp/mw checkout millwright-dev && mv /tmp/mw Millwright
# ou (fallback) : clone flaviensaillard/Millwright + rejouer les patches/ dans l'ordre du workflow
# Environnement :
pip install --break-system-packages pytest
cd Millwright && npm install --no-audit --no-fund --ignore-scripts && printf 'electron' > node_modules/electron/path.txt
git config user.name "flaviensaillard" && git config user.email "281740875+flaviensaillard@users.noreply.github.com"
```

## Sens d'analyse du run utilisateur

1. Tampon `infos.build` = version réellement exécutée.
2. `_state.editing_sketch` : doit être `false` sur plan (probe segments, v22).
3. `infos.cotes_modele_lues` : `n/m` + `infos.sonde_dd` ; si0 → repli EquationMgr actif.
4. `Prêt à fabriquer ?` : `NON` tant que [BLOQUANT] ou données partielles (règle prompts).
5. PDF de référence : `M-260061-4 pièce 33-3` — A3 2:1, POM C, ISO2768 mK, Ra3,2 ;
   bloquants réels = Ø extérieur absent, longueur totale absente, profondeur taraudage M5×0,8, axes COUPE A-A absents ; M5×0,8 de droite = redondance ; hachures croisillons = NORMAL sur POM/plastique (jamais anomalie ; jamais « moletage » sans désignation) ;
   matière POM C PRÉSENTE sur le plan ; traitement/finition vides = normal (jamais finding) ;
   l'anomalie = traitement incompatible (« trempe/zingage sur POM »).
