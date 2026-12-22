"""
OpenDoor (Roblox) - version 5 : détection améliorée, calibrage de la couleur, repérage de la zone.

Nouveautés de la version 5 :
    - détection plus fiable : calibrage de la vraie couleur du bouton, confirmation sur
      plusieurs analyses consécutives (moins de fausses détections), nouvel appui si le
      bouton reste affiché
    - bouton « Repérer la zone » : retrouve tout seul la zone verte à l'écran
    - indicateur de détection en direct (pourcentage de vert vu / seuil)
    - peut être transformé en .exe avec Creer_exe.bat

Rappel de la version 4 : nouvelle interface, 3 thèmes, plus de réglages.

Nouveautés par rapport à la version 3 :
    - 3 thèmes au choix (Néon, Minimal, Nocturna) : onglet « Réglages »
    - petit graphique d'activité (60 dernières minutes)
    - onglet « Réglages » : vitesse de détection, pause après une offre, durée d'appui,
      touche et délais anti-AFK, raccourcis clavier modifiables
    - mêmes fonctions qu'avant (notifications Discord, bilan, reconnexion)
    - l'ancien fichier config.json reste compatible

Installation :
    pip install mss numpy pillow pydirectinput pynput pytesseract
    + Tesseract OCR (https://github.com/UB-Mannheim/tesseract/wiki)
      (nécessaire seulement pour le total gagné et la reconnexion)

Raccourcis par défaut (modifiables dans « Réglages ») :
    F6  = démarrer / arrêter
    F8  = choisir la zone « Accepter »
    F9  = choisir la zone de déconnexion
    F10 = choisir la zone « Somme » (facultative, sert au total gagné)
"""
import ctypes
import json
import os
import queue
import random
import re
import sys
import threading
import time
import tkinter as tk
import urllib.request
from tkinter import messagebox



def erreur_fatale(texte):
    """Affiche l'erreur dans une fenêtre (et dans erreur.log) au lieu de fermer en silence."""
    try:
        with open("erreur.log", "w", encoding="utf-8") as f:
            f.write(texte)
    except Exception:
        pass
    try:
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("OpenDoor : erreur", texte)
        r.destroy()
    except Exception:
        print(texte)
        input("Appuie sur Entrée pour fermer...")


try:
    import mss
    import numpy as np
    import pydirectinput
    import pytesseract
    from PIL import Image
    from pynput import keyboard
except ImportError as _e:
    erreur_fatale(
        f"Il manque une bibliothèque Python : {_e.name}\n\n"
        "Ouvre l'invite de commandes (touche Windows, tape cmd) et copie cette ligne :\n\n"
        "pip install mss numpy pillow pydirectinput pynput pytesseract\n\n"
        "Puis relance l'appli.")
    raise SystemExit(1)

try:
    import winsound
except ImportError:  # pas sous Windows
    winsound = None

try:  # évite les décalages de coordonnées avec la mise à l'échelle Windows
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

for _p in (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
):
    if os.path.exists(_p):
        pytesseract.pytesseract.tesseract_cmd = _p
        break

# ======================= RÉGLAGES FIXES =======================
RECO_CHECK_EVERY = 10       # secondes entre deux vérifications de déconnexion
RECO_COOLDOWN = 60          # secondes d'attente entre deux tentatives de reconnexion
RECO_ABSENT_APRES = 20      # secondes sans fenêtre Roblox avant de la relancer
POLL_MS = 200               # rafraîchissement de l'interface (ms)
LOG_MAX_LIGNES = 150        # taille maximale du journal
MOTS_DECO = ("connect", "error code", "code d'erreur", "expuls", "kicked")
CONFIG = "config.json"
if os.environ.get("OPENDOOR_CONFIG_DIR"):  # lancée par OpenDoor.exe : dossier de données
    CONFIG = os.path.join(os.environ["OPENDOOR_CONFIG_DIR"], "config.json")
elif getattr(sys, "frozen", False):        # .exe simple : la config reste à côté du programme
    CONFIG = os.path.join(os.path.dirname(sys.executable), "config.json")
MESSAGES = {
    "bouton": "Entoure le mot vert « Accepter »",
    "deco": "Entoure la zone du message de déconnexion (avec le bouton « Reconnecter »)",
    "texte": "Entoure la ligne avec la somme ($...)",
}

# Valeurs par défaut des réglages (modifiables dans l'onglet « Réglages »)
DEF_COOLDOWN = 3.0          # pause après une acceptation (s)
DEF_DUREE = 0.12            # durée pendant laquelle la touche reste enfoncée (s)
DEF_SCAN = 0.10             # délai entre deux analyses de l'écran (s)
DEF_STAB = 2                # analyses consécutives qui doivent voir le vert avant d'appuyer
TOL_CAL = 80                # tolérance autour de la couleur calibrée (somme des écarts B+G+R)
DEF_AFK_KEY = "space"
DEF_AFK_MIN, DEF_AFK_MAX = 45.0, 90.0
DEF_RACCOURCIS = {"toggle": "f6", "bouton": "f8", "deco": "f9", "texte": "f10", "jeu": "f7"}
GRAPH_SEAUX, GRAPH_PAS = 12, 300      # 12 barres de 5 minutes = 60 minutes

FONT = "Segoe UI"

# Thèmes : (bg = fond, card/card2 = cartes, start = bouton Démarrer, green = gains / succès)
THEMES = {
    "Néon": {
        "bg": "#0a0a14", "card": "#12122a", "card2": "#1b1b3a", "border": "#2a2a5a",
        "text": "#e8f0ff", "muted": "#9aa6d0", "accent": "#00e5ff",
        "start": "#00e5ff", "start_fg": "#04141a", "green": "#19f0a0",
        "red": "#ff5c7c", "orange": "#ffb347", "ok_bg": "#06302a", "err_bg": "#33101c",
    },
    "Minimal": {
        "bg": "#17181b", "card": "#1f2023", "card2": "#2a2c30", "border": "#3a3c41",
        "text": "#ececee", "muted": "#9a9ca3", "accent": "#8fd19e",
        "start": "#8fd19e", "start_fg": "#0f1a12", "green": "#8fd19e",
        "red": "#ff6b6b", "orange": "#ffb347", "ok_bg": "#1d2e22", "err_bg": "#33201f",
    },
    "Nocturna": {
        "bg": "#150c2e", "card": "#201344", "card2": "#2d1d5c", "border": "#463389",
        "text": "#efe9ff", "muted": "#b9a8e6", "accent": "#a58bff",
        "start": "#7c4dff", "start_fg": "#ffffff", "green": "#7de2b8",
        "red": "#ff7a9c", "orange": "#ffcf70", "ok_bg": "#133a31", "err_bg": "#3d1530",
    },
}
THEME_DEFAUT = "Nocturna"
T = dict(THEMES[THEME_DEFAUT])   # palette active (lue à chaque création de widget)
# ==============================================================

pydirectinput.PAUSE = 0.02


def set_theme(nom):
    T.clear()
    T.update(THEMES.get(nom, THEMES[THEME_DEFAUT]))


def nombre(texte, defaut, mini, maxi):
    """Convertit un texte en nombre, borné entre mini et maxi (valeur par défaut si illisible)."""
    try:
        v = float(str(texte).replace(",", ".").strip())
    except ValueError:
        return defaut
    return max(mini, min(maxi, v))


def nom_touche(key):
    """Nom en minuscules d'une touche pynput (« f6 », « a »...), ou '' si inconnue."""
    n = getattr(key, "name", None)
    if n:
        return n.lower()
    c = getattr(key, "char", None)
    return c.lower() if c else ""


