"""
Logique du launcher OpenDoor (sans interface) :
licence, mises à jour, Python, environnement isolé, bibliothèques, Tesseract, lancement.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile
from datetime import date

LAUNCHER_VERSION = "1.1.0"
APP_NAME = "AutoAccept"
IS_WIN = os.name == "nt"
FROZEN = getattr(sys, "frozen", False)      # True quand on tourne dans OpenDoor.exe
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0

DATA_DIR = os.environ.get("AUTOACCEPT_HOME") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), APP_NAME)
APP_DIR = os.path.join(DATA_DIR, "app")          # code de l'appli (remplacé à chaque mise à jour)
USER_DIR = os.path.join(DATA_DIR, "data")        # config.json, zones... (jamais effacé)
VENV_DIR = os.path.join(DATA_DIR, "venv")        # environnement Python isolé
LICENSE_FILE = os.path.join(DATA_DIR, "license.json")
STATE_FILE = os.path.join(DATA_DIR, "state.json")

GRACE_DAYS = 7                                    # utilisation hors ligne tolérée
DEFAULT_ENTRY = "auto_clicker_gui_v3.py"
DEFAULT_REQUIREMENTS = ["mss", "numpy", "pillow", "pydirectinput", "pynput", "pytesseract"]
PLACEHOLDER = "TON-PSEUDO"


class LauncherError(Exception):
    def __init__(self, message, relogin=False):
        super().__init__(message)
        self.relogin = relogin


# ---------------------- Fichiers de configuration ----------------------
def launcher_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def bundle_dir():
    """Dossier des fichiers embarqués dans le .exe (appli d'origine, adresse du manifeste)."""
    if FROZEN:
        return getattr(sys, "_MEIPASS", launcher_dir())
    return launcher_dir()


def asset(name):
    """Chemin d'un fichier embarqué (icône, logo)."""
    for base in (bundle_dir(), launcher_dir()):
        p = os.path.join(base, name)
        if os.path.exists(p):
            return p
    return ""


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def load_launcher_config():
    cfg = {"manifest_url": f"https://raw.githubusercontent.com/{PLACEHOLDER}/TON-REPO/main/manifest.json"}
    cfg.update(_read_json(os.path.join(bundle_dir(), "launcher_config.json"), {}))
    cfg.update(_read_json(os.path.join(launcher_dir(), "launcher_config.json"), {}))   # le fichier à côté du .exe a la priorité
    return cfg


def load_license():
    return _read_json(LICENSE_FILE, {})


def save_license(**fields):
    data = load_license()
    data.update(fields)
    _write_json(LICENSE_FILE, data)


def load_state():
    return _read_json(STATE_FILE, {})


def save_state(**fields):
    data = load_state()
    data.update(fields)
    _write_json(STATE_FILE, data)


# ---------------------- Licence ----------------------
def machine_id():
    """Identifiant de ce PC (court, à communiquer à l'administrateur pour lier une clé)."""
    raw = ""
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                raw = winreg.QueryValueEx(k, "MachineGuid")[0]
        except Exception:
            raw = ""
    if not raw:
        raw = f"{uuid.getnode()}-{os.environ.get('COMPUTERNAME', '')}"
    h = hashlib.sha256(("AAID:" + raw).encode()).hexdigest().upper()[:16]
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def hash_key(key):
    norm = re.sub(r"[^A-Z0-9]", "", (key or "").upper())
    return hashlib.sha256(("AA1:" + norm).encode()).hexdigest()


def check_license(manifest, key, mid):
    """Retourne (ok, message, nom)."""
    entry = (manifest.get("keys") or {}).get(hash_key(key))
    if not entry:
        return False, "Clé invalide.", ""
    if not entry.get("active", True):
        return False, "Cette clé a été désactivée.", ""
    exp = entry.get("expires")
    if exp and date.today().isoformat() > exp:
        return False, f"Cette clé a expiré le {exp}.", ""
    bound = (entry.get("hwid") or "").strip().upper()
    if bound and bound != mid.upper():
        return False, "Cette clé est liée à un autre PC.", ""
    return True, "ok", entry.get("name", "")


# ---------------------- Réseau ----------------------
def _as_url(url):
    if re.match(r"^(https?|file)://", url, re.I):
        return url
    return "file:///" + os.path.abspath(url).replace("\\", "/").lstrip("/")


def _open(url):
    req = urllib.request.Request(_as_url(url), headers={
        "User-Agent": f"AutoAcceptLauncher/{LAUNCHER_VERSION}", "Cache-Control": "no-cache"})
    return urllib.request.urlopen(req, timeout=20)


def fetch_manifest(url):
    with _open(url) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def auth_call(base, path, body, timeout=20):
    """Appelle le serveur de comptes. Retourne toujours un dict ; 'reseau': True si injoignable."""
    import urllib.error
    try:
        req = urllib.request.Request(
            base.rstrip("/") + path, data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "User-Agent": f"OpenDoor/{LAUNCHER_VERSION}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "message": f"Erreur du serveur ({e.code})."}
    except Exception as e:
        return {"ok": False, "reseau": True, "message": f"Serveur de comptes injoignable ({e})."}


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")) or (0,)


# ---------------------- Application (code) ----------------------
def installed_version():
    try:
        with open(os.path.join(APP_DIR, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def seed_bundled_app():
    """Première utilisation : copie l'appli livrée avec le launcher (fonctionne sans internet)."""
    bundled = os.path.join(bundle_dir(), "app")
    if not os.path.isdir(bundled):
        return
    if not os.path.isdir(APP_DIR):
        shutil.copytree(bundled, APP_DIR)
        return
    try:    # l'appli embarquée est plus récente que celle installée : on la remplace
        with open(os.path.join(bundled, "VERSION"), encoding="utf-8") as f:
            neuve = f.read().strip()
        if version_tuple(neuve) > version_tuple(installed_version()):
            shutil.copytree(bundled, APP_DIR, dirs_exist_ok=True)
    except Exception:
        pass


def download_and_install(manifest, progress, log):
    url = manifest.get("download_url", "")
    if not url:
        raise LauncherError("Le manifeste ne contient pas d'adresse de téléchargement.")
    os.makedirs(DATA_DIR, exist_ok=True)
    zip_path = os.path.join(DATA_DIR, "update.zip")
    h = hashlib.sha256()
    with _open(url) as r, open(zip_path, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if total:
                progress(done / total)
    expected = (manifest.get("sha256") or "").lower()
    if expected and h.hexdigest() != expected:
        os.remove(zip_path)
        raise LauncherError("Le fichier téléchargé est corrompu (empreinte incorrecte). Réessaie.")

    new_dir = APP_DIR + ".new"
    old_dir = APP_DIR + ".old"
    for d in (new_dir, old_dir):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(new_dir)
    base = os.path.realpath(new_dir)
    with zipfile.ZipFile(zip_path) as z:
        for member in z.infolist():
            target = os.path.realpath(os.path.join(new_dir, member.filename))
            if target != base and not target.startswith(base + os.sep):
                raise LauncherError("Archive de mise à jour invalide.")
        z.extractall(new_dir)
    if os.path.isdir(APP_DIR):
        os.replace(APP_DIR, old_dir)
    os.replace(new_dir, APP_DIR)
    shutil.rmtree(old_dir, ignore_errors=True)
    os.remove(zip_path)
    log("Mise à jour installée.")


# ---------------------- Python, environnement, bibliothèques ----------------------
def run_stream(cmd, log, cwd=None):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", cwd=cwd,
                         creationflags=CREATE_NO_WINDOW)
    for line in p.stdout:
        line = line.strip()
        if len(line) > 3 and "█" not in line and "▒" not in line:
            log(line[:150])
    return p.wait()


def _probe(cmd):
    code = "import sys, tkinter; assert sys.version_info >= (3, 9); print(sys.executable)"
    try:
        r = subprocess.run(cmd + ["-c", code], capture_output=True, text=True, timeout=25,
                           creationflags=CREATE_NO_WINDOW)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[-1]
    except Exception:
        pass
    return None


def find_python():
    candidates = []
    if not getattr(sys, "frozen", False):
        exe = sys.executable
        if os.path.basename(exe).lower() == "pythonw.exe":   # lancé sans console
            exe = os.path.join(os.path.dirname(exe), "python.exe")
        candidates.append([exe])
    candidates += [["py", "-3"], ["python"], ["python3"]]
    roots = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python"),
             os.environ.get("ProgramFiles", "")]
    for root in roots:
        if root and os.path.isdir(root):
            for d in sorted(os.listdir(root), reverse=True):
                exe = os.path.join(root, d, "python.exe")
                if d.lower().startswith("python") and os.path.exists(exe):
                    candidates.append([exe])
    for c in candidates:
        found = _probe(c)
        if found:
            return found
    return None


def venv_python(windowed=False):
    sub = "Scripts" if IS_WIN else "bin"
    name = ("pythonw.exe" if windowed else "python.exe") if IS_WIN else "python"
    return os.path.join(VENV_DIR, sub, name)


def venv_ok():
    p = venv_python()
    if not os.path.exists(p):
        return False
    try:
        return subprocess.run([p, "-c", "import sys"], capture_output=True, timeout=25,
                              creationflags=CREATE_NO_WINDOW).returncode == 0
    except Exception:
        return False


def ensure_libs(base_python, requirements, log):
    if not venv_ok():
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        log("Création de l'environnement isolé…")
        if run_stream([base_python, "-m", "venv", VENV_DIR], log) != 0:
            raise LauncherError("Impossible de créer l'environnement Python.")
        save_state(reqs="")
    signature = hashlib.sha256("|".join(sorted(requirements)).encode()).hexdigest()
    if load_state().get("reqs") == signature:
        return False
    log("Installation des bibliothèques (1 à 3 minutes la première fois)…")
    cmd = [venv_python(), "-m", "pip", "install", "--disable-pip-version-check"] + list(requirements)
    if run_stream(cmd, log) != 0:
        raise LauncherError("L'installation des bibliothèques a échoué (internet coupé ?).")
    save_state(reqs=signature)
    return True


# ---------------------- Tesseract ----------------------
def tesseract_installed():
    paths = [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
             r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]
    return any(os.path.exists(p) for p in paths) or shutil.which("tesseract") is not None


def winget_install(package_id, log):
    if not shutil.which("winget"):
        return False
    run_stream(["winget", "install", "-e", "--id", package_id, "--silent",
                "--accept-package-agreements", "--accept-source-agreements"], log)
    return True


# ---------------------- Lancement ----------------------
def launch_app(entry, admin=False, name=""):
    script = os.path.join(APP_DIR, entry)
    if not os.path.exists(script):
        raise LauncherError(f"Fichier de l'appli introuvable : {entry}")
    os.makedirs(USER_DIR, exist_ok=True)
    try:    # nom affiché dans l'appli
        _write_json(os.path.join(USER_DIR, "profil.json"), {"nom": name})
    except Exception:
        pass
    if FROZEN:
        prog, args = sys.executable, ["--run-app", script]
    else:
        prog = venv_python(windowed=True)
        if not os.path.exists(prog):
            prog = venv_python()
        args = [script]
    if admin and IS_WIN:
        import ctypes
        r = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", prog, " ".join(f'"{a}"' for a in args), USER_DIR, 1)
        if r <= 32:
            raise LauncherError("Le lancement en administrateur a été refusé.")
        return
    log_file = open(os.path.join(USER_DIR, "app.log"), "a", encoding="utf-8")
    subprocess.Popen([prog] + args, cwd=USER_DIR, stdout=log_file, stderr=log_file,
                     creationflags=CREATE_NO_WINDOW)


# ---------------------- Enchaînement complet ----------------------
STEPS = ["Licence", "Mise à jour", "Python", "Bibliothèques", "Tesseract OCR"]


def run_pipeline(key, cfg, report, log, progress, display_name="", server_checked=False):
    """report(index, état, message) avec état dans run / ok / warn / err. Retourne un contexte."""
    ctx = {"entry": DEFAULT_ENTRY, "name": "", "message": "", "offline": False}
    os.makedirs(DATA_DIR, exist_ok=True)

    # 1) Licence
    report(0, "run", "Vérification de la clé…")
    url = cfg.get("manifest_url", "")
    if not url or PLACEHOLDER in url:
        raise LauncherError("Adresse du manifeste non configurée (voir launcher_config.json).")
    mid = machine_id()
    lic = load_license()
    manifest = None
    try:
        manifest = fetch_manifest(url)
    except Exception as e:
        recent = lic.get("key") == key and time.time() - lic.get("last_ok", 0) < GRACE_DAYS * 86400
        if not recent:
            raise LauncherError(f"Impossible de joindre le serveur de licences ({e}).")
        ctx["offline"] = True
        ctx["name"] = lic.get("name", "")
    if manifest is not None and server_checked:   # clé déjà validée par le serveur de comptes
        save_license(key=key, last_ok=time.time())
        ctx["message"] = manifest.get("message", "")
        ctx["entry"] = manifest.get("entry", DEFAULT_ENTRY)
        save_state(entry=ctx["entry"])
    elif manifest is not None:
        ok, msg, name = check_license(manifest, key, mid)
        if not ok:
            if msg == "Clé invalide.":
                n = len(manifest.get("keys") or {})
                msg += f"\n(Le serveur lu contient {n} clé(s), version {manifest.get('version', '?')} : {url})"
            raise LauncherError(msg, relogin=True)
        save_license(key=key, name=name, last_ok=time.time())
        ctx["name"] = name
        ctx["message"] = manifest.get("message", "")
        ctx["entry"] = manifest.get("entry", DEFAULT_ENTRY)
        save_state(entry=ctx["entry"])
    else:
        ctx["entry"] = load_state().get("entry", DEFAULT_ENTRY)
    if display_name:
        ctx["name"] = display_name
    who = f" {ctx['name']}" if ctx["name"] else ""
    report(0, "warn" if ctx["offline"] else "ok",
           "Mode hors ligne" if ctx["offline"] else f"Bienvenue{who}")

    # 2) Mise à jour
    report(1, "run", "Recherche de mises à jour…")
    seed_bundled_app()
    current = installed_version()
    if manifest is not None and (not current or version_tuple(manifest.get("version")) > version_tuple(current)):
        report(1, "run", f"Téléchargement de la v{manifest.get('version')}…")
        download_and_install(manifest, progress, log)
        current = installed_version()
        report(1, "ok", f"Mise à jour installée (v{current})")
    elif not os.path.isdir(APP_DIR):
        raise LauncherError("L'appli n'est pas installée et le serveur est injoignable.")
    else:
        report(1, "ok", f"À jour (v{current or '?'})")
    ctx["version"] = current
    progress(0)

    if FROZEN:      # dans OpenDoor.exe : Python et les bibliothèques sont déjà embarqués
        report(2, "ok", "Inclus dans OpenDoor.exe")
        report(3, "ok", "Inclus dans OpenDoor.exe")
    else:
        # 3) Python
        report(2, "run", "Recherche de Python…")
        py = find_python()
        if not py and IS_WIN:
            report(2, "run", "Installation de Python (une fenêtre Windows peut demander ton accord)…")
            if not winget_install("Python.Python.3.12", log):
                raise LauncherError("Python est absent et « winget » est introuvable. "
                                    "Installe Python depuis python.org (coche « Add to PATH »).")
            py = find_python()
        if not py:
            raise LauncherError("Python 3.9 ou plus est introuvable.")
        report(2, "ok", "Python prêt")

        # 4) Bibliothèques
        report(3, "run", "Vérification des bibliothèques…")
        reqs = (manifest or {}).get("requirements") or load_state().get("requirements") or DEFAULT_REQUIREMENTS
        save_state(requirements=reqs)
        installed = ensure_libs(py, reqs, log)
        report(3, "ok", "Bibliothèques installées" if installed else "Bibliothèques à jour")

    # 5) Tesseract
    report(4, "run", "Vérification de Tesseract…")
    if tesseract_installed():
        report(4, "ok", "Tesseract présent")
    elif IS_WIN:
        report(4, "run", "Installation de Tesseract (accepte la fenêtre Windows si elle apparaît)…")
        winget_install("UB-Mannheim.TesseractOCR", log)
        if tesseract_installed():
            report(4, "ok", "Tesseract installé")
        else:
            report(4, "warn", "Tesseract non installé : total gagné et reconnexion indisponibles")
    else:
        report(4, "warn", "Tesseract introuvable")
    return ctx
