# Installation, inscription, désinstallation

## Ce que l'installation écrit, et où

| Endroit | Contenu | Écrit par |
|---|---|---|
| `~/.claude/settings.json` → `enabledPlugins`, `extraKnownMarketplaces` | sealwiki activé, et d'où il vient | `claude plugin install` |
| `~/.claude/plugins/cache/sealwiki/…` | la **copie** du plugin qui tourne réellement | `claude plugin install` / `update` |
| `hooks/hooks.json` du plugin | les crochets (R1, R2, verrous, `write_guard`) | ce dépôt |
| `~/.sealwiki/` (ou `$SEALWIKI_HOME`) | sessions, ancres, blocages, préférences | sealwiki |
| `<projet>/vault/`, `<projet>/.memoire` | la mémoire du projet, ignorée par git | sealwiki, au premier travail |
| `<projet>/.git/hooks/pre-push`, `<projet>/.git/sealwiki/` | le crochet qui refuse d'envoyer la mémoire, et la copie de la mémoire | sealwiki, au démarrage |

sealwiki **n'écrit jamais** `~/.claude/settings.json` (hors ce que fait `claude plugin install`) ni
`~/.claude/CLAUDE.md` : ils appartiennent à l'utilisateur. Tout ce dont sealwiki a besoin passe par le
plugin : crochets et contexte injecté au démarrage.

## Inscription : ce que `doctor` vérifie

`sealwiki doctor` a huit lignes. Trois concernent l'inscription dans Claude Code :

- **garde-fous** : les six garde-fous sont branchés dans `hooks.json` ;
- **plugin installé** : la copie en cache est identique à la source. Après une modification de la source,
  augmenter la version (`.claude-plugin/plugin.json`, `marketplace.json`) puis
  `claude plugin marketplace update sealwiki && claude plugin update sealwiki@sealwiki`, et redémarrer.
  Pour un autre dossier de config : préfixer par `CLAUDE_CONFIG_DIR=<dossier>` ;
- **inscription** : sealwiki est activé dans `settings.json`, et aucun reste d'un outil mémoire
  prédécesseur ne traîne. Les prédécesseurs se déclarent dans un fichier local facultatif
  `~/.sealwiki/anciens.json` :

  ```json
  {"variables": ["ANCIEN_"], "dossiers": ["~/.ancien-outil"], "motifs": ["~/.ancien-journal", "ancien-outil/bin"]}
  ```

  `doctor` signale chaque variable d'environnement (ou de `settings.json`) qui commence par un préfixe listé,
  chaque dossier listé encore présent, et chaque ligne de `~/.claude/CLAUDE.md` ou crochet de `settings.json`
  qui cite un motif listé, avec son numéro de ligne. C'est à l'utilisateur de retirer ces restes.

## Désinstaller

```
claude plugin uninstall sealwiki@sealwiki
```

retire l'activation et tous les crochets. Restent, parce que ce sont des données : `~/.sealwiki/` et les
vaults des projets. Dans un projet, supprimer `.git/hooks/pre-push` débranche le crochet git de sealwiki ; un crochet que
le projet avait avant est à côté, dans `pre-push.before-sealwiki`. Si le projet range ses crochets ailleurs (Husky), leur dossier est noté dans
`.git/sealwiki/hooks/before` : `git config core.hooksPath <ce dossier>`.