# ---------------------- Fonctions utilitaires ----------------------
def titre_fenetre_active():
    """Titre de la fenêtre au premier plan (Windows uniquement)."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value
    except Exception:
        return ""


def roblox_ouvert():
    """True si une fenêtre intitulée « Roblox » existe (Windows uniquement)."""
    if os.name != "nt":
        return True
    user32 = ctypes.windll.user32
    trouve = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.strip().lower() == "roblox":
                    trouve.append(hwnd)
                    return False
        return True

    user32.EnumWindows(proto(cb), 0)
    return bool(trouve)


def lancer_jeu(lien):
    """Relance le jeu Roblox à partir d'un lien ou d'un identifiant de jeu."""
    m = re.search(r"(\d{5,})", lien or "")
    if not m or not hasattr(os, "startfile"):
        return False
    os.startfile(f"roblox://experiences/start?placeId={m.group(1)}")
    return True


def grab(sct, box):
    return np.array(sct.grab(box))[:, :, :3]  # BGR


def masque_vert(p, cal=None):
    """Masque des pixels « vert Accepter ». p : image BGR (int16).
    Avec une couleur calibrée (cal = [b, g, r]) on cherche cette couleur, sinon le vert standard."""
    if cal:
        ecart = np.abs(p - np.array(cal, dtype=np.int16)).sum(axis=2)
        return ecart < TOL_CAL
    b, g, r = p[..., 0], p[..., 1], p[..., 2]
    return (g > 200) & (r < 150) & (b < 180) & ((g - r) > 80)


def ratio_vert(img, cal=None):
    """Part de pixels « vert Accepter » (analyse un pixel sur deux : 4x plus léger)."""
    p = img[::2, ::2].astype(np.int16)
    return float(masque_vert(p, cal).mean())


def calibrer_couleur(img):
    """Apprend la couleur du vert de « Accepter » : médiane des pixels les plus verts.
    Retourne [b, g, r], ou None si aucun vert net n'est visible dans l'image."""
    p = img.reshape(-1, 3).astype(np.int16)
    vert = p[:, 1] - (p[:, 0] + p[:, 2]) // 2
    ok = vert > 60
    if int(ok.sum()) < 20:
        return None
    seuil = np.percentile(vert[ok], 60)          # on garde le cœur des lettres, pas les bords flous
    coeur = p[ok & (vert >= seuil)]
    return [int(x) for x in np.median(coeur, axis=0)]


def trouver_zone(ecran, cal=None, cell=24):
    """Cherche la tache verte « Accepter » sur une capture d'écran entière (BGR).
    Retourne {left, top, width, height} relatif à la capture, ou None."""
    p = ecran[::2, ::2].astype(np.int16)
    m = masque_vert(p, cal)
    c = cell // 2
    gh, gw = m.shape[0] // c, m.shape[1] // c
    if gh == 0 or gw == 0:
        return None
    g = m[:gh * c, :gw * c].reshape(gh, c, gw, c).sum(axis=(1, 3))
    if g.max() < 6:
        return None
    depart = tuple(int(v) for v in np.unravel_index(np.argmax(g), g.shape))
    vu, pile = {depart}, [depart]
    while pile:                                   # on élargit aux cases voisines contenant du vert
        y, x = pile.pop()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                ny, nx = y + dy, x + dx
                if 0 <= ny < gh and 0 <= nx < gw and (ny, nx) not in vu and g[ny, nx] >= 2:
                    vu.add((ny, nx))
                    pile.append((ny, nx))
    ys = [v[0] for v in vu]
    xs = [v[1] for v in vu]
    y0, y1 = max(min(ys) - 2, 0), min(max(ys) + 3, gh)
    x0, x1 = max(min(xs) - 2, 0), min(max(xs) + 3, gw)
    f = 2 * c                                     # taille réelle d'une case
    return {"left": int(x0 * f), "top": int(y0 * f),
            "width": int((x1 - x0) * f), "height": int((y1 - y0) * f)}


def lire_montant(img):
    """Lit un montant « $938 » dans une image BGR. Retourne (entier ou None, texte brut)."""
    blanc = img.min(axis=2) > 225          # texte blanc -> noir sur fond blanc
    bw = np.where(blanc, 0, 255).astype(np.uint8)
    pil = Image.fromarray(bw).resize((bw.shape[1] * 2, bw.shape[0] * 2))
    txt = pytesseract.image_to_string(pil, config="--psm 6")
    m = re.search(r"[\$S]\s*(\d[\d\s.,]*)", txt)
    chiffres = re.sub(r"\D", "", m.group(1)) if m else ""
    return (int(chiffres) if chiffres else None), txt.strip()


def ocr_mots(img):
    """OCR d'une zone : liste de (mot en minuscules, x centre, y centre) relatifs à la zone."""
    gris = img.mean(axis=2).astype(np.uint8)
    h, w = gris.shape
    echelle = 2 if w * h < 400_000 else 1   # grande zone : pas d'agrandissement (plus rapide)
    mots = []
    for variante in (gris, 255 - gris):     # texte clair ou foncé
        pil = Image.fromarray(variante)
        if echelle != 1:
            pil = pil.resize((w * echelle, h * echelle))
        d = pytesseract.image_to_data(pil, config="--psm 11", output_type=pytesseract.Output.DICT)
        for i, t in enumerate(d["text"]):
            t = t.strip()
            if t:
                cx = (d["left"][i] + d["width"][i] / 2) / echelle
                cy = (d["top"][i] + d["height"][i] / 2) / echelle
                mots.append((t.lower(), cx, cy))
        if any("reconnect" in m[0] for m in mots):   # bouton trouvé : inutile de continuer
            break
    return mots


def envoyer_discord(url, texte):
    data = json.dumps({"content": texte}).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "OpenDoor/5.0"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def bip():
    if winsound:
        try:
            winsound.Beep(880, 150)
        except Exception:
            pass


def choisir_zone(root, message):
    """Voile plein écran : trace un rectangle à la souris. Échap = annuler."""
    res, st = {}, {}
    top = tk.Toplevel(root)
    top.attributes("-fullscreen", True)
    top.attributes("-topmost", True)
    top.attributes("-alpha", 0.3)
    top.configure(bg="black")
    canvas = tk.Canvas(top, bg="black", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    canvas.create_text(
        top.winfo_screenwidth() // 2, 60, text=message + "   (Échap = annuler)",
        fill="white", font=("Arial", 22, "bold"),
    )

    def press(e):
        st["x0"], st["y0"] = e.x, e.y
        st["X0"], st["Y0"] = e.x_root, e.y_root
        st["r"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=3)

    def drag(e):
        if "r" in st:
            canvas.coords(st["r"], st["x0"], st["y0"], e.x, e.y)

    def release(e):
        if "r" not in st:
            return
        x1, x2 = sorted((st["X0"], e.x_root))
        y1, y2 = sorted((st["Y0"], e.y_root))
        if x2 - x1 > 3 and y2 - y1 > 3:
            res["box"] = {"left": x1, "top": y1, "width": x2 - x1, "height": y2 - y1}
        top.destroy()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", release)
    top.bind("<Escape>", lambda e: top.destroy())
    top.focus_force()
    try:
        top.wait_visibility()
        top.grab_set()
    except tk.TclError:
        pass
    root.wait_window(top)
    return res.get("box")



# ---------------------- Petits composants d'interface ----------------------
def lbl(parent, text="", muted=False, size=10, bold=False, bg=None):
    return tk.Label(parent, text=text, bg=bg or T["card"], fg=T["muted"] if muted else T["text"],
                    font=(FONT, size, "bold" if bold else "normal"), anchor="w")


def chk(parent, text, var):
    return tk.Checkbutton(parent, text=text, variable=var, bg=T["card"], fg=T["text"],
                          activebackground=T["card"], activeforeground=T["text"],
                          selectcolor=T["card2"], font=(FONT, 10), bd=0, highlightthickness=0,
                          anchor="w", cursor="hand2")


def ent(parent, var, width=10, show=None):
    return tk.Entry(parent, textvariable=var, width=width, show=show, bg=T["card2"], fg=T["text"],
                    insertbackground=T["text"], relief="flat", font=(FONT, 10),
                    highlightthickness=1, highlightbackground=T["border"],
                    highlightcolor=T["accent"])


def btn(parent, text, cmd, color=None, fg=None, hover="auto", bold=False, pad=14):
    color = color or T["card2"]
    fg = fg or T["text"]
    hover = T["border"] if hover == "auto" else hover
    b = tk.Button(parent, text=text, command=cmd, bg=color, fg=fg,
                  activebackground=hover or color, activeforeground=fg,
                  relief="flat", bd=0, padx=pad, pady=7, cursor="hand2",
                  font=(FONT, 10, "bold" if bold else "normal"), disabledforeground=T["muted"])
    if hover:
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=color))
    return b


