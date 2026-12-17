# Bible du dessinateur industriel — normes ISO/EN de lecture et d'audit de plan

> **Usage** : chargée à la demande par `read_guidance(section="normes")` lors des audits
> de plan, de l'analyse d'images de plans et de toute question de cotation.
> **Règle d'or** : ne citer que les normes figurant dans ce document, avec leur numéro
> exact. Si une exigence n'est pas couverte ici → écrire « norme à confirmer »,
> jamais inventer de numéro. Les statuts sont vérifiés en décembre 2026 ; plusieurs
> normes couramment citées ont été **retirées** (voir §10).

---

##1. Représentation générale — ISO 128

**ISO 128** (série, principes généraux de représentation) ; lignes : **EN ISO 128-2:2020**.

| Type de ligne | Emploi |
|---|---|
| Continue **épaisse** | Contour visible, arête vue |
| Continue **fine** | Hachures de coupe, lignes d'attache, contours en vue partiellement cassée |
| Pointillé **fin** (traits courts) | Ligne cachée |
| Trait **long-pointillé** fin | Ligne de centre, axe de symétrie |
| Trait **alterné** fin (long-court-long) | Ligne de pli, de rupture |

**Hachures (à45°, fines, espacées) = matière sectionnée par une coupe** — jamais un
motif fonctionnel. **Le motif exact dépend de la matière (§12)** : croisillons sur
plastique = normal, ce n'est pas une anomalie. Une vue en coupe coupe la pièce le long d'un plan et montre la
matière pleine hachurée ; la pièce elle-même reste lisse.

**Moletage ≠ hachures** : le moletage est un motif fonctionnel explicite (§9),
appelé par une désignation — il n'est jamais déduit des hachures.

**Arête vive / ébavurage** : la mention « No sharp edges » = pas d'arêtes vives
(ébavurage requis), ce n'est pas une cote.

---

##2. Formats, cartouche, zones — ISO 5457 / ISO 7200

- **ISO 5457** : formats de dessin et disposition de la zone de titre (A0-A4 ;
  la zone de titre en bas à droite ; repères de zone A-B-C… /1-2-3… sur les bords).
- **ISO 7200** : champs de données du cartouche (titre, fichier, matériau, traitement,
  unités, échelle, poids, dessiné/contrôle/approuvé, date, n° de plan).
- **Matière vide ou illisible = anomalie [BLOQUANT]** — la pièce ne peut être
  fabriquée ni contrôlée sans matière.
