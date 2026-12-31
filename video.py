"""Tout ce qui touche aux fichiers vidéo et audio : lecture, analyse, export."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import os
import re
import subprocess
import tempfile
import wave
import cv2
import numpy as np
from scipy.io import wavfile
import imageio_ffmpeg
from lecture_gaz import Lecteur, nettoyer

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Annule(Exception):
    pass


def ff(*args):
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=SANS_FENETRE)
    return r.returncode, r.stderr


class Video:
    def __init__(self, chemin):
        self.chemin = chemin
        self.cap = cv2.VideoCapture(chemin)
        self.n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        ok, f = self.cap.read()
        if not ok:
            raise ValueError("Impossible de lire cette vidéo.")
        self.h, self.w = f.shape[:2]
        self.n = max(self.n, 1)
        self.pos = 0
        self.derniere = f
        self.t0 = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000

    def a_l_heure(self, t):
        """Lecture en direct : saute les images en retard. Renvoie (image, son heure) ou (None, 0) s'il n'est pas encore temps."""
        if t < getattr(self, "prochaine", 0) and self.pos == -1:
            return None, 0
        while self.cap.grab():
            tv = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000 - self.t0
            if tv >= t - .5 / self.fps:
                ok, f = self.cap.retrieve()
                self.pos, self.prochaine = -1, tv + 1 / self.fps    # -1 : la prochaine demande se repositionnera
                return (f, tv) if ok else (None, 0)
        return None, 0

    def image(self, i):
        i = int(np.clip(i, 0, self.n - 1))
        if i == self.pos and self.derniere is not None:
            return self.derniere
        if self.pos < 0 or i != self.pos + 1:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, f = self.cap.read()
        self.pos = i
        if ok:
            self.derniere = f
        return self.derniere


def echantillon(chemin, lec, nb):
    """Zone des gaz sur quelques images réparties dans la vidéo."""
    v = Video(chemin)
    crops = [lec.decouper(v.image(i)) for i in np.linspace(0, v.n * .97, min(nb, v.n)).astype(int)]
    v.cap.release()
    return crops


def calibrer(chemin, zone, crops=None, profil=None):
    """Prépare un lecteur pour la zone choisie."""
    lec = Lecteur(zone, profil=profil)
    crops = crops or echantillon(chemin, lec, 24)
    # les images de neige ou d'écran noir n'aident pas : on garde celles où quelque chose est lisible
    if lec.calibrer(crops):
        lus = [c for c in crops if lec.lire(c)[0] is not None]
        if len(crops) * .1 < len(lus) < len(crops) * .7:
            lec.calibrer(lus)
    return lec


def apprendre(chemin, lec, exemples):
    """Apprend une police inconnue : les exemples donnés par l'utilisateur, puis d'autres images de la même vidéo."""
    crops = echantillon(chemin, lec, 40)
    lec.apprendre(exemples, crops)
    return calibrer(chemin, lec.zone, crops, lec.profil)

def mouvement(prec, act):
    """(dx, dy, rotation en degrés, zoom) entre deux petites images en gris."""
    H, W = act.shape
    m = np.zeros_like(prec)
    m[int(.13 * H):int(.87 * H), int(.05 * W):int(.95 * W)] = 255
    p = cv2.goodFeaturesToTrack(prec, 220, .01, 6, mask=m)
    if p is None or len(p) < 9:
        return (0, 0, 0, 0)
    q, st, _ = cv2.calcOpticalFlowPyrLK(prec, act, p, None, winSize=(21, 21), maxLevel=3)
    ok = st.ravel() == 1
    if ok.sum() < 9:
        return (0, 0, 0, 0)
    c = np.array([W / 2, H / 2], np.float32)
    A, _ = cv2.estimateAffinePartial2D(p[ok] - c, q[ok] - c, ransacReprojThreshold=2)
    if A is None:
        return (0, 0, 0, 0)
    k = 540 / W
    return (A[0, 2] * k, A[1, 2] * k, float(np.degrees(np.arctan2(A[1, 0], A[0, 0]))), float(np.hypot(A[0, 0], A[1, 0]) - 1))


def analyser(chemin, lecteur, avance=lambda x: None, stop=lambda: False):
    """Lit les gaz et les mouvements sur toutes les images."""
    cap = cv2.VideoCapture(chemin)
    n = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    temps, brut, conf, rot = [], [], [], []

    def tache(crop, prec, act):
        return lecteur.lire(crop), (mouvement(prec, act) if prec is not None else (0, 0, 0, 0))

    def ranger(f):
        (v, c), r = f.result()
        brut.append(v); conf.append(c); rot.append(r)
    prec, file = None, deque()
    try:
        with ThreadPoolExecutor(4) as ex:
            while True:
                if stop():
                    raise Annule
                tms = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                ok, f = cap.read()
                if not ok:
                    break
                tms = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000 or tms
                temps.append(tms)
                petit = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (320, int(round(320 * f.shape[0] / f.shape[1]))),
                                   interpolation=cv2.INTER_AREA)
                file.append(ex.submit(tache, lecteur.decouper(f), prec, petit))
                prec = petit
                if len(file) > 24:
                    ranger(file.popleft())
                if len(temps) % 30 == 0:
                    avance(min(1, len(temps) / n))
            while file:
                ranger(file.popleft())
    finally:
        cap.release()
    N = len(temps)
    t = np.array(temps) - (temps[0] if temps else 0)
    if N < 2 or np.any(np.diff(t) <= 0) or not .8 < t[-1] / ((N - 1) / fps) < 1.25:
        t = np.arange(N) / fps
    courbe, tenu = nettoyer(brut, fps)
    return dict(t=t, brut=brut, conf=np.array(conf), rot=np.array(rot), gaz=courbe, tenu=tenu, fps=fps)


def mettre_au_niveau(son, sr, cible=-16.0):
    """Volume standard des réseaux sociaux/YouTube, sans saturer."""
    d = tempfile.mkdtemp(prefix="fpvson_")
    p = os.path.join(d, "mesure.wav")
    try:
        wavfile.write(p, sr, son)
        _, e = ff("-nostats", "-i", p, "-af", "ebur128", "-f", "null", "-")
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", e)
        niveau = float(m[-1]) if m else -30.0
    finally:
        if os.path.exists(p):
            os.remove(p)
        os.rmdir(d)
    if niveau > -69:
        son *= np.float32(10 ** ((cible - niveau) / 20))
    # limiteur doux au-dessus de 0,6
    for i in range(0, len(son), sr * 30):
        b = son[i:i + sr * 30]
        a = np.abs(b)
        trop = a > .6
        b[trop] = np.sign(b[trop]) * (.6 + .25 * np.tanh((a[trop] - .6) / .25))
    return son


def ecrire_wav(chemin, son, sr):
    with wave.open(chemin, "wb") as f:
        f.setparams((2, 2, sr, 0, "NONE", ""))
        for i in range(0, len(son), sr * 10):     # par morceaux, pour ne pas remplir la RAM
            f.writeframes((np.clip(son[i:i + sr * 10], -1, 1) * 32767).astype("<i2").tobytes())


def exporter(sortie, son, sr, video=None):
    """video=None : audio seul (.wav ou .mp3). Sinon : vidéo + nouveau son en .mp4."""
    ext = os.path.splitext(sortie)[1].lower()
    if video is None and ext == ".wav":
        ecrire_wav(sortie, son, sr)
        return
    fd, wav = tempfile.mkstemp(suffix=".wav", prefix="fpvson_")
    os.close(fd)
    try:
        ecrire_wav(wav, son, sr)
        if video is None:
            code, err = ff("-y", "-i", wav, "-b:a", "256k", sortie)
        else:
            if os.path.abspath(sortie).lower() == os.path.abspath(video).lower():
                raise ValueError("Choisis un autre nom : je refuse d'écraser ta vidéo d'origine.")
            _, info = ff("-i", video)
            m = re.search(r"Video: (\w+)", info)
            copie = m and m[1] in ("h264", "hevc")
            enc = ["-c:v", "copy"] if copie else ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
            if m and m[1] == "hevc":
                enc += ["-tag:v", "hvc1"]
            code, err = ff("-y", "-i", video, "-i", wav, "-map", "0:v:0", "-map", "1:a:0", *enc,
                           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", sortie)
        if code:
            raise RuntimeError("ffmpeg : " + err.strip()[-400:])
    finally:
        os.remove(wav)