# ---------------------- Application ----------------------
class App:
    def __init__(self, root, host=None):
        """host : cadre d'un autre programme (le launcher) dans lequel l'appli s'affiche ; None = fenêtre à elle."""
        self.root = root
        self.host = host
        self.cont = host if host is not None else root
        if host is None:
            root.title("OpenDoor")
            try:
                for _b in (getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(__file__))):
                    _i = os.path.join(_b, "OpenDoor.ico")
                    if _b and os.path.exists(_i):
                        root.iconbitmap(_i)
                        break
            except Exception:
                pass
            root.resizable(False, False)

        self.q = queue.Queue()
        self.stop_evt = threading.Event()
        self.thread = None

        # statistiques de session
        self.accepts = 0
        self.total = 0
        self.nb_illisibles = 0
        self.derniere = None
        self.debut = None
        self.session_s = 0
        self.historique = []        # (heure, montant) de chaque offre acceptée
        self.journal = []           # lignes du journal (pour les réafficher si on change de thème)
        self.reco_etat = {}
        self._tick = 0
        self._cache = {}
        self.onglet_actif = "Détection"

        cfg = self.charger_config()
        self.zones = cfg.get("zones", {})
        self.cal = cfg.get("couleur_cal")      # couleur calibrée [b, g, r] ou None
        self.live_ratio = None
        self.v_theme = tk.StringVar(value=cfg.get("theme", THEME_DEFAUT))
        set_theme(self.v_theme.get())
        self.cont.configure(bg=T["bg"])

        self.v_seuil = tk.StringVar(value=str(cfg.get("seuil_vert", 2)))
        self.v_accept = tk.StringVar(value=cfg.get("touche_accepter", "e"))
        self.v_afk = tk.BooleanVar(value=cfg.get("afk", True))
        self.v_focus = tk.BooleanVar(value=cfg.get("focus_roblox", True))
        self.v_top = tk.BooleanVar(value=cfg.get("toujours_devant", True))
        self.v_webhook = tk.StringVar(value=cfg.get("webhook", ""))
        self.v_n_accept = tk.BooleanVar(value=cfg.get("notif_acceptation", False))
        self.v_n_erreur = tk.BooleanVar(value=cfg.get("notif_problemes", True))
        self.v_son = tk.BooleanVar(value=cfg.get("son", True))
        self.v_inactif = tk.StringVar(value=str(cfg.get("alerte_inactivite_min", 30)))
        self.v_reco = tk.BooleanVar(value=cfg.get("reconnexion", False))
        self.v_lien = tk.StringVar(value=cfg.get("lien_jeu", ""))
        self.v_bilan = tk.BooleanVar(value=cfg.get("bilan_arret", True))
        # nouveaux réglages
        self.v_cooldown = tk.StringVar(value=str(cfg.get("pause_apres_accept", DEF_COOLDOWN)))
        self.v_duree = tk.StringVar(value=str(cfg.get("duree_appui", DEF_DUREE)))
        self.v_scan = tk.StringVar(value=str(cfg.get("delai_detection", DEF_SCAN)))
        self.v_afk_key = tk.StringVar(value=cfg.get("afk_touche", DEF_AFK_KEY))
        self.v_afk_min = tk.StringVar(value=str(cfg.get("afk_min", DEF_AFK_MIN)))
        self.v_afk_max = tk.StringVar(value=str(cfg.get("afk_max", DEF_AFK_MAX)))
        self.v_stab = tk.StringVar(value=str(cfg.get("stabilite", DEF_STAB)))
        self.v_retry = tk.BooleanVar(value=cfg.get("reessayer", True))
        rac = cfg.get("raccourcis", {})
        self.v_rac = {k: tk.StringVar(value=rac.get(k, d)) for k, d in DEF_RACCOURCIS.items()}

        self.reglages = {}
        variables = [self.v_seuil, self.v_accept, self.v_afk, self.v_focus, self.v_webhook,
                     self.v_n_accept, self.v_n_erreur, self.v_son, self.v_inactif,
                     self.v_reco, self.v_lien, self.v_cooldown, self.v_duree, self.v_scan,
                     self.v_afk_key, self.v_afk_min, self.v_afk_max, self.v_stab,
                     self.v_retry] + list(self.v_rac.values())
        for v in variables:
            v.trace_add("write", lambda *a: self.maj_reglages())
        self.maj_reglages()

        if host is None:
            root.attributes("-topmost", self.v_top.get())
            self.v_top.trace_add("write", lambda *a: root.attributes("-topmost", self.v_top.get()))
        for v in self.v_rac.values():
            v.trace_add("write", lambda *a: self.maj_libelles())

        self.construire()
        self.maj_etats()
        self.maj_statut(False)
        self.maj_stats()
        self.maj_libelles()

        keyboard.Listener(on_press=self.on_key).start()
        if host is None:
            root.protocol("WM_DELETE_WINDOW", self.fermer)
        self.mini = None
        self.poll()
        if self.mode_jeu_demande():
            root.after(300, self._mini_securise)

    # ---------- Mode jeu (petite fenêtre) ----------
    def mode_jeu_demande(self):
        try:
            with open(os.path.join(os.environ["OPENDOOR_CONFIG_DIR"], "profil.json"), encoding="utf-8") as f:
                return bool(json.load(f).get("mode_jeu"))
        except Exception:
            return False

    def _mini_securise(self):
        try:
            self.vers_mini()
        except Exception:
            import traceback
            traceback.print_exc()
            try:
                self.root.deiconify()
            except Exception:
                pass

    def vers_mini(self):
        if self.mini is None:
            m = tk.Toplevel(self.root)
            m.title("OpenDoor")
            m.configure(bg=T["bg"])
            m.resizable(False, False)
            m.attributes("-topmost", True)
            try:
                for _b in (getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(__file__))):
                    _i = os.path.join(_b, "OpenDoor.ico")
                    if _b and os.path.exists(_i):
                        m.iconbitmap(_i)
                        break
            except Exception:
                pass
            m.protocol("WM_DELETE_WINDOW", self.fermer)
            haut = tk.Frame(m, bg=T["bg"], padx=10, pady=8)
            haut.pack(fill="x")
            tk.Label(haut, text="OpenDoor", bg=T["bg"], fg=T["text"], font=(FONT, 10, "bold")).pack(side="left")
            self.mi_statut = tk.Label(haut, text="", font=(FONT, 8, "bold"), padx=8, pady=2)
            self.mi_statut.pack(side="left", padx=8)
            self.mi_exp = tk.Button(haut, text="⤢", command=self.vers_complet, bg=T["card2"], fg=T["text"], relief="flat",
                      bd=0, padx=8, cursor="hand2", font=(FONT, 10, "bold"))
            self.mi_exp.pack(side="right")
            corps = tk.Frame(m, bg=T["card"], padx=10, pady=6)
            corps.pack(fill="x", padx=10)
            self.mi_acc = tk.Label(corps, text="", bg=T["card"], fg=T["text"], font=(FONT, 11, "bold"))
            self.mi_acc.pack(side="left")
            self.mi_gain = tk.Label(corps, text="", bg=T["card"], fg=T["green"], font=(FONT, 11, "bold"))
            self.mi_gain.pack(side="left", padx=14)
            self.mi_temps = tk.Label(corps, text="", bg=T["card"], fg=T["muted"], font=(FONT, 9))
            self.mi_temps.pack(side="right")
            bas = tk.Frame(m, bg=T["bg"], padx=10, pady=8)
            bas.pack(fill="x")
            self.mi_start = tk.Button(bas, text="▶ Démarrer", command=self.demarrer, relief="flat", bd=0,
                                      cursor="hand2", font=(FONT, 9, "bold"), padx=10, pady=4)
            self.mi_start.pack(side="left", fill="x", expand=True)
            self.mi_stop = tk.Button(bas, text="■ Arrêter", command=self.arreter, relief="flat", bd=0,
                                     cursor="hand2", font=(FONT, 9, "bold"), padx=10, pady=4)
            self.mi_stop.pack(side="left", fill="x", expand=True, padx=(6, 0))
            m.geometry("+20+20")
            self.mini = m
        self.root.withdraw()
        self.mini.deiconify()
        self.maj_mini()
        self.memoriser_mode(True)

    def vers_complet(self):
        if self.mini is not None:
            self.mini.withdraw()
        self.root.deiconify()
        self.memoriser_mode(False)

    def basculer_jeu(self):
        if self.mini is not None and self.mini.state() != "withdrawn":
            self.vers_complet()
        else:
            self.vers_mini()

    def memoriser_mode(self, jeu):
        try:
            chemin = os.path.join(os.environ["OPENDOOR_CONFIG_DIR"], "profil.json")
            with open(chemin, encoding="utf-8") as f:
                d = json.load(f)
            d["mode_jeu"] = bool(jeu)
            with open(chemin, "w", encoding="utf-8") as f:
                json.dump(d, f)
        except Exception:
            pass

    def maj_mini(self):
        if getattr(self, "mini", None) is None:
            return
        on = self.en_cours()
        self.mi_statut.config(text="● En cours" if on else "● Arrêté", bg=T["ok_bg"] if on else T["err_bg"],
                              fg=T["green"] if on else T["red"])
        self.mi_start.config(state="disabled" if on else "normal", bg=T["card2"] if on else T["start"],
                             fg=T["muted"] if on else T["start_fg"])
        self.mi_stop.config(state="normal" if on else "disabled", bg=T["red"] if on else T["card2"],
                            fg="white" if on else T["muted"])
        s = self.session_s
        self.mi_acc.config(text=f"✔ {self.accepts}")
        self.mi_exp.config(text=f"⤢ {self.rac('jeu')}")
        self.mi_gain.config(text=(f"${self.total:,}".replace(",", " ") if "texte" in self.zones else ""))
        self.mi_temps.config(text=f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}")

    # ---------- Interface ----------
    def carte(self, parent, titre, col):
        f = tk.Frame(parent, bg=T["card"], padx=12, pady=8)
        f.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0))
        parent.columnconfigure(col, weight=1, uniform="cartes")
        tk.Label(f, text=titre, bg=T["card"], fg=T["muted"], font=(FONT, 8, "bold")).pack(anchor="w")
        v = tk.Label(f, text="—", bg=T["card"], fg=T["text"], font=(FONT, 14, "bold"))
        v.pack(anchor="w")
        return v

    def construire(self):
        main = tk.Frame(self.cont, bg=T["bg"], padx=14, pady=12)
        main.pack(fill="both", expand=True)

        # --- en-tête : titre + pastille de statut
        head = tk.Frame(main, bg=T["bg"])
        head.pack(fill="x")
        titre = tk.Frame(head, bg=T["bg"])
        titre.pack(side="left")
        tk.Label(titre, text="OpenDoor", bg=T["bg"], fg=T["text"],
                 font=(FONT, 17, "bold")).pack(anchor="w")
        sous = "Roblox · gestion des offres"
        try:
            if os.environ.get("OPENDOOR_CONFIG_DIR"):
                with open(os.path.join(os.environ["OPENDOOR_CONFIG_DIR"], "profil.json"),
                          encoding="utf-8") as _f:
                    _n = (json.load(_f).get("nom") or "").strip()
                if _n:
                    sous = f"Bonjour {_n} · gestion des offres"
        except Exception:
            pass
        tk.Label(titre, text=sous, bg=T["bg"], fg=T["muted"],
                 font=(FONT, 9)).pack(anchor="w")
        self.l_statut = tk.Label(head, text="", font=(FONT, 10, "bold"), padx=12, pady=5)
        self.l_statut.pack(side="right")
        self.b_jeu = tk.Button(head, text="", command=self.vers_mini, bg=T["card2"], fg=T["text"], relief="flat",
                               bd=0, padx=10, pady=5, cursor="hand2", font=(FONT, 9, "bold"))
        self.b_jeu.pack(side="right", padx=(0, 8))

        # --- cartes de statistiques
        cartes = tk.Frame(main, bg=T["bg"])
        cartes.pack(fill="x", pady=(12, 0))
        self.c_acc = self.carte(cartes, "ACCEPTÉES", 0)
        self.c_gain = self.carte(cartes, "GAGNÉ", 1)
        self.c_sess = self.carte(cartes, "SESSION", 2)
        self.c_der = self.carte(cartes, "DERNIÈRE OFFRE", 3)

        # --- graphique d'activité
        gf = tk.Frame(main, bg=T["card"], padx=12, pady=6)
        gf.pack(fill="x", pady=(8, 0))
        self.l_graph = tk.Label(gf, text="ACTIVITÉ · 60 DERNIÈRES MINUTES", bg=T["card"],
                                fg=T["muted"], font=(FONT, 8, "bold"), anchor="w")
        self.l_graph.pack(fill="x")
        self.cv = tk.Canvas(gf, height=46, bg=T["card"], highlightthickness=0)
        self.cv.pack(fill="x")

        # --- boutons principaux
        bf = tk.Frame(main, bg=T["bg"])
        bf.pack(fill="x", pady=(10, 0))
        self.b_start = btn(bf, "", self.demarrer, T["start"], T["start_fg"], None, True)
        self.b_stop = btn(bf, "", self.arreter, T["red"], "white", None, True)
        b_test = btn(bf, "Tester", self.tester)
        self.b_start.grid(row=0, column=0, sticky="ew")
        self.b_stop.grid(row=0, column=1, sticky="ew", padx=6)
        b_test.grid(row=0, column=2, sticky="ew")
        bf.columnconfigure(0, weight=2, uniform="b")
        bf.columnconfigure(1, weight=2, uniform="b")
        bf.columnconfigure(2, weight=1, uniform="b")

        # --- onglets
        barre = tk.Frame(main, bg=T["bg"])
        barre.pack(fill="x", pady=(12, 0))
        zone = tk.Frame(main, bg=T["card"], padx=14, pady=12, height=320)
        zone.pack(fill="x")
        zone.pack_propagate(False)
        self.onglets, self.pages = {}, {}
        for nom in ("Détection", "Notifications", "Reconnexion", "Réglages"):
            b = tk.Label(barre, text=nom, bg=T["bg"], fg=T["muted"], font=(FONT, 10, "bold"),
                         padx=14, pady=6, cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, n=nom: self.afficher(n))
            self.onglets[nom] = b
            self.pages[nom] = tk.Frame(zone, bg=T["card"])
        self.page_detection(self.pages["Détection"])
        self.page_notifications(self.pages["Notifications"])
        self.page_reconnexion(self.pages["Reconnexion"])
        self.page_reglages(self.pages["Réglages"])
        self.afficher(self.onglet_actif)

        # --- journal
        logf = tk.Frame(main, bg=T["card"], padx=10, pady=8)
        logf.pack(fill="x", pady=(10, 0))
        tk.Label(logf, text="JOURNAL", bg=T["card"], fg=T["muted"],
                 font=(FONT, 8, "bold")).pack(anchor="w")
        self.txt = tk.Text(logf, height=4, width=74, state="disabled", wrap="word",
                           font=("Consolas", 9), bg=T["card"], fg=T["text"], relief="flat", bd=0,
                           highlightthickness=0, cursor="arrow")
        self.txt.pack(fill="x")
        self.txt.tag_config("t", foreground=T["muted"])
        self.txt.tag_config("ok", foreground=T["green"])
        self.txt.tag_config("warn", foreground=T["orange"])
        self.txt.tag_config("err", foreground=T["red"])

    def afficher(self, nom):
        self.onglet_actif = nom
        for page in self.pages.values():
            page.pack_forget()
        self.pages[nom].pack(fill="both", expand=True)
        for n, b in self.onglets.items():
            actif = n == nom
            b.config(bg=T["card"] if actif else T["bg"], fg=T["accent"] if actif else T["muted"])

    def page_detection(self, p):
        self.b_zone_bouton = btn(p, "", lambda: self.choisir("bouton"))
        self.b_zone_bouton.grid(row=0, column=0, sticky="w")
        self.l_bouton = lbl(p, "")
        self.l_bouton.grid(row=0, column=1, sticky="w", padx=12)
        self.b_zone_texte = btn(p, "", lambda: self.choisir("texte"))
        self.b_zone_texte.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.l_texte = lbl(p, "")
        self.l_texte.grid(row=1, column=1, sticky="w", padx=12, pady=(6, 0))
        lbl(p, "Zone « Somme » facultative : elle sert uniquement à calculer le total gagné.",
            muted=True, size=8).grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))

        outils = tk.Frame(p, bg=T["card"])
        outils.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        btn(outils, "Repérer la zone", self.reperer_zone).grid(row=0, column=0)
        btn(outils, "Calibrer la couleur", self.calibrer).grid(row=0, column=1, padx=6)
        btn(outils, "Réinitialiser", self.reinit_calibrage).grid(row=0, column=2)
        self.l_cal = lbl(p, "", muted=True, size=8)
        self.l_cal.grid(row=4, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self.l_live = lbl(p, "")
        self.l_live.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))

        reg = tk.Frame(p, bg=T["card"])
        reg.grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))
        lbl(reg, "Seuil de vert (%)").grid(row=0, column=0, sticky="w")
        ent(reg, self.v_seuil, 6).grid(row=0, column=1, padx=(8, 18))
        lbl(reg, "Confirmations").grid(row=0, column=2, sticky="w")
        ent(reg, self.v_stab, 4).grid(row=0, column=3, padx=(8, 18))
        lbl(reg, "Touche « Accepter »").grid(row=0, column=4, sticky="w")
        ent(reg, self.v_accept, 5).grid(row=0, column=5, padx=(8, 0))
        chk(p, "Réessayer si le bouton reste affiché après l'appui", self.v_retry
            ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def page_notifications(self, p):
        lbl(p, "Webhook Discord").grid(row=0, column=0, columnspan=2, sticky="w")
        ent(p, self.v_webhook, 58, show="•").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))
        lbl(p, "Discord : Paramètres du salon → Intégrations → Webhooks → Nouveau webhook → Copier l'URL",
            muted=True, size=8).grid(row=2, column=0, columnspan=2, sticky="w")
        chk(p, "Envoyer le bilan (offres + total gagné) quand je clique sur Arrêter", self.v_bilan
            ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        chk(p, "Notifier chaque offre acceptée", self.v_n_accept
            ).grid(row=4, column=0, columnspan=2, sticky="w")
        chk(p, "Notifier les problèmes (déconnexion, Roblox fermé, inactivité, erreur)", self.v_n_erreur
            ).grid(row=5, column=0, columnspan=2, sticky="w")
        chk(p, "Bip sonore à chaque acceptation (Windows)", self.v_son
            ).grid(row=6, column=0, columnspan=2, sticky="w")
        lbl(p, "Alerte si aucune offre depuis (min, 0 = désactivé)").grid(row=7, column=0, sticky="w", pady=(10, 0))
        ent(p, self.v_inactif, 6).grid(row=7, column=1, sticky="w", padx=12, pady=(10, 0))
        btn(p, "Envoyer une notification de test", self.tester_notif
            ).grid(row=8, column=0, sticky="w", pady=(12, 0))

    def page_reconnexion(self, p):
        chk(p, "Reconnexion", self.v_reco).grid(row=0, column=0, columnspan=2, sticky="w")
        self.b_zone_deco = btn(p, "", lambda: self.choisir("deco"))
        self.b_zone_deco.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.l_deco = lbl(p, "")
        self.l_deco.grid(row=1, column=1, sticky="w", padx=12, pady=(8, 0))
        tk.Label(p, bg=T["card"], fg=T["muted"], font=(FONT, 8), justify="left", anchor="w",
                 text="Entoure la zone où s'affiche le message de déconnexion, bouton « Reconnecter » inclus.\n"
                      "Le script lit cette zone et clique sur « Reconnecter » quand il le voit."
                 ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))
        lbl(p, "Lien du jeu (pour relancer si Roblox est fermé)").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ent(p, self.v_lien, 58).grid(row=4, column=0, columnspan=2, sticky="w", pady=(2, 0))
        lbl(p, "Exemple : https://www.roblox.com/games/123456789/Nom-du-jeu",
            muted=True, size=8).grid(row=5, column=0, columnspan=2, sticky="w")

    def page_reglages(self, p):
        gauche = tk.Frame(p, bg=T["card"])
        gauche.grid(row=0, column=0, sticky="nw")
        droite = tk.Frame(p, bg=T["card"])
        droite.grid(row=0, column=1, sticky="nw", padx=(28, 0))

        # --- colonne de gauche : thème, vitesse, anti-AFK
        lbl(gauche, "Thème", bold=True).grid(row=0, column=0, sticky="w")
        tf = tk.Frame(gauche, bg=T["card"])
        tf.grid(row=1, column=0, columnspan=2, sticky="w")
        for i, nom in enumerate(THEMES):
            actif = nom == self.v_theme.get()
            btn(tf, nom, lambda n=nom: self.changer_theme(n),
                T["accent"] if actif else T["card2"],
                T["start_fg"] if actif else T["text"], pad=10, bold=actif
                ).grid(row=0, column=i, padx=(0 if i == 0 else 6, 0))

        lbl(gauche, "Vitesse", bold=True).grid(row=2, column=0, sticky="w", pady=(10, 0))
        lignes = (("Délai entre deux analyses (s)", self.v_scan),
                  ("Pause après une offre (s)", self.v_cooldown),
                  ("Durée d'appui de la touche (s)", self.v_duree))
        for i, (nom, var) in enumerate(lignes):
            lbl(gauche, nom).grid(row=3 + i, column=0, sticky="w")
            ent(gauche, var, 6).grid(row=3 + i, column=1, sticky="w", padx=(10, 0), pady=1)

        lbl(gauche, "Maintien d'activité", bold=True).grid(row=6, column=0, sticky="w", pady=(10, 0))
        chk(gauche, "Activé (anti-AFK)", self.v_afk).grid(row=7, column=0, columnspan=2, sticky="w")
        af = tk.Frame(gauche, bg=T["card"])
        af.grid(row=8, column=0, columnspan=2, sticky="w")
        lbl(af, "Touche · min · max (s)", muted=True, size=8).grid(row=0, column=0, columnspan=3, sticky="w")
        ent(af, self.v_afk_key, 8).grid(row=1, column=0)
        ent(af, self.v_afk_min, 5).grid(row=1, column=1, padx=(6, 0))
        ent(af, self.v_afk_max, 5).grid(row=1, column=2, padx=(4, 0))

        # --- colonne de droite : raccourcis et options
        lbl(droite, "Raccourcis clavier", bold=True).grid(row=0, column=0, columnspan=2, sticky="w")
        noms = (("toggle", "Démarrer / Arrêter"), ("bouton", "Zone Accepter"),
                ("deco", "Zone déconnexion"), ("texte", "Zone Somme"), ("jeu", "Mode jeu (petite fenêtre)"))
        for i, (cle, nom) in enumerate(noms):
            lbl(droite, nom).grid(row=1 + i, column=0, sticky="w")
            ent(droite, self.v_rac[cle], 7).grid(row=1 + i, column=1, sticky="w", padx=(10, 0), pady=1)

        lbl(droite, "Options", bold=True).grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))
        chk(droite, "Touches envoyées seulement si\nRoblox est au premier plan", self.v_focus
            ).grid(row=7, column=0, columnspan=2, sticky="w")
        chk(droite, "Garder cette fenêtre au-dessus", self.v_top
            ).grid(row=8, column=0, columnspan=2, sticky="w")

    def changer_theme(self, nom):
        if nom == self.v_theme.get():
            return
        self.v_theme.set(nom)
        set_theme(nom)
        self.sauver()
        self.reconstruire()

    def reconstruire(self):
        """Recrée toute l'interface avec la palette active (les réglages sont conservés)."""
        self._cache = {}
        if getattr(self, "mini", None) is not None:
            try:
                self.mini.destroy()
            except Exception:
                pass
            self.mini = None
            self.root.deiconify()
        for w in self.cont.winfo_children():
            w.destroy()
        self.cont.configure(bg=T["bg"])
        self.construire()
        self.maj_etats()
        self.maj_statut(self.en_cours())
        self.maj_stats()
        self.maj_libelles()
        for heure, msg, tag in self.journal:
            self._ecrire(heure, msg, tag)

    def rac(self, cle):
        return (self.v_rac[cle].get().strip() or DEF_RACCOURCIS[cle]).upper()

    def maj_libelles(self):
        """Affiche les raccourcis actuels sur les boutons."""
        try:
            self.b_jeu.config(text=f"🎮 Mode jeu  ({self.rac('jeu')})")
            self.b_start.config(text=f"▶  Démarrer  ({self.rac('toggle')})")
            self.b_stop.config(text=f"■  Arrêter  ({self.rac('toggle')})")
            self.b_zone_bouton.config(text=f"Choisir la zone « Accepter »   {self.rac('bouton')}")
            self.b_zone_texte.config(text=f"Choisir la zone « Somme »   {self.rac('texte')}")
            self.b_zone_deco.config(text=f"Choisir la zone de déconnexion   {self.rac('deco')}")
        except (AttributeError, tk.TclError):
            pass

    # ---------- Config ----------
    def charger_config(self):
        if os.path.exists(CONFIG):
            try:
                with open(CONFIG, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def sauver(self):
        cfg = {
            "zones": self.zones,
            "theme": self.v_theme.get(),
            "seuil_vert": self.v_seuil.get(),
            "touche_accepter": self.v_accept.get(),
            "afk": self.v_afk.get(),
            "focus_roblox": self.v_focus.get(),
            "toujours_devant": self.v_top.get(),
            "webhook": self.v_webhook.get(),
            "notif_acceptation": self.v_n_accept.get(),
            "notif_problemes": self.v_n_erreur.get(),
            "son": self.v_son.get(),
            "alerte_inactivite_min": self.v_inactif.get(),
            "reconnexion": self.v_reco.get(),
            "lien_jeu": self.v_lien.get(),
            "bilan_arret": self.v_bilan.get(),
            "pause_apres_accept": self.v_cooldown.get(),
            "duree_appui": self.v_duree.get(),
            "delai_detection": self.v_scan.get(),
            "afk_touche": self.v_afk_key.get(),
            "afk_min": self.v_afk_min.get(),
            "afk_max": self.v_afk_max.get(),
            "stabilite": self.v_stab.get(),
            "reessayer": self.v_retry.get(),
            "couleur_cal": self.cal,
            "raccourcis": {k: v.get() for k, v in self.v_rac.items()},
        }
        try:
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False)
        except Exception:
            pass

    def maj_reglages(self):
        try:
            seuil = float(self.v_seuil.get().replace(",", ".")) / 100
        except ValueError:
            seuil = 0.02
        try:
            inactif = int(re.sub(r"\D", "", self.v_inactif.get()) or 0)
        except ValueError:
            inactif = 0
        afk_min = nombre(self.v_afk_min.get(), DEF_AFK_MIN, 5, 600)
        afk_max = max(afk_min, nombre(self.v_afk_max.get(), DEF_AFK_MAX, 5, 1200))
        # raccourcis : « nom de touche -> action » (lu par le thread du clavier)
        rac = {}
        for cle, defaut in DEF_RACCOURCIS.items():
            rac[(self.v_rac[cle].get().strip().lower() or defaut)] = cle
        self.reglages = {
            "seuil": seuil,
            "accept_key": self.v_accept.get().strip().lower() or "e",
            "afk": self.v_afk.get(),
            "focus": self.v_focus.get(),
            "webhook": self.v_webhook.get().strip(),
            "n_accept": self.v_n_accept.get(),
            "n_erreur": self.v_n_erreur.get(),
            "son": self.v_son.get(),
            "inactif": inactif,
            "reco": self.v_reco.get(),
            "lien": self.v_lien.get().strip(),
            "cooldown": nombre(self.v_cooldown.get(), DEF_COOLDOWN, 0.5, 30),
            "duree": nombre(self.v_duree.get(), DEF_DUREE, 0.03, 1),
            "scan": nombre(self.v_scan.get(), DEF_SCAN, 0.03, 1),
            "afk_key": self.v_afk_key.get().strip().lower() or DEF_AFK_KEY,
            "afk_min": afk_min,
            "afk_max": afk_max,
            "rac": rac,
            "stab": int(nombre(self.v_stab.get(), DEF_STAB, 1, 10)),
            "retry": self.v_retry.get(),
            "cal": self.cal,
        }

    # ---------- Affichage (met à jour un widget seulement si son contenu change) ----------
    def _set(self, lab, texte, fg=None):
        etat = (texte, fg)
        if self._cache.get(id(lab)) == etat:
            return
        self._cache[id(lab)] = etat
        lab.config(text=texte)
        if fg:
            lab.config(fg=fg)

    # ---------- Zones ----------
    def choisir(self, nom):
        if self.en_cours():
            self.log(f"Arrête d'abord le script ({self.rac('toggle')}) pour changer les zones.", "warn")
            return
        self.root.withdraw()
        self.root.update()
        time.sleep(0.2)
        box = choisir_zone(self.root, MESSAGES[nom])
        self.root.deiconify()
        if box:
            self.zones[nom] = box
            self.sauver()
            self.maj_etats()
            self.log(f"Zone « {nom} » enregistrée.", "ok")
        else:
            self.log("Sélection annulée.")

    def maj_etats(self):
        self._set(self.l_cal, "Couleur calibrée sur ton écran" if self.cal
                  else "Couleur standard (clique sur « Calibrer la couleur » avec une offre affichée)")
        for nom, lab in (("bouton", self.l_bouton), ("texte", self.l_texte), ("deco", self.l_deco)):
            z = self.zones.get(nom)
            if z:
                self._set(lab, f"✔ {z['width']}×{z['height']} px", T["green"])
            elif nom == "bouton":
                self._set(lab, "✘ non définie", T["red"])
            else:
                self._set(lab, "non définie", T["muted"])

    def zones_ok(self):
        if "bouton" in self.zones:
            return True
        messagebox.showwarning("OpenDoor", "Définis d'abord la zone « Accepter ».")
        return False

    # ---------- Journal et statistiques ----------
    def _ecrire(self, heure, msg, tag):
        t = self.txt
        t.config(state="normal")
        t.insert("end", heure + " ", "t")
        t.insert("end", msg + "\n", tag)
        if int(t.index("end-1c").split(".")[0]) > LOG_MAX_LIGNES:
            t.delete("1.0", "31.0")
        t.see("end")
        t.config(state="disabled")

    def log(self, msg, tag=""):
        heure = time.strftime("%H:%M:%S")
        self.journal.append((heure, msg, tag))
        if len(self.journal) > LOG_MAX_LIGNES:
            del self.journal[:30]
        self._ecrire(heure, msg, tag)

    def maj_stats(self):
        if self.en_cours() and self.debut:
            self.session_s = int(time.time() - self.debut)
        s = self.session_s
        duree = f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
        if self.derniere:
            m = int((time.time() - self.derniere) // 60)
            derniere = "à l'instant" if m < 1 else f"il y a {m} min"
        else:
            derniere = "—"
        gain = f"${self.total:,}".replace(",", " ") if "texte" in self.zones else "—"
        self._set(self.c_acc, str(self.accepts))
        self._set(self.c_gain, gain, T["green"] if self.total else T["text"])
        self._set(self.c_sess, duree)
        self._set(self.c_der, derniere)
        self.maj_mini()
        if self.en_cours() and self.live_ratio is not None:
            seuil = self.reglages["seuil"]
            vu = self.live_ratio >= seuil
            self._set(self.l_live, f"Détection en direct : vert {self.live_ratio:.1%} (seuil {seuil:.1%})"
                      + ("  ✔ bouton vu" if vu else ""), T["green"] if vu else T["muted"])
        else:
            self._set(self.l_live, "Détection en direct : démarre pour voir", T["muted"])
        self.maj_graphique()

    def maj_graphique(self):
        """Barres : activité des 60 dernières minutes (en $ si la zone Somme est définie)."""
        en_dollars = "texte" in self.zones
        now = time.time()
        seaux = [0] * GRAPH_SEAUX
        for t, montant in list(self.historique):
            i = GRAPH_SEAUX - 1 - int((now - t) // GRAPH_PAS)
            if 0 <= i < GRAPH_SEAUX:
                seaux[i] += montant if en_dollars else 1
        c = self.cv
        w = max(c.winfo_width(), 100)
        cle = (tuple(seaux), w, en_dollars, self.v_theme.get())
        if self._cache.get("graph") == cle:
            return
        self._cache["graph"] = cle
        self.l_graph.config(text="ACTIVITÉ · 60 DERNIÈRES MINUTES · " + ("GAINS ($)" if en_dollars else "OFFRES"))
        c.delete("all")
        h = 46
        maxi = max(seaux) or 1
        larg = w / GRAPH_SEAUX
        for i, v in enumerate(seaux):
            x0 = i * larg + 3
            x1 = (i + 1) * larg - 3
            haut = 3 + (h - 6) * v / maxi if v else 3
            c.create_rectangle(x0, h - haut, x1, h, outline="",
                               fill=T["accent"] if v else T["card2"])

    # ---------- Démarrage / arrêt ----------
    def en_cours(self):
        return self.thread is not None and self.thread.is_alive() and not self.stop_evt.is_set()

    def demarrer(self):
        if self.en_cours() or not self.zones_ok():
            return
        self.maj_reglages()
        self.sauver()
        self.accepts = 0
        self.total = 0
        self.nb_illisibles = 0
        self.derniere = None
        self.historique = []
        self.live_ratio = None
        self.debut = time.time()
        self.session_s = 0
        self.reco_etat = {"absent_depuis": None, "derniere": 0.0, "relances": 0}
        self.stop_evt.clear()
        self.thread = threading.Thread(target=self.boucle, daemon=True)
        self.thread.start()
        self.maj_statut(True)
        self.maj_stats()
        self.log("Démarré. Clique sur la fenêtre du jeu.", "ok")
        r = self.reglages
        if r["reco"] and "deco" not in self.zones and not r["lien"]:
            self.log("Reconnexion activée mais ni zone de déconnexion ni lien du jeu définis.", "warn")

    def arreter(self):
        if self.thread is None:
            return
        etait_en_cours = not self.stop_evt.is_set()
        self.stop_evt.set()
        self.maj_statut(False)
        self.maj_stats()
        self.log("Arrêté.")
        if etait_en_cours:
            self.envoyer_bilan()

    def maj_statut(self, on):
        self.maj_mini()
        if on:
            self.l_statut.config(text="●  En cours", bg=T["ok_bg"], fg=T["green"])
            self.b_start.config(state="disabled", bg=T["card2"], fg=T["muted"])
            self.b_stop.config(state="normal", bg=T["red"], fg="white")
        else:
            self.l_statut.config(text="●  Arrêté", bg=T["err_bg"], fg=T["red"])
            self.b_start.config(state="normal", bg=T["start"], fg=T["start_fg"])
            self.b_stop.config(state="disabled", bg=T["card2"], fg=T["muted"])

    def on_key(self, key):
        nom = nom_touche(key)
        action = self.reglages.get("rac", {}).get(nom) if nom else None
        if action == "toggle":
            self.q.put(("toggle", None))
        elif action == "jeu":
            self.q.put(("jeu", None))
        elif action:
            self.q.put(("zone", action))

    def poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.log(*val)
                elif kind == "toggle":
                    self.arreter() if self.en_cours() else self.demarrer()
                elif kind == "jeu":
                    self.basculer_jeu()
                elif kind == "arret":
                    self.arreter()
                elif kind == "zone":
                    self.choisir(val)
        except queue.Empty:
            pass
        self._tick += 1
        if self._tick % (1000 // POLL_MS) == 0:   # statistiques : 1 fois par seconde
            self.maj_stats()
        self.root.after(POLL_MS, self.poll)

    # ---------- Repérage de la zone et calibrage de la couleur ----------
    def reperer_zone(self):
        if self.en_cours():
            self.log(f"Arrête d'abord le script ({self.rac('toggle')}).", "warn")
            return
        self.log("Recherche dans 3 secondes : affiche une offre dans le jeu (bouton « Accepter » visible).")
        self.root.after(3000, self._reperer_zone_go)

    def _reperer_zone_go(self):
        try:
            self.root.withdraw()
            self.root.update()
            time.sleep(0.5)
            with mss.mss() as sct:
                mon = sct.monitors[1]
                img = grab(sct, mon)
        except Exception as e:
            self.log(f"Capture impossible : {e}", "err")
            return
        finally:
            self.root.deiconify()
        zone = trouver_zone(img, self.cal)
        if not zone:
            self.log("Aucune zone verte trouvée : affiche une offre et réessaie, ou trace la zone à la main.", "warn")
            return
        zone["left"] += mon["left"]
        zone["top"] += mon["top"]
        self.zones["bouton"] = zone
        self.sauver()
        self.maj_etats()
        self.log(f"Zone « Accepter » repérée ({zone['width']}×{zone['height']} px). Vérifie avec « Tester ».", "ok")

    def calibrer(self):
        if "bouton" not in self.zones:
            self.log("Définis d'abord la zone « Accepter » (ou clique sur « Repérer la zone »).", "warn")
            return
        if self.en_cours():
            self.log(f"Arrête d'abord le script ({self.rac('toggle')}).", "warn")
            return
        self.log("Calibrage dans 3 secondes : garde une offre affichée dans le jeu.")
        self.root.after(3000, self._calibrer_go)

    def _calibrer_go(self):
        try:
            self.root.withdraw()
            self.root.update()
            time.sleep(0.5)
            with mss.mss() as sct:
                img = grab(sct, self.zones["bouton"])
        except Exception as e:
            self.log(f"Capture impossible : {e}", "err")
            return
        finally:
            self.root.deiconify()
        cal = calibrer_couleur(img)
        if cal is None:
            self.log("Aucun vert net dans la zone : affiche une offre pendant le calibrage.", "warn")
            return
        self.cal = cal
        self.maj_reglages()
        self.sauver()
        self.maj_etats()
        self.log(f"Couleur calibrée (R{cal[2]} V{cal[1]} B{cal[0]}). Vérifie avec « Tester ».", "ok")

    def reinit_calibrage(self):
        self.cal = None
        self.maj_reglages()
        self.sauver()
        self.maj_etats()
        self.log("Calibrage effacé : couleur standard.")

    # ---------- Tests ----------
    def tester(self):
        if not self.zones_ok():
            return
        self.maj_reglages()
        try:
            with mss.mss() as sct:
                ratio = ratio_vert(grab(sct, self.zones["bouton"]), self.reglages["cal"])
                seuil = self.reglages["seuil"]
                self.log(f"Test « Accepter » : vert {ratio:.1%} (seuil {seuil:.1%}) → "
                         f"{'détecté' if ratio >= seuil else 'non détecté'}",
                         "ok" if ratio >= seuil else "")
                if "texte" in self.zones:
                    montant, brut = lire_montant(grab(sct, self.zones["texte"]))
                    self.log(f"Test somme : {brut[:60]!r} → {montant}")
                if "deco" in self.zones:
                    mots = ocr_mots(grab(sct, self.zones["deco"]))
                    texte = " ".join(m[0] for m in mots)
                    self.log(f"Test déconnexion : texte lu = {texte[:90]!r}")
        except Exception as e:
            self.log(f"Erreur pendant le test : {e}", "err")

    def tester_notif(self):
        url = self.reglages["webhook"]
        if not url:
            self.log("Colle d'abord l'URL du webhook Discord.", "warn")
            return

        def envoi():
            try:
                envoyer_discord(url, "✅ OpenDoor — notification de test")
                self.say("Notification de test envoyée.", "ok")
            except Exception as e:
                self.say(f"Échec de la notification : {e}", "err")

        threading.Thread(target=envoi, daemon=True).start()

    # ---------- Outils pour le thread de détection ----------
    def say(self, msg, tag=""):
        self.q.put(("log", (msg, tag)))

    def notifier(self, texte, r):
        url = r["webhook"]
        if not url:
            return

        def envoi():
            try:
                envoyer_discord(url, "🟢 OpenDoor — " + texte)
            except Exception as e:
                self.say(f"Notification impossible : {e}", "err")

        threading.Thread(target=envoi, daemon=True).start()

    def alerter(self, msg, r, tag="warn"):
        self.say(msg, tag)
        if r["n_erreur"]:
            self.notifier(msg, r)

    def appuyer(self, touche, r):
        if r["focus"] and os.name == "nt":
            titre = titre_fenetre_active()
            if "roblox" not in titre.lower():
                self.say(f"⚠ Fenêtre active : « {titre or '?'} » (pas Roblox), touche non envoyée.", "warn")
                return False
        pydirectinput.keyDown(touche)
        time.sleep(r["duree"])
        pydirectinput.keyUp(touche)
        return True

    def lire_somme(self, sct, img):
        """Lit la somme proposée (2 essais). Retourne un entier ou None."""
        for essai in range(2):
            try:
                montant, _ = lire_montant(img)
            except Exception as e:
                self.say(f"Lecture de la somme impossible : {e}", "err")
                return None
            if montant is not None:
                return montant
            if essai == 0:
                self.stop_evt.wait(0.2)
                img = grab(sct, self.zones["texte"])
        return None

    def texte_bilan(self):
        s = int(time.time() - self.debut) if self.debut else self.session_s
        duree = f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"

        def fmt(v):
            return f"${int(v):,}".replace(",", " ")

        lignes = [f"📊 Bilan de session : {self.accepts} offre(s) acceptée(s) en {duree}"]
        if "texte" in self.zones:
            lues = self.accepts - self.nb_illisibles
            lignes.append(f"💰 Total gagné : {fmt(self.total)}")
            if lues > 0:
                lignes.append(f"Moyenne par offre : {fmt(self.total / lues)}")
            if s >= 300 and self.total:
                lignes.append(f"Rythme : environ {fmt(self.total * 3600 / s)} par heure")
            if self.nb_illisibles:
                lignes.append(f"⚠ Montant illisible pour {self.nb_illisibles} offre(s) : total sous-estimé.")
        else:
            lignes.append("(zone « Somme » non définie : total non calculé)")
        return "\n".join(lignes)

    def envoyer_bilan(self, bloquant=False):
        texte = self.texte_bilan()
        self.log(texte.replace("\n", "  |  "), "ok")
        url = self.reglages["webhook"]
        if not url or not self.v_bilan.get():
            return

        def envoi():
            try:
                envoyer_discord(url, "🟢 OpenDoor — " + texte)
            except Exception as e:
                self.say(f"Bilan non envoyé : {e}", "err")

        t = threading.Thread(target=envoi, daemon=True)
        t.start()
        if bloquant:
            t.join(timeout=6)

    def verifier_connexion(self, sct, r):
        e = self.reco_etat
        now = time.time()

        # 1) La fenêtre Roblox existe-t-elle encore ?
        if not roblox_ouvert():
            if e["absent_depuis"] is None:
                e["absent_depuis"] = now
            elif now - e["absent_depuis"] > RECO_ABSENT_APRES and now - e["derniere"] > RECO_COOLDOWN:
                e["derniere"] = now
                if r["lien"] and e["relances"] < 3 and lancer_jeu(r["lien"]):
                    e["relances"] += 1
                    self.alerter(f"♻ Roblox est fermé : relance du jeu (tentative {e['relances']}/3).", r)
                else:
                    self.alerter("⚠ Roblox est fermé et je ne peux pas le relancer.", r, "err")
            return
        e["absent_depuis"] = None

        # 2) Un message de déconnexion est-il affiché ?
        box = self.zones.get("deco")
        if not box or now - e["derniere"] < RECO_COOLDOWN:
            return
        mots = ocr_mots(grab(sct, box))
        texte = " ".join(m[0] for m in mots)
        if not any(k in texte for k in MOTS_DECO):
            return
        e["derniere"] = now
        bouton = next(((x, y) for t, x, y in mots if "reconnect" in t), None)
        if bouton:
            px, py = box["left"] + bouton[0], box["top"] + bouton[1]
            pydirectinput.moveTo(int(px), int(py))
            time.sleep(0.3)
            pydirectinput.click()
            self.alerter("♻ Déconnexion détectée : clic sur « Reconnecter ».", r)
        else:
            self.alerter("⚠ Déconnexion détectée mais bouton « Reconnecter » introuvable.", r, "err")

    # ---------- Boucle de détection (thread) ----------
    def boucle(self):
        try:
            t0 = time.time()
            dernier_evt = t0
            prochain_afk = random.uniform(self.reglages["afk_min"], self.reglages["afk_max"])
            derniere_offre = t0
            alerte_inactif = False
            prochain_check = t0 + RECO_CHECK_EVERY
            confirmations = 0

            with mss.mss() as sct:
                while not self.stop_evt.is_set():
                    r = self.reglages
                    now = time.time()

                    # --- « Accepter » visible : on appuie sur la touche
                    ratio = ratio_vert(grab(sct, self.zones["bouton"]), r["cal"])
                    self.live_ratio = ratio
                    confirmations = confirmations + 1 if ratio >= r["seuil"] else 0
                    if confirmations >= r["stab"]:
                        confirmations = 0
                        self.say("Bouton « Accepter » détecté.")
                        # capture de la somme AVANT d'appuyer (le texte disparaît ensuite)
                        img_somme = grab(sct, self.zones["texte"]) if "texte" in self.zones else None
                        ok_appui = self.appuyer(r["accept_key"], r)
                        if ok_appui:
                            self.accepts += 1
                            self.derniere = time.time()
                            self.reco_etat["relances"] = 0
                            montant = self.lire_somme(sct, img_somme) if img_somme is not None else None
                            if montant is not None:
                                self.total += montant
                                msg = f"✔ Offre acceptée : ${montant} (total : ${self.total})"
                            else:
                                msg = f"✔ Offre acceptée (n°{self.accepts})"
                                if img_somme is not None:
                                    self.nb_illisibles += 1
                                    msg += " — montant illisible"
                            self.historique.append((time.time(), montant or 0))
                            self.say(msg, "ok")
                            if r["son"]:
                                bip()
                            if r["n_accept"]:
                                self.notifier(msg, r)
                        if ok_appui and r["retry"]:       # le bouton est toujours là : l'appui a pu être manqué
                            for _ in range(2):
                                self.stop_evt.wait(0.4)
                                if ratio_vert(grab(sct, self.zones["bouton"]), r["cal"]) < r["seuil"]:
                                    break
                                self.say("↻ Le bouton est encore affiché : nouvel appui.", "warn")
                                self.appuyer(r["accept_key"], r)
                        derniere_offre = time.time()
                        alerte_inactif = False
                        dernier_evt = time.time()
                        prochain_afk = random.uniform(r["afk_min"], r["afk_max"])
                        self.stop_evt.wait(r["cooldown"])
                        continue

                    # --- anti-AFK
                    if r["afk"] and now - dernier_evt > prochain_afk:
                        if self.appuyer(r["afk_key"], r):
                            self.say("↻ Anti-AFK")
                        dernier_evt = time.time()
                        prochain_afk = random.uniform(r["afk_min"], r["afk_max"])

                    # --- alerte d'inactivité
                    if r["inactif"] > 0 and not alerte_inactif and now - derniere_offre > r["inactif"] * 60:
                        alerte_inactif = True
                        self.alerter(f"⏳ Aucune offre depuis {r['inactif']} min.", r)

                    # --- reconnexion
                    if r["reco"] and now >= prochain_check:
                        prochain_check = now + RECO_CHECK_EVERY
                        self.verifier_connexion(sct, r)

                    self.stop_evt.wait(r["scan"])
        except Exception as e:
            self.alerter(f"Erreur : {e} — le script s'est arrêté.", self.reglages, "err")
            self.q.put(("arret", None))

    def fermer(self):
        etait_en_cours = self.en_cours()
        self.stop_evt.set()
        self.maj_reglages()
        self.sauver()
        if etait_en_cours:
            self.envoyer_bilan(bloquant=True)
        self.root.destroy()


if __name__ == "__main__":
    try:
        root = tk.Tk()
        App(root)
        root.mainloop()
    except Exception:
        import traceback
        erreur_fatale("L'appli a rencontré une erreur :\n\n" + traceback.format_exc())
