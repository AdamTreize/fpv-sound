"""Synthèse du son d'un drone FPV à partir de la courbe des gaz (et des mouvements de l'image).

Les régimes moteur sont des estimations réalistes, pas des mesures.
"""
from concurrent.futures import ThreadPoolExecutor
import shutil
import tempfile
import numpy as np
from scipy.signal import butter, sosfilt, iirpeak, tf2sos, medfilt, savgol_filter

SR = 48000
TC = 500            # cadence des courbes de commande (Hz)
BLOC = SR * 5       # on calcule par tranches de 5 s pour économiser la mémoire

# pales, régime et gaz en stationnaire, pôles du moteur, ralenti relatif, inertie (s) montée/descente,
# nombre d'harmoniques, souffle d'hélice, sifflement moteur, coupe-bas du micro (Hz), graves, tension habituelle (S)
TAILLES = {
    "Tiny": dict(pales=2, regime=29000, gaz=31, poles=12, ralenti=.41, monte=.030, descend=.055, harm=8,  souffle=.20, sifflet=1.0, coupebas=110, grave=1.0, s=1),
    '2"5':  dict(pales=3, regime=23000, gaz=29, poles=12, ralenti=.36, monte=.038, descend=.068, harm=10, souffle=.22, sifflet=.8,  coupebas=85,  grave=1.2, s=4),
    '3"5':  dict(pales=3, regime=20000, gaz=28, poles=14, ralenti=.35, monte=.045, descend=.080, harm=12, souffle=.34, sifflet=.6,  coupebas=70,  grave=1.4, s=6),
    '5"':   dict(pales=3, regime=12500, gaz=25, poles=14, ralenti=.30, monte=.055, descend=.100, harm=18, souffle=.14, sifflet=.8,  coupebas=50,  grave=1.8, s=6),
    '7"':   dict(pales=3, regime=8000,  gaz=28, poles=14, ralenti=.30, monte=.085, descend=.150, harm=24, souffle=.16, sifflet=.65, coupebas=40,  grave=2.1, s=6),
}
TENSIONS = {"1S": 1, "2S": 2, "4S": 4, "6S": 6, "8S": 8}
CONSEIL = {"Tiny": "1S ou 2S", '2"5': "2S ou 4S", '3"5': "4S ou 6S", '5"': "4S ou 6S", '7"': "6S ou 8S"}


def profil(taille, tension):
    """Plus de tension : régime maxi plus haut et moteurs plus vifs. Le régime en stationnaire bouge peu."""
    p = dict(TAILLES[taille])
    r = TENSIONS[tension] / p["s"]
    maxi = p["regime"] * (p["ralenti"] + (1 - p["ralenti"]) * (100 / p["gaz"]) ** 0.75)
    p["mini"] = p["regime"] * p["ralenti"]
    p["maxi"] = max(maxi * r ** 0.30, p["mini"] * 1.8)
    p["monte"] *= r ** -0.30
    p["descend"] *= r ** -0.15
    p["sifflet"] *= r ** 0.25
    return p


def regime(gaz, p):
    return p["mini"] + (p["maxi"] - p["mini"]) * (np.clip(gaz, 0, 100) / 100) ** 0.75


def inertie(x, monte, descend, depart=None):
    km, kd = 1 - np.exp(-1 / TC / monte), 1 - np.exp(-1 / TC / descend)
    y, v = np.empty(len(x)), float(x[0] if depart is None else depart)
    for i, u in enumerate(x.tolist()):
        v += (u - v) * (km if u > v else kd)
        y[i] = v
    return y


class Filtre:
    """Filtre qui garde sa mémoire d'une tranche à l'autre."""
    def __init__(self, sos, voies=1):
        self.sos = sos
        self.zi = np.zeros((sos.shape[0], 2, voies))

    def __call__(self, x):
        y, self.zi = sosfilt(self.sos, x.reshape(len(x), -1), axis=0, zi=self.zi)
        return y.reshape(x.shape).astype(np.float32)


def filtre(f, kind, ordre=2, voies=1):
    return Filtre(butter(ordre, f, kind, fs=SR, output="sos"), voies)


