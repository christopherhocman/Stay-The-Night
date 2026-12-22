"""
OpenDoor - Administration (réservée aux comptes admin), intégrée au launcher.
Comptes, clés d'accès et message aux utilisateurs. Toutes les actions passent par le serveur,
qui revérifie à chaque fois que le compte est bien admin.
"""
import tkinter as tk

import core
import theme as T


def _date(iso):
    return (iso or "")[:16].replace("T", " ") or "—"


class AdminView(tk.Frame):
    def __init__(self, parent, launcher):
        super().__init__(parent, bg=T.BG)
        self.L = launcher
        self.users, self.keys = [], []
        self.tab = "comptes"

        onglets = tk.Frame(self, bg=T.BG)
        onglets.pack(fill="x")
        self.b_tabs = {}
        for cle, texte in (("comptes", "Comptes"), ("cles", "Clés d'accès"), ("message", "Message"), ("maj", "Mises à jour")):
            b = T.bouton(onglets, texte, lambda c=cle: self.onglet(c), "ghost", small=True)
            b.pack(side="left", padx=(0, 6))
            self.b_tabs[cle] = b
        T.bouton(onglets, "↻ Actualiser", self.actualiser, "ghost", small=True).pack(side="right")

        self.corps = T.carte(self, pad=10)
        self.corps.pack(fill="both", expand=True, pady=(10, 0))
        self.liste = tk.Listbox(self.corps, bg=T.CARD2, fg=T.TEXT, selectbackground=T.AMBER,
                                selectforeground="#1a1204", relief="flat", font=("Consolas", 10),
                                activestyle="none", highlightthickness=0, exportselection=False)
        sb = tk.Scrollbar(self.corps, command=self.liste.yview)
        self.liste.config(yscrollcommand=sb.set)

        self.f_msg = tk.Frame(self.corps, bg=T.CARD)
        tk.Label(self.f_msg, text="Message affiché à tous les utilisateurs sur l'écran d'accueil du launcher "
                 "(laisse vide pour l'effacer).", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), wraplength=T.px(520),
                 justify="left").pack(anchor="w")
        self.v_msg = tk.StringVar()
        T.champ(self.f_msg, self.v_msg, width=60).pack(anchor="w", pady=8)
        T.bouton(self.f_msg, "Publier le message", self.publier_msg, "primary").pack(anchor="w")

        self.f_maj = tk.Frame(self.corps, bg=T.CARD)
        tk.Label(self.f_maj, text="Publier une nouvelle version d'OpenDoor : le dossier choisi doit contenir "
                 "auto_clicker_gui_v3.py. Tous les utilisateurs la reçoivent automatiquement.",
                 bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), wraplength=T.px(520), justify="left").pack(anchor="w")
        self.v_ver, self.v_dos, self.v_tok = tk.StringVar(), tk.StringVar(value=core.APP_DIR), tk.StringVar()
        try:
            self.v_tok.set((core.load_license().get("admin_gh") or ""))
        except Exception:
            pass
        for titre, var, show in (("Numéro de version (ex. 1.5.0)", self.v_ver, ""),
                                 ("Dossier de la nouvelle version", self.v_dos, ""),
                                 ("Jeton GitHub (gardé sur ce PC)", self.v_tok, "•")):
            tk.Label(self.f_maj, text=titre, bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9, "bold")).pack(anchor="w", pady=(8, 0))
            lig = tk.Frame(self.f_maj, bg=T.CARD)
            lig.pack(anchor="w")
            T.champ(lig, var, width=48, show=show).pack(side="left", ipady=3)
            if var is self.v_dos:
                T.bouton(lig, "Parcourir…", self.parcourir, "ghost", small=True).pack(side="left", padx=(6, 0))
        self.b_pub = T.bouton(self.f_maj, "Publier la version", self.publier_version, "primary")
        self.b_pub.pack(anchor="w", pady=(12, 0))

        self.barre = tk.Frame(self, bg=T.BG)
        self.barre.pack(fill="x", pady=(10, 0))
        self.l_msg = tk.Label(self, text="", bg=T.BG, fg=T.MUTED, font=(T.FONT, 9), anchor="w",
                              wraplength=T.px(560), justify="left")
        self.l_msg.pack(fill="x", pady=(6, 0))
        self.onglet("comptes")

    # ---------- mises à jour ----------
    def parcourir(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=self.L.root, initialdir=self.v_dos.get() or None)
        if d:
            self.v_dos.set(d)

    def publier_version(self):
        tok = self.v_tok.get().strip()
        if not tok:
            return self.msg("Colle ton jeton GitHub (il reste sur ce PC).", T.RED)
        if not self.confirmer(f"Publier la version {self.v_ver.get().strip()} pour tous les utilisateurs ?"):
            return
        core.save_license(admin_gh=tok)
        T.activer(self.b_pub, False)
        self.msg("Publication en cours…")
        ver, dos = self.v_ver.get(), self.v_dos.get().strip()

        def travail():
            try:
                core.publier_version(tok, dos, ver, lambda m: self.L.q.put(("cb", lambda _r, m=m: self.msg(m), None)))
                res = (True, "")
            except core.LauncherError as e:
                res = (False, str(e))
            except Exception as e:
                res = (False, f"Erreur : {e}")
            self.L.q.put(("cb", self.fin_publication, res))
        import threading
        threading.Thread(target=travail, daemon=True).start()

    def fin_publication(self, res):
        T.activer(self.b_pub, True, "primary")
        if res[0]:
            self.msg("Version publiée ✔ — les utilisateurs la reçoivent à leur prochain lancement "
                     "(compter ~5 minutes de délai GitHub).", T.GREEN)
        else:
            self.msg(res[1], T.RED)

    # ---------- utilitaires ----------
    def msg(self, texte, couleur=None):
        self.l_msg.config(text=texte, fg=couleur or T.MUTED)

    def appel(self, chemin, corps=None, apres=None):
        def cb(res):
            if not res.get("ok"):
                return self.msg(res.get("message", "Erreur."), T.RED)
            if apres:
                apres(res)
        self.L.requete(chemin, corps or {}, cb, admin=True)

    def onglet(self, nom):
        self.tab = nom
        for cle, b in self.b_tabs.items():
            T.style_bouton(b, "primary" if cle == nom else "ghost")
        for w in self.barre.winfo_children():
            w.destroy()
        self.liste.pack_forget()
        self.f_msg.pack_forget()
        self.f_maj.pack_forget()
        for sb in self.corps.pack_slaves():
            if isinstance(sb, tk.Scrollbar):
                sb.pack_forget()
        if nom == "maj":
            self.f_maj.pack(fill="both", expand=True)
            return self.msg(f"Version installée sur ce PC : {core.installed_version()}")
        if nom == "message":
            self.f_msg.pack(fill="both", expand=True)
            self.msg("")
            return self.actualiser()
        sb = tk.Scrollbar(self.corps, command=self.liste.yview)
        self.liste.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.liste.pack(fill="both", expand=True)
        if nom == "comptes":
            actions = [("Mot de passe temporaire", self.reset, "ghost"), ("Suspendre / Réactiver", self.ban, "ghost"),
                       ("Débloquer le PC", self.unbind, "ghost"), ("Admin on/off", self.role, "ghost"),
                       ("Supprimer", self.supprimer, "danger")]
        else:
            actions = [("＋ Nouvelle clé", self.nouvelle_cle, "primary"), ("Copier", self.copier_cle, "ghost"),
                       ("Couper / Réactiver", self.couper, "ghost"), ("Supprimer", self.suppr_cle, "danger")]
        for texte, cmd, genre in actions:
            T.bouton(self.barre, texte, cmd, genre, small=True).pack(side="left", padx=(0, 6))
        self.actualiser()

    def actualiser(self):
        self.msg("Chargement…")
        if self.tab == "comptes":
            self.appel("/admin/users", apres=self.afficher_comptes)
        elif self.tab == "cles":
            self.appel("/admin/keys", apres=self.afficher_cles)
        else:
            self.msg("")

    def garder_message(self, rafraichir):
        texte, col = self.l_msg.cget("text"), self.l_msg.cget("fg")
        rafraichir(lambda r: (self.afficher_comptes(r) if self.tab == "comptes" else self.afficher_cles(r),
                              self.msg(texte, col)))

    def rafraichir_en_gardant_message(self):
        chemin = "/admin/users" if self.tab == "comptes" else "/admin/keys"
        texte, col = self.l_msg.cget("text"), self.l_msg.cget("fg")
        f = self.afficher_comptes if self.tab == "comptes" else self.afficher_cles
        self.appel(chemin, apres=lambda r: (f(r), self.msg(texte, col)))

    def confirmer(self, texte):
        from tkinter import messagebox
        return messagebox.askyesno("OpenDoor", texte, parent=self.L.root)

    # ---------- comptes ----------
    def afficher_comptes(self, res):
        self.users = sorted(res["users"], key=lambda u: u["name"].lower())
        self.liste.delete(0, "end")
        for u in self.users:
            etat = "SUSPENDU" if u["banned"] else "actif"
            role = "ADMIN" if u.get("role") == "admin" else "     "
            lic = "clé ✔" if u.get("licensed") else "sans clé"
            extra = "  [mdp à changer]" if u.get("must_change") else ""
            self.liste.insert("end", f"{u['name']:<16} {role} {etat:<9} {lic:<8} vu {_date(u['last'])}{extra}")
        self.msg(f"{len(self.users)} compte(s).")

    def choisi_compte(self):
        sel = self.liste.curselection()
        if self.tab != "comptes" or not sel or sel[0] >= len(self.users):
            self.msg("Clique d'abord sur un compte dans la liste.", T.AMBER)
            return None
        return self.users[sel[0]]

    def action_compte(self, u, chemin, ok_texte):
        self.appel(chemin, {"username": u["name"]},
                   lambda r: (self.msg(ok_texte, T.GREEN), self.rafraichir_en_gardant_message()))

    def reset(self):
        u = self.choisi_compte()
        if not u:
            return

        def fini(r):
            tmp = r["temp_password"]
            try:
                self.L.root.clipboard_clear()
                self.L.root.clipboard_append(tmp)
            except Exception:
                pass
            self.msg(f"Mot de passe temporaire de {u['name']} : {tmp}   (copié — donne-le lui, il en choisira un nouveau)", T.GREEN)
            self.rafraichir_en_gardant_message()
        self.appel("/admin/reset", {"username": u["name"]}, fini)

    def ban(self):
        u = self.choisi_compte()
        if u:
            self.action_compte(u, "/admin/unban" if u["banned"] else "/admin/ban",
                               f"{u['name']} réactivé." if u["banned"] else f"{u['name']} suspendu.")

    def unbind(self):
        u = self.choisi_compte()
        if u:
            self.action_compte(u, "/admin/unbind", f"PC de {u['name']} débloqué : le prochain PC utilisé sera lié.")

    def role(self):
        u = self.choisi_compte()
        if u:
            est = u.get("role") == "admin"
            self.action_compte(u, "/admin/demote" if est else "/admin/promote",
                               f"{u['name']} n'est plus admin." if est else f"{u['name']} est maintenant admin.")

    def supprimer(self):
        u = self.choisi_compte()
        if u and self.confirmer(f"Supprimer le compte « {u['name']} » ?\nSa clé redeviendra libre."):
            self.action_compte(u, "/admin/delete", f"{u['name']} supprimé.")

    # ---------- clés ----------
    def afficher_cles(self, res):
        self.keys = sorted(res["keys"], key=lambda k: (k.get("name") or "").lower())
        self.liste.delete(0, "end")
        for k in self.keys:
            etat = "active" if k["active"] else "COUPÉE"
            cle = k.get("key") or "(ancienne clé)"
            self.liste.insert("end", f"{(k.get('name') or '—'):<14} {cle:<20} {etat:<7} exp {k.get('expires') or '—':<10} "
                                     f"{k.get('user') or 'libre'}")
        self.msg(f"{len(self.keys)} clé(s).")

    def choisie_cle(self):
        sel = self.liste.curselection()
        if self.tab != "cles" or not sel or sel[0] >= len(self.keys):
            self.msg("Clique d'abord sur une clé dans la liste.", T.AMBER)
            return None
        return self.keys[sel[0]]

    def nouvelle_cle(self):
        d = tk.Toplevel(self.L.root)
        d.title("Nouvelle clé")
        d.configure(bg=T.BG)
        d.transient(self.L.root)
        f = tk.Frame(d, bg=T.BG, padx=18, pady=14)
        f.pack()
        v_nom, v_j = tk.StringVar(), tk.StringVar()
        for titre, var in (("Pour qui ? (nom de l'ami)", v_nom), ("Durée en jours (vide = sans limite)", v_j)):
            tk.Label(f, text=titre, bg=T.BG, fg=T.TEXT, font=(T.FONT, 10)).pack(anchor="w", pady=(6, 0))
            T.champ(f, var, width=32).pack(anchor="w")

        def creer():
            d.destroy()

            def fini(r):
                try:
                    self.L.root.clipboard_clear()
                    self.L.root.clipboard_append(r["key"])
                except Exception:
                    pass
                self.msg(f"Clé pour {r['name']} : {r['key']}   (copiée dans le presse-papiers)", T.GREEN)
                self.rafraichir_en_gardant_message()
            self.appel("/admin/key/new", {"name": v_nom.get().strip(), "days": v_j.get().strip()}, fini)
        T.bouton(f, "Créer la clé", creer, "primary").pack(fill="x", pady=(12, 0))

    def copier_cle(self):
        k = self.choisie_cle()
        if not k:
            return
        if not k.get("key"):
            return self.msg("Cette clé vient de l'ancien système : elle n'est pas lisible ici (seulement coupable).", T.AMBER)
        self.L.root.clipboard_clear()
        self.L.root.clipboard_append(k["key"])
        self.msg(f"Clé copiée : {k['key']}", T.GREEN)

    def couper(self):
        k = self.choisie_cle()
        if k:
            self.appel("/admin/key/set", {"hash": k["hash"], "active": not k["active"]},
                       lambda r: (self.msg("Clé réactivée." if not k["active"] else "Clé coupée : le compte lié perd sa licence.", T.GREEN),
                                  self.rafraichir_en_gardant_message()))

    def suppr_cle(self):
        k = self.choisie_cle()
        if k and self.confirmer(f"Supprimer la clé de « {k.get('name') or '?'} » ?"):
            self.appel("/admin/key/delete", {"hash": k["hash"]},
                       lambda r: (self.msg("Clé supprimée.", T.GREEN), self.rafraichir_en_gardant_message()))

    # ---------- message ----------
    def publier_msg(self):
        self.appel("/admin/message", {"text": self.v_msg.get().strip()},
                   lambda r: self.msg("Message publié." if self.v_msg.get().strip() else "Message effacé.", T.GREEN))
