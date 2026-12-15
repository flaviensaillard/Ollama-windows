# Ollama + agent d'ingénierie mécanique pour SolidWorks

Ce dépôt accompagne deux étapes :

1. l'installation **propre** d'Ollama sur un PC Windows ;
2. la mise en place d'un **agent local** capable de vous aider sur vos pièces SolidWorks : calculs, conversions d'unités, lecture des propriétés de masse, export STEP et automatisation contrôlée par scripts.

L'agent s'appuie sur un modèle d'IA **local** (aucune clé API, aucune donnée envoyée dans le cloud) et sur un pont COM vers SolidWorks. Il ne remplace ni SolidWorks ni un calcul de conception : il automatise les tâches répétitives et vous fait gagner du temps, mais les résultats critiques restent à vérifier.

## Ce que contient le dépôt

| Élément | Rôle |
|---|---|
| `scripts/Install-Ollama.ps1` | Installation/relecture d'Ollama avec winget ou l'installateur officiel, vérification de l'API, option `OLLAMA_MODELS`. |
| `scripts/Verify-Ollama.ps1` | Contrôle rapide : version, API, modèles installés, processus. |
| `agent/` | Agent Python : boucle modèle/outils, calculatrice, conversions, outils SolidWorks. |
| `agent/ollama_mech_agent/` | Package Python de l'agent. |
| `agent/gui.py` | Point d'entrée de l'interface graphique Tkinter (`python gui.py`) : même agent, sans ligne de commande. |
| `agent/tests/` | Tests unitaires et de bout en bout (sans SolidWorks). |
| `docs/solidworks.md` | Détails du pont COM, limites et checklist de test sur SolidWorks. |

## Démarrage rapide

### 1. Installer Ollama

Dans PowerShell, **depuis la racine du dépôt**, c'est-à-dire le dossier qui contient `README.md`, `scripts\` et `agent\` :

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1
```

> Important : ne lancez pas cette commande depuis `C:\Windows\System32`. Le chemin `.\scripts\...` est relatif au dossier courant : si l'invite de commandes affiche `C:\Windows\System32`, PowerShell cherche `C:\Windows\System32\scripts\Install-Ollama.ps1`, qui n'existe pas.

Le script utilise `winget` s'il est disponible, sinon l'installateur officiel. Il n'exige pas de droits administrateur. Si vous ne voulez pas passer par le dépôt, l'installateur officiel peut aussi être lancé directement :
`irm https://ollama.com/install.ps1 | iex`

Vérifiez ensuite :

```powershell
ollama --version
curl.exe http://127.0.0.1:11434
```

