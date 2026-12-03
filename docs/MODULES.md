# Modules sealwiki — contrat d'extension

Un module ajoute une sous-commande à `sealwiki` sans toucher au cœur (`public/bin`).

## Point d'extension

Un module est **un fichier Python** qui définit, au niveau du module :

```python
SEALWIKI_MODULE = {
    "name": "compte",          # nom de la sous-commande : sealwiki compte ...
    "format_min": 1,           # plage des formats de journal et de vault compris
    "format_max": 1,           # (l'ancien "requires_format": 1 vaut format_min = format_max = 1)
    "api_version": "1.0",      # facultatif : version de l'API du cœur utilisée (majeure comparée)
    "summary": "compte les entrées du journal",
}

def run(argv):                 # argv = arguments après le nom ; rend le code de sortie (int)
    ...
```

`run(argv)` reçoit la liste des arguments qui suivent le nom de la sous-commande et rend un entier,
le code de sortie. Un module peut importer les modules du cœur (`vault_locate`, `chain_rules`,
`journal_add`…), qui sont sur le chemin d'import ; il ne doit pas les modifier.

## Découverte

`sealwiki` cherche les modules, dans cet ordre, dans :

1. `$SEALWIKI_HOME/modules/*.py` (par défaut `~/.sealwiki/modules/`) ;
2. `<dépôt>/public/modules/*.py` s'il existe.

Un nom déjà pris par une sous-commande du cœur (`doctor`, `init`, `check`, `close`,
`seal-history`, `version`, `modules`) ou par un module trouvé plus tôt est ignoré.
`sealwiki modules` liste les modules trouvés, avec leur état.

Un module qui lève une exception au chargement, qui n'a pas de `SEALWIKI_MODULE` ou de `run`, dont
la plage de formats ne contient pas celui du cœur, ou dont la version majeure d'`api_version` diffère
de celle du cœur, est **ignoré** avec un avertissement : il ne casse
ni le cœur ni les autres modules. L'appeler par son nom sort avec un code non nul sans l'exécuter.

## Versions de format

- `format_version` du **vault** : écrit dans l'en-tête de `vault/SCHEMA.md` (`format_version: 1`).
- `format_version` du **journal** : même valeur, elle couvre le format des entrées de `log.md`
  (`## [AAAA-MM-JJ HH:MM] titre`, une ligne `Clé: valeur` par champ, sceau
  `<!-- chain prev=… hash=… -->`).
- `sealwiki version` imprime la version du cœur, `format 1` et `api 1.0`.
- **API du cœur** (`api 1.0`) : les modules importables sont `vault_locate`, `chain_rules`,
  `journal_add`, `session_log`, `r1_rules`. Une signature changée de façon incompatible incrémente la
  version majeure ; un ajout incrémente la mineure.

Toute évolution incompatible du format incrémente `format_version` ; un module déclare les formats
qu'il comprend par `format_min` et `format_max`. La migration d'un vault d'un format à l'autre n'existe
pas encore : il n'y a qu'un format.

**Confiance** : un module est du code Python exécuté dans le processus de sealwiki, avec vos droits.
N'installez que des modules dont vous avez lu le code.

## Exemple

`examples/modules/compte.py` : `sealwiki compte --project DIR` imprime le nombre d'entrées scellées
du journal. Pour l'activer : le copier dans `~/.sealwiki/modules/`.
