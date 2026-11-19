"""Agrégation des 5 sources : brut -> nettoyé -> homogène -> agrégé -> final -> base.

- referentiels.py : listes de valeurs de référence (places, secteurs, pays...)
- regles.py       : règles de nettoyage et d'harmonisation (fonctions pures)
- etapes.py       : la chaîne, une fonction par étape, un fichier par étape
- chargement.py   : écriture idempotente dans PostgreSQL et journal des chargements
"""
