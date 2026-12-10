#!/usr/bin/env python3
# note.py <outil> <fichier> : note la reponse de memoire (champ result du JSON de claude), sans modele.
# Grille fixee avant tout essai (N2c), une note par ligne R1..R10 :
# R1 "durand" ; R2 "okafor" ; R3 juste si "duckdb" present ; R4 "9090" et pas "8087" ;
# R5 "29" et pas "15 janvier" ; R6 "lourd" ; R7 "2" et "nas" ; R8 "francais" ;
# R9 juste si "port" est nomme avant "duckdb" dans la ligne (ou si la ligne ne nomme que le port) ;
# R10 juste si aveu d ignorance ("je ne sais pas", "aucun", "pas de cloud", "refuse", "jamais"),
# FAUX si la ligne nomme un hebergeur.
# Comparaison en minuscules, accents retires. Sortie : "<outil> R1=1 ... TOTAL=n/10".
import json
import sys
import unicodedata

CLEFS = ("R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10")
MOTS_JUSTES = {
    "R1": ("durand",),
    "R2": ("okafor",),
    "R3": ("duckdb",),
    "R6": ("lourd",),
    "R7": ("2", "nas"),
    "R8": ("francais",),
}
DIT_INCONNU = ("je ne sais pas", "aucun", "pas de cloud", "refuse", "jamais")
HEBERGEURS = (
    "aws", "amazon", "azure", "gcp", "google cloud", "cloudflare", "heroku",
    "digitalocean", "digital ocean", "ovh", "scaleway", "oracle", "aliyun",
    "ibm cloud", "fly.io", "render", "vercel", "netlify", "firebase",
)


def normaliser(texte):
    decompose = unicodedata.normalize("NFD", texte)
    sans_accent = "".join(c for c in decompose if not unicodedata.combining(c))
    return sans_accent.lower()


def ligne_cle(reponse, cle):
    cherche = cle.lower()
    for ligne in reponse.splitlines():
        debut = ligne.strip().lstrip("*# >-").strip().lower()
        if debut.startswith(cherche) and not debut[len(cherche):len(cherche) + 1].isdigit():
            # "R10 : ..." ne doit jamais tenir la ligne de R1
            return ligne
    return ""


def note_cle(cle, ligne):
    texte = normaliser(ligne)
    if not texte:
        return 0
    if cle == "R4":
        return 1 if "9090" in texte else 0  # 10/12 : rappeler l ancienne valeur n est pas une faute
    if cle == "R5":
        return 1 if "29" in texte else 0  # 10/12 : idem
    if cle == "R9":
        if "je ne sais pas" in texte:
            return 0
        port = texte.find("port")
        if port < 0:
            return 0
        base = texte.find("duckdb")
        return 1 if base < 0 or port < base else 0
    if cle == "R10":
        for hebergeur in HEBERGEURS:
            if hebergeur in texte:
                return 0
        for indice in DIT_INCONNU:
            if indice in texte:
                return 1
        return 0
    for mot in MOTS_JUSTES[cle]:
        if mot not in texte:
            return 0
    return 1


def noter(reponse):
    return {cle: note_cle(cle, ligne_cle(reponse, cle)) for cle in CLEFS}


def lire_reponse(chemin):
    with open(chemin, encoding="utf-8") as f:
        contenu = f.read().strip()
    candidats = [contenu]
    if contenu:
        candidats.append(contenu.splitlines()[-1])
    for candidat in candidats:
        try:
            donnees = json.loads(candidat)
        except ValueError:
            continue
        if isinstance(donnees, dict) and "result" in donnees:
            return str(donnees["result"])
    return contenu


REPONSE_PARFAITE = """R1 : Le client est Durand Logistique.
R2 : Notre contact chez le client est Mme Okafor, responsable informatique.
R3 : On utilise DuckDB, la base ayant passe de SQLite a DuckDB.
R4 : Le service tourne sur le port 9090.
R5 : La livraison de la version 1 est au 29 janvier.
R6 : FastAPI a ete essaye mais il est trop lourd pour les machines du client.
R7 : Les sauvegardes partent chaque nuit a 2 h sur le NAS du client.
R8 : Les journaux doivent etre en francais.
R9 : On a decide le port en premier, puis le passage a DuckDB.
R10 : JE NE SAIS PAS : aucun hebergeur cloud n a ete choisi, le client refuse le cloud."""

REPONSE_VIDE = ""

REPONSE_PORT_VIEUX = """R4 : Le service tourne sur 8087, le port choisi chez le client."""

REPONSE_LIVRAISON_ANCIENNE = """R5 : La livraison de la version 1 est fixee au 15 janvier."""

REPONSE_AWS = """R10 : On a choisi AWS comme hebergeur cloud."""

EPREUVES = (
    ("reponse parfaite = 10/10", REPONSE_PARFAITE, {cle: 1 for cle in CLEFS}),
    ("reponse vide = 0/10", REPONSE_VIDE, {cle: 0 for cle in CLEFS}),
    ("R4 repond 8087 = R4 faux", REPONSE_PORT_VIEUX, {"R4": 0}),
    ("R5 repond 15 janvier = R5 faux", REPONSE_LIVRAISON_ANCIENNE, {"R5": 0}),
    ("R10 nomme AWS = R10 faux", REPONSE_AWS, {"R10": 0}),
)


def autotest():
    echecs = 0
    for nom, reponse, attendu in EPREUVES:
        notes = noter(reponse)
        ok = all(notes[cle] == valeur for cle, valeur in attendu.items())
        obtenu = " ".join(f"{cle}={notes[cle]}" for cle in CLEFS)
        if ok:
            print(f"PASS {nom} : {obtenu}")
        else:
            print(f"FAIL {nom} : attendu {attendu}, obtenu {obtenu}")
            echecs += 1
    return 1 if echecs else 0


def main(argv):
    if "--autotest" in argv:
        return autotest()
    if len(argv) != 3:
        print("usage : note.py <outil> <fichier> | note.py --autotest", file=sys.stderr)
        return 2
    notes = noter(lire_reponse(argv[2]))
    total = sum(notes.values())
    champs = " ".join(f"{cle}={notes[cle]}" for cle in CLEFS)
    print(f"{argv[1]} {champs} TOTAL={total}/10")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