- **Traitement et finition FACULTATIFS** : champ vide = normal (beaucoup de
  pièces sont livrées « brut d'usinage ») — **jamais un finding d'audit**.
  Seule une valeur **incompatible avec la matière** (ex. « trempe 60 HRC » ou
  « zincage » sur une pièce en POM) est une anomalie — voir §12.
- Poids vide = [info], pas bloquant.

---

##3. Projection — ISO 5455 / ISO 5456-2

- **ISO 5455** : échelles (1:1,2:1,1:2,1:5…).
- **ISO 5456-2** : représentation des vues en projection **premier angle** ou
  **troisième angle** — le **symbole de projection** dans le cartouche indique
  le système AVANT toute lecture de disposition des vues.
- Europe = premier angle historiquement ; lire le symbole, jamais supposer.
- **Règle atelier** : les plans de cet atelier sont en **premier angle** (européen)
  sauf symbole contraire explicite — ne jamais traiter la disposition en anomalie.
- **Nommage des vues (premier angle)** : une vue placée à **gauche** de la feuille
  montre le côté **droit** de la pièce (« vue de droite ») et inversement — nommer
  par le côté MONTRÉ, pas par la position ; si la vue a un nom (list_drawing_views),
  utiliser ce nom.
- L'échelle du plan (ex. 2:1) s'applique au dessin, pas à la pièce.

---

##4. Cotation — ISO 129-1:2018 (en révision, ed.3 en cours ; ed.2 confirmée 2023)

Présentation des dimensions et tolérances sur plans2D (valable aussi en3D) :

1. **Une seule cote par taille fonctionnelle** — ne jamais répéter la même taille
   dans deux vues (redondance = surcotation ; la cote répétée ne pilote pas).
2. **Cote en parenthèses = cote de référence** (auxiliaire) : elle documente sans
   commander l'usinage — ne pas la compter comme cote pilote dans un audit.
3. Cotes en **chaîne** : la somme des éléments ne doit pas recouvrir une cote
   globale déjà donnée (fermeture de chaîne = candidat à la surcotation).
4. **Lignes d'attache** : la flèche touche l'élément ciblé ; les lignes de
   construction ne se croisent pas inutilement.
5. **Cotes de construction / auxiliaires** : entre parenthèses ou sur ligne fine.
6. Ne pas coter une cote **théoriquement exacte** en boîte (cadre rectangulaire =
   dimension de base GD&T, non tolérée par ISO 2768).
7. Une **cote manquante** = une taille dont l'usinage dépend qui n'apparaît nulle
   part : c'est l'anomalie n°1 d'un plan (checklist §11).

---

##5. Tolérances générales — ISO 2768 (statut : voir encadré)

**Statuts vérifiés (déc. 2026) :**
- **ISO 2768-1:1989** (cotes linéaires/angulaires, classes f/m/c/v) : toujours
  publiée (confirmée 2022), en attente de remplacement par **ISO 2768:2026**
  (éd.2, publiée nov. 2026 — même objet, tables revues).
- **ISO 2768-2:1989** (classes géométriques H/K/L) : **RETIRÉE**, remplacée par
  **ISO 22081:2021** — les classes H/K/L n'existent plus en spécification neuve.
  Un cartouche ancien « ISO 2768-mK » se **lit** telle quelle (m = classe
  linéaire, K = ancienne classe géométrique) mais ne se **reproduit** pas sur un
  plan neuf.
- Une dépassement de tolérance générale n'entraîne pas automatiquement le rebut :
  le rebut ne suit que si la **fonction** de la pièce est altérée.

### Tableau1 — Cotes linéaires (hors arêtes rompues), écarts admissibles en mm

| Cote nominale (mm) | f (fin) | m (moyen) | c (gros) | v (très gros) |
|---|---|---|---|---|
|0,5 à3 | ±0,05 | ±0,1 | ±0,2 | non spécifié |
|>3 à6 | ±0,05 | ±0,1 | ±0,3 | ±0,5 |
|>6 à30 | ±0,1 | ±0,2 | ±0,5 | ±1 |
|>30 à120 | ±0,15 | ±0,3 | ±0,8 | ±1,5 |
|>120 à400 | ±0,2 | ±0,5 | ±1,2 | ±2,5 |
|>400 à1000 | ±0,3 | ±0,8 | ±2 | ±4 |
|>1000 à2000 | ±0,5 | ±1,2 | ±3 | ±6 |
|>2000 à4000 | non spécifié | ±2 | ±4 | ±8 |

Cotes <0,5 mm : écart à indiquer à côté de la cote (la tolérance générale ne
les couvre pas).

### Tableau2 — Rayons extérieurs et hauteurs de chanfrein (arêtes rompues)

| Cote nominale (mm) | f et m | c et v |
|---|---|---|
|0,5 à3 | ±0,2 | ±0,4 |
|>3 à6 | ±0,5 | ±1 |
|>6 | ±1 | ±2 |

### Tableau3 — Cotes angulaires (écart selon le **côté le plus court** de l'angle)

| Côté le plus court (mm) | f et m | c | v |
|---|---|---|---|
|≤10 | ±1° | ±1°30′ | ±3° |
|>10 à50 | ±0°30′ | ±1° | ±2° |
|>50 à120 | ±0°20′ | ±0°30′ | ±1° |
|>120 à400 | ±0°10′ | ±0°15′ | ±0°30′ |
|>400 | ±0°5′ | ±0°10′ | ±0°20′ |

*Sources : ISO 2768-1:1989 (transcription des tables officielles) ; statuts
ISO 2768:2026 / ISO 22081:2021 vérifiés sur iso.org.*

**Ne sont PAS couverts par la tolérance générale** : les cotes entre parenthèses
(auxiliaires), les dimensions de base en boîte (GD&T), les dimensions couvertes
par renvoi à une autre norme de tolérances.

---

##6. Tolérances géométriques (GD&T) — lecture : ISO 1101 / ISO 5459 / ISO 2692

Niveau **lecture de plan** (savoir lire un cadre de tolérance, pas concevoir) :

- **Cadre** : [caractéristique | valeur | datums (A|B|C)] — le symbole précède la
  valeur ; « ⌀ » devant la valeur = zone cylindrique/rondeur.
- **Forme** : planéité ⏥, circularité ○, cylindricity ⌭, droite — sans datum
  (auto-référencée).
- **Orientation** : parallélisme ∥, perpendicularité ⊥, angularity ∠ — avec datum.
- **Position** : ⊕ (position, très courant sur les placages de trous), ⌖ coaxialité/
  concentricité.
- **Battement** : circular ○→ en fait battement circulaire = ↻, total = ↻ avec
  zone ; (symboles : battement circulaire ↻, battement total ↻+zone totale).
- **Datums** : A, B, C… = références d'inspection (ISO 5459) ; **MMC** (⌀Ⓜ) et
  **LMC** (Ⓛ) = bonus de tolérance en position (ISO 2692) — lecture : la tolérance
  peut grossir quand le trou est plus petit que son max.
- Une **dimension de base** (boîte rectangulaire) n'a pas de tolérance propre :
  elle se tolère via le cadre GD&T associé.

---

##7. Filetages — ISO 6410-1:1993 (confirmée 2026) / ISO 261 / ISO 965

**Représentation (vue de côté / coupe) :**
- Filetage **externe** : créneau **épais** = crête ; ligne **fine** = creux.
  Espacement des lignes ≥2× l'épaisseur du trait épais ou0,7 mm (le plus grand).
- **Vue de fond** : racine en cercle fin d'environ **¾ de circonférence**.
- Filetage **interne** (taraudé) : hachures de coupe **jusqu'à la ligne de crête**
  (le trou taraudé est montré pleine matière jusqu'au filet).
- Représentation **simplifiée** autorisée (ISO 6410-3) : un trait fin à mi-pas.

**Désignation :** `M5×0,8` = métrique ISO261, diamètre nominal5, pas0,8.
Filetage **gauche** : marquer **LH** (droite = par défaut, pas besoin de l'écrire).

**Tolérances** : ISO 965 — classes **6H** (interne) / **6g** (externe) = défaut
usuel ; sans indication, ces classes s'appliquent.

**Profondeur** : la cote de profondeur d'un taraudage = longueur de filet **pleine
profondeur**. Si la profondeur n'est pas indiquée, la convention de représentation
est **1,25× la longueur de filet** (perçage de pré-taraudage sous la profondeur
de filet).

**Pratique courante (à distinguer des textes normatifs)** : le perçage avant
taraudage est souvent Ø≈ diamètre nominal − pas (M5×0,8 → Ø4,2) — à confirmer
sur le plan ou la fiche, ce n'est pas une exigence d'ISO 6410.

---

##8. État de surface — ISO 21920-1:2021 (remplace ISO 1302:2002 RETIRÉE)

- **ISO 1302:2002 : retirée** (déc. 2021) — encore très présente sur les plans
  anciens (règle **16 %** par défaut : au plus16 % des mesures peuvent dépasser).
- **ISO 21920-1:2021** (EN : NF EN ISO 21920-1 publiée01/2022) : règle **max**
  par défaut (aucune mesure ne doit dépasser). **La barre au-dessus du symbole**
  distingue la lecture21920 ; sans barre = lecture1302.
- Symbole : check ✓ (V inversé) avec barre horizontale = enlèvement de matière
  exigé ; sans barre horizontale = tout procédé ; barre barrée = enlèvement interdit.
- Indication minimale : symbole + paramètre (**Ra**, Rz…) + valeur en µm.
  Ex. `Ra3,2` = plan d'usinage général (état de surface général du cartouche).
- Exigence d'état de surface à mettre **une seule fois** par surface, de
  préférence sur la vue portant la cote de taille.

---

##9. Perçages, moletage

**Perçages :**
- Passage pour vis sans écrou : **ISO273** (séries fine / moyenne / grosse).
  Exemple usuel : vis **M5 → passage Ø5,5** (série moyenne). Ne jamais inventer
  un diamètre de passage : le plan doit l'indiquer ou la série est précisée.
- Fraisage d'encoches/passes : les cotes de profondeur et de largeur doivent
  être présentes (soublature = cote manquante fréquente).

**Moletage — ISO 13444:2012 (confirmée2024) + DIN82 :**
- Types : **A** = droit, **B** = losange (diametral).
- Désignation sur plan : `ISO 13444 – A p0,8` (type + pas diamétral).
- Pas normalisés :0,4 /0,5 /0,6 /0,8 /1,0 /1,2 /1,6 mm.
- Diamètre coté = **d1 = diamètre extérieur fini** du moletage ; avant moletage
  d = d1 −0,5p (A) ou d1 −0,67p (B).
- Présentation selon **ISO 128-34**, cotation selon **ISO 129-1**.
- **Jamais déduit des hachures de coupe** — si le plan ne porte pas la
  désignation, signaler « moletage non spécifié ».

---

##10. Statuts : normes retirées / en révision (ne pas propager une norme morte)

| Norme citée souvent | Statut réel (déc. 2026) | À faire |
|---|---|---|
| ISO 1302 | **Retirée**2021-12-20 | Lire les plans anciens ; prescrire ISO 21920-1 |
| ISO 2768-2 (H/K/L) | **Retirée** → ISO 22081:2021 | Lire « mK » sur cartouche ancien ; ne pas prescrire K |
| ISO 2768-1 | Publiée, remplacée par **ISO 2768:2026** | Les deux lectures restent valables |
| ISO 129-1:2018 | Publiée (révision ed.3 en cours) | Utiliser telle quelle |
| ISO 6410-1:1993 | Confirmée2024-2026 | Utiliser telle quelle |
| ISO 13444:2012 | Confirmée2024 | Utiliser telle quelle |

---

##11. Checklist d'audit — « le plan suffit-il à fabriquer la pièce ? »

**Cotes manquantes à rechercher systématiquement (ISO129-1) :**
1. **Chaque diamètre Ø** de la pièce (y compris le diamètre extérieur global,
   les collets, les perçages) — une vue en coupe ne donne pas toujours tous les Ø ;
2. longueur/largeur/épaisseur **globales** ;
3. **positions** : cotes linéaires des perçages + **PCB** (cercle de bolt holes)
   pour les placages ;
4. **rayons et chanfreins** (tableau2 §5) ;
5. **filetages avec profondeur** (§7) ;
6. **épaisseurs de paroi** sur pièce de révolution ;
7. **état de surface** des surfaces fonctionnelles (§8) ;
8. **cartouche** : matière renseignée + unités/échelle/norme (§2) — traitement/finition vides = normal (§12) ;
9. sur pièce de révolution : le **diamètre de référence du tournage** et la
   **cote d'ensemble** qui ferme la chaîne.

**Surcotation à rechercher :**
- même taille cotée dans deux vues ; cotes en parenthèses répétées ; chaîne
  fermée (somme de cotes = cote globale déjà donnée) ; cote de référence qui
  double une cote pilote.

**Interprétation visuelle (erreurs classiques du modèle) :**
- hachures45° = coupe, **pas** moletage ;
- axe long-pointillé traversant + symétrie = **tournage**, pas extrusion ;
- lecture du **symbole de projection** avant d'interpréter la disposition (§3).

---

##12. Annexe A — Filetages métriques courants (ISO 261, pas normal)

| Filetage | Pas | Perçage courant (pratique) |
|---|---|---|
| M2 |0,4 | Ø1,6 |
| M2,5 |0,45 | Ø2,05 |
| M3 |0,5 | Ø2,5 |
| M4 |0,7 | Ø3,3 |
| M5 |0,8 | Ø4,2 |
| M6 |1 | Ø5 |
| M8 |1,25 | Ø6,8 |
| M10 |1,5 | Ø8,5 |
| M12 |1,75 | Ø10,2 |
| M16 |2 | Ø14 |
| M20 |2,5 | Ø17,5 |

*Perçage ≈ nominal − pas (pratique courante, pas une exigence ISO6410).
Tolérances de filetage : ISO965 (6H/6g par défaut).*

---

##13. Annexe B — Lexique FR / EN utile au plan

| FR | EN |
|---|---|
| vue en coupe | section view |
| traits cachés | hidden lines |
| ligne de centre / axe | centerline |
| cote de référence | reference dimension |
| cote de base (boîte) | basic dimension |
| tolérance générale | general tolerance |
| taraudage / filetage | threading / screw thread |
| perçage avant taraudage | tap drill |
| moletage | knurling |
| état de surface / rugosité | surface texture / roughness |
| chanfrein / arrondi | chamfer / radius |
| première / troisième angle | first / third angle projection |
| cartouche | title block |
| zone du dessin | drawing zone |
| PCB (perçages) | PCD / bolt circle |

---

### 14. Infos minimales par procédé (vue atelier)

Ce que le plan **doit** donner à l'opérateur, au-delà de la complétude ISO 129-1
générale — c'est le point de vue du rapport d'audit (un manque ici =
**[BLOQUANT]** sauf avis contraire) :

| Procédé | Minimum indispensable sur le plan |
|---|---|
| **Tournage** | Ø de chaque portée (+ classe d'accouplement ex. h6/H7), longueurs entre arrêts, rayons de raccord et gorges, chasse-filets, état de surface des portées fonctionnelles, filetages (pas + profondeur utile + classe), centrets si rectification |
| **Fraisage** | Profondeurs de poches/creux, **rayon d'angle intérieur ≤ rayon de la fraise utilisée**, Ø et profondeur de perçages, positions cotées ou tolérées, repères de référence (datum) |
| **Perçage / taraudage** | Ø de perçage (M5 → Ø5,5 ISO 273), **une profondeur de taraudage pour CHAQUE trou** (cote muette = convention 1,25×d), profondeur totale, forme du fond, taraudage borgne → profondeur utile ≠ profondeur totale |
| **Pliage (tôle)** | Épaisseur, angle plié, **rayon intérieur**, ligne de pliage repérée, sens du pliage, longueur développée si demandée |
| **Découpe laser / jet d'eau** | Contour complet et fermé, épaisseur matière, trous/perçages intégrés au contour, tailles minimales admissibles, marquages si requis ; sur tôle : pièce développée |
| **Toutes opérations** | Matière au cartouche, tolérance générale ISO 2768 + classe, état de surface global ; traitement/finition SEULEMENT si la pièce l'exige (§12) ; zones à usiner après traitement identifiables |

##12. Matières, traitements & hachures (connaissances métier)

> **Règle d'or** : un champ **vide n'est jamais une anomalie** si la pièce n'a pas
> besoin de ce traitement ; une valeur **incompatible avec la matière** l'est.
> Aucun numéro de norme inventé ici → « norme à confirmer » si besoin.

**Motif de hachures selon la matière** (vue en coupe) :
- **Métaux ferreux / inox / alu / cuivreux** : hachures **parallèles à45°** fines.
- **Plastiques (POM, PA, PEEK, PE, PTFE…)** : **croisillons (double45°) = motif
  NORMAL et correct** — ne JAMAIS le signaler comme anomalie sur une pièce
  en plastique.
- Si le motif contredit clairement la matière indiquée → [secondaire] « motif à
  revoir », jamais plus.

**Matières ↔ traitements (compatibilité)** :

| Matière | Traitements possibles | Incompatible (→ anomalie si présent) |
|---|---|---|
| **POM, PA, PEEK** (plastiques) | usinage seul, ébavurage ; éventuellement marquage | **trempe, cémentation, nitruration, zincage/anodisation, rectification après traitement** — un plastique ne se traite pas thermiquement ni par revêtement métallique |
| **Acier / fonte** | trempe, revenu, rectification, cémentation, nitruration, zincage, phosphatage | — |
| **Inox** | trempe (inox martensitique), rectification, passivation | traitements inadaptés au grade à confirmer |
| **Aluminium** | traitements thermiques (T5/T6), anodisation, rectification | zincage sur alu |
| **Laiton, bronze** | rectification, ébavurage | trempe classique d'acier |

- **Champ traitement/finition vide sur le plan = NORMAL** (ex. pièce en POM
  « brut d'usinage ») → jamais de finding.
- Traitement listé mais **impossible pour la matière** (ex. « Trempe 60 HRC » ou
  « Zingage blanc » sur POM) → **[BLOQUANT] incompatibilité matière/traitement**.

## Sources (vérifiées déc. 2026)

- ISO 2768:2026 — iso.org/standard/85741.html · ISO 2768-1:1989 (tables,
  transcription officielle) · ISO 22081:2021 remplace2768-2 (iso.org, statut95.99)
- ISO 129-1:2018 — iso.org/standard/64007.html (confirmée2023, AWI ed.3)
- ISO 6410-1:1993 — confirmée2024-2026 (standards.iteh.ai)
- ISO 1302:2002 retirée → ISO 21920-1:2021 — iso.org/standard/28089.html ;
  NF EN ISO 21920-1 publiée19/01/2022
- ISO 13444:2012 (moletage) — confirmée2024 (standards.iteh.ai, BSI)
- EN ISO 128-2:2020 (lignes) · ISO 5457 / ISO 7200 (formats, cartouche)
- ISO 5455 / ISO 5456-2 (échelles, projection) · ISO 261 / ISO 965 (filetages)
  · ISO 273 (passages) · ISO 1101 / ISO 5459 / ISO 2692 (GD&T)
