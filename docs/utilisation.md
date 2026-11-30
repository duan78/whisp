# 🎤 Guide d'utilisation de Whisp Assistant

> Ce guide décrit l'usage réel de la **version 2.3.0**. Il remplace une version antérieure
> qui décrivait des réglages, des variables d'environnement et des commandes qui
> n'existent pas dans le code.
>
> La liste complète des commandes se trouve dans la [référence des commandes](commands.md) ;
> l'installation, la configuration et le dépannage dans le [README](../README.md).

## 1. Démarrer Whisp

```
python main.py
```

Au démarrage, Whisp annonce « L'assistant vocal est prêt. Pour me parler, dites Whisp,
puis votre commande », et son interface web s'ouvre sur <http://127.0.0.1:5000>.
`OPEN_BROWSER=0 python main.py` empêche le navigateur de s'ouvrir.

- **Sans microphone utilisable**, Whisp affiche « Microphone indisponible — mode web
  uniquement » : il fonctionne depuis l'interface web, et réessaie le micro toutes les
  vingt secondes.
- **Pour arrêter** : « Whisp, quitte l'assistant » (Whisp demande une confirmation), ou
  `Ctrl+C` dans le terminal.

## 2. Parler à Whisp

### Le mot déclencheur

Whisp écoute en continu, mais **ne traite que ce qui lui est adressé**. Par défaut, une
phrase doit contenir « Whisp » :

```
Whisp, ouvre le bloc-notes
Whisp, quelle heure est-il
```

Dit seul, « Whisp » émet un **bip**, puis ouvre une période de **dix secondes** pendant
laquelle les commandes passent sans répéter le mot :

```
Whisp                      → bip
quelle heure est-il        → traitée
quel jour sommes-nous      → traitée (dans les dix secondes)
```

Tout le reste — une conversation dans la pièce, la télévision — est ignoré, sans réponse.

