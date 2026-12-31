# 🚁 FPV Sound

**Ta vidéo de drone FPV est muette ? Ce logiciel lui redonne le bruit des moteurs.**

Il lit les gaz affichés à l'écran (OSD) de ta vidéo DVR, image par image, et fabrique le son du drone qui va avec, comme s'il y avait un petit micro dessus.

![La fenêtre de FPV Sound, thème Classique](captures/classique.jpg)

- 🔒 **Tout se passe sur ton PC.** Ta vidéo n'est jamais envoyée sur internet.
- 🚁 **5 tailles de drone** (Tiny, 2"5, 3"5, 5", 7") et **5 batteries** (1S, 2S, 4S, 6S, 8S).
- 🌬️ **Vent et micro abîmé** réglables, pour un son de caméra embarquée.
- 🎬 **Tu récupères** la vidéo avec le son, ou le son seul en WAV ou MP3.
- 🎨 **4 looks** au choix.

---

## 📥 L'installer

Il te faut **Windows** et environ **500 Mo** de place.

1. Installe **Python** depuis [python.org/downloads](https://www.python.org/downloads/).
2. En haut de cette page GitHub, clique sur le bouton vert **Code**, puis sur **Download ZIP**.
3. Clic droit sur le fichier téléchargé, puis **Extraire tout**. ⚠️ Ne lance rien depuis l'intérieur du ZIP.
4. Dans le dossier extrait, double-clique sur **`LANCER.bat`**.

La première fois, il a besoin d'internet et de quelques minutes pour s'installer. Ensuite, il marche sans internet : double-clique juste sur `LANCER.bat`.

> **Windows affiche un écran bleu « Windows a protégé votre ordinateur » ?**
> Il prévient pour tout programme qu'il ne connaît pas. Si tu fais confiance à ce projet, clique sur *Informations complémentaires*, puis *Exécuter quand même*.

---

## 🎮 S'en servir

Suis les numéros à droite de la fenêtre, de haut en bas.

### 1. Choisis ta vidéo
Clique sur **Choisir la vidéo…** et prends ton DVR. Le pourcentage de gaz doit être affiché dessus.

### 2. Montre-lui où sont les gaz
- Fais glisser le curseur sous l'image jusqu'à bien voir les chiffres des gaz.
- Avec la souris, **dessine un rectangle autour de ces chiffres** : clique, garde appuyé, tire, lâche.

```
      ⟆   2 7          ←  ton écran
        ┌───────┐
      ⟆ │  2 7  │      ←  ton rectangle : les chiffres, pas l'icône
        └───────┘
```

⚠️ Si tu vois un seul chiffre (« 0 »), laisse la place pour le deuxième, **à gauche**.

Sous l'image, il écrit **« Je lis : 27 % »**. Bouge le curseur : si c'est pareil que sur l'image, c'est gagné. Sinon, redessine le rectangle.

### 3. Fais-lui lire toute la vidéo
Clique sur **Analyser la vidéo** et attends la fin de la barre en bas.

Une courbe apparaît : elle monte quand tu mets les gaz.
Les **bandes colorées** derrière la courbe sont les moments où il n'arrivait pas à lire. Là, il garde la dernière valeur.

#### Corriger la courbe (au clavier)
| Touche | Effet |
|---|---|
| **← →** | image d'avant / d'après (avec **Maj** : 10 images) |
| **Entrée** | pose une clé avec la valeur tapée |
| **Suppr** | retire la clé de cette image (point sur la courbe) |
| **Maj + Entrée** | même valeur sur tout le morceau |
| **Ctrl + Z** | annule la dernière correction |

Dans une bande colorée, les gaz varient tout seuls entre la dernière valeur lue, tes clés et la prochaine valeur lue.

#### Profil personnalisé (OSD custom)
À côté de **Modèle :**, choisis avec quoi analyser la vidéo : **Automatique** ou un de tes profils.

Pour créer un profil, clique sur **Profil personnalisé…**, puis **Créer un nouveau profil**. Montre-lui des images nettes et tape le nombre que tu vois, jusqu'à ce que les dix cases soient allumées. Une erreur de frappe ? **Annuler le dernier apprentissage**.

- On n'apprend rien au modèle **Automatique** : seuls les profils apprennent.
- Pour effacer un profil : sélectionne-le puis **Supprimer le profil sélectionné**.
- **Automatique** convient à l'OSD par défaut : DJI, ou analogique Betaflight.
- Une police très différente des polices habituelles peut ne pas être reconnue : corrige alors avec les clés.

### 4. Choisis ton drone
- La **taille** : Tiny, 2"5, 3"5, 5", 7".
- La **batterie** : 1S, 2S, 4S, 6S, 8S.
- **Vent** : à 0 % aucun vent ; plus à droite, plus de souffle, avec de grosses bourrasques vers 100 %.
- **Micro abîmé** : à gauche = son propre, à droite = son de petit micro pourri.

Tu ne sais pas ? Laisse les deux curseurs au milieu.

### 5. Écoute et enregistre
- **Écouter un aperçu** : joue 30 secondes à partir de l'endroit où tu es.
- **Enregistrer la vidéo avec le son** : une nouvelle vidéo, prête à partager.
- **Enregistrer le son seul** : un fichier WAV ou MP3, pour ton logiciel de montage.

Ta vidéo d'origine n'est jamais modifiée. 👍

---

## 🎨 Changer le look

En haut, clique sur **Thème**. Il s'en souvient la prochaine fois.

| Cyberpunk | Noir et blanc | Liquid glass |
|---|---|---|
| ![Thème Cyberpunk](captures/cyberpunk.jpg) | ![Thème Noir et blanc](captures/noir_et_blanc.jpg) | ![Thème Liquid glass](captures/liquid_glass.jpg) |

---

## 🧹 Faire le ménage

En haut, clique sur **Nettoyer…**. Une liste s'ouvre avec la place prise par chaque chose. Coche, puis clique sur **Supprimer**.

| Quoi | Taille habituelle | Coché d'avance ? |
|---|---|---|
| Restes d'aperçus et d'exports | rien, ou de 5 Mo à 1 Go si le logiciel a été coupé en plein travail | Oui |
| Fichiers internes de Python | moins de 1 Mo | Oui |
| Courbes des gaz déjà lues | moins de 1 Mo par vidéo | Non : tes corrections sont dedans |
| Anciens chiffres appris (avant les profils) | moins de 1 Mo | Non : il oublierait ce que tu lui as montré |

⚠️ C'est définitif : ça ne passe pas par la corbeille.
Tes vidéos et tes enregistrements ne sont **jamais** touchés. Ne supprime pas toi-même le dossier `.venv` (environ 440 Mo) : le logiciel en a besoin.

---

## 🩹 Ça ne marche pas ?

| Le problème | Quoi faire |
|---|---|
| « Je lis » donne un mauvais nombre | Redessine le rectangle, plus serré, sans l'icône ni les autres chiffres autour. |
| Un petit morceau de la courbe est faux | Voir **Corriger la courbe** plus haut. |
| Il ne reconnaît presque rien (écriture différente) | Clique sur **Profil personnalisé**, crée un profil et suis les gestes de la fenêtre, jusqu'à ce que les dix cases soient allumées. |
| Il lit moins bien depuis que je lui ai appris des chiffres | Choisis le modèle **Automatique**, ou clique sur **Annuler le dernier apprentissage**. |
| Le bruit continue alors que j'ai désarmé | L'écran n'affiche plus les gaz, donc il garde la dernière valeur. Clique sur ce morceau de courbe, tape `0`, puis **Maj + Entrée**. |
| Je n'entends plus rien quand le drone est posé | C'est voulu. Décoche **Couper les moteurs si 0 % plus de 4 s**. |
| La fenêtre ne s'ouvre pas | Supprime le dossier `.venv` et relance `LANCER.bat` avec internet : il réinstalle tout. |

---

## ⚠️ Bon à savoir

- Le son est **calculé**, pas enregistré. Il suit les gaz, mais les régimes moteur sont des estimations : ce n'est pas le vrai son de ton drone.
- Il a été essayé sur des OSD Betaflight, analogique et numérique. Avec une autre écriture, passe par **Profil personnalisé**.
- Le bruit du vent et les petites variations dans les virages viennent des mouvements de l'image.
- Les profils sont gardés dans le dossier `profils`.
- Les courbes déjà lues sont gardées dans le dossier `courbes`. Si tu rouvres la même vidéo, il te propose de les reprendre.
- « Tiny » correspond à un whoop de 75 mm avec des hélices à deux pales.

---

## 🤓 Pour les développeurs

Python et tkinter, testé avec Python 3.15 sous Windows 11. Les bibliothèques sont dans `requirements.txt` ; ffmpeg est fourni par `imageio-ffmpeg`.

| Fichier | Rôle |
|---|---|
| `LANCER.bat` | Installe tout la première fois, puis lance le logiciel |
| `app.py` | Fenêtre et enchaînement des étapes |
| `interface.py` | Thèmes, boutons et curseurs dessinés avec Pillow |
| `lecture_gaz.py` | Lecture des chiffres de l'OSD, nettoyage de la courbe |
| `video.py` | Lecture de la vidéo, analyse, export |
| `moteur_son.py` | Synthèse du son |
| `nettoyage.py` | Suppression des fichiers inutiles |
| `chiffres.npz` | Modèles des chiffres, indispensable |

---

## 🆕 Les nouveautés

Voir le [changelog](CHANGELOG.md).

---

## 📄 Licence

[MIT](LICENSE) : tu peux utiliser, modifier et partager ce logiciel librement, à condition de garder le texte de la licence. Il est fourni sans garantie.

Les bibliothèques installées par `LANCER.bat` (dont ffmpeg) ont leurs propres licences.
