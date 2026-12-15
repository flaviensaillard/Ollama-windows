# Agent mécanique local

Ce dossier contient un agent Python qui utilise Ollama comme moteur de raisonnement et une petite bibliothèque d'outils pour répondre à des questions d'ingénierie mécanique.

Le point important : **le modèle ne touche jamais directement à SolidWorks**. Il propose un appel d'outil ; le code Python l'exécute, puis renvoie un résultat structuré au modèle. C'est ce qui permet d'imposer la lecture seule, de journaliser les actions et de demander une confirmation avant une modification.

## Installation

Depuis la racine du dépôt :

```powershell
cd agent
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` installe `requests` et, sous Windows, `pywin32` (nécessaire au pont COM). Sur Linux/macOS, l'agent fonctionne pour les calculs et les conversions ; les outils `sw_*` renvoient une erreur explicite.

## Utilisation

### Mode interactif

```powershell
.\.venv\Scripts\python.exe run.py --model qwen3.5:9b
```

Commandes disponibles :

| Commande | Effet |
|---|---|
| `/help` | Aide. |
| `/quit` | Quitte. |
| `/clear` | Réinitialise l'historique de conversation (le prompt système reste). |
| `/model [nom]` | Affiche ou change le modèle. |
| `/models` | Liste les modèles installés et leurs capacités (`tools` ou non). |
| `/tools` | Liste les outils exposés. |

### Interface graphique

```powershell
.\.venv\Scripts\python.exe gui.py
```

`agent/gui.py` est un lanceur qui appelle le module `ollama_mech_agent/gui.py`. La fenêtre propose :

- un journal de l'échange, avec les appels d'outils et leurs résultats codés par couleur (les erreurs en rouge) ;
- un champ de saisie ; l'envoi est désactivé pendant le traitement, qui tourne en arrière-plan ;
- une confirmation écran par écran avant tout script VBScript, avec aperçu du script (même garantie que la CLI) ;
- une option « Mode lecture seule » équivalente à `--dry-run` ;
- le choix du modèle dans un menu (liste rafraîchie au démarrage) et un champ « Contexte » pour ajuster `num_ctx` sans ligne de commande — utile sur un petit GPU, où 8 192 est un bon point de départ ;
- un bouton « Nouvelle conversation » équivalent à `/clear`.

Tkinter fait partie de l'installateur Python standard sous Windows ; si la fenêtre ne démarre pas, Python a été installé sans le composant tcl/tk. Le message indiqué le dit, et la CLI reste utilisable.

`start-gui.bat`, dans le dossier `agent\`, fait la même chose en un double-clic : il vérifie que `.venv` existe, lance l'interface, et garde la fenêtre de console ouverte si une erreur se produit.

### Mode une seule question

```powershell
.\.venv\Scripts\python.exe run.py --model qwen3.5:9b "Combien font 6 × 7 ?"
```

Le prompt est positionnel. Pour un script, la sortie est normalisée (sans bannière avec `--no-banner`).

### Options utiles

| Option | Effet |
|---|---|
| `--model` | Choisit le modèle. |
| `--host` | Adresse du serveur Ollama (défaut `http://127.0.0.1:11434`). |
| `--temperature` | Température de génération (0 à 2 ; 0,2 par défaut). |
| `--num-ctx` | Taille du contexte par requête (32 768 par défaut). |
| `--max-steps` | Nombre maximal d'appels d'outils avant arrêt (12 par défaut). |
| `--timeout` | Timeout d'une requête, en secondes (600 par défaut). |
| `--workspace` | Dossier de travail ; par défaut `agent/work`. |
| `--dry-run` | Affiche les appels d'outils mais n'exécute pas ceux qui modifient l'état (ouverture de document, export, script, écriture). Les calculs et conversions restent exécutés. |
| `--yes` | Accepte automatiquement les scripts SolidWorks. À réserver aux essais contrôlés. |
| `--list-models` | Liste les modèles installés dans Ollama. |
| `--version` | Version de l'agent. |
| `--no-banner` | Supprime l'en-tête. |

Variables d'environnement :

