# 🎙️ Référence des commandes vocales

> Cette référence décrit les commandes **telles qu'elles sont reconnues par le code de la
> version 2.4.0**. Elle remplace une version antérieure qui décrivait des commandes
> inexistantes (météo, musique, e-mail, routines…). La liste énoncée par l'assistant
> s'obtient à la voix : `aide`, `aide développeur`, `aide productivité`.
>
> Ces commandes sont couvertes par des tests qui simulent le clavier, la souris et les
> moteurs ; elles **n'ont pas toutes été essayées avec un vrai microphone** : voir la
> [recette vocale](recette-vocale.md).
>
> La dernière section liste [ce que Whisp ne sait pas faire](#12--ce-que-whisp-ne-sait-pas-faire).

## Comment Whisp comprend une phrase

- **Le mot déclencheur.** Par défaut, une phrase vocale n'est traitée que si elle contient
  « Whisp » : `Whisp, ouvre le bloc-notes`. Dit seul, « Whisp » émet un bip et ouvre une
  fenêtre de dix secondes pendant laquelle **la prochaine phrase** passe sans le mot. Le
  mot se change ou se désactive dans **Configuration → Mot déclencheur**. Il n'est pas
  requis en mode dictée ni en traduction, pour répondre à une confirmation, pour `stop`, ni
  dans le chat de l'interface web.
- **Reconnaissance.** La plupart des commandes sont reconnues par leur énoncé exact ou
  contenue dans la phrase ; d'autres par des motifs. Les accents et la casse ne comptent
  pas, mais une formulation voisine peut ne pas être comprise : utilisez les formes
  données ici. Dans les exemples, `X` est à remplacer par votre valeur.
- **Ordre de traitement.** Une phrase passe dans cet ordre : réponse à une question de
  Whisp, arrêt de la voix (si une lecture est en cours), traduction (mode), sortie,
  dictée (mode), démarrage de la dictée, description et lecture de l'écran, exécution d'un
  raccourci personnel, projet courant, accessibilité, traduction, **rappels et
  minuteurs**, création d'un raccourci personnel, réponse par IA, navigateur, fenêtres,
  souris, recherche, clavier, système, productivité, commandes de développement (dans le
  projet courant seulement), fichiers.
- **Depuis le chat.** Une commande saisie dans l'onglet **Conversation** de l'interface web
  suit la même chaîne, sans le mot déclencheur, et sans réponse vocale (sauf réglage).
- **Sûreté.** Les commandes de développement ne s'exécutent que dans un **projet courant**
  choisi par `ouvre le projet X` — jamais dans le dossier de Whisp, un dossier système ou
  la racine de votre dossier personnel. Une phrase qui n'est pas une commande n'est jamais
  saisie dans la fenêtre active. Les touches du navigateur ne partent que si un navigateur
  est au premier plan ; un clic sur un élément exige qu'il ait été trouvé à l'écran. Les
  actions qui suppriment ou lancent quelque chose demandent une confirmation. Mettre la
  souris dans un coin de l'écran interrompt la commande en cours.

## 📋 Sommaire

1. [Parler à Whisp](#1--parler-à-whisp)
2. [Dictée et traduction](#2--dictée-et-traduction)
3. [Rappels, minuteurs, chronomètre](#3--rappels-minuteurs-chronomètre)
4. [Applications et fenêtres](#4--applications-et-fenêtres)
5. [Navigateur](#5--navigateur)
6. [Souris et clavier](#6--souris-et-clavier)
7. [Accessibilité et lecture d'écran](#7--accessibilité-et-lecture-décran)
8. [Fichiers et notes](#8--fichiers-et-notes)
9. [Recherche web et questions](#9--recherche-web-et-questions)
10. [Projets et développement](#10--projets-et-développement)
11. [Raccourcis personnalisés](#11--raccourcis-personnalisés)
12. [Ce que Whisp ne sait pas faire](#12--ce-que-whisp-ne-sait-pas-faire)

---

## 1. 💬 Parler à Whisp

| À dire | Effet |
| --- | --- |
| `Whisp, <commande>` | Traite la commande |
| `Whisp` (seul) | Un bip, puis dix secondes pendant lesquelles la prochaine commande passe sans le mot |
| `aide` | Énonce les commandes ; `aide développeur`, `aide productivité` pour le détail |
| `stop`, `arrête`, `pause`, `ok`, `ça suffit`, `c'est bon`, `merci`, `tais-toi`, `silence`, `chut`, `assez`, `arrête la lecture`, `stop lecture` | Interrompt une **lecture en cours**. Sans lecture : aucune réponse, aucun arrêt de l'assistant (mais `ok` répond à une question de Whisp, et `c'est bon` termine une dictée ou une traduction). « arrête de parler » est un alias de `stop`, mais ne compte pas parmi ces formes : pendant une lecture, dites `stop` |
| `quitte l'assistant`, `au revoir`, `bye`, `bonne nuit`, `ferme l'assistant`, `éteins-toi`, `fini`, `ciao`, `stoppe`… | Demande une confirmation (`oui` / `non`), puis ferme Whisp. Sans réponse en quinze secondes, Whisp reste actif |
| `quelle heure est-il`, `donne-moi l'heure` | Énonce l'heure |
| `quel jour sommes-nous`, `quelle est la date`, `donne-moi la date` | Énonce la date |
| `infos système` | Informations sur la machine |
| `prends une capture d'écran` | Enregistre `captures/capture_<horodatage>.png`, dans le dossier des données |
| `ouvre le bloc-notes`, `ouvre la calculatrice`, `ouvre l'explorateur`, `ouvre mes documents` | Ouvre l'utilitaire Windows correspondant |
| `mets en veille` | Met l'ordinateur en veille — sur cette phrase exacte uniquement ; « ne mets pas en veille » ne fait rien |

## 2. ✍️ Dictée et traduction

### Dictée continue

| À dire | Effet |
| --- | --- |
| `écris`, `note`, `dictée`, `commence la dictée`, `prends une note` | Démarre la dictée : tout ce qui est dit ensuite est saisi dans la fenêtre active |
| `écris <texte>`, `dicte <texte>`, `note que <texte>` | Démarre la dictée avec un premier texte |
| `fin de dictée`, `arrête la dictée`, `stop la dictée`, `c'est fini`, `j'ai terminé` | Termine la dictée et saisit le texte |
| `point`, `virgule`, `point d'interrogation`, `deux points`, `à la ligne`, `ouvre parenthèse`, `ouvre guillemets`, `tiret`, `euro`, `pourcentage`… | Ponctuation dictée (remplacée en fin de dictée) |

En mode dictée, le mot déclencheur n'est pas requis. Les segments dictés sont toujours
séparés par une espace : les moteurs ne rendent ni ponctuation ni fin de phrase. Un texte
dit avec la fin de dictée (« bonjour fin de dictée ») fait partie de la dictée. Le texte
dicté n'entre pas dans le journal de l'interface. `tape espace`, `tape entrée`, `tape
échap` sont des touches du clavier : elles ne démarrent pas la dictée.

### Traduction (clé Mistral nécessaire)

| À dire | Effet |
| --- | --- |
| `traduis en anglais bonjour` | Traduit et saisit la traduction |
| `traduis en anglais` (seul), `mode traduction en espagnol` | Démarre le mode traduction : ce qui est dicté est traduit à la fin |
| `fin de traduction`, `traduis maintenant`, `c'est tout` | Termine le mode traduction |
| `comment dit-on au revoir en allemand` | Traduit |
| `écris en anglais bonjour` | Traduit (une langue reconnue) |

Langues reconnues par leur nom (avec ou sans accents, en français ou en anglais) :
allemand, anglais, arabe, chinois, coréen, créole, espagnol, français, grec, hébreu, hindi,
italien, japonais, néerlandais, polonais, portugais, roumain, russe, turc, vietnamien et
une cinquantaine d'autres. `écris en majuscules` n'est pas une traduction.

## 3. ⏰ Rappels, minuteurs, chronomètre

Annoncés à l'heure dite par la voix, une sonnerie, une notification de bureau et le
journal de l'interface.

| À dire | Effet |
| --- | --- |
| `rappelle-moi de prendre le médicament dans 30 minutes` | Rappel dans une durée : `dans 1h30`, `dans une heure et demie`, `dans trois quarts d'heure`, `dans 2 jours`, `dans quatre-vingt-dix minutes`, `dans cent vingt minutes` |
| `rappelle-moi à 15 h 30 d'appeler Paul` | Rappel à une heure (`à 15h`, `à 9 h 45`, `à midi`) ; si elle est passée, le lendemain |
| `rappelle-moi demain à 9 h de réunion` | `demain`, `après-demain`, `aujourd'hui à 18 h`, `lundi`, `le 12 mars`, `le 25 décembre 2027` |
| `mets un rappel pour le thé dans 3 minutes`, `crée un rappel …`, `définis un rappel …`, `programme un rappel …` | Autres formulations de création |
| `liste mes rappels`, `quels sont mes rappels` | Liste des rappels en attente, avec leur numéro |
| `supprime le rappel 3`, `supprime le rappel de réunion`, `supprime tous les rappels` | Suppression |
| `minuteur de 5 minutes`, `minuteur pour les pâtes de 8 minutes` | Lance un compte à rebours |
| `annule le minuteur` | Annule tous les minuteurs |
| `combien de temps reste-t-il`, `où en est le minuteur` | Temps restant |
| `lance un pomodoro`, `lance un pomodoro de 45 minutes`, `annule le pomodoro` | Pomodoro (25 minutes par défaut) |
| `lance le chronomètre`, `temps du chronomètre`, `arrête le chronomètre` | Chronomètre |

Les rappels sont conservés dans la base ; les minuteurs, pomodoros et le chronomètre
vivent dans le processus : fermer Whisp les efface. Un moment déjà passé (`aujourd'hui à
8 h` à 9 h) ou une date inexistante est refusé.

## 4. 🪟 Applications et fenêtres

Sous Windows. `ouvre X` lance l'application si elle n'est pas ouverte ; `va sur X`
se contente de l'activer, sinon la signale introuvable.

| À dire | Effet |
| --- | --- |
| `ouvre le bloc-notes`, `ouvre chrome`, `lance word`, `démarre teams` | Ouvre ou active l'application ; `ouvre github` ouvre le site connu dans le navigateur |
| `va sur chrome`, `bascule vers firefox`, `passe à word` | Active une application ouverte |
| `liste les applications`, `quelles applications sont ouvertes` | Énonce les applications ouvertes |
| `liste les fenêtres`, `quelles fenêtres sont ouvertes` | Énonce les fenêtres ouvertes |
| `focus sur <nom>`, `mets le focus sur <nom>`, `change de fenêtre <nom>` | Active la fenêtre |
| `maximise la fenêtre`, `agrandis` | Maximise |
| `minimise la fenêtre`, `réduis`, `cache la fenêtre` | Minimise |
| `restaure la fenêtre`, `taille normale` | Restaure |
| `fenêtre à gauche`, `ancre à droite`, `fenêtre en haut`, `fenêtre en bas` | Ancres la fenêtre à un bord |
| `arrange les fenêtres côte à côte`, `divise l'écran` | Deux fenêtres côte à côte (Win+Gauche, puis Win+Droite) |
| `arrange les fenêtres en cascade` | Fenêtres en cascade |
| `ferme la fenêtre`, `ferme l'application` | Ferme (Alt+F4) ; l'application peut demander d'enregistrer |
| `affiche le bureau`, `va au bureau`, `bureau` | Affiche le bureau |
| `affiche toutes les fenêtres`, `vue des tâches` | Vue des tâches (Win+Tab) |
| `bureau suivant`, `bureau précédent`, `nouveau bureau`, `ferme le bureau` | Bureaux virtuels |
| `déplace vers écran 2`, `mets sur l'écran principal` | Fenêtre sur un autre écran |
| `étends l'affichage`, `duplique l'affichage`, `écran principal uniquement` | Mode d'affichage |
| `combien d'écrans` | Nombre d'écrans |
| `verrouille l'écran`, `lock` | Verrouille la session |
| `capture la fenêtre active` | Capture de la fenêtre active |

Lancement d'une application absente (Windows) : Whisp cherche son entrée dans la liste des
applications du menu Démarrer (nom exact, puis début du nom, puis mots entiers du nom :
`code` trouve Visual Studio Code) et la lance par son identifiant, **sans saisir le nom au
clavier**. Un nom qui ne correspond à aucune application est signalé introuvable ; rien
n'est ouvert. Auparavant le nom était tapé dans la recherche Windows, suivie de Entrée, qui
ouvrait le premier résultat — souvent sur le web.

### Visioconférence (Google Meet, Zoom, Teams)

L'application doit être **au premier plan** : la nommer dans la phrase (« dans Teams »,
« sur Meet ») choisit le raccourci à envoyer, mais ne l'y amène pas. Sinon Whisp répond que
l'application n'est pas au premier plan — ou qu'aucune visioconférence n'est ouverte — sans
envoyer de raccourci. Les raccourcis activent et désactivent le même élément : dites le
verbe entier (`couper`, `activer`, `désactiver`) pour que l'annonce soit juste.

| À dire | Effet |
| --- | --- |
| `couper le micro dans teams`, `activer le micro`, `désactiver le micro` | Micro |
| `couper la caméra sur meet`, `activer la vidéo`, `désactiver la caméra` | Caméra |
| `lever la main dans zoom`, `lève la main` | Lever la main |
| `partage écran`, `partager mon écran` | Partage d'écran |
| `afficher les participants`, `afficher conversation` (ou `afficher le chat`) | Panneaux |
| `quitter la réunion`, `raccrocher`, `fin de réunion` | Quitter |
| `activer les sous-titres`, `masquer les sous-titres` (Meet au premier plan) | Sous-titres |
| `épingler participant` (Meet au premier plan) | Épingler ou détacher |
| `muet`, `couper le son` (sans « micro ») | Coupe ou réactive le son du système |

## 5. 🌐 Navigateur

| À dire | Effet |
| --- | --- |
| `ouvre le navigateur`, `ouvre chrome`, `lance firefox` | Ouvre le navigateur sur Google |
| `va sur youtube`, `ouvre github`, `visite wikipedia` | Ouvre un site connu (environ 190 : google, youtube, github, wikipedia, le monde, leboncoin, doctissimo, spotify, chatgpt…) ou une adresse (`va sur example.com`) |
| `cherche python tutorial` | Recherche Google ; `cherche X sur youtube`, `sur wikipédia` |
| `recherche sur google X`, `recherche sur youtube X`, `recherche sur wikipedia X`, `recherche sur amazon X`, `recherche sur stack overflow X`, `recherche sur github X` | Recherches |
| `nouvel onglet`, `ferme l'onglet`, `onglet suivant`, `onglet précédent`, `onglet numéro 3` | Onglets |
| `page précédente`, `retour` (seul) ; `page suivante`, `suivant` (seul) | Navigation |
| `actualise la page`, `rafraîchis` | Actualise |
| `va à l'adresse`, `barre d'adresse` | Sélectionne la barre d'adresse |
| `plein écran` | Plein écran |
| `duplique cet onglet` | Duplique l'onglet |
| `ajoute aux favoris` | Favori |
| `affiche l'historique`, `affiche les téléchargements` | Historique, téléchargements |
| `mode lecture` | Mode lecture (Firefox, Safari, Edge) |
| `navigation privée`, `incognito` | Navigation privée |
| `partage cette page` | Copie l'adresse |
| `ouvre gmail`, `ouvre ma boîte mail` | Gmail |

Les raccourcis d'onglets, d'actualisation et de pages n'ont de sens que dans un
navigateur : ils ne sont envoyés **que si un navigateur est au premier plan**. Sinon Whisp
répond « Aucun navigateur au premier plan », sans envoyer de touche (dans un terminal,
Ctrl+W fermait un onglet ; ailleurs, F5 relançait une exécution).

## 6. 🖱️ Souris et clavier

### Souris

| À dire | Effet |
| --- | --- |
| `clique sur enregistrer`, `clic sur le bouton` | Cherche l'élément à l'écran et clique ; introuvable, Whisp le dit sans cliquer |
| `clic`, `clic gauche`, `fais un clic` | Clic gauche |
| `clic droit`, `menu contextuel` | Clic droit |
| `double clic` | Double clic |
| `maintiens clic`, `relâche clic` | Maintien, relâchement |
| `déplace souris sur l'icône`, `souris vers la gauche` (±100 px), `déplace souris 500 300` | Déplacement |
| `souris en haut à gauche`, `souris au centre` | Coins et centre |
| `défile vers le bas`, `descends`, `vers le bas` ; `défile beaucoup vers le bas` | Défilement (3 crans, 5) |
| `défile vers le haut`, `monte` | Défilement |
| `glisse jusqu'à 500 300` | Glisser-déposer |
| `quelle est ma position souris` | Position |

### Clavier

| À dire | Effet |
| --- | --- |
| `entrer`, `valider`, `envoyer` | Entrée |
| `espace`, `retour`, `supprimer`, `échap`, `tabulation` | Touches |
| `haut`, `bas`, `gauche`, `droite`, `flèche vers le haut`, `ligne suivante` | Flèches |
| `début`, `fin`, `page haut`, `page bas`, `f5`…`f12`, `majuscule`, `ctrl`, `alt`, `windows` | Touches |
| `monte le volume`, `augmente le volume`, `plus fort` (seul) ; `baisse le volume`, `moins fort` (seul) | Volume du système, d'un cran. « réduis le volume » ne minimise pas la fenêtre — mais ne baisse pas le volume non plus : dites `baisse le volume` |
| `copier`, `coller`, `couper`, `tout sélectionner` | Édition |
| `annuler`, `rétablir` | Annuler (Ctrl+Z), rétablir |
| `enregistrer`, `imprimer`, `rechercher` | Raccourcis usuels |
| `point`, `virgule`, `point d'interrogation`, `parenthèse ouverte` | Ponctuation (en dehors de la dictée) |
| `raccourci word gras` | Raccourci de l'application nommée, envoyé seulement si elle est au premier plan |

Toutes les formes reconnues pour une touche : `appuie sur`, `appuyer sur`, `presse`,
`presser`, `touche`, `tape`, `taper` suivis de son nom (`tape entrée`, `presse échap`,
`tape espace`). Ce sont des touches du clavier : `tape espace` ne démarre pas la dictée.

### Texte et documents (dans l'application active)

`mets en gras`, `mets en italique`, `souligne le texte`, `aligne à gauche`, `centre le
texte`, `aligne à droite`, `justifie le texte` ; `nouveau document`, `ouvre un document`,
`enregistre le document`, `enregistre sous`, `imprime le document`, `ferme le document` ;
`lance la présentation`, `diapositive suivante`, `diapositive précédente`, `termine la
présentation` ; `ouvre word`, `ouvre excel`, `ouvre powerpoint`, `ouvre outlook`.

## 7. ♿ Accessibilité et lecture d'écran

| À dire | Effet |
| --- | --- |
| `active la grille vocale` | Découpe l'écran en 9 zones, désignées à l'oral (aucune grille n'est dessinée) |
| `5`, `grille 5`, `zone 5` | Choisit une zone (deux niveaux successifs) |
| `désactive la grille` | Ferme la grille |
| `défiler vers le haut`, `défiler vers le bas` | Défilement (la quantité est celle dite : `défiler vers le bas 5`) |
| `narrateur`, `active le narrateur` | Active le Narrateur Windows (Win+Ctrl+Entrée) ; `arrête le narrateur`, `désactive le narrateur` l'arrêtent |
| `lis l'écran`, `lire le contenu de l'écran` | Lit le texte de l'écran — nécessite Tesseract OCR avec le français (`fra`) installé sur la machine |
| `lis l'écran à partir de Bienvenue`, `lis depuis Connexion` | Lit à partir d'un mot |
| `décris l'écran`, `que vois-tu` | Description de l'écran par l'IA (clé Mistral) |

## 8. 📁 Fichiers et notes

Les chemins sont restreints à `~/Documents`, `~/Desktop`, `~/Downloads`, `~/Pictures`,
`~/Music`, `~/Videos`, `~/OneDrive` et aux dossiers temporaires. Un nom sans dossier
(`toto`, `projets/site`) se comprend dans `~/Documents`. Les accents sont acceptés ;
guillemets, apostrophe et caractères de shell sont refusés.

| À dire | Effet |
| --- | --- |
| `crée un dossier toto`, `nouveau dossier toto` | Crée le dossier |
| `crée un fichier texte rapport`, `crée un fichier notes` | Crée `rapport.txt`, `notes.txt` — sans écraser un fichier existant |
| `ouvre le dossier documents`, `ouvre le dossier téléchargements`, `ouvre le dossier projets` | Ouvre le dossier dans l'explorateur (`documents`, `bureau`, `téléchargements`, `images`, `musique`, `vidéos` : vos dossiers personnels) |
| `ouvre le fichier rapport.txt` | Ouvre le fichier avec son application. Pour un programme ou un script (`.exe`, `.bat`, `.cmd`, `.lnk`, `.ps1`, `.py`…), demande `confirme l'ouverture de X` |
| `copie le fichier a.txt vers b.txt`, `déplace le fichier a.txt vers b.txt` | Copie, déplace |
| `renomme le fichier a.txt en b.txt` | Renomme |
| `supprime le fichier a.txt` | Demande `confirme la suppression du fichier a.txt`, puis supprime |
| `supprime le dossier toto` | Supprime le dossier s'il est vide ; sinon Whisp demande `confirme la suppression du dossier toto`. Vos dossiers principaux ne sont jamais supprimés par la voix |
| `compresse le dossier toto`, `décompresse le fichier toto.zip` | Archive ; l'extraction ne peut rien écrire hors du dossier cible |
| `liste les fichiers dans le dossier projets` | Liste |
| `note rapide: réunion à 14 h`, `note rapide` | Crée `notes/note_<horodatage>.txt` |
| `ajoute à mes notes: …` | Ajoute au fichier du jour |
| `affiche mes notes`, `affiche mes notes d'aujourd'hui` | Ouvre le dossier ou le fichier du jour |

## 9. 🔍 Recherche web et questions

| À dire | Effet |
| --- | --- |
| `recherche sur google X` | Recherche Google |
| `cherche X`, `cherche X sur youtube`, `cherche X sur wikipédia` | Recherches |
| `définis X`, `définition de X` | Larousse |
| `recherche fichier X`, `trouve fichier X` | Recherche Windows (Win+F) |
| `traduis X` (sans langue) | Google Translate, en anglais |
| `explique-moi X`, `qu'est-ce que X`, `parle-moi de X`, `peux-tu me dire X` | Réponse de l'IA (clé Mistral) |

Les questions qui ont une réponse locale sont traitées sans IA : `quelle heure est-il`,
`quel jour sommes-nous`, `quelles sont les commandes`, `quels sont mes rappels`,
`quelles sont mes tâches`, `quelles fenêtres sont ouvertes`, `combien d'écrans`,
`combien de temps reste-t-il`, `où en est le minuteur`, `qu'est-ce que tu sais faire`.

## 10. 💻 Projets et développement

Les commandes de cette section s'exécutent **dans le projet courant**, jamais dans le
dossier de Whisp. Sans projet courant, Whisp explique comment en choisir un. Les dossiers
système, la racine de votre dossier personnel et ses dossiers cachés, le dépôt de Whisp et
son contenu sont refusés comme projet courant. Tous les sous-processus ont un délai.

### Projet courant

| À dire | Effet |
| --- | --- |
| `ouvre le projet mon-site` | Un dossier de `~/Projets`, ou un chemin complet |
| `change de projet X`, `définis le projet X`, `travaille sur le projet X` | Change de projet courant |
| `quel est mon projet` | Énonce le projet courant |
| `ferme le projet`, `plus de projet` | Plus de projet courant |

### Tâches (du projet courant)

| À dire | Effet |
| --- | --- |
| `ajoute une tâche préparer la réunion`, `nouvelle tâche X`, `créer une tâche X` | Ajoute |
| `liste les tâches`, `quelles sont mes tâches`, `mes tâches` (avec `à faire` ou `terminées`) | Liste |
| `termine la tâche 3`, `complète la tâche 3` | Marque comme terminée |
| `supprime la tâche 3`, `efface la tâche 3` | Supprime |

### Git

`git status`, `git init`, `git clone <url>`, `git add tout`, `git add <fichier>`,
`git commit avec message X`, `git pull`, `git push`, `git branch`, `git branch crée X`,
`git checkout X`, `git merge X`, `git diff`, `git log court`, `git stash`,
`git reset soft`. `git reset hard` demande `confirme git reset hard`.
`commit conventionnel feat scope X description Y`.

### Environnements, paquets, tests

`ouvre vs code`, `ouvre dossier dans vs code`, `vs code terminal intégré`,
`vs code palette de commandes`, `ouvre pycharm` ; `docker status`, `docker images`,
`lance conteneur docker X` ; `crée environnement virtuel X`, `active environnement virtuel X` ;
`installe package X`, `pip install X`, `liste des packages`, `npm install X`, `npm start` ;
`exécute script python X`, `lance les tests` ; `formate le code avec black`,
`vérifie le code avec flake8`.

### Développement web, bases de données, structure de projet

`lance serveur http`, `lance serveur flask`, `lance serveur django` ; `crée page html X`,
`crée style css X`, `crée script javascript X`, `crée composant react X`, `crée api rest X`,
`valide html` ; `crée base de données sqlite X`, `crée table X dans la base Y`,
`exécute requête sqlite SELECT … dans Y` (lecture seule), `exécute script sql X dans base Y`
(lecture seule ; un script qui écrit demande « confirme l'exécution du script »), `lance mysql`, `arrête mysql`,
`lance mongodb`, `sauvegarde base de données X` ; `crée structure de projet python X`,
`génère documentation`, `planifie sprint X`.

Les serveurs de développement n'écoutent que sur `127.0.0.1` ; ils s'arrêtent avec Whisp
ou sur `arrête les serveurs`. Un script SQL ne s'exécute par défaut qu'en lecture seule :
un script qui écrit demande `confirme l'exécution du script`. Les clients MySQL et
PostgreSQL ne demandent jamais le mot de passe au terminal (configurez `mysql_config_editor`
ou `.pgpass` / `pgpass.conf`). Aucune génération (structure de projet, documentation,
sprint, composant, page, CSS, JS, API) n'écrase de fichier existant.

### Concentration

| À dire | Effet |
| --- | --- |
| `active le mode concentration` | Annonce ce qui sera fermé et demande confirmation |
| `confirme mode concentration` | Demande la fermeture de Chrome, Firefox, Edge, Slack, Teams, Outlook |
| `désactive le mode concentration` | Désactive |

## 11. ⚡ Raccourcis personnalisés

Une phrase courte déclenche une action plus longue. À la voix :

```
Whisp, crée un raccourci mail pour ouvre gmail
→ « Raccourci « mail » créé : la commande « ouvre gmail ». Dites « mail » pour l'utiliser. »
Whisp, crée un raccourci signature pour le texte Cordialement
Whisp, crée un raccourci git pour le site github
Whisp, crée un raccourci recherche pour les touches ctrl majuscule f
Whisp, exécute le raccourci mail        Whisp, liste les raccourcis
Whisp, supprime le raccourci mail
```

- « pour <commande Whisp> » : la phrase est traitée comme si vous la disiez, sans le mot
  déclencheur (`coupe le micro dans Teams`, `git status`, `arrête le partage`…) ;
- « pour le texte … » : le texte est saisi, accents compris ;
- « pour le site … » : un site connu (`github`) ou une adresse `http://` ou `https://`.
  Toute autre forme est refusée ;
- « pour les touches … » : un raccourci clavier ;
- dire le nom du raccourci (`Whisp, mail`) revient à `exécute le raccourci mail`.

Les raccourcis se créent aussi depuis l'onglet **Raccourcis personnalisés** de la page
Configuration, avec les mêmes types plus le lancement d'une application (un `.exe` ou
`.lnk` local uniquement) et l'exécution d'un script `.py` de `~/.whisp/scripts`
(30 s maximum, sans bac à sable). Un raccourci ne peut pas se relancer lui-même.

### Alias

La page **Commandes** liste, pour chaque commande, les phrases qui la déclenchent. Toutes
sont reconnues : un alias vaut la phrase de référence de sa commande (`copie ça` →
`copier`, `ouvre un onglet` → `nouvel onglet`, `arrête de parler` → `stop`). La page
signale par « Sans effet » les rares groupes qu'aucune commande n'exécute encore
(déplacer ou redimensionner la fenêtre, glisser-déposer, éteindre ou redémarrer
l'ordinateur, changer de moteur vocal).

## 12. 🚫 Ce que Whisp ne sait pas faire

Ces commandes n'existent pas dans le code. Les demander n'a aucun effet (ouvre au mieux un
site) :

- **météo** (seul `va sur meteo france` ouvre le site) ;
- **musique et vidéo** : lecture, pause, piste suivante, un volume chiffré (`volume à
  40 %`) — le volume se règle par crans (`monte le volume`, `baisse le volume`) et
  `muet`, `couper le son` coupent le son du système ;
- **e-mail** : envoi, rédaction, lecture — seule l'ouverture de Gmail ou d'Outlook ;
- **éteindre ou redémarrer l'ordinateur**, luminosité, Wi-Fi ;
- **calcul** : `calcule`, `combien font…` (seule la calculatrice est ouverte) ;
- **zoom** (loupe) ;
- **agenda** (rendez-vous), **routines** ;
- `bonjour`, `répète` ;
- `mets à jour les dépendances` (ce n'est pas une commande ; pour les paquets,
  `installe package X` dans un projet courant), `réduis le volume` (dites `baisse le
  volume`) ;
- convertir des unités ou des devises.

---

*Pour l'installation, la configuration et le dépannage, voir le [README](../README.md) et
le [guide d'utilisation](utilisation.md).*
