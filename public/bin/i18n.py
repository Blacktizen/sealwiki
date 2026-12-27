#!/usr/bin/env python3
"""i18n.py - language of what sealwiki shows the user: English by default, French when asked or when the system is French.
Internal logic and journal stay unchanged: only the text printed to the user (and to the assistant) is translated."""
import io
import json
import os
import re
import subprocess
import sys


# Fragments, French -> English. Longest first at use time. Only text shown to people; never journal content.
TABLE = {
    # 2026-12-08 (lot 6) : le bandeau porte le nom de l'outil — fragments du bandeau neuf.
    "branché": "on",
    "mémoire": "memory",
    # 2026-12-10 (lot 37) : le bandeau dit à un débutant que la clôture enregistre la session.
    "le vault ne se met à jour qu'à la clôture (close --seal).": "the vault is only updated at the close (close --seal).",
    "copie installée différente de la source : ": "installed copy differs from the source: ",
    " fichier(s), ex. ": " file(s), e.g. ",
    "augmenter la version dans .claude-plugin/plugin.json et marketplace.json, puis : ": "raise the version in .claude-plugin/plugin.json and marketplace.json, then: ",
    "(CLAUDE_CONFIG_DIR=<dossier> pour chaque dossier de config)": "(CLAUDE_CONFIG_DIR=<folder> for each config folder)",
    "dossier ~/.frugalflow": "folder ~/.frugalflow",
    "voir docs/INSTALL.md (inscription) : retirer chaque reste ; settings.json et CLAUDE.md appartiennent à l'utilisateur, sealwiki ne les modifie pas": "see docs/INSTALL.md (registration): remove each leftover; settings.json and CLAUDE.md belong to the user, sealwiki does not change them",
    ", puis la même commande avec close --seal": ", then the same command with close --seal",
    # 2026-12-10 (lot 40) : le message de cloture cite la forme avec --session.
    " --session ID (ID : la session qu'on cl\\u00f4ture)": " --session ID (ID: the session being closed)",
    # 2026-12-10 (lot 43) : le message R1 dit que l'entree de journal est la memoire du projet, toujours permise.
    "l'entr\\u00e9e de journal est la m\\u00e9moire de ce projet : elle est toujours permise, m\\u00eame quand le vault est hors du dossier ou qu'\\u00e9crire ailleurs est interdit.": "The journal entry is this project's memory: it is always allowed, even when the vault is outside the folder or writes elsewhere are forbidden.",
    # 2026-12-17 : l'accueil en deux lignes.
    " branché ✅": " is on ✅",
    "➡️ « clôture » pour enregistrer dans la mémoire du projet": "➡️ say “close” to save to the project memory",
    "➡️ nouveau projet : sa mémoire se crée toute seule ; s'il fait partie d'un autre, dites « rattache-le à » et son nom": "➡️ new project: its memory creates itself; if it is part of another one, say “attach it to” and its name",
    "➡️ nouveau projet : sa mémoire se crée toute seule, dites « clôture » pour y enregistrer": "➡️ new project: its memory creates itself, say “close” to save to it",
    "Avec l'utilisateur, parle simplement de « la mémoire du projet » : pas de hook, de journal, de sceau ": "With the user, simply speak of “the project memory”: no hook, log, seal ",
    "ni de nombre de fichiers, sauf s'il le demande. La mémoire (vault/) est personnelle : ": "or file count, unless they ask. The memory (vault/) is personal: ",
    "elle reste sur cet ordinateur, jamais dans git ni sur GitHub.": "it stays on this computer, never in git nor on GitHub.",
    "(clôture, close, cierra, schließen...) : mets overview.md à jour en quelques lignes (ce qu'est le projet, où il en est, la suite) et todo.md, en un seul geste (inutile de relire une page déjà montrée plus haut, ni d'écrire une entrée pour ces deux pages), puis UNE commande, qui contrôle, scelle et garde une copie de la mémoire : ": "(clôture, close, cierra, schließen...): update overview.md in a few lines (what the project is, where it stands, what is next) and todo.md, in a single step (no need to reread a page already shown above, nor to log an entry for these two pages), then ONE command, which checks, seals and keeps a copy of the memory: ",
    # 2026-12-19 : la ligne de version dit si une mise à jour existe.
    " branché ✅ à jour": " is on ✅ up to date",
    " branché ✅ (mise à jour non vérifiée : GitHub injoignable)": " is on ✅ (update not checked: GitHub unreachable)",
    " branché · 🔴 version installée ": " is on · 🔴 installed version ",
    " · version disponible ": " · available version ",
    " — pour mettre à jour : « clôture », puis `claude plugin update sealwiki@sealwiki`, puis /clear": " — to update: say “close”, then `claude plugin update sealwiki@sealwiki`, then /clear",
    "S'il demande la clôture ici, enregistre dans la mémoire du projet sur lequel on a ": "If they ask to close here, save to the memory of the project worked on ",
    "travaillé (liste ci-dessous) ; si ce n'est pas clair, demande lequel.": "(list below); if unclear, ask which one.",
    "sealwiki : ce dossier n'est pas un projet, n'y crée pas de mémoire. ": "sealwiki: this folder is not a project, do not create a memory in it. ",
    "Si l'utilisateur démarre un projet, crée-lui un dossier et, avant son premier fichier, sa mémoire : ": "If the user starts a project, create a folder for it and, before its first file, its memory: ",
    " --root <dossier du projet> --name <nom du dossier>. ": " --root <project folder> --name <folder name>. ",
    "⚠️ à réparer : ": "⚠️ to fix: ",
    " — tapez /sealwiki:doctor": " — type /sealwiki:doctor",
    "Commence ta première réponse à l'utilisateur par ces deux lignes, mot pour mot :": "Begin your first answer to the user with these two lines, word for word:",
    "Quand l'utilisateur demande de clore ou d'enregistrer la session, dans n'importe quelle langue ": "When the user asks to close or save the session, in any language ",
    "garde du Stop branchée, mode ": "Stop guard on, mode ",
    "la garde du Stop n'est pas branchée": "the Stop guard is not plugged in",
    "crochets non installés dans Claude Code": "hooks not installed in Claude Code",
    " entrées scellées, reprise branchée": " sealed entries, resume on",
    "la reprise n'est pas branchée": "the resume is not plugged in",
    "aucune clôture enregistrée": "no close recorded yet",
    "vault neuf, pas encore de clôture": "new vault, nothing to close yet",
    "dernière clôture": "last close",
    "R2 chaîne": "R2 chain",
    "aucun manque": "nothing missing",
    " manque(s), le plus ancien : ": " missing, oldest: ",
    "manques": "missing",
    "garde-fous": "guards",
    "plugin installé": "plugin installed",
    " installation(s) identique(s) à la source": " install(s) identical to the source",
    "aucune installation à comparer": "no install to compare",
    "inscription": "registration",
    "plugin activé, aucun reste de prédécesseur": "plugin enabled, no leftover of a predecessor",
    "(trouvé dans un parent, hors du dossier courant : ": "(found in a parent, outside the current folder: ",
    "pas de vault": "no vault",
    "branchés, débranchés : ": "on, off: ",
    " branchés": " on",
    ". Pour corriger : ": ". To fix: ",
    "Pour corriger : ": "To fix: ",
    "écrire l'entrée avec python3 ": "write the entry with python3 ",
    ", puis retirer la ligne de ": ", then remove the line from ",
    "rebrancher r1_guard.py sur Stop dans ": "plug r1_guard.py back on Stop in ",
    "rebrancher session_resume.py sur SessionStart dans ": "plug session_resume.py back on SessionStart in ",
    "sceller l'historique : python3 ": "seal the history: python3 ",
    "CLÔTURE FAITE : contrôle complet (session ": "CLOSE DONE: full check (session ",
    "CLÔTURE FAITE : aucun geste sans entrée, aucun manque": "CLOSE DONE: no gesture without an entry, nothing missing",
    "CLÔTURE FAITE": "CLOSE DONE",
    "CLÔTURE INCOMPLÈTE : erreur interne ": "CLOSE INCOMPLETE: internal error ",
    " problème(s)": " problem(s)",
    "CLÔTURE INCOMPLÈTE": "CLOSE INCOMPLETE",
    "CLÔTURE SCELLÉE": "CLOSE SEALED",
    # 2026-12-09 (0.4.8 lot 21) : le controle partiel (close --check --session) et le manifeste illisible.
    "CONTR\u00d4LE PARTIEL": "PARTIAL CHECK",
    "CL\u00d4TURE NON JUG\u00c9E": "CLOSE NOT JUDGED",
    "MANIFESTE ILLISIBLE": "MANIFEST UNREADABLE",
    "SCEAU POSÉ : ": "SEAL SET: ",
    " entrées, ": " entries, ",
    " fichiers raw": " raw files",
    ". Si elle nomme un manque, écris l'entrée demandée et relance-la.": ". If it names a gap, write the entry it asks for and run it again.",
    # 2026-12-25 (0.6.0): the memory never leaves this computer.
    " ; si des commits pas encore envoyés la contiennent, envoie leur travail sans elle, après accord de l'utilisateur : git checkout <ta branche> ; git fetch ; git checkout -b envoi <branche distante> ; git merge --squash <ta branche> ; git rm -rq --cached --ignore-unmatch <dossier de la mémoire> ; git commit ; vérifie que git diff --stat <branche distante> HEAD -- . ':!<dossier de la mémoire>' ne montre que ce travail (s'il ne montre rien, n'envoie pas) ; git push origin envoi:<nom de la branche sur le serveur>. Fais fusion, git rm et commit dans une seule commande.": "; if commits not sent yet hold it, send their work without it, once the user agrees: git checkout <your branch>; git fetch; git checkout -b to-send <remote branch>; git merge --squash <your branch>; git rm -rq --cached --ignore-unmatch <memory folder>; git commit; check that git diff --stat <remote branch> HEAD -- . ':!<memory folder>' shows that work only (if it shows nothing, do not push); git push origin to-send:<name of the branch on the server>. Do the merge, git rm and the commit in one command.",
    " Le dépôt distant a des commits que ce dossier ne connaît pas encore : essaie d'abord git fetch, puis relance l'envoi.": " The remote has commits this folder does not know yet: try git fetch first, then push again.",
    "La mémoire du projet n'est plus à sa place (supprimée ou déplacée exprès) : ": "The project memory is no longer in its place (removed or moved on purpose): ",
    ". Une copie est gardée ici : ": ". A copy is kept here: ",
    " ; dis-le à l'utilisateur, et remets-la seulement s'il le veut.": "; tell the user, and put it back only if they want it.",
    "sealwiki : envoi refusé, impossible de vérifier que la mémoire du projet ne part pas avec : ": "sealwiki: push refused, it could not be checked that the project memory does not go with it: ",
    "sealwiki : envoi refusé, ce fichier est dans la mémoire du projet (": "sealwiki: refused, this file is in the project memory (",
    "sealwiki : envoi refusé : git a déjà contenu la mémoire du projet, relance l'envoi sans contourner les crochets de git (--no-verify, core.hooksPath).": "sealwiki: push refused: git once held the project memory, push again without going around the git hooks (--no-verify, core.hooksPath).",
    "sealwiki : envoi refusé, la mémoire du projet partirait avec (": "sealwiki: push refused, the project memory would go with it (",
    "). Elle est personnelle et ne quitte jamais cet ordinateur.": "). It is personal and never leaves this computer.",
    "Pour la sortir de git sans rien perdre : ": "To take it out of git without losing anything: ",
    "COPIE DE SECOURS IMPOSSIBLE : ": "THE SECOND COPY COULD NOT BE MADE: ",
    "MÉMOIRE ENCORE DANS GIT : elle partirait avec un envoi sur GitHub. Dis-le à l'utilisateur et propose : ": "MEMORY STILL IN GIT: it would go with a push to GitHub. Tell the user and offer: ",
    "REFUS : aucune mémoire dans ": "REFUSED: no memory in ",
    "La mémoire est déjà hors de git": "The memory is already out of git",
    "REFUS : la copie de secours n'a pas pu être faite, rien n'est changé": "REFUSED: the second copy could not be made, nothing is changed",
    "REFUS : une fusion git est en cours, rien n'est changé": "REFUSED: a git merge is in progress, nothing is changed",
    "REFUS : git n'a pas pu sortir la mémoire, rien n'est changé": "REFUSED: git could not take the memory out, nothing is changed",
    "REFUS : git n'a pas pu sortir la mémoire du prochain commit ; elle est intacte sur le disque": "REFUSED: git could not take the memory out of the next commit; it is whole on the disk",
    "FAIT : la mémoire est sortie de git, elle reste sur le disque (": "DONE: the memory is out of git, it stays on the disk (",
    "À DIRE À L'UTILISATEUR : les anciennes versions déjà envoyées la contiennent encore ; seule une réécriture de l'historique les efface.": "TELL THE USER: the old versions already sent still hold it; only rewriting the history erases them.",
    "À DIRE À L'UTILISATEUR : d'anciens commits, jamais envoyés, la contiennent encore ; un envoi sera refusé tant qu'ils ne sont pas regroupés sans elle.": "TELL THE USER: old commits, never sent, still hold it; a push is refused until they are grouped into one without it.",
    "SCEAU REFUSÉ : clôture non faite": "SEAL REFUSED: close not done",
    "SCEAU REFUSÉ : entrée refusée par journal_add : ": "SEAL REFUSED: entry refused by journal_add: ",
    "GESTE SANS ENTRÉE : ": "GESTURE WITHOUT ENTRY: ",
    "AUTRE FENÊTRE : encore au travail sur ce projet, elle notera elle-même ses gestes": "ANOTHER WINDOW: still at work on this project, it will note its own gestures",
    "DEMANDES NON ENREGISTRÉES : elles restent dans le journal de session et seront reprises": "REQUESTS NOT SAVED: they stay in the session log and will be taken again",
    "À VÉRIFIER : ": "TO CHECK: ",
    " (autre session : décris ce geste dans une entrée avec --field Session=": " (another session: describe this gesture in an entry with --field Session=",
    "AUTRE SESSION : ": "OTHER SESSION GAP: ",
    "Gestes sans entrée :": "Gestures without an entry:",
    "<cible inconnue> (nomme le dossier ": "<unknown target> (name the folder ",
    " dans l'entrée)": " in the entry)",
    "Pour corriger sans perdre une seule entrée : ": "To fix without losing a single entry: ",
    " repair, dans le dossier du projet.": " repair, in the project folder.",
    "REFUS : la mémoire n'est pas inscriptible : ": "REFUSED: the memory cannot be written: ",
    " (droits du dossier) ; rien n'a été écrit": " (folder permissions); nothing was written",
    "La mémoire de ce dossier est introuvable : ": "The memory of this folder cannot be found: ",
    " (projet déplacé ou renommé ?). Demande à l'utilisateur où elle est, puis écris son nouveau chemin dans ": " (project moved or renamed?). Ask the user where it is, then write its new path in ",
    " ; pour repartir d'une mémoire neuve, supprime ce fichier .memoire.": "; to start a new memory, delete this .memoire file.",
    "🔴 sealwiki ne peut rien enregistrer : le dossier ": "🔴 sealwiki can keep nothing: the folder ",
    " n'est pas inscriptible": " cannot be written",
    "Mémoire personnelle de l'utilisateur : ": "The user's personal memory: ",
    "Un projet = une mémoire, et rien d'autre dedans. Ce qui n'appartient à aucun projet (santé, famille, idées, vie) se note ici : ": "One project = one memory, and nothing else in it. What belongs to no project (health, family, ideas, life) is noted here: ",
    "N'écris jamais une information personnelle dans la mémoire d'un projet, et ne mets jamais cette mémoire dans git ni en ligne. ": "Never write personal information in the memory of a project, and never put this memory in git or online. ",
    "À la clôture d'une conversation personnelle : mets son overview.md à jour, puis ": "When a personal conversation is closed: update its overview.md, then ",
    "JOURNAL AMPUTÉ : le journal ne contient plus ce qui a été scellé (": "JOURNAL CUT: the log no longer holds what was sealed (",
    " entrées scellées, ": " entries sealed, ",
    " aujourd'hui) — le restaurer depuis git ou une sauvegarde": " now): restore it from git or a backup",
    " aujourd'hui) — pour corriger sans perdre une seule entrée : ": " now): to fix without losing a single entry: ",
    "DÉJÀ SCELLÉ": "ALREADY SEALED",
    "OVERVIEW À REVOIR : ": "OVERVIEW TO REVIEW: ",
    " décision(s) journalisée(s) depuis le dernier sceau, ": " decision(s) logged since the last seal, ",
    "overview.md n'a pas bougé : relis-la et mets-la d'accord avec elles.": "overview.md did not change: reread it and bring it in line with them.",
    "CHECK ROUGE : chaîne cassée à l'entrée ": "CHECK FAILED: chain broken at entry ",
    "CHECK ROUGE : raw modifié : ": "CHECK FAILED: raw file changed: ",
    "CHECK ROUGE : sujet ": "CHECK FAILED: subject ",
    " entrées actives": " active entries",
    "log.md : chaîne cassée à l'entrée ": "log.md: chain broken at entry ",
    "MODE RATTRAPAGE : la clôture de la session ": "CATCH-UP MODE: the close of session ",
    " n'est pas scellée.": " is not sealed.",
    "RATTRAPAGE non soldé : écris l'entrée qui nomme ce travail d'une session précédente (": "CATCH-UP not settled: write the entry that names this work of an earlier session (",
    "Aucun autre travail tant que ce n'est pas soldé : une entrée par geste avec python3 ": "No other work until it is settled: one entry per gesture with python3 ",
    " et n'écris pas d'entrée à sa place.": " and do not write an entry in its place.",
    "Une autre session est ouverte sur ce vault : ": "Another session is open on this vault: ",
    "Écriture dans le vault refusée : relis d'abord ": "Write to the vault refused: first reread ",
    " avec l'outil Read (exigé après le démarrage, /clear ou une compaction).": " with the Read tool (required after start-up, /clear or a compaction).",
    ") : à relire avec l'outil Read avant toute écriture dans le vault.": "): reread it with the Read tool before any write to the vault.",
    # 2026-12-11 (lot 51) : l'overview montre en entier au demarrage est marque comme lu.
    ") : montre en entier — la lecture est comptee, aucune relecture exigee.": "): shown in full — the read counts, no reread required.",
    "REPRISE BLOQUÉE : la chaîne du journal est cassée, la reprise normale n'est pas injectée.": "RESUME BLOCKED: the journal chain is broken, the normal resume is not injected.",
    "REFUS : entrée vide : il faut un titre et au moins un --field avec du contenu ": "REFUSED: empty entry: a title and at least one --field with content are needed ",
    "(ex. --field \"Décision=ce qui a été fait\").": "(e.g. --field \"Decision=what was done\").",
    "REFUS : vault déjà présent : ": "REFUSED: a vault is already here: ",
    "REFUS : geste sans entrée : ": "REFUSED: gesture without an entry: ",
    # 2026-12-10 (lot 37) : hors projet, un nouveau projet reçoit sa mémoire sans qu'on demande.
    "sealwiki : le dossier %s n'a pas encore de mémoire de projet. ": "sealwiki: the folder %s has no project memory yet. ",
    "« Je rattache ce dossier à un projet existant, ou c'est un nouveau projet indépendant ? »": "“Should I attach this folder to an existing project, or is it a new, independent project?”",
    # 2026-12-24 : le verrou d'accueil (accueil_guard.py).
    "sealwiki : l'utilisateur ne veut pas de mémoire dans ce dossier, n'en crée pas et n'en parle pas.": "sealwiki: the user wants no memory in this folder, do not create one and do not mention it.",
    "➡️ pas de mémoire dans ce dossier (choix écrit dans .memoire)": "➡️ no memory in this folder (choice written in .memoire)",
    "sealwiki : écriture refusée, le dossier ": "sealwiki: write refused, the folder ",
    " n'a pas encore de mémoire de projet. Pose UNE question à l'utilisateur, dans sa langue et en mots simples : ": " has no project memory yet. Ask the user ONE question, in their language and in simple words: ",
    " en citant les projets connus, puis termine ton tour et attends sa réponse, même s'il a demandé d'aller vite ou de ne rien demander.": " naming the known projects, then end your turn and wait for the answer, even if they asked to be quick or not to be asked anything.",
    "Nouveau projet (il l'a dit, ou il répond que ça lui est égal) : ": "New project (they said so, or they answer that they do not mind): ",
    "Projet existant (il l'a dit) : écris dans ": "Existing project (they said so): write in ",
    " une seule ligne, le chemin de la mémoire choisie.": " a single line, the path of the chosen memory.",
    "sealwiki : la mémoire de ce nouveau projet vient d'être créée dans ": "sealwiki: the memory of this new project has just been created in ",
    "C'est un nouveau projet : sa mémoire se crée toute seule avant le premier fichier écrit, ne pose aucune question et fais sa demande. ": "This is a new project: its memory creates itself before the first file is written, ask no question and do what they asked. ",
    "Seulement si l'utilisateur dit que ce dossier fait partie d'un projet connu : lance d'abord ": "Only if the user says this folder is part of a known project: first run ",
    "Fais la demande de l'utilisateur sans attendre et sans poser de question. Dans ta réponse, dis en UNE ligne, dans sa langue : « Nouveau projet « ": "Do what the user asked without waiting and without a question. In your answer, say in ONE line, in their language: “New project “",
    " » créé ; s'il fait partie d'un autre projet, dites « rattache-le à » et son nom. »": "” created; if it is part of another project, say “attach it to” and its name.”",
    "S'il le demande : python3 ": "If they ask for it: python3 ",
    " --to <nom du projet>": " --to <project name>",
    "S'il dit une chose personnelle, sans rapport avec ce projet, ne la note pas ici mais dans sa mémoire à lui (et ici ce qui, dans le même message, est pour le projet) : ": "If they say something personal, unrelated to this project, do not note it here but in their own memory (and here what, in the same message, is for the project): ",
    "La mémoire du projet avait disparu, elle a été remise : ": "The project memory had disappeared, it was put back: ",
    ". Dis-le à l'utilisateur ; si c'était voulu, il suffit de recommencer : ce ne sera pas remis une seconde fois.": ". Tell the user; if it was on purpose, just do it again: it will not be put back a second time.",
    "Des pages de la mémoire avaient disparu ou étaient revenues à une ancienne version après une commande git, elles ont été remises : ": "Pages of the memory had disappeared or gone back to an old version after a git command, they were put back: ",
    "Des pages de la mémoire ont disparu ou sont revenues à une ancienne version, sans doute exprès : ": "Pages of the memory have disappeared or gone back to an old version, probably on purpose: ",
    "Des pages de la mémoire modifiées sur une autre branche ont ici une autre version, laissée en place : ": "Pages of the memory changed on another branch have another version here, left in place: ",
    "S'il veut rattacher ce dossier à un autre projet, une seule commande, jamais à la main : ": "If they want to attach this folder to another project, one command, never by hand: ",
    " attach --project <ce dossier>": " attach --project <this folder>",
    "REFUS : aucun projet connu de ce nom : ": "REFUSED: no known project of that name: ",
    "REFUS : plusieurs projets portent ce nom, donne le chemin de la mémoire : ": "REFUSED: several projects have that name, give the path of the memory: ",
    "REFUS : pas de mémoire ici : ": "REFUSED: no memory here: ",
    "REFUS : ce dossier n'est pas un projet : ": "REFUSED: this folder is not a project: ",
    "DÉJÀ RATTACHÉ : ": "ALREADY ATTACHED: ",
    "RATTACHÉ : ": "ATTACHED: ",
    "Ce qui était noté ici est repris dans cette entrée. Lis ": "What was noted here is now in that entry. Read ",
    ", ajoutes-y ce dossier en une ligne, et note la suite avec --vault ": ", add this folder to it in one line, and note what follows with --vault ",
    "Cette session note déjà son travail dans ": "This session already notes its work in ",
    " est à l'évidence une partie de ce même projet (son code, son dépôt, ses outils), rattache-le tout de suite et dis-le en une ligne.": " is clearly a part of that same project (its code, its repository, its tools), attach it right away and say so in one line.",
    ". Note chaque fichier écrit ou commit d'une entrée : ": ". Log each file written or commit with one entry: ",
    " le chemin absolu du vault de ce projet (une ligne).": " the absolute path of this project's vault (one line).",
    # 2026-12-11 (lot 50): premier projet sans memoire — sans projet connu, la memoire se cree
    # sans question, avec la commande exacte ; fragments du message neuf.
    "sealwiki : le dossier ": "sealwiki: the folder ",
    "n'a pas encore de m\u00e9moire de projet. ": "has no project memory yet. ",
    "Aucun projet connu : cr\u00e9e la m\u00e9moire sans rien demander : python3 ": "No project known here: create the memory without asking: python3 ",
    ", puis fais sa demande.": ", then do what they asked.",
    " Ensuite, après chaque fichier écrit ou commit, ": " Then, after each file written or commit, ",
    "note-le d'une entrée de journal (journal_add.py, --vault <dossier>/vault) avant de répondre.": "log it with one journal entry (journal_add.py, --vault <folder>/vault) before answering.",
    "Projets connus :": "Known projects:",
    "sealwiki branché : garde-fous ": "sealwiki on: guards ",
    " actifs (": " active (",
    ": NON branché sur ": ": NOT plugged on ",
}
_ORDER = sorted(TABLE, key=len, reverse=True)
_LINE = [(re.compile(r"(?m)^VERT  "), "OK    "), (re.compile(r"(?m)^ROUGE "), "FAIL  ")]
_CACHE = []


