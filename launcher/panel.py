"""
OpenDoor - Panneau d'administration (réservé aux comptes admin).
Ouvert depuis le launcher : gestion des comptes et des clés d'accès.
Toutes les actions passent par le serveur, qui revérifie à chaque fois que le compte est bien admin.
"""
import queue
import threading
import tkinter as tk

import core

BG, CARD, CARD2, BORDER = "#12141a", "#1c1f29", "#262a37", "#343a4d"
TEXT, MUTED = "#e8eaf0", "#8a91a5"
ACCENT, GREEN, RED, ORANGE = "#5b8cff", "#2ecc71", "#ff5c5c", "#ffb347"
FONT = "Segoe UI"


def _date(iso):
    return (iso or "")[:16].replace("T", " ") or "—"


class Panel:
    def __init__(self, root, auth_url, account):
        self.root, self.auth_url, self.account = root, auth_url, account
        self.users, self.keys = [], []
        self.tab = "comptes"
        self.win = tk.Toplevel(root)
        self.win.title("OpenDoor — Administration")
        self.win.configure(bg=BG)
        ico = core.asset("OpenDoor.ico")
        if ico:
            try:
                self.win.iconbitmap(ico)
            except Exception:
                pass
        self.win.geometry("760x520")
        self.q = queue.Queue()

        haut = tk.Frame(self.win, bg=BG, padx=14, pady=10)
        haut.pack(fill="x")
        tk.Label(haut, text="Administration", bg=BG, fg=TEXT, font=(FONT, 15, "bold")).pack(side="left")
        self.b_c = self.bouton(haut, "Comptes", lambda: self.onglet("comptes"), ACCENT, "white", "#7aa2ff")
        self.b_c.pack(side="left", padx=(18, 4))
        self.b_k = self.bouton(haut, "Clés d'accès", lambda: self.onglet("cles"), CARD2, TEXT, BORDER)
        self.b_k.pack(side="left")
        self.b_r = self.bouton(haut, "↻ Actualiser", self.actualiser, CARD2, TEXT, BORDER)
        self.b_r.pack(side="right")

        corps = tk.Frame(self.win, bg=CARD, padx=10, pady=10)
        corps.pack(fill="both", expand=True, padx=14)
        self.liste = tk.Listbox(corps, bg=CARD2, fg=TEXT, selectbackground=ACCENT, selectforeground="white",
                                relief="flat", font=("Consolas", 10), activestyle="none",
                                highlightthickness=0, exportselection=False)
        sb = tk.Scrollbar(corps, command=self.liste.yview)
        self.liste.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.liste.pack(fill="both", expand=True)

        self.barre = tk.Frame(self.win, bg=BG, padx=14, pady=10)
        self.barre.pack(fill="x")
        self.l_msg = tk.Label(self.win, text="", bg=BG, fg=MUTED, font=(FONT, 9), anchor="w",
                              wraplength=720, justify="left", padx=14)
        self.l_msg.pack(fill="x", pady=(0, 10))
        self.onglet("comptes")
        self.poll()

    def poll(self):
        try:
            while True:
                res, apres = self.q.get_nowait()
                self.fin_appel(res, apres)
        except queue.Empty:
            pass
        try:
            self.win.after(120, self.poll)
        except Exception:
            pass

    # ---------- composants ----------
    def bouton(self, parent, texte, cmd, bg, fg, hover, pad=(12, 6)):
        b = tk.Button(parent, text=texte, command=cmd, bg=bg, fg=fg, activebackground=hover,
                      activeforeground=fg, relief="flat", bd=0, padx=pad[0], pady=pad[1],
                      cursor="hand2", font=(FONT, 9, "bold"))
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        return b

    def msg(self, texte, couleur=MUTED):
        self.l_msg.config(text=texte, fg=couleur)

    def onglet(self, nom):
        self.tab = nom
        self.b_c.config(bg=ACCENT if nom == "comptes" else CARD2, fg="white" if nom == "comptes" else TEXT)
        self.b_k.config(bg=ACCENT if nom == "cles" else CARD2, fg="white" if nom == "cles" else TEXT)
        for w in self.barre.winfo_children():
            w.destroy()
        if nom == "comptes":
            actions = [("Réinitialiser le mot de passe", self.reset, CARD2), ("Suspendre / Réactiver", self.ban, CARD2),
                       ("Débloquer le PC", self.unbind, CARD2), ("Passer admin / Retirer", self.role, CARD2),
                       ("Supprimer", self.supprimer, "#5a2330")]
        else:
            actions = [("＋ Nouvelle clé", self.nouvelle_cle, GREEN), ("Copier la clé", self.copier_cle, CARD2),
                       ("Couper / Réactiver", self.couper, CARD2), ("Supprimer", self.suppr_cle, "#5a2330")]
        for texte, cmd, bg in actions:
            b = self.bouton(self.barre, texte, cmd, bg, "#08210f" if bg == GREEN else TEXT, BORDER)
            b.pack(side="left", padx=(0, 6))
        self.actualiser()

    # ---------- réseau ----------
    def appel(self, chemin, corps=None, apres=None):
        corps = dict(corps or {})
        corps["auth"] = {"username": self.account.get("username", ""), "token": self.account.get("token", "")}

        def travail():
            res = core.auth_call(self.auth_url, chemin, corps)
            self.q.put((res, apres))
        threading.Thread(target=travail, daemon=True).start()

    def fin_appel(self, res, apres):
        if not res.get("ok"):
            self.msg(res.get("message", "Erreur."), RED)
            return
        if apres:
            apres(res)

    def actualiser(self):
        self.msg("Chargement…")
        if self.tab == "comptes":
            self.appel("/admin/users", apres=self.afficher_comptes)
        else:
            self.appel("/admin/keys", apres=self.afficher_cles)

    # ---------- comptes ----------
    def afficher_comptes(self, res):
        self.users = sorted(res["users"], key=lambda u: u["name"].lower())
        self.liste.delete(0, "end")
        for u in self.users:
            etat = "SUSPENDU" if u["banned"] else "actif"
            role = "ADMIN" if u.get("role") == "admin" else "     "
            extra = "  [mdp à changer]" if u.get("must_change") else ""
            self.liste.insert("end", f"{u['name']:<18} {role} {etat:<9} PC {u['hwid'] or '—':<19} vu {_date(u['last'])}{extra}")
        self.msg(f"{len(self.users)} compte(s).")

    def choisi_compte(self):
        sel = self.liste.curselection()
        if self.tab != "comptes" or not sel or sel[0] >= len(self.users):
            self.msg("Clique d'abord sur un compte dans la liste.", ORANGE)
            return None
        return self.users[sel[0]]

    def action_compte(self, u, chemin, ok_texte):
        self.appel(chemin, {"username": u["name"]}, lambda r: (self.msg(ok_texte, GREEN), self.actualiser()))

    def reset(self):
        u = self.choisi_compte()
        if not u:
            return

        def fini(r):
            tmp = r["temp_password"]
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(tmp)
            except Exception:
                pass
            self.msg(f"Mot de passe temporaire de {u['name']} : {tmp}   (copié — donne-le lui, il devra en choisir un nouveau)", GREEN)
            self.actualiser_sans_message()
        self.appel("/admin/reset", {"username": u["name"]}, fini)

    def actualiser_sans_message(self):
        texte = self.l_msg.cget("text")
        col = self.l_msg.cget("fg")
        self.appel("/admin/users", apres=lambda r: (self.afficher_comptes(r), self.msg(texte, col)))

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

    def confirmer(self, texte):
        from tkinter import messagebox
        return messagebox.askyesno("OpenDoor", texte, parent=self.win)

    # ---------- clés ----------
    def afficher_cles(self, res):
        self.keys = sorted(res["keys"], key=lambda k: (k.get("name") or "").lower())
        self.liste.delete(0, "end")
        for k in self.keys:
            etat = "active" if k["active"] else "COUPÉE"
            cle = k.get("key") or "(ancienne clé)"
            self.liste.insert("end", f"{(k.get('name') or '—'):<16} {cle:<21} {etat:<7} exp {k.get('expires') or '—':<11} "
                                     f"compte : {k.get('user') or 'libre'}")
        self.msg(f"{len(self.keys)} clé(s).")

    def choisie_cle(self):
        sel = self.liste.curselection()
        if self.tab != "cles" or not sel or sel[0] >= len(self.keys):
            self.msg("Clique d'abord sur une clé dans la liste.", ORANGE)
            return None
        return self.keys[sel[0]]

    def nouvelle_cle(self):
        d = tk.Toplevel(self.win)
        d.title("Nouvelle clé")
        d.configure(bg=BG)
        d.transient(self.win)
        f = tk.Frame(d, bg=BG, padx=18, pady=14)
        f.pack()
        v_nom, v_j = tk.StringVar(), tk.StringVar()
        for titre, var in (("Pour qui ? (nom de l'ami)", v_nom), ("Durée en jours (vide = sans limite)", v_j)):
            tk.Label(f, text=titre, bg=BG, fg=TEXT, font=(FONT, 10)).pack(anchor="w", pady=(6, 0))
            tk.Entry(f, textvariable=var, width=32, bg=CARD2, fg=TEXT, insertbackground=TEXT, relief="flat",
                     font=(FONT, 11)).pack(anchor="w", ipady=3)

        def creer():
            d.destroy()

            def fini(r):
                try:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(r["key"])
                except Exception:
                    pass
                self.msg(f"Clé pour {r['name']} : {r['key']}   (copiée dans le presse-papiers)", GREEN)
                self.actualiser_sans_message_cles()
            self.appel("/admin/key/new", {"name": v_nom.get().strip(), "days": v_j.get().strip()}, fini)
        self.bouton(f, "Créer la clé", creer, GREEN, "#08210f", "#52e08a").pack(fill="x", pady=(12, 0))

    def actualiser_sans_message_cles(self):
        texte = self.l_msg.cget("text")
        col = self.l_msg.cget("fg")
        self.appel("/admin/keys", apres=lambda r: (self.afficher_cles(r), self.msg(texte, col)))

    def copier_cle(self):
        k = self.choisie_cle()
        if not k:
            return
        if not k.get("key"):
            return self.msg("Cette clé vient de l'ancien système : elle n'est pas lisible ici (seulement coupable).", ORANGE)
        self.root.clipboard_clear()
        self.root.clipboard_append(k["key"])
        self.msg(f"Clé copiée : {k['key']}", GREEN)

    def couper(self):
        k = self.choisie_cle()
        if k:
            self.appel("/admin/key/set", {"hash": k["hash"], "active": not k["active"]},
                       lambda r: (self.msg("Clé réactivée." if not k["active"] else "Clé coupée : le compte lié est refusé.", GREEN),
                                  self.actualiser_sans_message_cles()))

    def suppr_cle(self):
        k = self.choisie_cle()
        if k and self.confirmer(f"Supprimer la clé de « {k.get('name') or '?'} » ?"):
            self.appel("/admin/key/delete", {"hash": k["hash"]},
                       lambda r: (self.msg("Clé supprimée.", GREEN), self.actualiser_sans_message_cles()))
