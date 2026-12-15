# Pont SolidWorks

Cette page décrit ce que fait l'agent côté SolidWorks, ce qu'il ne fait pas, et les points à vérifier sur votre machine.

## Prérequis

- Windows 10/11 64 bits.
- SolidWorks installé, avec la licence et le module nécessaires.
- Python 64 bits (le Python 32 bits ne peut pas contrôler une application 64 bits via COM).
- `pywin32` installé dans l'environnement virtuel :
  ```powershell
  .\.venv\Scripts\python.exe -m pip install pywin32
  ```
- SolidWorks lancé (au moins une session ouverte). Le pont peut lancer une session si nécessaire, mais il est plus simple de l'ouvrir vous-même.

## Connexion

Le pont utilise `win32com.client` :

1. il tente d'abord `GetActiveObject("SldWorks.Application")` pour se rattacher à la session existante ;
2. sinon, il lance `Dispatch("SldWorks.Application")` ;
3. il vérifie la propriété `RevisionNumber` pour confirmer que la session répond.

Un seul client COM pilote une session à la fois. Évitez d'exécuter en parallèle plusieurs scripts Python qui utilisent le même SolidWorks ; les appels COM peuvent se bloquer ou se chevaucher.

## Ouverture de documents

`sw_open_document` utilise `GetOpenDocSpec` puis `OpenDoc7` avec :

- `DocumentType` déduit de l'extension (`.sldprt`, `.sldasm`, `.slddrw`) ;
- `ReadOnly = True` ;
- `Silent = True`.

L'ouverture est donc **en lecture seule**. C'est un choix de sécurité : l'agent peut inspecter et exporter sans modifier le document. Si vous avez déjà ouvert le fichier en modification, SolidWorks peut renvoyer l'instance existante ; dans ce cas, le document n'est pas forcément en lecture seule, mais l'agent ne le modifie pas via cet outil.

## Propriétés de masse

`sw_inspect_document` utilise `IMassProperty` via `CreateMassProperty()` :

- la création est tentée d'abord sur `IModelDocExtension` (`document.Extension`), puis en repli sur `IModelDoc2` (`document.CreateMassProperty()`), car certaines versions n'exposent l'une des deux ;
- `UseSystemUnits = True` demande les unités MKS (m, kg, m², kg·m²) ;
- `Volume`, `SurfaceArea`, `Mass`, `Density` et `CenterOfMass` sont lus ;
- `PrincipleMomentsOfInertia` fournit les trois moments principaux.

Le résultat est converti pour l'affichage : volume en mm³ et cm³, masse en kg et en g, surface en mm², centre de masse en mm, moments en kg·m² et kg·mm².

Points de vigilance :

- **Densité par défaut.** Si aucun matériau n'est attribué, SolidWorks peut utiliser 1 000 kg/m³ (eau). L'outil ajoute un avertissement dans ce cas.
- **Composants légers.** Pour un assemblage, les composants en mode léger ou non chargés peuvent ne pas contribuer à la masse. L'outil signale ce risque ; résolvez les composants légers dans SolidWorks si nécessaire.
- **État non reconstruit.** Si le document contient des modifications non reconstruites, les propriétés de masse peuvent être obsolètes. Reconstruisez la pièce dans SolidWorks avant une mesure critique.
- **Unité du document.** L'API renvoie des valeurs métriques ; les conversions internes de l'outil évitent de dépendre des unités affichées dans l'interface.
- **Document de dessin.** Un dessin n'a pas de propriétés de masse : l'outil le refuse explicitement et demande d'activer une pièce ou un assemblage.

## Ouverture de documents

`sw_open_document` utilise d'abord `GetOpenDocSpec` puis `OpenDoc7`, en lecture seule. Si la version installée n'expose pas `GetOpenDocSpec` — c'est le cas constaté ici — l'outil se replie sur `OpenDoc6`, qui reprend le chemin et les options de lecture seule/silencieux. Le document est ensuite repris via `ActiveDoc`. Si les deux voies échouent, l'erreur signale les deux causes distinctes.

## Export STEP

`sw_export_step` utilise `SaveAs2` avec une extension `.step` ou `.stp`. SolidWorks déduit le format de l'extension ; l'export utilise la configuration active et l'état de chargement courant.

