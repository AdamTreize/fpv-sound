"""Lecture du pourcentage de gaz affiché par l'OSD, image par image.

Principe : l'OSD écrit toujours ses chiffres aux mêmes endroits. On cherche d'abord
la taille et la position de ces chiffres (calibrage), puis on compare chaque case
aux modèles de chiffres 0-9. Les pixels du décor, qui changent tout le temps,
comptent très peu dans la comparaison.
"""
import os
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
GH = 24            # hauteur d'un chiffre une fois mis à l'échelle
WW, WH = 24, 32    # fenêtre de comparaison (largeur, hauteur)
JIT = 2            # tremblement toléré, en pixels
SEUIL, SEUIL_VIDE, MARGE = 0.62, 0.55, 0.012
EPS = 0.02         # évite de « voir » des chiffres dans une zone unie


PROFILS = os.path.join(ICI, "profils")


def fichier_profil(nom):
    return os.path.join(PROFILS, nom + ".npz")


def liste_profils():
    if not os.path.isdir(PROFILS):
        return []
    return sorted((f[:-4] for f in os.listdir(PROFILS) if f.endswith(".npz")), key=str.lower)


def lire_profil(nom):
    """(T, W, {chiffre: [exemples montrés]})"""
    with np.load(fichier_profil(nom)) as z:
        return (z["T_perso"].astype(np.float32), z["W_perso"].astype(np.float32),
                {d: list(z[f"S{d}"]) for d in range(10) if f"S{d}" in z.files})


def ecrire_profil(nom, T, W, exemples):
    """Garde les 60 derniers exemples de chaque chiffre."""
    os.makedirs(PROFILS, exist_ok=True)
    tmp = fichier_profil(nom) + ".tmp.npz"
    np.savez_compressed(tmp, T_perso=T, W_perso=W, **{f"S{d}": np.array(v[-60:]) for d, v in exemples.items() if v})
    os.replace(tmp, fichier_profil(nom))      # une coupure en cours d'écriture n'abîme pas le profil


def charger_modeles(profil=None):
    """{police: (T[10,WH,WW], W[10,WH,WW])}. Avec un profil : sa police seulement."""
    out = {}
    noms = ("chiffres.npz", "chiffres_perso.npz")
    if profil and os.path.exists(fichier_profil(profil)):
        noms = (fichier_profil(profil),)
    for nom in noms:
        p = os.path.join(ICI, nom)
        if os.path.exists(p):
            with np.load(p) as z:
                for k in z.files:
                    if k.startswith("T_"):
                        out[k[2:]] = (z[k].astype(np.float32), z["W_" + k[2:]].astype(np.float32))
    return out


def preparer(T, W):
    """Centre et norme les modèles pour une corrélation pondérée."""
    W = W / W.sum((1, 2), keepdims=True)
    A = T - (W * T).sum((1, 2), keepdims=True)
    A = A / np.sqrt((W * A * A).sum((1, 2), keepdims=True))
    return W.astype(np.float32), (W * A).astype(np.float32)


def carte(I, w, wa):
    """Score de ressemblance (-1..1) d'un modèle à toutes les positions de I."""
    c = lambda a, b: cv2.matchTemplate(a, b, cv2.TM_CCORR)
    m = c(I, w)
    v = np.maximum(c(I * I, w) - m * m, 0)
    return c(I, wa) / np.sqrt(v + EPS ** 2)


