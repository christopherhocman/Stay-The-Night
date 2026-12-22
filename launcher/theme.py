"""OpenDoor - thème visuel du launcher (style « Lanterne » : nuit bleutée + ambre, touche violette de la porte)."""
import tkinter as tk

BG, SIDE, CARD, CARD2, BORDER = "#0d1020", "#090b18", "#151a30", "#1d2340", "#2a3158"
TEXT, MUTED = "#eceffd", "#8b94b8"
AMBER, AMBER_D, VIOLET = "#ffb84d", "#e39b2e", "#8b6cff"
GREEN, RED = "#4ade80", "#ff6b6b"
FONT = "Segoe UI"
K = 1.0                      # échelle d'affichage Windows (1.0 = 100 %)


def px(n):
    return int(round(n * K))

GENRES = {   # fond, texte, survol
    "primary": (AMBER, "#1a1204", "#ffcb7a"),
    "ghost": (CARD2, TEXT, BORDER),
    "danger": ("#3a1c28", "#ff9aa5", "#54263a"),
    "green": (GREEN, "#06210f", "#7cf0a6"),
}


def style_bouton(b, genre):
    bg, fg, hover = GENRES[genre]
    b._genre = genre
    b.config(bg=bg, fg=fg, activebackground=hover, activeforeground=fg)


def bouton(parent, texte, cmd, genre="primary", small=False, big=False):
    bg, fg, hover = GENRES[genre]
    pad = (10, 5) if small else ((24, 13) if big else (16, 8))
    taille = 9 if small else (13 if big else 10)
    b = tk.Button(parent, text=texte, command=cmd, bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
                  relief="flat", bd=0, padx=pad[0], pady=pad[1], cursor="hand2",
                  font=(FONT, taille, "bold"), disabledforeground=MUTED)
    b._genre = genre
    b.bind("<Enter>", lambda e: b["state"] != "disabled" and b.config(bg=GENRES[b._genre][2]))
    b.bind("<Leave>", lambda e: b["state"] != "disabled" and b.config(bg=GENRES[b._genre][0]))
    return b


def activer(b, oui, genre=None):
    """Active/désactive un bouton avec le bon style."""
    if oui:
        b.config(state="normal")
        style_bouton(b, genre or b._genre)
    else:
        b.config(state="disabled", bg=CARD2, fg=MUTED)


def carte(parent, pad=16, bg=CARD):
    return tk.Frame(parent, bg=bg, padx=pad, pady=pad, highlightthickness=1, highlightbackground=BORDER)


def champ(parent, var, width=30, show="", mono=False):
    return tk.Entry(parent, textvariable=var, width=width, show=show, bg=CARD2, fg=TEXT, insertbackground=TEXT,
                    relief="flat", font=("Consolas", 12) if mono else (FONT, 11), highlightthickness=1,
                    highlightbackground=BORDER, highlightcolor=AMBER)


class Interrupteur(tk.Canvas):
    """Petit interrupteur on/off (style iOS)."""
    def __init__(self, parent, variable, command=None, bg=CARD):
        super().__init__(parent, width=px(44), height=px(24), bg=bg, highlightthickness=0, cursor="hand2")
        self.var, self.command = variable, command
        self.bind("<Button-1>", self.basculer)
        self.var.trace_add("write", lambda *a: self.dessiner())   # plusieurs interrupteurs sur la même option
        self.dessiner()

    def basculer(self, _e=None):
        self.var.set(not self.var.get())
        self.dessiner()
        if self.command:
            self.command()

    def dessiner(self):
        self.delete("all")
        on = bool(self.var.get())
        col = AMBER if on else BORDER
        self.create_oval(0, 0, 24, 24, fill=col, outline=col)
        self.create_oval(20, 0, 44, 24, fill=col, outline=col)
        self.create_rectangle(12, 0, 32, 24, fill=col, outline=col)
        x = 24 if on else 2
        self.create_oval(x, 2, x + 20, 22, fill="#1a1204" if on else TEXT, outline="")
        if K != 1.0:
            self.scale("all", 0, 0, K, K)
