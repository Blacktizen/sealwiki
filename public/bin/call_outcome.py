"""
NAME
    public.bin.call_outcome

READS
    (nothing)

WRITES
    (nothing)

PITFALLS
    2026-12-03 un appel sans tool_after était ignoré : un commit suivi d'un échec ou d'une session tuée
    disparaissait de R1
"""

from __future__ import annotations


def finished_ids(entries: list[dict]) -> set:
    """
    Retourne l'ensemble des identifiants d'appels d'outils qui ont pu agir.

    Règles :
    - Tout "id" présent dans un événement "tool_after" est inclus.
    - L'"id" du *dernier* événement "tool_before" du journal est inclus
      s'il n'a pas de "tool_after" correspondant (session tuée pendant l'appel).
    - Un "tool_before" sans "tool_after" qui n'est PAS le dernier "tool_before"
      (refusé avant exécution, d'autres appels ont suivi) n'est PAS compté.
    - Journal vide ⇒ ensemble vide.
    - Ne lève jamais d'exception sur des dicts sans les clés attendues.
    """
    after_ids: set = set()
    last_before_id: str | None = None

    for entry in entries:
        # Accès sécurisé aux clés
        event = entry.get("event")
        call_id = entry.get("id")

        if event == "tool_after" and call_id is not None:
            after_ids.add(call_id)
        elif event == "tool_before" and call_id is not None:
            last_before_id = call_id

    # Ajouter le dernier tool_before s'il n'a pas de tool_after
    if last_before_id is not None and last_before_id not in after_ids:
        after_ids.add(last_before_id)

    return after_ids
