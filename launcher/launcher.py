"""
OpenDoor - Launcher : compte (connexion / inscription), clé d'accès, mises à jour,
administration, puis lancement de l'appli (en mode normal ou en « mode jeu » compact).
"""
import importlib.util
import os
import queue
import sys
import threading
import time
import tkinter as tk

import core
import panel
import theme as T

ICONES = {"wait": ("○", T.MUTED), "run": ("◔", T.AMBER), "ok": ("✔", T.GREEN),
          "warn": ("⚠", T.AMBER), "err": ("✘", T.RED)}
PREFS = {"admin": False, "auto": False, "jeu": False}
APP_W, APP_H = 568, 748          # taille naturelle de la page OpenDoor


class Launcher:
    def __init__(self, root):
        self.root = root
        self.cfg = core.load_launcher_config()
        self.q = queue.Queue()
        self.lic = core.load_license()
        self.mid = core.machine_id()
        self.auth_url = core.DEFAULT_AUTH_URL
        self.acc, self.info = {}, {}
        self.ctx, self.busy, self.etape, self.erreur = None, False, None, ""
        self.pw_tmp = ""
        self.app = None            # appli OpenDoor affichée dans le launcher
        self.auto_ouvrir = "--ouvrir" in sys.argv
        self.mode_auth = "login"
        self.page = "accueil"

        root.title("OpenDoor — Launcher")
        root.configure(bg=T.BG)
        root.resizable(False, False)
        ico = core.asset("OpenDoor.ico")
        if ico:
            try:
                root.iconbitmap(ico)
            except Exception:
                pass
        self.logo = None
        png = core.asset("OpenDoor_logo.png")
        if png:
            try:
                self.logo = tk.PhotoImage(file=png)
            except Exception:
                self.logo = None
        T.K = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.centrer(860, 580)

        o = dict(PREFS)
        o.update(self.lic.get("opts") or {})
        self.v_admin, self.v_auto = tk.BooleanVar(value=o["admin"]), tk.BooleanVar(value=o["auto"])
        self.v_jeu = tk.BooleanVar(value=o["jeu"])

        self.f_load = self.construire_chargement()
        self.f_auth = self.construire_auth()
        self.f_chg = self.construire_changement()
        self.f_hub = self.construire_hub()
        self.afficher("load")
        root.protocol("WM_DELETE_WINDOW", self.quitter)
        self.poll()
        threading.Thread(target=self.initialiser, daemon=True).start()

    # ================= utilitaires =================
    def centrer(self, w, h):
        try:
            w, h = T.px(w), T.px(h)
            h = min(h, self.root.winfo_screenheight() - 90)
            x = (self.root.winfo_screenwidth() - w) // 2
            y = max(10, (self.root.winfo_screenheight() - h) // 3)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            self.root.geometry(f"{w}x{h}")

    def afficher(self, nom):
        for f in (self.f_load, self.f_auth, self.f_chg, self.f_hub):
            f.pack_forget()
        {"load": self.f_load, "auth": self.f_auth, "chg": self.f_chg, "hub": self.f_hub}[nom].pack(fill="both", expand=True)

    def logo_tk(self, reduit=1):
        if not self.logo:
            return None
        return self.logo.subsample(reduit, reduit) if reduit > 1 else self.logo

    def marque(self, parent, taille=1, bg=None, grand=False):
        f = tk.Frame(parent, bg=bg or T.BG)
        img = self.logo_tk(taille)
        if img:
            lab = tk.Label(f, image=img, bg=bg or T.BG)
            lab.image = img
            lab.pack(side="left", padx=(0, 10))
        tk.Label(f, text="OpenDoor", bg=bg or T.BG, fg=T.TEXT, font=(T.FONT, 22 if grand else 15, "bold")).pack(side="left")
        return f

    def requete(self, chemin, corps, cb, admin=False):
        """Appel au serveur de comptes en arrière-plan ; cb(reponse) est exécuté dans la fenêtre."""
        corps = dict(corps)
        if admin:
            corps["auth"] = {"username": self.acc.get("username", ""), "token": self.acc.get("token", "")}

        def travail():
            self.q.put(("cb", cb, core.auth_call(self.auth_url, chemin, corps)))
        threading.Thread(target=travail, daemon=True).start()

    def sauver_prefs(self):
        try:
            core.save_license(opts={"admin": self.v_admin.get(), "auto": self.v_auto.get(),
                                    "jeu": self.v_jeu.get()})
        except Exception:
            pass

    # ================= écrans plein cadre =================
    def construire_chargement(self):
        f = tk.Frame(self.root, bg=T.BG)
        centre = tk.Frame(f, bg=T.BG)
        centre.place(relx=0.5, rely=0.45, anchor="center")
        self.marque(centre, grand=True).pack()
        self.l_load = tk.Label(centre, text="Connexion au serveur…", bg=T.BG, fg=T.MUTED, font=(T.FONT, 10))
        self.l_load.pack(pady=(12, 0))
        return f

    def construire_auth(self):
        f = tk.Frame(self.root, bg=T.BG)
        centre = tk.Frame(f, bg=T.BG)
        centre.place(relx=0.5, rely=0.5, anchor="center")
        self.marque(centre, grand=True).pack(pady=(0, 16))
        carte = T.carte(centre, pad=22)
        carte.pack()
        onglets = tk.Frame(carte, bg=T.CARD)
        onglets.pack(fill="x")
        self.b_t_login = T.bouton(onglets, "Connexion", lambda: self.basculer("login"), "primary", small=True)
        self.b_t_login.pack(side="left", fill="x", expand=True)
        self.b_t_reg = T.bouton(onglets, "Inscription", lambda: self.basculer("register"), "ghost", small=True)
        self.b_t_reg.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.v_user, self.v_pw, self.v_pw2 = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.champs = {}
        for cle, titre, var, show in (("user", "Nom d'utilisateur", self.v_user, ""),
                                      ("pw", "Mot de passe", self.v_pw, "•"),
                                      ("pw2", "Confirme le mot de passe", self.v_pw2, "•")):
            bloc = tk.Frame(carte, bg=T.CARD)
            tk.Label(bloc, text=titre, bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9, "bold")).pack(anchor="w")
            e = T.champ(bloc, var, width=32, show=show)
            e.pack(anchor="w", pady=(3, 0), ipady=4)
            e.bind("<Return>", lambda ev: self.valider_auth())
            self.champs[cle] = (bloc, e)
        self.l_err_auth = tk.Label(carte, text="", bg=T.CARD, fg=T.RED, font=(T.FONT, 9), wraplength=T.px(300), justify="left")
        self.b_auth = T.bouton(carte, "Entrer  ▶", self.valider_auth, "primary")
        self.l_note_auth = tk.Label(carte, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 8), wraplength=T.px(300), justify="left")
        self.basculer("login")
        return f

    def basculer(self, mode):
        self.mode_auth = mode
        T.style_bouton(self.b_t_login, "primary" if mode == "login" else "ghost")
        T.style_bouton(self.b_t_reg, "primary" if mode == "register" else "ghost")
        for w in (self.l_err_auth, self.b_auth, self.l_note_auth):
            w.pack_forget()
        for bloc, _ in self.champs.values():
            bloc.pack_forget()
        for cle in (["user", "pw"] if mode == "login" else ["user", "pw", "pw2"]):
            self.champs[cle][0].pack(anchor="w", pady=(10, 0))
        self.l_err_auth.config(text="")
        self.l_err_auth.pack(anchor="w", pady=(8, 0))
        self.b_auth.pack(fill="x", pady=(6, 0))
        self.l_note_auth.config(text="" if mode == "login" else "Ta clé d'accès s'entre ensuite dans l'onglet « Compte ».")
        self.l_note_auth.pack(anchor="w", pady=(8, 0))
        self.champs["user"][1].focus_set()

    def construire_changement(self):
        f = tk.Frame(self.root, bg=T.BG)
        centre = tk.Frame(f, bg=T.BG)
        centre.place(relx=0.5, rely=0.5, anchor="center")
        self.marque(centre, grand=True).pack(pady=(0, 16))
        carte = T.carte(centre, pad=22)
        carte.pack()
        tk.Label(carte, text="Choisis un nouveau mot de passe", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 12, "bold")).pack(anchor="w")
        tk.Label(carte, text="Ton mot de passe a été réinitialisé par l'administrateur.", bg=T.CARD, fg=T.MUTED,
                 font=(T.FONT, 9)).pack(anchor="w", pady=(0, 8))
        self.v_n1, self.v_n2 = tk.StringVar(), tk.StringVar()
        for var in (self.v_n1, self.v_n2):
            e = T.champ(carte, var, width=32, show="•")
            e.pack(anchor="w", pady=(0, 6), ipady=4)
            e.bind("<Return>", lambda ev: self.valider_changement_force())
        self.l_err_chg = tk.Label(carte, text="", bg=T.CARD, fg=T.RED, font=(T.FONT, 9), wraplength=T.px(300), justify="left")
        self.l_err_chg.pack(anchor="w")
        T.bouton(carte, "Enregistrer  ▶", self.valider_changement_force, "primary").pack(fill="x", pady=(8, 0))
        return f

    # ================= hub (barre latérale + pages) =================
    def construire_hub(self):
        f = tk.Frame(self.root, bg=T.BG)
        side = tk.Frame(f, bg=T.SIDE, width=T.px(210))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.marque(side, taille=2, bg=T.SIDE).pack(anchor="w", padx=18, pady=(20, 22))
        self.nav = {}
        for cle, texte in (("accueil", "Accueil"), ("opendoor", "OpenDoor"), ("compte", "Compte"),
                           ("admin", "Administration"), ("reglages", "Réglages")):
            ligne = tk.Frame(side, bg=T.SIDE, cursor="hand2")
            barre = tk.Frame(ligne, bg=T.SIDE, width=3)
            barre.pack(side="left", fill="y")
            lab = tk.Label(ligne, text=texte, bg=T.SIDE, fg=T.MUTED, font=(T.FONT, 11), anchor="w", padx=16, pady=9,
                           cursor="hand2")
            lab.pack(side="left", fill="x", expand=True)
            for w in (ligne, lab):
                w.bind("<Button-1>", lambda e, c=cle: self.aller(c))
            self.nav[cle] = (ligne, barre, lab)
            if cle != "opendoor":
                ligne.pack(fill="x", pady=1)
        pied = tk.Frame(side, bg=T.SIDE)
        pied.pack(side="bottom", fill="x", padx=18, pady=14)
        self.l_pied_nom = tk.Label(pied, text="", bg=T.SIDE, fg=T.TEXT, font=(T.FONT, 10, "bold"), anchor="w")
        self.l_pied_nom.pack(fill="x")
        tk.Label(pied, text=f"Launcher v{core.LAUNCHER_VERSION}", bg=T.SIDE, fg=T.MUTED, font=(T.FONT, 8),
                 anchor="w").pack(fill="x")

        tk.Frame(f, bg=T.BORDER, width=1).pack(side="left", fill="y")
        self.zone = tk.Frame(f, bg=T.BG, padx=26, pady=22)
        self.zone.pack(side="left", fill="both", expand=True)
        self.pages = {
            "accueil": self.page_accueil(self.zone),
            "opendoor": tk.Frame(self.zone, bg=T.BG),
            "compte": self.page_compte(self.zone),
            "admin": panel.AdminView(self.zone, self),
            "reglages": self.page_reglages(self.zone),
        }
        return f

    def entete(self, parent, titre, pill=False):
        h = tk.Frame(parent, bg=T.BG)
        h.pack(fill="x", pady=(0, 14))
        tk.Label(h, text=titre, bg=T.BG, fg=T.TEXT, font=(T.FONT, 20, "bold")).pack(side="left")
        if pill:
            self.l_pill = tk.Label(h, text="", font=(T.FONT, 9, "bold"), padx=12, pady=4)
            self.l_pill.pack(side="right")
        return h

    def aller(self, nom):
        if nom == "admin" and self.info.get("role") != "admin":
            return
        if nom == "opendoor" and self.app is None:
            return
        self.page = nom
        try:
            w, h = (210 + 52 + APP_W + 20, APP_H + 60 + 20) if nom == "opendoor" else (860, 580)
            if (w, h) != getattr(self, "taille", None):
                self.taille = (w, h)
                self.centrer(w, h)
        except Exception:
            pass
        for p in self.pages.values():
            p.pack_forget()
        self.pages[nom].pack(fill="both", expand=True)
        for cle, (ligne, barre, lab) in self.nav.items():
            actif = cle == nom
            bg = T.CARD2 if actif else T.SIDE
            ligne.config(bg=bg)
            lab.config(bg=bg, fg=T.AMBER if actif else T.MUTED, font=(T.FONT, 11, "bold" if actif else "normal"))
            barre.config(bg=T.AMBER if actif else bg)
        if nom == "admin":
            self.pages["admin"].actualiser()

    # ---------- Accueil ----------
    def page_accueil(self, parent):
        p = tk.Frame(parent, bg=T.BG)
        self.entete(p, "Accueil", pill=True)

        hero = T.carte(p, pad=20)
        hero.pack(fill="x")
        self.l_titre = tk.Label(hero, text="", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 16, "bold"), anchor="w")
        self.l_titre.pack(fill="x")
        self.l_sous = tk.Label(hero, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 10), anchor="w",
                               wraplength=T.px(540), justify="left")
        self.l_sous.pack(fill="x", pady=(4, 14))
        ligne = tk.Frame(hero, bg=T.CARD)
        ligne.pack(fill="x")
        self.b_main = T.bouton(ligne, "", lambda: None, "primary", big=True)
        self.b_main.pack(side="left")
        jeu = tk.Frame(ligne, bg=T.CARD)
        jeu.pack(side="right")
        tk.Label(jeu, text="Mode jeu", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 10, "bold")).pack(anchor="e")
        tk.Label(jeu, text="fenêtre compacte", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 8)).pack(anchor="e")
        T.Interrupteur(ligne, self.v_jeu, self.sauver_prefs).pack(side="right", padx=(0, 12))

        etapes = T.carte(p, pad=16)
        etapes.pack(fill="x", pady=(12, 0))
        tete = tk.Frame(etapes, bg=T.CARD)
        tete.pack(fill="x")
        tk.Label(tete, text="Préparation", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 11, "bold")).pack(side="left")
        self.b_details = tk.Label(tete, text="Détails", bg=T.CARD, fg=T.AMBER, font=(T.FONT, 9, "underline"), cursor="hand2")
        self.b_details.pack(side="right")
        self.b_details.bind("<Button-1>", lambda e: self.basculer_details())
        self.lignes = []
        grille = tk.Frame(etapes, bg=T.CARD)
        grille.pack(fill="x", pady=(8, 0))
        for i, nom in enumerate(core.STEPS):
            ic = tk.Label(grille, text="○", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 11, "bold"), width=2)
            ic.grid(row=i, column=0, sticky="w", pady=1)
            tk.Label(grille, text=nom, bg=T.CARD, fg=T.TEXT, font=(T.FONT, 10), width=14, anchor="w").grid(row=i, column=1, sticky="w")
            det = tk.Label(grille, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), anchor="w", width=46, justify="left")
            det.grid(row=i, column=2, sticky="w")
            self.lignes.append((ic, det))
        self.barre = tk.Canvas(etapes, height=T.px(5), bg=T.CARD2, highlightthickness=0)
        self.barre.pack(fill="x", pady=(10, 0))
        self.barre_rect = self.barre.create_rectangle(0, 0, 0, T.px(5), fill=T.AMBER, width=0)
        self.txt = tk.Text(etapes, height=5, bg=T.BG, fg=T.MUTED, relief="flat", font=("Consolas", 8),
                           state="disabled", wrap="word", highlightthickness=0)
        self.details_ouverts = False

        self.l_annonce = tk.Label(p, text="", bg="#2a2108", fg=T.AMBER, font=(T.FONT, 10), anchor="w", justify="left",
                                  wraplength=T.px(560), padx=14, pady=9)
        return p

    def basculer_details(self):
        self.details_ouverts = not self.details_ouverts
        if self.details_ouverts:
            self.txt.pack(fill="x", pady=(10, 0))
        else:
            self.txt.pack_forget()

    def maj_accueil(self):
        nom = self.info.get("name", "")
        lic = bool(self.info.get("licensed"))
        msg = self.info.get("message", "") or (self.ctx or {}).get("message", "")
        if msg:
            self.l_annonce.config(text="📢  " + msg)
            self.l_annonce.pack(fill="x", pady=(12, 0))
        else:
            self.l_annonce.pack_forget()
        if not lic:
            pill, col = "Clé requise", T.RED
            self.l_titre.config(text="Une clé d'accès est nécessaire")
            self.l_sous.config(text=self.info.get("license_message") or "Entre ta clé dans l'onglet Compte pour débloquer OpenDoor.")
            self.b_main.config(text="Saisir ma clé  →", command=lambda: self.aller("compte"))
            T.activer(self.b_main, True, "primary")
        elif self.erreur:
            pill, col = "Problème", T.RED
            self.l_titre.config(text="Une étape a échoué")
            self.l_sous.config(text=self.erreur)
            self.b_main.config(text="↻  Réessayer", command=self.demarrer)
            T.activer(self.b_main, True, "ghost")
        elif self.busy or not self.ctx:
            pill, col = "Préparation…", T.AMBER
            self.l_titre.config(text=f"Bonjour {nom}" if nom else "Bonjour")
            self.l_sous.config(text="Je vérifie les mises à jour d'OpenDoor…")
            self.b_main.config(text="▶  Lancer OpenDoor")
            T.activer(self.b_main, False)
        else:
            pill, col = "Prêt", T.GREEN
            self.l_titre.config(text=f"Bonjour {nom}" if nom else "Bonjour")
            self.l_sous.config(text=f"Tout est prêt · appli v{self.ctx.get('version', '?')}"
                               + ("  ·  mode hors ligne" if self.ctx.get("offline") else ""))
            self.b_main.config(text="▶  Lancer OpenDoor", command=self.lancer)
            T.activer(self.b_main, True, "primary")
        self.l_pill.config(text="●  " + pill, fg=col, bg=T.CARD2)

    # ---------- Compte ----------
    def page_compte(self, parent):
        p = tk.Frame(parent, bg=T.BG)
        self.entete(p, "Compte")

        id_ = T.carte(p, pad=16)
        id_.pack(fill="x")
        ligne = tk.Frame(id_, bg=T.CARD)
        ligne.pack(fill="x")
        self.l_avatar = tk.Label(ligne, text="?", bg=T.VIOLET, fg="white", font=(T.FONT, 16, "bold"), width=3, pady=6)
        self.l_avatar.pack(side="left")
        bloc = tk.Frame(ligne, bg=T.CARD)
        bloc.pack(side="left", padx=14)
        self.l_cnom = tk.Label(bloc, text="", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 14, "bold"), anchor="w")
        self.l_cnom.pack(anchor="w")
        self.l_crole = tk.Label(bloc, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), anchor="w")
        self.l_crole.pack(anchor="w")
        pc = tk.Frame(id_, bg=T.CARD)
        pc.pack(fill="x", pady=(10, 0))
        tk.Label(pc, text="Identifiant de ce PC :", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9)).pack(side="left")
        tk.Label(pc, text=self.mid, bg=T.CARD, fg=T.TEXT, font=("Consolas", 10)).pack(side="left", padx=8)
        self.b_copy = T.bouton(pc, "Copier", self.copier_id, "ghost", small=True)
        self.b_copy.pack(side="left")

        lic = T.carte(p, pad=16)
        lic.pack(fill="x", pady=(12, 0))
        tk.Label(lic, text="Clé d'accès", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 11, "bold")).pack(anchor="w")
        self.l_lic = tk.Label(lic, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 10), anchor="w", wraplength=T.px(520), justify="left")
        self.l_lic.pack(anchor="w", pady=(2, 8))
        self.f_cle = tk.Frame(lic, bg=T.CARD)
        self.v_cle = tk.StringVar()
        e = T.champ(self.f_cle, self.v_cle, width=26, mono=True)
        e.pack(side="left", ipady=4)
        e.bind("<Return>", lambda ev: self.activer_cle())
        self.b_act = T.bouton(self.f_cle, "Activer", self.activer_cle, "primary")
        self.b_act.pack(side="left", padx=(8, 0))
        self.l_cle_msg = tk.Label(lic, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), anchor="w", wraplength=T.px(520), justify="left")
        self.l_cle_msg.pack(anchor="w", pady=(6, 0))

        pw = T.carte(p, pad=16)
        pw.pack(fill="x", pady=(12, 0))
        haut = tk.Frame(pw, bg=T.CARD)
        haut.pack(fill="x")
        tk.Label(haut, text="Mot de passe", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 11, "bold")).pack(side="left")
        self.b_pw = T.bouton(haut, "Changer", self.basculer_pw, "ghost", small=True)
        self.b_pw.pack(side="right")
        self.f_pw = tk.Frame(pw, bg=T.CARD)
        self.v_p0, self.v_p1, self.v_p2 = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for titre, var in (("Mot de passe actuel", self.v_p0), ("Nouveau mot de passe", self.v_p1), ("Confirme", self.v_p2)):
            tk.Label(self.f_pw, text=titre, bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9)).pack(anchor="w", pady=(6, 0))
            T.champ(self.f_pw, var, width=28, show="•").pack(anchor="w", ipady=3)
        T.bouton(self.f_pw, "Enregistrer", self.changer_pw, "primary", small=True).pack(anchor="w", pady=(8, 0))
        self.l_pw_msg = tk.Label(pw, text="", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), anchor="w")
        self.l_pw_msg.pack(anchor="w")

        T.bouton(p, "Se déconnecter", self.deconnexion, "danger", small=True).pack(anchor="w", pady=(14, 0))
        return p

    def maj_compte(self):
        nom = self.info.get("name", "")
        self.l_avatar.config(text=(nom[:1] or "?").upper())
        self.l_cnom.config(text=nom)
        admin = self.info.get("role") == "admin"
        self.l_crole.config(text="Administrateur" if admin else "Membre", fg=T.AMBER if admin else T.MUTED)
        lic = bool(self.info.get("licensed"))
        key = self.info.get("key", "")
        self.f_cle.pack_forget()
        if admin:
            self.l_lic.config(text="✔  Les administrateurs n'ont pas besoin de clé.", fg=T.GREEN)
        elif lic:
            masque = (key[:4] + "-••••-••••-" + key[-4:]) if len(key) >= 8 else "••••"
            self.l_lic.config(text=f"✔  Licence active · {masque}", fg=T.GREEN)
            self.f_cle.pack(anchor="w")
            self.b_act.config(text="Changer")
        else:
            self.l_lic.config(text="Aucune clé active. Entre ta clé ci-dessous pour débloquer OpenDoor.", fg=T.AMBER)
            self.f_cle.pack(anchor="w")
            self.b_act.config(text="Activer")

    def copier_id(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.mid)
        self.b_copy.config(text="Copié ✔")
        self.root.after(1500, lambda: self.b_copy.config(text="Copier"))

    def activer_cle(self):
        cle = self.v_cle.get().strip()
        if len(cle) < 8:
            return self.l_cle_msg.config(text="Entre ta clé (format XXXX-XXXX-XXXX-XXXX).", fg=T.RED)
        self.l_cle_msg.config(text="Vérification…", fg=T.MUTED)

        def fini(res):
            if not res.get("ok"):
                if res.get("relogin"):
                    return self.sortie_session(res.get("message", ""))
                return self.l_cle_msg.config(text=res.get("message", "Erreur."), fg=T.RED)
            self.v_cle.set("")
            self.l_cle_msg.config(text="Clé activée ✔", fg=T.GREEN)
            self.entrer(res, aller_accueil=True)
        self.requete("/activate", {"username": self.acc.get("username", ""), "token": self.acc.get("token", ""),
                                   "key": cle, "hwid": self.mid}, fini)

    def basculer_pw(self):
        if self.f_pw.winfo_ismapped():
            self.f_pw.pack_forget()
        else:
            self.f_pw.pack(fill="x", before=self.l_pw_msg)

    def changer_pw(self):
        if self.v_p1.get() != self.v_p2.get():
            return self.l_pw_msg.config(text="Les deux nouveaux mots de passe sont différents.", fg=T.RED)
        if len(self.v_p1.get()) < 8:
            return self.l_pw_msg.config(text="Au moins 8 caractères.", fg=T.RED)

        def fini(res):
            if not res.get("ok"):
                return self.l_pw_msg.config(text=res.get("message", "Erreur."), fg=T.RED)
            self.acc["token"] = res.get("token") or self.acc.get("token", "")
            core.save_license(account=self.acc)
            for v in (self.v_p0, self.v_p1, self.v_p2):
                v.set("")
            self.f_pw.pack_forget()
            self.l_pw_msg.config(text="Mot de passe modifié ✔", fg=T.GREEN)
        self.l_pw_msg.config(text="Un instant…", fg=T.MUTED)
        self.requete("/change", {"username": self.acc.get("username", ""), "password": self.v_p0.get(),
                                 "new_password": self.v_p1.get()}, fini)

    def deconnexion(self):
        if self.busy:
            return
        self.sortie_session("")

    def sortie_session(self, message):
        core.save_license(account={}, key="", role="", licensed=False)
        self.lic = core.load_license()
        self.acc, self.info, self.ctx, self.erreur = {}, {}, None, ""
        self.v_pw.set("")
        self.v_pw2.set("")
        self.afficher("auth")
        self.basculer("login")
        self.l_err_auth.config(text=message)

    # ---------- Réglages ----------
    def page_reglages(self, parent):
        p = tk.Frame(parent, bg=T.BG)
        self.entete(p, "Réglages")
        carte = T.carte(p, pad=18)
        carte.pack(fill="x")
        lignes = (
            ("Mode jeu", "OpenDoor s'ouvre dans une petite fenêtre toujours visible, pour ne pas gêner le jeu.", self.v_jeu),
            ("Lancer automatiquement", "Démarre OpenDoor dès que tout est prêt, sans cliquer.", self.v_auto),
            ("Lancer en administrateur Windows", "Nécessaire si le jeu ignore les touches simulées. Windows demandera ton accord.", self.v_admin),
        )
        for i, (titre, aide, var) in enumerate(lignes):
            l = tk.Frame(carte, bg=T.CARD)
            l.pack(fill="x", pady=(0 if i == 0 else 12, 0))
            txt = tk.Frame(l, bg=T.CARD)
            txt.pack(side="left", fill="x", expand=True)
            tk.Label(txt, text=titre, bg=T.CARD, fg=T.TEXT, font=(T.FONT, 11, "bold"), anchor="w").pack(anchor="w")
            tk.Label(txt, text=aide, bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), anchor="w", wraplength=T.px(440),
                     justify="left").pack(anchor="w")
            T.Interrupteur(l, var, self.sauver_prefs).pack(side="right", padx=(10, 0))
        return p

    # ================= flux principal =================
    def initialiser(self):
        try:
            m = core.fetch_manifest(self.cfg.get("manifest_url", ""))
            self.q.put(("auth_url", core.auth_url_from(m)))
        except Exception:
            self.q.put(("auth_url", core.DEFAULT_AUTH_URL))
        acc = self.lic.get("account") or {}
        if acc.get("username") and acc.get("token"):
            self.acc = dict(acc)
            res = core.auth_call(self.auth_url_pret(), "/session",
                                 {"username": acc["username"], "token": acc["token"], "hwid": self.mid})
            self.q.put(("session", res))
        else:
            self.q.put(("login", ""))

    def auth_url_pret(self):
        for _ in range(50):
            if getattr(self, "_auth_ok", False):
                break
            time.sleep(0.05)
        return self.auth_url

    def sur_session(self, res):
        if res.get("ok"):
            return self.entrer(res)
        if res.get("reseau"):       # hors ligne : on garde l'accès 7 jours si la licence était valide
            lic = self.lic
            if lic.get("licensed") and time.time() - lic.get("last_ok", 0) < core.GRACE_DAYS * 86400:
                return self.entrer({"ok": True, "name": lic.get("display_name", ""), "role": lic.get("role", "user"),
                                    "licensed": True, "key": lic.get("key", ""), "message": ""}, offline=True)
            return self.sortie_session("Impossible de joindre le serveur. Vérifie ta connexion internet.")
        self.sortie_session(res.get("message", "Reconnecte-toi."))

    def entrer(self, res, offline=False, aller_accueil=False):
        token = res.get("token") or self.acc.get("token", "")
        self.acc = {"username": res.get("name", self.acc.get("username", "")), "token": token}
        self.info = dict(res)
        if not offline:
            core.save_license(account=self.acc, role=res.get("role", "user"), display_name=res.get("name", ""),
                              licensed=bool(res.get("licensed")), key=res.get("key", ""), last_ok=time.time())
        self.lic = core.load_license()
        if res.get("must_change"):
            self.afficher("chg")
            return
        self.l_pied_nom.config(text=res.get("name", ""))
        admin = res.get("role") == "admin"
        ligne = self.nav["admin"][0]
        ligne.pack_forget()
        if admin:
            ligne.pack(fill="x", pady=1, after=self.nav["compte"][0])
        self.maj_compte()
        self.afficher("hub")
        if aller_accueil or self.page not in self.pages or (self.page == "admin" and not admin):
            self.page = "accueil"
        self.aller(self.page)
        self.erreur = ""
        if res.get("licensed"):
            self.demarrer(offline=offline)
        else:
            self.ctx = None
            self.maj_accueil()

    def valider_auth(self):
        user, pw = self.v_user.get().strip(), self.v_pw.get()
        if not user or not pw:
            return self.l_err_auth.config(text="Entre ton nom d'utilisateur et ton mot de passe.")
        if self.mode_auth == "register":
            if pw != self.v_pw2.get():
                return self.l_err_auth.config(text="Les deux mots de passe sont différents.")
            chemin = "/register"
        else:
            chemin = "/login"
        self.l_err_auth.config(text="Un instant…", fg=T.MUTED)
        self.pw_tmp = pw

        def fini(res):
            self.l_err_auth.config(fg=T.RED)
            if not res.get("ok"):
                return self.l_err_auth.config(text=res.get("message", "Erreur."))
            self.v_pw.set("")
            self.v_pw2.set("")
            self.entrer(res)
        self.requete(chemin, {"username": user, "password": pw, "hwid": self.mid}, fini)

    def valider_changement_force(self):
        a, b = self.v_n1.get(), self.v_n2.get()
        if a != b:
            return self.l_err_chg.config(text="Les deux mots de passe sont différents.")
        if len(a) < 8:
            return self.l_err_chg.config(text="Au moins 8 caractères.")
        self.l_err_chg.config(text="Un instant…")

        def fini(res):
            if not res.get("ok"):
                return self.l_err_chg.config(text=res.get("message", "Erreur."))
            self.pw_tmp = ""
            self.v_n1.set("")
            self.v_n2.set("")
            self.entrer(res)
        self.requete("/change", {"username": self.info.get("name", ""), "password": self.pw_tmp, "new_password": a}, fini)

    # ---------- préparation de l'appli ----------
    def demarrer(self, offline=False):
        if self.busy:
            return
        self.busy, self.ctx, self.etape, self.erreur = True, None, None, ""
        self.offline = offline
        for ic, det in self.lignes:
            ic.config(text="○", fg=T.MUTED)
            det.config(text="", fg=T.MUTED)
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.config(state="disabled")
        self.progres(0)
        self.maj_accueil()
        threading.Thread(target=self.travail, daemon=True).start()

    def travail(self):
        q = self.q
        try:
            ctx = core.run_pipeline(
                self.cfg, report=lambda i, s, m: q.put(("step", i, s, m)),
                log=lambda m: q.put(("log", m)), progress=lambda f: q.put(("progress", f)),
                name=self.info.get("name", ""), offline=self.offline)
            q.put(("done", ctx))
        except core.LauncherError as e:
            q.put(("fail", str(e)))
        except Exception as e:
            q.put(("fail", f"Erreur inattendue : {e}"))

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                k = msg[0]
                if k == "auth_url":
                    self.auth_url, self._auth_ok = msg[1], True
                elif k == "login":
                    self.afficher("auth")
                elif k == "session":
                    self.sur_session(msg[1])
                elif k == "cb":
                    msg[1](msg[2])
                elif k == "step":
                    _, i, etat, texte = msg
                    sym, col = ICONES[etat]
                    ic, det = self.lignes[i]
                    self.etape = i if etat == "run" else self.etape
                    ic.config(text=sym, fg=col)
                    det.config(text=texte, fg=T.TEXT if etat in ("ok", "run") else col)
                elif k == "log":
                    self.journal(msg[1])
                elif k == "progress":
                    self.progres(msg[1])
                elif k == "done":
                    self.fini(msg[1])
                elif k == "fail":
                    self.echec(msg[1])
        except queue.Empty:
            pass
        self.root.after(120, self.poll)

    def journal(self, texte):
        self.txt.config(state="normal")
        self.txt.insert("end", texte + "\n")
        if int(self.txt.index("end-1c").split(".")[0]) > 80:
            self.txt.delete("1.0", "20.0")
        self.txt.see("end")
        self.txt.config(state="disabled")

    def progres(self, frac):
        w = self.barre.winfo_width() or 400
        self.barre.coords(self.barre_rect, 0, 0, int(w * max(0.0, min(1.0, frac))), T.px(5))

    def fini(self, ctx):
        self.busy, self.ctx = False, ctx
        self.progres(1)
        self.maj_accueil()
        if self.v_auto.get() or self.auto_ouvrir:
            self.auto_ouvrir = False
            self.root.after(800, self.lancer)

    def echec(self, message):
        self.busy = False
        if self.etape is not None:
            ic, det = self.lignes[self.etape]
            ic.config(text=ICONES["err"][0], fg=T.RED)
            det.config(text="Échec", fg=T.RED)
        self.erreur = message
        self.maj_accueil()

    def lancer(self):
        if not self.ctx or self.busy:
            return
        if self.app is not None:
            return self.aller("opendoor")
        self.sauver_prefs()
        if self.v_admin.get() and core.IS_WIN and not core.is_admin():
            try:        # on se relance en administrateur, puis OpenDoor s'ouvre tout seul
                core.relancer_admin(["--ouvrir"])
            except core.LauncherError as e:
                self.erreur = str(e)
                return self.maj_accueil()
            return self.root.destroy()
        try:
            self.app = core.charger_appli(self.ctx["entry"], self.info.get("name", ""), self.v_jeu.get(),
                                          self.pages["opendoor"], self.root)
        except core.LauncherError as e:
            self.erreur = str(e)
            return self.maj_accueil()
        try:
            self.pages["opendoor"].configure(bg=self.app_bg())
        except Exception:
            pass
        ligne = self.nav["opendoor"][0]
        ligne.pack(fill="x", pady=1, after=self.nav["accueil"][0])
        self.aller("opendoor")
        self.b_main.config(text="▶  Ouvrir OpenDoor")

    def app_bg(self):
        return sys.modules["opendoor_app"].T["bg"]

    def quitter(self):
        if self.app is not None:
            try:
                return self.app.fermer()
            except Exception:
                pass
        self.root.destroy()


def main():
    root = tk.Tk()
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
