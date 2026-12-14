# -*- mode: python ; coding: utf-8 -*-
# Empaqueta la app en una carpeta (onedir) lista para Inno Setup.
# Uso:  pyinstaller PrimariaNezahualcoyotl.spec
# Todo va dentro del Setup.exe (deps + assets/glosario). El PC destino NO necesita pip.

import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None
ROOT = os.path.abspath(SPECPATH)
# Preferir assets dentro del proyecto; si no, la carpeta hermana ../assets
ASSETS_DIR = os.path.join(ROOT, "assets")
if not os.path.isdir(ASSETS_DIR):
    ASSETS_DIR = os.path.normpath(os.path.join(ROOT, "..", "assets"))

datas = []
binaries = []
if os.path.isdir(ASSETS_DIR):
    # Incluye logo + assets/glosario/*.pdf
    datas.append((ASSETS_DIR, "assets"))

# Ejemplo de config (el instalador/cliente creará el suyo real)
ejemplo = os.path.join(ROOT, "config_bd.ejemplo.json")
if os.path.isfile(ejemplo):
    datas.append((ejemplo, "."))

# Locales del connector (sin esto falla en otras PCs: "No localization support for language 'eng'")
try:
    datas += collect_data_files("mysql.connector")
except Exception:
    pass
try:
    import mysql.connector as _mysql_pkg
    _loc = os.path.join(os.path.dirname(_mysql_pkg.__file__), "locales")
    if os.path.isdir(_loc):
        datas.append((_loc, os.path.join("mysql", "connector", "locales")))
except Exception:
    pass

# PyMuPDF (visor del Glosario): DLL + extensiones .pyd embebidas en el instalador
try:
    binaries += collect_dynamic_libs("pymupdf")
except Exception:
    pass
try:
    import pymupdf as _pymupdf_pkg
    _pymupdf_dir = os.path.dirname(_pymupdf_pkg.__file__)
    for _name in ("_mupdf.pyd", "_extra.pyd", "mupdfcpp64.dll"):
        _path = os.path.join(_pymupdf_dir, _name)
        if os.path.isfile(_path):
            binaries.append((_path, "pymupdf"))
except Exception:
    pass

hidden = [
    "mysql.connector",
    "mysql.connector.locales",
    "mysql.connector.locales.eng",
    "mysql.connector.locales.eng.client_error",
    "mysql.connector.plugins.mysql_native_password",
    "mysql.connector.plugins.caching_sha2_password",
    "openpyxl",
    "PIL",
    "PIL.Image",
    "PIL.ImageTk",
    "PIL.ImageDraw",
    "fitz",
    "pymupdf",
    "pymupdf.mupdf",
    "pymupdf.extra",
    "pymupdf._mupdf",
    "pymupdf._extra",
    "pymupdf.utils",
    "pymupdf.table",
]
try:
    hidden += collect_submodules("mysql.connector.locales")
except Exception:
    pass
try:
    hidden += collect_submodules("pymupdf")
except Exception:
    pass
# Quitar duplicados preservando orden
_seen = set()
hiddenimports = []
for _h in hidden:
    if _h not in _seen:
        _seen.add(_h)
        hiddenimports.append(_h)

a = Analysis(
    ["proyecto.py"],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PrimariaNezahualcoyotl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # sin ventana negra de consola
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # opcional: convierte logo_sat.png a .ico y pon la ruta aquí
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="PrimariaNezahualcoyotl",
)