class Bruit:
    """Bruit filtré, d'amplitude moyenne 1. Les variations lentes sont calculées à basse cadence."""
    def __init__(self, f, kind, graine):
        self.rng = np.random.default_rng(graine)
        self.lent = kind == "lowpass" and f < 200
        self.fs = 2000 if self.lent else SR
        sos = butter(2, f, kind, fs=self.fs, output="sos")
        t = sosfilt(sos, np.random.default_rng(1).standard_normal(self.fs * (60 if self.lent else 3)))
        self.g = 1 / t.std()
        self.f = Filtre(sos)
        self.der = 0.0

    def __call__(self, n):
        if not self.lent:
            return self.f(self.rng.standard_normal(n, dtype=np.float32)) * self.g
        pas = SR // self.fs
        m = -(-n // pas)
        y = np.concatenate([[self.der], self.f(self.rng.standard_normal(m)) * self.g])
        self.der = float(y[-1])
        return np.interp(np.arange(1, n + 1) / pas, np.arange(m + 1), y).astype(np.float32)


class Moteur:
    #        roulis, tangage, lacet, position stéréo, volume, écart de régime
    PLACES = [(+1, +1, +1, -0.5, 1.0, 0.012), (-1, +1, -1, 0.5, 0.97, -0.017),
              (+1, -1, -1, -0.35, 0.86, 0.024), (-1, -1, +1, 0.35, 0.84, -0.008)]

    def __init__(self, k, p):
        self.p, (_, _, _, pan, self.vol, _) = p, self.PLACES[k]
        self.g, self.d = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        r = np.random.default_rng(100 + k)
        self.ph = r.uniform(0, 6.28)
        B, PP = p["pales"], p["poles"] // 2
        base = [1, .55, .36, .22, .15, .10, .065, .045]
        amps = (base + [.045 * .8 ** i for i in range(1, 40)])[:p["harm"]]
        tons = [(B * h, a) for h, a in enumerate(amps, 1)]
        tons += [(m, a * p["grave"]) for m, a in ((1, .30), (B + 1, .14), (2 * B + 1, .07), (3 * B + 1, .04))]
        tons += [(PP * m, a * p["sifflet"]) for m, a in ((1, .13), (2, .075), (3, .028), (6, .012))]
        self.tons = [(m, a, r.uniform(0, 6.28)) for m, a in tons]
        self.b14, self.b90, self.b25 = (Bruit(f, "lowpass", 10 * k + i) for i, f in enumerate((14, 90, 25)))
        self.air = Bruit([1800, 9000], "bandpass", 10 * k + 5)

    @classmethod
    def _puissance(cls, puis, m):
        """z puissance m. Surtout pas de fonction interne récursive ici : Python garderait
        tous les tableaux en mémoire après chaque tranche (plusieurs Go pour une vidéo de 5 min)."""
        if m not in puis:
            h = m // 2
            puis[m] = cls._puissance(puis, h) * cls._puissance(puis, m - h)
        return puis[m]

    def __call__(self, tr, a):
        """tr : tours/s échantillon par échantillon ; a : amplitude."""
        n = len(tr)
        f = tr * (1 + .0035 * self.b14(n) + .0015 * self.b90(n))
        ph = self.ph + 2 * np.pi * np.cumsum(f, dtype=np.float64) / SR
        self.ph = float(ph[-1] % (2 * np.pi))
        z = np.exp(1j * (ph % (2 * np.pi))).astype(np.complex64)
        f = f.astype(np.float32)
        puis = {1: z}

        s, fmin = np.zeros(n, np.float32), float(f.min())
        for m, amp, phi in self.tons:
            if fmin * m > 17000:
                continue
            w = np.clip((17000 - f * m) / 3000, 0, 1) * np.float32(amp)
            y = self._puissance(puis, m)
            s += w * (y.imag * np.float32(np.cos(phi)) + y.real * np.float32(np.sin(phi)))
        s *= 1 + .12 * self.b25(n)
        s += self.p["souffle"] * self.air(n) * (.65 + .35 * self._puissance(puis, self.p["pales"]).imag) ** 2
        s *= a * np.float32(self.vol / 4)
        return s * np.float32(self.g), s * np.float32(self.d)


def lisser_mouvements(rot, fps):
    r = np.asarray(rot, float) * fps / 30
    if len(r) > 11:
        for c in range(4):
            r[:, c] = savgol_filter(medfilt(r[:, c], 5), 9, 2)
    lacet, tang, roul = np.clip(r[:, 0] / 25, -1.5, 1.5), np.clip(r[:, 1] / 25, -1.5, 1.5), np.clip(r[:, 2] / 6, -1.5, 1.5)
    vit = np.clip(np.abs(r[:, 3]) / .03 + .25 * np.hypot(lacet, tang), 0, 1.3)
    return lacet, tang, roul, vit


def moteurs_en_marche(gaz, t, mini=4.0):
    """0 % pendant plus de 4 s = drone posé, moteurs coupés (sauf juste avant de repartir)."""
    m = np.ones(len(gaz))
    zero = np.concatenate([[False], np.asarray(gaz) <= 0, [False]])
    d = np.flatnonzero(np.diff(zero.astype(int)))
    fin = t[-1]
    for a, b in zip(d[::2], d[1::2]):
        t0, t1 = t[a], t[min(b, len(t) - 1)]
        if t1 - t0 >= mini:
            m[(t >= (t0 + .3 if a > 0 else -1)) & (t < (t1 - 1.0 if t1 < fin else fin + 1))] = 0
    return m


def tableau_disque(n):
    """Tableau (n, 2) rangé dans un fichier temporaire plutôt qu'en RAM. Windows efface le fichier
    tout seul dès que le son n'est plus utilisé, même si le logiciel est fermé brutalement."""
    # le son, plus les copies temporaires faites au moment de l'export
    if shutil.disk_usage(tempfile.gettempdir()).free < n * 20 + 200e6:
        raise RuntimeError(f"Il n'y a plus assez de place sur le disque : libère environ {(n * 20 + 200e6) / 1e9:.1f} Go puis réessaie.")
    with tempfile.TemporaryFile(prefix="fpvson_") as f:
        return np.asarray(np.memmap(f, np.float32, "w+", shape=(n, 2)))


def synthese(t, gaz, rot, taille, tension, vent=1.0, degradation=0.5, couper=True, avance=lambda x: None):
    """Renvoie le son stéréo float32 (n, 2). vent : 0 à 2. degradation : 0 (propre) à 1 (très abîmé)."""
    p = profil(taille, tension)
    t = np.asarray(t, float)
    gaz = np.asarray(gaz, float)
    pas = float(np.median(np.diff(t))) if len(t) > 1 else 1 / 30
    duree = t[-1] + pas
    n = int(duree * SR)
    tc = np.arange(int(duree * TC) + 2) / TC
    tm = t + pas / 2
    C = lambda v: np.interp(tc, tm, v)

    G = C(gaz)
    marche = C(moteurs_en_marche(gaz, t)) if couper else np.ones(len(tc))
    cible = regime(G, p) * (marche > .5)
    tours = inertie(cible, p["monte"], p["descend"])
    lacet, tang, roul, vit = (C(v) for v in lisser_mouvements(rot, 1 / pas))
    acc = lambda v: np.clip(np.gradient(v) * TC * .12, -1, 1)
    al, at, ar = acc(lacet), acc(tang), acc(roul)
    rotation = np.clip(np.hypot(np.hypot(lacet, tang), roul), 0, 2)
    # propwash : turbulences quand on remet les gaz après une coupure
    wash = inertie((G < 10).astype(float), .01, .45) * np.clip((G - 15) / 25, 0, 1) + .25 * np.clip(rotation - .5, 0, 1)
    wash = wash * (marche > .5)

    mots, regimes = [Moteur(k, p) for k in range(4)], []
    for sr_, sp, sy, _, _, ec in Moteur.PLACES:
        d = sr_ * (.055 * ar + .035 * roul) + sp * (.05 * at + .03 * tang) + sy * (.07 * al + .045 * lacet)
        regimes.append(tours * (1 + ec) * (1 + np.clip(d, -.18, .18)) / 60)
    ampl = (tours / p["regime"]) ** 2.3
    # en vol lent il reste un peu d'air ; moteurs coupés, presque rien
    vv = vent * (.025 + .085 * vit ** 1.5 + .025 * rotation) * (.25 + .75 * np.clip(tours / p["mini"], 0, 1))
    vr = vent * (.006 + .022 * vit ** 2)
    # le vent du curseur, à l'échelle des moteurs (environ 0,4 en vol tranquille) : rien à 0 %,
    # un fond qui monte doucement, et de grosses bourrasques vers 100 %
    force = vent / 2
    fond = .3 * force ** 1.5 * (.7 + .6 * np.clip(vit, 0, 1)) * (.35 + .65 * np.clip(tours / p["mini"], 0, 1))
    pointe = .6 * force ** 2

    b_vent = [Bruit([60, 700], "bandpass", 200 + c) for c in (0, 1)]
    b_raf = [Bruit(7, "lowpass", 210 + c) for c in (0, 1)]
    b_air = [Bruit([700, 6000], "bandpass", 220 + c) for c in (0, 1)]
    b_wash = [Bruit([90, 450], "bandpass", 230 + c) for c in (0, 1)]
    b_hach = Bruit(22, "lowpass", 240)
    b_force = Bruit(.7, "lowpass", 250)         # quand arrive une bourrasque, et avec quelle force
    b_grave = [Bruit([50, 450], "bandpass", 260 + c) for c in (0, 1)]
    b_siffle = [Bruit([500, 2500], "bandpass", 270 + c) for c in (0, 1)]
    hp = filtre(p["coupebas"], "highpass", 2, 2)
    dur = filtre([2500, 5000], "bandpass", 1, 2)
    lp = filtre(14000, "lowpass", 2, 2)

    out = tableau_disque(n)
    with ThreadPoolExecutor(4) as ex:
        for i0 in range(0, n, BLOC):
            m = min(BLOC, n - i0)
            ts = (i0 + np.arange(m)) / SR
            c0, c1 = int(i0 / SR * TC), int((i0 + m) / SR * TC) + 3
            U = lambda v: np.interp(ts, tc[c0:c1], v[c0:c1]).astype(np.float32)
            a = U(ampl)
            res = list(ex.map(lambda k: mots[k](U(regimes[k]), a), range(4)))
            g = np.stack([sum(r[0] for r in res), sum(r[1] for r in res)], 1)
            w, v1, v2 = U(wash), U(vv), U(vr)
            g *= (1 + .30 * w * np.clip(b_hach(m), -2.2, 2.2))[:, None]
            niveau = U(fond) + pointe * np.clip(b_force(m) - .2, 0, 2.2).astype(np.float32)
            for c in (0, 1):
                g[:, c] += b_vent[c](m) * (1 + .35 * b_raf[c](m)) * v1 + b_air[c](m) * v2 + b_wash[c](m) * .11 * w * min(1, 4 * vent)
                g[:, c] += niveau * (.9 * b_grave[c](m) + .35 * b_siffle[c](m))
            g = hp(g)
            g -= .22 * dur(g)
            out[i0:i0 + m] = lp(g)
            avance(.8 * (i0 + m) / n)
    if degradation > .01:
        degrader(out, p, float(degradation), vent)
    avance(.95)
    f = min(int(.02 * SR), n // 2)
    r = np.linspace(0, 1, f, dtype=np.float32)[:, None]
    out[:f] *= r
    out[n - f:] *= r[::-1]
    return out


def degrader(x, p, D, vent):
    """Petit micro embarqué : presque mono, bande réduite, compression, légère saturation, rafales. Modifie x."""
    n = len(x)
    larg = max(.1, 1 - 1.3 * D)
    hp = filtre(p["coupebas"] * (1 + .7 * D), "highpass", 2, 2)
    lp = filtre(14000 * (9500 / 14000) ** (2 * D), "lowpass", 2, 2)
    res = Filtre(tf2sos(*iirpeak(1900, 1.2, fs=SR)), 2)     # le châssis qui résonne
    niv = []
    for i in range(0, n, BLOC):
        y = x[i:i + BLOC]
        m = y.mean(1, keepdims=True)
        y = lp(hp(m + larg * (y - m)))
        y += .5 * D * res(y)
        x[i:i + BLOC] = y
        q = (y ** 2).mean(1)
        k = len(q) // 480 * 480
        niv.append(q[:k].reshape(-1, 480).mean(1))
    # volume automatique, comme sur une caméra
    e = np.concatenate(niv)
    if len(e) < 10:
        return
    e = np.sqrt(np.maximum(sosfilt(butter(1, 6, fs=100, output="sos"), e), 1e-9))
    ref = np.median(e[e > .1 * e.max()])
    gain = np.clip((ref / e) ** (.6 * D), .6, 1.7)
    te = np.arange(len(e)) * 480 + 240
    pousse = 3.2 * D / max(np.percentile(np.abs(x[::7]), 99.5, overwrite_input=True), 1e-6)
    raf, bw, bh = Bruit(5, "lowpass", 300), Bruit([150, 500], "bandpass", 301), Bruit([400, 8000], "bandpass", 302)
    rms = ref
    for i in range(0, n, BLOC):
        y = x[i:i + BLOC]
        m = len(y)
        y *= np.interp(np.arange(i, i + m), te, gain).astype(np.float32)[:, None]
        if pousse * ref > .02:
            y = np.tanh(y * pousse) / pousse
        bruit = vent * .56 * D * bw(m) * np.clip(raf(m) - .7, 0, 2) + .12 * D * bh(m)
        x[i:i + BLOC] = y + (rms * bruit)[:, None]
