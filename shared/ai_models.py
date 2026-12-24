"""Modèles d'IA partagés : un seul endroit à changer quand Groq en retire un."""

# `llama-3.3-70b-versatile` (modèle utilisé par un cycle précédent) a été
# retiré par Groq le 16/08/2026 — revérifié le 15/10/2026 sur
# console.groq.com/docs/deprecations. `openai/gpt-oss-120b` est le modèle de
# remplacement recommandé encore en production (l'autre suggestion,
# `qwen/qwen3.6-27b`, est elle-même dépréciée depuis le 14/09/2026).
GROQ_TEXT_MODEL = "openai/gpt-oss-120b"