class Lecteur:
    def __init__(self, zone, modeles=None, profil=None):
        self.zone = tuple(int(v) for v in zone)
        self.profil = profil
        self.modeles = modeles or charger_modeles(profil)
        self.ok = self.sur = False
        self.marge = max(8, int(0.45 * self.zone[3]))

    # ---------- découpe ----------
    def decouper(self, img):
        """Zone choisie + une marge, en gris 0..1."""
        x, y, w, h = self.zone
        p = self.marge
        H, L = img.shape[:2]
        x0, y0, x1, y1 = x - p, y - p, x + w + p, y + h + p
        c = img[max(0, y0):min(H, y1), max(0, x0):min(L, x1)]
        if c.ndim == 3:
            c = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        c = cv2.copyMakeBorder(c, max(0, -y0), max(0, y1 - H), max(0, -x0), max(0, x1 - L), cv2.BORDER_REPLICATE)
        return c.astype(np.float32) / 255

    # ---------- calibrage ----------
    def calibrer(self, crops):
        """Trouve police, taille et position des chiffres à partir de quelques images."""
        x, y, w, h = self.zone
        crops = [c for c in crops if c.std() > 0.01]
        if len(crops) < 1:
            return False
        petits = crops[:: max(1, len(crops) // 14)][:16]
        cands = []
        tailles = np.geomspace(max(7, 0.32 * h), max(9, 1.0 * h), 15)
        for nom, (T, W) in self.modeles.items():
            t2 = np.stack([cv2.resize(t, (WW // 2, WH // 2), interpolation=cv2.INTER_AREA) for t in T])
            w2 = np.stack([cv2.resize(t, (WW // 2, WH // 2), interpolation=cv2.INTER_AREA) for t in W])
            w2, a2 = preparer(t2, w2)
            essais = [(g, a) for g in tailles for a in (0.85, 1.0, 1.18, 1.36)]
            with ThreadPoolExecutor(4) as ex:
                res = ex.map(lambda q: self._explorer(petits[::3], w2, a2, GH / 2 / q[0] / q[1], GH / 2 / q[0], 2), essais)
                cands += [(s[0], nom, g, asp) for s, (g, asp) in zip(res, essais) if s]
        if not cands:
            return False
        cands.sort(reverse=True)
        vus = []
        for _, nom, g0, a0 in cands:
            if all(n != nom or abs(g / g0 - 1) > 0.03 or a != a0 for n, g, a in vus):
                vus.append((nom, g0, a0))
            if len(vus) == 3:
                break
        P = {nom: preparer(*m) for nom, m in self.modeles.items()}

        def affiner(liste, imgs, kgs, kas):
            essais = [(nom, g0 * kg, a0 * ka) for nom, g0, a0 in liste for kg in kgs for ka in kas]
            with ThreadPoolExecutor(4) as ex:
                res = list(ex.map(lambda q: self._explorer(imgs, *P[q[0]], GH / q[1] / q[2], GH / q[1], 1), essais))
            res = [(s[0], *q, s[1]) for s, q in zip(res, essais) if s]
            return max(res, key=lambda r: r[0]) if res else None
        best = affiner(vus, petits[::3], (0.94, 1.0, 1.06), (0.92, 1.0, 1.08))
        if best:
            best = affiner([best[1:4]], petits, (0.97, 1.0, 1.03), (1.0,)) or best
        if best is None:
            return False
        self.sur = best[4]["pic"] >= 0.10
        _, self.police, g, asp, pos = best
        self.fx, self.fy = GH / g / asp, GH / g
        self.W, self.A = preparer(*self.modeles[self.police])
        self.px, self.py, self.pas = pos["x"], pos["y"], pos["pas"]
        self.ok = True
        return self.sur

    def _explorer(self, crops, W, A, fx, fy, div):
        hh, ww = crops[0].shape
        nw, nh = int(round(ww * fx)), int(round(hh * fy))
        tw, th = WW // div, WH // div
        if nw < tw + 2 or nh < th + 2 or nw > 900:
            return None
        gr = [cv2.resize(c, (nw, nh), interpolation=cv2.INTER_AREA if fx < 1 else cv2.INTER_LINEAR) for c in crops]
        pile = np.vstack(gr)
        S = np.full((pile.shape[0] - th + 1, nw - tw + 1), -1, np.float32)
        for d in range(10):
            np.maximum(S, carte(pile, W[d], A[d]), out=S)
        M = np.mean([np.clip(S[i * nh:i * nh + nh - th + 1] - 0.55, 0, None) for i in range(len(crops))], 0)
        # le centre du chiffre doit être dans la zone choisie par l'utilisateur
        m = self.marge
        cy, cx = np.arange(M.shape[0]) + th / 2, np.arange(M.shape[1]) + tw / 2
        M = M * ((cy > m * fy) & (cy < nh - m * fy))[:, None] * ((cx > m * fx) & (cx < nw - m * fx))[None]
        iy, ix = np.unravel_index(M.argmax(), M.shape)
        pic = float(M[iy, ix])
        if pic <= 0:
            return None
        ligne = M[max(0, iy - 1):iy + 2].max(0)
        gl = GH / div
        a, b = int(0.95 * gl), int(1.6 * gl)   # écart possible entre deux chiffres
        # chiffre voisin à droite, puis à gauche
        droite = ligne[ix + a:ix + b + 1]
        gauche = ligne[max(0, ix - b):max(0, ix - a + 1)]
        vd = float(droite.max()) if droite.size else 0
        vg = float(gauche.max()) if gauche.size else 0
        if vd > 0.35 * pic and vd >= vg * 0.6:
            u = ix + a + int(droite.argmax()); pas = u - ix
        elif vg > 0.2 * pic:
            u = ix; pas = ix - (max(0, ix - b) + int(gauche.argmax()))
        else:
            u = ix; pas = 1.3 * gl
        return pic + 0.6 * max(vd, vg), dict(x=int(u), y=int(iy), pas=float(pas), pic=pic)

    # ---------- lecture ----------
    def cases(self, crop):
        """Pour chaque case (unités, dizaines, centaines) : fenêtres candidates."""
        hh, ww = crop.shape
        nw, nh = int(round(ww * self.fx)), int(round(hh * self.fy))
        g = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA if self.fx < 1 else cv2.INTER_LINEAR)
        b = WW
        g = cv2.copyMakeBorder(g, b, b, b, b, cv2.BORDER_REPLICATE)
        out = []
        for k in range(3):
            x = int(round(self.px - k * self.pas)) + b
            y = self.py + b
            if x - JIT < 0:
                break
            z = g[y - JIT:y + JIT + WH, x - JIT:x + JIT + WW]
            if z.shape != (WH + 2 * JIT, WW + 2 * JIT):
                break
            out.append(z)
        return out

    def scores(self, crop):
        R = []
        for z in self.cases(crop):
            v = np.lib.stride_tricks.sliding_window_view(z, (WH, WW)).reshape(-1, WH * WW)
            W = self.W.reshape(10, -1).T
            m = v @ W
            var = np.maximum((v * v) @ W - m * m, 0)
            R.append(((v @ self.A.reshape(10, -1).T) / np.sqrt(var + EPS ** 2)).max(0))
        return R

    def lire(self, crop):
        """Renvoie (valeur 0-100 ou None, confiance 0-1)."""
        if not self.ok:
            return None, 0.0
        etats = []
        for s in self.scores(crop):
            o = np.argsort(s)[::-1]
            s1, s2 = float(s[o[0]]), float(s[o[1]])
            if s1 >= SEUIL and s1 - s2 >= MARGE:
                etats.append((int(o[0]), s1))
            elif s1 < SEUIL_VIDE:
                etats.append(("vide", 1 - s1))
            else:
                etats.append((None, s1))
        if not etats or not isinstance(etats[0][0], int):
            return None, 0.0
        u, cu = etats[0]
        diz = etats[1] if len(etats) > 1 else ("vide", 1)
        cen = etats[2] if len(etats) > 2 else ("vide", 1)
        if diz[0] is None:
            return None, 0.0
        if diz[0] == "vide":
            return u, cu
        v = 10 * diz[0] + u
        if v == 0:
            return (100, min(cu, diz[1], cen[1])) if cen[0] == 1 else (None, 0.0)
        if diz[0] == 0:
            return None, 0.0
        return v, min(cu, diz[1])

    def extraire(self, exemples):
        """{chiffre: [cases]} à partir de [(crop, valeur)]."""
        out = {}
        for crop, val in exemples:
            for z, ch in zip(self.cases(crop), reversed(str(int(val)))):
                out.setdefault(int(ch), []).append(z[JIT:-JIT, JIT:-JIT].copy())
        return out

    # ---------- apprentissage d'une police inconnue ----------
    def apprendre(self, exemples, autres=()):
        """exemples : [(crop, valeur)].

        Sans profil : écrit chiffres_perso.npz. Avec un profil : les exemples (seulement les nouveaux)
        s'ajoutent à ceux déjà gardés sur le disque.
        """
        if not self.ok:
            raise ValueError("Je ne trouve aucun chiffre dans cette zone. Redessine-la un peu plus grande.")
        base = self.modeles[self.police]
        yy, xx = np.mgrid[0:WH, 0:WW]
        # forme large d'un chiffre : on ignore ce qui est loin autour
        cadre = 1 / (1 + np.exp((np.abs(yy - WH / 2 + .5) - GH / 2 - 1) * 2)) / (1 + np.exp((np.abs(xx - WW / 2 + .5) - 9) * 2))
        surs = lire_profil(self.profil)[2] if self.profil else {}
        for d, v in self.extraire(exemples).items():
            surs.setdefault(d, []).extend(v)
        tas = {d: list(v) for d, v in surs.items()}
        for tour in range(4):
            T, W = base[0].copy(), base[1].copy()
            for d, L in tas.items():
                X = np.array(L)
                T[d] = X.mean(0)
                # un pixel qui change d'une image à l'autre est du décor ; avec peu d'exemples, on se fie au cadre
                n = len(X)
                var = (X.var(0) * n + .02 * 3) / (n + 3)
                W[d] = cadre / (var + .004) + 1e-3
            self.W, self.A = preparer(T, W)
            if tour == 3:
                break
            # on complète avec les images où un chiffre déjà appris est reconnu nettement
            tas = {d: list(v) * 2 for d, v in surs.items()}
            for crop in autres:
                for z, s in list(zip(self.cases(crop), self.scores(crop)))[:2]:
                    o = np.argsort(s)[::-1]
                    d = int(o[0])
                    if d in surs and s[d] > .78 and s[d] - s[o[1]] > .04 and len(tas[d]) < 40:
                        tas[d].append(z[JIT:-JIT, JIT:-JIT])
        if self.profil:
            ecrire_profil(self.profil, T, W, surs)
        else:
            np.savez_compressed(os.path.join(ICI, "chiffres_perso.npz"), T_perso=T, W_perso=W)
        self.modeles = charger_modeles(self.profil)

def nettoyer(brut, fps=30):
    """Maintient la dernière valeur lisible. Renvoie (courbe, masque des images maintenues)."""
    b = np.array([np.nan if v is None else float(v) for v in brut])
    n = len(b)
    # dans la neige, on croit parfois voir un chiffre : une lecture presque seule sur 1,5 s ne compte pas
    k = int(1.5 * fps) | 1
    lus = np.convolve(~np.isnan(b), np.ones(k), "same")[:n] if n > k else np.full(n, k)
    b[lus < max(3, .12 * k)] = np.nan
    # une valeur vue sur 1 ou 2 images seulement, très loin de ce qui précède ET de ce qui suit,
    # est une erreur de lecture (image brouillée ou décalée)
    val = np.flatnonzero(~np.isnan(b))
    groupes = []
    for i in val:
        if groupes and abs(b[i] - b[groupes[-1][-1]]) <= 6:
            groupes[-1].append(i)
        else:
            groupes.append([i])
    k = 1
    while k < len(groupes) - 1:
        a, g, c = groupes[k - 1], groupes[k], groupes[k + 1]
        va, vc = b[a[-1]], b[c[0]]
        if len(g) <= 2 and c[0] - a[-1] <= max(5, 0.7 * fps) and abs(va - vc) <= 12 and \
                min(min(abs(b[i] - va), abs(b[i] - vc)) for i in g) > 14:
            b[g] = np.nan
            groupes[k - 1:k + 2] = [a + c]
        else:
            k += 1
    tenu = np.isnan(b)
    if tenu.all():
        return np.zeros(n), tenu
    idx = np.where(~tenu, np.arange(n), 0)
    np.maximum.accumulate(idx, out=idx)
    y = b[idx]
    y[np.isnan(y)] = b[np.flatnonzero(~tenu)[0]]   # avant la première lecture : on prend la première
    return y, tenu


def bloc_autour(tenu, i):
    """(début, fin) du morceau illisible (ou lisible) qui contient l'image i."""
    a = b = i
    while a > 0 and tenu[a - 1] == tenu[i]:
        a -= 1
    while b < len(tenu) - 1 and tenu[b + 1] == tenu[i]:
        b += 1
    return a, b


def appliquer_cles(base, tenu, cles):
    """Courbe finale = courbe lue + images clés {image: valeur} posées à la main.

    Une clé fixe toujours son image. Dans un morceau illisible qui contient des clés, les gaz
    varient en ligne droite : dernière valeur lue -> clés -> prochaine valeur lue.
    """
    n = len(base)
    y = np.array(base, float)
    cles = {int(i): float(v) for i, v in cles.items() if 0 <= int(i) < n}
    for i, v in cles.items():
        y[i] = v
    faits = set()
    for i in sorted(cles):
        if not tenu[i]:
            continue
        a, b = bloc_autour(tenu, i)
        if a in faits:
            continue
        faits.add(a)
        pts = {k: v for k, v in cles.items() if a <= k <= b}
        if a > 0:
            pts[a - 1] = y[a - 1]
        if b < n - 1:
            pts[b + 1] = y[b + 1]
        x = sorted(pts)
        y[a:b + 1] = np.interp(np.arange(a, b + 1), x, [pts[k] for k in x])
    return y
