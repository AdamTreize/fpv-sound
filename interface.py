"""Couche graphique : thèmes, et boutons / curseurs / cases dessinés à la main.

Les boutons standards de Windows ne savent faire ni néon, ni coins coupés, ni verre.
Tout est donc dessiné avec Pillow, puis posé sur un grand canevas (Toile).
"""
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

SUR = 3         # dessin 3x plus grand puis réduit : bords lisses
MARGE = 9       # place autour des formes pour le halo ou l'ombre

THEMES = {
    "Classique": dict(
        style="plat", police="Segoe UI", fond="#16181d", panneau="#1f232b", texte="#eceff4", doux="#9aa3b2", eteint="#5d6675",
        sections=["#eceff4"] * 5, accent="#3ddc84", sur_accent="#0c1a12", ok="#3ddc84", alerte="#ffcc66", erreur="#ff8a80",
        courbe="#3ddc84", tenu="#4a3b2a", grille="#2a2f3a", repere="#ffffff", champ="#11141a", cle="#ffd54a"),
    "Cyberpunk": dict(
        style="cyber", police="Bahnschrift", fond="#020409", panneau="#050a1c", texte="#e6f7ff", doux="#86a3c7", eteint="#4a5a7d",
        sections=["#00e5ff", "#00e5ff", "#ff2fa8", "#ff2fa8", "#ffe600"], accent="#00e5ff", sur_accent="#ffffff",
        ok="#00e5ff", alerte="#ffe600", erreur="#ff5470", courbe="#00f0ff", tenu="#4a0c3c", grille="#12264d", repere="#ffe600", champ="#070d24", cle="#ff2fa8"),
    "Noir et blanc": dict(
        style="hud", police="Bahnschrift", fond="#0b0b0b", panneau="#111111", texte="#ffffff", doux="#a8a8a8", eteint="#666666",
        sections=["#ffffff"] * 5, accent="#ffffff", sur_accent="#000000", ok="#ffffff", alerte="#ffffff", erreur="#ffffff",
        courbe="#ffffff", tenu="#3a3a3a", grille="#2a2a2a", repere="#ffffff", champ="#000000", cle="#ffffff"),
    "Liquid glass": dict(
        style="verre", police="Segoe UI", fond="#4b5872", panneau="#56637d", texte="#ffffff", doux="#e2e8f4", eteint="#a3aec4",
        sections=["#ffffff"] * 5, accent="#ffffff", sur_accent="#ffffff", ok="#d9fff0", alerte="#ffe9b0", erreur="#ffd0d0",
        courbe="#ffffff", tenu="#7886a3", grille="#6f7d99", repere="#bfe6ff", champ="#3d4963", cle="#ffd54a"),
}


def rvb(h, a=255):
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), a)


def degrade(w, h, a, b, diag=False):
    """Dégradé (vertical ou diagonal) entre deux couleurs RGBA."""
    g = Image.linear_gradient("L").resize((w, h))
    if diag:
        x = Image.linear_gradient("L").rotate(90).resize((w, h))
        g = Image.blend(g, x, .5)
    return Image.composite(Image.new("RGBA", (w, h), b), Image.new("RGBA", (w, h), a), g)


def coins_coupes(x0, y0, x1, y1, c, coins="hbHB"):
    """Rectangle aux coins coupés. h/H : haut gauche/droite, b/B : bas gauche/droite."""
    P = [(x0 + c, y0), (x1 - c, y0)] if "h" in coins else [(x0, y0), (x1 - c, y0)]
    if "H" not in coins:
        P[-1] = (x1, y0)
    P += [(x1, y0 + c)] if "H" in coins else []
    P += [(x1, y1 - c), (x1 - c, y1)] if "B" in coins else [(x1, y1)]
    P += [(x0 + c, y1), (x0, y1 - c)] if "b" in coins else [(x0, y1)]
    P += [(x0, y0 + c)] if "h" in coins else []
    return P


