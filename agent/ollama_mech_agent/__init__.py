"""Agent local d'aide à l'ingénierie mécanique, alimenté par Ollama.

L'agent combine un modèle local (via l'API Ollama) avec des outils de calcul,
de conversion d'unités et une passerelle COM vers SolidWorks. Le tout s'exécute
sur la machine de l'utilisateur ; aucune donnée n'est envoyée vers un service
externe.
"""

__version__ = "0.1.0"
