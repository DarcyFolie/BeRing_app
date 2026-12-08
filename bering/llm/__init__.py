"""
La couche des modèles d'IA.

Le reste du code n'importe que `bering.llm.service` (et les types de
`bering.llm.types`) : les fournisseurs (`fournisseurs/`) sont privés. C'est ce
qui garantit que TOUT appel est compté — une garde qu'on contourne en appelant
la couche du dessous n'est pas une garde (leçon de Bhoa ; tests/test_llm.py le
vérifie sur l'arbre des imports).
"""