def flou(im, r):
    """Flou gaussien ; sur une grande image, calculé en petit (invisible à l'oeil, bien plus rapide)."""
    k = 4 if im.width * im.height > 600_000 and r >= 6 else 1
    if k == 1:
        return im.filter(ImageFilter.GaussianBlur(r))
    p = im.resize((im.width // k, im.height // k), Image.BOX).filter(ImageFilter.GaussianBlur(r / k))
    return p.resize(im.size, Image.BILINEAR)


def forme(t, w, h, genre="bouton", etat="normal", couleur=None):
    """Image RGBA d'un bouton, d'un panneau ou d'un cadre, avec MARGE pixels de plus de chaque côté.
    genre : bouton, fort (action principale ou choix actif), panneau, cadre. etat : normal, survol, eteint."""
    S = 2 if w * h > 150_000 else SUR
    M = MARGE * S
    W, H = w * S + 2 * M, h * S + 2 * M
    b = (M, M, M + w * S - 1, M + h * S - 1)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    st, col = t["style"], couleur or t["accent"]
    grand, fort, survol, eteint = genre in ("panneau", "cadre"), genre == "fort", etat == "survol", etat == "eteint"

    if st == "plat":
        f = t["panneau"] if genre == "panneau" else "#0f1115" if genre == "cadre" else "#23272f" if eteint else \
            ("#6beba5" if survol else t["accent"]) if fort else "#3a4251" if survol else "#2d333f"
        d.rounded_rectangle(b, (6 if grand else 4) * S, fill=f)

    elif st == "cyber":
        c = (20 if genre == "panneau" else 12 if genre == "cadre" else min(9, h // 3)) * S
        P = coins_coupes(*b, c)
        if grand:
            d.polygon(P, fill=rvb(t["panneau"], 235))
            halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(halo).line(P + P[:2], fill=rvb("#1a6dff", 255), width=3 * S, joint="curve")
            im = Image.alpha_composite(flou(halo, 4 * S), im)
            d = ImageDraw.Draw(im)
            d.line(P + P[:2], fill=rvb("#1f7bff"), width=2 * S, joint="curve")
            i = 5 * S
            Q = coins_coupes(b[0] + i, b[1] + i, b[2] - i, b[3] - i, c - i // 2)
            d.line(Q + Q[:2], fill=rvb("#1b4fae", 170), width=S, joint="curve")
            L = 26 * S      # renforts cyan dans les coins
            for sx, sy, x, y in ((1, 1, b[0], b[1]), (-1, 1, b[2], b[1]), (1, -1, b[0], b[3]), (-1, -1, b[2], b[3])):
                x, y = x + sx * i, y + sy * i
                k = c - i // 2
                d.line([(x, y + sy * (k + L)), (x, y + sy * k), (x + sx * k, y), (x + sx * (k + L), y)],
                       fill=rvb("#19d3ff", 230), width=2 * S, joint="curve")
        else:
            if not eteint:
                halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(halo).line(P + P[:2], fill=rvb(col, 230 if fort or survol else 110), width=3 * S, joint="curve")
                im = halo.filter(ImageFilter.GaussianBlur((4 if fort or survol else 3) * S))
            plein = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            q = ImageDraw.Draw(plein)
            q.polygon(P, fill=rvb("#060b1f"))
            im = Image.alpha_composite(im, plein)
            voile = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            q = ImageDraw.Draw(voile)
            q.polygon(P, fill=rvb(col, 0 if eteint else 110 if fort and survol else 72 if fort else 55 if survol else 14))
            q.line(P + P[:2], fill=rvb(col, 60 if eteint else 255 if fort or survol else 170), width=int(1.6 * S), joint="curve")
            im = Image.alpha_composite(im, voile)

    elif st == "hud":
        blanc, gris = (255, 255, 255, 255), (88, 88, 88, 255)
        c = (18 if genre == "panneau" else 12 if genre == "cadre" else min(9, h // 3)) * S
        P = coins_coupes(*b, c, "Hb")
        if grand:
            d.polygon(P, fill=rvb(t["panneau"], 240))
            d.line(P + P[:2], fill=(255, 255, 255, 190), width=S, joint="curve")
            L, e = 46 * S, 4 * S       # barres épaisses et repères, comme un viseur
            d.line([(b[0], b[1] + L), (b[0], b[1]), (b[0] + L, b[1])], fill=blanc, width=e)
            d.line([(b[2], b[3] - L), (b[2], b[3]), (b[2] - L, b[3])], fill=blanc, width=e)
            m = (b[0] + b[2]) // 2
            d.polygon([(m - 34 * S, b[3]), (m + 34 * S, b[3]), (m + 28 * S, b[3] - 5 * S), (m - 28 * S, b[3] - 5 * S)], fill=blanc)
            for k in range(5):
                x = b[2] - c - (14 + 7 * k) * S
                d.line([(x, b[1] + 5 * S), (x - 4 * S, b[1] + 10 * S)], fill=(255, 255, 255, 170), width=2 * S)
        else:
            d.polygon(P, fill=(255, 255, 255, 255) if fort and not eteint else (58, 58, 58, 255) if survol else (16, 16, 16, 255))
            if fort and survol and not eteint:
                d.polygon(P, fill=(208, 208, 208, 255))
            d.line(P + P[:2], fill=gris if eteint else blanc, width=int(1.4 * S), joint="curve")
            if not eteint and h >= 26:
                d.line([(b[0] + c + 2 * S, b[3]), (b[0] + c + 26 * S, b[3])], fill=blanc, width=3 * S)

    else:   # verre
        r = min(h // 2, 24 if genre == "panneau" else 16) * S
        masque = Image.new("L", (W, H), 0)
        ImageDraw.Draw(masque).rounded_rectangle(b, r, fill=255)
        ombre = Image.new("RGBA", (W, H), (12, 18, 38, 0))
        ombre.putalpha(flou(masque, 4 * S).point(lambda v: int(v * (.10 if eteint else .30))))
        dehors = ImageChops.multiply(ombre.getchannel("A"), ImageChops.invert(masque))
        ombre.putalpha(dehors)
        haut, bas = (38, 14) if grand else (30, 12) if eteint else (112, 66) if fort and survol else (84, 44) if fort else (70, 34) if survol else (38, 12)
        corps = degrade(W, H, (255, 255, 255, haut), (255, 255, 255, bas))
        corps.putalpha(ImageChops.multiply(corps.getchannel("A"), masque))
        im = Image.alpha_composite(ombre, corps)
        # liseré : lumineux en haut à gauche et en bas à droite, presque absent ailleurs
        dedans = Image.new("L", (W, H), 0)
        e = int(1.4 * S)
        ImageDraw.Draw(dedans).rounded_rectangle((b[0] + e, b[1] + e, b[2] - e, b[3] - e), max(1, r - e), fill=255)
        bord = ImageChops.subtract(masque, dedans)
        g = Image.linear_gradient("L").resize((W, H))
        g = Image.blend(g, Image.linear_gradient("L").rotate(90).resize((W, H)), .5)
        lum = g.point(lambda v: int((70 + 185 * abs(v / 127.5 - 1) ** 1.2) * (.35 if eteint else 1)))
        im = Image.alpha_composite(im, Image.merge("RGBA", [Image.new("L", (W, H), 255)] * 3 + [ImageChops.multiply(bord, lum)]))
        if not eteint:     # reflets sur les arêtes
            ref = Image.new("L", (W, H), 0)
            q = ImageDraw.Draw(ref)
            lr = min(70 * S, (b[2] - b[0]) // 3)
            q.ellipse((b[0] + r // 2, b[1] - S, b[0] + r // 2 + lr, b[1] + 3 * S), fill=255)
            q.ellipse((b[2] - r // 2 - lr, b[3] - 3 * S, b[2] - r // 2, b[3] + S), fill=230)
            ref = ref.filter(ImageFilter.BoxBlur(1.3 * S))
            im = Image.alpha_composite(im, Image.merge("RGBA", [Image.new("L", (W, H), 255)] * 3 + [ref]))
    return im.resize((w + 2 * MARGE, h + 2 * MARGE), Image.LANCZOS)


def fond(t, w, h):
    """Décor derrière les panneaux."""
    im = Image.new("RGBA", (w, h), rvb(t["fond"]))
    calque = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(calque)
    if t["style"] == "cyber":
        for x in range(0, w, 48):
            d.line([(x, 0), (x, h)], fill=(40, 90, 190, 34))
        for y in range(0, h, 48):
            d.line([(0, y), (w, y)], fill=(40, 90, 190, 34))
    elif t["style"] == "hud":
        a = 34
        for k, y in enumerate(range(-a, h + a, int(a * .87))):
            for x in range(-a, w + a, a * 3):
                x += a * 3 // 2 * (k % 2)
                d.line([(x, y), (x + a, y), (x + a * 3 // 2, y + int(a * .87)), (x + a, y + int(a * 1.74))], fill=(255, 255, 255, 13))
                d.line([(x, y), (x - a // 2, y + int(a * .87)), (x, y + int(a * 1.74))], fill=(255, 255, 255, 13))
        for r in (150, 168, 260, 390):
            d.ellipse((90 - r, 60 - r, 90 + r, 60 + r), outline=(255, 255, 255, 20))
    elif t["style"] == "verre":
        im = degrade(w, h, rvb("#6d7c94"), rvb("#262e4a"), diag=True)
        for x, y, r, c in ((.12, .85, .30, (150, 190, 235, 70)), (.62, .10, .26, (190, 205, 235, 60)), (.92, .75, .34, (110, 120, 190, 80))):
            r = int(r * max(w, h))
            d.ellipse((x * w - r, y * h - r, x * w + r, y * h + r), fill=c)
        petit = calque.resize((max(1, w // 8), max(1, h // 8))).filter(ImageFilter.GaussianBlur(14))
        calque = petit.resize((w, h), Image.BICUBIC)
    return Image.alpha_composite(im, calque)


class Toile(tk.Canvas):
    """Canevas qui contient tout : décor, textes, boutons. s = facteur de taille (écrans haute définition)."""
    def __init__(self, parent, theme, s=1.0):
        super().__init__(parent, highlightthickness=0, bd=0)
        self.s, self.elements, self.panneaux, self.cache, self.polices = s, [], [], {}, {}
        self.sous = self.prise = None
        self.theme(theme)
        self.bind("<Motion>", self._bouge)
        self.bind("<Leave>", lambda e: self._survoler(None))
        self.bind("<Button-1>", self._bas)
        self.bind("<B1-Motion>", self._tire)
        self.bind("<ButtonRelease-1>", self._haut)

    def theme(self, nom):
        self.t = THEMES[nom]
        self.cache.clear()
        self.polices.clear()
        self.configure(bg=self.t["fond"])

    def police(self, px, gras=False):
        cle = (px, gras)
        if cle not in self.polices:
            self.polices[cle] = tkfont.Font(self, family=self.t["police"], size=-round(px * self.s), weight="bold" if gras else "normal")
        return self.polices[cle]

    def image(self, w, h, genre, etat, couleur):
        cle = (w, h, genre, etat, couleur)
        if cle not in self.cache:
            if len(self.cache) > 300:
                self.cache.clear()
            self.cache[cle] = ImageTk.PhotoImage(forme(self.t, w, h, genre, etat, couleur), master=self)
        return self.cache[cle]

    def decor(self, w, h, panneaux):
        """Redessine le fond et les panneaux [(x, y, w, h, genre)], puis tous les éléments."""
        self.fond_img = fond(self.t, w, h)
        for x, y, pw, ph, genre in panneaux:
            if pw > 4 and ph > 4:
                p = forme(self.t, pw, ph, genre)
                self.fond_img.alpha_composite(p, (max(0, x - MARGE), max(0, y - MARGE)), (max(0, MARGE - x), max(0, MARGE - y)))
        self.fond_tk = ImageTk.PhotoImage(self.fond_img.convert("RGB"), master=self)
        self.delete("decor")
        self.create_image(0, 0, anchor="nw", image=self.fond_tk, tags="decor")
        self.tag_lower("decor")
        for e in self.elements:
            e.peindre()

    def morceau(self, x, y, w, h):
        """Découpe du décor, pour l'image de fond d'un canevas posé par-dessus."""
        return ImageTk.PhotoImage(self.fond_img.crop((x, y, x + w, y + h)).convert("RGB"), master=self)

    def _trouver(self, e):
        for w in reversed(self.elements):
            if w.actif and w.cliquable and w.x <= e.x <= w.x + w.w and w.y <= e.y <= w.y + w.h:
                return w

    def _survoler(self, w):
        if w is not self.sous:
            for q, v in ((self.sous, False), (w, True)):
                if q is not None:
                    q.survol = v
                    q.peindre()
            self.sous = w
            self.configure(cursor="hand2" if w else "")

    def _bouge(self, e):
        self._survoler(self._trouver(e))

    def _bas(self, e):
        self.focus_set()
        self.prise = self._trouver(e)
        if self.prise:
            self.prise.appui(e)

    def _tire(self, e):
        if self.prise:
            self.prise.tire(e)

    def _haut(self, e):
        w, self.prise = self.prise, None
        if w and self._trouver(e) is w:
            w.clic(e)


class Element:
    cliquable = True

    def __init__(self, toile, section=0):
        self.c, self.section = toile, section
        self.x = self.y = self.w = self.h = 0
        self.actif, self.survol, self.tag = True, False, f"e{len(toile.elements)}"
        toile.elements.append(self)

    def place(self, x, y, w, h):
        self.x, self.y, self.w, self.h = int(x), int(y), max(4, int(w)), max(4, int(h))

    def couleur(self):
        return self.c.t["sections"][self.section] if self.c.t["style"] == "cyber" else None

    def poser(self, genre, etat, x=None, y=None, w=None, h=None):
        x, y = self.x if x is None else int(x), self.y if y is None else int(y)
        im = self.c.image(int(w or self.w), int(h or self.h), genre, etat, self.couleur())
        self.c.create_image(x - MARGE, y - MARGE, anchor="nw", image=im, tags=self.tag)

    def state(self, etats):
        actif = "disabled" not in etats
        if actif != self.actif:
            self.actif = actif
            self.survol = self.survol and actif
            if self.w:
                self.peindre()

    def appui(self, e): pass
    def tire(self, e): pass
    def clic(self, e): pass


class Texte(Element):
    cliquable = False

    def __init__(self, toile, texte="", ton="texte", px=13, gras=False, ancre="nw", section=0):
        super().__init__(toile, section)
        self.texte, self.ton, self.px, self.gras, self.ancre = texte, ton, px, gras, ancre

    def config(self, text=None, ton=None):
        if (text is None or text == self.texte) and (ton is None or ton == self.ton):
            return
        self.texte, self.ton = self.texte if text is None else text, ton or self.ton
        if self.w:
            self.peindre()

    def cget(self, _):
        return self.texte

    def peindre(self):
        c, t = self.c, self.c.t
        c.delete(self.tag)
        col = t["sections"][self.section] if self.ton == "titre" else t[self.ton]
        x = self.x + (self.w if "e" in self.ancre else self.w / 2 if self.ancre == "center" else 0)
        y = self.y + (self.h / 2 if self.ancre in ("e", "w", "center") else 0)
        c.create_text(x, y, text=self.texte, fill=col, font=c.police(self.px, self.gras), anchor=self.ancre, tags=self.tag,
                      width=self.w, justify="right" if "e" in self.ancre else "left")


class Bouton(Element):
    def __init__(self, toile, texte, commande, fort=False, section=0, px=13):
        super().__init__(toile, section)
        self.texte, self.commande, self.fort, self.px = texte, commande, fort, px

    def config(self, text):
        if text != self.texte:
            self.texte = text
            if self.w:
                self.peindre()

    def peindre(self):
        c, t = self.c, self.c.t
        c.delete(self.tag)
        self.poser("fort" if self.fort else "bouton", "eteint" if not self.actif else "survol" if self.survol else "normal")
        col = t["eteint"] if not self.actif else t["sur_accent"] if self.fort else t["sections"][self.section] if t["style"] == "cyber" else t["texte"]
        c.create_text(self.x + self.w / 2, self.y + self.h / 2, text=self.texte, fill=col, font=c.police(self.px, self.fort), tags=self.tag)

    def invoke(self):
        if self.actif:
            self.commande()

    def clic(self, e):
        self.invoke()


class Choix(Element):
    """Rangée de choix : un seul actif."""
    def __init__(self, toile, var, valeurs, commande, section=0):
        super().__init__(toile, section)
        self.var, self.valeurs, self.commande = var, list(valeurs), commande
        var.trace_add("write", lambda *_: self.peindre() if self.w else None)

    def peindre(self):
        c, t, n = self.c, self.c.t, len(self.valeurs)
        c.delete(self.tag)
        g = 6 * c.s
        self.pas = (self.w + g) / n
        for i, v in enumerate(self.valeurs):
            pris = v == self.var.get()
            x = self.x + i * self.pas
            self.poser("fort" if pris else "bouton", "normal", x=x, w=self.pas - g)
            col = t["sur_accent"] if pris else t["sections"][self.section] if t["style"] == "cyber" else t["texte"]
            c.create_text(int(x) + (self.pas - g) / 2, self.y + self.h / 2, text=v, fill=col, font=c.police(13, pris), tags=self.tag)

    def clic(self, e):
        self.var.set(self.valeurs[min(len(self.valeurs) - 1, int((e.x - self.x) / self.pas))])
        self.commande()


class Case(Element):
    def __init__(self, toile, texte, var, commande=lambda: None, section=0, px=13):
        super().__init__(toile, section)
        self.texte, self.var, self.commande, self.px = texte, var, commande, px

    def peindre(self):
        c, t, k = self.c, self.c.t, int(18 * self.c.s)
        c.delete(self.tag)
        y = self.y + (self.h - k) // 2
        etat = "normal" if self.actif else "eteint"
        self.poser("fort" if self.var.get() and self.actif else "bouton", etat, y=y, w=k, h=k)
        if self.var.get() and self.actif:
            c.create_line(self.x + k * .25, y + k * .52, self.x + k * .43, y + k * .72, self.x + k * .77, y + k * .3,
                          fill=t["sur_accent"], width=2.2 * c.s, tags=self.tag)
        c.create_text(self.x + k + 9 * c.s, self.y + self.h / 2, text=self.texte, anchor="w", tags=self.tag,
                      fill=t["texte"] if self.actif else t["eteint"], font=c.police(self.px))

    def clic(self, e):
        self.var.set(not self.var.get())
        self.peindre()
        self.commande()


class Glissiere(Element):
    def __init__(self, toile, a=0, b=100, valeur=0, commande=None, section=0):
        super().__init__(toile, section)
        self.a, self.b, self.v, self.commande = a, b, valeur, commande

    def config(self, to):
        self.b = to

    def get(self):
        return self.v

    def set(self, v):
        self.v = min(max(float(v), self.a), self.b)
        if self.w:
            self.peindre()
        if self.commande:
            self.commande(self.v)

    def peindre(self):
        c, t, s = self.c, self.c.t, self.c.s
        c.delete(self.tag)
        k = int((16 if t["style"] != "verre" else 20) * s)
        larg = k if t["style"] != "verre" else int(k * 1.5)
        y = self.y + self.h / 2
        x = self.x + (self.v - self.a) / max(1e-9, self.b - self.a) * (self.w - larg)
        col = self.couleur() or t["accent"]
        ep = (2 if t["style"] == "hud" else 5) * s
        c.create_line(self.x, y, self.x + self.w, y, fill=t["grille"] if t["style"] != "hud" else "#6a6a6a", width=ep, tags=self.tag,
                      capstyle="round" if t["style"] == "verre" else "butt")
        if x > self.x + 1:
            c.create_line(self.x, y, x + larg / 2, y, fill=col, width=ep, tags=self.tag, capstyle="round" if t["style"] == "verre" else "butt")
        if t["style"] == "cyber":       # losange
            m = k / 2
            c.create_polygon(x + m, y - m, x + 2 * m, y, x + m, y + m, x, y, fill="#ffffff" if self.survol else t["champ"], outline=col, width=2 * s, tags=self.tag)
        elif t["style"] == "hud":       # viseur
            m = k / 2
            c.create_oval(x, y - m, x + k, y + m, fill="#ffffff" if self.survol else "#111111", outline="#ffffff", width=1.5 * s, tags=self.tag)
            c.create_oval(x + m - 2 * s, y - 2 * s, x + m + 2 * s, y + 2 * s, fill="#000000" if self.survol else "#ffffff", outline="", tags=self.tag)
        else:
            self.poser("fort", "survol" if self.survol else "normal", x=x, y=y - k / 2, w=larg, h=k)

    def _vers(self, e):
        k = 16 * self.c.s
        self.set(self.a + (e.x - self.x - k / 2) / max(1, self.w - k) * (self.b - self.a))

    appui = tire = _vers


class Barre(Element):
    cliquable = False
    v = 0.0

    def __setitem__(self, _, v):
        self.v = float(v)
        if self.w:
            self.peindre()

    def peindre(self):
        c, t = self.c, self.c.t
        c.delete(self.tag)
        c.create_rectangle(self.x, self.y, self.x + self.w, self.y + self.h, fill=t["champ"], outline=t["grille"], tags=self.tag)
        if self.v > 0:
            c.create_rectangle(self.x, self.y, self.x + self.w * min(1, self.v), self.y + self.h, fill=t["accent"], outline="", tags=self.tag)