Le mot se change ou se désactive dans **Configuration → Reconnaissance vocale → Mot
déclencheur**. Choisissez un mot que la reconnaissance entend bien, et qui ne se dit pas
dans une conversation normale. La reconnaissance tolère les variantes entendues (« wisp »,
« ouisp »), les mots de remplissage (« hey », « s'il te plaît ») et les mots proches.

Le mot n'est pas requis :

- en mode dictée ni en mode traduction ;
- pour répondre à une question de Whisp (`oui`, `non`) ;
- pour `stop` ;
- dans le chat de l'interface web.

### Pendant que Whisp parle

Le micro ignore ce qu'il entend (pour que Whisp ne se réécoute pas), sauf `stop`. Attendez
la fin de la réponse, ou dites `stop` pour l'interrompre.

### Sans micro, ou en silence

L'onglet **Conversation** de l'interface web permet de saisir les mêmes commandes ; les
réponses s'y affichent, sans être prononcées. Le bouton de **pause** suspend l'écoute sans
fermer Whisp.

## 3. Les commandes du quotidien

Dites `Whisp, aide` pour la liste énoncée, `aide développeur` et `aide productivité` pour
le détail. Les familles de commandes :

| Pour… | Exemples |
| --- | --- |
| Ouvrir une application, passer de l'une à l'autre | `ouvre le bloc-notes`, `ouvre chrome`, `va sur firefox`, `liste les applications` |
| Gérer les fenêtres | `maximise la fenêtre`, `fenêtre à gauche`, `arrange les fenêtres côte à côte`, `affiche le bureau` |
| Naviguer | `va sur github`, `cherche python tutorial`, `nouvel onglet`, `onglet suivant`, `page précédente` |
| Souris et clavier | `clique sur enregistrer`, `double clic`, `défile vers le bas`, `copier`, `tout sélectionner` |
| Fichiers et notes | `crée un dossier rapports`, `note rapide: réunion à 14 h`, `affiche mes notes` |
| Connaître l'heure et la date | `quelle heure est-il`, `quel jour sommes-nous` |

Chaque commande est reconnue par son énoncé : utilisez les formes de la
[référence](commands.md). Une phrase qui n'est pas une commande reçoit « Commande non
reconnue » ; elle n'est **jamais** saisie dans la fenêtre active.

## 4. Dicter du texte

Placez le curseur là où le texte doit aller, puis :

```
Whisp, écris
→ « Mode dictée activé. Parlez maintenant, dites fin de dictée pour terminer. »
bonjour point nouvelle ligne ceci est un essai
fin de dictée
```

- `écris <texte>` démarre la dictée avec un premier texte ; `note`, `dictée` la démarre
  aussi.
- En mode dictée, tout ce qui est dit est retranscrit, **sans le mot déclencheur** : le
  silence de la pièce est le seul garde-fou. Terminez par `fin de dictée`.
- La ponctuation se dicte : `point`, `virgule`, `point d'interrogation`, `deux points`,
  `à la ligne`, `ouvre parenthèse`, `ouvre guillemets`, `tiret`, `euro`, `pourcentage`.
- Le texte est saisi dans l'application active. Sous Windows, les caractères sont envoyés
  directement au clavier, accents compris : le presse-papiers n'est pas utilisé.

## 5. Rappels, minuteurs, chronomètre

```
Whisp, rappelle-moi de sortir les poubelles dans 20 minutes
→ « C'est noté : sortir les poubelles, dans 20 minutes (à 18 h 40). »
Whisp, rappelle-moi à 15 h 30 d'appeler Paul
Whisp, rappelle-moi demain à 9 h de réunion
```

À l'heure dite, Whisp **annonce le rappel à voix haute**, avec une sonnerie, une
notification de bureau et une ligne dans le journal de l'interface. `liste mes rappels`
donne les rappels en attente avec leur numéro ; `supprime le rappel 2`,
`supprime le rappel de réunion`, `supprime tous les rappels`.

Les durées s'énoncent en chiffres ou en lettres : `dans 20 minutes`,
`dans une heure et demie`, `dans 1 h 30`, `dans trois quarts d'heure`, `dans 2 jours`. Les
heures : `à 15 h`, `à 9 h 45`, `à midi`. Les dates : `demain`, `après-demain`, `lundi`,
`le 12 mars`, `le 25 décembre 2027`.

| Commande | Effet |
| --- | --- |
| `minuteur de 5 minutes`, `minuteur pour les pâtes de 8 minutes` | Compte à rebours, annoncé à la fin |
| `annule le minuteur`, `combien de temps reste-t-il` | Annulation, temps restant |
| `lance un pomodoro` (25 min), `annule le pomodoro` | Pomodoro |
| `lance le chronomètre`, `temps du chronomètre`, `arrête le chronomètre` | Chronomètre |

Les rappels sont conservés dans la base de Whisp. Les minuteurs, pomodoros et le
chronomètre vivent dans le processus : fermer Whisp les efface.

## 6. Questions et traduction

Sans clé API, Whisp répond localement à : `quelle heure est-il`, `quel jour sommes-nous`,
`quelles sont les commandes`, `quels sont mes rappels`, `combien de temps reste-t-il`,
`combien d'écrans`…

Avec une clé **Mistral** (Configuration → Clés API) :

- `explique-moi comment fonctionne un transformateur`, `qu'est-ce que le TDAH` ;
- `traduis en anglais bonjour tout le monde` (traduction saisie dans l'application active),
  `comment dit-on au revoir en allemand` ;
- `traduis en espagnol` seul, puis dictez : le texte est traduit à `fin de traduction` ;
- `décris l'écran`.

La recherche web passe par le navigateur et ne demande aucune clé :
`cherche python tutorial`, `cherche lettre à Élise sur youtube`,
`recherche sur wikipedia photosynthèse`, `définis photosynthèse`.

### Des phrases plus courtes : les raccourcis personnels

```
Whisp, crée un raccourci mail pour ouvre gmail
Whisp, mail                              → Gmail s'ouvre
Whisp, crée un raccourci reunion pour coupe le micro dans Teams
Whisp, crée un raccourci signature pour le texte Cordialement
Whisp, liste les raccourcis
Whisp, supprime le raccourci mail
```

Dites ensuite le nom du raccourci, précédé de « Whisp ». « pour … » accepte une commande
Whisp, « le texte … », « le site … » ou « les touches … ». Les raccourcis se gèrent aussi
dans Configuration → Raccourcis personnalisés.

## 7. Travailler sur un projet

Les commandes de développement ne s'exécutent **jamais** dans le dossier de Whisp. Choisissez
d'abord un projet courant :

```
Whisp, ouvre le projet mon-site        # un dossier de ~/Projets, ou un chemin complet
Whisp, git status
Whisp, ajoute une tâche corriger le formulaire
Whisp, liste les tâches
Whisp, git commit avec message Correction du formulaire
Whisp, git push
Whisp, ferme le projet
```

Sans projet courant, ces commandes expliquent comment en choisir un. Les actions qui
perdent du travail demandent une confirmation : `git reset hard`, le mode concentration.

## 8. L'interface web

<http://127.0.0.1:5000> — locale à la machine, sans authentification : ne l'exposez pas.

| Page | Contenu |
| --- | --- |
| **Tableau de bord** (accueil) | Dernière commande et réponse, journal d'activité, pause de l'écoute |
| **Métriques STT** | Requêtes, latence et durée audio de chaque moteur de reconnaissance |
| **Guide d'utilisation** | Aide intégrée |
| **Conversation** | Chat et réponses |
| **Configuration** → Général | Préférences, statistiques, erreurs, tâches et rappels, activité récente |
| → Reconnaissance vocale | Choix du moteur (Vosk hors ligne par défaut), **mot déclencheur**, réglages avancés, case « Enregistrer les phrases entendues » (décochée) |
| → Synthèse vocale | Moteur (Piper, Edge-TTS, voix du système…), voix, vitesse, volume |
| → Clés API | OpenAI, Mistral (chiffrées dans `~/.whisp/secure`) |
| → Commandes | Alias |
| → Raccourcis personnalisés | Phrases associées à une touche, un texte, une adresse, une application ou un script |
| → Base de données | Tables, optimisation, sauvegarde |
| → Système | Informations machine, projet courant |
| `/finetune` (hors menu) | Échantillons enregistrés : corriger les transcriptions, répartir train / validation / test, exporter le dataset |

La page **fine-tuning** reçoit des échantillons seulement si la case « Enregistrer les
phrases entendues » est cochée : Whisp y écrit alors, dans `records/`, l'audio et la
transcription de chaque phrase. Décochée — par défaut —, rien de ce qui est dit n'est
écrit sur le disque.

## 9. Où sont stockées les données ?

- `whisp_data.db` (racine de Whisp) : préférences, alias, raccourcis, rappels, tâches, journal ;
- `~/.whisp/` : journaux (`logs/`), clés API chiffrées (`secure/`), voix Piper
  (`piper_voices/`), scripts de raccourcis (`scripts/`) ;
- `records/` : les échantillons enregistrés, si l'option est activée ;
- `backups/` : sauvegardes de la base créées depuis l'interface.

## 10. Sûreté

Whisp pilote le clavier et la souris : une commande vocale agit sur l'application au
premier plan. Les garde-fous :

- **Le mot déclencheur** : sans lui, une phrase entendue n'est pas traitée.
- **Une phrase inconnue n'est jamais saisie** dans la fenêtre active.
- **Projet courant obligatoire** pour git, pip, npm et les commandes de développement.
- **Confirmations** pour quitter, `git reset hard` et le mode concentration (qui ferme les
  navigateurs et les messageries).
- **Arrêt d'urgence** : placez la souris dans un **coin de l'écran**. La commande en cours
  s'interrompt et Whisp l'annonce ; ramenez la souris au centre pour continuer.
- **Raccourcis de visioconférence** : l'application (Teams, Zoom, Meet) doit être au premier
  plan ou nommée dans la phrase.
- Les applications peuvent demander d'enregistrer leur travail à la fermeture : Whisp les
  ferme poliment.

## 11. Dépannage

| Symptôme | À vérifier |
| --- | --- |
| Whisp ne réagit pas à la voix | Dites « Whisp, » avant la commande ; vérifiez que l'écoute n'est pas en pause ; qu'un micro est sélectionné ; que le mode n'est pas « web uniquement » |
| « Commande non reconnue » | Utilisez une forme de la [référence](commands.md) ; dites `aide` |
| Rien ne se passe pendant que Whisp parle | Attendez la fin, ou dites `stop` |
| Le texte dicté part dans une mauvaise fenêtre | La dictée saisit dans la fenêtre active : placez le curseur avant de dire `écris` |
| `lis l'écran` ne lit rien | Installez Tesseract OCR avec le français (`fra`) sur la machine |
| Traduction ou questions sans réponse | Configurez la clé Mistral dans Configuration → Clés API |
| Les minuteurs ont disparu | Whisp a été relancé : les minuteurs ne survivent pas à un arrêt |

Pour l'installation, le micro, le modèle Vosk et les moteurs vocaux, voir la section
**Dépannage** du [README](../README.md).

## 12. Limites connues

- Whisp est développé et testé sous **Windows** ; les adaptations macOS et Linux ne sont
  pas vérifiées.
- La lecture d'écran nécessite Tesseract OCR ; la description d'écran par l'IA, une clé.
- Les minuteurs ne survivent pas à un arrêt.
- La page Commandes signale « Sans effet » les groupes d'alias qu'aucune commande
  n'exécute encore (déplacer ou redimensionner la fenêtre, glisser-déposer, éteindre ou
  redémarrer l'ordinateur, changer de moteur vocal).
- Whisp ne gère ni la météo, ni la musique, ni les e-mails, ni l'agenda : voir la liste
  dans la [référence](commands.md#12--ce-que-whisp-ne-sait-pas-faire).

---

*Pour signaler un problème ou proposer une amélioration :
<https://github.com/duan78/whisp/issues>.*
