# 🎙️ Recette vocale — phrases à essayer au microphone

La reconnaissance vocale de Whisp **n'a pas encore été validée avec un vrai
microphone**. Les versions récentes ont corrigé des dizaines de défauts vocaux
(mot déclencheur, nombres, arrêt de la voix, dictée…), mais ces correctifs sont
couverts par des tests qui **simulent** les moteurs : aucun test n'entend une
vraie voix dans une vraie pièce.

Cette page est une liste de phrases à dire, pour vérifier en **une dizaine de
minutes** que ce qui a été corrigé fonctionne réellement.

## Ce qui est attendu de vous

- Faites les essais **dans l'ordre**, avec **l'interface web ouverte** sur le
  journal (page d'accueil). Le journal montre la phrase telle que Whisp l'a
  entendue et sa réponse : sans lui, impossible de savoir si un défaut vient de
  la reconnaissance (mal entendu) ou de la commande (mal exécutée).
- Pour chaque ligne, comparez ce qui se passe avec la colonne **Attendu**, et
  **notez ce qui en diffère** : la phrase affichée dans le journal, la réponse de
  Whisp, l'action observée. Un essai conforme n'a rien à faire noter.
- Deux sortes d'écart, à distinguer dans vos notes :
  - **mal entendu** : le journal montre un autre texte que celui que vous avez dit
    (reconnaissance) ;
  - **mal exécuté** : le journal montre le bon texte, mais la réponse ou l'action
    est fausse (commande).
- À la fin, un modèle de relevé est proposé en bas de page. Merci de le joindre à
  un [ticket](https://github.com/duan78/whisp/issues), avec votre microphone, vos
  haut-parleurs (ou casque), votre version de Python et le moteur de
  reconnaissance utilisé.

## Avant de commencer (deux minutes)

- [ ] Whisp est installé et lancé (`python main.py`), le modèle Vosk est en place
  (`python install_vosk_model.py`) et l'interface est ouverte.
- [ ] Moteur de reconnaissance : **Vosk** (page Configuration → Reconnaissance
  vocale). Moteur de synthèse : Piper ou voix du système.
- [ ] Une fenêtre du **Bloc-notes** est ouverte, avec un fichier vide, curseur en
  haut à gauche. Elle servira à la dictée et à détecter des touches envoyées à
  tort.
- [ ] Un fichier à sacrifier existe : `recette-whisp.txt`, créé dans votre dossier
  `Documents` (vide, il sera supprimé à l'essai 7.1).
- [ ] Regardez l'heure : les essais 2.2 et 2.3 annoncent une heure à venir.

**Règles pour tous les essais**

- Sauf mention contraire, préfixez la phrase par « **Whisp,** ».
- Attendez la **fin** de la réponse de Whisp avant de parler : pendant une
  lecture, et encore 0,6 s après, le micro ignore exprès ce qu'il entend
  (l'assistant ne doit pas se réécouter).
- Si Whisp vous pose une question, répondez sans le mot déclencheur (« oui »,
  « non »). Sans réponse en quinze secondes, il renonce et reste actif.
- Gardez la souris hors des coins de l'écran : c'est l'arrêt d'urgence.

---

## 1. Démarrage

| N° | À dire | Attendu |
| --- | --- | --- |
| 1.1 | *(rien, au lancement)* | Whisp annonce « L'assistant vocal est prêt. Pour me parler, dites Whisp, puis votre commande. » À la suite du salut, le journal **ne montre aucune commande exécutée**, aucune réponse « Commande non reconnue », rien ne s'ouvre ni ne se ferme. (Si le micro a entendu le salut, la seule ligne possible est « Commande ignorée : l'assistant était en train de parler ».) |
| 1.2 | « Whisp » *(seul)* | Un **bip**. Le journal : « Mot déclencheur détecté — je vous écoute. » |
| 1.3 | « quelle heure est-il » *(sans le mot, dans les dix secondes)* | L'heure est énoncée : la commande a été traitée sans le mot. |
| 1.4 | « quel jour sommes-nous » *(sans le mot, après coup)* | **Rien** : l'écoute ouverte par le mot seul ne vaut que pour la commande suivante. |
| 1.5 | « quelle heure est-il » *(sans le mot, sans avoir dit « Whisp » avant)* | **Rien**, sans réponse : ce qui se dit dans la pièce sans le mot est ignoré. |

## 2. Mots qui étaient tronqués, nombres

| N° | À dire | Attendu |
| --- | --- | --- |
| 2.1 | « Whisp, monte le volume » | Le son du système monte **d'un cran** ; réponse « Volume augmenté ». Le journal montre la commande entière. |
| 2.2 | « Whisp, baisse le volume » puis « Whisp, moins fort », « Whisp, plus fort » | Un cran de moins, un de moins, un de plus : « Volume baissé », « Volume baissé », « Volume augmenté ». Rien d'autre ne bouge (pas de défilement, pas de fenêtre réduite). |
| 2.3 | « Whisp, disque dur » | Le journal montre « disque dur » **entier**. Whisp répond « Commande non reconnue » : aucune commande ne porte ce nom (le mot n'est plus coupé en « que dur »). |
| 2.4 | « Whisp, bonne nuit » | Whisp demande une **confirmation** : « Voulez-vous vraiment quitter l'assistant ? Répondez par oui ou non. » Répondez « non » : « D'accord, je reste à votre disposition. » |
| 2.5 | « Whisp, minuteur de quatre-vingt-dix minutes » | « Minuteur de 1 heure 30 minutes démarré. Il sonnera à … » — l'heure annoncée est l'heure actuelle **plus une heure et demie** (et non trente minutes plus tard). |
| 2.6 | « Whisp, combien de temps reste-t-il » | Le temps restant annoncé est proche d'« 1 heure 29 minutes ». |
| 2.7 | « Whisp, annule le minuteur » | « Minuteur annulé. » |
| 2.8 | « Whisp, rappelle-moi de tester dans cent vingt minutes » | « C'est noté : tester, dans 2 heures (à …). » L'heure entre parenthèses est l'heure actuelle **plus deux heures**. |
| 2.9 | « Whisp, supprime tous les rappels » | Le rappel d'essai est supprimé (il ne sonnera pas dans deux heures). |

## 3. Dictée

Le Bloc-notes est la fenêtre active. Ne dites pas le mot déclencheur pendant la
dictée : il n'y est pas requis.

| N° | À dire | Attendu |
| --- | --- | --- |
| 3.1 | « Whisp, écris » | « Mode dictée activé. Parlez maintenant, dites fin de dictée pour terminer. » Rien n'est encore saisi. |
| 3.2 | Cinq phrases, l'une après l'autre, en marquant un temps entre elles : « bonjour tout le monde », « ceci est un essai de dictée », « la réunion commence à quatorze heures », « merci de votre attention », « bonne journée » | Chaque phrase donne « Dictée en cours... (n caractères) » dans le journal. Le journal **ne montre pas le texte dicté** (il est personnel). |
| 3.3 | « fin de dictée » | Le Bloc-notes reçoit **un seul paragraphe** : les cinq phrases à la suite, dans l'ordre, **séparées par une espace simple** — aucun mot perdu, aucun mot collé au précédent, aucune espace doublée. La mise en forme ajoute la majuscule initiale et le point final. Réponse : « Mode dictée terminé. » |
| 3.4 | « Whisp, écris », puis, en une seule fois : « bonjour fin de dictée » | Le Bloc-notes reçoit « Bonjour. » : le mot dit **avec** la fin de dictée fait partie du texte. La dictée est terminée. |
| 3.5 | « Whisp, tape espace » | Une **espace** est saisie dans le Bloc-notes ; réponse « Touche Espace pressée ». La dictée **ne démarre pas** (pas de « Mode dictée activé »). |

## 4. Arrêt de la voix

| N° | À dire | Attendu |
| --- | --- | --- |
| 4.1 | « Whisp, aide », puis « stop » *pendant* que Whisp parle | La voix **s'arrête net**. Aucune réponse n'est ajoutée. Whisp reste ouvert. |
| 4.2 | « Whisp, aide », puis « arrête de parler » *pendant* la lecture | Même effet que 4.1. |
| 4.3 | « Whisp, aide », puis « merci » *pendant* la lecture | Même effet. |
| 4.4 | « stop » *(hors lecture)* | **Rien** : pas de réponse, pas d'arrêt de l'assistant. |
| 4.5 | « merci » *(hors lecture)* | **Rien**. |
| 4.6 | « ok » *(hors lecture, aucune question en cours)* | **Rien**. |
| 4.7 | « Whisp, quelle heure est-il » | L'heure est répondue : Whisp tourne toujours. |

## 5. Pause, reprise, changement de moteur

| N° | À faire / dire | Attendu |
| --- | --- | --- |
| 5.1 | Cliquer sur **Pause** dans l'interface, puis dire « Whisp, quelle heure est-il » | Le journal : « Écoute vocale suspendue (pause) ». La commande **ne reçoit aucune réponse**. |
| 5.2 | Cliquer pour **reprendre**, puis dire « Whisp, quelle heure est-il » | La commande est répondue **rapidement** (le modèle n'est pas rechargé : pas d'attente de plusieurs secondes). |
| 5.3 | Page Configuration → Reconnaissance vocale : regarder le moteur affiché | C'est **Vosk**, le moteur réellement écouté. |
| 5.4 | Choisir un autre moteur (Google Speech, si votre Python est antérieur à 3.13), puis dire « Whisp, quelle heure est-il » | Le journal : « Changement du moteur STT vers … ». La commande est répondue **une seule fois** (pas deux réponses à la même phrase : deux moteurs n'écoutent pas en même temps). La page montre le nouveau moteur. *Google Speech envoie l'audio à Google : ne faites cet essai que si cela vous convient.* |
| 5.5 | Si l'étape 5.4 a été refusée | La carte du moteur indique **pourquoi** (PyAudio absent, modèle manquant, clé absente) ; l'écoute en cours n'a pas changé. |
| 5.6 | Revenir à **Vosk**, puis dire « Whisp, quelle heure est-il » | La commande est répondue une fois ; la page montre Vosk. |

## 6. Commandes qui envoyaient des touches ou cliquaient à tort

| N° | À faire / dire | Attendu |
| --- | --- | --- |
| 6.1 | Bloc-notes au premier plan : « Whisp, mets à jour les dépendances » | **Aucune touche** n'est envoyée au Bloc-notes : en particulier, aucune date ne s'y inscrit (F5 y insère l'heure). Whisp répond « Commande non reconnue » : cette phrase ressemblait à une actualisation, ce n'est pas une commande. |
| 6.2 | « Whisp, réduis le volume » | La fenêtre au premier plan **n'est pas réduite**. Whisp répond « Commande non reconnue » : cette formulation ne commande rien (pour baisser le son, dire « baisse le volume »). |
| 6.3 | « Whisp, actualise la page » *(Bloc-notes toujours au premier plan)* | Whisp répond « Aucun navigateur au premier plan : placez-le au premier plan et répétez la commande. » Aucune touche n'est envoyée. |
| 6.4 | « Whisp, mets à jour les dépendances » *(cette fois un navigateur au premier plan — page quelconque)* | Toujours **aucune touche** : la page du navigateur n'est pas rechargée. Réponse « Commande non reconnue ». |

## 7. Confirmations et sortie

| N° | À dire | Attendu |
| --- | --- | --- |
| 7.1 | « Whisp, supprime le fichier recette-whisp.txt » | Rien n'est supprimé. Réponse : « Le fichier « …recette-whisp.txt » va être supprimé définitivement. Dites « confirme la suppression du fichier recette-whisp.txt » pour le supprimer. » |
| 7.2 | « confirme la suppression du fichier recette-whisp.txt » | « Fichier '…' supprimé ». Le fichier n'existe plus. |
| 7.3 | « Whisp, fini » | Whisp demande une **confirmation** : « Voulez-vous vraiment quitter l'assistant ? Répondez par oui ou non. » |
| 7.4 | « non » | « D'accord, je reste à votre disposition. » Whisp tourne toujours. |
| 7.5 | « Whisp, quitte l'assistant », puis laisser s'écouler quinze secondes | « Aucune réponse reçue. L'assistant reste actif. » Whisp tourne toujours. |

---

## Relevé

À recopier dans le ticket (supprimez les lignes conformes) :

```
Microphone :
Haut-parleurs / casque :
Python :            Moteur de reconnaissance : Vosk / autre :
Système : Windows 10 / 11, autre :

Essai n°  |  Texte affiché dans le journal  |  Réponse / action observée  |  mal entendu / mal exécuté
---------|--------------------------------|-----------------------------|---------------------------
         |                                |                             |
```

## Ce que ces essais ne couvrent pas

- La précision de la reconnaissance sur de longues phrases, le bruit ambiant, les
  accents et débits différents : cinq phrases de dictée ne suffisent pas à les
  juger.
- Les moteurs Google Speech et Whisper (un seul changement de moteur est
  proposé), la synthèse Coqui, macOS.
- Les commandes à effet sur le poste (fenêtres, souris, mise en veille) : elles
  sont laissées à des essais séparés, un par famille de commandes.

Pour continuer, la référence des commandes se trouve dans [commands.md](commands.md) ;
les réglages dans [configuration.md](configuration.md).
