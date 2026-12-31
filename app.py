"""FPV Sound : ajoute le son du drone sur une vidéo DVR. Tout se passe sur ce PC."""
import hashlib
import json
import os
import queue
import sys
import tempfile
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, simpledialog

try:
    import winsound
except ImportError:
    winsound = None
import cv2
import numpy as np
from PIL import Image, ImageTk

import interface as ui
import lecture_gaz as lg_
import moteur_son as ms
import nettoyage
import video as vd

ICI = os.path.dirname(os.path.abspath(__file__))
COURBES = os.path.join(ICI, "courbes")
REGLAGES = os.path.join(ICI, "reglages.json")
LARG, HAUT = 1100, 724       # plus petite taille de la fenêtre, avant mise à l'échelle
AUTO = "Automatique"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("FPV Sound")
        # taille des textes et boutons selon l'écran, sans jamais dépasser sa hauteur
        self.s = min(self.winfo_fpixels("1i") / 96, (self.winfo_screenheight() - 90) / HAUT, (self.winfo_screenwidth() - 20) / LARG)
        S = lambda v: int(v * self.s)
        self.minsize(S(LARG), S(HAUT))
        self.geometry(f"{min(S(1300), self.winfo_screenwidth() - 20)}x{min(S(820), self.winfo_screenheight() - 90)}")
        self.video = self.zone = self.lecteur = self.res = self.son = None
        self.cle_son = None
        self.img_i = 0
        self.occupe = self.stop = self.joue = False
        self.exemples = []
        self.cles = {}          # images clés posées à la main : {image de la courbe: gaz}
        self.historique = []    # corrections annulables : (courbe lue, clés)
        self.appris = []        # apprentissages annulables : contenu du profil avant chacun
        self.appr = None        # fenêtre « Profil personnalisé »
        self.profil = self._profil_memorise()     # None : modèle automatique
        self.q = queue.Queue()
        self.wav_tmp = os.path.join(tempfile.gettempdir(), f"fpvsound_apercu_{os.getpid()}.wav")
        self._construire()
        self._clavier()
        self._maj_choix()
        self._etat()
        self.protocol("WM_DELETE_WINDOW", self._quitter)
        self.after(40, self._pompe)

    # ------------------------------------------------------------ interface
    def _construire(self):
        self.nom_theme = tk.StringVar(value=self._reglages().get("theme", "Classique"))
        if self.nom_theme.get() not in ui.THEMES:
            self.nom_theme.set("Classique")
        T = self.toile = ui.Toile(self, self.nom_theme.get(), self.s)
        T.pack(fill="both", expand=True)
        self.places = []        # (élément, fonction) : position dans la colonne de droite

        def mettre(e, x, y, w, h):
            self.places.append((e, x, y, w, h))
            return e

        def titre(n, texte, y):
            mettre(ui.Texte(T, texte, "titre", 15, True, section=n - 1), 0, y, 364, 20)

        # en-tête et colonne de gauche
        self.l_titre = ui.Texte(T, "FPV SOUND", "titre", 21, True, "w")
        self.b_theme = ui.Bouton(T, "Thème ▾", self._menu_theme)
        self.b_menage = ui.Bouton(T, "Nettoyer…", self._menage)
        self.info = ui.Texte(T, "Bienvenue ! Commence par l'étape 1, à droite.", "texte", 14)
        self.barre = ui.Barre(T)
        self.lit = ui.Texte(T, "", "ok", 16, True, "e")
        self.l_image = ui.Texte(T, "", "doux", 12, ancre="e")
        self.curseur = ui.Glissiere(T, 0, 1, 0, self._glisse)
        self.courbe = tk.Canvas(T, highlightthickness=0, bd=0)
        self.courbe.bind("<Button-1>", self._clic_courbe)
        self.courbe.bind("<B1-Motion>", self._clic_courbe)
        self.ecran = tk.Canvas(T, highlightthickness=0, bd=0, cursor="crosshair")
        self.ecran.bind("<Button-1>", self._souris_bas)
        self.ecran.bind("<B1-Motion>", self._souris_bouge)
        self.ecran.bind("<ButtonRelease-1>", self._souris_haut)
        self.w_ecran = T.create_window(0, 0, anchor="nw", window=self.ecran)
        self.w_courbe = T.create_window(0, 0, anchor="nw", window=self.courbe)

        # colonne de droite, de haut en bas
        titre(1, "1. Ta vidéo", 0)
        self.b_ouvrir = mettre(ui.Bouton(T, "Choisir la vidéo…", self._ouvrir, True), 0, 24, 364, 34)
        titre(2, "2. Où sont les gaz ?", 72)
        mettre(ui.Texte(T, "Avec la souris, dessine un rectangle autour des chiffres des gaz, avec la place pour 2 chiffres "
                        "et sans l'icône.", "doux", 12), 0, 94, 364, 34)
        titre(3, "3. Lire les gaz", 126)
        self.b_analyser = mettre(ui.Bouton(T, "Analyser la vidéo", self._analyser, True, 2), 0, 150, 364, 34)
        mettre(ui.Texte(T, "Vraie valeur ici :", "doux", 12, ancre="w"), 0, 192, 100, 28)
        self.valeur = tk.Entry(T, width=4, bd=0, highlightthickness=1, justify="center")
        self.w_valeur = T.create_window(0, 0, anchor="nw", window=self.valeur)
        mettre(ui.Texte(T, "%  (étape facultative)", "doux", 12, ancre="w"), 160, 192, 204, 28)
        for i, (touche, effet) in enumerate((("← →", "image avant / après (Maj : 10)"),
                                             ("Entrée", "poser une clé avec la valeur tapée"),
                                             ("Maj + Entrée", "même valeur sur tout le morceau"),
                                             ("Suppr / Ctrl+Z", "retirer la clé / annuler"))):
            mettre(ui.Texte(T, touche, "texte", 12, True), 0, 225 + 17 * i, 110, 17)
            mettre(ui.Texte(T, effet, "doux", 12), 114, 225 + 17 * i, 250, 17)
        self.b_modele = mettre(ui.Bouton(T, "Modèle", lambda: self._menu_modele(self.b_modele), section=2), 0, 297, 188, 30)
        self.b_appr = mettre(ui.Bouton(T, "Profil personnalisé…", self._ouvrir_apprentissage, section=2), 194, 297, 170, 30)
        titre(4, "4. Ton drone", 334)
        self.taille, self.tension = tk.StringVar(value='5"'), tk.StringVar(value="6S")
        mettre(ui.Choix(T, self.taille, ms.TAILLES, self._drone_change, 3), 0, 356, 364, 28)
        mettre(ui.Choix(T, self.tension, ms.TENSIONS, self._drone_change, 3), 0, 389, 364, 28)
        self.l_conseil = mettre(ui.Texte(T, "", "doux", 12), 0, 421, 364, 18)
        self.vent, self.degr = tk.DoubleVar(value=50), tk.DoubleVar(value=50)
        for i, (nom, v) in enumerate((("Vent", self.vent), ("Micro abîmé", self.degr))):
            y = 440 + 25 * i
            mettre(ui.Texte(T, nom, "texte", 13, ancre="w"), 0, y, 100, 24)
            lab = mettre(ui.Texte(T, "50 %", "texte", 13, ancre="e"), 312, y, 52, 24)
            mettre(ui.Glissiere(T, 0, 100, 50, lambda x, v=v, lab=lab: (v.set(x), lab.config(text=f"{x:.0f} %")), 3), 100, y, 206, 24)
        self.couper = tk.BooleanVar(value=True)
        mettre(ui.Case(T, "Couper les moteurs si 0 % plus de 4 s", self.couper, section=3), 0, 492, 364, 26)
        self._drone_change()
        titre(5, "5. Le résultat", 524)
        self.b_jouer = mettre(ui.Bouton(T, "▶  Écouter un aperçu", self._jouer, section=4), 0, 546, 364, 32)
        self.b_video = mettre(ui.Bouton(T, "Enregistrer la vidéo avec le son", lambda: self._exporter(True), True, 4), 0, 584, 364, 32)
        self.b_audio = mettre(ui.Bouton(T, "Enregistrer le son seul", lambda: self._exporter(False), section=4), 0, 622, 262, 32)
        self.b_stop = mettre(ui.Bouton(T, "Annuler", self._annuler, section=4), 268, 622, 96, 32)
        self.attente = None
        T.bind("<Configure>", self._taille_change)

    # ------------------------------------------------------------ disposition et thèmes
    def _taille_change(self, e):
        if self.attente:
            self.after_cancel(self.attente)
        self.attente = self.after(60 if hasattr(self, "fond_ecran") else 1, self._disposer)

    def _disposer(self):
        self.attente = None
        T, S = self.toile, lambda v: int(v * self.s)
        W, H = T.winfo_width(), T.winfo_height()
        if W < 50 or H < 50:
            return
        m, pw = S(14), S(400)
        px = W - pw - m                                 # panneau de droite
        for e, x, y, w, h in self.places:
            e.place(px + S(18) + S(x), m + S(18) + S(y), S(w), S(h))
        T.coords(self.w_valeur, px + S(18 + 104), m + S(18 + 193))
        T.itemconfigure(self.w_valeur, width=S(48), height=S(26))
        L = px - 2 * m                                  # colonne de gauche
        self.l_titre.place(m, m, S(220), S(34))
        self.b_menage.place(m + L - S(110), m, S(110), S(34))
        self.b_theme.place(m + L - S(110 + 10 + 200), m, S(200), S(34))
        yi = H - m - S(56)
        self.info.place(m, yi, L, S(56))
        self.barre.place(m, yi - S(16), L, S(8))
        yc, hc = yi - S(16 + 10 + 150), S(150)
        ys = yc - S(8 + 28)
        self.curseur.place(m, ys, L - S(370), S(28))
        self.l_image.place(m + L - S(360), ys, S(130), S(28))
        self.lit.place(m + L - S(212), ys, S(212), S(28))
        ye = m + S(34 + 12)
        he = ys - S(8) - ye
        T.decor(W, H, [(px, m, pw, H - 2 * m, "panneau"), (m, ye, L, he, "cadre"), (m, yc, L, hc, "cadre")])
        b = S(9)
        for c, w, x, y, l, h in ((self.ecran, self.w_ecran, m, ye, L, he), (self.courbe, self.w_courbe, m, yc, L, hc)):
            T.coords(w, x + b, y + b)
            T.itemconfigure(w, width=l - 2 * b, height=h - 2 * b)
        self.fond_ecran = T.morceau(m + b, ye + b, L - 2 * b, he - 2 * b)
        self.fond_courbe = T.morceau(m + b, yc + b, L - 2 * b, hc - 2 * b)
        t = T.t
        self.valeur.config(bg=t["champ"], fg=t["texte"], insertbackground=t["texte"], font=T.police(13), highlightcolor=t["accent"],
                           highlightbackground=t["doux"], selectbackground=t["accent"], selectforeground=t["champ"],
                           disabledbackground=t["champ"], disabledforeground=t["eteint"])
        for c in (self.ecran, self.courbe):
            c.config(bg=t["panneau"])
        self.b_theme.config(text=f"Thème : {self.nom_theme.get()} ▾")
        self.update_idletasks()
        self._tracer()
        self._afficher()

    def _reglages(self):
        try:
            with open(REGLAGES, encoding="utf-8") as f:
                r = json.load(f)
            return r if isinstance(r, dict) else {}
        except (OSError, ValueError):
            return {}

    def _menu_theme(self):
        t = self.toile.t
        m = tk.Menu(self, tearoff=0, bg=t["champ"], fg=t["texte"], activebackground=t["accent"], activeforeground=t["champ"],
                    selectcolor=t["accent"], font=self.toile.police(14), bd=1)
        for nom in ui.THEMES:
            m.add_radiobutton(label=nom, value=nom, variable=self.nom_theme, command=self.changer_theme)
        b = self.b_theme
        m.tk_popup(self.toile.winfo_rootx() + b.x, self.toile.winfo_rooty() + b.y + b.h + 4)

    def changer_theme(self):
        self.toile.theme(self.nom_theme.get())
        self._disposer()
        self._montres()
        try:
            with open(REGLAGES, "w", encoding="utf-8") as f:
                json.dump({"theme": self.nom_theme.get()}, f, ensure_ascii=False)
        except OSError:
            pass            # dossier protégé : le thème marche, il ne sera juste pas retenu

    # ------------------------------------------------------------ nettoyage
    def _menage(self):
        S = lambda v: int(v * self.s)
        cats = nettoyage.categories([self.wav_tmp])
        W, ligne = S(600), S(58)
        H = S(150) + ligne * len(cats)
        d = self.d_menage = tk.Toplevel(self)
        d.withdraw()
        d.title("Nettoyer")
        d.transient(self)
        d.resizable(False, False)
        d.geometry(f"{W}x{H}+{self.winfo_rootx() + (self.winfo_width() - W) // 2}+{self.winfo_rooty() + max(0, (self.winfo_height() - H) // 2)}")
        T = ui.Toile(d, self.nom_theme.get(), self.s)
        T.pack(fill="both", expand=True)
        x, y = S(30), S(26)
        ui.Texte(T, "Que veux-tu supprimer ?", "titre", 17, True).place(x, y, W - 2 * x, S(24))
        y += S(36)
        coches = []

        def total():
            n = sum(nettoyage.taille(f) for v, f in coches if v.get())
            b.config(text=f"Supprimer ({nettoyage.lisible(n)})")
            b.state(["!disabled" if any(v.get() and f for v, f in coches) else "disabled"])

        def go():
            n, rates = nettoyage.supprimer([p for v, f in coches if v.get() for p in f])
            d.destroy()
            self.dire(f"Ménage fait : {nettoyage.lisible(n)} libérés." + (f" {rates} fichier(s) encore utilisés, je les ai laissés." if rates else ""), "ok")
        for _, nom, aide, coche, fichiers in cats:
            v = tk.BooleanVar(d, value=coche and bool(fichiers))
            coches.append((v, fichiers))
            c = ui.Case(T, nom, v, total, px=14)
            c.actif = bool(fichiers)
            c.place(x, y, S(420), S(26))
            ui.Texte(T, nettoyage.lisible(nettoyage.taille(fichiers)), "texte", 14, True, "e").place(W - x - S(110), y, S(110), S(26))
            ui.Texte(T, aide, "doux", 12).place(x + S(27), y + S(27), W - 2 * x - S(27), S(18))
            y += ligne
        ui.Texte(T, "Suppression définitive. Tes vidéos et tes enregistrements ne sont jamais touchés.", "doux", 12).place(x, y, W - 2 * x, S(18))
        y += S(28)
        b = self.b_supprimer = ui.Bouton(T, "Supprimer", go, True, 4)
        b.place(W - x - S(210), y, S(210), S(34))
        ui.Bouton(T, "Fermer", d.destroy).place(W - x - S(210 + 12 + 110), y, S(110), S(34))
        total()
        T.decor(W, H, [(S(10), S(10), W - S(20), H - S(20), "panneau")])
        d.bind("<Escape>", lambda e: d.destroy())
        d.deiconify()
        d.grab_set()
        d.focus_set()

    # ------------------------------------------------------------ clavier
    def _clavier(self):
        self._fleches(self)
        self._fleches(self.valeur)
        for w in (self, self.valeur):
            w.bind("<Return>", lambda e: self._corriger())
            w.bind("<KP_Enter>", lambda e: self._corriger())
            w.bind("<Shift-Return>", lambda e: self._corriger_bloc())
            w.bind("<Delete>", lambda e: self._retirer())
            w.bind("<Control-z>", lambda e: self._defaire())
            w.bind("<Control-Z>", lambda e: self._defaire())

    def _fleches(self, w):
        """← → : image précédente / suivante (Maj : 10 images)."""
        for touche, pas in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -10), ("<Shift-Right>", 10)):
            w.bind(touche, lambda e, pas=pas: self._pas(pas))

    def _pas(self, pas):
        if self.video and not self.joue:
            self._aller(self.img_i + pas, curseur=True)
            self._preremplir()
        return "break"      # sinon le curseur ou la case de saisie avanceraient aussi

    def _preremplir(self):
        """Met la valeur de l'image dans la case, sélectionnée : taper un nombre la remplace."""
        if self.res is None:
            return
        self.valeur.delete(0, "end")
        self.valeur.insert(0, f"{self.res['gaz'][self._vers_courbe(self.img_i)]:.0f}")
        self.valeur.select_range(0, "end")
        self.valeur.focus_set()

    def _etat(self):
        def e(b, ok):
            b.state(["!disabled" if ok else "disabled"])
        libre = not self.occupe and not self.joue
        e(self.b_ouvrir, libre)
        e(self.b_menage, libre)
        e(self.b_analyser, libre and self.lecteur is not None)
        self.valeur.config(state="normal" if libre and self.res is not None else "disabled")
        e(self.b_appr, libre and self.lecteur is not None)
        e(self.b_modele, libre)
        e(self.b_jouer, (libre and self.res is not None) or self.joue)
        self.b_jouer.config(text="■  Arrêter" if self.joue else "▶  Écouter un aperçu")
        e(self.b_video, libre and self.res is not None)
        e(self.b_audio, libre and self.res is not None)
        e(self.b_stop, self.occupe)
        if self.appr and getattr(self, "a_b", None):
            pret = libre and self.lecteur is not None
            for nom, b in self.a_b.items():
                e(b, {"modele": libre, "ok": pret and self.profil is not None, "defaire": libre and bool(self.appris),
                      "suppr": libre and self.profil is not None}.get(nom, pret))

    def dire(self, texte, ton="texte"):
        """ton : texte, ok, alerte ou erreur (la couleur dépend du thème)."""
        self.info.config(text=texte, ton=ton)

    def _drone_change(self):
        t, s = self.taille.get(), self.tension.get()
        c = ms.CONSEIL[t]
        self.l_conseil.config(text=f"En général : {c}." + ("" if s in c else f" {s} est inhabituel, mais ça marche quand même."))

    # ------------------------------------------------------------ tâches de fond
    def _lancer(self, travail, fin):
        """travail() tourne à côté pour ne pas figer la fenêtre ; fin(résultat) revient ici."""
        self.occupe, self.stop = True, False
        self.barre["value"] = 0
        self._etat()

        def go():
            try:
                self.q.put(("fin", fin, travail()))
            except vd.Annule:
                self.q.put(("annule", None, None))
            except Exception as ex:
                traceback.print_exc()
                self.q.put(("erreur", None, ex))
        threading.Thread(target=go, daemon=True).start()

    def _avance(self, x):
        if self.stop:
            raise vd.Annule
        self.q.put(("avance", None, x))

    def _pompe(self):
        try:
            while True:
                quoi, f, x = self.q.get_nowait()
                if quoi == "avance":
                    self.barre["value"] = x
                    continue
                self.occupe = False
                self.barre["value"] = 0
                if quoi == "fin":
                    f(x)
                elif quoi == "annule":
                    self.dire("Annulé.")
                else:
                    self.dire("Oups, ça n'a pas marché : " + str(x), "erreur")
                    messagebox.showerror("FPV Sound", f"Ça n'a pas marché :\n\n{x}")
                self._etat()
        except queue.Empty:
            pass
        self.after(40, self._pompe)

    def _annuler(self):
        self.stop = True
        self.dire("J'arrête dès que possible…")

    # ------------------------------------------------------------ 1. vidéo
    def _ouvrir(self):
        p = filedialog.askopenfilename(title="Choisis ta vidéo DVR", filetypes=[
            ("Vidéos", "*.mp4 *.mov *.avi *.mkv *.ts *.m4v *.mpg *.mpeg"), ("Tous les fichiers", "*.*")])
        if p:
            self.charger(p)

    def charger(self, p):
        try:
            v = vd.Video(p)
        except Exception as ex:
            messagebox.showerror("FPV Sound", str(ex))
            return
        self._fermer_apprentissage()
        self.video, self.zone, self.lecteur, self.res, self.son = v, None, None, None, None
        self.exemples, self.cles, self.historique, self.appris = [], {}, [], []
        self.curseur.config(to=max(1, v.n - 1))
        self.curseur.set(0)
        self._aller(0)
        self.dire("Avance avec le curseur jusqu'à une image où les gaz sont bien visibles, puis dessine un rectangle autour des chiffres.")
        m = self._fichier_courbe()
        if os.path.exists(m) and messagebox.askyesno("FPV Sound", "J'ai déjà lu les gaz de cette vidéo. Je reprends cette courbe ?"):
            with np.load(m) as z:
                self.res = {k: z[k] for k in ("t", "gaz", "tenu", "rot")}
                self.zone = tuple(int(x) for x in z["zone"])
                # les courbes enregistrées avant les images clés n'ont ni « base » ni « cles »
                self.res["base"] = z["base"] if "base" in z.files else self.res["gaz"].copy()
                if "cles" in z.files:
                    self.cles = {int(i): float(x) for i, x in z["cles"]}
            self.dire("Courbe rechargée. Choisis ton drone (étape 4), puis écoute ou enregistre.")
            self._calibrer(silencieux=True)
        self._tracer()
        self._afficher()
        self._etat()

    def _fichier_courbe(self):
        s = os.stat(self.video.chemin)
        c = hashlib.md5(f"{os.path.abspath(self.video.chemin)}|{s.st_size}|{int(s.st_mtime)}".encode()).hexdigest()[:10]
        nom = os.path.splitext(os.path.basename(self.video.chemin))[0]
        return os.path.join(COURBES, f"{nom}_{c}.npz")

    def _sauver_courbe(self):
        os.makedirs(COURBES, exist_ok=True)
        np.savez_compressed(self._fichier_courbe(), zone=np.array(self.zone),
                            cles=np.array(sorted(self.cles.items()), float).reshape(-1, 2),
                            **{k: self.res[k] for k in ("t", "gaz", "base", "tenu", "rot")})

    # ------------------------------------------------------------ affichage
    # Certains DVR perdent des images : on relie donc l'image affichée et la courbe par le TEMPS.
    def _vers_courbe(self, i):
        T = self.res["t"]
        return min(int(np.searchsorted(T, (i - .5) / self.video.fps)), len(T) - 1)

    def _vers_image(self, k):
        T = self.res["t"]
        return int(round(T[int(np.clip(k, 0, len(T) - 1))] * self.video.fps))

    def _aller(self, i, curseur=False):
        if not self.video:
            return
        self.img_i = int(np.clip(i, 0, self.video.n - 1))
        if curseur:
            self.curseur.set(self.img_i)
        self._afficher()
        self._repere()
        self._etat()

    def _glisse(self, v):
        if self.video and not self.joue and int(float(v)) != self.img_i:
            self._aller(float(v))

    def _afficher(self, f=None):
        if not hasattr(self, "fond_ecran"):     # fenêtre pas encore dessinée
            return
        if not self.video:
            self.ecran.delete("all")
            self.ecran.create_image(0, 0, anchor="nw", image=self.fond_ecran)
            self.ecran.create_text(self.ecran.winfo_width() / 2, self.ecran.winfo_height() / 2, text="Ta vidéo s'affichera ici",
                                   fill=self.toile.t["doux"], font=self.toile.police(14))
            return
        W, H = max(50, self.ecran.winfo_width()), max(50, self.ecran.winfo_height())
        f = self.video.image(self.img_i) if f is None else f
        self.k = min(W / self.video.w, H / self.video.h)
        w, h = max(1, int(self.video.w * self.k)), max(1, int(self.video.h * self.k))
        self.ox, self.oy = (W - w) // 2, (H - h) // 2
        g = cv2.cvtColor(cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        self.photo = ImageTk.PhotoImage(Image.fromarray(g))
        self.ecran.delete("all")
        self.ecran.create_image(0, 0, anchor="nw", image=self.fond_ecran)
        self.ecran.create_image(self.ox, self.oy, anchor="nw", image=self.photo)
        if self.zone:
            x, y, zw, zh = self.zone
            self._rect(x, y, x + zw, y + zh)
            if not self.joue:
                self._loupe(f)
        t, ton = "", "ok"
        if self.res is not None:
            k = self._vers_courbe(self.img_i)
            t = f"Gaz : {self.res['gaz'][k]:.0f} %" + self._etiquette(k)
            ton = "alerte" if k in self.cles else "ok"
        elif self.lecteur and not self.occupe:
            v = self.lecteur.lire(self.lecteur.decouper(f))[0]
            t = "Je lis : " + ("illisible" if v is None else f"{v} %")
        self.lit.config(text=t, ton=ton)
        self.l_image.config(text=f"Image {self.img_i + 1} / {self.video.n}")
        self._maj_apprentissage(f)

    def _etiquette(self, k):
        if k in self.cles:
            return " (clé)"
        if not self.res["tenu"][k]:
            return ""
        a, b = lg_.bloc_autour(self.res["tenu"], k)
        return " (variation)" if any(a <= i <= b for i in self.cles) else " (maintenu)"

    def _rect(self, x0, y0, x1, y1):
        k = self.k
        self.ecran.delete("zone")
        self.ecran.create_rectangle(self.ox + x0 * k, self.oy + y0 * k, self.ox + x1 * k, self.oy + y1 * k,
                                    outline=self.toile.t["courbe"], width=2, tags="zone")

    def _loupe(self, f):
        """Agrandit la zone choisie dans un coin de l'écran, loin de la zone elle-même."""
        x, y, w, h = self.zone
        c = f[y:y + h, x:x + w]
        if not c.size:
            return
        k = min(200 / w, 90 / h)
        c = cv2.cvtColor(cv2.resize(c, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB)
        self.photo2 = ImageTk.PhotoImage(Image.fromarray(c))
        W, H = self.ecran.winfo_width(), self.ecran.winfo_height()
        gauche = self.ox + (x + w / 2) * self.k > W / 2
        X, Y = (8 if gauche else W - c.shape[1] - 8), H - c.shape[0] - 8
        self.ecran.create_image(X, Y, anchor="nw", image=self.photo2)
        self.ecran.create_rectangle(X, Y, X + c.shape[1], Y + c.shape[0], outline=self.toile.t["courbe"])

    def _tracer(self):
        if not hasattr(self, "fond_courbe"):
            return
        c, th, po = self.courbe, self.toile.t, self.toile.police
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=self.fond_courbe)
        W, H = c.winfo_width(), c.winfo_height()
        if self.res is None:
            c.create_text(W / 2, H / 2, text="La courbe des gaz apparaîtra ici", fill=th["doux"], font=po(14))
            return
        g, tenu, n = self.res["gaz"], self.res["tenu"], len(self.res["gaz"])
        X = lambda i: i / max(1, n - 1) * (W - 1)
        Y = lambda v: H - 8 - v / 100 * (H - 16)
        d = np.flatnonzero(np.diff(np.concatenate([[0], tenu.astype(int), [0]])))
        for a, b in zip(d[::2], d[1::2]):
            c.create_rectangle(X(a), 0, max(X(b), X(a) + 1), H, fill=th["tenu"], width=0)
        for v in (0, 50, 100):
            c.create_line(0, Y(v), W, Y(v), fill=th["grille"])
            c.create_text(4, Y(v), text=f"{v} %", fill=th["doux"], anchor="sw" if v < 100 else "nw", font=po(11))
        pas = max(1, n // (3 * max(W, 1)))
        pts = [q for i in range(0, n, pas) for q in (X(i), Y(g[i]))]
        if len(pts) >= 4:
            if th["style"] == "cyber":      # lueur sous la courbe
                c.create_line(*pts, fill="#0b4f73", width=5 * self.s)
            c.create_line(*pts, fill=th["courbe"], width=1.6 * self.s)
        r = 4 * self.s
        for k, v in self.cles.items():
            if k < n:
                c.create_oval(X(k) - r, Y(v) - r, X(k) + r, Y(v) + r, fill=th["cle"], outline=th["champ"])
        i = c.create_text(W - 6, 4, text="illisible : valeur précédente gardée" + ("   ●  image clé" if self.cles else ""), fill=th["doux"], anchor="ne", font=po(11))
        x0, y0, x1, y1 = c.bbox(i)
        c.create_rectangle(x0 - 18, y0 - 1, x1 + 3, y1 + 1, fill=th["champ"], outline="")
        c.create_rectangle(x0 - 14, y0 + 3, x0 - 5, y1 - 3, fill=th["tenu"], outline=th["doux"])
        c.tag_raise(i)
        self._repere()

    def _repere(self):
        self.courbe.delete("rep")
        if self.res is not None:
            x = self._vers_courbe(self.img_i) / max(1, len(self.res["gaz"]) - 1) * (self.courbe.winfo_width() - 1)
            self.courbe.create_line(x, 0, x, self.courbe.winfo_height(), fill=self.toile.t["repere"], width=2, tags="rep")

    def _clic_courbe(self, e):
        if self.res is not None and not self.joue:
            x = e.x / max(1, self.courbe.winfo_width() - 1) * (len(self.res["gaz"]) - 1)
            # un clic tout près d'un point jaune va exactement sur cette clé
            proche = min(self.cles, key=lambda i: abs(i - x), default=None)
            if proche is not None and abs(proche - x) <= 4 * len(self.res["gaz"]) / max(1, self.courbe.winfo_width()):
                x = proche
            self._aller(self._vers_image(x), curseur=True)
            self._preremplir()

    # ------------------------------------------------------------ 2. zone
    def _vers_video(self, e):
        return (float(np.clip((e.x - self.ox) / self.k, 0, self.video.w)), float(np.clip((e.y - self.oy) / self.k, 0, self.video.h)))

    def _souris_bas(self, e):
        self.dep = self._vers_video(e) if self.video and not self.occupe and not self.joue else None

    def _souris_bouge(self, e):
        if getattr(self, "dep", None):
            self._rect(*self.dep, *self._vers_video(e))

    def _souris_haut(self, e):
        if not getattr(self, "dep", None):
            return
        (x0, y0), (x1, y1) = self.dep, self._vers_video(e)
        self.dep = None
        x0, x1, y0, y1 = int(min(x0, x1)), int(max(x0, x1)), int(min(y0, y1)), int(max(y0, y1))
        if x1 - x0 < 10 or y1 - y0 < 8:
            self._afficher()
            return
        if self.res is not None and not messagebox.askyesno("FPV Sound", "Changer de zone efface la courbe actuelle (tes images clés sont gardées). On continue ?"):
            self._afficher()
            return
        self.zone, self.res, self.son, self.lecteur = (x0, y0, x1 - x0, y1 - y0), None, None, None
        self.exemples = []
        self._fermer_apprentissage()
        self._tracer()
        self._calibrer()

    def _calibrer(self, silencieux=False, apres=None):
        if not silencieux:
            self.dire("Je cherche les chiffres dans ta zone… (quelques secondes)")

        def fin(lec):
            self.lecteur = lec
            if not silencieux:
                if lec.sur:
                    self.dire("Chiffres trouvés ! Bouge le curseur : « Je lis » doit être égal aux gaz de l'image. "
                              "Si c'est bon, clique sur « Analyser la vidéo ».", "ok")
                else:
                    self.dire("Je ne reconnais pas bien ces chiffres. Redessine un rectangle bien serré autour des chiffres seuls. "
                              "Si ça ne suffit pas, ouvre « Profil personnalisé » (étape 3).", "alerte")
            self._afficher()
            if apres:
                apres()
        chemin, zone, profil = self.video.chemin, self.zone, self.profil
        self._lancer(lambda: vd.calibrer(chemin, zone, profil=profil), fin)

    # ------------------------------------------------------------ 3. analyse
    def _analyser(self):
        chemin, lec = self.video.chemin, self.lecteur
        self.dire("Je regarde la vidéo image par image…")

        def fin(r):
            lu = 1 - r["tenu"].mean() if len(r["tenu"]) else 0
            if lu == 0:
                self.dire("Je n'ai réussi à lire les gaz sur aucune image. Redessine la zone, ou crée un « Profil personnalisé ».", "alerte")
                return
            r["base"] = r["gaz"].copy()
            r["gaz"] = lg_.appliquer_cles(r["base"], r["tenu"], self.cles)
            self.res, self.son, self.historique = r, None, []
            self._sauver_courbe()
            self._tracer()
            self._afficher()
            m = f"Fini ! Gaz lus sur {lu:.0%} des images ; ailleurs, j'ai gardé la valeur précédente. "
            if lu < .5:
                self.dire(m + "C'est peu : vérifie la courbe en cliquant dessus, et redessine la zone si besoin.", "alerte")
            else:
                self.dire(m + "Clique sur la courbe pour vérifier, puis choisis ton drone (étape 4).", "ok")
        self._lancer(lambda: vd.analyser(chemin, lec, self._avance, lambda: self.stop), fin)

    def _lire_valeur(self):
        try:
            v = int(self.valeur.get().strip().rstrip("%"))
            if 0 <= v <= 100:
                return v
        except ValueError:
            pass
        messagebox.showinfo("FPV Sound", "Tape d'abord la vraie valeur des gaz sur cette image : un nombre entre 0 et 100.")

    def _peut_corriger(self):
        return self.res is not None and not self.occupe and not self.joue

    def _memoriser(self):
        self.historique = self.historique[-49:] + [(self.res["base"].copy(), dict(self.cles))]

    def _corriger(self):
        """Entrée : pose une image clé sur l'image affichée."""
        if not self._peut_corriger():
            return "break"
        v = self._lire_valeur()
        if v is None:
            return "break"
        k = self._vers_courbe(self.img_i)
        self._memoriser()
        self.cles[k] = float(v)
        self._courbe_changee()
        self.valeur.select_range(0, "end")
        self.dire(f"Clé posée : {v} % sur l'image {self.img_i + 1}.  (Suppr pour la retirer, Ctrl + Z pour annuler)")
        return "break"

    def _retirer(self):
        """Suppr : retire la clé de l'image affichée."""
        if not self._peut_corriger():
            return None
        k = self._vers_courbe(self.img_i)
        if k not in self.cles:
            self.dire("Pas de clé sur cette image. Clique près d'un point jaune de la courbe pour y aller.")
            return "break"
        self._memoriser()
        del self.cles[k]
        self._courbe_changee()
        self._preremplir()
        self.dire("Clé retirée.  (Ctrl + Z pour annuler)")
        return "break"

    def _corriger_bloc(self):
        """Maj + Entrée : la même valeur sur tout le morceau illisible (ou toute la suite de même valeur)."""
        if not self._peut_corriger():
            return "break"
        v = self._lire_valeur()
        if v is None:
            return "break"
        base, tenu, i = self.res["base"], self.res["tenu"], self._vers_courbe(self.img_i)
        a, b = lg_.bloc_autour(tenu, i)
        if not tenu[i]:
            x, y = i, i
            while x > a and base[x - 1] == base[i]:
                x -= 1
            while y < b and base[y + 1] == base[i]:
                y += 1
            a, b = x, y
        dedans = [k for k in self.cles if a <= k <= b]
        if not messagebox.askyesno("FPV Sound", f"Mettre {v} % sur {b - a + 1} image(s) d'un coup ?"
                                   + (f"\n{len(dedans)} clé(s) seront remplacées." if dedans else "")):
            return "break"
        self._memoriser()
        for k in dedans:
            del self.cles[k]
        base[a:b + 1] = v
        self._courbe_changee()
        self.dire(f"{v} % sur {b - a + 1} image(s).  (Ctrl + Z pour annuler)")
        return "break"

    def _defaire(self):
        if not self._peut_corriger():
            return "break"
        if not self.historique:
            self.dire("Rien à annuler.")
            return "break"
        self.res["base"], self.cles = self.historique.pop()
        self._courbe_changee()
        self._preremplir()
        self.dire("Dernière correction annulée.")
        return "break"

    def _courbe_changee(self):
        self.res["gaz"] = lg_.appliquer_cles(self.res["base"], self.res["tenu"], self.cles)
        self.son = None
        self._sauver_courbe()
        self._tracer()
        self._afficher()
        self._etat()

    # ------------------------------------------------------------ profil personnalisé
    def _ouvrir_apprentissage(self):
        if self.appr:
            self.appr.lift()
            return
        w = self.appr = tk.Toplevel(self)
        w.withdraw()
        w.title("Profil personnalisé")
        w.resizable(False, False)
        w.transient(self)
        w.protocol("WM_DELETE_WINDOW", self._fermer_apprentissage)
        w.geometry(f"+{self.winfo_rootx() + 60}+{self.winfo_rooty() + 20}")
        w.bind("<Escape>", lambda e: self._fermer_apprentissage())
        self._fleches(w)
        self.a_valeur = None
        self._montres()
        w.deiconify()
        (self.a_valeur if self.profil else w).focus_set()

    def _montres(self):
        """(Re)dessine la fenêtre du profil selon le modèle et le thème choisis."""
        w = self.appr
        if not w:
            return
        S = lambda v: int(v * self.s)
        saisi = self.a_valeur.get() if self.a_valeur else ""
        for enfant in w.winfo_children():
            enfant.destroy()
        T = ui.Toile(w, self.nom_theme.get(), self.s)
        t = T.t
        W, H = 500, 736 if self.profil else 418
        x, L = 26, 448

        def mettre(e, px, py, l, h):
            e.place(S(px), S(py), S(l), S(h))
            return e

        def texte(contenu, y, h, ton="doux", px=12, gras=False):
            return mettre(ui.Texte(T, contenu, ton, px, gras), x, y, L, h)

        def bouton(contenu, commande, px, py, l, h, fort=False):
            return mettre(ui.Bouton(T, contenu, commande, fort), px, py, l, h)

        texte("Comment lire les chiffres ?", 24, 24, "texte", 16, True)
        b = self.a_b = {}
        nom = self.profil or AUTO
        b["modele"] = bouton(f"Modèle utilisé : {nom}  ▾", lambda: self._menu_modele(b["modele"]), x, 54, L, 34)
        texte("Automatique convient à l'OSD par défaut : DJI, ou analogique Betaflight. "
              "Pour un OSD personnalisé, utilise un profil.", 96, 34)
        b["nouveau"] = bouton("＋  Créer un nouveau profil…", self._nouveau_profil, x, 138, L, 32)
        b["suppr"] = bouton("Supprimer le profil sélectionné", self._supprimer_profil, x, 176, L, 32)
        self.a_valeur = self.a_loupe = self.a_lit = self.a_etat = None

        if not self.profil:
            texte("🔒  On n'apprend rien au modèle Automatique", 224, 22, "texte", 14, True)
            texte("Il lit mal tes chiffres, par exemple parce que ton OSD est modifié ? Crée un profil : "
                  "c'est à lui que tu montreras les chiffres, sans abîmer la lecture normale.", 250, 56)
            b["creer"] = bouton("Créer un profil", self._nouveau_profil, x, 314, L, 34, True)
            b["fin"] = bouton("Terminé : analyser la vidéo", self._finir_apprentissage, x, 356, L, 34)
        else:
            texte(f"Apprendre au profil « {self.profil} »", 224, 22, "ok", 14, True)
            texte("① Trouve une image bien nette (← → au clavier)", 252, 20, "texte", 13, True)
            self.a_loupe = tk.Label(T, bg=t["champ"], bd=0)
            T.create_window(S(W / 2), S(338), window=self.a_loupe)
            for i, (libelle, pas) in enumerate((("−1 s", -1.0), ("◀ image", -1), ("image ▶", 1), ("+1 s", 1.0))):
                n = lambda pas=pas: int(round(pas * self.video.fps)) if isinstance(pas, float) else pas
                bouton(libelle, lambda n=n: self._pas(n()), x + i * 113, 404, 109, 30)
            self.a_lit = texte("", 440, 18)
            texte("② Tape le nombre que TU vois, puis Entrée", 466, 20, "texte", 13, True)
            self.a_valeur = tk.Entry(T, bd=0, highlightthickness=1, justify="center", font=T.police(22, True), bg=t["champ"],
                                     fg=t["texte"], insertbackground=t["texte"], highlightcolor=t["accent"],
                                     highlightbackground=t["doux"], selectbackground=t["accent"], selectforeground=t["champ"])
            self.a_valeur.insert(0, saisi)
            T.create_window(S(x), S(490), anchor="nw", window=self.a_valeur, width=S(96), height=S(40))
            self.a_valeur.bind("<Return>", lambda e: self._apprendre())
            self._fleches(self.a_valeur)
            b["ok"] = bouton("Apprendre cette image", self._apprendre, x + 106, 492, L - 106, 36, True)

            texte("Chiffres que ce profil connaît", 542, 20, "texte", 13, True)
            garde = lg_.lire_profil(self.profil)[2]
            for d in range(10):        # cases : pleines quand le chiffre est appris
                case = ui.Bouton(T, str(d), lambda: None, d in garde)
                case.cliquable = False
                mettre(case, x + d * 45, 566, 41, 34)
            manque = " ".join(str(d) for d in range(10) if d not in garde)
            self.a_etat = texte(f"Il manque : {manque}" if manque else "Tous les chiffres y sont, bravo !", 608, 18)
            b["defaire"] = bouton("↶  Je me suis trompé : annuler le dernier apprentissage", self._desapprendre, x, 634, L, 32)
            b["fin"] = bouton("Terminé : analyser la vidéo", self._finir_apprentissage, x, 674, L, 34)

        T.pack(fill="both", expand=True)
        haut = max(0, min(self.winfo_rooty() + 20, self.winfo_screenheight() - S(H) - 80))
        w.geometry(f"{S(W)}x{S(H)}+{self.winfo_rootx() + 60}+{haut}")
        T.decor(S(W), S(H), [(S(10), S(10), S(W - 20), S(H - 20), "panneau")])
        self._etat()
        self._maj_apprentissage()

    def _fermer_apprentissage(self):
        if self.appr:
            self.appr.destroy()
            self.appr, self.a_b = None, {}

    def _finir_apprentissage(self):
        self._fermer_apprentissage()
        self._analyser()

    def _maj_apprentissage(self, f=None):
        """Met la loupe et « je lis » à jour avec l'image affichée."""
        if not self.appr or not self.a_loupe or not self.zone or self.joue:
            return
        x, y, w, h = self.zone
        c = (self.video.image(self.img_i) if f is None else f)[y:y + h, x:x + w]
        if not c.size:
            return
        k = min(440 * self.s / w, 120 * self.s / h)
        c = cv2.cvtColor(cv2.resize(c, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB)
        self.photo3 = ImageTk.PhotoImage(Image.fromarray(c))
        self.a_loupe.config(image=self.photo3)
        if self.lecteur and not self.occupe:
            v = self.lecteur.lire(self.lecteur.decouper(self.video.image(self.img_i)))[0]
            self.a_lit.config(text=f"Image {self.img_i + 1}. Le logiciel lit : " + ("illisible" if v is None else f"{v} %"))

    # ------------------------------------------------------------ profils d'OSD
    def _profil_memorise(self):
        """Le modèle choisi la dernière fois (None : automatique)."""
        try:
            with open(os.path.join(lg_.PROFILS, "_actif.txt"), encoding="utf-8") as f:
                nom = f.readline().strip()
        except OSError:
            return None
        return nom if nom in lg_.liste_profils() else None

    def _maj_choix(self):
        nom = self.profil or AUTO
        self.b_modele.config(text=f"Modèle : {nom if len(nom) <= 14 else nom[:13] + '…'}  ▾")

    def _menu_modele(self, bouton):
        t, T = self.toile.t, bouton.c
        m = tk.Menu(self, tearoff=0, bg=t["champ"], fg=t["texte"], activebackground=t["accent"], activeforeground=t["champ"],
                    selectcolor=t["accent"], font=self.toile.police(14), bd=1)
        self.choix_modele = tk.StringVar(value=self.profil or AUTO)
        for nom in [AUTO, *lg_.liste_profils()]:
            m.add_radiobutton(label=nom, value=nom, variable=self.choix_modele, command=lambda n=nom: self._choisir_profil(n))
        m.tk_popup(T.winfo_rootx() + bouton.x, T.winfo_rooty() + bouton.y + bouton.h + 4)

    def _activer(self, profil):
        self.profil, self.exemples, self.appris = profil, [], []
        os.makedirs(lg_.PROFILS, exist_ok=True)
        with open(os.path.join(lg_.PROFILS, "_actif.txt"), "w", encoding="utf-8") as f:
            f.write(profil or "")
        self._maj_choix()

    def _recharger_modeles(self):
        if self.appr:
            self._montres()
        if self.video and self.zone:
            def apres():
                self.dire("Modèle chargé. Clique sur « Analyser la vidéo » pour mettre la courbe à jour.", "ok")
            self._calibrer(apres=apres)

    def _choisir_profil(self, nom):
        nom = None if nom == AUTO else nom
        if nom == self.profil or self.occupe or self.joue:
            self._maj_choix()
            return
        self._activer(nom)
        self._recharger_modeles()

    def _supprimer_profil(self):
        nom = self.profil
        if not nom or self.occupe or self.joue:
            return
        if not messagebox.askyesno("FPV Sound", f"Supprimer le profil « {nom} » ?\n\nTout ce qu'il a appris sera perdu, "
                                   "sans retour possible.", parent=self.appr, default="no", icon="warning"):
            return
        os.remove(lg_.fichier_profil(nom))
        self._activer(None)
        self._recharger_modeles()
        self.dire(f"Profil « {nom} » supprimé. Le modèle Automatique est sélectionné.")

    def _nouveau_profil(self):
        nom = simpledialog.askstring("Nouveau profil", "Nom du profil (par exemple : mes lunettes) :", parent=self.appr)
        if nom is None:
            return
        nom = " ".join("".join(c for c in nom if c.isalnum() or c in " -_()").split())[:30].strip()
        if not nom or nom.lower() in (AUTO.lower(), "_actif"):
            messagebox.showinfo("FPV Sound", "Choisis un autre nom.", parent=self.appr)
            return
        existant = next((p for p in lg_.liste_profils() if p.lower() == nom.lower()), None)
        if existant:
            messagebox.showinfo("FPV Sound", f"Le profil « {existant} » existe déjà : je le charge.", parent=self.appr)
            self._choisir_profil(existant)
            return
        # le nouveau profil part de ce que le logiciel utilise en ce moment, plus les exemples déjà montrés
        lec = self.lecteur
        T, W = lec.modeles[lec.police] if lec.ok else next(iter(lec.modeles.values()))
        lg_.ecrire_profil(nom, T, W, lec.extraire(self.exemples) if lec.ok else {})
        self._activer(nom)
        lec.profil, lec.modeles = nom, lg_.charger_modeles(nom)
        if lec.ok:
            lec.police = "perso"
            lec.W, lec.A = lg_.preparer(*lec.modeles["perso"])
        self._montres()
        self.dire(f"Profil « {nom} » créé. Les prochains exemples y seront gardés.", "ok")

    def _desapprendre(self):
        if self.occupe or self.joue or not self.appris or not self.profil:
            return
        with open(lg_.fichier_profil(self.profil), "wb") as f:
            f.write(self.appris.pop())
        self._recharger_modeles()

    def _apprendre(self):
        if self.occupe or self.joue or not self.lecteur or not self.profil:
            return
        try:
            v = int(self.a_valeur.get().strip().rstrip("%"))
            assert 0 <= v <= 100
        except (ValueError, AssertionError):
            self.a_etat.config(ton="alerte", text="Tape d'abord le nombre que tu vois : entre 0 et 100.")
            return
        crop = self.lecteur.decouper(self.video.image(self.img_i)).copy()
        lu = self.lecteur.lire(crop)[0]
        if lu is not None and lu != v and not messagebox.askyesno(
                "FPV Sound", f"Le logiciel lit {lu} % et tu as tapé {v} %.\n\nL'image montre bien {v} ?",
                parent=self.appr, default="no"):
            return
        nouveaux = self.exemples + [(crop, v)]
        chemin, lec = self.video.chemin, self.lecteur
        with open(lg_.fichier_profil(self.profil), "rb") as f:
            avant = f.read()
        self.a_etat.config(ton="doux", text="J'apprends…")
        self.dire("J'apprends…")

        def travail():
            try:
                return vd.apprendre(chemin, lec, nouveaux[-1:]), None
            except Exception as ex:
                traceback.print_exc()
                return None, ex

        def fin(x):
            nouveau, erreur = x
            if self.video.chemin != chemin:
                return
            if erreur is None:
                self.lecteur, self.exemples = nouveau, nouveaux
                self.appris.append(avant)
                self.dire("Appris ! Quand tu as fini, relance « Analyser la vidéo ».", "ok")
            if self.appr:
                self._montres()
                if erreur is None:
                    self.a_valeur.delete(0, "end")
                else:
                    self.a_etat.config(ton="erreur", text=f"Ça n'a pas marché : {erreur}")
                self._maj_apprentissage()
            self._afficher()
        self._lancer(travail, fin)

    # ------------------------------------------------------------ 5. son
    def _avec_son(self, suite, message):
        """Fabrique le son si besoin (ou s'il y a eu un changement de réglage), puis suite(son) en tâche de fond."""
        cle = (self.taille.get(), self.tension.get(), round(self.vent.get()), round(self.degr.get()), self.couper.get())
        r, ancien = self.res, self.son if self.cle_son == cle else None
        self.dire("Je fabrique le son…" if ancien is None else message)

        def travail():
            son = ancien
            if son is None:
                son = ms.synthese(r["t"], r["gaz"], r["rot"], cle[0], cle[1], vent=cle[2] / 50, degradation=cle[3] / 100,
                                  couper=cle[4], avance=self._avance)
                son = vd.mettre_au_niveau(son, ms.SR)
            self.q.put(("avance", None, .97))
            return son, suite(son)
        return travail, cle

    def _exporter(self, avec_video):
        base = os.path.splitext(os.path.basename(self.video.chemin))[0]
        types = [("Vidéo MP4", "*.mp4")] if avec_video else [("Son WAV (qualité maximale)", "*.wav"), ("Son MP3 (léger)", "*.mp3")]
        p = filedialog.asksaveasfilename(title="Où j'enregistre ?", initialdir=os.path.dirname(self.video.chemin),
                                         initialfile=base + "_son_drone", defaultextension=".mp4" if avec_video else ".wav", filetypes=types)
        if p:
            self.enregistrer(p, avec_video)

    def enregistrer(self, p, avec_video):
        src = self.video.chemin if avec_video else None
        travail, cle = self._avec_son(lambda son: vd.exporter(p, son, ms.SR, src), "J'enregistre…")

        def fin(x):
            self.son, self.cle_son = x[0], cle
            self.dire("C'est prêt ! Fichier enregistré ici : " + p, "ok")
        self._lancer(travail, fin)

    def _jouer(self):
        if self.joue:
            self.joue = False
            if winsound:
                winsound.PlaySound(None, winsound.SND_PURGE)
            return
        i0 = self.img_i if self.img_i < self.video.n - 15 else 0
        t0 = i0 / self.video.fps

        def suite(son):
            vd.ecrire_wav(self.wav_tmp, son[int(t0 * ms.SR):int((t0 + 30) * ms.SR)], ms.SR)
        travail, cle = self._avec_son(suite, "Aperçu…")

        def fin(x):
            self.son, self.cle_son = x[0], cle
            if not winsound:
                self.dire("L'aperçu ne marche que sous Windows. Enregistre le son pour l'écouter.")
                return
            self._aller(i0, curseur=True)
            self.joue = True
            self.dire("Aperçu de 30 secondes à partir du curseur. L'image peut saccader ici, pas dans la vidéo enregistrée.")
            winsound.PlaySound(self.wav_tmp, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.t_jeu, self.t_deb = time.perf_counter(), t0
            self._etat()
            self._image_suivante()
        self._lancer(travail, fin)

    def _image_suivante(self):
        t = self.t_deb + time.perf_counter() - self.t_jeu
        if not self.joue or t > self.res["t"][-1] or t > self.t_deb + 30:
            self.joue = False
            self._etat()
            self._aller(self.img_i, curseur=True)
            return
        f, tv = self.video.a_l_heure(t)
        if f is not None:
            self.img_i = min(int(round(tv * self.video.fps)), self.video.n - 1)
            self._afficher(f)
            self._repere()
        self.after(8, self._image_suivante)

    def _quitter(self):
        self.stop, self.joue = True, False
        if winsound:
            winsound.PlaySound(None, winsound.SND_PURGE)
        try:
            os.remove(self.wav_tmp)
        except OSError:
            pass
        self.destroy()

    def report_callback_exception(self, *a):
        traceback.print_exception(*a)
        messagebox.showerror("FPV Sound", f"Petit problème :\n\n{a[1]}")


if __name__ == "__main__":
    if sys.stdout is None:      # lancé sans fenêtre noire : les erreurs vont dans un fichier
        sys.stdout = sys.stderr = open(os.path.join(ICI, "journal.txt"), "w", encoding="utf-8", buffering=1)
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    a = App()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        a.after(200, lambda: a.charger(os.path.abspath(sys.argv[1])))
    a.mainloop()
