"""
Point d'entrée de OpenDoor.exe (créé par Creer_OpenDoor_exe.bat).

    OpenDoor.exe                 -> launcher (clé de licence, mises à jour, Tesseract)
    OpenDoor.exe --run-app X.py  -> lance l'appli téléchargée (utilisé par le launcher)

Python et les bibliothèques sont embarqués dans le .exe : rien d'autre à installer.
"""
import os
import runpy
import sys

def _embarquer():
    """Jamais appelée : sert à PyInstaller pour embarquer tout ce que l'appli utilise."""
    import ctypes  # noqa: F401
    import datetime  # noqa: F401
    import hashlib  # noqa: F401
    import json  # noqa: F401
    import mss  # noqa: F401
    import numpy  # noqa: F401
    import PIL  # noqa: F401
    import PIL.Image  # noqa: F401
    import pydirectinput  # noqa: F401
    import pynput  # noqa: F401
    import pynput.keyboard  # noqa: F401
    import pynput.mouse  # noqa: F401
    import pytesseract  # noqa: F401
    import queue  # noqa: F401
    import random  # noqa: F401
    import shutil  # noqa: F401
    import subprocess  # noqa: F401
    import threading  # noqa: F401
    import tkinter  # noqa: F401
    import tkinter.filedialog  # noqa: F401
    import tkinter.messagebox  # noqa: F401
    import tkinter.ttk  # noqa: F401
    import traceback  # noqa: F401
    import urllib.request  # noqa: F401
    import uuid  # noqa: F401
    import winreg  # noqa: F401
    import winsound  # noqa: F401
    import zipfile  # noqa: F401


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--run-app":
        script = sys.argv[2]
        os.environ["OPENDOOR_CONFIG_DIR"] = os.getcwd()     # config.json dans le dossier de données
        sys.argv = [script]
        sys.path.insert(0, os.path.dirname(script))
        runpy.run_path(script, run_name="__main__")
    else:
        import launcher
        launcher.main()


if __name__ == "__main__":
    main()
