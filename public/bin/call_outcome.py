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
    2026-12-08 lot 9 : ce même appel sans tool_after comptait aussi quand le crochet PreToolUse l'avait
    refuse - il n'a jamais agi, et aucune entree ne pouvait le solder. La fin du tour (l'evenement
    "stop") decide : apres elle, un appel jamais rendu n'est pas un geste.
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
    - Un "tool_before" jamais rendu, suivi de l'evenement "stop" (la fin du tour), n'est PAS
      compté : le crochet PreToolUse a refuse l'appel, il n'a rien change (2026-12-08, lot 9).
      Sans "stop", le doute reste : la session a pu etre tuee pendant l'appel.
    - Journal vide ⇒ ensemble vide.
    - Ne lève jamais d'exception sur des dicts sans les clés attendues.
    """
    after_ids: set = set()
    last_before_id: str | None = None
    turn_over = False

    for entry in entries:
        # Accès sécurisé aux clés
        event = entry.get("event")
        call_id = entry.get("id")

        if event == "tool_after" and call_id is not None:
            after_ids.add(call_id)
        elif event == "tool_before" and call_id is not None:
            last_before_id = call_id
            turn_over = False  # a call started after the last "stop": its outcome is still unknown
        elif event == "stop":
            turn_over = True

    # Ajouter le dernier tool_before s'il n'a pas de tool_after et que le tour n'est pas fini
    if last_before_id is not None and last_before_id not in after_ids and not turn_over:
        after_ids.add(last_before_id)

    return after_ids