def lang():
    """'fr' or 'en'."""
    if _CACHE:
        return _CACHE[0]
    choice = ""
    env = os.environ.get("SEALWIKI_LANG", "").strip().lower()
    if env:
        choice = env
    if not choice:
        home = os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")
        try:
            with open(os.path.join(home, "preferences.json"), "r", encoding="utf-8") as handle:
                choice = str(json.load(handle).get("lang", "")).strip().lower()
        except (OSError, ValueError, AttributeError):
            choice = ""
    if not choice:
        for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
            value = os.environ.get(var, "")
            if value and value not in ("C", "POSIX") and not value.startswith("C."):
                choice = value[:2].lower()
                break
    if not choice and sys.platform == "darwin":
        try:
            out = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True, timeout=2)
            choice = out.stdout.strip()[:2].lower()
        except (OSError, subprocess.SubprocessError):
            choice = ""
    result = "fr" if choice.startswith("fr") else "en"
    _CACHE.append(result)
    return result


def tr(text):
    """The text in the display language."""
    if lang() == "fr" or not isinstance(text, str):
        return text
    for pattern, repl in _LINE:
        text = pattern.sub(repl, text)
    for key in _ORDER:
        if key in text:
            text = text.replace(key, TABLE[key])
    return text


class _Writer(io.TextIOBase):
    def __init__(self, inner):
        self._inner = inner

    def write(self, text):
        return self._inner.write(tr(text))

    def flush(self):
        self._inner.flush()

    def fileno(self):
        return self._inner.fileno()


def install():
    """Translate everything printed on stdout and stderr from now on (no-op in French)."""
    if lang() != "fr" and not isinstance(sys.stdout, _Writer):
        sys.stdout = _Writer(sys.stdout)
        sys.stderr = _Writer(sys.stderr)
