"""Liste et supprime les fichiers dont le logiciel n'a pas besoin pour marcher.

Seuls des emplacements connus sont concernés. Jamais tes vidéos, tes enregistrements, .venv ni le programme.
"""
import glob
import os
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))


def categories(garder=()):
    """[(clé, nom, explication, coché d'avance, [fichiers])]. garder : fichiers en cours d'utilisation."""
    tmp = glob.escape(tempfile.gettempdir())
    ici = glob.escape(ICI)
    garder = {os.path.normcase(os.path.abspath(p)) for p in garder}

    def liste(*motifs):
        L = [p for m in motifs for p in glob.glob(m)]
        return [p for p in L if os.path.isfile(p) and not os.path.islink(p) and os.path.normcase(os.path.abspath(p)) not in garder]
    return [
        ("temp", "Restes d'aperçus et d'exports", "Laissés seulement si le logiciel a été coupé en plein travail.", True,
         liste(os.path.join(tmp, "fpvson_*"), os.path.join(tmp, "fpvson_*", "mesure.wav"), os.path.join(tmp, "fpvsound_apercu_*.wav"))),
        ("cache", "Fichiers internes de Python", "Recréés tout seuls au prochain lancement.", True,
         liste(os.path.join(ici, "__pycache__", "*.pyc"))),
        ("exemple", "Vidéo d'exemple", "La démo valreas, juste là pour écouter.", True,
         liste(os.path.join(ici, "exemple", "valreas_tiny_1S.mp4"))),
        ("courbes", "Courbes des gaz déjà lues", "Tes corrections sont dedans. Sans elles, il faudra refaire l'analyse.", False,
         liste(os.path.join(ici, "courbes", "*.npz"))),
        ("perso", "Chiffres appris", "Ce que tu lui as montré avec « Apprendre ».", False,
         liste(os.path.join(ici, "chiffres_perso.npz"))),
    ]


def taille(fichiers):
    t = 0
    for p in fichiers:
        try:
            t += os.path.getsize(p)
        except OSError:
            pass
    return t


def lisible(octets):
    if octets <= 0:
        return "rien"
    if octets < 1e6:
        return f"{max(1, round(octets / 1e3))} Ko"
    if octets < 1e9:
        return f"{octets / 1e6:.0f} Mo" if octets >= 1e7 else f"{octets / 1e6:.1f} Mo".replace(".", ",")
    return f"{octets / 1e9:.1f} Go".replace(".", ",")


def supprimer(fichiers):
    """Suppression définitive. Renvoie (octets libérés, nombre de fichiers restés car utilisés)."""
    libere = rates = 0
    dossiers = set()
    for p in fichiers:
        try:
            t = os.path.getsize(p)
            os.remove(p)
            libere += t
            dossiers.add(os.path.dirname(p))
        except FileNotFoundError:
            pass
        except OSError:
            rates += 1
    for d in dossiers:      # retire le dossier s'il est devenu vide (rmdir refuse sinon)
        if os.path.normcase(d) not in (os.path.normcase(ICI), os.path.normcase(tempfile.gettempdir())):
            try:
                os.rmdir(d)
            except OSError:
                pass
    return libere, rates
