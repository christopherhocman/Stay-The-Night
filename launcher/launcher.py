"""
OpenDoor - Launcher : connexion par clé, mises à jour, installation automatique
de tout ce qu'il faut (Python, bibliothèques, Tesseract), puis lancement de l'appli.
"""
import queue
import threading
import time
import tkinter as tk

import core
import panel

BG, CARD, CARD2, BORDER = "#12141a", "#1c1f29", "#262a37", "#343a4d"
TEXT, MUTED = "#e8eaf0", "#8a91a5"
ACCENT, GREEN, RED, ORANGE = "#5b8cff", "#2ecc71", "#ff5c5c", "#ffb347"
FONT = "Segoe UI"

ICONES = {"wait": ("○", MUTED), "run": ("◔", ACCENT), "ok": ("✔", GREEN),
          "warn": ("⚠", ORANGE), "err": ("✘", RED)}


class Launcher:
    def __init__(self, root):
        self.root = root
        self.cfg = core.load_launcher_config()
        self.q = queue.Queue()
        self.ctx = None
        self.busy = False
        self.etape = None
        self.lic = core.load_license()
        self.mid = core.machine_id()
        self.pw_tmp = ""
        self.compte_nom = ""

        root.title("OpenDoor — Launcher")
        ico = core.asset("OpenDoor.ico")
        if ico:
            try:
                root.iconbitmap(ico)
            except Exception:
                pass
        root.configure(bg=BG)
        root.resizable(False, False)
        self.construire()
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        self.poll()

        self.auth_url = ""
        self.l_sous.config(text="Connexion au serveur…")
        threading.Thread(target=self.detecter_mode, daemon=True).start()

    # ---------- Construction ----------
    def construire(self):
        main = tk.Frame(self.root, bg=BG, padx=18, pady=16)
        main.pack(fill="both", expand=True)

        tete = tk.Frame(main, bg=BG)
        tete.pack(fill="x")
        self.logo = None
        png = core.asset("OpenDoor_logo.png")
        if png:
            try:
                self.logo = tk.PhotoImage(file=png)
                tk.Label(tete, image=self.logo, bg=BG).pack(side="left", padx=(0, 12))
            except Exception:
                self.logo = None
        bloc = tk.Frame(tete, bg=BG)
        bloc.pack(side="left")
        tk.Label(bloc, text="OpenDoor", bg=BG, fg=TEXT, font=(FONT, 20, "bold")).pack(anchor="w")
        self.l_sous = tk.Label(bloc, text=f"Entre ta clé pour commencer · v{core.LAUNCHER_VERSION}",
                               bg=BG, fg=MUTED, font=(FONT, 9))
        self.l_sous.pack(anchor="w")

        # --- écran de connexion
        self.f_login = tk.Frame(main, bg=CARD, padx=16, pady=14)
        tk.Label(self.f_login, text="Clé d'accès", bg=CARD, fg=TEXT, font=(FONT, 10, "bold")
                 ).pack(anchor="w")
        self.v_key = tk.StringVar()
        self.e_key = tk.Entry(self.f_login, textvariable=self.v_key, width=34, bg=CARD2, fg=TEXT,
                              insertbackground=TEXT, relief="flat", font=("Consolas", 12),
                              highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        self.e_key.pack(anchor="w", pady=(4, 0), ipady=4)
        self.e_key.bind("<Return>", lambda e: self.connexion())
        tk.Label(self.f_login, text="Format : XXXX-XXXX-XXXX-XXXX (donnée par l'administrateur)",
                 bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w", pady=(2, 10))
        tk.Label(self.f_login, text="Ton nom (facultatif)", bg=CARD, fg=TEXT,
                 font=(FONT, 10, "bold")).pack(anchor="w")
        self.v_nom = tk.StringVar(value=self.lic.get("display_name", ""))
        self.e_nom = tk.Entry(self.f_login, textvariable=self.v_nom, width=34, bg=CARD2, fg=TEXT,
                              insertbackground=TEXT, relief="flat", font=(FONT, 11),
                              highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        self.e_nom.pack(anchor="w", pady=(4, 0), ipady=4)
        self.e_nom.bind("<Return>", lambda e: self.connexion())
        tk.Label(self.f_login, text="S'affichera dans OpenDoor. Laisse vide pour rester anonyme.",
                 bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w", pady=(2, 8))
        self.l_err = tk.Label(self.f_login, text="", bg=CARD, fg=RED, font=(FONT, 9),
                              wraplength=380, justify="left")
        self.l_err.pack(anchor="w")

        mid = tk.Frame(self.f_login, bg=CARD)
        mid.pack(anchor="w", pady=(6, 0))
        tk.Label(mid, text="Identifiant de ce PC :", bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        tk.Label(mid, text=self.mid, bg=CARD, fg=TEXT, font=("Consolas", 9)).pack(side="left", padx=6)
        self.b_copy = self.bouton(mid, "Copier", self.copier_id, CARD2, TEXT, BORDER, pad=(8, 2))
        self.b_copy.pack(side="left")
        self.b_conn = self.bouton(self.f_login, "Entrer  ▶", self.connexion, ACCENT, "white",
                                  "#7aa2ff", bold=True)
        self.b_conn.pack(fill="x", pady=(12, 0))

        # --- écran compte (connexion / inscription)
        self.f_acc = tk.Frame(main, bg=CARD, padx=16, pady=14)
        self.mode_acc = "login"
        onglets = tk.Frame(self.f_acc, bg=CARD)
        onglets.pack(fill="x")
        self.b_t_login = self.bouton(onglets, "Connexion", lambda: self.basculer("login"), ACCENT, "white", "#7aa2ff", bold=True)
        self.b_t_login.pack(side="left", fill="x", expand=True)
        self.b_t_reg = self.bouton(onglets, "Inscription", lambda: self.basculer("register"), CARD2, TEXT, BORDER)
        self.b_t_reg.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.v_user, self.v_pw, self.v_pw2, self.v_ckey = (tk.StringVar() for _ in range(4))
        self.champs = {}

        def champ(cle, titre, var, show="", mono=False):
            f = tk.Frame(self.f_acc, bg=CARD)
            tk.Label(f, text=titre, bg=CARD, fg=TEXT, font=(FONT, 10, "bold")).pack(anchor="w")
            e = tk.Entry(f, textvariable=var, width=34, show=show, bg=CARD2, fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=("Consolas", 12) if mono else (FONT, 11),
                         highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
            e.pack(anchor="w", pady=(4, 0), ipady=4)
            e.bind("<Return>", lambda ev: self.valider_compte())
            self.champs[cle] = (f, e)

        champ("user", "Nom d'utilisateur", self.v_user)
        champ("pw", "Mot de passe", self.v_pw, show="•")
        champ("pw2", "Confirme le mot de passe", self.v_pw2, show="•")
        champ("key", "Clé d'accès (donnée par l'administrateur)", self.v_ckey, mono=True)
        self.l_err_acc = tk.Label(self.f_acc, text="", bg=CARD, fg=RED, font=(FONT, 9), wraplength=380, justify="left")
        self.l_err_acc.pack(side="bottom", anchor="w")
        self.b_valider = self.bouton(self.f_acc, "Entrer  ▶", self.valider_compte, ACCENT, "white", "#7aa2ff", bold=True)
        self.b_valider.pack(side="bottom", fill="x", pady=(12, 6))

        # --- écran nouveau mot de passe (après un reset par l'administrateur)
        self.f_chg = tk.Frame(main, bg=CARD, padx=16, pady=14)
        tk.Label(self.f_chg, text="Choisis un nouveau mot de passe", bg=CARD, fg=TEXT,
                 font=(FONT, 11, "bold")).pack(anchor="w")
        tk.Label(self.f_chg, text="Ton mot de passe a été réinitialisé par l'administrateur.", bg=CARD, fg=MUTED,
                 font=(FONT, 9)).pack(anchor="w", pady=(0, 8))
        self.v_n1, self.v_n2 = tk.StringVar(), tk.StringVar()
        for var in (self.v_n1, self.v_n2):
            e = tk.Entry(self.f_chg, textvariable=var, width=34, show="•", bg=CARD2, fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=(FONT, 11), highlightthickness=1, highlightbackground=BORDER,
                         highlightcolor=ACCENT)
            e.pack(anchor="w", pady=(0, 6), ipady=4)
            e.bind("<Return>", lambda ev: self.valider_changement())
        self.l_err_chg = tk.Label(self.f_chg, text="", bg=CARD, fg=RED, font=(FONT, 9), wraplength=380, justify="left")
        self.l_err_chg.pack(anchor="w")
        self.bouton(self.f_chg, "Enregistrer  ▶", self.valider_changement, ACCENT, "white", "#7aa2ff",
                    bold=True).pack(fill="x", pady=(8, 0))

        # --- écran de progression
        self.f_prog = tk.Frame(main, bg=CARD, padx=16, pady=14)
        self.l_bienv = tk.Label(self.f_prog, text="", bg=CARD, fg=TEXT, font=(FONT, 11, "bold"))
        self.l_bienv.pack(anchor="w")
        self.lignes = []
        grille = tk.Frame(self.f_prog, bg=CARD)
        grille.pack(fill="x", pady=(8, 0))
        for i, nom in enumerate(core.STEPS):
            ic = tk.Label(grille, text="○", bg=CARD, fg=MUTED, font=(FONT, 11, "bold"), width=2)
            ic.grid(row=i, column=0, sticky="w", pady=2)
            tk.Label(grille, text=nom, bg=CARD, fg=TEXT, font=(FONT, 10), width=14, anchor="w"
                     ).grid(row=i, column=1, sticky="w")
            det = tk.Label(grille, text="", bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w",
                           width=44, justify="left")
            det.grid(row=i, column=2, sticky="w")
            self.lignes.append((ic, det))

        self.barre = tk.Canvas(self.f_prog, height=6, bg=CARD2, highlightthickness=0)
        self.barre.pack(fill="x", pady=(10, 0))
        self.barre_rect = self.barre.create_rectangle(0, 0, 0, 6, fill=ACCENT, width=0)

        self.txt = tk.Text(self.f_prog, height=5, width=64, bg=BG, fg=MUTED, relief="flat",
                           font=("Consolas", 8), state="disabled", wrap="word", highlightthickness=0)
        self.txt.pack(fill="x", pady=(10, 0))

        self.l_msg = tk.Label(self.f_prog, text="", bg=CARD, fg=ORANGE, font=(FONT, 9),
                              wraplength=420, justify="left")
        self.l_msg.pack(anchor="w", pady=(6, 0))

        opts = tk.Frame(self.f_prog, bg=CARD)
        opts.pack(fill="x", pady=(8, 0))
        self.v_admin = tk.BooleanVar(value=self.lic.get("admin", False))
        self.v_auto = tk.BooleanVar(value=self.lic.get("auto", True))
        for texte, var in (("Lancer en administrateur", self.v_admin),
                           ("Lancer automatiquement quand tout est prêt", self.v_auto)):
            tk.Checkbutton(opts, text=texte, variable=var, bg=CARD, fg=TEXT, selectcolor=CARD2,
                           activebackground=CARD, activeforeground=TEXT, bd=0, highlightthickness=0,
                           font=(FONT, 9), anchor="w", command=self.sauver_prefs).pack(anchor="w")

        bas = tk.Frame(self.f_prog, bg=CARD)
        bas.pack(fill="x", pady=(10, 0))
        self.b_play = self.bouton(bas, "▶  Lancer OpenDoor", self.lancer, GREEN, "#08210f",
                                  "#52e08a", bold=True)
        self.b_play.pack(side="left", fill="x", expand=True)
        self.b_play.config(state="disabled", bg=CARD2, fg=MUTED)
        self.b_retry = self.bouton(bas, "Réessayer", self.reessayer, CARD2, TEXT, BORDER)
        self.b_cle = self.bouton(bas, "Changer de compte / de clé", self.changer_cle, CARD2, TEXT, BORDER)
        self.b_cle.pack(side="left", padx=(6, 0))
        self.b_admin = self.bouton(bas, "⚙ Administration", self.ouvrir_admin, CARD2, ORANGE, BORDER)

    def bouton(self, parent, texte, cmd, bg, fg, hover, bold=False, pad=(14, 8)):
        b = tk.Button(parent, text=texte, command=cmd, bg=bg, fg=fg, activebackground=hover,
                      activeforeground=fg, relief="flat", bd=0, padx=pad[0], pady=pad[1],
                      cursor="hand2", font=(FONT, 10, "bold" if bold else "normal"))
        b.bind("<Enter>", lambda e: b["state"] != "disabled" and b.config(bg=hover))
        b.bind("<Leave>", lambda e: b["state"] != "disabled" and b.config(bg=bg))
        b._bg = bg
        return b

    # ---------- Navigation ----------
    def cacher_tout(self):
        for f in (self.f_login, self.f_acc, self.f_chg, self.f_prog):
            f.pack_forget()

    def afficher_login(self, erreur=""):
        if self.auth_url:
            return self.afficher_compte(erreur)
        self.cacher_tout()
        self.l_sous.config(text=f"Entre ta clé pour commencer · v{core.LAUNCHER_VERSION}")
        self.f_login.pack(fill="x", pady=(14, 0))
        self.l_err.config(text=erreur)
        self.e_key.focus_set()

    def afficher_compte(self, erreur=""):
        self.cacher_tout()
        self.l_sous.config(text="Connecte-toi ou crée ton compte")
        self.f_acc.pack(fill="x", pady=(14, 0))
        self.basculer(self.mode_acc)
        self.l_err_acc.config(text=erreur)

    def basculer(self, mode):
        self.mode_acc = mode
        actif = mode == "login"
        self.b_t_login.config(bg=ACCENT if actif else CARD2, fg="white" if actif else TEXT)
        self.b_t_reg.config(bg=CARD2 if actif else ACCENT, fg=TEXT if actif else "white")
        for cle, (f, e) in self.champs.items():
            f.pack_forget()
        ordre = ["user", "pw"] if actif else ["user", "pw", "pw2", "key"]
        for cle in ordre:
            self.champs[cle][0].pack(anchor="w", pady=(10, 0))
        self.l_err_acc.config(text="")
        self.champs["user"][1].focus_set()

    def afficher_progression(self):
        self.cacher_tout()
        self.f_prog.pack(fill="x", pady=(14, 0))

    def copier_id(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.mid)
        self.b_copy.config(text="Copié ✔")
        self.root.after(1500, lambda: self.b_copy.config(text="Copier"))

    def connexion(self):
        key = self.v_key.get().strip()
        if len(key) < 8:
            self.l_err.config(text="Entre ta clé d'accès.")
            return
        nom = self.v_nom.get().strip()[:24]
        try:
            core.save_license(display_name=nom)
        except Exception:
            pass
        self.demarrer(key)

    def changer_cle(self):
        if self.busy:
            return
        self.v_key.set("")
        if self.auth_url:
            core.save_license(account={}, key="", role="")
            self.v_pw.set("")
        self.afficher_login()

    # ---------- Administration ----------
    def maj_admin(self):
        est_admin = bool(self.auth_url) and core.load_license().get("role") == "admin"
        self.b_admin.pack_forget()
        if est_admin:
            self.b_admin.pack(side="left", padx=(6, 0))

    def ouvrir_admin(self):
        acc = (core.load_license().get("account") or {})
        if self.auth_url and acc.get("token"):
            panel.Panel(self.root, self.auth_url, acc)

    # ---------- Comptes ----------
    def detecter_mode(self):
        try:
            m = core.fetch_manifest(self.cfg.get("manifest_url", ""))
            self.q.put(("mode", (m.get("auth_url") or "").strip(), ""))
        except Exception as e:
            self.q.put(("mode", None, str(e)))

    def mode_trouve(self, auth_url, erreur):
        key = self.lic.get("key", "")
        if auth_url is None:                       # serveur injoignable : mode hors ligne si clé connue
            self.auth_url = ""
            if key:
                return self.demarrer(key)
            return self.afficher_login("Impossible de joindre le serveur : " + erreur)
        self.auth_url = auth_url
        acc = self.lic.get("account") or {}
        if auth_url:
            if acc.get("username") and acc.get("token"):
                self.afficher_progression()
                self.l_bienv.config(text="Connexion…")
                threading.Thread(target=self.appel_compte, daemon=True, args=(
                    "/session", {"username": acc["username"], "token": acc["token"], "hwid": self.mid})).start()
            else:
                self.afficher_compte()
        elif key:
            self.demarrer(key)
        else:
            self.afficher_login()

    def appel_compte(self, chemin, corps):
        self.q.put(("auth", chemin, corps, core.auth_call(self.auth_url, chemin, corps)))

    def valider_compte(self):
        user, pw = self.v_user.get().strip(), self.v_pw.get()
        if not user or not pw:
            return self.l_err_acc.config(text="Entre ton nom d'utilisateur et ton mot de passe.")
        if self.mode_acc == "register":
            if pw != self.v_pw2.get():
                return self.l_err_acc.config(text="Les deux mots de passe sont différents.")
            if len(self.v_ckey.get().strip()) < 8:
                return self.l_err_acc.config(text="Entre la clé d'accès donnée par l'administrateur.")
            chemin = "/register"
            corps = {"username": user, "password": pw, "key": self.v_ckey.get().strip(), "hwid": self.mid}
        else:
            chemin, corps = "/login", {"username": user, "password": pw, "hwid": self.mid}
        self.pw_tmp = pw
        self.l_err_acc.config(text="Un instant…")
        threading.Thread(target=self.appel_compte, daemon=True, args=(chemin, corps)).start()

    def valider_changement(self):
        a, b = self.v_n1.get(), self.v_n2.get()
        if a != b:
            return self.l_err_chg.config(text="Les deux mots de passe sont différents.")
        if len(a) < 8:
            return self.l_err_chg.config(text="Au moins 8 caractères.")
        self.l_err_chg.config(text="Un instant…")
        self.nouveau_pw = a
        threading.Thread(target=self.appel_compte, daemon=True, args=("/change", {
            "username": self.compte_nom, "password": self.pw_tmp, "new_password": a})).start()

    def reponse_compte(self, chemin, corps, res):
        if res.get("ok"):
            self.compte_nom = res["name"]
            token = res.get("token") or (self.lic.get("account") or {}).get("token", "")
            core.save_license(account={"username": res["name"], "token": token}, key=res["key"],
                              display_name=res["name"], role=res.get("role", "user"))
            self.lic = core.load_license()
            if res.get("must_change") and chemin != "/change":
                self.cacher_tout()
                self.l_sous.config(text="Nouveau mot de passe requis")
                self.f_chg.pack(fill="x", pady=(14, 0))
                return
            self.pw_tmp = ""
            return self.demarrer(res["key"], serveur=True)
        msg = res.get("message", "Erreur.")
        if chemin == "/session" and res.get("reseau") and self.lic.get("key"):
            return self.demarrer(self.lic["key"])      # hors ligne : délai de grâce de la licence
        if chemin == "/session":
            core.save_license(account={}, key="" if res.get("relogin") else self.lic.get("key", ""))
            return self.afficher_compte(msg)
        if chemin == "/change":
            return self.l_err_chg.config(text=msg)
        self.l_err_acc.config(text=msg)

    def reessayer(self):
        if self.busy:
            return
        key = self.v_key.get().strip() or core.load_license().get("key", "") or getattr(self, "key", "")
        if key:
            self.demarrer(key, serveur=getattr(self, "serveur", False))

    def sauver_prefs(self):
        try:
            core.save_license(admin=self.v_admin.get(), auto=self.v_auto.get())
        except Exception:
            pass

    # ---------- Pipeline ----------
    def demarrer(self, key, serveur=False):
        if self.busy:
            return
        self.busy = True
        self.serveur = serveur
        self.ctx = None
        self.etape = None
        self.key = key
        self.afficher_progression()
        self.l_bienv.config(text="Préparation…")
        self.l_msg.config(text="", fg=ORANGE)
        self.b_retry.pack_forget()
        self.b_play.config(state="disabled", bg=CARD2, fg=MUTED)
        for ic, det in self.lignes:
            ic.config(text="○", fg=MUTED)
            det.config(text="", fg=MUTED)
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.config(state="disabled")
        self.progres(0)
        threading.Thread(target=self.travail, args=(key, serveur), daemon=True).start()

    def travail(self, key, serveur=False):
        q = self.q
        try:
            ctx = core.run_pipeline(
                key, self.cfg,
                report=lambda i, s, m: q.put(("step", i, s, m)),
                log=lambda m: q.put(("log", m)),
                progress=lambda f: q.put(("progress", f)),
                display_name=core.load_license().get("display_name", ""),
                server_checked=serveur)
            q.put(("done", ctx))
        except core.LauncherError as e:
            q.put(("fail", str(e), e.relogin))
        except Exception as e:  # erreur inattendue
            q.put(("fail", f"Erreur inattendue : {e}", False))

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "step":
                    _, i, etat, texte = msg
                    sym, col = ICONES[etat]
                    ic, det = self.lignes[i]
                    self.etape = i if etat == "run" else self.etape
                    ic.config(text=sym, fg=col)
                    det.config(text=texte, fg=TEXT if etat in ("ok", "run") else col)
                elif kind == "log":
                    self.journal(msg[1])
                elif kind == "progress":
                    self.progres(msg[1])
                elif kind == "mode":
                    self.mode_trouve(msg[1], msg[2])
                elif kind == "auth":
                    self.reponse_compte(msg[1], msg[2], msg[3])
                elif kind == "done":
                    self.fini(msg[1])
                elif kind == "fail":
                    self.echec(msg[1], msg[2])
        except queue.Empty:
            pass
        self.root.after(150, self.poll)

    def journal(self, texte):
        self.txt.config(state="normal")
        self.txt.insert("end", texte + "\n")
        if int(self.txt.index("end-1c").split(".")[0]) > 80:
            self.txt.delete("1.0", "20.0")
        self.txt.see("end")
        self.txt.config(state="disabled")

    def progres(self, frac):
        w = self.barre.winfo_width() or 400
        self.barre.coords(self.barre_rect, 0, 0, int(w * max(0.0, min(1.0, frac))), 6)

    def fini(self, ctx):
        self.busy = False
        self.ctx = ctx
        nom = f" {ctx['name']}" if ctx["name"] else ""
        self.l_bienv.config(text=f"Tout est prêt{nom} ✔  (appli v{ctx.get('version', '?')})")
        self.l_msg.config(text=ctx.get("message", ""))
        self.progres(1)
        self.maj_admin()
        self.b_play.config(state="normal", bg=GREEN, fg="#08210f")
        if self.v_auto.get():
            self.l_bienv.config(text=self.l_bienv.cget("text") + "  — lancement…")
            self.root.after(1200, self.lancer)

    def echec(self, message, relogin):
        self.busy = False
        if relogin:
            core.save_license(key="")
            self.afficher_login(message)
            return
        self.l_bienv.config(text="Une étape a échoué")
        if self.etape is not None:
            ic, det = self.lignes[self.etape]
            ic.config(text=ICONES["err"][0], fg=RED)
            det.config(text="Échec", fg=RED)
        self.l_msg.config(text=message, fg=RED)
        self.b_retry.pack(side="left", padx=(6, 0))

    def lancer(self):
        if not self.ctx:
            return
        self.sauver_prefs()
        try:
            core.launch_app(self.ctx["entry"], admin=self.v_admin.get(),
                            name=self.ctx.get("name", ""))
        except core.LauncherError as e:
            self.l_msg.config(text=str(e), fg=RED)
            return
        self.root.after(800, self.root.destroy)


def main():
    root = tk.Tk()
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