La réponse doit commencer par `Ollama is running`. Sous PowerShell, utilisez `curl.exe` (et non l'alias `curl`, qui est `Invoke-WebRequest`).

### 2. Installer un modèle

Pour un premier essai, un petit modèle suffit :

```powershell
ollama pull qwen3.5:9b
ollama run qwen3.5:9b
```

Choisissez le modèle en fonction de la VRAM de votre carte (section suivante). Le modèle reste installé localement ; il peut être utilisé plusieurs fois sans coût supplémentaire.

### 3. Installer l'agent

Python 3.10 ou plus est nécessaire. Créez un environnement virtuel dédié :

```powershell
cd agent
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Ensuite, lancez l'agent depuis `agent/` :

```powershell
.\.venv\Scripts\python.exe run.py --model qwen3.5:9b
```

Pour une question unique :

```powershell
.\.venv\Scripts\python.exe run.py --model qwen3.5:9b "Inspecte la pièce active dans SolidWorks et donne-moi sa masse, son volume et son centre de masse."
```

Ouvrez SolidWorks et la pièce concernée avant la demande. L'agent vérifie la connexion au démarrage de l'outil SolidWorks ; sans document actif, il le signale clairement.

## 1. Installation propre d'Ollama

### Avant d'installer

- Fermez l'application Ollama si une version antérieure tourne (icône de zone de notification), pour éviter les conflits de fichier.
- Vérifiez l'espace disque : un modèle de 9 milliards de paramètres occupe environ 6 à 7 Go ; un modèle de 27–30 milliards, 18 à 20 Go. Prévoyez 20–30 Go libres pour un premier modèle et ses mises à jour.
- Si vous utilisez un PC pro avec un GPU NVIDIA, vérifiez le pilote (`nvidia-smi`). Ollama embarque ses propres bibliothèques CUDA ; inutile d'installer le CUDA Toolkit complet.

### Installation recommandée

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1
```

Options utiles :

```powershell
# Dossier des modèles sur un autre disque
powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1 -ModelsDir D:\OllamaModels

# Télécharger un modèle dès l'installation
powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1 -Model qwen3.5:9b

# Installer avec le programme d'installation graphique
powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1 -Interactive
```

Le script :

- détecte une version existante et affiche sa version ;
- privilégie `winget install --id Ollama.Ollama -e` (la variante `Ollama.Ollama.Portable` est volontairement évitée) ;
- vérifie la signature Authenticode de l'EXE officiel téléchargé ;
- ajoute `ollama.exe` au PATH de la session ;
- vérifie l'API sur `http://127.0.0.1:11434` ;
- ne supprime jamais les modèles déjà présents.

### Vérification manuelle

Si vous préférez ne pas passer par le script :

1. Téléchargez `OllamaSetup.exe` depuis [ollama.com/download](https://ollama.com/download).
2. Lancez l'installateur. Il installe dans `%LOCALAPPDATA%\Programs\Ollama` et ne demande normalement pas l'administration.
3. Ouvrez un nouveau terminal PowerShell :
   ```powershell
   ollama --version
   ```
4. Testez l'API :
   ```powershell
   Invoke-RestMethod http://127.0.0.1:11434/api/tags
   ```

### Réglages utiles

| Variable | Effet | Recommandation |
|---|---|---|
| `OLLAMA_MODELS` | Dossier de stockage des modèles. | À définir **avant** le premier téléchargement si `C:` est plein. |
| `OLLAMA_HOST` | Adresse d'écoute du serveur. | Laissez la valeur par défaut (`127.0.0.1:11434`). Mettre `0.0.0.0:11434` expose Ollama au réseau : à réserver à un réseau de confiance, avec pare-feu. |
| `OLLAMA_CONTEXT_LENGTH` | Contexte par défaut du serveur. | L'agent peut aussi régler `num_ctx` par requête (`--num-ctx`). Un contexte plus grand consomme de la VRAM. |
| `OLLAMA_KEEP_ALIVE` | Durée pendant laquelle le modèle reste chargé. | Utile pour les séquences d'outils ; valeur par défaut suffisante la plupart du temps. |

Après modification de `OLLAMA_MODELS`, quittez Ollama puis relancez-le : le service lit cette variable au démarrage.

### Désinstallation / réinstallation

Utilisez **Paramètres → Applications → Applications installées → Ollama → Désinstaller**, ou `winget uninstall --id Ollama.Ollama -e`. L'installateur ne supprime pas les modèles si `OLLAMA_MODELS` a été déplacé : supprimez alors le dossier de modèles manuellement si vous souhaitez récupérer l'espace.

## 2. Choisir le modèle

Le modèle doit être assez petit pour tenir dans la VRAM (ou, en secours, dans la RAM) et assez bon pour le raisonnement et le code. Les tailles ci-dessous sont des ordres de grandeur en quantification courante (Q4) ; la VRAM réellement disponible diminue avec le contexte et les autres applications.

| VRAM indicative | Modèle | Taille | Usage |
|---|---|---|---|
| 4 Go | `gemma3:4b` | ~3 Go | Reste entièrement sur le GPU avec de la place pour le contexte ; raisonnement plus limité. |
| 4–8 Go | `qwen2.5:7b` | ~4,1 Go | Le plus gros modèle confortable ; il charge en grande partie sur le GPU et le reste en RAM. |
| 8–12 Go | `qwen3.5:9b` | ~6,6 Go | Bon compromis généraliste ; outils et génération de scripts ; point de départ recommandé. |
| 12–16 Go | `gpt-oss:20b` | ~14 Go | Raisonnement et appels d'outils solides ; à essayer si 16 Go libres. |
| 16–24 Go | `devstral-small-2` | ~15 Go | Codage/agents, licence Apache 2.0 ; bon choix si vous voulez un modèle dédié au code. |
| 24 Go | `qwen3-coder:30b` | ~19 Go | Modèle MoE (rapide malgré sa taille), très bon pour générer du code d'API/macro. |
| 24 Go | `qwen3.8:27b` | ~18 Go | Meilleure qualité générale dans cette gamme ; bon pour les raisonnements longs. |
| 32 Go+ | `qwen3.6:35b` | ~23 Go | Agents longs et documents volumineux ; à réserver aux configurations généreuses. |

Quelques repères :

> « Gratuit » signifie ici sans frais d'API : le modèle est téléchargé et exécuté localement. Les licences des modèles ouverts peuvent comporter des conditions (usage commercial, redistribution) : vérifiez la fiche du modèle et les règles de votre entreprise avant une diffusion interne.

- **4 Go de VRAM** : restez sur un 4–7 B. Au-delà, Ollama bascule une partie du modèle en RAM : cela fonctionne, mais le débit chute fortement et l'agent devient pénible en conversation.
- **8 Go de VRAM** : restez sur un 7–9 B ; un modèle plus gros passera en RAM et sera beaucoup plus lent.
- **16 Go** : un 9–14 B confortable ; commencez par `qwen3.5:9b`, puis essayez `gpt-oss:20b` ou `devstral-small-2`.
- **24 Go** : `qwen3.8:27b` ou `qwen3-coder:30b` ; c'est le seuil où le modèle reste majoritairement sur GPU avec un contexte raisonnable.
- **32 Go ou plus** : les modèles MoE de 35–40 B deviennent intéressants.

Vérifiez l'affectation mémoire :

```powershell
ollama ps
```

La colonne `PROCESSOR` indique la part du modèle sur le GPU. Si elle reste à `0% GPU` ou si elle bascule en CPU, le modèle est trop gros pour votre VRAM.

### Contexte

Ollama utilise par défaut un contexte de 4 096 tokens sous 24 Go de VRAM, 32 768 tokens entre 24 et 48 Go, et 256 000 tokens au-delà. Pour un agent qui manipule plusieurs échanges et des sorties de code, un contexte plus large aide. L'agent demande `num_ctx=32768` par défaut ; ajustez :

```powershell
python run.py --model qwen3.5:9b --num-ctx 16384
```

Un contexte de 32 000–64 000 tokens peut consommer plusieurs gigaoctets supplémentaires de VRAM. Si le modèle commence à être partiellement exécuté sur CPU, réduisez le contexte ou choisissez un modèle plus petit. Sur une carte de 4 Go, partez par exemple de `--num-ctx 8192` : le contexte par défaut de l'agent (32 768 tokens) n'y tiendrait pas.

## 3. L'agent

### Principe

L'agent suit une boucle simple :

```
utilisateur → CLI → modèle Ollama
                    ↑        ↓
              résultats ← outils (calcul, unités, SolidWorks)
```

Le modèle ne "voit" pas SolidWorks directement. Il peut appeler des outils ; le code Python exécute l'appel, puis renvoie un résultat JSON au modèle. Cela permet de :

- éviter que le modèle invente une masse ou un volume ;
- imposer une confirmation avant toute modification ;
- conserver un journal lisible des opérations.

Une interface graphique optionnelle (`agent\gui.py`) présente le même agent dans une fenêtre, avec le même journal, la même confirmation avant script et la même garde-fou lecture seule.

### Outils disponibles

| Outil | Fonction | Effet sur le système |
|---|---|---|
| `calculator` | Évalue une expression arithmétique. | Aucun. |
| `unit_convert` | Convertit mm/cm/m/in, kg/g/t/lb, N/kN/kgf/lbf, Pa/MPa/bar/psi, N·m/N·mm/kgf·m, etc. | Aucun. |
| `sw_status` | Vérifie la connexion à SolidWorks et sa version. | Lecture. |
| `sw_list_documents` | Liste les documents ouverts. | Lecture. |
| `sw_open_document` | Ouvre une pièce ou un assemblage **en lecture seule**. | Lecture. |
| `sw_inspect_document` | Masse, volume, surface, densité, centre de masse, moments principaux. | Lecture. |
| `sw_export_step` | Exporte une pièce/assemblage en STEP. | Écrit un fichier ; le document source n'est pas modifié. |
| `sw_run_script` | Exécute un script VBScript dans SolidWorks. | **Peut modifier le document.** Confirmation explicite obligatoire. |
| `read_file` / `write_file` | Lecture/écriture de fichiers texte dans `agent/work`. | Écrit uniquement dans cet espace. |

Le pont SolidWorks est décrit en détail dans [`docs/solidworks.md`](docs/solidworks.md).

### Exemples de demandes

- « Inspecte la pièce active : masse, volume, centre de masse, et dis-moi si la masse est cohérente avec le matériau. »
- « Calcule l'épaisseur d'un tube sous pression interne de 8 bar ; donne la formule et vérifie l'ordre de grandeur. » (l'agent posera les questions nécessaires : diamètre, matériau, tolérance).
- « Génère un script VBScript qui exporte toutes les vues de la feuille de montage en PDF. » (présentation puis confirmation avant exécution).
- « Convertit 1 250 kgf·cm en N·m. » (l'outil `unit_convert` est utilisé).
- « Résume les hypothèses et les points à vérifier avant de lancer l'analyse. »

Le modèle ne doit pas remplacer vos calculs : demandez-lui explicitement les hypothèses, les formules et les unités.

### Sécurité

- **Lecture seule par défaut** : `sw_open_document` ouvre en lecture seule ; `sw_inspect_document` ne modifie pas le document.
- **Confirmation pour les scripts** : `sw_run_script` ne fait rien sans confirmation. La CLI affiche le script, puis demande « Exécuter ce script dans SolidWorks ? ». Le mode `--dry-run` empêche l'exécution des outils modifiants ; `--yes` lève cette confirmation (à n'utiliser que dans un cadre maîtrisé).
- **Sauvegarde** : avant de valider un script de modification, sauvegardez le document ou testez sur une copie. SolidWorks peut demander une reconstruction ; vérifiez le résultat.
- **Script bloqué par SolidWorks** : l'exécution de scripts est soumise aux paramètres de sécurité de SolidWorks. Un administrateur réseau peut les restreindre ; dans ce cas, l'outil renvoie une erreur explicite.
- **Modèle local** : par défaut, l'API n'écoute que sur `127.0.0.1`. Ne laissez pas `OLLAMA_HOST=0.0.0.0` exposée sur un réseau non maîtrisé.
- **Qualité des réponses** : le modèle peut se tromper sur une norme, une valeur de matière ou un calcul. Les calculs porteurs, les pièces de sécurité et les dimensions finales doivent être vérifiés.

## 4. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| `Le chemin .\scripts\Install-Ollama.ps1 n'existe pas` | PowerShell est ouvert dans un autre dossier (par exemple `C:\Windows\System32`). | Ouvrez le dossier du dépôt dans l'Explorateur, cliquez sur la barre d'adresse, tapez `powershell` puis Entrée ; ou faites d'abord `cd "C:\chemin\vers\Ollama-windows"`. |
| `ollama` n'est pas reconnu | Terminal ouvert avant l'installation, ou PATH non mis à jour. | Fermez et rouvrez le terminal ; vérifiez `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`. |
| `connection refused` sur `11434` | Ollama n'est pas démarré. | Lancez Ollama depuis l'écran Démarrer, ou `ollama serve` dans un terminal. |
| HTTP 400 avec mention « outils » | Le modèle ne prend pas en charge le tool calling. | Choisissez un modèle récent marqué « tools » (`qwen3.5:9b`, `qwen3-coder:30b`, etc.) ; vérifiez avec `ollama show`. |
| Réponse lente, GPU à 0 % | Modèle trop gros ou contexte trop large. | `ollama ps` ; réduisez le modèle, le contexte, ou fermez d'autres applications. |
| `pywin32` introuvable | Dépendance Windows absente. | Dans l'environnement virtuel : `pip install -r requirements.txt`. |
| `Impossible de créer l'objet de masse (IMassProperty)` | Document de dessin actif, ou version n'exposant pas `CreateMassProperty`. | Activez une pièce ou un assemblage (`sw_list_documents`), puis vérifiez `sw_status` : `capabilities.mass_properties` indique si l'API est disponible. |
| `sw_status` échoue sur `GetFirstDocument` | La version installée n'expose pas l'API d'énumération des documents. | Pas d'action nécessaire : l'outil se replie sur le document actif. La variable `capabilities.document_enumeration` de `sw_status` le signale. |
| SolidWorks ne se connecte pas | SolidWorks fermé, Python 32 bits, ou droits différents. | Lancez SolidWorks ; utilisez Python 64 bits ; exécutez les deux avec le même niveau d'accès. |
| `RunScript` refusé | Paramètres de sécurité des macros. | Vérifiez les options de confiance de SolidWorks ; testez un script minimal. |
| `11434` déjà utilisé | Deux instances Ollama. | Fermez l'instance en double ; `netstat -ano | findstr :11434`. |
| Modèle trop volumineux | Espace disque insuffisant. | Vérifiez `OLLAMA_MODELS` ; supprimez un modèle avec `ollama rm <nom>`. |

## 5. Limites et bonnes pratiques

- Le pont SolidWorks est **Windows + SolidWorks + pywin32**. Il n'est pas testé sur toutes les versions de SolidWorks ; les noms d'API utilisés sont stables, mais les comportements peuvent varier. Testez d'abord sur une copie.
- L'export STEP ne conserve pas la géométrie paramétrique ni l'historique de fonctionnalités : STEP est un format neutre de géométrie. Pour un échange avec un partenaire, préférez STEP AP214/AP242 selon les besoins ; le profil dépend des options de SolidWorks.
- Les propriétés de masse dépendent du matériau attribué. Si aucune densité n'est définie, SolidWorks peut utiliser 1 000 kg/m³ par défaut : l'agent le signale dans le rapport.
- Les assemblages lourds : les composants légers ou non chargés peuvent être absents de la masse calculée. Résolvez les composants légers dans SolidWorks si nécessaire.
- Un agent local ne remplace pas une revue de conception, un calcul de résistance ou une validation de conformité.

## Structure du dépôt

```
Ollama-windows/
├── README.md
├── scripts/
│   ├── Install-Ollama.ps1
│   └── Verify-Ollama.ps1
├── agent/
│   ├── run.py
│   ├── requirements.txt
│   ├── ollama_mech_agent/
│   └── tests/
├── docs/
│   └── solidworks.md
└── .gitignore
```
