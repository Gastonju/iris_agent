"""Modèles d'IA partagés : un seul endroit à changer quand Groq en retire un."""

# `llama-3.3-70b-versatile` (modèle utilisé par un cycle précédent) a été
# retiré par Groq le 16/08/2026 — revérifié le 15/10/2026 sur
# console.groq.com/docs/deprecations. `openai/gpt-oss-120b` est le modèle de
# remplacement recommandé encore en production (l'autre suggestion,
# `qwen/qwen3.6-27b`, est elle-même dépréciée depuis le 14/09/2026).
GROQ_TEXT_MODEL = "openai/gpt-oss-120b"

# Le seul modèle de Groq qui regarde des images (vérifié le 25/12/2026) : trois par demande au
# plus, environ 2 050 jetons chacune quelle que soit sa taille. Limites à part : 100 demandes et
# 200 000 jetons par jour.
GROQ_VISION_MODEL = "qwen/qwen3.8-27b"
MAX_PICTURES = 3