Le document source n'est pas modifié. En revanche :

- les composants légers ou non chargés peuvent être absents ;
- STEP ne contient pas la géométrie paramétrique ni l'historique de croquis/features ;
- le profil STEP (AP203/AP214/AP242) dépend des préférences de SolidWorks, pas d'un paramètre de l'outil.

Le fichier est écrit dans le dossier indiqué par l'agent, ou dans `agent/work/exports/`. Un fichier existant n'est jamais écrasé sans `overwrite=true`.

## Exécution de scripts

`sw_run_script` utilise `RunScript` de SolidWorks. Le fichier doit contenir du VBScript (ou du JScript) valide, avec `Application.SldWorks` pour accéder à l'application :

```vbscript
Dim swApp, swModel
Set swApp = Application.SldWorks
Set swModel = swApp.ActiveDoc
' ... opérations ...
```

`RunScript` ne renvoie pas de code de sortie : l'absence d'exception ne prouve pas que l'opération a produit l'effet attendu. Vérifiez visuellement le document ou écrivez un rapport depuis le script.

Le script est affiché avant exécution. La CLI demande une confirmation explicite. Le mode `--yes` lève cette confirmation ; à n'utiliser que dans un cadre maîtrisé.

### Sécurité

- Un script peut renommer, supprimer, enregistrer ou fermer des documents. Sauvegardez avant.
- Les paramètres de sécurité de SolidWorks peuvent bloquer `RunScript`. Un administrateur réseau peut les imposer ; dans ce cas, l'outil renvoie une erreur.
- Ne désactivez pas la vérification des macros pour « faire fonctionner » un script inconnu. Testez d'abord sur une copie.

## Limites

- Le pont est **synchrone** : une opération longue (ouverture d'un gros assemblage, export STEP, script) bloque la session de l'agent jusqu'à la fin.
- Les boîtes de dialogue de SolidWorks (écrasement, reconstruction, erreur) peuvent bloquer l'appel. Fermez les fenêtres de dialogue avant une opération automatisée.
- Les versions très anciennes de SolidWorks, ou certaines configurations particulières, peuvent ne pas exposer certaines propriétés (`CreateMassProperty`, `SaveAs2`). L'outil renvoie alors une erreur explicite ; les API utilisées sont stables depuis de nombreuses années, mais les comportements précis peuvent varier.
- En cas d'échec sur les propriétés de masse, le message d'erreur liste les appels tentés (`Extension.CreateMassProperty`, puis `document.CreateMassProperty`) avec l'erreur COM sous-jacente. Le même diagnostic est disponible via `sw_status`, qui renvoie `capabilities.mass_properties` et le type du document actif.
- **Choix de l'instance.** Plusieurs instances de SolidWorks peuvent être enregistrées dans le registre COM ; le proxy par défaut peut pointer sur une instance vide. Quand `ActiveDoc` est `None`, le pont parcourt alors les objets COM enregistrés (`GetRunningObjectTable`) et retient la première instance possédant un document actif.
- **Énumération des documents.** Si la version installée n'expose pas `GetFirstDocument` (cela s'est produit avec une installation récente), `sw_list_documents` et `sw_status` se replient sur le document actif et signalent `capabilities.document_enumeration: false`. L'inspection, l'export et les scripts, eux, n'ont pas besoin de cette énumération : ils s'appuient sur `ActiveDoc`.
- Le pont ne fait pas de sauvegarde automatique. C'est à l'utilisateur de sauvegarder avant une modification.

## Checklist de première utilisation

1. Ouvrez SolidWorks et une pièce simple.
2. Lancez l'agent et demandez : « Vérifie la connexion à SolidWorks. »
3. Demandez : « Inspecte la pièce active et donne masse, volume et centre de masse. » Comparez avec la boîte de dialogue Évaluer → Propriétés de masse.
4. Demandez un export STEP dans un dossier de test ; ouvrez le fichier avec un visualiseur ou le client destinataire.
5. Si vous testez un script de modification, faites-le sur une **copie** du document, puis vérifiez la reconstruction et sauvegardez.