- `OLLAMA_HOST` : adresse du serveur (si elle vaut `0.0.0.0`, l'agent utilise `127.0.0.1` en client).
- `MECH_AGENT_MODEL` : modèle par défaut.
- `MECH_AGENT_TEMPERATURE`, `MECH_AGENT_NUM_CTX`, `MECH_AGENT_MAX_STEPS`, `MECH_AGENT_TIMEOUT`, `MECH_AGENT_KEEP_ALIVE` : réglages équivalents aux options.
- `MECH_AGENT_WORKSPACE` : dossier de travail.

## Les outils SolidWorks

| Outil | Usage | Précautions |
|---|---|---|
| `sw_status` | Vérifier que SolidWorks est joignable. | Relance une session si nécessaire. |
| `sw_list_documents` | Voir les documents ouverts. | Lecture seule. |
| `sw_open_document` | Ouvrir une pièce/assemblage. | **Lecture seule** ; le document n'est pas modifié. |
| `sw_inspect_document` | Masse, volume, surface, densité, centre de masse, moments principaux. | Le résultat dépend des matériaux attribués ; un avertissement est ajouté si la densité vaut 1 000 kg/m³ par défaut. |
| `sw_export_step` | Exporter en STEP. | Utilise la configuration active ; STEP ne contient pas l'historique de fonctionnalités. |
| `sw_run_script` | Exécuter un VBScript. | **Confirmation obligatoire.** Le script peut modifier ou fermer des documents. |

### Confirmation d'un script

Le flux prévu est :

1. l'agent appelle `sw_run_script` avec le script et une description ;
2. l'outil renvoie `status: confirmation_required` sans rien exécuter ;
3. la CLI affiche le script, puis demande l'accord ;
4. après accord, le script est écrit dans `agent/work/scripts/` puis transmis à SolidWorks via `RunScript`.

La confirmation est aussi refusée si l'utilisateur répond autre chose que `o`, `oui`, `y` ou `yes`. Le script n'est pas exécuté avant cet accord.

### Mode essai

`--dry-run` affiche les appels et renvoie un statut `not_executed` pour les outils modifiants. C'est utile pour vérifier ce que le modèle ferait avant d'autoriser une action.

## Étendre l'agent

Un outil se compose de :

1. un handler dans `ollama_mech_agent/tools.py` ;
2. un schéma JSON exposé au modèle dans `TOOL_SCHEMAS` ;
3. l'enregistrement dans `TOOL_HANDLERS`.

Exemple de principe :

```python
def _my_tool(arguments, context):
    return {"ok": True, "value": ...}

TOOL_HANDLERS["my_tool"] = _my_tool
```

Ajoutez ensuite le schéma correspondant dans `TOOL_SCHEMAS`. Le handler doit renvoyer un dictionnaire JSON-serialisable et ne pas laisser une exception remonter : `execute_tool` encapsule les erreurs, mais un `{"ok": False, "error": ...}` explicite est plus lisible pour le modèle.

## Tests

```powershell
cd agent
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Les tests couvrent la calculatrice, les conversions, le confinement des fichiers, la boucle agent, le client HTTP (avec un faux serveur) et l'interface graphique (présentation des appels, mécanisme de confirmation). La fenêtre Tkinter elle-même n'est pas ouverte en test, faute d'écran. Le pont SolidWorks n'est pas exécutable dans l'environnement de test Linux ; son comportement doit être validé sur une machine Windows avec SolidWorks, idéalement sur une copie de document.

## Dépannage

- **`Impossible de joindre Ollama`** : le service n'est pas démarré. Lancez Ollama, puis vérifiez `curl.exe http://127.0.0.1:11434`.
- **HTTP 400 / « outils »** : le modèle ne prend pas en charge le tool calling. Choisissez un modèle récent marqué `tools`.
- **Le modèle répète un outil en boucle** : augmentez `--max-steps` avec prudence, ou reformulez la demande ; l'agent s'arrête après 12 étapes par défaut.
- **SolidWorks injoignable** : vérifiez que SolidWorks tourne, que Python est 64 bits et que les deux processus ont le même niveau de droits.
- **`sw_status` ne compte qu'un document alors que plusieurs sont ouverts** : l'API d'énumération (`GetFirstDocument`) n'est pas exposée par cette version ; l'agent se limite au document actif, qui est bien celui qui est affiché.
- **Script refusé** : les paramètres de sécurité de SolidWorks peuvent bloquer `RunScript`. Testez d'abord un script minimal qui affiche un message.
- **La fenêtre Tkinter ne démarre pas** : Python a été installé sans le composant tcl/tk. Réinstallez Python en cochant cette option, ou utilisez `run.py` en ligne de commande.
- **Les documents ouverts ne sont pas vus** : lancez `probe_sw.py` (`.\.venv\Scripts\python.exe probe_sw.py`). Il indique quelles méthodes COM existent réellement (`ActiveDoc`, `GetFirstDocument`, `GetOpenDocSpec`, `OpenDoc6`…) et ce qu'elles renvoient ; c'est l'instrument de diagnostic pour adapter le pont à une version donnée de SolidWorks.
