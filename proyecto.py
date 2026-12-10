from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, colorchooser
import mysql.connector
from mysql.connector import Error as MySQLError, IntegrityError
from mysql.connector.conversion import MySQLConverter
import os
import sys
import csv
import io
import json
import hashlib
import shutil
from datetime import date, datetime, timedelta
import calendar
import unicodedata
import threading
import re
from time import monotonic as _monotonic

try:
    import ctypes
    if sys.platform.startswith("win"):
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

# ==========================================================
# PRIMARIA NEZAHUALCÓYOTL | PANEL DE DIRECCIÓN Y DOCENTE
# Base de datos principal en MySQL (INT y VARCHAR + JSON)
# ==========================================================

# ----------------------------------------------------------
# Conexión a MySQL (red local)
# Prioridad: variables de entorno > config_bd.json (junto al programa) > valores por defecto.
# En el equipo SERVIDOR usa host "localhost"; en los demás equipos escribe la IP del servidor
# (botón "⚙ Servidor" en la pantalla de inicio de sesión).
# ----------------------------------------------------------
_DIR_APP = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
ARCHIVO_CONFIG_BD = os.path.join(_DIR_APP, "config_bd.json")


def _leer_config_bd_archivo():
    try:
        with open(ARCHIVO_CONFIG_BD, "r", encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _puerto_valido(valor, defecto=3306):
    try:
        puerto = int(valor)
        return puerto if 1 <= puerto <= 65535 else defecto
    except (TypeError, ValueError):
        return defecto


class _ConvertidorFechaTexto(MySQLConverter):
    """Entrega las columnas DATE como texto 'AAAA-MM-DD'.

    La base ahora guarda las fechas como DATE (validación y consultas por rango),
    pero el resto del programa trabaja con fechas en texto ISO. Con este conversor
    todo sigue funcionando igual sin tocar cada pantalla.
    """

    def _DATE_to_python(self, value, dsc=None):
        if value is None:
            return None
        if isinstance(value, (bytes, bytearray)):
            value = bytes(value).decode("ascii", "ignore")
        value = str(value)
        return None if value.startswith("0000") else value

    _NEWDATE_to_python = _DATE_to_python
    # Las versiones actuales de mysql-connector buscan estos métodos en MINÚSCULAS
    # (f"_{nombre.lower()}_to_python"); sin estos alias el conversor no se usaba y las
    # columnas DATE llegaban como datetime.date en lugar de texto.
    _date_to_python = _DATE_to_python
    _newdate_to_python = _DATE_to_python


_cfg_archivo = _leer_config_bd_archivo()
MYSQL_CONFIG = {
    "host": os.environ.get("MYSQL_HOST") or _cfg_archivo.get("host") or "localhost",
    "port": _puerto_valido(os.environ.get("MYSQL_PORT") or _cfg_archivo.get("port")),
    "user": os.environ.get("MYSQL_USER") or _cfg_archivo.get("user") or "root",
    "password": os.environ.get("MYSQL_PASSWORD", _cfg_archivo.get("password", "")),
    "database": os.environ.get("MYSQL_DATABASE", "primaria_nezahualcoyotl_db"),
    "connection_timeout": 5,
    "use_pure": True,
    "converter_class": _ConvertidorFechaTexto,
}

DB_NOMBRE = "primaria_nezahualcoyotl_db"
MAX_EVIDENCIA_BYTES = 2 * 1024 * 1024  # 2 MB máximo

TEMAS = {
    "claro": {
        "BG": "#F1F5F9",
        "WHITE": "#FFFFFF",
        "NAVY": "#0B192C",
        "DARK": "#162D4D",
        "PURPLE": "#1E3A8A",
        "GOLD": "#16A34A",
        "GOLD_LIGHT": "#DCFCE7",
        "GOLD_DARK": "#15803D",
        "LAVENDER": "#DBEAFE",
        "MUTED": "#475569",
        "BORDER": "#CBD5E1",
        "BLUE_SOFT": "#EFF6FF",
        "GREEN_SOFT": "#DCFCE7",
        "YELLOW_SOFT": "#FEF08A",
        "RED_SOFT": "#FEE2E2",
        "RED": "#DC2626",
        "RED_DARK": "#991B1B",
        "TEAL": "#0284C7",
        "TEXT_NAV": "#F8FAFC",
        "TEXT_MAIN": "#0F172A",
        "TEXT_SOFT": "#0F172A",
    },
    "oscuro": {
        "BG": "#07111F",
        "WHITE": "#0F1E36",
        "NAVY": "#060D17",
        "DARK": "#162E52",
        "PURPLE": "#2563EB",
        "GOLD": "#16A34A",
        "GOLD_LIGHT": "#123828",
        "GOLD_DARK": "#15803D",
        "LAVENDER": "#172A46",
        "MUTED": "#94A3B8",
        "BORDER": "#1E3A5F",
        "BLUE_SOFT": "#132644",
        "GREEN_SOFT": "#103224",
        "YELLOW_SOFT": "#3A3509",
        "RED_SOFT": "#3B1822",
        "RED": "#DC2626",
        "RED_DARK": "#991B1B",
        "TEAL": "#38BDF8",
        "TEXT_NAV": "#F8FAFC",
        "TEXT_MAIN": "#F8FAFC",
        "TEXT_SOFT": "#F8FAFC",
    },
}

PALETAS_USUARIO = {
    "Azul marino oscuro": {
        "BG": "#07111F", "WHITE": "#0F1E36", "NAVY": "#060D17",
        "DARK": "#162E52", "PURPLE": "#2563EB", "GOLD": "#16A34A",
        "LAVENDER": "#172A46", "MUTED": "#94A3B8", "BORDER": "#1E3A5F",
        "BLUE_SOFT": "#132644", "GREEN_SOFT": "#103224",
        "YELLOW_SOFT": "#3A3509", "RED_SOFT": "#3B1822",
        "RED": "#DC2626", "RED_DARK": "#991B1B", "TEAL": "#38BDF8",
        "TEXT_NAV": "#F8FAFC", "TEXT_MAIN": "#F8FAFC", "TEXT_SOFT": "#F8FAFC",
    },
    "Institucional": {
        "BG": "#F1F5F9", "WHITE": "#FFFFFF", "NAVY": "#0B192C",
        "DARK": "#162D4D", "PURPLE": "#1E3A8A", "GOLD": "#16A34A",
        "LAVENDER": "#DBEAFE", "MUTED": "#475569", "BORDER": "#CBD5E1",
        "BLUE_SOFT": "#EFF6FF", "GREEN_SOFT": "#DCFCE7",
        "YELLOW_SOFT": "#FEF08A", "RED_SOFT": "#FEE2E2",
        "RED": "#DC2626", "RED_DARK": "#991B1B", "TEAL": "#0284C7",
        "TEXT_NAV": "#F8FAFC", "TEXT_MAIN": "#0F172A", "TEXT_SOFT": "#0F172A",
    },
    "Océano": {
        "BG": "#ECFEFF", "WHITE": "#FFFFFF", "NAVY": "#083344",
        "DARK": "#155E75", "PURPLE": "#0284C7", "GOLD": "#059669",
        "LAVENDER": "#CFFAFE", "MUTED": "#475569", "BORDER": "#A5F3FC",
        "BLUE_SOFT": "#E0F2FE", "GREEN_SOFT": "#D1FAE5",
        "YELLOW_SOFT": "#FEF08A", "RED_SOFT": "#FEE2E2",
        "RED": "#DC2626", "RED_DARK": "#991B1B", "TEAL": "#0891B2",
        "TEXT_NAV": "#F8FAFC", "TEXT_MAIN": "#0F172A", "TEXT_SOFT": "#0F172A",
    },
    "Esmeralda": {
        "BG": "#ECFDF5", "WHITE": "#FFFFFF", "NAVY": "#064E3B",
        "DARK": "#065F46", "PURPLE": "#059669", "GOLD": "#16A34A",
        "LAVENDER": "#D1FAE5", "MUTED": "#475569", "BORDER": "#A7F3D0",
        "BLUE_SOFT": "#E0F2FE", "GREEN_SOFT": "#DCFCE7",
        "YELLOW_SOFT": "#FEF08A", "RED_SOFT": "#FEE2E2",
        "RED": "#DC2626", "RED_DARK": "#991B1B", "TEAL": "#0D9488",
        "TEXT_NAV": "#F8FAFC", "TEXT_MAIN": "#0F172A", "TEXT_SOFT": "#0F172A",
    },
    "Pizarra oscura": {
        "BG": "#0B1120", "WHITE": "#111C33", "NAVY": "#070D19",
        "DARK": "#1E293B", "PURPLE": "#38BDF8", "GOLD": "#22C55E",
        "LAVENDER": "#1E293B", "MUTED": "#94A3B8", "BORDER": "#334155",
        "BLUE_SOFT": "#172554", "GREEN_SOFT": "#14532D",
        "YELLOW_SOFT": "#3A3509", "RED_SOFT": "#450A0A",
        "RED": "#EF4444", "RED_DARK": "#DC2626", "TEAL": "#38BDF8",
        "TEXT_NAV": "#F8FAFC", "TEXT_MAIN": "#F8FAFC", "TEXT_SOFT": "#F8FAFC",
    },
    "Rojo carmesí": {
        "BG": "#FEF2F2", "WHITE": "#FFFFFF", "NAVY": "#450A0A",
        "DARK": "#7F1D1D", "PURPLE": "#B91C1C", "GOLD": "#16A34A",
        "LAVENDER": "#FEE2E2", "MUTED": "#57534E", "BORDER": "#FECACA",
        "BLUE_SOFT": "#FFF1F2", "GREEN_SOFT": "#DCFCE7",
        "YELLOW_SOFT": "#FEF08A", "RED_SOFT": "#FEE2E2",
        "RED": "#DC2626", "RED_DARK": "#7F1D1D", "TEAL": "#BE123C",
        "TEXT_NAV": "#FEF2F2", "TEXT_MAIN": "#1C1917", "TEXT_SOFT": "#1C1917",
    },
    "Claro suave": {
        "BG": "#E2E8F0", "WHITE": "#F8FAFC", "NAVY": "#0B192C",
        "DARK": "#162D4D", "PURPLE": "#1E3A8A", "GOLD": "#16A34A",
        "LAVENDER": "#CBD5E1", "MUTED": "#475569", "BORDER": "#94A3B8",
        "BLUE_SOFT": "#EFF6FF", "GREEN_SOFT": "#DCFCE7",
        "YELLOW_SOFT": "#FEF08A", "RED_SOFT": "#FEE2E2",
        "RED": "#DC2626", "RED_DARK": "#991B1B", "TEAL": "#0284C7",
        "TEXT_NAV": "#F8FAFC", "TEXT_MAIN": "#0F172A", "TEXT_SOFT": "#0F172A",
    },
}

MESES_ES = [
    "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]

DIAS_ES = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

UMBRAL_FALTAS = 3

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    try:
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        BASE_DIR = os.getcwd()

EVIDENCIAS_DIR = os.path.join(BASE_DIR, "evidencias_justificantes")
ARCHIVO_CAMPANAS_VISTAS = os.path.join(BASE_DIR, "campanas_vistas.json")

GRADOS_ESCOLARES = ["1°", "2°", "3°", "4°", "5°", "6°"]

GRUPOS_INICIALES = [
    ("1°", "Sofía Hernández Vega", 0),
    ("2°", "María López Gómez", 0),
    ("3°", "Juan Pérez Cruz", 0),
    ("4°", "Ana Martínez Solís", 0),
    ("5°", "Anabel", 0),
    ("6°", "Por asignar", 0),
]

ALUMNOS_INICIALES = [
    ("Santiago Pérez Gómez", "2°", 0, 0, "Laura Gómez", "5512345670"),
    ("Valentina Cruz Ruiz", "2°", 1, 0, "Carlos Cruz", "5512345671"),
    ("Mateo Morales López", "2°", 2, 0, "Patricia López", "5512345672"),
    ("Sofía Castillo Vega", "2°", 3, 1, "Ricardo Castillo", "5512345673"),
    ("Alejandro Torres Silva", "2°", 0, 3, "Mónica Silva", "5512345674"),
    ("Camila Ortiz Mendoza", "2°", 1, 0, "Fernando Ortiz", "5512345675"),
    ("Diego Ramos Castro", "2°", 0, 0, "Verónica Castro", "5512345676"),
    ("Regina Flores Jiménez", "2°", 0, 0, "Javier Flores", "5512345677"),
    ("Daniel Vargas Soto", "2°", 2, 1, "Elena Soto", "5512345678"),
    ("Lucía Mendoza Ríos", "3°", 1, 3, "Roberto Mendoza", "5512345679"),
    ("Emiliano Herrera Luna", "4°", 0, 0, "Adriana Luna", "5512345680"),
    ("Ximena Rivas Domínguez", "4°", 0, 0, "Miguel Rivas", "5512345681"),
    ("Bruno Navarro León", "5°", 2, 1, "Sandra León", "5512345682"),
    ("Valeria Salgado Trejo", "5°", 3, 0, "Héctor Salgado", "5512345683"),
    ("Iker Guzmán Ríos", "5°", 1, 0, "Beatriz Ríos", "5512345684"),
]


def _color_claro_o_oscuro(hex_color):
    """Devuelve 'oscuro' si el color de fondo es claro, o 'claro' si es oscuro, para elegir texto legible."""
    if not isinstance(hex_color, str) or not hex_color.startswith("#") or len(hex_color) != 7:
        return "oscuro"
    try:
        r = int(hex_color[1:3], 16)
        g = int(hex_color[3:5], 16)
        b = int(hex_color[5:7], 16)
        luminancia = 0.299 * r + 0.587 * g + 0.114 * b
        return "oscuro" if luminancia > 145 else "claro"
    except ValueError:
        return "oscuro"


def texto_legible_sobre(bg_hex, fallback_claro="#F8FAFC", fallback_oscuro="#0F172A"):
    return fallback_oscuro if _color_claro_o_oscuro(bg_hex) == "oscuro" else fallback_claro


def _mezclar_hex(c1, c2, t=0.5):
    """Mezcla dos colores #RRGGBB. t=0 → c1, t=1 → c2."""
    try:
        if not (isinstance(c1, str) and c1.startswith("#") and len(c1) == 7):
            return c2
        if not (isinstance(c2, str) and c2.startswith("#") and len(c2) == 7):
            return c1
        t = max(0.0, min(1.0, float(t)))
        r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
        r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
        r = int(r1 + (r2 - r1) * t)
        g = int(g1 + (g2 - g1) * t)
        b = int(b1 + (b2 - b1) * t)
        return f"#{r:02X}{g:02X}{b:02X}"
    except (TypeError, ValueError):
        return c1


def _cancelar_anim_contenido(app):
    job = getattr(app, "_anim_contenido_job", None)
    if job is not None:
        try:
            app.root.after_cancel(job)
        except Exception:
            pass
        app._anim_contenido_job = None


def _animar_entrada_contenido(app, distancia=48, pasos=12, ms=14):
    """Desliza el contenido al cambiar de sección (ease-out)."""
    canvas = getattr(app, "canvas", None)
    wid = getattr(app, "window_id", None)
    if canvas is None or wid is None:
        return
    _cancelar_anim_contenido(app)

    def paso(i):
        try:
            if not canvas.winfo_exists():
                app._anim_contenido_job = None
                return
            if i >= pasos:
                canvas.coords(wid, 0, 0)
                app._anim_contenido_job = None
                return
            t = i / float(pasos)
            eased = 1.0 - (1.0 - t) ** 3
            x = int(distancia * (1.0 - eased))
            canvas.coords(wid, x, 0)
            app._anim_contenido_job = app.root.after(ms, lambda: paso(i + 1))
        except tk.TclError:
            app._anim_contenido_job = None

    try:
        canvas.coords(wid, distancia, 0)
        canvas.update_idletasks()
    except tk.TclError:
        return
    paso(0)


def _animar_marca_menu(app, marca, ancho_final=5, pasos=8, ms=16):
    """Pulso breve de la marca activa del menú."""
    if marca is None:
        return
    job = getattr(app, "_anim_marca_job", None)
    if job is not None:
        try:
            app.root.after_cancel(job)
        except Exception:
            pass
        app._anim_marca_job = None

    def paso(i):
        try:
            if not marca.winfo_exists():
                app._anim_marca_job = None
                return
            if i >= pasos:
                marca.configure(width=ancho_final)
                app._anim_marca_job = None
                return
            # crece y vuelve un poco
            if i < pasos // 2:
                w = 3 + i
            else:
                w = ancho_final + (pasos - 1 - i)
            marca.configure(width=max(3, w))
            app._anim_marca_job = app.root.after(ms, lambda: paso(i + 1))
        except tk.TclError:
            app._anim_marca_job = None

    paso(0)


# Widgets donde el arrastre con dedo desplaza el canvas (no botones/entradas)
_WIDGETS_SCROLL_TACTIL = {
    "Frame", "TFrame", "Labelframe", "TLabelframe", "Label", "TLabel", "Canvas",
}


def _instalar_rueda_sobre_canvas(canvas):
    """Rueda del mouse / gesto del touchpad sobre el canvas principal."""

    def _on_wheel(event):
        try:
            if not canvas.winfo_exists():
                return
            if getattr(event, "delta", 0):
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            elif getattr(event, "num", None) == 4:
                canvas.yview_scroll(-3, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(3, "units")
        except tk.TclError:
            pass
        return "break"

    def _activar(_e=None):
        canvas.bind_all("<MouseWheel>", _on_wheel)
        canvas.bind_all("<Button-4>", _on_wheel)
        canvas.bind_all("<Button-5>", _on_wheel)

    def _desactivar(_e=None):
        canvas.unbind_all("<MouseWheel>")
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")

    canvas.bind("<Enter>", _activar, add="+")
    canvas.bind("<Leave>", _desactivar, add="+")
    # También al entrar al área de contenido embebido
    return _activar, _desactivar


def _instalar_arrastre_tactil(canvas, widget):
    """Desplazamiento vertical con un dedo (Windows touch → eventos de mouse)."""
    estado = getattr(canvas, "_tactil_estado", None)
    if estado is None:
        estado = {"y": None, "arrastrando": False}
        canvas._tactil_estado = estado

    def _press(event):
        estado["y"] = event.y_root
        estado["arrastrando"] = False

    def _motion(event):
        if estado["y"] is None:
            return
        dy = event.y_root - estado["y"]
        if abs(dy) < 8 and not estado["arrastrando"]:
            return
        estado["arrastrando"] = True
        try:
            if canvas.winfo_exists():
                # ~18 px por unidad de scroll; suave en pantallas táctiles
                pasos = int(-dy / 18)
                if pasos:
                    canvas.yview_scroll(pasos, "units")
                    estado["y"] = event.y_root
        except tk.TclError:
            pass

    def _release(_event):
        estaba = estado["arrastrando"]
        estado["y"] = None
        estado["arrastrando"] = False
        if estaba:
            return "break"

    def _recorrer(w):
        try:
            cls = w.winfo_class()
        except tk.TclError:
            return
        if cls in _WIDGETS_SCROLL_TACTIL:
            w.bind("<ButtonPress-1>", _press, add="+")
            w.bind("<B1-Motion>", _motion, add="+")
            w.bind("<ButtonRelease-1>", _release, add="+")
        try:
            for hijo in w.winfo_children():
                _recorrer(hijo)
        except tk.TclError:
            pass

    _recorrer(widget)


def _habilitar_soporte_tactil(app):
    """Activa rueda/touchpad y arrastre táctil en el panel actual."""
    canvas = getattr(app, "canvas", None)
    contenido = getattr(app, "contenido", None)
    if canvas is None:
        return
    try:
        if not canvas.winfo_exists():
            return
    except tk.TclError:
        return
    if not getattr(app, "_tactil_rueda_lista", False):
        _instalar_rueda_sobre_canvas(canvas)
        app._tactil_rueda_lista = True
    if contenido is not None:
        try:
            if contenido.winfo_exists():
                _instalar_arrastre_tactil(canvas, contenido)
        except tk.TclError:
            pass


def hash_password(clave_plana):
    """Genera hash SHA-256 en hexadecimal para almacenar contraseñas."""
    return hashlib.sha256((clave_plana or "").encode("utf-8")).hexdigest()


def verificar_password(clave_plana, guardado):
    """Verifica contraseña contra hash SHA-256 o texto plano legado."""
    if not clave_plana or not guardado:
        return False
    guardado_s = str(guardado).strip()
    if len(guardado_s) == 64 and all(c in "0123456789abcdefABCDEF" for c in guardado_s):
        return hash_password(clave_plana) == guardado_s.lower()
    return clave_plana == guardado_s


def maximizar_ventana(root):
    """Ajusta y maximiza la ventana para ocupar toda la pantalla disponible."""
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        root.geometry(f"{sw}x{sh}+0+0")
    except tk.TclError:
        pass
    try:
        root.state("zoomed")
    except tk.TclError:
        try:
            root.attributes("-zoomed", True)
        except tk.TclError:
            pass


_CLAVES_PALETA_UI = (
    "BG", "WHITE", "NAVY", "DARK", "PURPLE", "GOLD", "GOLD_LIGHT", "GOLD_DARK",
    "LAVENDER", "MUTED", "BORDER", "BLUE_SOFT", "GREEN_SOFT", "YELLOW_SOFT",
    "RED_SOFT", "RED", "RED_DARK", "TEAL", "TEXT_NAV", "TEXT_MAIN", "TEXT_SOFT",
)


def _snapshot_paleta_app(app):
    return {k: getattr(app, k) for k in _CLAVES_PALETA_UI if hasattr(app, k)}


def _norm_color_tk(valor, root=None):
    if valor is None:
        return None
    s = str(valor).strip().lower()
    if s.startswith("#") and len(s) == 4:
        s = "#" + "".join(ch * 2 for ch in s[1:])
    if s.startswith("#") and len(s) == 7:
        return s
    # Windows/Tk a veces devuelve nombres ('white') o colores de sistema
    if root is not None:
        try:
            r, g, b = root.winfo_rgb(s)
            return "#{:02x}{:02x}{:02x}".format(r // 256, g // 256, b // 256)
        except tk.TclError:
            pass
    return s


def _remapear_colores_arbol(widget, mapa, root=None):
    """Recolorea un árbol de widgets sin destruirlos (sin flash)."""
    opts = (
        "bg", "fg", "activebackground", "activeforeground",
        "highlightbackground", "highlightcolor", "selectcolor",
        "insertbackground", "disabledforeground", "readonlybackground",
    )
    try:
        keys = set(widget.keys())
    except tk.TclError:
        keys = set()
    for opt in opts:
        if opt not in keys:
            continue
        try:
            actual = _norm_color_tk(widget.cget(opt), root)
            if actual in mapa:
                widget.configure(**{opt: mapa[actual]})
        except tk.TclError:
            pass
    try:
        for hijo in widget.winfo_children():
            _remapear_colores_arbol(hijo, mapa, root)
    except tk.TclError:
        pass


def _acumular_mapa_color(candidatos, viejo, nuevo, root=None):
    """Acumula destinos posibles; colores ambiguos (p.ej. #F8FAFC en navy y en tarjeta) se omiten."""
    if not viejo or not nuevo:
        return
    for key in {_norm_color_tk(viejo, root), _norm_color_tk(viejo)}:
        if not key:
            continue
        candidatos.setdefault(key, set()).add(nuevo)


def _mapa_sin_ambiguedades(candidatos):
    """Solo remapea colores con un único destino claro."""
    mapa = {}
    for origen, destinos in candidatos.items():
        if len(destinos) == 1:
            mapa[origen] = next(iter(destinos))
    return mapa


def _es_color_claro(hex_color):
    """True si el color es luminoso (fondo claro / texto claro)."""
    return _color_claro_o_oscuro(hex_color) == "oscuro"


def _corregir_contraste_arbol(widget, root=None):
    """Tras remapear, corrige texto ilegible (p.ej. blanco sobre BG claro)."""
    try:
        keys = set(widget.keys())
    except tk.TclError:
        keys = set()
    if "bg" in keys and "fg" in keys:
        try:
            bg = _norm_color_tk(widget.cget("bg"), root)
            fg = _norm_color_tk(widget.cget("fg"), root)
            if (
                bg
                and fg
                and str(bg).startswith("#")
                and str(fg).startswith("#")
                and _es_color_claro(bg) == _es_color_claro(fg)
            ):
                nuevo_fg = texto_legible_sobre(bg)
                cfg = {"fg": nuevo_fg}
                if "insertbackground" in keys:
                    try:
                        cfg["insertbackground"] = nuevo_fg
                    except Exception:
                        pass
                if "activeforeground" in keys:
                    try:
                        abg = _norm_color_tk(widget.cget("activebackground"), root)
                        cfg["activeforeground"] = texto_legible_sobre(abg) if abg else nuevo_fg
                    except tk.TclError:
                        cfg["activeforeground"] = nuevo_fg
                if "activebackground" in keys and "activeforeground" in cfg:
                    pass
                widget.configure(**cfg)
        except tk.TclError:
            pass
    try:
        for hijo in widget.winfo_children():
            _corregir_contraste_arbol(hijo, root)
    except tk.TclError:
        pass


def _aplicar_cambio_tema_sin_reconstruir(app, texto_boton_tema=None):
    """Cambia claro/oscuro remapeando colores en vivo (evita vaciar la ventana)."""
    root = app.root
    anterior = _snapshot_paleta_app(app)
    app.modo_oscuro = not app.modo_oscuro
    app.colores_personalizados = None
    app.actualizar_colores()
    app.configurar_estilos()
    root.configure(bg=app.BG)
    nueva = _snapshot_paleta_app(app)
    candidatos = {}
    for clave, viejo in anterior.items():
        _acumular_mapa_color(candidatos, viejo, nueva.get(clave), root)
    # Superficies de tarjeta/fondo: texto legible sobre WHITE/BG (no NAVY: choca con TEXT_NAV)
    for clave in ("WHITE", "BG"):
        if clave in anterior and clave in nueva:
            _acumular_mapa_color(
                candidatos,
                texto_legible_sobre(anterior[clave]),
                texto_legible_sobre(nueva[clave]),
                root,
            )
    if "NAVY" in anterior and "NAVY" in nueva:
        for nivel in ("acento", "suave"):
            _acumular_mapa_color(
                candidatos,
                azul_claro_menu(anterior["NAVY"], nivel),
                azul_claro_menu(nueva["NAVY"], nivel),
                root,
            )
    if app.modo_oscuro:
        _acumular_mapa_color(candidatos, "#16A34A", "#4ADE80", root)
        _acumular_mapa_color(candidatos, "#A16207", "#EAB308", root)
    else:
        _acumular_mapa_color(candidatos, "#4ADE80", "#16A34A", root)
        _acumular_mapa_color(candidatos, "#EAB308", "#A16207", root)
    mapa = _mapa_sin_ambiguedades(candidatos)
    _remapear_colores_arbol(root, mapa, root)
    # #F8FAFC es TEXT_NAV y también texto de tarjetas: el mapa lo omite; reparamos contraste
    _corregir_contraste_arbol(root, root)
    btn = getattr(app, "_btn_tema", None)
    if btn is not None and texto_boton_tema is not None:
        try:
            if btn.winfo_exists():
                btn.configure(text=texto_boton_tema)
        except tk.TclError:
            pass


def validar_acceso_docente(cursor, usuario_ingresado, clave_ingresada):
    """Valida docentes registrados en la tabla `docentes` y cuentas legacy 'docente N'."""
    u_limpio = " ".join((usuario_ingresado or "").strip().lower().split())
    c_limpia = (clave_ingresada or "").strip()
    if not u_limpio or not c_limpia:
        return None

    try:
        cursor.execute("SELECT usuario, nombre, grupo, password_hash FROM docentes")
        for u_db, nom_db, grp_db, pwd_db in cursor.fetchall():
            if u_limpio == str(u_db or "").strip().lower() and verificar_password(c_limpia, pwd_db):
                return str(nom_db), str(grp_db), str(u_db)
    except MySQLError:
        pass

    return None


def _ejecutar_script_mysql(cursor, script_sql):
    for sentencia in script_sql.split(";"):
        stmt = sentencia.strip()
        if stmt:
            cursor.execute(stmt)


def conectar_mysql(incluir_bd=True):
    cfg = dict(MYSQL_CONFIG)
    if incluir_bd:
        cfg["database"] = DB_NOMBRE
    else:
        cfg.pop("database", None)
    return mysql.connector.connect(**cfg)


def guardar_config_bd(host, puerto, usuario, password):
    """Guarda la conexión en config_bd.json y la aplica de inmediato en este equipo."""
    datos = {"host": host.strip() or "localhost", "port": _puerto_valido(puerto), "user": usuario.strip() or "root", "password": password}
    with open(ARCHIVO_CONFIG_BD, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    MYSQL_CONFIG.update({"host": datos["host"], "port": datos["port"], "user": datos["user"], "password": datos["password"]})


def probar_conexion_mysql(host=None, puerto=None, usuario=None, password=None, timeout=3):
    """Devuelve (ok, mensaje). Sin argumentos usa la configuración actual."""
    cfg = dict(MYSQL_CONFIG)
    cfg.pop("database", None)
    if host is not None:
        cfg.update({"host": host.strip() or "localhost", "port": _puerto_valido(puerto), "user": (usuario or "root").strip(), "password": password or ""})
    cfg["connection_timeout"] = timeout
    conn = None
    try:
        conn = mysql.connector.connect(**cfg)
        return True, f"Conectado a {cfg['host']}:{cfg['port']}"
    except MySQLError as e:
        return False, str(e)
    finally:
        cerrar_conexion(conn)


def obtener_ip_local():
    """IP de este equipo en la red local (sirve para configurar los demás dispositivos)."""
    import socket
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("10.255.255.255", 1))  # no envía datos
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        if sock is not None:
            sock.close()


def cerrar_conexion(db, cur=None):
    if cur is not None:
        try:
            cur.close()
        except Exception:
            pass
    if db is not None:
        try:
            db.close()
        except Exception:
            pass


def sincronizar_conteo_grupos(cursor):
    """Actualiza grupos.alumnos según el número real de alumnos registrados en cada grupo."""
    cursor.execute("SELECT id, grupo, alumnos FROM grupos")
    for grp_id, nombre_grp, meta_actual in cursor.fetchall():
        cursor.execute("SELECT COUNT(*) FROM alumnos WHERE grupo=%s", (nombre_grp,))
        real_count = int(cursor.fetchone()[0] or 0)
        if real_count > 0 or not meta_actual:
            cursor.execute("UPDATE grupos SET alumnos=%s WHERE id=%s", (real_count, grp_id))


# ----------------------------------------------------------
# Registro de errores y avisos internos (registro_errores.log junto al programa)
# ----------------------------------------------------------
ARCHIVO_LOG_ERRORES = os.path.join(BASE_DIR, "registro_errores.log")


def registrar_evento_app(texto, error=None):
    """Anota un aviso o error en registro_errores.log sin interrumpir al usuario."""
    try:
        linea = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {texto}"
        if error:
            linea += f" · {error}"
        with open(ARCHIVO_LOG_ERRORES, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except OSError:
        pass


def _texto(valor):
    """Algunas versiones de MySQL/connector devuelven bytes en information_schema."""
    if isinstance(valor, (bytes, bytearray)):
        return bytes(valor).decode("utf-8", "replace")
    return "" if valor is None else str(valor)


# ----------------------------------------------------------
# Migraciones de datos (se ejecutan solas al abrir el programa)
# ----------------------------------------------------------
def migrar_justificantes_a_alumno_id(cur):
    """Vincula justificantes.alumno_id con alumnos.id (antes solo se guardaba el nombre)."""
    try:
        cur.execute(
            "UPDATE justificantes j JOIN alumnos a ON a.nombre = j.alumno AND a.grupo = j.grupo "
            "SET j.alumno_id = a.id WHERE j.alumno_id IS NULL"
        )
        cur.execute(
            "UPDATE justificantes j "
            "JOIN (SELECT MIN(id) AS id, nombre FROM alumnos GROUP BY nombre HAVING COUNT(*) = 1) a "
            "ON a.nombre = j.alumno SET j.alumno_id = a.id WHERE j.alumno_id IS NULL"
        )
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS "
            "WHERE CONSTRAINT_SCHEMA=%s AND TABLE_NAME='justificantes' AND CONSTRAINT_NAME='fk_justificante_alumno'",
            (DB_NOMBRE,),
        )
        if not int(cur.fetchone()[0] or 0):
            cur.execute(
                "ALTER TABLE justificantes ADD CONSTRAINT fk_justificante_alumno "
                "FOREIGN KEY (alumno_id) REFERENCES alumnos(id) ON DELETE SET NULL"
            )
    except MySQLError as e:
        registrar_evento_app("Migración justificantes → alumno_id falló", e)


COLUMNAS_FECHA_A_DATE = [
    ("asistencias", "fecha"),
    ("justificantes", "fecha"),
    ("seguimientos", "fecha"),
    ("incidencias", "fecha"),
    ("eventos", "fecha"),
    ("comunicados", "fecha"),
    ("bitacora", "fecha"),
    ("mensajes_docente", "fecha"),
]


def migrar_fechas_a_date(cur):
    """Convierte las columnas de fecha de VARCHAR a DATE.

    Es segura: si alguna columna tiene fechas inválidas no se toca (queda anotado en
    registro_errores.log).
    """
    pendientes = []
    try:
        for tabla, col in COLUMNAS_FECHA_A_DATE:
            cur.execute(
                "SELECT DATA_TYPE FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND COLUMN_NAME=%s",
                (DB_NOMBRE, tabla, col),
            )
            fila = cur.fetchone()
            if not fila or _texto(fila[0]).lower() == "date":
                continue
            cur.execute(
                "SELECT COUNT(*) FROM `" + tabla + "` WHERE `" + col + "` IS NOT NULL AND ("
                "`" + col + "` NOT REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' "
                "OR CAST(`" + col + "` AS DATE) IS NULL)"
            )
            malas = int(cur.fetchone()[0] or 0)
            if malas:
                registrar_evento_app(
                    f"Conversión a DATE omitida en {tabla}.{col}: hay {malas} fecha(s) inválida(s). "
                    "Corrígelas (formato AAAA-MM-DD) y vuelve a abrir el programa."
                )
                continue
            pendientes.append((tabla, col))

        if not pendientes:
            return
        for tabla, col in pendientes:
            cur.execute("ALTER TABLE `" + tabla + "` MODIFY COLUMN `" + col + "` DATE NOT NULL")
            registrar_evento_app(f"Columna {tabla}.{col} convertida a DATE")
    except (MySQLError, OSError) as e:
        registrar_evento_app("Conversión de fechas a DATE falló (no se modificó nada más)", e)


# ----------------------------------------------------------
# Cierre de ciclo escolar
# ----------------------------------------------------------
GRADO_MAXIMO = 6


def _parsear_grupo(nombre):
    """'5° A' -> (5, 'A'). Si el nombre no tiene el formato 'N° X' devuelve (None, '')."""
    m = re.match(r"^\s*(\d+)\s*[°º]\s*(.*?)\s*$", str(nombre or ""))
    if not m:
        return None, ""
    return int(m.group(1)), m.group(2)


def _normalizar_a_grado(nombre_grupo):
    """Convierte '2° A' / '2º B' / '2°' → '2°'. Solo grados 1–6."""
    grado, _ = _parsear_grupo(nombre_grupo)
    if grado is not None and 1 <= grado <= GRADO_MAXIMO:
        return f"{grado}°"
    s = str(nombre_grupo or "").strip()
    return s if s in GRADOS_ESCOLARES else None


def _etiqueta_grado_pestana(nombre_grupo):
    """Etiqueta de pestaña: siempre el grado (1°…6°)."""
    return _normalizar_a_grado(nombre_grupo) or (str(nombre_grupo or "Grupo").strip() or "Grupo")


def _reasignar_grupo_en_tablas(cursor, origen, destino):
    """Mueve referencias de un nombre de grupo a otro (p. ej. '2° A' → '2°')."""
    if not origen or not destino or origen == destino:
        return
    for tabla in (
        "alumnos",
        "docentes",
        "justificantes",
        "horario_franjas",
        "horario_clases",
        "alertas_asistencia",
    ):
        try:
            cursor.execute(f"UPDATE {tabla} SET grupo=%s WHERE grupo=%s", (destino, origen))
        except MySQLError:
            pass


def normalizar_grupos_a_grados(cursor):
    """Unifica grupos con letra (1° A, 2° B…) a un solo grupo por grado (1°…6°)."""
    try:
        cursor.execute("SELECT id, grupo, docente FROM grupos ORDER BY id ASC")
        filas = list(cursor.fetchall())
    except MySQLError:
        return

    for gid, grupo, _docente in filas:
        destino = _normalizar_a_grado(grupo)
        if not destino or grupo == destino:
            continue
        try:
            cursor.execute("SELECT id FROM grupos WHERE grupo=%s", (destino,))
            row = cursor.fetchone()
            if row and int(row[0]) != int(gid):
                _reasignar_grupo_en_tablas(cursor, grupo, destino)
                cursor.execute("DELETE FROM grupos WHERE id=%s", (gid,))
            else:
                _reasignar_grupo_en_tablas(cursor, grupo, destino)
                cursor.execute("UPDATE grupos SET grupo=%s WHERE id=%s", (destino, gid))
        except MySQLError:
            continue

    # Garantiza que existan los 6 grados
    for grado in GRADOS_ESCOLARES:
        try:
            cursor.execute(
                "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)",
                (grado, "Por asignar"),
            )
        except MySQLError:
            pass

    # Si quedó más de un docente en el mismo grado, conserva el primero
    try:
        cursor.execute(
            """
            DELETE d1 FROM docentes d1
            INNER JOIN docentes d2
              ON d1.grupo = d2.grupo AND d1.id > d2.id
            """
        )
    except MySQLError:
        pass

    try:
        sincronizar_conteo_grupos(cursor)
    except MySQLError:
        pass


def ciclo_escolar_por_defecto(ref=None):
    ref = ref or date.today()
    inicio = ref.year if ref.month >= 8 else ref.year - 1
    return f"{inicio}-{inicio + 1}"


def siguiente_ciclo(nombre):
    m = re.match(r"^\s*(\d{4})\s*-\s*(\d{4})\s*$", str(nombre or ""))
    fin = int(m.group(2)) if m else int(ciclo_escolar_por_defecto().split("-")[1])
    return f"{fin}-{fin + 1}"


def ciclo_valido(texto):
    m = re.match(r"^(\d{4})-(\d{4})$", str(texto or "").strip())
    return bool(m) and int(m.group(2)) == int(m.group(1)) + 1


def obtener_ciclo_actual(cur):
    try:
        cur.execute("SELECT valor FROM config_sistema WHERE clave='ciclo_actual'")
        fila = cur.fetchone()
        if fila and _texto(fila[0]).strip():
            return _texto(fila[0]).strip()
    except MySQLError:
        pass
    return ciclo_escolar_por_defecto()


def vista_previa_cierre_ciclo(cur):
    """Calcula qué pasaría al cerrar el ciclo, sin modificar nada."""
    cur.execute("SELECT grupo, COUNT(*) FROM alumnos GROUP BY grupo")
    por_grupo = [(_texto(g), int(n)) for g, n in cur.fetchall()]
    cur.execute("SELECT grupo FROM grupos")
    existentes = {_texto(r[0]).strip().lower() for r in cur.fetchall()}

    promover, egresan, sin_destino, sin_grado = [], [], [], []
    for grupo, n in por_grupo:
        grado, resto = _parsear_grupo(grupo)
        if grado is None:
            sin_grado.append((grupo, n))
        elif grado >= GRADO_MAXIMO:
            egresan.append((grupo, n))
        else:
            simbolo = "º" if "º" in grupo else "°"  # respeta cómo escribió el grupo el usuario
            destino = f"{grado + 1}{simbolo} {resto}".strip()
            if destino.lower() in existentes:
                promover.append((grado, grupo, destino, n))
            else:
                sin_destino.append((grupo, destino, n))
    promover.sort(key=lambda t: t[0], reverse=True)  # del grado más alto al más bajo

    conteos = {}
    for clave, tabla in (
        ("asistencias", "asistencias"),
        ("incidencias", "incidencias"),
        ("seguimientos", "seguimientos"),
        ("justificantes", "justificantes"),
        ("alertas", "alertas_asistencia"),
    ):
        cur.execute("SELECT COUNT(*) FROM `" + tabla + "`")
        conteos[clave] = int(cur.fetchone()[0] or 0)

    return {
        "total_alumnos": sum(n for _g, n in por_grupo),
        "promover": promover,
        "egresan": egresan,
        "sin_destino": sin_destino,
        "sin_grado": sin_grado,
        "conteos": conteos,
    }


def ejecutar_cierre_ciclo(nuevo_ciclo, promover=True):
    """Cierra el ciclo actual. Todo ocurre en una sola transacción: si algo falla no cambia nada.

    1. Archiva alumnos, asistencias, incidencias, seguimientos y justificantes en historial_*.
    2. Limpia esas tablas y reinicia retardos/faltas.
    3. Opcional: egresa 6° y sube de grado a los demás alumnos.
    """
    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        ciclo_cerrado = obtener_ciclo_actual(cur)
        plan = vista_previa_cierre_ciclo(cur)
        if promover and plan["sin_destino"]:
            faltan = ", ".join(sorted({d for _g, d, _n in plan["sin_destino"]}))
            raise ValueError(f"Faltan los grupos destino: {faltan}. Créalos o cierra el ciclo sin promover.")

        cur.execute("INSERT INTO ciclos_escolares (nombre) VALUES (%s)", (ciclo_cerrado,))
        ciclo_id = cur.lastrowid

        archivados = {}
        cur.execute(
            "INSERT INTO historial_alumnos (ciclo_id, nombre, grupo, tutor, telefono, retardos, faltas) "
            "SELECT %s, nombre, grupo, tutor, telefono, retardos, faltas FROM alumnos",
            (ciclo_id,),
        )
        archivados["alumnos"] = cur.rowcount
        cur.execute(
            "INSERT INTO historial_asistencias (ciclo_id, alumno, grupo, fecha, estado) "
            "SELECT %s, al.nombre, al.grupo, a.fecha, a.estado FROM asistencias a JOIN alumnos al ON al.id = a.alumno_id",
            (ciclo_id,),
        )
        archivados["asistencias"] = cur.rowcount
        cur.execute(
            "INSERT INTO historial_incidencias (ciclo_id, alumno, grupo, fecha, tipo, descripcion, estado) "
            "SELECT %s, al.nombre, al.grupo, i.fecha, i.tipo, i.descripcion, i.estado "
            "FROM incidencias i JOIN alumnos al ON al.id = i.alumno_id",
            (ciclo_id,),
        )
        archivados["incidencias"] = cur.rowcount
        cur.execute(
            "INSERT INTO historial_seguimientos (ciclo_id, alumno, grupo, fecha, nota) "
            "SELECT %s, al.nombre, al.grupo, s.fecha, s.nota FROM seguimientos s JOIN alumnos al ON al.id = s.alumno_id",
            (ciclo_id,),
        )
        archivados["seguimientos"] = cur.rowcount
        cur.execute(
            "INSERT INTO historial_justificantes (ciclo_id, alumno, grupo, fecha, motivo, estado, evidencia_nombre) "
            "SELECT %s, COALESCE(a.nombre, j.alumno), j.grupo, j.fecha, j.motivo, j.estado, j.evidencia_nombre "
            "FROM justificantes j LEFT JOIN alumnos a ON a.id = j.alumno_id",
            (ciclo_id,),
        )
        archivados["justificantes"] = cur.rowcount

        for tabla in ("asistencias", "incidencias", "seguimientos", "justificantes", "alertas_asistencia"):
            cur.execute("DELETE FROM `" + tabla + "`")
        cur.execute("UPDATE alumnos SET retardos = 0, faltas = 0")

        egresados = 0
        promovidos = 0
        if promover:
            grupos_egreso = [g for g, _n in plan["egresan"]]
            if grupos_egreso:
                ph = ",".join(["%s"] * len(grupos_egreso))
                cur.execute(
                    f"UPDATE historial_alumnos SET egresado = 1 WHERE ciclo_id = %s AND grupo IN ({ph})",
                    (ciclo_id, *grupos_egreso),
                )
                cur.execute(f"DELETE FROM alumnos WHERE grupo IN ({ph})", tuple(grupos_egreso))
                egresados = cur.rowcount
            for _grado, origen, destino, _n in plan["promover"]:
                cur.execute("UPDATE alumnos SET grupo = %s WHERE grupo = %s", (destino, origen))
                promovidos += cur.rowcount

        cur.execute("UPDATE grupos g SET g.alumnos = (SELECT COUNT(*) FROM alumnos a WHERE a.grupo = g.grupo)")
        cur.execute("REPLACE INTO config_sistema (clave, valor) VALUES ('ciclo_actual', %s)", (nuevo_ciclo,))

        resumen = {
            "archivados": archivados,
            "promovidos": promovidos,
            "egresados": egresados,
            "promocion_aplicada": bool(promover),
        }
        cur.execute(
            "UPDATE ciclos_escolares SET resumen = %s WHERE id = %s",
            (json.dumps(resumen, ensure_ascii=False), ciclo_id),
        )
        cur.execute(
            "INSERT INTO bitacora (fecha, entrada) VALUES (%s, %s)",
            (
                date.today().isoformat(),
                f"Cierre del ciclo escolar {ciclo_cerrado}. Nuevo ciclo: {nuevo_ciclo}. "
                f"Alumnos promovidos: {promovidos}. Egresados: {egresados}.",
            ),
        )
        db.commit()
    except BaseException:
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
        raise
    finally:
        cerrar_conexion(db, cur)

    return {
        "ciclo_cerrado": ciclo_cerrado,
        "nuevo_ciclo": nuevo_ciclo,
        "archivados": archivados,
        "promovidos": promovidos,
        "egresados": egresados,
    }



def inicializar_base_datos_principal():
    srv = None
    cur_srv = None
    db = None
    cur = None
    try:
        os.makedirs(EVIDENCIAS_DIR, exist_ok=True)
        srv = conectar_mysql(incluir_bd=False)
        cur_srv = srv.cursor()
        cur_srv.execute(
            "CREATE DATABASE IF NOT EXISTS primaria_nezahualcoyotl_db "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        srv.commit()
        cerrar_conexion(srv, cur_srv)
        srv = None
        cur_srv = None

        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        _ejecutar_script_mysql(cur, """
            CREATE DATABASE IF NOT EXISTS primaria_nezahualcoyotl_db;
            USE primaria_nezahualcoyotl_db;

            CREATE TABLE IF NOT EXISTS metricas (
                nombre VARCHAR(50) PRIMARY KEY,
                valor INT NOT NULL
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS grupos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                grupo VARCHAR(30) NOT NULL UNIQUE,
                docente VARCHAR(120) NOT NULL,
                alumnos INT NOT NULL DEFAULT 0
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS docentes (
                id INT AUTO_INCREMENT PRIMARY KEY,
                usuario VARCHAR(60) NOT NULL UNIQUE,
                nombre VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                password_hash VARCHAR(128) NOT NULL,
                creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS alumnos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                nombre VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                tutor VARCHAR(120) NOT NULL DEFAULT '',
                telefono VARCHAR(30) NOT NULL DEFAULT '',
                retardos INT NOT NULL DEFAULT 0,
                faltas INT NOT NULL DEFAULT 0,
                UNIQUE KEY uq_alumno_grupo (nombre, grupo)
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS asistencias (
                id INT AUTO_INCREMENT PRIMARY KEY,
                alumno_id INT NOT NULL,
                fecha DATE NOT NULL,
                estado VARCHAR(20) NOT NULL,
                UNIQUE KEY uq_asistencia_dia (alumno_id, fecha),
                CONSTRAINT fk_asistencia_alumno
                    FOREIGN KEY (alumno_id) REFERENCES alumnos(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS justificantes (
                id INT AUTO_INCREMENT PRIMARY KEY,
                alumno VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                fecha DATE NOT NULL,
                motivo VARCHAR(255) NOT NULL,
                evidencia_ruta VARCHAR(400) NOT NULL DEFAULT '',
                estado VARCHAR(30) NOT NULL DEFAULT 'Pendiente'
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS seguimientos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                alumno_id INT NOT NULL,
                fecha DATE NOT NULL,
                nota VARCHAR(500) NOT NULL,
                CONSTRAINT fk_seguimiento_alumno
                    FOREIGN KEY (alumno_id) REFERENCES alumnos(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS incidencias (
                id INT AUTO_INCREMENT PRIMARY KEY,
                alumno_id INT NOT NULL,
                fecha DATE NOT NULL,
                tipo VARCHAR(80) NOT NULL,
                descripcion VARCHAR(500) NOT NULL,
                estado VARCHAR(30) NOT NULL DEFAULT 'Pendiente',
                CONSTRAINT fk_incidencia_alumno
                    FOREIGN KEY (alumno_id) REFERENCES alumnos(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS eventos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                fecha DATE NOT NULL,
                hora VARCHAR(10) NOT NULL DEFAULT '08:00',
                titulo VARCHAR(160) NOT NULL
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS comunicados (
                id INT AUTO_INCREMENT PRIMARY KEY,
                fecha DATE NOT NULL,
                titulo VARCHAR(160) NOT NULL,
                mensaje VARCHAR(500) NOT NULL
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS bitacora (
                id INT AUTO_INCREMENT PRIMARY KEY,
                fecha DATE NOT NULL,
                entrada VARCHAR(500) NOT NULL
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS mensajes_docente (
                id INT AUTO_INCREMENT PRIMARY KEY,
                docente VARCHAR(120) NOT NULL,
                fecha DATE NOT NULL,
                asunto VARCHAR(160) NOT NULL,
                mensaje VARCHAR(500) NOT NULL
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS preferencias_usuario (
                usuario VARCHAR(100) PRIMARY KEY,
                colores JSON NOT NULL,
                actualizado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS config_sistema (
                clave VARCHAR(50) PRIMARY KEY,
                valor VARCHAR(255) NOT NULL DEFAULT ''
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS ciclos_escolares (
                id INT AUTO_INCREMENT PRIMARY KEY,
                nombre VARCHAR(20) NOT NULL,
                cerrado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resumen JSON NULL
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS historial_alumnos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ciclo_id INT NOT NULL,
                nombre VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                tutor VARCHAR(120) NOT NULL DEFAULT '',
                telefono VARCHAR(30) NOT NULL DEFAULT '',
                retardos INT NOT NULL DEFAULT 0,
                faltas INT NOT NULL DEFAULT 0,
                egresado TINYINT NOT NULL DEFAULT 0,
                KEY idx_hist_alumnos_ciclo (ciclo_id),
                CONSTRAINT fk_hist_alumnos_ciclo FOREIGN KEY (ciclo_id)
                    REFERENCES ciclos_escolares(id) ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS historial_asistencias (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ciclo_id INT NOT NULL,
                alumno VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                fecha DATE NOT NULL,
                estado VARCHAR(20) NOT NULL,
                KEY idx_hist_asist_ciclo (ciclo_id),
                CONSTRAINT fk_hist_asist_ciclo FOREIGN KEY (ciclo_id)
                    REFERENCES ciclos_escolares(id) ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS historial_incidencias (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ciclo_id INT NOT NULL,
                alumno VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                fecha DATE NOT NULL,
                tipo VARCHAR(80) NOT NULL,
                descripcion VARCHAR(500) NOT NULL,
                estado VARCHAR(30) NOT NULL,
                KEY idx_hist_inc_ciclo (ciclo_id),
                CONSTRAINT fk_hist_inc_ciclo FOREIGN KEY (ciclo_id)
                    REFERENCES ciclos_escolares(id) ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS historial_seguimientos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ciclo_id INT NOT NULL,
                alumno VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                fecha DATE NOT NULL,
                nota VARCHAR(500) NOT NULL,
                KEY idx_hist_seg_ciclo (ciclo_id),
                CONSTRAINT fk_hist_seg_ciclo FOREIGN KEY (ciclo_id)
                    REFERENCES ciclos_escolares(id) ON DELETE CASCADE
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS historial_justificantes (
                id INT AUTO_INCREMENT PRIMARY KEY,
                ciclo_id INT NOT NULL,
                alumno VARCHAR(120) NOT NULL,
                grupo VARCHAR(30) NOT NULL,
                fecha DATE NOT NULL,
                motivo VARCHAR(255) NOT NULL,
                estado VARCHAR(30) NOT NULL,
                evidencia_nombre VARCHAR(200) NOT NULL DEFAULT '',
                KEY idx_hist_just_ciclo (ciclo_id),
                CONSTRAINT fk_hist_just_ciclo FOREIGN KEY (ciclo_id)
                    REFERENCES ciclos_escolares(id) ON DELETE CASCADE
            ) ENGINE=InnoDB;
        """)

        for migracion_sql in [
            "ALTER TABLE eventos ADD COLUMN hora VARCHAR(10) NOT NULL DEFAULT '08:00'",
            "ALTER TABLE alumnos ADD COLUMN tutor VARCHAR(120) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN telefono VARCHAR(30) NOT NULL DEFAULT ''",
            "ALTER TABLE justificantes ADD COLUMN evidencia_ruta VARCHAR(400) NOT NULL DEFAULT ''",
            "ALTER TABLE justificantes ADD COLUMN visto_docente TINYINT NOT NULL DEFAULT 1",
            "ALTER TABLE justificantes ADD COLUMN evidencia_blob LONGBLOB NULL",
            "ALTER TABLE justificantes ADD COLUMN evidencia_nombre VARCHAR(200) NOT NULL DEFAULT ''",
            "ALTER TABLE justificantes ADD COLUMN alumno_id INT NULL",
            "ALTER TABLE mensajes_docente ADD COLUMN estado VARCHAR(20) NOT NULL DEFAULT 'Enviado'",
            "ALTER TABLE mensajes_docente ADD COLUMN respuesta VARCHAR(500) NOT NULL DEFAULT ''",
            "ALTER TABLE mensajes_docente ADD COLUMN fecha_respuesta VARCHAR(20) NOT NULL DEFAULT ''",
            "ALTER TABLE mensajes_docente ADD COLUMN visto_docente TINYINT NOT NULL DEFAULT 1",
            "CREATE TABLE IF NOT EXISTS horario_franjas ("
            "grupo VARCHAR(30) NOT NULL, etiqueta VARCHAR(20) NOT NULL, "
            "PRIMARY KEY (grupo, etiqueta)) ENGINE=InnoDB",
            "CREATE TABLE IF NOT EXISTS horario_clases ("
            "grupo VARCHAR(30) NOT NULL, dia VARCHAR(12) NOT NULL, franja VARCHAR(20) NOT NULL, "
            "materia VARCHAR(100) NOT NULL DEFAULT '', "
            "PRIMARY KEY (grupo, dia, franja)) ENGINE=InnoDB",
            "CREATE TABLE IF NOT EXISTS alertas_asistencia ("
            "id INT AUTO_INCREMENT PRIMARY KEY, fecha_hora VARCHAR(20) NOT NULL, "
            "docente VARCHAR(120) NOT NULL, alumno_id INT NOT NULL, alumno VARCHAR(150) NOT NULL, "
            "grupo VARCHAR(30) NOT NULL, tipo VARCHAR(20) NOT NULL, "
            "retardos INT NOT NULL DEFAULT 0, faltas INT NOT NULL DEFAULT 0, "
            "visto_direccion TINYINT NOT NULL DEFAULT 0) ENGINE=InnoDB",
            "CREATE TABLE IF NOT EXISTS lecturas_docente ("
            "usuario VARCHAR(100) NOT NULL, clave VARCHAR(40) NOT NULL, "
            "ultimo_id INT NOT NULL DEFAULT 0, PRIMARY KEY (usuario, clave)) ENGINE=InnoDB",
            "CREATE INDEX idx_asistencias_fecha ON asistencias (fecha)",
            "CREATE INDEX idx_eventos_fecha ON eventos (fecha)",
        ]:
            try:
                cur.execute(migracion_sql)
            except MySQLError:
                pass  # la columna / índice ya existía

        migrar_justificantes_a_alumno_id(cur)
        db.commit()
        migrar_fechas_a_date(cur)
        normalizar_grupos_a_grados(cur)
        db.commit()

        cur.executemany(
            "INSERT IGNORE INTO metricas (nombre, valor) VALUES (%s, %s)",
            [
                ("Alumnos", 420),
                ("Presentes", 0),
                ("Retardos", 0),
                ("Faltas", 0),
                ("Incidencias", 0),
            ],
        )
        for fila in GRUPOS_INICIALES:
            cur.execute(
                "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, %s)",
                fila,
            )
        normalizar_grupos_a_grados(cur)

        cur.execute("SELECT grupo, docente FROM grupos ORDER BY id ASC")
        for idx, (grp_n, doc_n) in enumerate(cur.fetchall(), start=1):
            cur.execute(
                "INSERT IGNORE INTO docentes (usuario, nombre, grupo, password_hash) VALUES (%s, %s, %s, %s)",
                (f"docente {idx}", doc_n, grp_n, hash_password("1234")),
            )

        cur.execute("SELECT COUNT(*) FROM alumnos")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                "INSERT INTO alumnos (nombre, grupo, retardos, faltas, tutor, telefono) VALUES (%s, %s, %s, %s, %s, %s)",
                ALUMNOS_INICIALES,
            )
        else:
            cur.executemany(
                "INSERT IGNORE INTO alumnos (nombre, grupo, retardos, faltas, tutor, telefono) VALUES (%s, %s, %s, %s, %s, %s)",
                [a for a in ALUMNOS_INICIALES if a[1] == "5°"],
            )
        sincronizar_conteo_grupos(cur)
        db.commit()
    except MySQLError as e:
        messagebox.showerror("Error de conexión MySQL", f"No se pudo inicializar primaria_nezahualcoyotl_db:\n{e}")
    finally:
        cerrar_conexion(srv, cur_srv)
        cerrar_conexion(db, cur)


def guardar_evidencia_imagen(ruta_origen, parent_win=None):
    """Valida que el archivo exista, sea PNG/JPG y pese máximo 2 MB; lo copia a EVIDENCIAS_DIR."""
    if not ruta_origen:
        return ""
    ruta_p = Path(ruta_origen)
    if not ruta_p.exists() or not ruta_p.is_file():
        messagebox.showwarning("Archivo no encontrado", "Selecciona un archivo de imagen válido.", parent=parent_win)
        return None
    ext = ruta_p.suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        messagebox.showwarning(
            "Formato no permitido",
            "Solo se admiten imágenes en formato PNG o JPG.",
            parent=parent_win,
        )
        return None
    tamano = ruta_p.stat().st_size
    if tamano > MAX_EVIDENCIA_BYTES:
        mb_actual = tamano / (1024 * 1024)
        messagebox.showwarning(
            "Archivo demasiado pesado",
            f"La imagen pesa {mb_actual:.2f} MB y supera el límite máximo permitido de 2 MB.",
            parent=parent_win,
        )
        return None

    os.makedirs(EVIDENCIAS_DIR, exist_ok=True)
    nombre_seguro = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{ruta_p.name.replace(' ', '_')}"
    destino = Path(EVIDENCIAS_DIR) / nombre_seguro
    try:
        shutil.copy2(str(ruta_p), str(destino))
        return str(destino)
    except OSError as e:
        messagebox.showerror("Error al guardar evidencia", f"No se pudo copiar la imagen:\n{e}", parent=parent_win)
        return None


def leer_evidencia_imagen(ruta_origen, parent_win=None):
    """Valida la imagen (PNG/JPG, máx. 2 MB) y devuelve (nombre, bytes) para guardarla en MySQL.
    Así la evidencia se ve desde cualquier equipo de la red. Devuelve ("", None) si no hay archivo
    y None si hubo un error (ya se avisó al usuario)."""
    if not ruta_origen:
        return "", None
    ruta_p = Path(ruta_origen)
    if not ruta_p.exists() or not ruta_p.is_file():
        messagebox.showwarning("Archivo no encontrado", "Selecciona un archivo de imagen válido.", parent=parent_win)
        return None
    if ruta_p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        messagebox.showwarning("Formato no permitido", "Solo se admiten imágenes en formato PNG o JPG.", parent=parent_win)
        return None
    tamano = ruta_p.stat().st_size
    if tamano > MAX_EVIDENCIA_BYTES:
        messagebox.showwarning(
            "Archivo demasiado pesado",
            f"La imagen pesa {tamano / (1024 * 1024):.2f} MB y supera el límite máximo permitido de 2 MB.",
            parent=parent_win,
        )
        return None
    try:
        with open(ruta_p, "rb") as f:
            datos = f.read()
    except OSError as e:
        messagebox.showerror("Error al leer evidencia", f"No se pudo leer la imagen:\n{e}", parent=parent_win)
        return None
    nombre_seguro = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{ruta_p.name.replace(' ', '_')}"
    return nombre_seguro, datos


def ruta_evidencia_para_ver(justificante_id, ruta_guardada=""):
    """Obtiene la imagen de evidencia desde MySQL (a un archivo temporal) para poder mostrarla.
    Si el justificante es antiguo y solo tiene ruta local, usa esa ruta cuando exista."""
    import tempfile
    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        cur.execute("SELECT evidencia_blob, evidencia_nombre FROM justificantes WHERE id=%s", (justificante_id,))
        fila = cur.fetchone()
        if fila and fila[0]:
            carpeta = os.path.join(tempfile.gettempdir(), "paec_evidencias")
            os.makedirs(carpeta, exist_ok=True)
            nombre = os.path.basename(fila[1] or ruta_guardada or f"evidencia_{justificante_id}.png") or f"evidencia_{justificante_id}.png"
            destino = os.path.join(carpeta, f"{justificante_id}_{nombre}")
            with open(destino, "wb") as f:
                f.write(fila[0])
            return destino
    except (MySQLError, OSError):
        pass
    finally:
        cerrar_conexion(db, cur)
    return ruta_guardada if ruta_guardada and os.path.exists(ruta_guardada) else ""


def abrir_visor_evidencia(root, ruta_evidencia):
    """Muestra la imagen de evidencia en una ventana emergente o la abre en el visor del sistema."""
    if not ruta_evidencia or not os.path.exists(ruta_evidencia):
        messagebox.showinfo("Sin evidencia", "Este justificante no tiene imagen de evidencia adjunta.", parent=root)
        return

    win = tk.Toplevel(root)
    win.title(f"Evidencia de justificante · {os.path.basename(ruta_evidencia)}")
    win.configure(bg="#07111F")
    win.transient(root)
    win.geometry("680x520")

    tk.Label(
        win,
        text=f"Archivo: {os.path.basename(ruta_evidencia)}",
        bg="#060D17",
        fg="#F8FAFC",
        font=("Segoe UI", 10, "bold"),
        padx=14,
        pady=10,
    ).pack(fill="x")

    cont = tk.Frame(win, bg="#0F1E36", padx=14, pady=14)
    cont.pack(fill="both", expand=True)

    img = None
    try:
        from PIL import Image, ImageTk
        pil_img = Image.open(ruta_evidencia)
        pil_img.thumbnail((620, 390))
        img = ImageTk.PhotoImage(pil_img)
    except Exception:
        try:
            img = tk.PhotoImage(file=ruta_evidencia)
            w_img, h_img = img.width(), img.height()
            factor = max(1, w_img // 620, h_img // 390)
            if factor > 1:
                img = img.subsample(factor, factor)
        except tk.TclError:
            img = None

    if img is not None:
        lbl_img = tk.Label(cont, image=img, bg="#0F1E36")
        lbl_img.image = img
        lbl_img.pack(expand=True)
    else:
        tk.Label(
            cont,
            text="Vista previa directa no compatible con este archivo JPG; se abrirá con el visor del sistema.",
            bg="#0F1E36",
            fg="#F8FAFC",
            font=("Segoe UI", 9),
        ).pack(pady=20)
        try:
            import subprocess
            if sys.platform.startswith("win"):
                os.startfile(ruta_evidencia)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", ruta_evidencia])
            else:
                subprocess.Popen(["xdg-open", ruta_evidencia])
        except Exception:
            pass


def obtener_rango_semana_actual(ref_fecha=None):
    """Devuelve (lunes_str, domingo_str) de la semana actual (Lunes a Domingo)."""
    hoy_dt = ref_fecha or date.today()
    lunes = hoy_dt - timedelta(days=hoy_dt.weekday())
    domingo = lunes + timedelta(days=6)
    return lunes.isoformat(), domingo.isoformat()


def _cargar_campanas_vistas():
    try:
        if os.path.isfile(ARCHIVO_CAMPANAS_VISTAS):
            with open(ARCHIVO_CAMPANAS_VISTAS, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _guardar_campanas_vistas(data):
    try:
        with open(ARCHIVO_CAMPANAS_VISTAS, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _clave_campana_vista(lunes_str, color, grupos_filtro=None):
    scope = ",".join(str(g) for g in grupos_filtro) if grupos_filtro else "direccion"
    return f"{lunes_str}|{color}|{scope}"


def _huella_alumnos_campana(lista):
    return ",".join(str(int(x[0])) for x in sorted(lista, key=lambda r: int(r[0])))


def campana_ya_vista(lunes_str, color, lista, grupos_filtro=None):
    """True si esta campana ya se abrió con exactamente los mismos alumnos de la semana."""
    if not lista:
        return True
    vistas = _cargar_campanas_vistas()
    clave = _clave_campana_vista(lunes_str, color, grupos_filtro)
    return vistas.get(clave) == _huella_alumnos_campana(lista)


def marcar_campana_vista(lunes_str, color, lista, grupos_filtro=None):
    vistas = _cargar_campanas_vistas()
    clave = _clave_campana_vista(lunes_str, color, grupos_filtro)
    vistas[clave] = _huella_alumnos_campana(lista) if lista else ""
    # Limpia semanas viejas (conserva solo la actual)
    prefijo = f"{lunes_str}|"
    vistas = {k: v for k, v in vistas.items() if k.startswith(prefijo) or k == clave}
    _guardar_campanas_vistas(vistas)


def clasificar_alumnos_campanas(alumnos_lista, asistencias_semana=None):
    """Clasifica alumnos en:
    - verde: 1 falta en la semana
    - amarillo: 2 faltas o 2 retardos en la semana
    - rojo: más de 2 faltas o más de 2 retardos en una misma semana
    """
    asistencias_semana = asistencias_semana or {}
    verde, amarillo, rojo = [], [], []

    for fila in alumnos_lista:
        ident = fila[0]
        nombre = fila[1]
        grupo = fila[2]
        ret_tot = fila[3]
        fal_tot = fila[4]
        ret_sem, fal_sem = asistencias_semana.get(ident, (0, 0))

        if fal_sem > 2 or ret_sem > 2:
            rojo.append((ident, nombre, grupo, ret_sem, fal_sem, "Más de 2 faltas o retardos en la semana"))
        elif fal_sem == 2 or ret_sem == 2:
            amarillo.append((ident, nombre, grupo, ret_sem, fal_sem, "2 faltas o 2 retardos en la semana"))
        elif fal_sem == 1:
            verde.append((ident, nombre, grupo, ret_sem, fal_sem, "1 falta en la semana"))

    return {"verde": verde, "amarillo": amarillo, "rojo": rojo}


def obtener_datos_campanas_mysql(grupos_filtro=None):
    """Consulta MySQL y devuelve (conteos, listas_por_color, lunes_str, domingo_str)."""
    lunes_str, domingo_str = obtener_rango_semana_actual()
    alumnos = []
    asistencias_semana = {}

    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        if grupos_filtro:
            ph = ",".join(["%s"] * len(grupos_filtro))
            cur.execute(
                f"SELECT id, nombre, grupo, retardos, faltas FROM alumnos WHERE grupo IN ({ph}) ORDER BY grupo, nombre",
                tuple(grupos_filtro),
            )
        else:
            cur.execute("SELECT id, nombre, grupo, retardos, faltas FROM alumnos ORDER BY grupo, nombre")
        alumnos = ordenar_alumnos_por_apellido(cur.fetchall())

        ids = [a[0] for a in alumnos]
        if ids:
            ph_ids = ",".join(["%s"] * len(ids))
            cur.execute(
                f"""
                SELECT alumno_id,
                       SUM(CASE WHEN estado='Retardo' THEN 1 ELSE 0 END) AS ret_sem,
                       SUM(CASE WHEN estado='Falta' THEN 1 ELSE 0 END) AS fal_sem
                FROM asistencias
                WHERE fecha BETWEEN %s AND %s AND alumno_id IN ({ph_ids})
                GROUP BY alumno_id
                """,
                (lunes_str, domingo_str, *ids),
            )
            for al_id, r_s, f_s in cur.fetchall():
                asistencias_semana[int(al_id)] = (int(r_s or 0), int(f_s or 0))
    except MySQLError:
        pass
    finally:
        cerrar_conexion(db, cur)

    listas = clasificar_alumnos_campanas(alumnos, asistencias_semana)
    conteos = {k: len(v) for k, v in listas.items()}
    return conteos, listas, lunes_str, domingo_str


def crear_barra_campanas_semaforo(app, parent, grupos_filtro=None):
    """Crea los 3 botones con signo de campana solo en color, sin recuadro ni fondo."""
    conteos, listas, lunes_str, domingo_str = obtener_datos_campanas_mysql(grupos_filtro=grupos_filtro)
    bg_barra = parent.cget("bg") if hasattr(parent, "cget") else app.WHITE

    config_botones = [
        (
            "verde",
            "#16A34A",
            app.GREEN_SOFT,
            "Aviso Verde · 1 falta en la semana",
            "Alumnos con 1 falta en la semana",
        ),
        (
            "amarillo",
            "#EAB308",
            app.YELLOW_SOFT,
            "Aviso Amarillo · 2 faltas o 2 retardos",
            "Alumnos con 2 faltas o 2 retardos en la semana",
        ),
        (
            "rojo",
            "#DC2626",
            app.RED_SOFT,
            "Aviso Rojo · >2 faltas o retardos en la semana",
            "Alumnos con más de 2 faltas o retardos en una misma semana",
        ),
    ]

    contenedor = tk.Frame(parent, bg=bg_barra, bd=0, highlightthickness=0)
    for clave, col_campana, bg_aviso, titulo_modal, sub_modal in config_botones:
        lst_actual = listas.get(clave, [])
        cant = len(lst_actual)
        ya_vista = campana_ya_vista(lunes_str, clave, lst_actual, grupos_filtro)
        # El número solo aparece si hay alumnos y aún no se abrió esta notificación
        texto_btn = f"🔔 {cant}" if (cant and not ya_vista) else "🔔"

        def _abrir_notificacion(
            c=clave,
            t=titulo_modal,
            s=sub_modal,
            b_aviso=bg_aviso,
            lst=lst_actual,
            lun=lunes_str,
            dom=domingo_str,
            btn_ref=None,
        ):
            # Marca como leída al abrir (desaparece el número de la campana)
            marcar_campana_vista(lun, c, lst, grupos_filtro)
            if btn_ref is not None:
                try:
                    btn_ref.configure(text="🔔")
                except tk.TclError:
                    pass

            win = tk.Toplevel(app.root)
            win.title(t)
            win.configure(bg=app.BG)
            win.transient(app.root)
            win.geometry("620x420")
            try:
                win.minsize(480, 320)
            except tk.TclError:
                pass

            head = tk.Frame(win, bg=app.NAVY, padx=16, pady=12)
            head.pack(fill="x")
            tk.Label(head, text=t, bg=app.NAVY, fg=app.TEXT_NAV, font=("Segoe UI", 12, "bold")).pack(anchor="w")
            tk.Label(head, text=f"{s} · Semana {lun} al {dom}", bg=app.NAVY, fg=app.TEAL, font=("Segoe UI", 8)).pack(anchor="w")

            body = tk.Frame(win, bg=app.BG, padx=16, pady=12)
            body.pack(fill="both", expand=True)

            tk.Label(
                body,
                text=f"Total en esta notificación: {len(lst)} alumno(s)",
                bg=b_aviso,
                fg=texto_legible_sobre(b_aviso),
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=6,
                anchor="w",
            ).pack(fill="x", pady=(0, 8))

            frame_t = tk.Frame(body, bg=app.WHITE, highlightbackground=app.BORDER, highlightthickness=1)
            frame_t.pack(fill="both", expand=True)
            cols = ("ID", "Alumno", "Grupo", "Retardos Sem.", "Faltas Sem.", "Criterio")
            tv = ttk.Treeview(frame_t, columns=cols, show="headings", height=8)
            vs = ttk.Scrollbar(frame_t, orient="vertical", command=tv.yview)
            tv.configure(yscrollcommand=vs.set)
            vs.pack(side="right", fill="y")
            tv.pack(side="left", fill="both", expand=True)
            for col in cols:
                tv.heading(col, text=col)
                tv.column(
                    col,
                    width=180 if col in ("Alumno", "Criterio") else 80,
                    anchor="w" if col in ("Alumno", "Criterio") else "center",
                )
            if lst:
                for fila in lst:
                    tv.insert("", "end", values=fila)
            else:
                tk.Label(
                    body,
                    text="No hay alumnos en este aviso por ahora.",
                    bg=app.BG,
                    fg=app.MUTED,
                    font=("Segoe UI", 9),
                ).pack(anchor="w", pady=(8, 0))

            pie = tk.Frame(win, bg=app.WHITE, padx=16, pady=10, highlightbackground=app.BORDER, highlightthickness=1)
            pie.pack(fill="x")
            tk.Button(
                pie,
                text="Cerrar",
                command=win.destroy,
                bg=app.DARK,
                fg=app.TEXT_NAV,
                font=("Segoe UI", 9, "bold"),
                bd=0,
                padx=14,
                pady=7,
                cursor="hand2",
                relief="flat",
            ).pack(side="right")

        btn = tk.Button(
            contenedor,
            text=texto_btn,
            bg=bg_barra,
            fg=col_campana,
            activebackground=bg_barra,
            activeforeground=col_campana,
            font=("Segoe UI", 10, "bold"),
            bd=0,
            padx=4,
            pady=2,
            relief="flat",
            cursor="hand2",
            highlightthickness=0,
        )

        def _cmd(b=btn, c=clave, t=titulo_modal, s=sub_modal, ba=bg_aviso, lst=lst_actual, lun=lunes_str, dom=domingo_str):
            _abrir_notificacion(c=c, t=t, s=s, b_aviso=ba, lst=lst, lun=lun, dom=dom, btn_ref=b)

        btn.configure(command=_cmd)
        btn.pack(side="left", padx=(0, 4))

    return contenedor


def aplicar_borde_alerta_tabla(tabla, modo_oscuro=False, rojo="#DC2626", col_estado=None):
    """Marca visualmente las filas de alerta DENTRO de la tabla.

    Un Treeview no permite borde por fila, así que cada fila de alerta lleva el texto en
    negrita con el color de su alerta (rojo / amarillo) y un punto de color "●" al inicio
    de la celda de estado."""
    try:
        if modo_oscuro:
            color_falta, color_retardo = "#F87171", "#FACC15"
        else:
            color_falta, color_retardo = "#B91C1C", "#854D0E"
        fuente = ("Segoe UI", 9, "bold")
        tabla.tag_configure("falta", foreground=color_falta, font=fuente)
        tabla.tag_configure("retardo", foreground=color_retardo, font=fuente)
        if col_estado is None:
            return
        for item in tabla.get_children():
            etiquetas = tabla.item(item, "tags") or ()
            if "falta" not in etiquetas and "retardo" not in etiquetas:
                continue
            valores = list(tabla.item(item, "values"))
            if col_estado < len(valores) and not str(valores[col_estado]).startswith("●"):
                valores[col_estado] = f"● {valores[col_estado]}"
                tabla.item(item, values=valores)
    except tk.TclError:
        pass


_PARTICULAS_APELLIDO = {"de", "del", "la", "las", "los", "y", "san", "santa", "van", "von", "da", "di"}


def _sin_acentos(texto):
    return "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn")


def clave_orden_apellido(nombre_completo):
    """Clave para ordenar alfabéticamente empezando por el apellido.

    Los nombres se guardan como "Nombre(s) Apellido1 Apellido2": se toman los dos últimos
    términos como apellidos (con sus partículas: "de la", "del"...) y el resto como nombre(s).
    Ejemplo: "Camila Ortiz Mendoza" -> ("ortiz mendoza", "camila")."""
    partes = str(nombre_completo or "").split()
    if len(partes) >= 3:
        corte = len(partes) - 2
    elif len(partes) == 2:
        corte = 1
    else:
        corte = 0
    while corte > 0 and partes[corte - 1].casefold() in _PARTICULAS_APELLIDO:
        corte -= 1
    apellidos = " ".join(partes[corte:])
    nombres = " ".join(partes[:corte])
    return (_sin_acentos(apellidos).casefold(), _sin_acentos(nombres).casefold())


def ordenar_alumnos_por_apellido(filas):
    """Ordena filas (id, nombre, grupo, ...) por grupo y luego por apellido."""
    return sorted(filas, key=lambda f: (str(f[2]), clave_orden_apellido(f[1])))


def azul_claro_menu(color_base, nivel="acento"):
    """Tono claro con el mismo matiz del fondo del menú lateral (azul clarito en el tema azul)
    para que los textos secundarios se lean mejor sobre el fondo oscuro."""
    import colorsys
    try:
        r, g, b = (int(color_base[i:i + 2], 16) / 255 for i in (1, 3, 5))
    except (TypeError, ValueError):
        return "#BFDBFE"
    h, _l, sat = colorsys.rgb_to_hls(r, g, b)
    if nivel == "acento":
        rr, gg, bb = colorsys.hls_to_rgb(h, 0.80, max(sat, 0.65))
    else:
        rr, gg, bb = colorsys.hls_to_rgb(h, 0.88, max(min(sat, 0.8), 0.55))
    return "#{:02X}{:02X}{:02X}".format(int(rr * 255), int(gg * 255), int(bb * 255))


def paleta_base_para(colores_personalizados, modo_oscuro=False):
    """Devuelve la paleta completa (base + personalización) sin mezclar claro y oscuro.

    Una paleta guardada solo trae 6 colores; si se aplicaba sobre el tema claro
    (o al revés) quedaba una combinación mezclada. Aquí se elige la base según
    la luminosidad del fondo guardado y luego se aplican los colores del usuario."""
    base_nombre = "oscuro" if modo_oscuro else "claro"
    if isinstance(colores_personalizados, dict):
        ref = colores_personalizados.get("WHITE") or colores_personalizados.get("BG")
        if ref:
            base_nombre = "oscuro" if _color_claro_o_oscuro(ref) == "claro" else "claro"
    t = dict(TEMAS[base_nombre])
    if isinstance(colores_personalizados, dict):
        t.update(colores_personalizados)
    return t


def paleta_inicial_para_login(colores_guardados):
    """Al iniciar sesión se arranca en modo claro: una paleta guardada oscura se ignora."""
    if not isinstance(colores_guardados, dict):
        return None
    ref = colores_guardados.get("WHITE") or colores_guardados.get("BG")
    if ref and _color_claro_o_oscuro(ref) == "claro":
        return None
    return colores_guardados


def _ruta_ultimo_usuario():
    return os.path.join(BASE_DIR, "ultimo_usuario.txt")


def cargar_ultimo_usuario():
    try:
        with open(_ruta_ultimo_usuario(), "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def guardar_ultimo_usuario(usuario, recordar):
    """Guarda (o borra) solo el nombre de usuario; nunca la contraseña."""
    try:
        if recordar:
            with open(_ruta_ultimo_usuario(), "w", encoding="utf-8") as f:
                f.write(usuario.strip())
        elif os.path.exists(_ruta_ultimo_usuario()):
            os.remove(_ruta_ultimo_usuario())
    except OSError:
        pass


def cargar_preferencia_usuario_mysql(usuario):
    """Carga un diccionario de colores guardado en MySQL para el usuario, o None si no existe."""
    if not usuario:
        return None
    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor(dictionary=True)
        cur.execute(
            "SELECT colores FROM preferencias_usuario WHERE usuario=%s",
            (usuario.strip(),),
        )
        fila = cur.fetchone()
        if fila and fila.get("colores"):
            raw = fila["colores"]
            datos = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            if isinstance(datos, dict):
                return datos
            if isinstance(datos, list) and len(datos) == 6:
                fondo, oscuro, acento, seleccion, texto, blanco = datos
                return {
                    "BG": fondo,
                    "NAVY": oscuro,
                    "DARK": oscuro,
                    "PURPLE": acento,
                    "LAVENDER": seleccion,
                    "TEXT_MAIN": texto,
                    "TEXT_SOFT": texto,
                    "WHITE": blanco,
                }
    except (MySQLError, ValueError, TypeError, json.JSONDecodeError):
        pass
    finally:
        cerrar_conexion(db, cur)
    return None


def guardar_preferencia_usuario_mysql(usuario, colores_dict):
    """Guarda o actualiza los colores personalizados del usuario en MySQL."""
    if not usuario:
        return False
    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        cur.execute(
            """
            INSERT INTO preferencias_usuario (usuario, colores)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE colores=VALUES(colores)
            """,
            (usuario.strip(), json.dumps(colores_dict)),
        )
        db.commit()
        return True
    except MySQLError as e:
        messagebox.showerror("Error al guardar colores", f"No se pudo guardar en MySQL:\n{e}")
        return False
    finally:
        cerrar_conexion(db, cur)


def construir_bloque_personalizacion_colores(app, parent, usuario_clave, al_guardar_callback):
    """Crea un panel de personalización de colores (presets + selector individual + vista previa + MySQL)."""
    campos_colores = [
        ("Fondo general", "BG"),
        ("Barra superior y menú", "NAVY"),
        ("Botones y acentos", "PURPLE"),
        ("Opción seleccionada", "LAVENDER"),
        ("Texto principal", "TEXT_MAIN"),
        ("Tarjetas y paneles", "WHITE"),
    ]

    valores = {clave: getattr(app, clave) for _, clave in campos_colores}
    extras = {}  # resto de colores del preset (menú activo, bordes, etc.) para que el tema quede completo
    muestras = {}

    tk.Label(
        parent,
        text=f"Tema personalizado para: {usuario_clave}",
        bg=app.WHITE,
        fg=app.PURPLE,
        font=("Segoe UI", 10, "bold"),
    ).pack(anchor="w", pady=(0, 8))

    fila_preset = tk.Frame(parent, bg=app.WHITE)
    fila_preset.pack(fill="x", pady=(0, 10))
    tk.Label(
        fila_preset,
        text="Tema prediseñado:",
        bg=app.WHITE,
        fg=app.TEXT_MAIN,
        font=("Segoe UI", 9, "bold"),
    ).pack(side="left", padx=(0, 8))

    combo_tema = ttk.Combobox(
        fila_preset, values=list(PALETAS_USUARIO.keys()), state="readonly", width=24
    )
    combo_tema.set("Institucional")
    combo_tema.pack(side="left", padx=(0, 8))

    vista_previa = tk.Frame(
        parent,
        bg=valores["WHITE"],
        padx=14,
        pady=12,
        highlightthickness=1,
        highlightbackground=app.BORDER,
    )
    lbl_vp_titulo = tk.Label(
        vista_previa,
        text="Vista previa del tema",
        bg=valores["WHITE"],
        fg=valores["TEXT_MAIN"],
        font=("Segoe UI", 10, "bold"),
    )
    lbl_vp_titulo.pack(anchor="w")
    lbl_vp_btn = tk.Label(
        vista_previa,
        text="Botón y acento de ejemplo",
        bg=valores["PURPLE"],
        fg=texto_legible_sobre(valores["PURPLE"]),
        padx=12,
        pady=6,
        font=("Segoe UI", 8, "bold"),
    )
    lbl_vp_btn.pack(anchor="w", pady=(6, 0))

    def refrescar_muestras_y_previa():
        for _, k in campos_colores:
            col = valores[k]
            muestras[k].configure(text=col, bg=col, fg=texto_legible_sobre(col))
        vista_previa.configure(bg=valores["WHITE"], highlightbackground=valores["PURPLE"])
        lbl_vp_titulo.configure(bg=valores["WHITE"], fg=valores["TEXT_MAIN"])
        lbl_vp_btn.configure(bg=valores["PURPLE"], fg=texto_legible_sobre(valores["PURPLE"]))

    def aplicar_preset():
        paleta = PALETAS_USUARIO.get(combo_tema.get())
        if not paleta:
            return
        extras.clear()
        for k, v in paleta.items():
            if k in valores:
                valores[k] = v
            else:
                extras[k] = v
        refrescar_muestras_y_previa()

    app.boton(fila_preset, "Cargar tema", aplicar_preset, app.PURPLE, texto_legible_sobre(app.PURPLE), True).pack(side="left")

    for etiqueta, clave in campos_colores:
        fila = tk.Frame(parent, bg=app.WHITE)
        fila.pack(fill="x", pady=3)
        tk.Label(
            fila,
            text=etiqueta,
            bg=app.WHITE,
            fg=app.TEXT_MAIN,
            font=("Segoe UI", 9),
            width=24,
            anchor="w",
        ).pack(side="left")

        muestra = tk.Label(
            fila,
            text=valores[clave],
            bg=valores[clave],
            fg=texto_legible_sobre(valores[clave]),
            width=12,
            relief="solid",
            bd=1,
            font=("Segoe UI", 8, "bold"),
        )
        muestra.pack(side="right", padx=(8, 0))
        muestras[clave] = muestra

        def _elegir(k=clave):
            elegido = colorchooser.askcolor(color=valores[k], title=f"Elegir color · {k}")
            if elegido and elegido[1]:
                valores[k] = elegido[1]
                refrescar_muestras_y_previa()

        app.boton(fila, "Elegir", _elegir, app.DARK, app.TEXT_NAV, True).pack(side="right")

    vista_previa.pack(fill="x", pady=(10, 10))

    def guardar_y_aplicar():
        datos_tema = {**extras, **valores}
        if guardar_preferencia_usuario_mysql(usuario_clave, datos_tema):
            al_guardar_callback(datos_tema)
            messagebox.showinfo("Tema guardado", f"Colores guardados en MySQL para '{usuario_clave}'.")

    def restablecer_predeterminado():
        base = TEMAS["oscuro"] if app.modo_oscuro else TEMAS["claro"]
        extras.clear()
        for k in valores:
            if k in base:
                valores[k] = base[k]
        refrescar_muestras_y_previa()
        if guardar_preferencia_usuario_mysql(usuario_clave, valores):
            al_guardar_callback(valores)

    barra_btn = tk.Frame(parent, bg=app.WHITE)
    barra_btn.pack(fill="x")
    app.boton(barra_btn, "Guardar y aplicar colores", guardar_y_aplicar, app.GOLD, "#FFFFFF", True).pack(side="left", padx=(0, 8))
    app.boton(barra_btn, "Restablecer por defecto", restablecer_predeterminado, app.BG, app.TEXT_MAIN, True).pack(side="left")


def parsear_filas_masivas(texto_csv, encabezados_esperados):
    """Parsea texto CSV (o pegado desde Excel/bloc) y omite la fila de encabezado si coincide."""
    limpio = texto_csv.strip()
    if not limpio:
        return []
    muestra = limpio.splitlines()[0]
    delimitador = ";" if muestra.count(";") > muestra.count(",") else ","
    lector = csv.reader(io.StringIO(limpio), delimiter=delimitador)
    filas = [[celda.strip() for celda in fila] for fila in lector if any(c.strip() for c in fila)]
    if not filas:
        return []
    primera_lower = [c.lower() for c in filas[0]]
    esperados_lower = [e.lower() for e in encabezados_esperados]
    if primera_lower == esperados_lower or (
        len(primera_lower) >= 2
        and primera_lower[0] == esperados_lower[0]
        and primera_lower[1] == esperados_lower[1]
    ):
        filas = filas[1:]
    return filas


def abrir_modal_carga_masiva(parent_app, titulo, descripcion, columnas_csv, ejemplo_filas, callback_procesar):
    """Ventana modal reutilizable para importar registros en lote desde archivo CSV o texto pegado."""
    bg = parent_app.BG
    white = parent_app.WHITE
    navy = parent_app.NAVY
    gold = parent_app.GOLD
    dark = parent_app.DARK
    teal = parent_app.TEAL
    border = parent_app.BORDER
    fg_main = parent_app.TEXT_MAIN

    win = tk.Toplevel(parent_app.root)
    win.title(titulo)
    win.configure(bg=bg)
    win.transient(parent_app.root)
    win.grab_set()
    win.geometry("660x540")
    win.minsize(480, 400)

    franja = tk.Frame(win, bg=navy, padx=18, pady=12)
    franja.pack(fill="x")
    tk.Label(franja, text=titulo, bg=navy, fg=parent_app.TEXT_NAV, font=("Segoe UI", 13, "bold")).pack(anchor="w")
    tk.Label(franja, text=descripcion, bg=navy, fg=teal, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))
    tk.Frame(win, bg=gold, height=2).pack(fill="x")

    cuerpo = tk.Frame(win, bg=bg, padx=18, pady=14)
    cuerpo.pack(fill="both", expand=True)

    tk.Label(
        cuerpo,
        text=f"Columnas esperadas: {', '.join(columnas_csv)}",
        bg=bg,
        fg=fg_main,
        font=("Segoe UI", 9, "bold"),
    ).pack(anchor="w", pady=(0, 6))

    barra_arch = tk.Frame(cuerpo, bg=bg)
    barra_arch.pack(fill="x", pady=(0, 8))

    txt = tk.Text(
        cuerpo,
        height=11,
        font=("Consolas", 9),
        bg=white,
        fg=fg_main,
        insertbackground=fg_main,
        relief="flat",
        highlightthickness=1,
        highlightbackground=border,
        highlightcolor=parent_app.PURPLE,
        bd=0,
        padx=8,
        pady=8,
    )
    txt.pack(fill="both", expand=True)

    texto_ejemplo = "\n".join([",".join(columnas_csv)] + [",".join(f) for f in ejemplo_filas])
    txt.insert("1.0", texto_ejemplo)

    def cargar_archivo():
        ruta = filedialog.askopenfilename(
            parent=win,
            title="Seleccionar archivo CSV",
            filetypes=[("Archivos CSV", "*.csv"), ("Archivos de texto", "*.txt"), ("Todos los archivos", "*.*")],
        )
        if not ruta:
            return
        try:
            contenido = Path(ruta).read_text(encoding="utf-8-sig")
            txt.delete("1.0", "end")
            txt.insert("1.0", contenido)
        except OSError as e:
            messagebox.showerror("Error al leer archivo", str(e), parent=win)

    def descargar_plantilla():
        ruta = filedialog.asksaveasfilename(
            parent=win,
            title="Guardar plantilla CSV",
            defaultextension=".csv",
            initialfile="plantilla_carga_masiva.csv",
            filetypes=[("Archivos CSV", "*.csv")],
        )
        if not ruta:
            return
        try:
            with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(columnas_csv)
                w.writerows(ejemplo_filas)
            messagebox.showinfo("Plantilla guardada", f"Plantilla creada en:\n{ruta}", parent=win)
        except OSError as e:
            messagebox.showerror("Error al guardar", str(e), parent=win)

    parent_app.boton(barra_arch, "Cargar CSV", cargar_archivo, dark, parent_app.TEXT_NAV, True).pack(side="left", padx=(0, 8))
    parent_app.boton(barra_arch, "Descargar plantilla", descargar_plantilla, parent_app.BLUE_SOFT, texto_legible_sobre(parent_app.BLUE_SOFT), True).pack(side="left")

    pie = tk.Frame(win, bg=white, padx=18, pady=12, highlightbackground=border, highlightthickness=1)
    pie.pack(fill="x", side="bottom")

    def ejecutar():
        filas = parsear_filas_masivas(txt.get("1.0", "end"), columnas_csv)
        if not filas:
            messagebox.showwarning("Sin datos", "Agrega al menos una fila válida para importar.", parent=win)
            return
        resumen = callback_procesar(filas)
        if resumen is not None:
            win.destroy()

    parent_app.boton(pie, "Cancelar", win.destroy, bg, fg_main, True).pack(side="right", padx=(8, 0))
    parent_app.boton(pie, "Importar registros", ejecutar, gold, "#FFFFFF", True).pack(side="right")


# ----------------------------------------------------------
# Exportación e impresión en PDF con plantillas (sin librerías externas)
# ----------------------------------------------------------
_TXT_ANCHOS = (
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 "
    "556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 "
    "667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 "
    "278 278 278 469 556 333 "
    "556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 "
    "334 260 334 584"
)
_ANCHOS_HELV = [int(v) for v in _TXT_ANCHOS.split()]  # caracteres 32..126

PLANTILLAS_PDF = {
    "general": {
        "color": "#1E3A8A",
        "firmas": ["Nombre y firma del responsable", "Vo. Bo. Dirección escolar"],
        "nota": "",
    },
    "asistencia": {
        "color": "#15803D",
        "firmas": ["Nombre y firma del docente", "Vo. Bo. Dirección escolar"],
        "nota": "A = Asistencia · F = Falta · R = Retardo · J = Justificante. Regla institucional: 3 retardos equivalen a 1 falta.",
    },
    "alumnos": {
        "color": "#1E3A8A",
        "firmas": ["Nombre y firma del docente", "Vo. Bo. Dirección escolar"],
        "nota": "Lista oficial de alumnos con acumulado de retardos y faltas del ciclo escolar en curso.",
    },
    "incidencias": {
        "color": "#B91C1C",
        "firmas": ["Docente que reporta", "Dirección escolar", "Madre, padre o tutor/a (enterado/a)"],
        "nota": "Reporte de incidencias de conducta registradas en el Sistema de Alerta Temprana.",
    },
    "justificantes": {
        "color": "#0369A1",
        "firmas": ["Nombre y firma del docente", "Dirección escolar"],
        "nota": "Relación de justificantes recibidos y su estado de validación.",
    },
    "comunicados": {
        "color": "#1E3A8A",
        "firmas": ["Dirección escolar"],
        "nota": "",
    },
    "calendario": {
        "color": "#0F766E",
        "firmas": ["Dirección escolar"],
        "nota": "Calendario de actividades escolares: juntas, suspensiones y eventos.",
    },
    "mensajes": {
        "color": "#1E3A8A",
        "firmas": ["Nombre y firma del docente", "Dirección escolar"],
        "nota": "",
    },
    "alertas": {
        "color": "#B91C1C",
        "firmas": ["Dirección escolar"],
        "nota": "Alumnos que alcanzaron el umbral de 3 faltas o 3 retardos.",
    },
}


def _ancho_texto_pdf(texto, tam, negrita=False):
    total = 0
    for ch in str(texto):
        o = ord(ch)
        if o < 32 or o > 126:
            base = unicodedata.normalize("NFD", ch)[:1]
            o = ord(base) if base else 63
        total += _ANCHOS_HELV[o - 32] if 32 <= o <= 126 else 556
    return total * tam / 1000.0 * (1.06 if negrita else 1.0)


def _partir_texto_pdf(texto, tam, ancho_max, negrita=False):
    """Divide un texto en líneas que caben en ancho_max."""
    lineas = []
    for parrafo in str(texto if texto is not None else "").replace("\r", "").split("\n"):
        actual = ""
        for palabra in parrafo.split(" "):
            candidata = palabra if not actual else actual + " " + palabra
            if _ancho_texto_pdf(candidata, tam, negrita) <= ancho_max:
                actual = candidata
                continue
            if actual:
                lineas.append(actual)
                actual = ""
            while _ancho_texto_pdf(palabra, tam, negrita) > ancho_max and len(palabra) > 1:
                corte = len(palabra) - 1
                while corte > 1 and _ancho_texto_pdf(palabra[:corte], tam, negrita) > ancho_max:
                    corte -= 1
                lineas.append(palabra[:corte])
                palabra = palabra[corte:]
            actual = palabra
        lineas.append(actual)
    return lineas or [""]


def _rgb_pdf(color):
    try:
        c = color.lstrip("#")
        return " ".join(f"{int(c[i:i + 2], 16) / 255:.3f}" for i in (0, 2, 4))
    except (ValueError, AttributeError):
        return "0 0 0"


class _PdfDoc:
    def __init__(self, ancho, alto):
        self.w = ancho
        self.h = alto
        self.paginas = []
        self.ops = None

    def nueva_pagina(self):
        self.ops = []
        self.paginas.append(self.ops)

    @staticmethod
    def _esc(texto):
        s = str(texto).replace("●", "•")
        b = s.encode("cp1252", "replace").decode("latin-1")
        return b.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def rect(self, x, y_top, w, h, relleno=None, borde=None, grosor=0.5):
        y = self.h - y_top - h
        if relleno:
            self.ops.append(f"{_rgb_pdf(relleno)} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")
        if borde:
            self.ops.append(f"{_rgb_pdf(borde)} RG {grosor} w {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")

    def linea(self, x1, y1_top, x2, y2_top, color="#000000", grosor=0.5):
        self.ops.append(
            f"{_rgb_pdf(color)} RG {grosor} w {x1:.2f} {self.h - y1_top:.2f} m {x2:.2f} {self.h - y2_top:.2f} l S"
        )

    def texto(self, x, y_top, s, tam=10, negrita=False, cursiva=False, color="#000000"):
        fuente = "F2" if negrita else ("F3" if cursiva else "F1")
        self.ops.append(
            f"BT /{fuente} {tam} Tf {_rgb_pdf(color)} rg {x:.2f} {self.h - y_top:.2f} Td ({self._esc(s)}) Tj ET"
        )

    def texto_der(self, x_der, y_top, s, tam=10, negrita=False, cursiva=False, color="#000000"):
        self.texto(x_der - _ancho_texto_pdf(s, tam, negrita), y_top, s, tam, negrita, cursiva, color)

    def texto_centro(self, x_centro, y_top, s, tam=10, negrita=False, cursiva=False, color="#000000"):
        self.texto(x_centro - _ancho_texto_pdf(s, tam, negrita) / 2.0, y_top, s, tam, negrita, cursiva, color)

    def guardar(self, ruta):
        n = len(self.paginas)
        objetos = []
        objetos.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{6 + 2 * i} 0 R" for i in range(n))
        objetos.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode("ascii"))
        for base in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"):
            objetos.append(
                f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding /WinAnsiEncoding >>".encode("ascii")
            )
        for i, ops in enumerate(self.paginas):
            flujo = "\n".join(ops).encode("latin-1", "replace")
            objetos.append(
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.w:.0f} {self.h:.0f}] "
                    f"/Contents {7 + 2 * i} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>"
                ).encode("ascii")
            )
            objetos.append(b"<< /Length " + str(len(flujo)).encode("ascii") + b" >>\nstream\n" + flujo + b"\nendstream")
        salida = bytearray(b"%PDF-1.4\n")
        offsets = []
        for idx, cuerpo in enumerate(objetos, start=1):
            offsets.append(len(salida))
            salida += f"{idx} 0 obj\n".encode("ascii") + cuerpo + b"\nendobj\n"
        xref = len(salida)
        salida += f"xref\n0 {len(objetos) + 1}\n".encode("ascii") + b"0000000000 65535 f \n"
        for off in offsets:
            salida += f"{off:010d} 00000 n \n".encode("ascii")
        salida += f"trailer << /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
        Path(ruta).write_bytes(bytes(salida))


def generar_pdf(
    ruta,
    titulo,
    columnas,
    filas,
    plantilla="general",
    subtitulo="",
    cabecera=None,
    parrafos=None,
    resumen=None,
    pesos=None,
    orientacion=None,
    firmas=None,
    emitido_por="",
):
    """Genera un PDF con el formato de la plantilla indicada.

    columnas: lista de encabezados (puede ir vacía si solo hay párrafos).
    filas: lista de listas/tuplas. cabecera: [(etiqueta, valor)]. resumen: [(etiqueta, valor)].
    """
    cfg = PLANTILLAS_PDF.get(plantilla, PLANTILLAS_PDF["general"])
    color = cfg["color"]
    columnas = [str(c) for c in (columnas or [])]
    filas = [[("" if v is None else str(v)) for v in f] for f in (filas or [])]
    firmas = firmas if firmas is not None else cfg["firmas"]
    if orientacion is None:
        orientacion = "horizontal" if len(columnas) > 6 else "vertical"
    ancho, alto = (792, 612) if orientacion == "horizontal" else (612, 792)
    mi = 40
    util = ancho - 2 * mi
    pie_y = alto - 46
    ahora = datetime.now()

    doc = _PdfDoc(ancho, alto)

    def encabezado(primera):
        doc.nueva_pagina()
        doc.rect(0, 0, ancho, 56, relleno=color)
        doc.rect(0, 56, ancho, 3, relleno="#C9A227")
        doc.texto(mi, 26, "PRIMARIA NEZAHUALCÓYOTL", 15, negrita=True, color="#FFFFFF")
        doc.texto(mi, 42, "Sistema de Alerta Temprana", 9, color="#E2E8F0")
        doc.texto_der(ancho - mi, 26, titulo.upper() if not primera else "DOCUMENTO OFICIAL", 8, negrita=True, color="#FFFFFF")
        doc.texto_der(ancho - mi, 42, f"Emitido: {ahora:%d/%m/%Y %H:%M}", 8, color="#E2E8F0")
        y = 82
        if primera:
            doc.texto(mi, y, titulo, 15, negrita=True, color="#0F172A")
            y += 16
            if subtitulo:
                for ln in _partir_texto_pdf(subtitulo, 9.5, util):
                    doc.texto(mi, y, ln, 9.5, cursiva=True, color="#475569")
                    y += 12
            y += 4
            if cabecera:
                col_w = util / 2.0
                filas_cab = [cabecera[i:i + 2] for i in range(0, len(cabecera), 2)]
                alto_cab = len(filas_cab) * 16 + 12
                doc.rect(mi, y, util, alto_cab, relleno="#F1F5F9", borde="#CBD5E1")
                doc.rect(mi, y, 4, alto_cab, relleno=color)
                yy = y + 17
                for par in filas_cab:
                    for j, (k, v) in enumerate(par):
                        x0 = mi + 14 + j * col_w
                        doc.texto(x0, yy, f"{k}:", 9, negrita=True, color="#334155")
                        doc.texto(x0 + _ancho_texto_pdf(f"{k}: ", 9, True) + 2, yy, str(v), 9, color="#0F172A")
                    yy += 16
                y += alto_cab + 10
            if cfg.get("nota"):
                for ln in _partir_texto_pdf(cfg["nota"], 8, util):
                    doc.texto(mi, y, ln, 8, cursiva=True, color="#64748B")
                    y += 10
                y += 4
        else:
            doc.texto(mi, y, f"{titulo} (continuación)", 10, negrita=True, color="#334155")
            y += 14
        return y

    y = encabezado(True)

    if parrafos:
        for p in parrafos:
            for ln in _partir_texto_pdf(p, 10.5, util):
                if y > pie_y - 40:
                    y = encabezado(False)
                doc.texto(mi, y, ln, 10.5, color="#0F172A")
                y += 14
            y += 6

    if columnas:
        tam = 8.5 if len(columnas) <= 8 else 7.5
        if pesos and len(pesos) == len(columnas):
            pes = [float(p) for p in pesos]
        else:
            pes = []
            for i, c in enumerate(columnas):
                mx = max([len(c)] + [len(f[i]) if i < len(f) else 0 for f in filas[:80]])
                pes.append(float(max(6, min(mx, 38))))
        factor = (util - 10) / sum(pes)
        anchos = [p * factor for p in pes]
        pad = 4
        x_cols = [mi]
        for a in anchos[:-1]:
            x_cols.append(x_cols[-1] + a)

        def cab_tabla(yy):
            doc.rect(mi, yy, util, 20, relleno=color)
            for i, c in enumerate(columnas):
                lineas = _partir_texto_pdf(c, tam, anchos[i] - 2 * pad, True)
                doc.texto(x_cols[i] + pad, yy + 13, lineas[0], tam, negrita=True, color="#FFFFFF")
            return yy + 20

        y = cab_tabla(y)
        if not filas:
            doc.rect(mi, y, util, 24, relleno="#F8FAFC", borde="#CBD5E1")
            doc.texto_centro(mi + util / 2, y + 15, "Sin registros para mostrar", 9, cursiva=True, color="#64748B")
            y += 24
        for n_fila, fila in enumerate(filas):
            celdas = []
            for i in range(len(columnas)):
                texto = fila[i] if i < len(fila) else ""
                celdas.append(_partir_texto_pdf(texto, tam, anchos[i] - 2 * pad))
            n_lin = max(len(c) for c in celdas)
            alto_fila = n_lin * (tam + 2.5) + 7
            if y + alto_fila > pie_y - 8:
                y = encabezado(False)
                y = cab_tabla(y)
            fondo = "#F8FAFC" if n_fila % 2 == 0 else "#FFFFFF"
            doc.rect(mi, y, util, alto_fila, relleno=fondo)
            doc.linea(mi, y + alto_fila, mi + util, y + alto_fila, "#E2E8F0", 0.4)
            for i, lineas in enumerate(celdas):
                yy = y + tam + 3
                est = fila[i].lstrip("● ").strip() if i < len(fila) else ""
                col_txt = "#0F172A"
                if est == "Falta" or est == "Rechazado":
                    col_txt = "#B91C1C"
                elif est == "Retardo" or est == "Pendiente":
                    col_txt = "#A16207"
                elif est in ("Presente", "Validado"):
                    col_txt = "#15803D"
                for ln in lineas:
                    doc.texto(x_cols[i] + pad, yy, ln, tam, color=col_txt)
                    yy += tam + 2.5
            y += alto_fila
        doc.linea(mi, y, mi + util, y, color, 1)
        y += 10
        doc.texto(mi, y + 4, f"Total de registros: {len(filas)}", 8.5, negrita=True, color="#334155")
        y += 16

    if resumen:
        y += 4
        if y + 22 > pie_y:
            y = encabezado(False)
        x = mi
        for k, v in resumen:
            texto = f"{k}: {v}"
            w_chip = _ancho_texto_pdf(texto, 8.5, True) + 16
            if x + w_chip > mi + util:
                x = mi
                y += 24
                if y + 22 > pie_y:
                    y = encabezado(False)
            doc.rect(x, y, w_chip, 18, relleno="#F1F5F9", borde="#CBD5E1")
            doc.texto(x + 8, y + 12, texto, 8.5, negrita=True, color="#0F172A")
            x += w_chip + 8
        y += 30

    if firmas:
        if y + 90 > pie_y:
            y = encabezado(False)
        y = max(y + 36, min(pie_y - 56, y + 60))
        n = len(firmas)
        ancho_f = util / n
        for i, f in enumerate(firmas):
            xc = mi + ancho_f * i + ancho_f / 2
            doc.linea(xc - ancho_f / 2 + 14, y, xc + ancho_f / 2 - 14, y, "#0F172A", 0.8)
            for k, ln in enumerate(_partir_texto_pdf(f, 8.5, ancho_f - 24)):
                doc.texto_centro(xc, y + 12 + k * 10, ln, 8.5, color="#334155")

    total = len(doc.paginas)
    for i, ops in enumerate(doc.paginas, start=1):
        doc.ops = ops
        doc.linea(mi, pie_y + 8, ancho - mi, pie_y + 8, "#CBD5E1", 0.6)
        pie = "Primaria Nezahualcóyotl · Sistema de Alerta Temprana"
        if emitido_por:
            pie += f" · Emitido por {emitido_por}"
        doc.texto(mi, pie_y + 22, pie, 7.5, color="#64748B")
        doc.texto_der(ancho - mi, pie_y + 22, f"Página {i} de {total}", 7.5, negrita=True, color="#334155")
    doc.guardar(ruta)


def abrir_pdf(ruta):
    try:
        if sys.platform.startswith("win"):
            os.startfile(ruta)
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", ruta])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", ruta])
        return True
    except Exception as e:
        messagebox.showerror("No se pudo abrir el PDF", str(e))
        return False


def imprimir_pdf(ruta):
    """Envía el PDF a la impresora predeterminada (o lo abre si el sistema no lo permite)."""
    try:
        import subprocess
        if sys.platform.startswith("win"):
            try:
                os.startfile(ruta, "print")
            except OSError:
                os.startfile(ruta)
        elif shutil.which("lp"):
            subprocess.Popen(["lp", ruta])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", ruta])
        else:
            subprocess.Popen(["xdg-open", ruta])
        return True
    except Exception as e:
        messagebox.showerror("No se pudo imprimir", f"{e}\n\nPuedes exportar el PDF e imprimirlo manualmente.")
        return False


def exportar_o_imprimir_pdf(app, accion, plantilla, titulo, columnas, filas, nombre_base, parent=None, **kw):
    """accion = 'exportar' (pide dónde guardar) o 'imprimir' (genera un PDF temporal y lo manda a imprimir)."""
    import tempfile
    parent = parent or app.root
    ahora = datetime.now()
    kw.setdefault("emitido_por", getattr(app, "usuario_login", "") or "Dirección")
    try:
        if accion == "imprimir":
            ruta = os.path.join(tempfile.gettempdir(), f"{nombre_base}_{ahora:%Y%m%d_%H%M%S}.pdf")
            generar_pdf(ruta, titulo, columnas, filas, plantilla=plantilla, **kw)
            imprimir_pdf(ruta)
            return ruta
        ruta = filedialog.asksaveasfilename(
            parent=parent,
            title="Guardar documento PDF",
            defaultextension=".pdf",
            initialdir=BASE_DIR,
            initialfile=f"{nombre_base}_{ahora:%Y-%m-%d}.pdf",
            filetypes=[("Documento PDF", "*.pdf")],
        )
        if not ruta:
            return None
        if not ruta.lower().endswith(".pdf"):
            ruta += ".pdf"
        generar_pdf(ruta, titulo, columnas, filas, plantilla=plantilla, **kw)
        if messagebox.askyesno("PDF guardado", f"Documento guardado en:\n{ruta}\n\n¿Deseas abrirlo ahora?", parent=parent):
            abrir_pdf(ruta)
        return ruta
    except OSError as e:
        messagebox.showerror("Error al generar PDF", str(e), parent=parent)
        return None


def datos_desde_tabla(tabla, excluir=("ID",)):
    """Lee las columnas y filas visibles de un Treeview (sin las columnas excluidas)."""
    todas = list(tabla["columns"])
    cols = [c for c in todas if c not in excluir]
    idx = [todas.index(c) for c in cols]
    filas = []
    for item in tabla.get_children():
        vals = tabla.item(item, "values")
        filas.append([re.sub(r"^[●\s]+(NUEVO · )?", "", str(vals[i])) if i < len(vals) else "" for i in idx])
    return cols, filas


def agregar_botones_pdf(
    app, barra, tabla, plantilla, titulo, nombre_base,
    subtitulo="", cabecera=None, side="left", excluir=("ID",), pesos=None, orientacion=None,
):
    """Añade a 'barra' los botones 'Exportar PDF' e 'Imprimir' para el contenido de una tabla."""

    def _ejecutar(accion):
        cols, filas = datos_desde_tabla(tabla, excluir)
        sub = subtitulo() if callable(subtitulo) else subtitulo
        cab = cabecera() if callable(cabecera) else cabecera
        exportar_o_imprimir_pdf(
            app, accion, plantilla, titulo, cols, filas, nombre_base,
            subtitulo=sub, cabecera=cab, pesos=pesos, orientacion=orientacion,
        )

    app.boton(barra, "📄 Exportar PDF", lambda: _ejecutar("exportar"), app.PURPLE, texto_legible_sobre(app.PURPLE)).pack(side=side, padx=(0, 6))
    app.boton(barra, "🖨 Imprimir", lambda: _ejecutar("imprimir"), app.DARK, app.TEXT_NAV).pack(side=side, padx=(0, 6))


class PanelDireccion:
    def __init__(self, root, modo_oscuro=False, colores_personalizados=None):
        self.root = root
        self.modo_oscuro = modo_oscuro
        self.colores_personalizados = colores_personalizados
        self.actualizar_colores()

        hoy_dt = date.today()
        self.cal_anio = hoy_dt.year
        self.cal_mes = hoy_dt.month

        self.root.title("Primaria Nezahualcóyotl | Dirección y Docentes")
        self.root.minsize(320, 480)
        self.root.configure(bg=self.BG)
        self.pagina = "Inicio"
        try:
            sw0 = int(self.root.winfo_screenwidth() or 1280)
        except tk.TclError:
            sw0 = 1280
        self._modo_layout_act = self._clasificar_ancho(sw0)
        self.compacto = self._modo_layout_act in ("xs", "sm")
        self._resize_job = None
        self._suspender_resize = False
        self._card_login_ancho = None
        self._grupo_focus = None
        inicializar_base_datos_principal()
        self.configurar_estilos()
        self.root.bind("<Configure>", self.detectar_tamano)
        self.pantalla_login()

    def actualizar_colores(self):
        t = paleta_base_para(self.colores_personalizados, self.modo_oscuro)
        self.BG = t["BG"]
        self.WHITE = t["WHITE"]
        self.NAVY = t["NAVY"]
        self.DARK = t["DARK"]
        self.PURPLE = t["PURPLE"]
        self.GOLD = t["GOLD"]
        self.GOLD_LIGHT = t.get("GOLD_LIGHT", t["GREEN_SOFT"])
        self.GOLD_DARK = t.get("GOLD_DARK", t["GOLD"])
        self.LAVENDER = t["LAVENDER"]
        self.MUTED = t["MUTED"]
        self.BORDER = t["BORDER"]
        self.BLUE_SOFT = t["BLUE_SOFT"]
        self.GREEN_SOFT = t["GREEN_SOFT"]
        self.YELLOW_SOFT = t["YELLOW_SOFT"]
        self.RED_SOFT = t["RED_SOFT"]
        self.RED = t["RED"]
        self.RED_DARK = t["RED_DARK"]
        self.TEAL = t["TEAL"]
        self.TEXT_NAV = t["TEXT_NAV"]
        self.TEXT_MAIN = t["TEXT_MAIN"]
        self.TEXT_SOFT = texto_legible_sobre(self.WHITE, "#F8FAFC", "#0F172A")

    def cambiar_tema(self):
        _aplicar_cambio_tema_sin_reconstruir(self)
        btn = getattr(self, "_btn_tema", None)
        if btn is not None:
            try:
                btn.configure(
                    text=("Modo Claro" if self.modo_oscuro else "Modo Oscuro"),
                    bg=self.BG,
                    fg=texto_legible_sobre(self.BG),
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                )
            except tk.TclError:
                pass
        if hasattr(self, "_refrescar_barra_rapida"):
            self._refrescar_barra_rapida()
        lbl = getattr(self, "lbl_top_seccion", None)
        if lbl is not None:
            try:
                if lbl.winfo_exists():
                    lbl.configure(bg=self.WHITE, fg=texto_legible_sobre(self.WHITE))
            except tk.TclError:
                pass
        lbl_sub = getattr(self, "lbl_top_sub", None)
        if lbl_sub is not None:
            try:
                if lbl_sub.winfo_exists():
                    lbl_sub.configure(bg=self.WHITE, fg=self.MUTED)
            except tk.TclError:
                pass

    def conectar(self, incluir_bd=True):
        return conectar_mysql(incluir_bd=incluir_bd)

    def configurar_estilos(self):
        s = ttk.Style()
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass

        fg_tabla = texto_legible_sobre(self.WHITE, "#F8FAFC", "#0F172A")
        bg_tabla = self.WHITE
        header_bg = self.DARK if _color_claro_o_oscuro(self.WHITE) == "claro" else "#E2E8F0"
        header_fg = self.TEXT_NAV if _color_claro_o_oscuro(header_bg) == "claro" else "#0F172A"

        s.configure(
            "Treeview",
            background=bg_tabla,
            foreground=fg_tabla,
            fieldbackground=bg_tabla,
            rowheight=40,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        s.configure(
            "Treeview.Heading",
            background=header_bg,
            foreground=header_fg,
            font=("Segoe UI", 9, "bold"),
            padding=(8, 10),
            relief="flat",
        )
        s.map(
            "Treeview",
            background=[("selected", self.PURPLE)],
            foreground=[("selected", texto_legible_sobre(self.PURPLE))],
        )

        s.configure(
            "TCombobox",
            padding=8,
            font=("Segoe UI", 9),
            fieldbackground=bg_tabla,
            background=header_bg,
            foreground=fg_tabla,
            arrowcolor=fg_tabla,
        )
        s.map(
            "TCombobox",
            fieldbackground=[("readonly", bg_tabla)],
            foreground=[("readonly", fg_tabla)],
            selectbackground=[("readonly", self.PURPLE)],
            selectforeground=[("readonly", texto_legible_sobre(self.PURPLE))],
        )
        self.root.option_add("*TCombobox*Listbox.background", bg_tabla)
        self.root.option_add("*TCombobox*Listbox.foreground", fg_tabla)
        self.root.option_add("*TCombobox*Listbox.selectBackground", self.PURPLE)
        self.root.option_add("*TCombobox*Listbox.selectForeground", texto_legible_sobre(self.PURPLE))

        s.configure("TNotebook", background=self.BG, borderwidth=0, tabmargins=[0, 4, 0, 0])
        s.configure(
            "TNotebook.Tab",
            background=self.WHITE,
            foreground=fg_tabla,
            font=("Segoe UI", 9, "bold"),
            padding=(14, 7),
            borderwidth=1,
        )
        s.map(
            "TNotebook.Tab",
            background=[("selected", self.PURPLE), ("active", self.LAVENDER)],
            foreground=[
                ("selected", texto_legible_sobre(self.PURPLE)),
                ("active", texto_legible_sobre(self.LAVENDER)),
            ],
        )

        s.configure(
            "Vertical.TScrollbar",
            background=self.DARK,
            troughcolor=self.BG,
            borderwidth=0,
            arrowsize=16,
            width=14,
        )
        s.configure(
            "Horizontal.TScrollbar",
            background=self.DARK,
            troughcolor=self.BG,
            borderwidth=0,
            arrowsize=16,
            width=14,
        )

        self.root.option_add("*Entry.background", bg_tabla)
        self.root.option_add("*Entry.foreground", fg_tabla)
        self.root.option_add("*Entry.insertBackground", fg_tabla)
        self.root.option_add("*Entry.highlightBackground", self.BORDER)
        self.root.option_add("*Entry.highlightColor", self.PURPLE)

    def boton(self, parent, texto, comando, color=None, fg=None, compacto=True):
        col = color if color else self.PURPLE
        texto_col = fg if fg else texto_legible_sobre(col)
        return tk.Button(
            parent,
            text=texto,
            command=comando,
            bg=col,
            fg=texto_col,
            activebackground=self.DARK,
            activeforeground=self.TEXT_NAV,
            font=("Segoe UI", 9 if compacto else 10, "bold"),
            bd=0,
            padx=14,
            pady=9 if compacto else 11,
            cursor="hand2",
            wraplength=220,
            relief="flat",
            highlightthickness=0,
        )

    def formulario_modal(self, titulo, campos, permitir_vacios=False):
        ventana = tk.Toplevel(self.root)
        ventana.title(titulo)
        ventana.configure(bg=self.BG)
        ventana.transient(self.root)
        ventana.grab_set()
        ventana.resizable(True, False)
        ventana.geometry(f"450x{min(640, 210 + len(campos) * 72)}")

        franja = tk.Frame(ventana, bg=self.NAVY, padx=18, pady=12)
        franja.pack(fill="x")
        tk.Label(
            franja,
            text=titulo,
            bg=self.NAVY,
            fg=self.TEXT_NAV,
            font=("Segoe UI", 12, "bold"),
            wraplength=390,
            justify="left",
        ).pack(anchor="w")
        tk.Frame(ventana, bg=self.PURPLE, height=2).pack(fill="x")

        cuerpo = tk.Frame(ventana, bg=self.BG, padx=18, pady=14)
        cuerpo.pack(fill="both", expand=True)
        controles = {}
        fg_label = texto_legible_sobre(self.BG)
        fg_input = texto_legible_sobre(self.WHITE)
        for indice, campo in enumerate(campos):
            etiqueta, valor, opciones = campo
            tk.Label(
                cuerpo,
                text=etiqueta,
                bg=self.BG,
                fg=fg_label,
                font=("Segoe UI", 9, "bold"),
            ).pack(anchor="w", pady=(6 if indice else 0, 3))
            if opciones:
                control = ttk.Combobox(cuerpo, values=opciones, state="readonly", font=("Segoe UI", 9))
                if valor is not None:
                    control.set(str(valor))
            else:
                control = tk.Entry(
                    cuerpo,
                    font=("Segoe UI", 10),
                    bg=self.WHITE,
                    fg=fg_input,
                    insertbackground=fg_input,
                    relief="flat",
                    highlightthickness=1,
                    highlightbackground=self.BORDER,
                    highlightcolor=self.PURPLE,
                    bd=0,
                )
                if valor is not None:
                    control.insert(0, str(valor))
            control.pack(fill="x", ipady=6, pady=(0, 4))
            controles[etiqueta] = control

        pie = tk.Frame(ventana, bg=self.WHITE, padx=18, pady=11, highlightbackground=self.BORDER, highlightthickness=1)
        pie.pack(fill="x", side="bottom")
        resultado = {"valores": None}

        def guardar(event=None):
            valores = {nombre: control.get().strip() for nombre, control in controles.items()}
            if not permitir_vacios and any(not valor for valor in valores.values()):
                messagebox.showwarning("Incompletos", "Completa todos los campos.", parent=ventana)
                return
            resultado["valores"] = valores
            ventana.destroy()

        def cancelar():
            ventana.destroy()

        self.boton(pie, "Cancelar", cancelar, self.BG, texto_legible_sobre(self.BG), True).pack(side="right", padx=(8, 0))
        self.boton(pie, "Guardar", guardar, self.GOLD, "#FFFFFF", True).pack(side="right")
        ventana.bind("<Return>", guardar)
        ventana.bind("<Escape>", lambda e: cancelar())
        ventana.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - ventana.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - ventana.winfo_height()) // 2
        ventana.geometry(f"+{max(0, x)}+{max(0, y)}")
        ventana.wait_window()
        return resultado["valores"]

    def _cancelar_reloj_login(self):
        job = getattr(self, "_reloj_login_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._reloj_login_job = None

    def limpiar_raiz(self):
        self._cancelar_reloj_login()
        for w in list(self.root.winfo_children()):
            try:
                w.destroy()
            except tk.TclError:
                pass

    def _mostrar_shell(self, shell):
        """Muestra la UI nueva encima y luego elimina la anterior (sin frame vacío)."""
        self.root.configure(bg=self.BG)
        self._cancelar_reloj_login()
        # Coloca la nueva UI a pantalla completa ANTES de borrar la vieja
        shell.place(relx=0, rely=0, relwidth=1, relheight=1)
        try:
            shell.lift()
        except tk.TclError:
            pass
        # Solo fuerza pintado si la ventana ya es visible (al abrir está withdraw)
        try:
            visible = bool(self.root.winfo_viewable())
        except tk.TclError:
            visible = False
        if visible:
            self.root.update_idletasks()
        for w in list(self.root.winfo_children()):
            if w is shell:
                continue
            try:
                w.destroy()
            except tk.TclError:
                pass
        try:
            shell.lift()
        except tk.TclError:
            pass

    @staticmethod
    def _clasificar_ancho(width):
        """Breakpoints: xs tablet chica, sm laptop estrecha, md estándar, lg amplia."""
        if width < 760:
            return "xs"
        if width < 1000:
            return "sm"
        if width < 1280:
            return "md"
        return "lg"

    def _ancho_area_contenido(self):
        try:
            rw = int(self.root.winfo_width() or 0)
        except tk.TclError:
            rw = 0
        if rw < 120:
            try:
                rw = int(self.root.winfo_screenwidth() or 1280)
            except tk.TclError:
                rw = 1280
        menu = 72 if self.compacto else (240 if getattr(self, "_modo_layout_act", "lg") != "lg" else 260)
        return max(280, rw - menu - 28)

    def _columnas_para(self, min_celda=240, max_cols=3):
        ancho = self._ancho_area_contenido()
        return max(1, min(max_cols, ancho // max(min_celda, 1)))

    def _etiqueta_nav_corta(self, label):
        if label == "Gestión Docentes, Alumnos y Grupos" and getattr(self, "_modo_layout_act", "lg") != "lg":
            return "Gestión D·A·G"
        return label

    def detectar_tamano(self, event):
        if getattr(self, "_suspender_resize", False):
            return
        if event.widget is not self.root:
            return
        modo = self._clasificar_ancho(event.width)
        compacto = modo in ("xs", "sm")
        if modo != getattr(self, "_modo_layout_act", None) or compacto != self.compacto:
            self._modo_layout_act = modo
            self.compacto = compacto
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
            self._resize_job = self.root.after(180, self.reconstruir_panel)

    def reconstruir_panel(self):
        if getattr(self, "_suspender_resize", False):
            return
        if not hasattr(self, "contenido") or not self.contenido.winfo_exists():
            return
        pagina = self.pagina
        self.crear_panel(pagina)

    def _crear_logo_institucional(self, parent, tamaño=120):
        """Sello circular nítido con transparencia (sin caja blanca)."""
        ruta = os.path.join(_DIR_APP, "assets", "logo_sat.png")
        try:
            from PIL import Image, ImageTk, ImageDraw
            if not os.path.isfile(ruta):
                from generar_logo import generar_todo
                generar_todo()
            pil_img = Image.open(ruta).convert("RGBA")
            # Forzar máscara circular por si el PNG trae esquinas opacas
            w, h = pil_img.size
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).ellipse((1, 1, w - 2, h - 2), fill=255)
            pil_img.putalpha(mask)
            display = pil_img.resize((tamaño, tamaño), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(display)
            lbl = tk.Label(parent, image=photo, bg=self.NAVY, bd=0, highlightthickness=0)
            lbl.image = photo
            self._logo_login_img = photo
            return lbl
        except Exception:
            return tk.Label(
                parent,
                text="SAT",
                bg=self.NAVY,
                fg=self.TEXT_NAV,
                font=("Segoe UI", max(14, tamaño // 4), "bold"),
                bd=0,
                highlightthickness=0,
            )

    def pantalla_login(self):
        self._suspender_resize = True
        self.root.configure(bg=self.BG)
        login_input_bg = self.WHITE
        login_fg = texto_legible_sobre(login_input_bg)
        der_fg = texto_legible_sobre(self.WHITE)

        shell = tk.Frame(self.root, bg=self.BG)
        root_grid = tk.Frame(shell, bg=self.BG)
        root_grid.pack(fill="both", expand=True)

        root_grid.grid_rowconfigure(0, weight=1)
        # En pantallas angostas reduce minsize para evitar desborde horizontal
        try:
            sw_login = max(self.root.winfo_width(), self.root.winfo_screenwidth())
        except tk.TclError:
            sw_login = 1280
        if sw_login < 900:
            root_grid.grid_columnconfigure(0, weight=0, minsize=0)
            root_grid.grid_columnconfigure(1, weight=1, minsize=280)
        else:
            root_grid.grid_columnconfigure(0, weight=30, minsize=220)
            root_grid.grid_columnconfigure(1, weight=70, minsize=360)

        panel_izq = tk.Frame(root_grid, bg=self.NAVY)
        panel_izq.grid(row=0, column=0, sticky="nsew")

        tk.Frame(panel_izq, bg="#C9A227", height=3).pack(fill="x")

        # Pie primero (abajo): fecha a la izquierda, hora en vivo a la derecha
        pie_login = tk.Frame(panel_izq, bg=self.NAVY, padx=28, pady=20)
        pie_login.pack(side="bottom", fill="x")
        tk.Label(
            pie_login,
            text=f"Fecha del sistema · {date.today().strftime('%d/%m/%Y')}",
            bg=self.NAVY,
            fg="#64748B",
            font=("Segoe UI", 10),
            anchor="w",
        ).pack(side="left")
        self.lbl_reloj_login = tk.Label(
            pie_login,
            text="",
            bg=self.NAVY,
            fg="#C9A227",
            font=("Segoe UI", 12, "bold"),
            anchor="e",
        )
        self.lbl_reloj_login.pack(side="right")

        # Layout editorial: bloque de marca / pilares
        izq_outer = tk.Frame(panel_izq, bg=self.NAVY)
        izq_outer.pack(fill="both", expand=True)
        izq_outer.grid_rowconfigure(0, weight=1)
        izq_outer.grid_rowconfigure(1, weight=0)
        izq_outer.grid_rowconfigure(2, weight=3)
        izq_outer.grid_columnconfigure(0, weight=1)

        izq_body = tk.Frame(izq_outer, bg=self.NAVY, padx=40, pady=28)
        izq_body.grid(row=1, column=0, sticky="ew")

        marca = tk.Frame(izq_body, bg=self.NAVY)
        marca.pack(fill="x", anchor="center")

        self._crear_logo_institucional(marca, tamaño=112).pack(anchor="center", pady=(0, 18))

        tk.Label(
            marca,
            text="SISTEMA DE ALERTA TEMPRANA",
            bg=self.NAVY,
            fg="#C9A227",
            font=("Segoe UI", 9, "bold"),
            justify="center",
        ).pack(anchor="center")

        lbl_escuela = tk.Label(
            marca,
            text="Primaria Nezahualcóyotl",
            bg=self.NAVY,
            fg=self.TEXT_NAV,
            font=("Segoe UI", 22, "bold"),
            justify="center",
        )
        lbl_escuela.pack(anchor="center", pady=(8, 6))
        marca.update_idletasks()
        # Subrayado completo del nombre de la escuela
        tk.Frame(
            marca,
            bg="#C9A227",
            height=2,
            width=max(180, lbl_escuela.winfo_reqwidth()),
        ).pack(anchor="center", pady=(0, 8))

        pilares = tk.Frame(izq_body, bg=self.NAVY)
        pilares.pack(fill="x", anchor="w", pady=(160, 0))

        items = (
            ("01", "Acceso diferenciado", "Dirección y docentes"),
            ("02", "Alertas automáticas", "Faltas y retardos"),
            ("03", "Respaldo centralizado", "Base de datos MySQL"),
        )
        for i, (num, titulo, detalle) in enumerate(items):
            if i > 0:
                tk.Frame(pilares, bg="#1E3A5F", height=1).pack(fill="x", pady=(12, 12))

            fila = tk.Frame(pilares, bg=self.NAVY)
            fila.pack(fill="x", anchor="w")

            tk.Label(
                fila,
                text=num,
                bg=self.NAVY,
                fg="#C9A227",
                font=("Segoe UI", 9, "bold"),
                width=3,
                anchor="w",
            ).pack(side="left", padx=(0, 10))

            textos = tk.Frame(fila, bg=self.NAVY)
            textos.pack(side="left", fill="x", expand=True)
            tk.Label(
                textos,
                text=titulo,
                bg=self.NAVY,
                fg=self.TEXT_NAV,
                font=("Segoe UI", 10, "bold"),
                anchor="w",
            ).pack(anchor="w")
            tk.Label(
                textos,
                text=detalle,
                bg=self.NAVY,
                fg="#94A3B8",
                font=("Segoe UI", 8),
                anchor="w",
            ).pack(anchor="w", pady=(1, 0))

        panel_der = tk.Frame(root_grid, bg=self.BG)
        panel_der.grid(row=0, column=1, sticky="nsew")

        top_der = tk.Frame(panel_der, bg=self.BG, padx=24, pady=16)
        top_der.pack(fill="x")
        btn_tema_txt = "☾ Modo oscuro" if not self.modo_oscuro else "☀ Modo claro"
        self._top_der_login = top_der
        self._btn_tema = self.boton(top_der, btn_tema_txt, self.cambiar_tema_login, self.WHITE, texto_legible_sobre(self.WHITE), True)
        self._btn_tema.pack(side="right")
        self._btn_servidor = self.boton(top_der, "⚙ Servidor", self.abrir_config_servidor, self.WHITE, texto_legible_sobre(self.WHITE), True)
        self._btn_servidor.pack(side="right", padx=(0, 8))
        lbl_estado_srv = tk.Label(top_der, text="● Comprobando servidor…", bg=self.BG, fg=self.MUTED, font=("Segoe UI", 10, "bold"))
        lbl_estado_srv.pack(side="left")
        self._lbl_estado_srv = lbl_estado_srv

        card = tk.Frame(panel_der, bg=self.WHITE, highlightthickness=1, highlightbackground=self.BORDER)
        card.place(relx=0.5, rely=0.5, anchor="center", width=520)
        franja_login = tk.Frame(card, bg=self.PURPLE, height=5)
        franja_login.pack(fill="x")
        form_box = tk.Frame(card, bg=self.WHITE, padx=42, pady=36)
        form_box.pack(fill="x")
        self._franja_card_login = franja_login

        lbl_bienvenida = tk.Label(form_box, text="Bienvenido", bg=self.WHITE, fg=der_fg, font=("Segoe UI", 28, "bold"))
        lbl_bienvenida.pack(anchor="w")
        lbl_sublogin = tk.Label(
            form_box,
            text="Inicia sesión con las credenciales que te asignó la Dirección.",
            bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 11), wraplength=440, justify="left",
        )
        lbl_sublogin.pack(anchor="w", pady=(6, 26))

        def campo_con_icono(parent, icono, oculto=False):
            marco = tk.Frame(parent, bg=login_input_bg, highlightthickness=1, highlightbackground=self.BORDER)
            lbl_ico = tk.Label(marco, text=icono, bg=login_input_bg, fg=self.MUTED, font=("Segoe UI", 13), padx=12)
            lbl_ico.pack(side="left")
            entrada = tk.Entry(
                marco, show="•" if oculto else "", font=("Segoe UI", 12),
                bg=login_input_bg, fg=login_fg, insertbackground=login_fg,
                relief="flat", bd=0, highlightthickness=0,
            )
            entrada.pack(side="left", fill="x", expand=True, ipady=12)
            entrada.bind("<FocusIn>", lambda e: marco.configure(highlightbackground=self.PURPLE, highlightthickness=2))
            entrada.bind("<FocusOut>", lambda e: marco.configure(highlightbackground=self.BORDER, highlightthickness=1))
            return marco, entrada, lbl_ico

        lbl_usuario = tk.Label(form_box, text="USUARIO", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9, "bold"))
        lbl_usuario.pack(anchor="w", pady=(0, 6))
        marco_usuario, usuario, ico_usuario = campo_con_icono(form_box, "👤")
        marco_usuario.pack(fill="x", pady=(0, 18))
        ultimo_usuario = cargar_ultimo_usuario()
        if ultimo_usuario:
            usuario.insert(0, ultimo_usuario)

        lbl_clave = tk.Label(form_box, text="CONTRASEÑA", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9, "bold"))
        lbl_clave.pack(anchor="w", pady=(0, 6))
        marco_clave, clave, ico_clave = campo_con_icono(form_box, "🔒", oculto=True)
        marco_clave.pack(fill="x", pady=(0, 8))

        def alternar_contrasena():
            if clave.cget("show"):
                clave.configure(show="")
                btn_mostrar.configure(text="Ocultar")
            else:
                clave.configure(show="•")
                btn_mostrar.configure(text="Mostrar")

        btn_mostrar = tk.Button(
            marco_clave, text="Mostrar", command=alternar_contrasena,
            bg=login_input_bg, fg=self.PURPLE if _color_claro_o_oscuro(self.WHITE) == "oscuro" else self.TEAL,
            activebackground=login_input_bg, activeforeground=der_fg,
            font=("Segoe UI", 9, "bold"), bd=0, cursor="hand2", relief="flat", padx=12,
        )
        btn_mostrar.pack(side="right")

        var_recordar = tk.BooleanVar(value=bool(ultimo_usuario))
        chk_recordar = tk.Checkbutton(
            form_box, text="Recordar mi usuario en este equipo", variable=var_recordar,
            bg=self.WHITE, fg=der_fg, activebackground=self.WHITE, activeforeground=der_fg,
            selectcolor=login_input_bg, font=("Segoe UI", 10), bd=0, highlightthickness=0, cursor="hand2",
        )
        chk_recordar.pack(anchor="w", pady=(8, 2))

        lbl_caps = tk.Label(form_box, text="", bg=self.WHITE, fg="#EAB308" if self.modo_oscuro else "#A16207", font=("Segoe UI", 10, "bold"))
        lbl_caps.pack(anchor="w")
        lbl_error = tk.Label(form_box, text="", bg=self.WHITE, fg=self.RED, font=("Segoe UI", 10, "bold"), wraplength=440, justify="left")
        lbl_error.pack(anchor="w", pady=(2, 14))

        self._form_box_login = form_box
        self._lbl_bienvenida = lbl_bienvenida
        self._lbl_sublogin = lbl_sublogin
        self._lbl_usuario_login = lbl_usuario
        self._lbl_clave_login = lbl_clave
        self._marco_usuario = marco_usuario
        self._marco_clave = marco_clave
        self._ico_usuario = ico_usuario
        self._ico_clave = ico_clave
        self._entry_usuario = usuario
        self._entry_clave = clave
        self._btn_mostrar = btn_mostrar
        self._chk_recordar = chk_recordar
        self._lbl_caps = lbl_caps
        self._lbl_error_login = lbl_error

        def revisar_mayusculas(event=None):
            try:
                import ctypes
                activo = bool(ctypes.windll.user32.GetKeyState(0x14) & 1)
            except Exception:
                activo = False
            lbl_caps.configure(text="⚠ Bloq Mayús está activado" if activo else "")

        for evento in ("<KeyPress>", "<KeyRelease>", "<FocusIn>"):
            clave.bind(evento, revisar_mayusculas, add="+")

        MAX_INTENTOS = 5
        SEGUNDOS_BLOQUEO = 30
        if not hasattr(self, "_login_intentos"):
            self._login_intentos = 0
            self._login_bloqueo_hasta = 0.0

        def mostrar_error(mensaje, foco=None):
            lbl_error.configure(text="⚠ " + mensaje)
            btn_ingresar.configure(text="Ingresar al sistema", state="normal")
            if foco is not None:
                foco.focus_set()

        def entrar(event=None):
            ahora = _monotonic()
            if ahora < self._login_bloqueo_hasta:
                restante = int(self._login_bloqueo_hasta - ahora) + 1
                mostrar_error(f"Demasiados intentos fallidos. Espera {restante} s para volver a intentar.")
                return
            user = usuario.get().strip()
            passw = clave.get().strip()
            if not user:
                mostrar_error("Escribe tu usuario.", usuario)
                return
            if not passw:
                mostrar_error("Escribe tu contraseña.", clave)
                return
            lbl_error.configure(text="")
            btn_ingresar.configure(text="Verificando…", state="disabled")
            self.root.update_idletasks()

            if user.lower() == "director" and passw == "1234":
                self._login_intentos = 0
                guardar_ultimo_usuario(user, var_recordar.get())
                self.colores_personalizados = paleta_inicial_para_login(cargar_preferencia_usuario_mysql("director"))
                self.actualizar_colores()
                self.configurar_estilos()
                self.crear_panel()
                return

            acceso_docente = None
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                acceso_docente = validar_acceso_docente(cur, user, passw)
            except MySQLError:
                mostrar_error("No se pudo conectar con la base de datos. Verifica que MySQL esté encendido.")
                return
            finally:
                cerrar_conexion(db, cur)

            if acceso_docente:
                self._login_intentos = 0
                guardar_ultimo_usuario(user, var_recordar.get())
                nombre_docente, grupo_asignado, usuario_etiqueta = acceso_docente
                colores_doc = paleta_inicial_para_login(
                    cargar_preferencia_usuario_mysql(usuario_etiqueta) or cargar_preferencia_usuario_mysql(nombre_docente)
                )
                self.limpiar_raiz()
                PanelDocente(
                    self.root,
                    nombre_docente,
                    self.modo_oscuro,
                    grupo_fijo=grupo_asignado,
                    colores_personalizados=colores_doc,
                    usuario_login=usuario_etiqueta,
                )
            else:
                self._login_intentos += 1
                clave.delete(0, "end")
                if self._login_intentos >= MAX_INTENTOS:
                    self._login_intentos = 0
                    self._login_bloqueo_hasta = _monotonic() + SEGUNDOS_BLOQUEO
                    mostrar_error(f"Demasiados intentos fallidos. Espera {SEGUNDOS_BLOQUEO} s para volver a intentar.", clave)
                else:
                    restantes = MAX_INTENTOS - self._login_intentos
                    mostrar_error(f"Usuario o contraseña incorrectos. Intentos restantes: {restantes}.", clave)

        btn_ingresar = self.boton(form_box, "Ingresar al sistema  →", entrar, self.PURPLE, texto_legible_sobre(self.PURPLE), False)
        btn_ingresar.configure(font=("Segoe UI", 12, "bold"))
        btn_ingresar.pack(fill="x", ipady=10)
        self._btn_ingresar = btn_ingresar

        sep_login = tk.Frame(form_box, bg=self.BORDER, height=1)
        sep_login.pack(fill="x", pady=(22, 12))
        lbl_olvido = tk.Label(
            form_box,
            text="¿Olvidaste tu contraseña? Solicítala a la Dirección escolar.",
            bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9),
        )
        lbl_olvido.pack(anchor="w")
        self._sep_login = sep_login
        self._lbl_olvido = lbl_olvido

        def _ajustar_card_login(event=None):
            if not card.winfo_exists():
                return
            ancho_panel = max(panel_der.winfo_width(), 1)
            # Entre 420 y 560 px, ~72% del panel derecho
            ancho = max(420, min(560, int(ancho_panel * 0.72)))
            if self._card_login_ancho == ancho:
                return
            self._card_login_ancho = ancho
            card.place_configure(width=ancho)
            wrap = max(280, ancho - 90)
            lbl_sublogin.configure(wraplength=wrap)
            lbl_error.configure(wraplength=wrap)

        try:
            sw = max(self.root.winfo_width(), self.root.winfo_screenwidth())
        except tk.TclError:
            sw = 1280
        ancho0 = max(420, min(560, int(sw * 0.70 * 0.72)))
        self._card_login_ancho = None
        card.place_configure(width=ancho0)
        self._card_login_ancho = ancho0
        wrap0 = max(280, ancho0 - 90)
        lbl_sublogin.configure(wraplength=wrap0)
        lbl_error.configure(wraplength=wrap0)

        self._card_login = card
        self._panel_der_login = panel_der
        self._ajustar_card_login_fn = _ajustar_card_login
        panel_der.bind("<Configure>", _ajustar_card_login, add="+")
        self._mostrar_shell(shell)
        self._actualizar_reloj_login()
        # No liberar resize aquí: se libera al revelar la ventana (evita brinco al abrir)

        usuario.bind("<Return>", lambda e: clave.focus_set())
        clave.bind("<Return>", entrar)
        (clave if ultimo_usuario else usuario).focus_set()

        # Estado del servidor MySQL (se comprueba en segundo plano para no congelar la pantalla)
        resultado_srv = {}

        def _comprobar():
            resultado_srv["r"] = probar_conexion_mysql(timeout=3)

        threading.Thread(target=_comprobar, daemon=True).start()

        def _esperar_resultado():
            try:
                if not lbl_estado_srv.winfo_exists():
                    return
                if "r" in resultado_srv:
                    ok, _msg = resultado_srv["r"]
                    destino = f"{MYSQL_CONFIG['host']}:{MYSQL_CONFIG['port']}"
                    if ok:
                        lbl_estado_srv.configure(text=f"● Servidor en línea · {destino}", fg="#16A34A" if not self.modo_oscuro else "#4ADE80")
                    else:
                        lbl_estado_srv.configure(text=f"● Sin conexión con el servidor · {destino}", fg=self.RED)
                    return
                self.root.after(200, _esperar_resultado)
            except tk.TclError:
                pass

        _esperar_resultado()

    def abrir_config_servidor(self):
        win = tk.Toplevel(self.root)
        win.title("Servidor de base de datos")
        win.configure(bg=self.WHITE)
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        fg = texto_legible_sobre(self.WHITE)

        tk.Label(win, text="Servidor de base de datos (MySQL)", bg=self.WHITE, fg=fg, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=20, pady=(18, 2))
        tk.Label(
            win,
            text="Todos los dispositivos deben apuntar al MISMO servidor para compartir la información.\n"
                 "• En el equipo servidor usa: localhost\n"
                 "• En los demás equipos escribe la IP del servidor.",
            bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9), justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 6))
        tk.Label(win, text=f"IP de este equipo en la red: {obtener_ip_local()}", bg=self.WHITE, fg=self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=20, pady=(0, 10))

        cuerpo = tk.Frame(win, bg=self.WHITE)
        cuerpo.pack(fill="x", padx=20)
        entradas = {}
        for etiqueta, clave_cfg, oculto in [
            ("Servidor (IP o nombre)", "host", False),
            ("Puerto", "port", False),
            ("Usuario MySQL", "user", False),
            ("Contraseña MySQL", "password", True),
        ]:
            tk.Label(cuerpo, text=etiqueta, bg=self.WHITE, fg=fg, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(6, 3))
            e = tk.Entry(
                cuerpo, show="•" if oculto else "", font=("Segoe UI", 10), width=36,
                bg=self.WHITE, fg=fg, insertbackground=fg, relief="flat",
                highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE,
            )
            e.insert(0, str(MYSQL_CONFIG.get(clave_cfg, "")))
            e.pack(fill="x", ipady=5)
            entradas[clave_cfg] = e

        lbl_res = tk.Label(win, text="", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9, "bold"), wraplength=380, justify="left")
        lbl_res.pack(anchor="w", padx=20, pady=(10, 0))

        def valores():
            return (entradas["host"].get(), entradas["port"].get(), entradas["user"].get(), entradas["password"].get())

        def probar():
            lbl_res.configure(text="Probando conexión…", fg=self.MUTED)
            win.update_idletasks()
            ok, msg = probar_conexion_mysql(*valores(), timeout=4)
            lbl_res.configure(text=("✔ " if ok else "✖ ") + msg, fg=("#16A34A" if ok else self.RED))

        def guardar():
            try:
                guardar_config_bd(*valores())
            except OSError as e:
                messagebox.showerror("Error", f"No se pudo guardar la configuración:\n{e}", parent=win)
                return
            win.destroy()
            inicializar_base_datos_principal()
            self.pantalla_login()

        pie = tk.Frame(win, bg=self.WHITE)
        pie.pack(fill="x", padx=20, pady=16)
        self.boton(pie, "Cancelar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="right", padx=(8, 0))
        self.boton(pie, "Guardar y aplicar", guardar, self.GOLD, "#FFFFFF", True).pack(side="right", padx=(8, 0))
        self.boton(pie, "Probar conexión", probar, self.PURPLE, texto_legible_sobre(self.PURPLE), True).pack(side="right")

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 2
        win.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _actualizar_reloj_login(self):
        lbl = getattr(self, "lbl_reloj_login", None)
        if lbl is None:
            self._reloj_login_job = None
            return
        try:
            if not lbl.winfo_exists():
                self._reloj_login_job = None
                return
            lbl.configure(text=datetime.now().strftime("%H:%M:%S"))
            job_prev = getattr(self, "_reloj_login_job", None)
            if job_prev is not None:
                try:
                    self.root.after_cancel(job_prev)
                except Exception:
                    pass
            self._reloj_login_job = self.root.after(1000, self._actualizar_reloj_login)
        except tk.TclError:
            self._reloj_login_job = None

    def _refrescar_barra_login(self):
        """Fuerza colores legibles de la barra superior tras cambiar tema."""
        fg_btn = texto_legible_sobre(self.WHITE)
        try:
            if getattr(self, "_panel_der_login", None) and self._panel_der_login.winfo_exists():
                self._panel_der_login.configure(bg=self.BG)
            if getattr(self, "_top_der_login", None) and self._top_der_login.winfo_exists():
                self._top_der_login.configure(bg=self.BG)
            if getattr(self, "_btn_tema", None) and self._btn_tema.winfo_exists():
                self._btn_tema.configure(
                    text=("☀ Modo claro" if self.modo_oscuro else "☾ Modo oscuro"),
                    bg=self.WHITE,
                    fg=fg_btn,
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                )
            if getattr(self, "_btn_servidor", None) and self._btn_servidor.winfo_exists():
                self._btn_servidor.configure(
                    bg=self.WHITE,
                    fg=fg_btn,
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                )
            lbl = getattr(self, "_lbl_estado_srv", None)
            if lbl is not None and lbl.winfo_exists():
                lbl.configure(bg=self.BG)
                txt = str(lbl.cget("text") or "")
                if "en línea" in txt:
                    lbl.configure(fg="#4ADE80" if self.modo_oscuro else "#16A34A")
                elif "Sin conexión" in txt:
                    lbl.configure(fg=self.RED)
                else:
                    lbl.configure(fg=self.MUTED)
        except tk.TclError:
            pass

    def _refrescar_formulario_login(self):
        """Ajusta textos/campos de la tarjeta (Bienvenido, checkbox, etc.) tras cambio de tema."""
        fg = texto_legible_sobre(self.WHITE)
        fg_mostrar = self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE
        fg_caps = "#EAB308" if self.modo_oscuro else "#A16207"
        try:
            if getattr(self, "_card_login", None) and self._card_login.winfo_exists():
                self._card_login.configure(bg=self.WHITE, highlightbackground=self.BORDER)
            if getattr(self, "_franja_card_login", None) and self._franja_card_login.winfo_exists():
                self._franja_card_login.configure(bg=self.PURPLE)
            if getattr(self, "_form_box_login", None) and self._form_box_login.winfo_exists():
                self._form_box_login.configure(bg=self.WHITE)
            for attr, kw in (
                ("_lbl_bienvenida", {"bg": self.WHITE, "fg": fg}),
                ("_lbl_sublogin", {"bg": self.WHITE, "fg": self.MUTED}),
                ("_lbl_usuario_login", {"bg": self.WHITE, "fg": self.MUTED}),
                ("_lbl_clave_login", {"bg": self.WHITE, "fg": self.MUTED}),
                ("_lbl_caps", {"bg": self.WHITE, "fg": fg_caps}),
                ("_lbl_error_login", {"bg": self.WHITE, "fg": self.RED}),
                ("_lbl_olvido", {"bg": self.WHITE, "fg": self.MUTED}),
                ("_sep_login", {"bg": self.BORDER}),
            ):
                w = getattr(self, attr, None)
                if w is not None and w.winfo_exists():
                    w.configure(**kw)
            for marco_attr, ico_attr, entry_attr in (
                ("_marco_usuario", "_ico_usuario", "_entry_usuario"),
                ("_marco_clave", "_ico_clave", "_entry_clave"),
            ):
                marco = getattr(self, marco_attr, None)
                if marco is not None and marco.winfo_exists():
                    marco.configure(bg=self.WHITE, highlightbackground=self.BORDER)
                ico = getattr(self, ico_attr, None)
                if ico is not None and ico.winfo_exists():
                    ico.configure(bg=self.WHITE, fg=self.MUTED)
                entrada = getattr(self, entry_attr, None)
                if entrada is not None and entrada.winfo_exists():
                    entrada.configure(bg=self.WHITE, fg=fg, insertbackground=fg)
            btn_m = getattr(self, "_btn_mostrar", None)
            if btn_m is not None and btn_m.winfo_exists():
                btn_m.configure(
                    bg=self.WHITE, fg=fg_mostrar,
                    activebackground=self.WHITE, activeforeground=fg,
                )
            chk = getattr(self, "_chk_recordar", None)
            if chk is not None and chk.winfo_exists():
                chk.configure(
                    bg=self.WHITE, fg=fg,
                    activebackground=self.WHITE, activeforeground=fg,
                    selectcolor=self.WHITE,
                )
            btn_i = getattr(self, "_btn_ingresar", None)
            if btn_i is not None and btn_i.winfo_exists():
                btn_i.configure(
                    bg=self.PURPLE, fg=texto_legible_sobre(self.PURPLE),
                    activebackground=self.DARK, activeforeground=self.TEXT_NAV,
                )
        except tk.TclError:
            pass

    def cambiar_tema_login(self):
        _aplicar_cambio_tema_sin_reconstruir(self)
        self._refrescar_barra_login()
        self._refrescar_formulario_login()

    def cerrar_sesion(self):
        if messagebox.askyesno("Cerrar sesión", "¿Deseas salir al inicio de sesión?"):
            self.pantalla_login()

    def _texto_nav(self, icon, label, conteos):
        n = int((conteos or {}).get(label, 0) or 0)
        if self.compacto:
            return f"{icon} ●" if n else icon
        etiqueta = self._etiqueta_nav_corta(label)
        return f"{icon}  {etiqueta}" + (f"   ● {n}" if n else "")

    def _refrescar_menu_lateral(self):
        items = getattr(self, "_items_menu", None) or {}
        if not items:
            return
        conteos = self._conteos_insignias()
        for label, (fila, marca, btn, icon) in items.items():
            try:
                if not btn.winfo_exists():
                    continue
                activa = self.pagina == label
                fila.configure(bg=self.DARK if activa else self.NAVY)
                marca.configure(bg=self.GOLD if activa else self.NAVY, width=5 if activa else 3)
                btn.configure(
                    text=self._texto_nav(icon, label, conteos),
                    bg=self.DARK if activa else self.NAVY,
                    fg=self.TEXT_NAV,
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                    font=("Segoe UI", 10, "bold" if activa else "normal"),
                    wraplength=200 if not self.compacto else 0,
                )
            except tk.TclError:
                pass

    def _refrescar_barra_rapida(self):
        self._refrescar_menu_lateral()
        botones_rapidos = getattr(self, "_botones_rapidos", None)
        if not botones_rapidos:
            return
        for dest, btn in botones_rapidos.items():
            if not btn.winfo_exists():
                continue
            es_act = self.pagina == dest
            btn.configure(
                bg=self.PURPLE if es_act else self.BG,
                fg=texto_legible_sobre(self.PURPLE) if es_act else texto_legible_sobre(self.BG),
                activebackground=self.DARK,
                activeforeground=self.TEXT_NAV,
            )

    def crear_panel(self, pagina="Inicio"):
        self.pagina = pagina
        self._suspender_resize = True
        self.root.configure(bg=self.BG)
        self.configurar_estilos()

        shell = tk.Frame(self.root, bg=self.BG)
        menu_width = 72 if self.compacto else (240 if getattr(self, "_modo_layout_act", "lg") != "lg" else 260)
        self.menu = tk.Frame(shell, bg=self.NAVY, width=menu_width)
        self.menu.pack(side="left", fill="y")
        self.menu.pack_propagate(False)

        if self.compacto:
            tk.Label(
                self.menu,
                text="PN",
                bg=self.PURPLE,
                fg=texto_legible_sobre(self.PURPLE),
                font=("Segoe UI", 12, "bold"),
                pady=10,
            ).pack(fill="x", padx=8, pady=14)
        else:
            brand = tk.Frame(self.menu, bg=self.NAVY, padx=16, pady=16)
            brand.pack(fill="x")
            tk.Label(brand, text="PRIMARIA", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "acento"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
            tk.Label(brand, text="Nezahualcóyotl", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 14, "bold")).pack(anchor="w")
            tk.Label(brand, text="Rol: Dirección Escolar", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "suave"), font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))

        tk.Frame(self.menu, bg=self.DARK, height=1).pack(fill="x", padx=14, pady=(0, 10))

        if not self.compacto:
            tk.Label(self.menu, text="SECCIONES", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "acento"), font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=18, pady=(2, 6))

        nav = [
            ("⌂", "Inicio"),
            ("▦", "Gestión Docentes, Alumnos y Grupos"),
            ("!", "Conducta / Incidencias"),
            ("◇", "Cartas Compromiso"),
            ("✉", "Comunicados Oficiales"),
            ("💬", "Mensajes de Docentes"),
            ("▦", "Calendario"),
            ("▥", "Reportes Periódicos"),
            ("⚙", "Configuración"),
        ]

        self._items_menu = {}
        conteos_nav = self._conteos_insignias()
        for icon, label in nav:
            activa = self.pagina == label
            fila_nav = tk.Frame(self.menu, bg=self.DARK if activa else self.NAVY)
            fila_nav.pack(fill="x", padx=10, pady=2)
            marca = tk.Frame(fila_nav, bg=self.GOLD if activa else self.NAVY, width=5 if activa else 3)
            marca.pack(side="left", fill="y")
            txt = self._texto_nav(icon, label, conteos_nav)
            btn_nav = tk.Button(
                fila_nav,
                text=txt,
                command=lambda p=label: self._ir_pagina(p),
                bg=self.DARK if activa else self.NAVY,
                fg=self.TEXT_NAV,
                activebackground=self.DARK,
                activeforeground=self.TEXT_NAV,
                font=("Segoe UI", 10, "bold" if activa else "normal"),
                bd=0,
                padx=12,
                pady=9,
                anchor="w" if not self.compacto else "center",
                cursor="hand2",
                relief="flat",
                wraplength=200 if not self.compacto else 0,
                justify="left",
            )
            btn_nav.pack(side="left", fill="both", expand=True)
            self._items_menu[label] = (fila_nav, marca, btn_nav, icon)

        tk.Frame(self.menu, bg=self.NAVY).pack(fill="both", expand=True)
        tk.Frame(self.menu, bg=self.DARK, height=1).pack(fill="x", padx=12, pady=(0, 8))
        if not self.compacto:
            tk.Label(
                self.menu,
                text="CUENTA",
                bg=self.NAVY,
                fg=azul_claro_menu(self.NAVY, "acento"),
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", padx=18, pady=(0, 4))
        btn_salir = self.boton(
            self.menu,
            "⏻" if self.compacto else "⏻  Cerrar sesión",
            self.cerrar_sesion,
            self.RED,
            "#FFFFFF",
            False,
        )
        btn_salir.configure(
            font=("Segoe UI", 10 if self.compacto else 11, "bold"),
            activebackground=self.RED_DARK,
            activeforeground="#FFFFFF",
            pady=10,
        )
        btn_salir.pack(fill="x", padx=10, pady=(0, 14))
        self._btn_cerrar_sesion = btn_salir

        main_col = tk.Frame(shell, bg=self.BG)
        main_col.pack(side="left", fill="both", expand=True)

        pad_x = 10 if self.compacto else 18
        top = tk.Frame(main_col, bg=self.WHITE, padx=pad_x, pady=10, highlightbackground=self.BORDER, highlightthickness=1)
        top.pack(fill="x")

        btn_tema_txt = "Modo Oscuro" if not self.modo_oscuro else "Modo Claro"
        self._btn_tema = self.boton(top, btn_tema_txt, self.cambiar_tema, self.BG, texto_legible_sobre(self.BG), True)
        self._btn_tema.pack(side="right", padx=(8, 0))
        crear_barra_campanas_semaforo(self, top, grupos_filtro=None).pack(side="right", padx=(0, 8))
        if not self.compacto:
            tk.Label(top, text=date.today().strftime("%d/%m/%Y"), bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9, "bold")).pack(side="right", padx=8)

        self.lbl_top_seccion = tk.Label(
            top,
            text=pagina,
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 12 if self.compacto else 14, "bold"),
            wraplength=max(180, self._ancho_area_contenido() - 220),
            justify="left",
        )
        self.lbl_top_seccion.pack(anchor="w")
        self.lbl_top_sub = tk.Label(
            top,
            text="Resumen general de la actividad escolar",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8),
            wraplength=max(180, self._ancho_area_contenido() - 40),
            justify="left",
        )
        self.lbl_top_sub.pack(anchor="w")

        quick_bar = tk.Frame(main_col, bg=self.WHITE, padx=pad_x, pady=6, highlightbackground=self.BORDER, highlightthickness=1)
        quick_bar.pack(fill="x")
        if not self.compacto:
            tk.Label(quick_bar, text="Rápido:", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        self._botones_rapidos = {}
        q_items = [
            ("Inicio", "Inicio"),
            ("Gestión", "Gestión Docentes, Alumnos y Grupos"),
            ("Calendario", "Calendario"),
            ("Comunicados", "Comunicados Oficiales"),
            ("Reportes", "Reportes Periódicos"),
        ]
        if self.compacto:
            q_items = q_items[:3]
        for q_txt, q_dest in q_items:
            es_act = self.pagina == q_dest
            btn_q = self.boton(
                quick_bar,
                q_txt,
                lambda p=q_dest: self._ir_pagina(p),
                self.PURPLE if es_act else self.BG,
                texto_legible_sobre(self.PURPLE) if es_act else texto_legible_sobre(self.BG),
                True,
            )
            btn_q.pack(side="left", padx=(0, 6))
            self._botones_rapidos[q_dest] = btn_q

        area = tk.Frame(main_col, bg=self.BG)
        area.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(area, bg=self.BG, highlightthickness=0)
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.contenido = tk.Frame(self.canvas, bg=self.BG)
        self.window_id = self.canvas.create_window((0, 0), window=self.contenido, anchor="nw")
        self.contenido.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window_id, width=e.width))
        self._tactil_rueda_lista = False
        self.mostrar(pagina)
        self._mostrar_shell(shell)
        self.root.after_idle(lambda: setattr(self, "_suspender_resize", False))
        self.root.after_idle(lambda: _habilitar_soporte_tactil(self))

    def _ir_pagina(self, pagina):
        """Navegación desde menú/barra: abre gestión completa (sin foco de un solo grupo)."""
        if pagina in ("Gestión Docentes, Alumnos y Grupos", "Grupos y Docentes", "Registro Docentes"):
            self._grupo_focus = None
        self.mostrar(pagina)

    def _abrir_grupo_desde_dashboard(self, grado):
        self._grupo_focus = grado
        self._preservar_grupo_focus = True
        self.mostrar("Gestión Docentes, Alumnos y Grupos")

    def titulo(self, texto, subtitulo="Resumen general de la actividad escolar"):
        if hasattr(self, "lbl_top_seccion") and self.lbl_top_seccion.winfo_exists():
            self.lbl_top_seccion.configure(text=texto)
        if hasattr(self, "lbl_top_sub") and self.lbl_top_sub.winfo_exists():
            self.lbl_top_sub.configure(text=subtitulo)

    def seccion(self, parent, texto):
        fg_sec = texto_legible_sobre(self.WHITE)
        outer = tk.Frame(parent, bg=self.WHITE, highlightbackground=self.BORDER, highlightthickness=1)
        head = tk.Frame(outer, bg=self.WHITE, padx=14, pady=10)
        head.pack(fill="x")
        tk.Frame(head, bg=self.PURPLE, width=4, height=16).pack(side="left", padx=(0, 8))
        tk.Label(head, text=texto, bg=self.WHITE, fg=fg_sec, font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Frame(outer, bg=self.BORDER, height=1).pack(fill="x")
        inner = tk.Frame(outer, bg=self.WHITE, padx=14, pady=12)
        inner.pack(fill="both", expand=True)
        outer.body = inner
        return outer

    def tarjeta(self, parent, nombre, valor, detalle, color, comando=None, icono="●", progreso=None):
        """KPI moderno: tint suave, chip de icono, cifra en acento y barra de ritmo."""
        curs = "hand2" if comando else ""
        soft = _mezclar_hex(self.WHITE, color, 0.14 if not self.modo_oscuro else 0.22)
        soft_hover = _mezclar_hex(self.WHITE, color, 0.24 if not self.modo_oscuro else 0.34)
        track = _mezclar_hex(soft, color, 0.18)
        fg_main = texto_legible_sobre(soft)
        chip_fg = texto_legible_sobre(color)

        card = tk.Frame(
            parent,
            bg=soft,
            highlightbackground=_mezclar_hex(color, self.BORDER, 0.45),
            highlightcolor=color,
            highlightthickness=1,
            cursor=curs,
        )
        tk.Frame(card, bg=color, height=3).pack(fill="x")
        body = tk.Frame(card, bg=soft, padx=10, pady=8, cursor=curs)
        body.pack(fill="both", expand=True)

        head = tk.Frame(body, bg=soft, cursor=curs)
        head.pack(fill="x")
        chip = tk.Label(
            head,
            text=icono,
            bg=color,
            fg=chip_fg,
            font=("Segoe UI", 9, "bold"),
            width=2,
            pady=2,
            cursor=curs,
        )
        chip.pack(side="left")
        titulos = tk.Frame(head, bg=soft, cursor=curs)
        titulos.pack(side="left", fill="x", expand=True, padx=(8, 0))
        lbl_nom = tk.Label(
            titulos,
            text=nombre.upper(),
            bg=soft,
            fg=color,
            font=("Segoe UI", 7, "bold"),
            anchor="w",
            cursor=curs,
        )
        lbl_nom.pack(anchor="w")
        wrap_det = max(100, min(200, self._ancho_area_contenido() // max(1, self._columnas_para(230, 3)) - 70))
        lbl_det = tk.Label(
            titulos,
            text=detalle,
            bg=soft,
            fg=self.MUTED,
            font=("Segoe UI", 7),
            anchor="w",
            wraplength=wrap_det,
            justify="left",
            cursor=curs,
        )
        lbl_det.pack(anchor="w", pady=(1, 0))

        lbl_val = tk.Label(
            body,
            text=str(valor),
            bg=soft,
            fg=color,
            font=("Segoe UI", 18 if self.compacto else 22, "bold"),
            anchor="w",
            cursor=curs,
        )
        lbl_val.pack(anchor="w", pady=(6, 4))

        ratio = 0.0
        if progreso is not None:
            try:
                ratio = max(0.0, min(1.0, float(progreso)))
            except (TypeError, ValueError):
                ratio = 0.0
        barbg = tk.Frame(body, bg=track, height=4, cursor=curs)
        barbg.pack(fill="x")
        barbg.pack_propagate(False)
        bar = tk.Frame(barbg, bg=color, height=4, cursor=curs)
        bar.place(relx=0, rely=0, relheight=1, relwidth=max(ratio, 0.04 if str(valor) not in ("0", "0.0") else 0.0))

        pie = tk.Frame(body, bg=soft, cursor=curs)
        pie.pack(fill="x", pady=(6, 0))
        lbl_cta = tk.Label(
            pie,
            text="Ver detalle  →" if comando else "Indicador del día",
            bg=soft,
            fg=color if comando else self.MUTED,
            font=("Segoe UI", 7, "bold"),
            anchor="w",
            cursor=curs,
        )
        lbl_cta.pack(side="left")
        lbl_pct = tk.Label(
            pie,
            text=f"{int(round(ratio * 100))}%" if progreso is not None else "",
            bg=soft,
            fg=self.MUTED,
            font=("Segoe UI", 7, "bold"),
            anchor="e",
            cursor=curs,
        )
        lbl_pct.pack(side="right")

        if comando:
            superficies = [card, body, head, titulos, pie, lbl_nom, lbl_det, lbl_val, lbl_cta, lbl_pct]
            for w in superficies:
                w.bind("<Button-1>", lambda e, fn=comando: fn())
                w.bind(
                    "<Enter>",
                    lambda e, ws=superficies, hb=soft_hover: [x.configure(bg=hb) for x in ws],
                )
                w.bind(
                    "<Leave>",
                    lambda e, ws=superficies, nb=soft: [x.configure(bg=nb) for x in ws],
                )
            for w in (chip, barbg, bar):
                w.bind("<Button-1>", lambda e, fn=comando: fn())
        return card

    def abrir_vista_kpi(self, filtro_kpi):
        if filtro_kpi == "Incidencias":
            self.mostrar("Conducta / Incidencias")
            return

        self.pagina = f"KPI · {filtro_kpi}"
        self._refrescar_barra_rapida()
        for w in self.contenido.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)

        titulos_kpi = {
            "Alumnos": ("Detalle · Alumnos registrados", "Listado general de expedientes escolares"),
            "Presentes": ("Detalle · Alumnos presentes / regulares", "Alumnos presentes hoy o sin faltas ni retardos acumulados"),
            "Retardos": ("Detalle · Alumnos con retardos", "Criterio institucional: 3 retardos = 1 falta"),
            "Faltas": ("Detalle · Alumnos con faltas", "Faltas registradas y equivalentes por retardos (3 ret. = 1 falta)"),
        }
        tit, sub = titulos_kpi.get(filtro_kpi, (f"Detalle · {filtro_kpi}", "Consulta de indicadores"))
        self.titulo(tit, sub)

        barra = tk.Frame(self.contenido, bg=self.BG)
        barra.pack(fill="x", padx=18, pady=(14, 6))
        self.boton(barra, "← Volver a Inicio", lambda: self.mostrar("Inicio"), self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left")

        sec = self.seccion(self.contenido, tit)
        sec.pack(fill="both", expand=True, padx=18, pady=6)

        presentes_hoy = set()
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT alumno_id FROM asistencias WHERE fecha=%s AND estado='Presente'",
                (date.today().isoformat(),),
            )
            presentes_hoy = {r[0] for r in cur.fetchall()}
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)

        alumnos = self.obtener_alumnos()
        filas = []
        for ident, nombre, grupo, ret, fal, tutor, tel in alumnos:
            ret_i, fal_i = int(ret), int(fal)
            eq_fal = ret_i // UMBRAL_FALTAS
            total_fal = fal_i + eq_fal
            es_presente = ident in presentes_hoy or (ret_i == 0 and fal_i == 0)

            incluir = False
            estado = "Regular"
            if filtro_kpi == "Alumnos":
                incluir = True
                estado = "Faltas" if total_fal > 0 else ("Retardos" if ret_i > 0 else "Presente")
            elif filtro_kpi == "Presentes" and es_presente:
                incluir = True
                estado = "Presente"
            elif filtro_kpi == "Retardos" and ret_i > 0:
                incluir = True
                estado = f"Retardos (eq. +{eq_fal})"
            elif filtro_kpi == "Faltas" and total_fal > 0:
                incluir = True
                estado = f"Faltas ({fal_i} reg. + {eq_fal} eq.)"

            if incluir:
                filas.append((ident, nombre, grupo, tutor or "—", tel or "—", ret_i, fal_i, total_fal, estado))

        self.crear_tabla(
            sec.body,
            ("ID", "Alumno", "Grupo", "Tutor/a", "Teléfono", "Retardos", "Faltas Reg.", "Total Faltas", "Detalle"),
            filas,
            {"Alumno": 170, "Tutor/a": 140, "Detalle": 140},
            10,
        )

    def mostrar(self, pagina):
        if pagina in ("Grupos y Docentes", "Registro Docentes"):
            pagina = "Gestión Docentes, Alumnos y Grupos"
        if pagina not in ("Gestión Docentes, Alumnos y Grupos", "Grupos y Docentes", "Registro Docentes"):
            self._grupo_focus = None
        self.pagina = pagina
        self._refrescar_barra_rapida()
        for w in self.contenido.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)
        focus = getattr(self, "_grupo_focus", None)
        subtitulos = {
            "Inicio": "Resumen general de la actividad escolar",
            "Gestión Docentes, Alumnos y Grupos": (
                f"Detalle, alumnos y alertas · Grupo {focus}"
                if focus
                else "Altas de docentes, alumnos, grupos y alertas por grado"
            ),
            "Comunicados Oficiales": "Envío y visualización de avisos a la comunidad",
            "Mensajes de Docentes": "Mensajes y solicitudes recibidos desde los docentes",
            "Calendario": "Organización de fechas, horas y eventos escolares",
            "Conducta / Incidencias": "Recepción y seguimiento de incidencias reportadas",
            "Cartas Compromiso": "Acuerdos y cartas compromiso con alumnos y tutores",
            "Reportes Periódicos": "Consulta y exportación de información",
            "Configuración": "Parámetros y estado del sistema",
        }
        titulo_pagina = f"Grupo {focus}" if (pagina == "Gestión Docentes, Alumnos y Grupos" and focus) else pagina
        self.titulo(titulo_pagina, subtitulos.get(pagina, "Gestión escolar"))
        rutas = {
            "Inicio": self.pagina_inicio,
            "Gestión Docentes, Alumnos y Grupos": self.pagina_gestion_docentes_alumnos_grupos,
            "Comunicados Oficiales": self.pagina_comunicados,
            "Mensajes de Docentes": self.pagina_mensajes_docentes,
            "Calendario": self.pagina_calendario,
            "Conducta / Incidencias": self.pagina_conducta,
            "Cartas Compromiso": self.pagina_cartas_compromiso,
            "Reportes Periódicos": self.pagina_reportes,
            "Configuración": self.pagina_configuracion,
        }
        rutas.get(pagina, self.pagina_inicio)()
        self._refrescar_menu_lateral()
        self._asegurar_polling_alertas()
        item = (getattr(self, "_items_menu", None) or {}).get(pagina)
        if item:
            _animar_marca_menu(self, item[1])
        _animar_entrada_contenido(self)
        self.root.after_idle(lambda: _habilitar_soporte_tactil(self))

    def pagina_gestion_docentes_alumnos_grupos(self):
        """Gestión completa, o solo un grupo si viene del dashboard."""
        if getattr(self, "_preservar_grupo_focus", False):
            self._preservar_grupo_focus = False
            focus = getattr(self, "_grupo_focus", None)
        else:
            # Evita quedar atrapado en un solo grado tras resize/navegación
            self._grupo_focus = None
            focus = None
        if focus:
            barra = tk.Frame(self.contenido, bg=self.BG)
            barra.pack(fill="x", padx=18, pady=(14, 0))
            self.boton(
                barra,
                "← Volver al inicio",
                lambda: self.mostrar("Inicio"),
                self.PURPLE,
                texto_legible_sobre(self.PURPLE),
            ).pack(side="left", padx=(0, 6))
            self.boton(
                barra,
                "Ver gestión completa",
                lambda: self._ir_pagina("Gestión Docentes, Alumnos y Grupos"),
                self.DARK,
                self.TEXT_NAV,
            ).pack(side="left")
            self.pagina_grupos()
            return
        self.pagina_registro_docentes()
        self.pagina_grupos()

    def pagina_registro_docentes(self):
        pad = 10 if self.compacto else 18
        sec_form = self.seccion(self.contenido, "Registrar nuevo docente y asignar contraseña")
        sec_form.pack(fill="x", padx=pad, pady=(14, 6))
        box_f = sec_form.body
        fg_main = texto_legible_sobre(self.WHITE)

        grupos_existentes = list(GRADOS_ESCOLARES)

        grid_f = tk.Frame(box_f, bg=self.WHITE)
        grid_f.pack(fill="x")
        cols_form = 1 if self.compacto else self._columnas_para(min_celda=200, max_cols=4)
        for c_i in range(cols_form):
            grid_f.grid_columnconfigure(c_i, weight=1, uniform="doc_reg")

        campos_doc = [
            ("Usuario de acceso", "usuario"),
            ("Nombre del docente", "nombre"),
            ("Grupo asignado", "grupo"),
            ("Contraseña", "clave"),
        ]
        widgets_doc = {}
        for i, (etiqueta, clave) in enumerate(campos_doc):
            r, c = (i, 0) if cols_form == 1 else (i // cols_form * 2, i % cols_form)
            pad_x = (0, 0) if cols_form == 1 else ((0, 6) if c == 0 else ((6, 0) if c == cols_form - 1 else (6, 6)))
            tk.Label(grid_f, text=etiqueta, bg=self.WHITE, fg=fg_main, font=("Segoe UI", 8, "bold")).grid(
                row=r, column=c, sticky="w", padx=pad_x, pady=(8 if r > 0 else 0, 0)
            )
            if clave == "grupo":
                combo_grupo = ttk.Combobox(grid_f, values=grupos_existentes, state="readonly", font=("Segoe UI", 9))
                combo_grupo.set(grupos_existentes[0])
                combo_grupo.grid(row=r + 1, column=c, sticky="ew", padx=pad_x, ipady=6)
                widgets_doc["grupo"] = combo_grupo
            elif clave == "clave":
                box_pwd = tk.Frame(grid_f, bg=self.WHITE)
                box_pwd.grid(row=r + 1, column=c, sticky="ew", padx=pad_x)
                ent_clave = tk.Entry(
                    box_pwd,
                    show="•",
                    font=("Segoe UI", 9),
                    bg=self.WHITE,
                    fg=fg_main,
                    insertbackground=fg_main,
                    relief="flat",
                    highlightthickness=1,
                    highlightbackground=self.BORDER,
                    highlightcolor=self.PURPLE,
                    bd=0,
                )
                ent_clave.pack(side="left", fill="x", expand=True, ipady=6)
                widgets_doc["clave"] = ent_clave
                widgets_doc["box_pwd"] = box_pwd
            else:
                ent = tk.Entry(
                    grid_f,
                    font=("Segoe UI", 9),
                    bg=self.WHITE,
                    fg=fg_main,
                    insertbackground=fg_main,
                    relief="flat",
                    highlightthickness=1,
                    highlightbackground=self.BORDER,
                    highlightcolor=self.PURPLE,
                    bd=0,
                )
                ent.grid(row=r + 1, column=c, sticky="ew", ipady=6, padx=pad_x)
                widgets_doc[clave] = ent

        ent_usuario = widgets_doc["usuario"]
        ent_nombre = widgets_doc["nombre"]
        combo_grupo = widgets_doc["grupo"]
        ent_clave = widgets_doc["clave"]
        box_pwd = widgets_doc["box_pwd"]

        def toggle_pwd():
            if ent_clave.cget("show"):
                ent_clave.configure(show="")
                btn_ver.configure(text="Ocultar")
            else:
                ent_clave.configure(show="•")
                btn_ver.configure(text="Ver")

        btn_ver = tk.Button(
            box_pwd,
            text="Ver",
            command=toggle_pwd,
            bg=self.LAVENDER,
            fg=texto_legible_sobre(self.LAVENDER),
            font=("Segoe UI", 8, "bold"),
            bd=0,
            padx=8,
            pady=5,
            cursor="hand2",
            relief="flat",
        )
        btn_ver.pack(side="left", padx=(4, 0))

        def guardar_docente():
            usr = " ".join(ent_usuario.get().strip().split())
            nom = " ".join(ent_nombre.get().strip().split())
            grp = _normalizar_a_grado(combo_grupo.get().strip())
            pwd = ent_clave.get().strip()
            if not usr or not nom or not grp or not pwd:
                messagebox.showwarning("Campos incompletos", "Completa usuario, nombre, grupo (1°–6°) y contraseña.")
                return
            if len(pwd) < 4:
                messagebox.showwarning("Contraseña corta", "La contraseña debe tener al menos 4 caracteres.")
                return

            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                cur.execute("SELECT id FROM grupos WHERE grupo=%s", (grp,))
                if not cur.fetchone():
                    cur.execute("INSERT INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)", (grp, nom))
                else:
                    cur.execute("UPDATE grupos SET docente=%s WHERE grupo=%s", (nom, grp))

                cur.execute(
                    """
                    INSERT INTO docentes (usuario, nombre, grupo, password_hash)
                    VALUES (%s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE nombre=VALUES(nombre), grupo=VALUES(grupo), password_hash=VALUES(password_hash)
                    """,
                    (usr, nom, grp, hash_password(pwd)),
                )
                db.commit()
                messagebox.showinfo("Docente registrado", f"Se guardó el acceso para '{usr}' ({nom}) en el grupo {grp}.")
                self.mostrar("Registro Docentes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db, cur)

        barra_acc = tk.Frame(box_f, bg=self.WHITE)
        barra_acc.pack(fill="x", pady=(10, 0))
        self.boton(barra_acc, "＋ Guardar docente y contraseña", guardar_docente, self.GOLD, "#FFFFFF").pack(side="left")

        sec_tabla = self.seccion(self.contenido, "Docentes registrados y credenciales activas")
        sec_tabla.pack(fill="x", padx=18, pady=6)

        filas_doc = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id, usuario, nombre, grupo FROM docentes ORDER BY id ASC")
            for did, dusr, dnom, dgrp in cur.fetchall():
                filas_doc.append((did, dusr, dnom, dgrp, "••••••••"))
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        tabla_doc = self.crear_tabla(
            sec_tabla.body,
            ("ID", "Usuario", "Docente", "Grupo", "Contraseña"),
            filas_doc,
            {"Usuario": 130, "Docente": 200, "Grupo": 90, "Contraseña": 110},
            4,
        )

        barra_t = tk.Frame(sec_tabla.body, bg=self.WHITE)
        barra_t.pack(fill="x", pady=(8, 0))

        def cambiar_contrasena_sel():
            if not tabla_doc.selection():
                messagebox.showwarning("Selecciona", "Selecciona un docente de la tabla.")
                return
            vals = tabla_doc.item(tabla_doc.selection()[0], "values")
            doc_id, usr_sel, nom_sel = int(vals[0]), vals[1], vals[2]
            datos = self.formulario_modal(
                f"Cambiar contraseña · {usr_sel}",
                [("Nueva contraseña (mín. 4 caracteres)", "", None)],
            )
            if not datos:
                return
            nueva_pwd = datos["Nueva contraseña (mín. 4 caracteres)"]
            if len(nueva_pwd) < 4:
                messagebox.showwarning("Contraseña corta", "La contraseña debe tener al menos 4 caracteres.")
                return
            db_u = None
            cur_u = None
            try:
                db_u = self.conectar(incluir_bd=True)
                cur_u = db_u.cursor()
                cur_u.execute("UPDATE docentes SET password_hash=%s WHERE id=%s", (hash_password(nueva_pwd), doc_id))
                db_u.commit()
                messagebox.showinfo("Contraseña actualizada", f"Se actualizó la contraseña de {nom_sel} ({usr_sel}).")
                self.mostrar("Registro Docentes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_u, cur_u)

        def eliminar_docente_sel():
            if not tabla_doc.selection():
                messagebox.showwarning("Selecciona", "Selecciona un docente de la tabla.")
                return
            vals = tabla_doc.item(tabla_doc.selection()[0], "values")
            doc_id, usr_sel, nom_sel = int(vals[0]), vals[1], vals[2]
            if not messagebox.askyesno("Eliminar docente", f"¿Deseas eliminar el usuario '{usr_sel}' ({nom_sel})?"):
                return
            db_d = None
            cur_d = None
            try:
                db_d = self.conectar(incluir_bd=True)
                cur_d = db_d.cursor()
                cur_d.execute("DELETE FROM docentes WHERE id=%s", (doc_id,))
                db_d.commit()
                self.mostrar("Registro Docentes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_d, cur_d)

        self.boton(barra_t, "Cambiar contraseña", cambiar_contrasena_sel, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        self.boton(barra_t, "Eliminar docente", eliminar_docente_sel, self.RED, "#FFFFFF").pack(side="left")

    def obtener_metricas(self):
        data = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT nombre, valor FROM metricas")
            data = dict(cur.fetchall())

            cur.execute("SELECT COUNT(*) FROM alumnos")
            total_alumnos = int(cur.fetchone()[0] or 0)
            if total_alumnos:
                data["Alumnos"] = total_alumnos

            hoy_str = date.today().isoformat()
            cur.execute(
                """
                SELECT
                    SUM(CASE WHEN estado='Presente' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN estado='Retardo' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN estado='Falta' THEN 1 ELSE 0 END)
                FROM asistencias WHERE fecha=%s
                """,
                (hoy_str,),
            )
            row_hoy = cur.fetchone()
            if row_hoy and any(v is not None for v in row_hoy):
                data["Presentes"] = int(row_hoy[0] or 0)
                data["Retardos"] = int(row_hoy[1] or 0)
                data["Faltas"] = int(row_hoy[2] or 0)
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)
        return data

    def obtener_alumnos(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id, nombre, grupo, retardos, faltas, tutor, telefono FROM alumnos ORDER BY grupo, nombre")
            return ordenar_alumnos_por_apellido(cur.fetchall())
        except MySQLError:
            return []
        finally:
            cerrar_conexion(db, cur)

    def obtener_grupos(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id, grupo, docente, alumnos FROM grupos ORDER BY id ASC")
            return cur.fetchall()
        except MySQLError:
            return []
        finally:
            cerrar_conexion(db, cur)

    def contar_justificantes(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT COUNT(*) FROM justificantes WHERE estado='Pendiente'")
            return cur.fetchone()[0]
        except MySQLError:
            return 0
        finally:
            cerrar_conexion(db, cur)

    def contar_incidencias(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT COUNT(*) FROM incidencias WHERE estado='Pendiente'")
            return cur.fetchone()[0]
        except MySQLError:
            return 0
        finally:
            cerrar_conexion(db, cur)

    def obtener_estatus_grupos(self):
        """Resumen rápido por grado para el dashboard directivo."""
        hoy = date.today().isoformat()
        por_grado = {
            g: {
                "grado": g,
                "docente": "Sin asignar",
                "alumnos": 0,
                "presentes": 0,
                "retardos_hoy": 0,
                "faltas_hoy": 0,
                "umbral": 0,
                "alertas_nuevas": 0,
            }
            for g in GRADOS_ESCOLARES
        }
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT grupo, docente FROM grupos ORDER BY id ASC")
            for grupo, docente in cur.fetchall():
                grado = _normalizar_a_grado(grupo) or grupo
                if grado not in por_grado:
                    continue
                if docente and docente != "Por asignar" and por_grado[grado]["docente"] == "Sin asignar":
                    por_grado[grado]["docente"] = docente

            cur.execute("SELECT grupo, retardos, faltas FROM alumnos")
            for grupo, ret, fal in cur.fetchall():
                grado = _normalizar_a_grado(grupo) or grupo
                if grado not in por_grado:
                    continue
                por_grado[grado]["alumnos"] += 1
                if int(fal or 0) >= UMBRAL_FALTAS or int(ret or 0) >= UMBRAL_FALTAS:
                    por_grado[grado]["umbral"] += 1

            cur.execute(
                """
                SELECT al.grupo,
                       SUM(CASE WHEN a.estado='Presente' THEN 1 ELSE 0 END),
                       SUM(CASE WHEN a.estado='Retardo' THEN 1 ELSE 0 END),
                       SUM(CASE WHEN a.estado='Falta' THEN 1 ELSE 0 END)
                FROM asistencias a
                JOIN alumnos al ON al.id = a.alumno_id
                WHERE a.fecha=%s
                GROUP BY al.grupo
                """,
                (hoy,),
            )
            for grupo, pres, ret_h, fal_h in cur.fetchall():
                grado = _normalizar_a_grado(grupo) or grupo
                if grado not in por_grado:
                    continue
                por_grado[grado]["presentes"] += int(pres or 0)
                por_grado[grado]["retardos_hoy"] += int(ret_h or 0)
                por_grado[grado]["faltas_hoy"] += int(fal_h or 0)

            cur.execute(
                "SELECT grupo, COUNT(*) FROM alertas_asistencia WHERE visto_direccion=0 GROUP BY grupo"
            )
            for grupo, n in cur.fetchall():
                grado = _normalizar_a_grado(grupo) or grupo
                if grado not in por_grado:
                    continue
                por_grado[grado]["alertas_nuevas"] += int(n or 0)
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)

        resultado = []
        for grado in GRADOS_ESCOLARES:
            info = por_grado[grado]
            if info["alertas_nuevas"] or info["umbral"] or info["faltas_hoy"] >= 3:
                info["estatus"] = "Atención"
                info["color"] = self.RED
                info["bg"] = self.RED_SOFT
            elif info["retardos_hoy"] or info["faltas_hoy"]:
                info["estatus"] = "Vigilancia"
                info["color"] = self.GOLD
                info["bg"] = self.YELLOW_SOFT
            elif info["alumnos"] == 0:
                info["estatus"] = "Sin alumnos"
                info["color"] = self.MUTED
                info["bg"] = self.BG
            else:
                info["estatus"] = "En orden"
                info["color"] = self.TEAL
                info["bg"] = self.GREEN_SOFT
            resultado.append(info)
        return resultado

    def _pintar_estatus_grupos_dashboard(self, parent):
        """Tarjetas-flecha: lado izquierdo recto, punta solo a la derecha."""
        pad = 10 if self.compacto else 18
        ancho = self._ancho_area_contenido()
        cols = self._columnas_para(min_celda=280, max_cols=3)
        tip = 28 if self.compacto else 36
        pad_izq = 16 if self.compacto else 20
        card_h = 88 if self.compacto else 100
        gap = 8 if self.compacto else 12

        fondo = self.BG
        # Colores de tarjeta según tema (legibles en claro y oscuro)
        if self.modo_oscuro:
            fill_base = self.WHITE
            fill_hover = _mezclar_hex(self.WHITE, self.GOLD, 0.18)
            stroke = self.BORDER
            fg_main = self.TEXT_MAIN
            fg_dim = self.MUTED
            fg_titulo = self.GOLD
        else:
            fill_base = self.WHITE
            fill_hover = _mezclar_hex(self.WHITE, self.LAVENDER, 0.55)
            stroke = self.BORDER
            fg_main = self.TEXT_MAIN
            fg_dim = self.MUTED
            fg_titulo = self.NAVY

        wrap = tk.Frame(parent, bg=fondo)
        wrap.pack(fill="x", padx=pad, pady=(2, 14))

        head = tk.Frame(wrap, bg=fondo)
        head.pack(fill="x", pady=(0, 12))
        tk.Label(
            head,
            text="VER GRUPOS",
            bg=fondo,
            fg=fg_titulo,
            font=("Segoe UI", 16 if self.compacto else 20, "bold"),
        ).pack(anchor="w")

        datos = self.obtener_estatus_grupos()
        if not any(d["alumnos"] or d["docente"] != "Sin asignar" for d in datos):
            tk.Label(
                wrap,
                text="Sin grupos con información todavía.",
                bg=fondo,
                fg=fg_dim,
                font=("Segoe UI", 9),
            ).pack(anchor="w")
            return

        grid = tk.Frame(wrap, bg=fondo)
        grid.pack(fill="x")
        for c in range(cols):
            grid.columnconfigure(c, weight=1, uniform="flechas")

        usable = max(220, ancho - pad * 2 - gap * (cols - 1))
        card_w = max(200, usable // cols)

        def _puntos_flecha(w, h, t=tip):
            # Recto a la izquierda, punta solo a la derecha
            return [
                2, 2,
                w - t, 2,
                w - 2, h / 2,
                w - t, h - 2,
                2, h - 2,
            ]

        for i, info in enumerate(datos):
            alumnos = info["alumnos"]
            pct = (info["presentes"] / alumnos * 100) if alumnos else 0.0
            semaforo = info["color"]
            r, c = divmod(i, cols)
            cell = tk.Frame(grid, bg=fondo)
            cell.grid(
                row=r,
                column=c,
                sticky="nsew",
                padx=(0 if c == 0 else gap // 2, gap // 2),
                pady=gap // 2,
            )

            cv = tk.Canvas(
                cell,
                width=card_w,
                height=card_h,
                bg=fondo,
                highlightthickness=0,
                cursor="hand2",
            )
            cv.pack(fill="both", expand=True)

            estado = {"fill": fill_base}

            def _redibujar(cv_=cv, info_=info, alumnos_=alumnos, pct_=pct, sem_=semaforo, st=estado):
                cv_.delete("all")
                w = max(card_w, int(cv_.winfo_width() or card_w))
                h = card_h
                pts = _puntos_flecha(w, h)
                cv_.create_polygon(pts, fill=st["fill"], outline=stroke, width=2, smooth=False)
                tip_x = w - tip
                # Franja de estatus (respeta RED / TEAL / MUTED / GOLD del tema)
                cv_.create_polygon(
                    [
                        4, 4,
                        tip_x - 2, 4,
                        tip_x + 8, 11,
                        tip_x - 2, 11,
                        4, 11,
                    ],
                    fill=sem_,
                    outline="",
                )
                # Barra vertical izquierda (refuerza el lado recto)
                cv_.create_rectangle(3, 12, 7, h - 3, fill=sem_, outline="")

                bx, by = pad_izq + 22, h / 2
                s = 18
                cv_.create_polygon(
                    [bx, by - s, bx + s, by, bx, by + s, bx - s, by],
                    fill=sem_,
                    outline=_mezclar_hex(sem_, "#FFFFFF", 0.28),
                    width=1,
                )
                cv_.create_text(
                    bx,
                    by,
                    text=info_["grado"].replace("°", ""),
                    fill=texto_legible_sobre(sem_),
                    font=("Segoe UI", 11, "bold"),
                )
                cv_.create_text(
                    bx,
                    by + s + 10,
                    text="GRADO",
                    fill=fg_dim,
                    font=("Segoe UI", 6, "bold"),
                )

                text_x = bx + s + 16
                max_doc = max(12, int((tip_x - text_x - 8) / 7))
                docente = info_["docente"]
                if len(docente) > max_doc:
                    docente = docente[: max_doc - 1] + "…"
                cv_.create_text(
                    text_x,
                    h * 0.28,
                    text=docente,
                    anchor="w",
                    fill=fg_main,
                    font=("Segoe UI", 9 if self.compacto else 10, "bold"),
                )
                if alumnos_:
                    detalle = f"{alumnos_} alum.  ·  {info_['presentes']} hoy ({pct_:.0f}%)"
                else:
                    detalle = "Sin matrícula"
                cv_.create_text(
                    text_x,
                    h * 0.52,
                    text=detalle,
                    anchor="w",
                    fill=fg_dim,
                    font=("Segoe UI", 8),
                )
                alerta = []
                if info_["alertas_nuevas"]:
                    alerta.append(f"{info_['alertas_nuevas']} alerta(s)")
                if info_["umbral"]:
                    alerta.append(f"{info_['umbral']} umbral")
                if info_["faltas_hoy"] or info_["retardos_hoy"]:
                    alerta.append(f"{info_['faltas_hoy']}F/{info_['retardos_hoy']}R")
                pie = " · ".join(alerta) if alerta else info_["estatus"]
                cv_.create_text(
                    text_x,
                    h * 0.74,
                    text=pie.upper(),
                    anchor="w",
                    fill=sem_ if alerta else self.GOLD,
                    font=("Segoe UI", 7, "bold"),
                )
                cv_.create_text(
                    w - tip * 0.42,
                    h / 2,
                    text="›",
                    fill=self.GOLD,
                    font=("Segoe UI", 18, "bold"),
                )

            def _abrir(_e=None, g=info["grado"]):
                self._abrir_grupo_desde_dashboard(g)

            def _enter(_e=None, st=estado, redib=_redibujar):
                st["fill"] = fill_hover
                redib()

            def _leave(_e=None, st=estado, redib=_redibujar):
                st["fill"] = fill_base
                redib()

            cv.bind("<Button-1>", _abrir)
            cv.bind("<Enter>", _enter)
            cv.bind("<Leave>", _leave)
            cv.bind("<Configure>", lambda e, redib=_redibujar: redib())
            _redibujar()

    def obtener_datos_graficas_dashboard(self):
        """Datos para gráficas de asistencia (hoy por grado) e incidencias conductuales."""
        asistencia = {g: {"Presente": 0, "Retardo": 0, "Falta": 0} for g in GRADOS_ESCOLARES}
        incidencias_tipo = []
        incidencias_estado = {"Pendiente": 0, "Atendida": 0}
        tendencia = []  # últimos 7 días: (fecha_txt, presentes, faltas, retardos)

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            hoy = date.today().isoformat()
            cur.execute(
                """
                SELECT al.grupo, a.estado, COUNT(*)
                FROM asistencias a
                JOIN alumnos al ON al.id = a.alumno_id
                WHERE a.fecha = %s
                GROUP BY al.grupo, a.estado
                """,
                (hoy,),
            )
            for grupo, estado, n in cur.fetchall():
                grado = _normalizar_a_grado(grupo) or grupo
                if grado not in asistencia:
                    asistencia[grado] = {"Presente": 0, "Retardo": 0, "Falta": 0}
                clave = estado if estado in ("Presente", "Retardo", "Falta") else None
                if clave:
                    asistencia[grado][clave] = int(n or 0)

            cur.execute(
                """
                SELECT tipo, COUNT(*)
                FROM incidencias
                GROUP BY tipo
                ORDER BY COUNT(*) DESC, tipo ASC
                LIMIT 8
                """
            )
            incidencias_tipo = [(str(t or "Otro"), int(c or 0)) for t, c in cur.fetchall()]

            cur.execute(
                """
                SELECT estado, COUNT(*)
                FROM incidencias
                GROUP BY estado
                """
            )
            for estado, n in cur.fetchall():
                clave = "Pendiente" if str(estado).lower().startswith("pend") else "Atendida"
                if str(estado) not in ("Pendiente", "Atendida"):
                    # Agrupa estados desconocidos en Atendida si ya no están pendientes
                    clave = "Pendiente" if "pend" in str(estado).lower() else "Atendida"
                incidencias_estado[clave] = incidencias_estado.get(clave, 0) + int(n or 0)

            desde = (date.today() - timedelta(days=6)).isoformat()
            cur.execute(
                """
                SELECT fecha,
                       SUM(CASE WHEN estado='Presente' THEN 1 ELSE 0 END),
                       SUM(CASE WHEN estado='Falta' THEN 1 ELSE 0 END),
                       SUM(CASE WHEN estado='Retardo' THEN 1 ELSE 0 END)
                FROM asistencias
                WHERE fecha BETWEEN %s AND %s
                GROUP BY fecha
                ORDER BY fecha ASC
                """,
                (desde, hoy),
            )
            por_fecha = {r[0].isoformat() if hasattr(r[0], "isoformat") else str(r[0]): r for r in cur.fetchall()}
            for i in range(6, -1, -1):
                d = date.today() - timedelta(days=i)
                key = d.isoformat()
                row = por_fecha.get(key)
                if row:
                    tendencia.append((d.strftime("%d/%m"), int(row[1] or 0), int(row[2] or 0), int(row[3] or 0)))
                else:
                    tendencia.append((d.strftime("%d/%m"), 0, 0, 0))
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)

        return {
            "asistencia": asistencia,
            "incidencias_tipo": incidencias_tipo,
            "incidencias_estado": incidencias_estado,
            "tendencia": tendencia,
        }

    def _pintar_graficas_dashboard(self, parent):
        """Gráficas de asistencia e incidencias conductuales (reemplaza el panel inferior anterior)."""
        pad = 10 if self.compacto else 18
        datos = self.obtener_datos_graficas_dashboard()
        apilar = self.compacto or self._columnas_para(min_celda=340, max_cols=2) < 2
        alto = 220 if self.compacto else 260

        wrap = tk.Frame(parent, bg=self.BG)
        wrap.pack(fill="both", expand=True, padx=pad, pady=(4, 12))

        col_a = tk.Frame(wrap, bg=self.BG)
        col_b = tk.Frame(wrap, bg=self.BG)
        if apilar:
            col_a.pack(fill="x", pady=(0, 8))
            col_b.pack(fill="both", expand=True)
        else:
            col_a.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            col_b.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
            wrap.grid_columnconfigure(0, weight=1, uniform="graf")
            wrap.grid_columnconfigure(1, weight=1, uniform="graf")

        sec_a = self.seccion(col_a, "Gráfica de asistencia")
        sec_a.pack(fill="both", expand=True)
        self._canvas_grafica_asistencia(sec_a.body, datos, alto)

        sec_b = self.seccion(col_b, "Gráfica de incidencias conductuales")
        sec_b.pack(fill="both", expand=True)
        self._canvas_grafica_incidencias(sec_b.body, datos, alto)

    def _canvas_grafica_asistencia(self, parent, datos, alto):
        bg = self.WHITE
        fg = self.TEXT_MAIN
        muted = self.MUTED
        frame = tk.Frame(parent, bg=bg)
        frame.pack(fill="both", expand=True)

        leyenda = tk.Frame(frame, bg=bg)
        leyenda.pack(fill="x", pady=(0, 4))
        for txt, col in (("Presente", self.GOLD), ("Retardo", self.TEAL), ("Falta", self.RED)):
            item = tk.Frame(leyenda, bg=bg)
            item.pack(side="left", padx=(0, 12))
            tk.Frame(item, bg=col, width=10, height=10).pack(side="left", padx=(0, 4))
            tk.Label(item, text=txt, bg=bg, fg=muted, font=("Segoe UI", 8)).pack(side="left")

        cv = tk.Canvas(frame, height=alto, bg=bg, highlightthickness=0)
        cv.pack(fill="both", expand=True)

        grados = list(GRADOS_ESCOLARES)
        series = [
            ("Presente", self.GOLD),
            ("Retardo", self.TEAL),
            ("Falta", self.RED),
        ]
        asistencia = datos.get("asistencia") or {}
        max_v = 1
        for g in grados:
            fila = asistencia.get(g) or {}
            max_v = max(max_v, fila.get("Presente", 0), fila.get("Retardo", 0), fila.get("Falta", 0))

        def _dibujar(_e=None):
            cv.delete("all")
            w = max(280, int(cv.winfo_width() or 280))
            h = alto
            m_izq, m_der, m_sup, m_inf = 36, 12, 12, 28
            plot_w = w - m_izq - m_der
            plot_h = h - m_sup - m_inf
            # Eje
            cv.create_line(m_izq, m_sup, m_izq, m_sup + plot_h, fill=self.BORDER)
            cv.create_line(m_izq, m_sup + plot_h, m_izq + plot_w, m_sup + plot_h, fill=self.BORDER)
            # Guías
            for k in range(1, 5):
                y = m_sup + plot_h - (plot_h * k / 4)
                cv.create_line(m_izq, y, m_izq + plot_w, y, fill=self.BORDER, dash=(2, 3))
                cv.create_text(m_izq - 6, y, text=str(int(max_v * k / 4)), anchor="e", fill=muted, font=("Segoe UI", 7))

            n = len(grados)
            grupo_w = plot_w / max(n, 1)
            bar_w = max(4, (grupo_w - 10) / 3)
            hay_datos = any(
                (asistencia.get(g) or {}).get(k, 0) > 0 for g in grados for k, _ in series
            )
            if not hay_datos:
                cv.create_text(
                    w / 2,
                    h / 2,
                    text="Sin registros de asistencia hoy",
                    fill=muted,
                    font=("Segoe UI", 10),
                )
                return

            for i, g in enumerate(grados):
                base_x = m_izq + i * grupo_w + 6
                fila = asistencia.get(g) or {}
                for j, (clave, color) in enumerate(series):
                    val = int(fila.get(clave, 0) or 0)
                    bh = (val / max_v) * (plot_h - 4) if max_v else 0
                    x0 = base_x + j * bar_w
                    y0 = m_sup + plot_h - bh
                    cv.create_rectangle(x0, y0, x0 + bar_w - 2, m_sup + plot_h, fill=color, outline="")
                    if val and bh > 14:
                        cv.create_text(
                            x0 + (bar_w - 2) / 2,
                            y0 + 8,
                            text=str(val),
                            fill=texto_legible_sobre(color),
                            font=("Segoe UI", 6, "bold"),
                        )
                cv.create_text(
                    m_izq + i * grupo_w + grupo_w / 2,
                    m_sup + plot_h + 12,
                    text=g,
                    fill=fg,
                    font=("Segoe UI", 8, "bold"),
                )

        cv.bind("<Configure>", _dibujar)
        _dibujar()

        # Mini tendencia 7 días debajo
        tend = datos.get("tendencia") or []
        if any(p + f + r > 0 for _, p, f, r in tend):
            tk.Label(
                frame,
                text="Tendencia 7 días (presentes)",
                bg=bg,
                fg=muted,
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", pady=(6, 2))
            cv2 = tk.Canvas(frame, height=56, bg=bg, highlightthickness=0)
            cv2.pack(fill="x")

            def _tend(_e=None):
                cv2.delete("all")
                w = max(200, int(cv2.winfo_width() or 200))
                h = 56
                vals = [p for _, p, _, _ in tend]
                mx = max(vals) if vals and max(vals) > 0 else 1
                step = w / max(len(tend), 1)
                pts = []
                for i, (lbl, p, _f, _r) in enumerate(tend):
                    x = step * i + step / 2
                    y = h - 14 - (p / mx) * (h - 22)
                    pts.extend([x, y])
                    cv2.create_oval(x - 3, y - 3, x + 3, y + 3, fill=self.GOLD, outline="")
                    cv2.create_text(x, h - 4, text=lbl, fill=muted, font=("Segoe UI", 6))
                if len(pts) >= 4:
                    cv2.create_line(*pts, fill=self.GOLD, width=2, smooth=True)

            cv2.bind("<Configure>", _tend)
            _tend()

    def _canvas_grafica_incidencias(self, parent, datos, alto):
        bg = self.WHITE
        fg = self.TEXT_MAIN
        muted = self.MUTED
        frame = tk.Frame(parent, bg=bg)
        frame.pack(fill="both", expand=True)

        tipos = datos.get("incidencias_tipo") or []
        estados = datos.get("incidencias_estado") or {"Pendiente": 0, "Atendida": 0}
        total_est = sum(estados.values())

        # Donut de estado
        top = tk.Frame(frame, bg=bg)
        top.pack(fill="x", pady=(0, 6))
        cv_d = tk.Canvas(top, width=110, height=110, bg=bg, highlightthickness=0)
        cv_d.pack(side="left", padx=(0, 10))
        cx, cy, r = 55, 55, 40
        if total_est <= 0:
            cv_d.create_oval(cx - r, cy - r, cx + r, cy + r, outline=self.BORDER, width=10)
            cv_d.create_text(cx, cy, text="0", fill=muted, font=("Segoe UI", 14, "bold"))
        else:
            def _arco(inicio, fraccion, color):
                if fraccion <= 0:
                    return inicio
                extent = max(1, int(360 * fraccion))
                cv_d.create_arc(
                    cx - r,
                    cy - r,
                    cx + r,
                    cy + r,
                    start=inicio,
                    extent=extent,
                    style="arc",
                    width=12,
                    outline=color,
                )
                return inicio + extent

            ang = 90
            ang = _arco(ang, estados.get("Pendiente", 0) / total_est, self.RED)
            _arco(ang, estados.get("Atendida", 0) / total_est, self.GOLD)
            cv_d.create_oval(cx - 22, cy - 22, cx + 22, cy + 22, fill=bg, outline="")
            cv_d.create_text(cx, cy - 4, text=str(total_est), fill=fg, font=("Segoe UI", 12, "bold"))
            cv_d.create_text(cx, cy + 12, text="total", fill=muted, font=("Segoe UI", 7))

        info = tk.Frame(top, bg=bg)
        info.pack(side="left", fill="both", expand=True)
        tk.Label(info, text="Estado de casos", bg=bg, fg=fg, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        for txt, col, key in (("Pendientes", self.RED, "Pendiente"), ("Atendidas", self.GOLD, "Atendida")):
            fila = tk.Frame(info, bg=bg)
            fila.pack(fill="x", pady=2)
            tk.Frame(fila, bg=col, width=10, height=10).pack(side="left", padx=(0, 6))
            tk.Label(
                fila,
                text=f"{txt}: {estados.get(key, 0)}",
                bg=bg,
                fg=muted,
                font=("Segoe UI", 8),
            ).pack(side="left")

        tk.Label(
            frame,
            text="Por tipo de incidencia",
            bg=bg,
            fg=fg,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(4, 2))

        cv = tk.Canvas(frame, height=max(140, alto - 130), bg=bg, highlightthickness=0)
        cv.pack(fill="both", expand=True)

        paleta = [self.PURPLE, self.TEAL, self.RED, self.GOLD, self.DARK, "#EAB308", self.RED_DARK, self.MUTED]

        def _barras(_e=None):
            cv.delete("all")
            w = max(220, int(cv.winfo_width() or 220))
            h = max(140, alto - 130)
            if not tipos:
                cv.create_text(
                    w / 2,
                    h / 2,
                    text="Sin incidencias registradas",
                    fill=muted,
                    font=("Segoe UI", 10),
                )
                return
            max_c = max(c for _, c in tipos) or 1
            m_izq = 8
            m_der = 40
            fila_h = max(18, min(28, (h - 8) / len(tipos)))
            for i, (tipo, count) in enumerate(tipos):
                y = 6 + i * fila_h
                color = paleta[i % len(paleta)]
                bar_max = w - m_izq - m_der
                bw = (count / max_c) * bar_max
                cv.create_text(m_izq, y + 4, text=tipo[:22], anchor="nw", fill=fg, font=("Segoe UI", 8))
                yb = y + 14
                cv.create_rectangle(m_izq, yb, m_izq + bar_max, yb + 8, fill=self.BORDER, outline="")
                cv.create_rectangle(m_izq, yb, m_izq + max(bw, 2), yb + 8, fill=color, outline="")
                cv.create_text(m_izq + bar_max + 6, yb + 4, text=str(count), anchor="w", fill=color, font=("Segoe UI", 8, "bold"))

        cv.bind("<Configure>", _barras)
        _barras()

    def _pintar_fondo_recursivo(self, widget, color):
        try:
            widget.configure(bg=color)
        except tk.TclError:
            return
        for hijo in widget.winfo_children():
            self._pintar_fondo_recursivo(hijo, color)

    def _bind_clic_recursivo(self, widget, on_click, on_enter, on_leave):
        try:
            widget.bind("<Button-1>", on_click)
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.configure(cursor="hand2")
        except tk.TclError:
            pass
        for hijo in widget.winfo_children():
            self._bind_clic_recursivo(hijo, on_click, on_enter, on_leave)

    def pagina_inicio(self):
        m = self.obtener_metricas()
        total = m.get("Alumnos", 0)
        presentes = m.get("Presentes", 0)
        retardos = m.get("Retardos", 0)
        faltas = m.get("Faltas", 0)
        incidencias = self.contar_incidencias()

        pad = 10 if self.compacto else 18
        banner = tk.Frame(self.contenido, bg=self.NAVY, padx=pad, pady=12, highlightbackground=self.BORDER, highlightthickness=1)
        banner.pack(fill="x", padx=pad, pady=(12, 8))
        tk.Label(banner, text="CENTRO DE CONTROL ESCOLAR", bg=self.NAVY, fg=self.TEAL, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(
            banner,
            text="Monitoreo en tiempo real de asistencia, avisos y disciplina.",
            bg=self.NAVY,
            fg=self.TEXT_NAV,
            font=("Segoe UI", 11, "bold"),
            wraplength=max(220, self._ancho_area_contenido() - 40),
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        wrap = tk.Frame(self.contenido, bg=self.BG)
        wrap.pack(fill="x", padx=max(8, pad - 4))
        pct_asist = (presentes / total) if total else 0.0
        base_alerta = max(total, 1)
        values = [
            ("Alumnos", total, "Expedientes registrados", self.PURPLE, lambda: self.abrir_vista_kpi("Alumnos"), "👥", 1.0 if total else 0.0),
            ("Presentes", presentes, f"{pct_asist * 100:.1f}% de asistencia hoy" if total else "Sin registros hoy", self.GOLD, lambda: self.abrir_vista_kpi("Presentes"), "✓", pct_asist),
            ("Retardos", retardos, "Registrados hoy", self.TEAL, lambda: self.abrir_vista_kpi("Retardos"), "⏱", min(retardos / base_alerta, 1.0)),
            ("Faltas", faltas, "Registradas hoy", self.RED, lambda: self.abrir_vista_kpi("Faltas"), "!", min(faltas / base_alerta, 1.0)),
            ("Incidencias", incidencias, "Casos pendientes", self.RED_DARK, lambda: self.abrir_vista_kpi("Incidencias"), "⚠", min(incidencias / max(base_alerta * 0.2, 1), 1.0)),
        ]
        cols_kpi = self._columnas_para(min_celda=230, max_cols=3)
        for i, (nombre, valor, detalle, color, comando, icono, progreso) in enumerate(values):
            card = self.tarjeta(wrap, nombre, valor, detalle, color, comando, icono=icono, progreso=progreso)
            card.grid(row=i // cols_kpi, column=i % cols_kpi, sticky="nsew", padx=5, pady=5)
            wrap.grid_columnconfigure(i % cols_kpi, weight=1, uniform="cards")
            wrap.grid_rowconfigure(i // cols_kpi, weight=1)

        self._pintar_estatus_grupos_dashboard(self.contenido)
        self._pintar_graficas_dashboard(self.contenido)

    def crear_tabla(self, parent, columnas, filas, anchos=None, height=7):
        frame = tk.Frame(parent, bg=self.WHITE, highlightbackground=self.BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True)
        tabla = ttk.Treeview(frame, columns=columnas, show="headings", height=height)
        vs = ttk.Scrollbar(frame, orient="vertical", command=tabla.yview)
        hs = ttk.Scrollbar(frame, orient="horizontal", command=tabla.xview)
        tabla.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        tabla.pack(side="left", fill="both", expand=True)
        for col in columnas:
            tabla.heading(col, text=col)
            ancho = (anchos or {}).get(col, 100)
            tabla.column(
                col,
                width=ancho,
                minwidth=40,
                anchor="w" if col in ("Alumno", "Docente", "Tutor/a", "Motivo", "Descripción", "Nota", "Título", "Mensaje", "Entrada", "Asunto", "Evento", "Evidencia") else "center",
                stretch=True,
            )
        for fila in filas:
            tabla.insert("", "end", values=fila)
        return tabla

    def pagina_grupos(self):
        focus = getattr(self, "_grupo_focus", None)
        titulo_sec = f"Grupo {focus} · alumnos y alertas" if focus else "Grupos, alumnos y docentes"
        sec = self.seccion(self.contenido, titulo_sec)
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        box = sec.body

        actions = tk.Frame(box, bg=self.WHITE)
        actions.pack(fill="x", pady=(0, 10))
        if focus:
            acciones_items = [
                ("＋ Alta en este grupo", lambda g=focus: self.alta_alumno_individual(grupo_predefinido=g), self.GOLD, "#FFFFFF"),
                ("Actualizar", lambda g=focus: self._abrir_grupo_desde_dashboard(g), self.BG, texto_legible_sobre(self.BG)),
            ]
        else:
            acciones_items = [
                ("＋ Agregar grupo", self.agregar_grupo, self.GOLD, "#FFFFFF"),
                ("＋ Alta de alumno", self.alta_alumno_individual, self.PURPLE, texto_legible_sobre(self.PURPLE)),
                ("Editar grupo", self.editar_grupo, self.DARK, self.TEXT_NAV),
                ("Eliminar grupo", self.eliminar_grupo, self.RED, "#FFFFFF"),
                ("⬆ Carga masiva grupos", self.carga_masiva_grupos, self.DARK, self.TEXT_NAV),
                ("⬆ Carga masiva alumnos", self.carga_masiva_alumnos, self.TEAL, "#FFFFFF"),
                ("Actualizar", lambda: self._ir_pagina("Gestión Docentes, Alumnos y Grupos"), self.BG, texto_legible_sobre(self.BG)),
            ]
        cols_acc = self._columnas_para(min_celda=160, max_cols=4 if self.compacto else 7)
        for i, (txt, cmd, bgc, fgc) in enumerate(acciones_items):
            btn = self.boton(actions, txt, cmd, bgc, fgc)
            btn.grid(row=i // cols_acc, column=i % cols_acc, sticky="ew", padx=(0, 6), pady=(0, 4))
            actions.grid_columnconfigure(i % cols_acc, weight=1)

        filas = []
        todos_alumnos = []
        alertas_todas = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                """
                SELECT g.grupo, g.docente, g.alumnos,
                       COALESCE(SUM(a.retardos), 0),
                       COALESCE(SUM(a.faltas), 0),
                       COALESCE(SUM(CASE WHEN a.faltas >= %s THEN 1 ELSE 0 END), 0)
                FROM grupos g
                LEFT JOIN alumnos a ON a.grupo = g.grupo
                GROUP BY g.id, g.grupo, g.docente, g.alumnos
                ORDER BY
                  CASE
                    WHEN g.grupo REGEXP '^[0-9]+' THEN CAST(g.grupo AS UNSIGNED)
                    ELSE 99
                  END,
                  g.id ASC
                """,
                (UMBRAL_FALTAS,),
            )
            filas = cur.fetchall()

            cur.execute("SELECT id, nombre, grupo, retardos, faltas, tutor, telefono FROM alumnos ORDER BY grupo, nombre")
            todos_alumnos = ordenar_alumnos_por_apellido(cur.fetchall())
            cur.execute(
                "SELECT id, fecha_hora, docente, alumno, grupo, tipo, retardos, faltas, visto_direccion "
                "FROM alertas_asistencia ORDER BY id DESC LIMIT 300"
            )
            alertas_todas = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        # Índice por grado (1°…6°) para no perder pestañas aunque el Notebook las oculte
        info_por_grado = {}
        for row in filas:
            grado_row = _normalizar_a_grado(row[0]) or row[0]
            if grado_row not in info_por_grado:
                info_por_grado[grado_row] = row

        # En vista completa siempre los 6 grados; con foco del dashboard solo ese
        grados_mostrar = [focus] if focus else list(GRADOS_ESCOLARES)

        # Selector fijo 1°–6° (no depende del Notebook de Windows)
        barra_grados = tk.Frame(box, bg=self.WHITE)
        barra_grados.pack(fill="x", pady=(0, 8))
        tk.Label(
            barra_grados,
            text="Grados:",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 8))
        self._botones_grado = {}
        self._frames_grado = {}
        self._alertas_pendientes_por_grado = {}
        self._datos_grupos_pestanas = {}
        self._grado_activo = None

        holder = tk.Frame(box, bg=self.BG)
        holder.pack(fill="both", expand=True)
        self._holder_grados = holder

        if not focus and not info_por_grado:
            tk.Label(
                holder,
                text="No hay grupos registrados. Usa 'Agregar grupo' o 'Carga masiva grupos'.",
                bg=self.BG,
                fg=self.MUTED,
                font=("Segoe UI", 9),
            ).pack(anchor="w", padx=8, pady=12)
            return

        # Botones de grado en rejilla responsiva (siempre visibles)
        fila_btns = tk.Frame(barra_grados, bg=self.WHITE)
        fila_btns.pack(side="left", fill="x", expand=True)
        cols_g = self._columnas_para(min_celda=70, max_cols=6)
        for i, grado in enumerate(grados_mostrar):
            nuevas_previas = sum(
                1
                for r in alertas_todas
                if (_normalizar_a_grado(r[4]) or r[4]) == grado and not int(r[8] or 0)
            )
            txt_btn = f"{grado} ●" if nuevas_previas else grado
            btn_g = self.boton(
                fila_btns,
                txt_btn,
                lambda g=grado: self._mostrar_frame_grado(g),
                self.BG,
                texto_legible_sobre(self.BG),
                True,
            )
            btn_g.grid(row=i // cols_g, column=i % cols_g, sticky="ew", padx=(0, 6), pady=(0, 4))
            fila_btns.grid_columnconfigure(i % cols_g, weight=1)
            self._botones_grado[grado] = btn_g

        for idx_doc, grado in enumerate(grados_mostrar, start=1):
            fila_g = info_por_grado.get(grado)
            docente = fila_g[1] if fila_g else "Sin asignar"

            alumnos_del_grupo = [
                a for a in todos_alumnos
                if (_normalizar_a_grado(a[2]) or a[2]) == grado
            ]
            total_al = len(alumnos_del_grupo)
            retardos_g = sum(int(a[3] or 0) for a in alumnos_del_grupo)
            faltas_g = sum(int(a[4] or 0) for a in alumnos_del_grupo)
            alertas_grupo = [
                r for r in alertas_todas
                if (_normalizar_a_grado(r[4]) or r[4]) == grado
            ]
            nuevas_alertas = sum(1 for r in alertas_grupo if not int(r[8] or 0))
            alumnos_umbral = [
                a for a in alumnos_del_grupo
                if int(a[4] or 0) >= UMBRAL_FALTAS or int(a[3] or 0) >= UMBRAL_FALTAS
            ]
            alertas_g = len(alumnos_umbral) + nuevas_alertas

            pestana_grupo = tk.Frame(holder, bg=self.BG, padx=12, pady=12)
            self._frames_grado[grado] = pestana_grupo
            self._datos_grupos_pestanas[grado] = (grado, docente)
            ids_nuevas = [r[0] for r in alertas_grupo if not int(r[8] or 0)]
            self._alertas_pendientes_por_grado[grado] = ids_nuevas
            grupo_nombre = grado

            stats_row = tk.Frame(pestana_grupo, bg=self.BG)
            stats_row.pack(fill="x", pady=(0, 10))

            resumen_items = [
                (f"DOCENTE {idx_doc}", docente, self.PURPLE),
                ("ALUMNOS", str(total_al), self.TEAL),
                ("RETARDOS", str(retardos_g), self.GOLD),
                ("FALTAS", str(faltas_g), self.RED),
                ("ALERTAS", str(alertas_g), self.RED_DARK),
            ]
            cols_stats = self._columnas_para(min_celda=150, max_cols=5)
            for idx, (etq, val, col) in enumerate(resumen_items):
                c = tk.Frame(stats_row, bg=self.WHITE, highlightbackground=self.BORDER, highlightthickness=1)
                c.grid(
                    row=idx // cols_stats,
                    column=idx % cols_stats,
                    sticky="nsew",
                    padx=(0 if idx % cols_stats == 0 else 4, 0),
                    pady=(0, 4),
                )
                stats_row.grid_columnconfigure(idx % cols_stats, weight=1)
                tk.Frame(c, bg=col, width=3).pack(side="left", fill="y")
                c_body = tk.Frame(c, bg=self.WHITE, padx=10, pady=7)
                c_body.pack(side="left", fill="both", expand=True)
                tk.Label(c_body, text=etq, bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 7, "bold")).pack(anchor="w")
                tk.Label(
                    c_body,
                    text=val,
                    bg=self.WHITE,
                    fg=texto_legible_sobre(self.WHITE),
                    font=("Segoe UI", 10 if idx == 0 else 13, "bold"),
                    wraplength=max(100, self._ancho_area_contenido() // cols_stats - 40),
                    justify="left",
                ).pack(anchor="w")

            filas_alumnos = []
            for ident, nombre, gpo, ret, fal, tutor, tel in alumnos_del_grupo:
                estado = "Atención" if fal >= UMBRAL_FALTAS else ("Retardos" if ret else "Regular")
                filas_alumnos.append((ident, nombre, gpo, tutor or "—", tel or "—", ret, fal, estado))

            tabla_al = self.crear_tabla(
                pestana_grupo,
                ("ID", "Alumno", "Grupo", "Tutor/a", "Teléfono", "Retardos", "Faltas", "Estado"),
                filas_alumnos,
                {"Alumno": 170, "Tutor/a": 140, "Teléfono": 110, "Estado": 95},
                6,
            )
            tabla_al.tag_configure("retardo", background=self.YELLOW_SOFT, foreground=texto_legible_sobre(self.YELLOW_SOFT))
            tabla_al.tag_configure("falta", background=self.RED_SOFT, foreground=texto_legible_sobre(self.RED_SOFT))
            for item in tabla_al.get_children():
                vals = tabla_al.item(item, "values")
                if int(vals[6]) >= UMBRAL_FALTAS:
                    tabla_al.item(item, tags=("falta",))
                elif int(vals[5]) > 0:
                    tabla_al.item(item, tags=("retardo",))
            aplicar_borde_alerta_tabla(tabla_al, self.modo_oscuro, self.RED, col_estado=7)

            bar_al = tk.Frame(pestana_grupo, bg=self.BG)
            bar_al.pack(fill="x", pady=(10, 0))
            self.boton(
                bar_al,
                "＋ Alta en este grupo",
                lambda g=grupo_nombre: self.alta_alumno_individual(grupo_predefinido=g),
                self.GOLD,
                "#FFFFFF",
            ).pack(side="left", padx=(0, 6))
            self.boton(
                bar_al,
                "Registrar seguimiento",
                lambda t=tabla_al: self._seguimiento_desde_pestana(t),
                self.PURPLE,
                texto_legible_sobre(self.PURPLE),
            ).pack(side="left", padx=(0, 6))
            self.boton(
                bar_al,
                "Editar alumno",
                lambda t=tabla_al: self._editar_alumno_desde_tabla(t),
                self.DARK,
                self.TEXT_NAV,
            ).pack(side="left", padx=(0, 6))
            self.boton(
                bar_al,
                "Eliminar alumno",
                lambda t=tabla_al: self._eliminar_alumno_desde_tabla(t),
                self.RED,
                "#FFFFFF",
            ).pack(side="left", padx=(0, 6))
            self.boton(
                bar_al,
                f"⬆ Cargar alumnos en {grupo_nombre}",
                lambda g=grupo_nombre: self.carga_masiva_alumnos(grupo_predefinido=g),
                self.TEAL,
                "#FFFFFF",
            ).pack(side="left", padx=(0, 6))
            agregar_botones_pdf(
                self, bar_al, tabla_al, "alumnos", f"Lista de alumnos · Grupo {grupo_nombre}", f"alumnos_{grupo_nombre.replace('°', '')}",
                subtitulo=f"Grupo {grupo_nombre} · Docente: {docente}",
                cabecera=[("Grupo", grupo_nombre), ("Docente", docente), ("Alumnos", total_al)],
                pesos=[28, 8, 24, 14, 9, 8, 10],
            )

            # Alertas del grupo: docentes + alumnos en umbral
            bloque_alertas = tk.Frame(pestana_grupo, bg=self.WHITE, highlightbackground=self.BORDER, highlightthickness=1)
            bloque_alertas.pack(fill="both", expand=True, pady=(14, 0))
            cab_alertas = tk.Frame(bloque_alertas, bg=self.WHITE, padx=12, pady=10)
            cab_alertas.pack(fill="x")
            tk.Frame(cab_alertas, bg=self.RED, width=4, height=16).pack(side="left", padx=(0, 8))
            tk.Label(
                cab_alertas,
                text=f"Alertas de {grado} · {nuevas_alertas} sin revisar",
                bg=self.WHITE,
                fg=texto_legible_sobre(self.WHITE),
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left")
            self.boton(
                cab_alertas,
                "Marcar alertas como revisadas",
                lambda g=grado, ids=[r[0] for r in alertas_grupo if not int(r[8] or 0)]: self._marcar_alertas_grupo_revisadas(g, ids),
                self.DARK,
                self.TEXT_NAV,
                True,
            ).pack(side="right")

            cuerpo_alertas = tk.Frame(bloque_alertas, bg=self.WHITE, padx=12, pady=12)
            cuerpo_alertas.pack(fill="both", expand=True)
            tk.Label(
                cuerpo_alertas,
                text="Revisa por grupo para decidir seguimientos, cartas o contacto con tutores.",
                bg=self.WHITE,
                fg=self.MUTED,
                font=("Segoe UI", 8),
            ).pack(anchor="w", pady=(0, 8))

            tk.Label(
                cuerpo_alertas,
                text="Reportes enviados por docentes",
                bg=self.WHITE,
                fg=texto_legible_sobre(self.WHITE),
                font=("Segoe UI", 9, "bold"),
            ).pack(anchor="w", pady=(0, 4))
            if alertas_grupo:
                filas_ad = [
                    (
                        r[1],
                        r[2],
                        ("● " if not int(r[8] or 0) else "") + str(r[3]),
                        r[5],
                        r[6],
                        r[7],
                    )
                    for r in alertas_grupo[:40]
                ]
                tabla_ad = self.crear_tabla(
                    cuerpo_alertas,
                    ("Fecha", "Docente", "Alumno", "Tipo", "Retardos", "Faltas"),
                    filas_ad,
                    {"Fecha": 120, "Docente": 130, "Alumno": 150, "Tipo": 90},
                    4,
                )
                tabla_ad.tag_configure("nuevo", font=("Segoe UI", 9, "bold"), foreground=self.RED)
                for item, r in zip(tabla_ad.get_children(), alertas_grupo[:40]):
                    if not int(r[8] or 0):
                        tabla_ad.item(item, tags=("nuevo",))
            else:
                tk.Label(
                    cuerpo_alertas,
                    text="Sin alertas enviadas por docentes en este grupo.",
                    bg=self.WHITE,
                    fg=self.MUTED,
                    font=("Segoe UI", 9),
                ).pack(anchor="w", pady=(0, 8))

            tk.Label(
                cuerpo_alertas,
                text="Alumnos en umbral (3 faltas o 3 retardos)",
                bg=self.WHITE,
                fg=texto_legible_sobre(self.WHITE),
                font=("Segoe UI", 9, "bold"),
            ).pack(anchor="w", pady=(10, 4))
            if alumnos_umbral:
                filas_um = [
                    (
                        a[0],
                        a[1],
                        a[3],
                        a[4],
                        "Faltas" if int(a[4] or 0) >= UMBRAL_FALTAS else "Retardos",
                        a[5] or "—",
                        a[6] or "—",
                    )
                    for a in alumnos_umbral
                ]
                tabla_um = self.crear_tabla(
                    cuerpo_alertas,
                    ("ID", "Alumno", "Retardos", "Faltas", "Motivo", "Tutor/a", "Teléfono"),
                    filas_um,
                    {"Alumno": 150, "Motivo": 90, "Tutor/a": 130, "Teléfono": 100},
                    4,
                )
                tabla_um.tag_configure("falta", background=self.RED_SOFT, foreground=texto_legible_sobre(self.RED_SOFT))
                tabla_um.tag_configure("retardo", background=self.YELLOW_SOFT, foreground=texto_legible_sobre(self.YELLOW_SOFT))
                for item in tabla_um.get_children():
                    v = tabla_um.item(item, "values")
                    tabla_um.item(item, tags=("falta" if int(v[3]) >= UMBRAL_FALTAS else "retardo",))
                aplicar_borde_alerta_tabla(tabla_um, self.modo_oscuro, self.RED, col_estado=4)
            else:
                tk.Label(
                    cuerpo_alertas,
                    text="Ningún alumno de este grupo alcanzó el umbral.",
                    bg=self.WHITE,
                    fg=self.MUTED,
                    font=("Segoe UI", 9),
                ).pack(anchor="w")

        if focus and focus not in self._frames_grado:
            vacio = tk.Frame(holder, bg=self.WHITE, padx=16, pady=16)
            self._frames_grado[focus] = vacio
            tk.Label(
                vacio,
                text=f"El grupo {focus} aún no está registrado. Usa «Ver gestión completa» para crearlo.",
                bg=self.WHITE,
                fg=self.MUTED,
                font=("Segoe UI", 9),
                wraplength=520,
                justify="left",
            ).pack(anchor="w")

        primero = grados_mostrar[0] if grados_mostrar else None
        if primero:
            self._mostrar_frame_grado(primero)

    def _resaltar_botones_grado(self, grado_activo):
        for g, btn in (getattr(self, "_botones_grado", {}) or {}).items():
            try:
                if not btn.winfo_exists():
                    continue
                activo = g == grado_activo
                pendientes = (getattr(self, "_alertas_pendientes_por_grado", {}) or {}).get(g) or []
                txt = f"{g} ●" if (pendientes and not activo) else g
                btn.configure(
                    text=txt,
                    bg=self.PURPLE if activo else self.BG,
                    fg=texto_legible_sobre(self.PURPLE) if activo else texto_legible_sobre(self.BG),
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                )
            except tk.TclError:
                pass

    def _mostrar_frame_grado(self, grado):
        frames = getattr(self, "_frames_grado", {}) or {}
        fr = frames.get(grado)
        if fr is None:
            return
        for g, frame in frames.items():
            try:
                frame.pack_forget()
            except tk.TclError:
                pass
        try:
            fr.pack(fill="both", expand=True)
        except tk.TclError:
            return
        self._grado_activo = grado
        self._resaltar_botones_grado(grado)
        self._marcar_alertas_grado_vista(grado)

    def _marcar_alertas_grado_vista(self, grado):
        """Al abrir/ver un grupo, las alertas de docentes dejan de contar en el menú."""
        pend = getattr(self, "_alertas_pendientes_por_grado", None) or {}
        ids = pend.get(grado) or []
        if not ids:
            return
        if self._marcar_alertas_ids(ids, silencioso=True):
            pend[grado] = []
            try:
                btn = (getattr(self, "_botones_grado", {}) or {}).get(grado)
                if btn and btn.winfo_exists():
                    btn.configure(text=grado)
            except tk.TclError:
                pass
            self._refrescar_menu_lateral()

    def _marcar_alertas_ids(self, ids, silencioso=False):
        if not ids:
            return False
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            placeholders = ", ".join(["%s"] * len(ids))
            cur.execute(
                f"UPDATE alertas_asistencia SET visto_direccion=1 WHERE id IN ({placeholders}) AND visto_direccion=0",
                tuple(ids),
            )
            db.commit()
            return cur.rowcount > 0 or silencioso
        except MySQLError as e:
            if not silencioso:
                messagebox.showerror("Error MySQL", str(e))
            return False
        finally:
            cerrar_conexion(db, cur)

    def _marcar_alertas_grupo_revisadas(self, grado, ids):
        if not ids:
            messagebox.showinfo("Alertas", f"No hay alertas pendientes por revisar en {grado}.")
            return
        if self._marcar_alertas_ids(ids, silencioso=False):
            messagebox.showinfo("Alertas", f"Se marcaron {len(ids)} alerta(s) de {grado} como revisadas.")
        if getattr(self, "_grupo_focus", None):
            self._abrir_grupo_desde_dashboard(grado)
        else:
            self.mostrar("Grupos y Docentes")

    def alta_alumno_individual(self, grupo_predefinido=None):
        grupos_disp = list(GRADOS_ESCOLARES)
        pre = _normalizar_a_grado(grupo_predefinido) if grupo_predefinido else None
        grupo_ini = pre if pre in grupos_disp else grupos_disp[0]
        datos = self.formulario_modal(
            "Dar de alta alumno",
            [
                ("Nombre completo del alumno", "", None),
                ("Grupo", grupo_ini, grupos_disp),
                ("Nombre del tutor/a", "", None),
                ("Número de teléfono", "", None),
            ],
        )
        if not datos:
            return
        nombre_al = datos["Nombre completo del alumno"]
        grupo_al = _normalizar_a_grado(datos["Grupo"])
        tutor_al = datos["Nombre del tutor/a"]
        tel_al = datos["Número de teléfono"]
        if not grupo_al:
            messagebox.showwarning("Grado inválido", "El grupo debe ser 1°, 2°, 3°, 4°, 5° o 6°.")
            return

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)",
                (grupo_al, "Por asignar"),
            )
            cur.execute(
                "INSERT INTO alumnos (nombre, grupo, retardos, faltas, tutor, telefono) VALUES (%s, %s, 0, 0, %s, %s)",
                (nombre_al, grupo_al, tutor_al, tel_al),
            )
            sincronizar_conteo_grupos(cur)
            db.commit()
            messagebox.showinfo(
                "Alumno registrado",
                f"Se dio de alta a '{nombre_al}' en {grupo_al}\nTutor/a: {tutor_al} · Tel: {tel_al}",
            )
            self.mostrar("Grupos y Docentes")
        except IntegrityError:
            messagebox.showwarning("Duplicado", f"El alumno '{nombre_al}' ya está registrado en el grupo {grupo_al}.")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def _editar_alumno_desde_tabla(self, tabla):
        if not tabla or not tabla.selection():
            messagebox.showwarning("Selecciona", "Selecciona un alumno de la tabla.")
            return
        vals = tabla.item(tabla.selection()[0], "values")
        alumno_id = int(vals[0])
        grupos_disp = list(GRADOS_ESCOLARES)
        tutor_act = "" if vals[3] == "—" else vals[3]
        tel_act = "" if vals[4] == "—" else vals[4]
        datos = self.formulario_modal(
            "Editar alumno",
            [
                ("Nombre completo", vals[1], None),
                ("Grupo", vals[2], grupos_disp),
                ("Nombre del tutor/a", tutor_act, None),
                ("Número de teléfono", tel_act, None),
                ("Retardos", vals[5], None),
                ("Faltas", vals[6], None),
            ],
        )
        if not datos:
            return
        try:
            ret_val = int(datos["Retardos"])
            fal_val = int(datos["Faltas"])
            if ret_val < 0 or fal_val < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Valor inválido", "Retardos y faltas deben ser números enteros no negativos.")
            return

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "UPDATE alumnos SET nombre=%s, grupo=%s, tutor=%s, telefono=%s, retardos=%s, faltas=%s WHERE id=%s",
                (
                    datos["Nombre completo"],
                    datos["Grupo"],
                    datos["Nombre del tutor/a"],
                    datos["Número de teléfono"],
                    ret_val,
                    fal_val,
                    alumno_id,
                ),
            )
            sincronizar_conteo_grupos(cur)
            db.commit()
            self.mostrar("Grupos y Docentes")
        except IntegrityError:
            messagebox.showwarning("Duplicado", "Ya existe un alumno con ese nombre en ese grupo.")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def _eliminar_alumno_desde_tabla(self, tabla):
        if not tabla or not tabla.selection():
            messagebox.showwarning("Selecciona", "Selecciona un alumno de la tabla.")
            return
        vals = tabla.item(tabla.selection()[0], "values")
        alumno_id, nombre_al = int(vals[0]), vals[1]
        if not messagebox.askyesno("Eliminar alumno", f"¿Deseas eliminar a '{nombre_al}' y su historial de asistencia?"):
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("DELETE FROM alumnos WHERE id=%s", (alumno_id,))
            sincronizar_conteo_grupos(cur)
            db.commit()
            self.mostrar("Grupos y Docentes")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def _seguimiento_desde_pestana(self, tabla):
        if not tabla or not tabla.selection():
            messagebox.showwarning("Selecciona", "Selecciona un alumno de la tabla.")
            return
        fila = tabla.item(tabla.selection()[0], "values")
        self.registrar_seguimiento(int(fila[0]), fila[1])

    def carga_masiva_grupos(self):
        def procesar(filas):
            insertados = 0
            actualizados = 0
            errores = []
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                for idx, fila in enumerate(filas, start=1):
                    if len(fila) < 2 or not fila[0] or not fila[1]:
                        errores.append(f"Fila {idx}: faltan grupo o docente.")
                        continue
                    grupo = fila[0]
                    docente = fila[1]
                    try:
                        alumnos_cant = int(fila[2]) if len(fila) >= 3 and fila[2] else 0
                    except ValueError:
                        errores.append(f"Fila {idx}: cantidad de alumnos no válida ('{fila[2]}').")
                        continue
                    cur.execute("SELECT id FROM grupos WHERE grupo=%s", (grupo,))
                    if cur.fetchone():
                        cur.execute(
                            "UPDATE grupos SET docente=%s, alumnos=%s WHERE grupo=%s",
                            (docente, alumnos_cant, grupo),
                        )
                        actualizados += 1
                    else:
                        cur.execute(
                            "INSERT INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, %s)",
                            (grupo, docente, alumnos_cant),
                        )
                        insertados += 1
                sincronizar_conteo_grupos(cur)
                db.commit()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e), parent=self.root)
                return None
            finally:
                cerrar_conexion(db, cur)
            msg = f"Grupos agregados: {insertados}\nGrupos actualizados: {actualizados}"
            if errores:
                msg += f"\nErrores ({len(errores)}):\n" + "\n".join(errores[:8])
            messagebox.showinfo("Carga masiva completada", msg)
            self.mostrar("Grupos y Docentes")
            return True

        abrir_modal_carga_masiva(
            self,
            "Carga masiva de grupos",
            "Importa varios grupos a la vez desde CSV o pegando filas.",
            ["grupo", "docente", "alumnos"],
            [["5° B", "Elena Soto Vargas", "29"], ["6° A", "Carlos Méndez Ortiz", "30"]],
            procesar,
        )

    def carga_masiva_alumnos(self, grupo_predefinido=None):
        def procesar(filas):
            insertados = 0
            omitidos = 0
            errores = []
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                for idx, fila in enumerate(filas, start=1):
                    if grupo_predefinido:
                        if not fila[0]:
                            errores.append(f"Fila {idx}: falta nombre del alumno.")
                            continue
                        nombre = fila[0]
                        grupo = grupo_predefinido
                        tutor = fila[1] if len(fila) >= 2 else ""
                        telefono = fila[2] if len(fila) >= 3 else ""
                        ret_idx, fal_idx = 3, 4
                    else:
                        if len(fila) < 2 or not fila[0] or not fila[1]:
                            errores.append(f"Fila {idx}: faltan nombre o grupo.")
                            continue
                        nombre = fila[0]
                        grupo = fila[1]
                        tutor = fila[2] if len(fila) >= 3 else ""
                        telefono = fila[3] if len(fila) >= 4 else ""
                        ret_idx, fal_idx = 4, 5
                    try:
                        retardos = int(fila[ret_idx]) if len(fila) > ret_idx and fila[ret_idx] else 0
                        faltas = int(fila[fal_idx]) if len(fila) > fal_idx and fila[fal_idx] else 0
                    except ValueError:
                        errores.append(f"Fila {idx}: retardos o faltas deben ser números enteros.")
                        continue
                    cur.execute(
                        "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)",
                        (grupo, "Por asignar"),
                    )
                    cur.execute(
                        "INSERT IGNORE INTO alumnos (nombre, grupo, tutor, telefono, retardos, faltas) VALUES (%s, %s, %s, %s, %s, %s)",
                        (nombre, grupo, tutor, telefono, retardos, faltas),
                    )
                    if cur.rowcount > 0:
                        insertados += 1
                    else:
                        omitidos += 1
                sincronizar_conteo_grupos(cur)
                db.commit()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e), parent=self.root)
                return None
            finally:
                cerrar_conexion(db, cur)
            msg = f"Alumnos importados: {insertados}\nDuplicados omitidos: {omitidos}"
            if errores:
                msg += f"\nErrores ({len(errores)}):\n" + "\n".join(errores[:8])
            messagebox.showinfo("Carga masiva completada", msg)
            self.mostrar("Grupos y Docentes")
            return True

        if grupo_predefinido:
            abrir_modal_carga_masiva(
                self,
                f"Carga masiva de alumnos ({grupo_predefinido})",
                f"Importa alumnos con tutor/a y teléfono al grupo {grupo_predefinido}.",
                ["nombre", "tutor", "telefono", "retardos", "faltas"],
                [["Isac Herrera Luz", "María Luz", "5512345690", "0", "0"]],
                procesar,
            )
        else:
            abrir_modal_carga_masiva(
                self,
                "Carga masiva de alumnos",
                "Importa múltiples alumnos en lote incluyendo tutor/a y teléfono.",
                ["nombre", "grupo", "tutor", "telefono", "retardos", "faltas"],
                [["Isac Herrera Luz", "5°", "María Luz", "5512345690", "0", "0"]],
                procesar,
            )

    def agregar_grupo(self):
        datos = self.formulario_modal(
            "Agregar grupo",
            [
                ("Nombre del grupo", "1°", list(GRADOS_ESCOLARES)),
                ("Nombre del docente", "", None),
            ],
        )
        if not datos:
            return
        grado = _normalizar_a_grado(datos["Nombre del grupo"])
        if not grado:
            messagebox.showwarning("Grado inválido", "El grupo debe ser 1°, 2°, 3°, 4°, 5° o 6°.")
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "INSERT INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)",
                (grado, datos["Nombre del docente"]),
            )
            db.commit()
            self.mostrar("Grupos y Docentes")
        except IntegrityError:
            messagebox.showwarning("Grupo existente", f"El grado {grado} ya está registrado.")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def editar_grupo(self):
        datos_pestanas = getattr(self, "_datos_grupos_pestanas", {}) or {}
        grupo_activo = getattr(self, "_grado_activo", None)
        if not grupo_activo or grupo_activo not in datos_pestanas:
            messagebox.showwarning("Selecciona", "Selecciona el grado que deseas editar (botones 1°–6°).")
            return
        grupo_original, docente_actual = datos_pestanas[grupo_activo]
        datos = self.formulario_modal(
            "Editar grupo",
            [
                ("Nombre del grupo", grupo_original, list(GRADOS_ESCOLARES)),
                ("Nombre del docente", docente_actual, None),
            ],
        )
        if not datos:
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            nuevo_grupo = _normalizar_a_grado(datos["Nombre del grupo"])
            if not nuevo_grupo:
                messagebox.showwarning("Grado inválido", "El grupo debe ser 1°, 2°, 3°, 4°, 5° o 6°.")
                return
            nuevo_docente = datos["Nombre del docente"].strip()
            cur.execute(
                "UPDATE grupos SET grupo=%s, docente=%s WHERE grupo=%s",
                (nuevo_grupo, nuevo_docente, grupo_original),
            )
            cur.execute(
                "UPDATE docentes SET grupo=%s, nombre=%s WHERE grupo=%s",
                (nuevo_grupo, nuevo_docente, grupo_original),
            )
            if nuevo_grupo != grupo_original:
                cur.execute(
                    "UPDATE alumnos SET grupo=%s WHERE grupo=%s",
                    (nuevo_grupo, grupo_original),
                )
            sincronizar_conteo_grupos(cur)
            db.commit()
            self.mostrar("Grupos y Docentes")
        except IntegrityError:
            messagebox.showwarning("Nombre duplicado", "Ya existe un grupo con ese nombre.")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def eliminar_grupo(self):
        datos_pestanas = getattr(self, "_datos_grupos_pestanas", {}) or {}
        grupo_activo = getattr(self, "_grado_activo", None)
        if not grupo_activo or grupo_activo not in datos_pestanas:
            messagebox.showwarning("Selecciona", "Selecciona el grado que deseas eliminar (botones 1°–6°).")
            return
        grupo_sel, _ = datos_pestanas[grupo_activo]
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT COUNT(*) FROM alumnos WHERE grupo=%s", (grupo_sel,))
            cant_al = int(cur.fetchone()[0] or 0)
            if cant_al > 0:
                messagebox.showwarning(
                    "Grupo con alumnos",
                    f"El grupo '{grupo_sel}' tiene {cant_al} alumno(s) asignado(s). Reasigna o elimina primero sus alumnos.",
                )
                return
            if not messagebox.askyesno("Eliminar grupo", f"¿Deseas eliminar el grupo '{grupo_sel}'?"):
                return
            cur.execute("DELETE FROM docentes WHERE grupo=%s", (grupo_sel,))
            cur.execute("DELETE FROM grupos WHERE grupo=%s", (grupo_sel,))
            db.commit()
            self.mostrar("Grupos y Docentes")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def alumno_seleccionado(self, tabla=None):
        tabla = tabla or getattr(self, "tabla_alumnos", None)
        if tabla and tabla.selection():
            return tabla.item(tabla.selection()[0], "values")
        return None

    def registrar_seguimiento(self, alumno_id, nombre):
        datos = self.formulario_modal("Registrar seguimiento", [(f"Nota para {nombre}", "", None)])
        if not datos:
            return
        nota = datos[f"Nota para {nombre}"]
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "INSERT INTO seguimientos (alumno_id, fecha, nota) VALUES (%s, %s, %s)",
                (alumno_id, date.today().isoformat(), nota),
            )
            db.commit()
            messagebox.showinfo("Guardado", "La nota se registró correctamente.")
            self.mostrar(self.pagina)
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def pagina_comunicados(self):
        sec = self.seccion(self.contenido, "Módulo de Comunicados y Avisos Oficiales")
        sec.pack(fill="x", padx=18, pady=(14, 6))
        self.boton(sec.body, "＋ Redactar Comunicado", self.agregar_comunicado, self.GOLD, "#FFFFFF").pack(anchor="w")

        sec_list = self.seccion(self.contenido, "Historial de Comunicados Emitidos")
        sec_list.pack(fill="both", padx=18, pady=6)
        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id, fecha, titulo, mensaje FROM comunicados ORDER BY id DESC")
            rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)
        tabla_com = self.crear_tabla(sec_list.body, ("ID", "Fecha", "Título", "Mensaje"), rows, {"Título": 160, "Mensaje": 240}, 6)

        def eliminar_comunicado():
            if not tabla_com.selection():
                messagebox.showwarning("Selecciona", "Selecciona un comunicado.")
                return
            ident = tabla_com.item(tabla_com.selection()[0], "values")[0]
            if not messagebox.askyesno("Eliminar", "¿Deseas eliminar el comunicado seleccionado?"):
                return
            db_d = None
            cur_d = None
            try:
                db_d = self.conectar(incluir_bd=True)
                cur_d = db_d.cursor()
                cur_d.execute("DELETE FROM comunicados WHERE id=%s", (ident,))
                db_d.commit()
                self.mostrar("Comunicados Oficiales")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_d, cur_d)

        barra_com = tk.Frame(sec_list.body, bg=self.WHITE)
        barra_com.pack(fill="x", pady=(8, 0))
        self.boton(barra_com, "Eliminar comunicado", eliminar_comunicado, self.RED, "#FFFFFF").pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, barra_com, tabla_com, "comunicados", "Comunicados oficiales", "comunicados_oficiales",
            subtitulo="Historial de comunicados emitidos por la Dirección",
            cabecera=[("Emite", "Dirección escolar")], pesos=[12, 28, 60],
        )

    def _conteos_insignias(self):
        cuentas = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT COUNT(*) FROM mensajes_docente WHERE estado='Enviado'")
            cuentas["Mensajes de Docentes"] = int(cur.fetchone()[0] or 0)
            cur.execute("SELECT COUNT(*) FROM alertas_asistencia WHERE visto_direccion=0")
            cuentas["Gestión Docentes, Alumnos y Grupos"] = int(cur.fetchone()[0] or 0)
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)
        return cuentas

    def _max_id_alertas(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT COALESCE(MAX(id), 0) FROM alertas_asistencia")
            return int(cur.fetchone()[0] or 0)
        except MySQLError:
            return 0
        finally:
            cerrar_conexion(db, cur)

    def _asegurar_polling_alertas(self):
        """Revisa cada 15 s si algún docente generó alertas nuevas (útil con varios equipos en red)."""
        if getattr(self, "_poll_id", None) is not None:
            return
        if getattr(self, "_ultima_alerta_avisada", None) is None:
            self._ultima_alerta_avisada = self._max_id_alertas()
        try:
            self._poll_id = self.root.after(15000, self._poll_alertas)
        except tk.TclError:
            self._poll_id = None

    def _poll_alertas(self):
        self._poll_id = None
        items = getattr(self, "_items_menu", None) or {}
        try:
            panel_activo = any(v[2].winfo_exists() for v in items.values())
        except tk.TclError:
            panel_activo = False
        if not panel_activo:
            return  # se cerró la sesión: se vuelve a programar al abrir el panel
        nuevas = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, docente, alumno, grupo, tipo, retardos, faltas FROM alertas_asistencia "
                "WHERE id > %s ORDER BY id",
                (self._ultima_alerta_avisada,),
            )
            nuevas = cur.fetchall()
        except MySQLError:
            nuevas = []
        finally:
            cerrar_conexion(db, cur)
        if nuevas:
            self._ultima_alerta_avisada = max(int(f[0]) for f in nuevas)
            self._refrescar_menu_lateral()
            self._mostrar_aviso_alerta(nuevas)
        self._asegurar_polling_alertas()

    def _mostrar_aviso_alerta(self, filas):
        try:
            toast = tk.Toplevel(self.root)
            toast.overrideredirect(True)
            toast.attributes("-topmost", True)
            toast.configure(bg=self.RED, padx=2, pady=2)
            cuerpo = tk.Frame(toast, bg=self.WHITE, padx=16, pady=12)
            cuerpo.pack()
            fg = texto_legible_sobre(self.WHITE)
            tk.Label(cuerpo, text="⚠ Nueva alerta de asistencia", bg=self.WHITE, fg=self.RED, font=("Segoe UI", 10, "bold")).pack(anchor="w")
            for _id, docente, alumno, grupo, _tipo, ret, fal in filas[:3]:
                tk.Label(
                    cuerpo,
                    text=f"{alumno} · {grupo}: {fal} falta(s), {ret} retardo(s)\nReportado por {docente}",
                    bg=self.WHITE, fg=fg, font=("Segoe UI", 9), justify="left",
                ).pack(anchor="w", pady=(6, 0))
            if len(filas) > 3:
                tk.Label(cuerpo, text=f"+ {len(filas) - 3} alerta(s) más", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))
            botones = tk.Frame(cuerpo, bg=self.WHITE)
            botones.pack(fill="x", pady=(10, 0))

            def ver():
                toast.destroy()
                self.mostrar("Grupos y Docentes")

            self.boton(botones, "Ver por grupo", ver, self.RED, "#FFFFFF").pack(side="left", padx=(0, 6))
            self.boton(botones, "Cerrar", toast.destroy, self.BG, texto_legible_sobre(self.BG)).pack(side="left")
            toast.update_idletasks()
            x = self.root.winfo_rootx() + self.root.winfo_width() - toast.winfo_width() - 24
            y = self.root.winfo_rooty() + self.root.winfo_height() - toast.winfo_height() - 48
            toast.geometry(f"+{max(0, x)}+{max(0, y)}")
            toast.after(12000, lambda: toast.winfo_exists() and toast.destroy())
        except tk.TclError:
            pass

    def pagina_mensajes_docentes(self):
        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, fecha, docente, asunto, mensaje, estado, respuesta "
                "FROM mensajes_docente ORDER BY id DESC"
            )
            rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        sin_leer = sum(1 for r in rows if r[5] == "Enviado")
        sec = self.seccion(self.contenido, f"Bandeja de mensajes de docentes ({len(rows)} · {sin_leer} sin leer)")
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 14))
        tk.Label(
            sec.body,
            text="Mensajes y solicitudes enviados por los docentes. Ábrelos para marcarlos como leídos y respóndeles desde aquí.",
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(0, 8))

        filas_vista = [
            (r[0], r[1], r[2], r[3], r[4], "● Sin leer" if r[5] == "Enviado" else r[5])
            for r in rows
        ]
        tabla = self.crear_tabla(
            sec.body,
            ("ID", "Fecha", "Docente", "Asunto", "Mensaje", "Estado"),
            filas_vista,
            {"Docente": 140, "Asunto": 160, "Mensaje": 260, "Estado": 100},
            8,
        )
        tabla.tag_configure("nuevo", font=("Segoe UI", 9, "bold"), foreground=self.TEAL)
        for item, r in zip(tabla.get_children(), rows):
            if r[5] == "Enviado":
                tabla.item(item, tags=("nuevo",))
        completos = {str(r[0]): r for r in rows}

        def _seleccionada():
            if not tabla.selection():
                messagebox.showwarning("Selecciona", "Selecciona un mensaje.")
                return None
            return completos.get(str(tabla.item(tabla.selection()[0], "values")[0]))

        def _marcar_leido(ident):
            db_l = None
            cur_l = None
            try:
                db_l = self.conectar(incluir_bd=True)
                cur_l = db_l.cursor()
                cur_l.execute("UPDATE mensajes_docente SET estado='Leído' WHERE id=%s AND estado='Enviado'", (ident,))
                db_l.commit()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_l, cur_l)

        def responder(fila=None):
            fila = fila or _seleccionada()
            if not fila:
                return
            ident, _, docente, asunto, _, _, respuesta_prev = fila
            datos = self.formulario_modal(f"Responder a {docente}", [(f"Respuesta · {asunto}", respuesta_prev or "", None)])
            if not datos:
                return
            texto = list(datos.values())[0].strip()
            if not texto:
                messagebox.showwarning("Vacío", "Escribe una respuesta.")
                return
            db_r = None
            cur_r = None
            try:
                db_r = self.conectar(incluir_bd=True)
                cur_r = db_r.cursor()
                cur_r.execute(
                    "UPDATE mensajes_docente SET estado='Respondido', respuesta=%s, fecha_respuesta=%s, visto_docente=0 WHERE id=%s",
                    (texto[:500], date.today().isoformat(), ident),
                )
                db_r.commit()
                messagebox.showinfo("Enviada", "La respuesta se envió al docente.")
                self.mostrar("Mensajes de Docentes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_r, cur_r)

        def ver_mensaje():
            fila = _seleccionada()
            if not fila:
                return
            ident, fecha, docente, asunto, mensaje, estado, respuesta = fila
            if estado == "Enviado":
                _marcar_leido(ident)
            win = tk.Toplevel(self.root)
            win.title("Mensaje de docente")
            win.configure(bg=self.WHITE)
            win.geometry("540x420")
            win.transient(self.root)
            fg = texto_legible_sobre(self.WHITE)

            def cerrar():
                win.destroy()
                self.mostrar("Mensajes de Docentes")

            def ir_a_responder():
                win.destroy()
                responder(fila)

            win.protocol("WM_DELETE_WINDOW", cerrar)
            tk.Label(win, text=asunto, bg=self.WHITE, fg=fg, font=("Segoe UI", 12, "bold"), wraplength=500, justify="left").pack(anchor="w", padx=16, pady=(16, 2))
            tk.Label(win, text=f"De: {docente}   ·   Fecha: {fecha}", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(0, 10))
            tk.Label(win, text=mensaje, bg=self.WHITE, fg=fg, font=("Segoe UI", 10), wraplength=500, justify="left").pack(anchor="w", padx=16)
            if respuesta:
                tk.Label(win, text="Tu respuesta:", bg=self.WHITE, fg=self.TEAL, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
                tk.Label(win, text=respuesta, bg=self.WHITE, fg=fg, font=("Segoe UI", 10), wraplength=500, justify="left").pack(anchor="w", padx=16)
            pie = tk.Frame(win, bg=self.WHITE)
            pie.pack(side="bottom", fill="x", padx=16, pady=14)
            self.boton(pie, "Cerrar", cerrar, self.BG, texto_legible_sobre(self.BG), True).pack(side="right")
            self.boton(pie, "Responder", ir_a_responder, self.GOLD, "#FFFFFF", True).pack(side="right", padx=(0, 6))

        def eliminar_mensaje():
            fila = _seleccionada()
            if not fila:
                return
            if not messagebox.askyesno("Eliminar", "¿Deseas eliminar este mensaje?"):
                return
            db_e = None
            cur_e = None
            try:
                db_e = self.conectar(incluir_bd=True)
                cur_e = db_e.cursor()
                cur_e.execute("DELETE FROM mensajes_docente WHERE id=%s", (fila[0],))
                db_e.commit()
                self.mostrar("Mensajes de Docentes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_e, cur_e)

        barra = tk.Frame(sec.body, bg=self.WHITE)
        barra.pack(fill="x", pady=(8, 0))
        self.boton(barra, "Ver mensaje completo", ver_mensaje, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        self.boton(barra, "Responder", responder, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(barra, "Eliminar mensaje", eliminar_mensaje, self.RED, "#FFFFFF").pack(side="left")

    def agregar_comunicado(self):
        datos = self.formulario_modal(
            "Nuevo Comunicado",
            [
                ("Título del aviso", "", None),
                ("Mensaje detallado", "", None),
            ],
        )
        if not datos:
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "INSERT INTO comunicados (fecha, titulo, mensaje) VALUES (%s, %s, %s)",
                (date.today().isoformat(), datos["Título del aviso"], datos["Mensaje detallado"]),
            )
            db.commit()
            messagebox.showinfo("Enviado", "El comunicado se ha registrado.")
            self.mostrar("Comunicados Oficiales")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def pagina_bitacora(self):
        sec = self.seccion(self.contenido, "Bitácora Directiva")
        sec.pack(fill="x", padx=18, pady=(14, 6))

        def agregar_entrada():
            datos = self.formulario_modal("Nueva Nota de Bitácora", [("Descripción del evento", "", None)])
            if not datos:
                return
            db_a = None
            cur_a = None
            try:
                db_a = self.conectar(incluir_bd=True)
                cur_a = db_a.cursor()
                cur_a.execute(
                    "INSERT INTO bitacora (fecha, entrada) VALUES (%s, %s)",
                    (date.today().isoformat(), datos["Descripción del evento"]),
                )
                db_a.commit()
                messagebox.showinfo("Guardado", "Entrada agregada.")
                self.mostrar("Bitácora Directiva")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_a, cur_a)

        self.boton(sec.body, "＋ Nueva entrada en bitácora", agregar_entrada, self.GOLD, "#FFFFFF").pack(anchor="w")

        sec_list = self.seccion(self.contenido, "Registro Histórico de Bitácora")
        sec_list.pack(fill="both", padx=18, pady=6)
        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id, fecha, entrada FROM bitacora ORDER BY id DESC")
            rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)
        tabla_bit = self.crear_tabla(sec_list.body, ("ID", "Fecha", "Entrada"), rows, {"Entrada": 280}, 6)

        def eliminar_entrada():
            if not tabla_bit.selection():
                messagebox.showwarning("Selecciona", "Selecciona una entrada de la bitácora.")
                return
            ident = tabla_bit.item(tabla_bit.selection()[0], "values")[0]
            if not messagebox.askyesno("Eliminar", "¿Deseas eliminar esta entrada?"):
                return
            db_e = None
            cur_e = None
            try:
                db_e = self.conectar(incluir_bd=True)
                cur_e = db_e.cursor()
                cur_e.execute("DELETE FROM bitacora WHERE id=%s", (ident,))
                db_e.commit()
                self.mostrar("Bitácora Directiva")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_e, cur_e)

        self.boton(sec_list.body, "Eliminar entrada", eliminar_entrada, self.RED, "#FFFFFF").pack(anchor="w", pady=(8, 0))

    def resumen_alertas(self, parent, limite=None):
        alumnos = inc = alertas_nuevas = 0
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM alumnos WHERE faltas >= %s OR retardos >= %s",
                (UMBRAL_FALTAS, UMBRAL_FALTAS),
            )
            alumnos = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM incidencias WHERE estado='Pendiente'")
            inc = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM alertas_asistencia WHERE visto_direccion=0")
            alertas_nuevas = cur.fetchone()[0]
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)
        items = []
        if alertas_nuevas:
            items.append((f"{alertas_nuevas} alertas nuevas de docentes", "Revisar por grupo en la gestión escolar.", self.RED_SOFT, "Gestión Docentes, Alumnos y Grupos"))
        if alumnos:
            items.append((f"{alumnos} alumnos con umbral de faltas/retardos", "Analiza cada grupo para decidir seguimiento.", self.RED_SOFT, "Gestión Docentes, Alumnos y Grupos"))
        if inc:
            items.append((f"{inc} incidencias recibidas", "Seguimiento de casos.", self.BLUE_SOFT, "Conducta / Incidencias"))
        if not items:
            items.append(("Sin alertas pendientes", "Todo en orden.", self.GREEN_SOFT, "Gestión Docentes, Alumnos y Grupos"))

        for title, detail, color, dest in items[:limite] if limite else items:
            fg_alt = texto_legible_sobre(color)
            f = tk.Frame(parent, bg=color, padx=10, pady=8, highlightbackground=self.BORDER, highlightthickness=1)
            f.pack(fill="x", pady=3)
            tk.Label(f, text=title, bg=color, fg=fg_alt, font=("Segoe UI", 8, "bold"), wraplength=260, justify="left").pack(anchor="w")
            tk.Label(f, text=detail, bg=color, fg=fg_alt, font=("Segoe UI", 8), wraplength=260, justify="left").pack(anchor="w", pady=(1, 4))
            self.boton(f, "Abrir", lambda p=dest: self.mostrar(p), self.NAVY, self.TEXT_NAV, True).pack(anchor="e")

    def pagina_conducta(self):
        # Solo recepción, consulta y atención de incidencias (sin formulario de registro para dirección)
        sec_inc = self.seccion(self.contenido, "Bandeja de incidencias recibidas")
        sec_inc.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        incbox = sec_inc.body

        tk.Label(
            incbox,
            text="Recepción de incidencias de conducta reportadas por los docentes.",
            bg=self.BLUE_SOFT,
            fg=texto_legible_sobre(self.BLUE_SOFT),
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=6,
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        incs = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                """
                SELECT i.id, i.fecha, a.nombre, a.grupo, i.tipo, i.descripcion, i.estado
                FROM incidencias i JOIN alumnos a ON a.id = i.alumno_id
                ORDER BY i.id DESC
                """
            )
            incs = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        itable = self.crear_tabla(
            incbox,
            ("ID", "Fecha", "Alumno", "Grupo", "Tipo", "Descripción", "Estado"),
            incs,
            {"Alumno": 145, "Tipo": 110, "Descripción": 210},
            10,
        )

        barra_inc = tk.Frame(incbox, bg=self.WHITE)
        barra_inc.pack(fill="x", pady=(8, 0))

        def cerrar():
            if not itable.selection():
                messagebox.showwarning("Selecciona", "Selecciona una incidencia.")
                return
            ident = itable.item(itable.selection()[0], "values")[0]
            db_c = None
            cur_c = None
            try:
                db_c = self.conectar(incluir_bd=True)
                cur_c = db_c.cursor()
                cur_c.execute("UPDATE incidencias SET estado='Atendida' WHERE id=%s", (ident,))
                db_c.commit()
                self.mostrar("Conducta / Incidencias")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_c, cur_c)

        def eliminar_inc():
            if not itable.selection():
                messagebox.showwarning("Selecciona", "Selecciona una incidencia.")
                return
            ident = itable.item(itable.selection()[0], "values")[0]
            if not messagebox.askyesno("Eliminar", "¿Deseas eliminar esta incidencia?"):
                return
            db_d = None
            cur_d = None
            try:
                db_d = self.conectar(incluir_bd=True)
                cur_d = db_d.cursor()
                cur_d.execute("DELETE FROM incidencias WHERE id=%s", (ident,))
                db_d.commit()
                self.mostrar("Conducta / Incidencias")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_d, cur_d)

        self.boton(barra_inc, "Marcar atendida", cerrar, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(barra_inc, "Eliminar", eliminar_inc, self.RED, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(barra_inc, "Actualizar", lambda: self.mostrar("Conducta / Incidencias"), self.BG, texto_legible_sobre(self.BG)).pack(side="right")
        agregar_botones_pdf(
            self, barra_inc, itable, "incidencias", "Reporte de incidencias de conducta", "incidencias",
            subtitulo="Incidencias reportadas por los docentes",
            cabecera=[("Emite", "Dirección escolar"), ("Total de incidencias", len(incs))],
            pesos=[10, 20, 8, 14, 38, 10],
        )

   # Reemplaza el método `pagina_cartas_compromiso` dentro de `PanelDireccion` con esta versión:

    def pagina_cartas_compromiso(self):
        sec_cc = self.seccion(self.contenido, "Alumnos candidatos a Carta Compromiso")
        sec_cc.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        box = sec_cc.body

        rows = []
        seg_rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, nombre, grupo, retardos, faltas, tutor, telefono FROM alumnos WHERE faltas >= %s OR retardos >= %s ORDER BY faltas DESC, retardos DESC",
                (UMBRAL_FALTAS, UMBRAL_FALTAS),
            )
            rows = cur.fetchall()
            cur.execute(
                """
                SELECT s.id, s.fecha, a.nombre, a.grupo, s.nota
                FROM seguimientos s JOIN alumnos a ON a.id = s.alumno_id
                ORDER BY s.id DESC LIMIT 30
                """
            )
            seg_rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        filas = [
            (
                i,
                n,
                g,
                t or "—",
                tel or "—",
                r,
                f,
                "Inasistencias frecuentes" if f >= UMBRAL_FALTAS else "Retardos reiterados",
            )
            for i, n, g, r, f, t, tel in rows
        ]
        table = self.crear_tabla(
            box,
            ("ID", "Alumno", "Grupo", "Tutor/a", "Teléfono", "Retardos", "Faltas", "Situación"),
            filas,
            {"Alumno": 155, "Tutor/a": 135, "Teléfono": 105, "Situación": 150},
            6,
        )

        actions = tk.Frame(box, bg=self.WHITE)
        actions.pack(fill="x", pady=(8, 0))

        def _extraer_grado_y_grupo(texto_grupo):
            limpio = " ".join(str(texto_grupo or "").strip().split())
            if not limpio:
                return "", ""
            partes = limpio.split()
            grado = partes[0].replace("°", "").replace("º", "").strip()
            grupo_letra = partes[-1] if len(partes) > 1 else limpio
            return grado, grupo_letra

        def _escribir_pdf_carta(ruta_pdf, datos_carta):
            """Genera un PDF con el diseño exacto del formato de ejemplo (hoja blanca limpia, título centrado en negrita, subtítulo centrado en cursiva, datos sobre líneas subrayadas, casillas [ ]/[X] y dos firmas al pie)."""
            import textwrap

            titulo = datos_carta["titulo"]
            subtitulo = datos_carta["subtitulo"]
            lugar_fecha_val = datos_carta["lugar_fecha_val"]
            tutor_val = datos_carta["tutor_val"]
            alumno_val = datos_carta["alumno_val"]
            grado_val = datos_carta["grado_val"]
            grupo_val = datos_carta["grupo_val"]
            casillas = datos_carta["casillas"]
            comp_familia = datos_carta["comp_familia"]
            comp_escuela = datos_carta["comp_escuela"]
            cierre = datos_carta["cierre"]

            def _esc_pdf(s):
                s_clean = str(s).replace("—", "-").replace("·", "-")
                s_latin = s_clean.encode("latin-1", "replace").decode("latin-1")
                return s_latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

            def _w_txt(txt, font_size, bold=False):
                factor = 0.54 if bold else 0.50
                return len(str(txt)) * font_size * factor

            ops = []
            ops.append("0 0 0 rg")
            ops.append("0 0 0 RG")

            # 1. Título centrado en negrita
            f_tit = 13.5
            w_tit = _w_txt(titulo, f_tit, bold=True)
            x_tit = max(56, (612 - w_tit) / 2.0)
            ops.append(f"BT /F2 {f_tit} Tf {x_tit:.1f} 730 Td ({_esc_pdf(titulo)}) Tj ET")

            # 2. Subtítulo centrado en cursiva
            f_sub = 9.5
            w_sub = _w_txt(subtitulo, f_sub, bold=False)
            x_sub = max(56, (612 - w_sub) / 2.0)
            ops.append(f"BT /F3 {f_sub} Tf {x_sub:.1f} 713 Td ({_esc_pdf(subtitulo)}) Tj ET")

            # 3. Lugar y fecha con línea subrayada
            y = 691
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('Lugar y fecha:')}) Tj ET")
            ops.append("0.7 w")
            ops.append(f"126 {y - 2} m 305 {y - 2} l S")
            if lugar_fecha_val:
                ops.append(f"BT /F1 10 Tf 130 {y} Td ({_esc_pdf(lugar_fecha_val)}) Tj ET")

            # 4. Párrafo de identificación con líneas subrayadas
            y = 672
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('Quien suscribe, C.')}) Tj ET")
            ops.append(f"142 {y - 2} m 398 {y - 2} l S")
            if tutor_val:
                ops.append(f"BT /F1 10 Tf 146 {y} Td ({_esc_pdf(tutor_val)}) Tj ET")
            ops.append(f"BT /F1 10 Tf 402 {y} Td ({_esc_pdf(', en mi carácter de madre /')}) Tj ET")

            y -= 18
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('padre / tutor/a del alumno/a')}) Tj ET")
            ops.append(f"186 {y - 2} m 468 {y - 2} l S")
            if alumno_val:
                ops.append(f"BT /F1 10 Tf 190 {y} Td ({_esc_pdf(alumno_val)}) Tj ET")
            ops.append(f"BT /F1 10 Tf 472 {y} Td ({_esc_pdf(', cursante del')}) Tj ET")
            ops.append(f"536 {y - 2} m 564 {y - 2} l S")
            if grado_val:
                ops.append(f"BT /F1 10 Tf 542 {y} Td ({_esc_pdf(grado_val)}) Tj ET")

            y -= 18
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('grado, grupo')}) Tj ET")
            ops.append(f"118 {y - 2} m 152 {y - 2} l S")
            if grupo_val:
                ops.append(f"BT /F1 10 Tf 128 {y} Td ({_esc_pdf(grupo_val)}) Tj ET")
            ops.append(
                f"BT /F1 10 Tf 155 {y} Td ({_esc_pdf(', reconozco haber sido informado(a) sobre la situación detectada en el seguimiento')}) Tj ET"
            )

            y -= 18
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('escolar relacionada con:')}) Tj ET")

            # 5. Casillas [ ] / [X]
            y -= 20
            for marcado, etiqueta_c in casillas:
                marca_str = "[X]" if marcado else "[  ]"
                ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf(marca_str)}) Tj ET")
                ops.append(f"BT /F1 10 Tf 78 {y} Td ({_esc_pdf(etiqueta_c)}) Tj ET")
                y -= 18

            # 6. Compromisos de la familia / tutor(a)
            y -= 14
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('Compromisos de la familia / tutor(a):')}) Tj ET")
            y -= 18
            for item in comp_familia:
                partes_item = item.split(".", 1)
                if len(partes_item) == 2 and partes_item[0].strip().isdigit():
                    num_txt = partes_item[0].strip() + "."
                    cuerpo_txt = partes_item[1].strip()
                    lineas_wrap = textwrap.wrap(cuerpo_txt, width=88)
                    for idx_l, ln in enumerate(lineas_wrap):
                        if idx_l == 0:
                            ops.append(f"BT /F1 10 Tf 68 {y} Td ({_esc_pdf(num_txt)}) Tj ET")
                        ops.append(f"BT /F1 10 Tf 84 {y} Td ({_esc_pdf(ln)}) Tj ET")
                        y -= 15
                else:
                    for ln in textwrap.wrap(item, width=90):
                        ops.append(f"BT /F1 10 Tf 68 {y} Td ({_esc_pdf(ln)}) Tj ET")
                        y -= 15
                y -= 3

            # 7. Compromisos de la escuela / seguimiento
            y -= 12
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf('Compromisos de la escuela / seguimiento:')}) Tj ET")
            y -= 18
            for item in comp_escuela:
                partes_item = item.split(".", 1)
                if len(partes_item) == 2 and partes_item[0].strip().isdigit():
                    num_txt = partes_item[0].strip() + "."
                    cuerpo_txt = partes_item[1].strip()
                    lineas_wrap = textwrap.wrap(cuerpo_txt, width=88)
                    for idx_l, ln in enumerate(lineas_wrap):
                        if idx_l == 0:
                            ops.append(f"BT /F1 10 Tf 68 {y} Td ({_esc_pdf(num_txt)}) Tj ET")
                        ops.append(f"BT /F1 10 Tf 84 {y} Td ({_esc_pdf(ln)}) Tj ET")
                        y -= 15
                else:
                    for ln in textwrap.wrap(item, width=90):
                        ops.append(f"BT /F1 10 Tf 68 {y} Td ({_esc_pdf(ln)}) Tj ET")
                        y -= 15
                y -= 3

            # 8. Cierre
            y -= 12
            ops.append(f"BT /F1 10 Tf 56 {y} Td ({_esc_pdf(cierre)}) Tj ET")

            # 9. Firmas en dos columnas inferiores
            y_firma = min(y - 68, 128)
            y_firma = max(y_firma, 88)
            ops.append("0.9 w")
            ops.append(f"56 {y_firma} m 266 {y_firma} l S")
            ops.append(f"334 {y_firma} m 556 {y_firma} l S")

            ops.append(f"BT /F1 9.5 Tf 56 {y_firma - 14} Td ({_esc_pdf('Nombre y firma de madre, padre o tutor/a')}) Tj ET")
            ops.append(f"BT /F1 9.5 Tf 334 {y_firma - 14} Td ({_esc_pdf('Nombre y firma del docente / autoridad escolar')}) Tj ET")

            stream_bytes = "\n".join(ops).encode("latin-1", "replace")

            objetos = [
                b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
                b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
                b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> >> endobj\n",
                f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii") + stream_bytes + b"\nendstream\nendobj\n",
                b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >> endobj\n",
                b"6 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >> endobj\n",
                b"7 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique /Encoding /WinAnsiEncoding >> endobj\n",
            ]

            pdf_out = bytearray(b"%PDF-1.4\n")
            offsets = [0]
            for obj in objetos:
                offsets.append(len(pdf_out))
                pdf_out.extend(obj)

            xref_pos = len(pdf_out)
            pdf_out.extend(f"xref\n0 {len(objetos) + 1}\n".encode("ascii"))
            pdf_out.extend(b"0000000000 65535 f \n")
            for off in offsets[1:]:
                pdf_out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
            pdf_out.extend(
                f"trailer << /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
            )
            Path(ruta_pdf).write_bytes(pdf_out)

        def abrir_formato_carta():
            a = self.alumno_seleccionado(table)
            if not a:
                messagebox.showwarning("Selecciona", "Selecciona un alumno de la tabla para rellenar su carta compromiso.")
                return

            al_id, al_nombre, al_grupo, al_tutor, al_tel, al_ret, al_fal, al_sit = a
            hoy_str = date.today().strftime("%d/%m/%Y")
            hoy_iso = date.today().isoformat()
            tutor_limpio = al_tutor.strip() if al_tutor and al_tutor.strip() not in ("", "—") else ""
            tel_limpio = al_tel.strip() if al_tel and al_tel.strip() not in ("", "—") else ""
            grado_txt, grupo_letra = _extraer_grado_y_grupo(al_grupo)

            if not tutor_limpio or not tel_limpio:
                db_t = None
                cur_t = None
                try:
                    db_t = self.conectar(incluir_bd=True)
                    cur_t = db_t.cursor()
                    cur_t.execute("SELECT tutor, telefono FROM alumnos WHERE id=%s", (int(al_id),))
                    row_t = cur_t.fetchone()
                    if row_t:
                        if not tutor_limpio and row_t[0]:
                            tutor_limpio = str(row_t[0]).strip()
                        if not tel_limpio and row_t[1]:
                            tel_limpio = str(row_t[1]).strip()
                except MySQLError:
                    pass
                finally:
                    cerrar_conexion(db_t, cur_t)

            win = tk.Toplevel(self.root)
            win.title(f"Carta Compromiso de Acompañamiento Escolar · {al_nombre}")
            win.configure(bg=self.BG)
            win.transient(self.root)
            win.grab_set()
            win.geometry("760x680")
            win.minsize(640, 520)

            # Barra inferior empacada primero con side="bottom" para que los botones SIEMPRE sean visibles
            pie = tk.Frame(win, bg=self.WHITE, padx=18, pady=10, highlightbackground=self.BORDER, highlightthickness=1)
            pie.pack(fill="x", side="bottom")

            head = tk.Frame(win, bg=self.NAVY, padx=18, pady=10)
            head.pack(fill="x", side="top")
            tk.Label(
                head,
                text="CARTA COMPROMISO DE ACOMPAÑAMIENTO ESCOLAR",
                bg=self.NAVY,
                fg=self.TEXT_NAV,
                font=("Segoe UI", 12, "bold"),
            ).pack(anchor="w")
            tk.Label(
                head,
                text="Escuela Primaria Nezahualcóyotl — Seguimiento de Asistencia y Bienestar Escolar",
                bg=self.NAVY,
                fg=self.TEAL,
                font=("Segoe UI", 9, "italic"),
            ).pack(anchor="w", pady=(2, 0))
            tk.Frame(win, bg=self.GOLD, height=2).pack(fill="x", side="top")

            body = tk.Frame(win, bg=self.BG, padx=18, pady=8)
            body.pack(fill="both", expand=True)

            fg_bg = texto_legible_sobre(self.BG)
            fg_main = texto_legible_sobre(self.WHITE)

            datos_bar = tk.Frame(body, bg=self.WHITE, padx=12, pady=8, highlightbackground=self.BORDER, highlightthickness=1)
            datos_bar.pack(fill="x", pady=(0, 6))
            datos_bar.grid_columnconfigure(1, weight=1)
            datos_bar.grid_columnconfigure(3, weight=1)

            tk.Label(datos_bar, text="Lugar y fecha:", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 6), pady=(0, 6))
            var_lugar_fecha = tk.StringVar(value=f"Estado de México, a {hoy_str}")
            ent_lf = tk.Entry(
                datos_bar,
                textvariable=var_lugar_fecha,
                font=("Segoe UI", 9),
                bg=self.WHITE,
                fg=fg_main,
                insertbackground=fg_main,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                bd=0,
            )
            ent_lf.grid(row=0, column=1, columnspan=3, sticky="ew", ipady=3, pady=(0, 6))

            tk.Label(datos_bar, text="Tutor/a:", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", padx=(0, 6))
            var_tutor = tk.StringVar(value=tutor_limpio)
            ent_tutor = tk.Entry(
                datos_bar,
                textvariable=var_tutor,
                font=("Segoe UI", 9),
                bg=self.WHITE,
                fg=fg_main,
                insertbackground=fg_main,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                bd=0,
            )
            ent_tutor.grid(row=1, column=1, sticky="ew", ipady=3, padx=(0, 12))

            tk.Label(datos_bar, text="Teléfono:", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 9, "bold")).grid(row=1, column=2, sticky="w", padx=(0, 6))
            var_tel = tk.StringVar(value=tel_limpio)
            ent_tel = tk.Entry(
                datos_bar,
                textvariable=var_tel,
                font=("Segoe UI", 9),
                bg=self.WHITE,
                fg=fg_main,
                insertbackground=fg_main,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                bd=0,
            )
            ent_tel.grid(row=1, column=3, sticky="ew", ipady=3)

            chk_frame = tk.Frame(body, bg=self.WHITE, padx=12, pady=6, highlightbackground=self.BORDER, highlightthickness=1)
            chk_frame.pack(fill="x", pady=(0, 6))
            tk.Label(chk_frame, text="Motivos detectados:", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 2))

            var_inasist = tk.BooleanVar(value=int(al_fal) >= UMBRAL_FALTAS)
            var_retard = tk.BooleanVar(value=int(al_ret) >= UMBRAL_FALTAS)
            var_cond = tk.BooleanVar(value=False)
            var_salud = tk.BooleanVar(value=False)

            fila_chks = tk.Frame(chk_frame, bg=self.WHITE)
            fila_chks.pack(fill="x")
            for texto_c, var_c in [
                ("Inasistencias frecuentes", var_inasist),
                ("Retardos reiterados", var_retard),
                ("Incidencia de convivencia / conducta", var_cond),
                ("Situación de salud o seguimiento especial", var_salud),
            ]:
                tk.Checkbutton(
                    fila_chks,
                    text=texto_c,
                    variable=var_c,
                    bg=self.WHITE,
                    fg=fg_main,
                    selectcolor=self.WHITE,
                    activebackground=self.WHITE,
                    activeforeground=fg_main,
                    font=("Segoe UI", 8, "bold"),
                ).pack(side="left", padx=(0, 10))

            comp_familia_def = (
                "1. Favorecer la puntualidad y asistencia regular del alumno/a, notificando oportunamente "
                "a la escuela (mediante los canales establecidos) cuando existan motivos de salud, "
                "traslado u otra eventualidad.\n"
                "2. Dar seguimiento en casa a las indicaciones, tareas o apoyos acordados con el docente "
                "para que el alumno/a no pierda continuidad en sus clases.\n"
                "3. Mantener comunicación respetuosa y constante con el docente y, en su caso, con la "
                "dirección escolar."
            )
            comp_escuela_def = (
                "1. Registrar y dar seguimiento oportuno a la asistencia y evolución del alumno/a.\n"
                "2. Orientar a la familia sobre las medidas de apoyo académico o de atención escolar que "
                "correspondan dentro de las posibilidades institucionales."
            )

            tk.Label(body, text="Compromisos de la familia / tutor(a):", bg=self.BG, fg=fg_bg, font=("Segoe UI", 9, "bold")).pack(anchor="w")
            txt_fam = tk.Text(
                body,
                height=5,
                font=("Segoe UI", 9),
                bg=self.WHITE,
                fg=fg_main,
                insertbackground=fg_main,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                padx=10,
                pady=6,
                wrap="word",
            )
            txt_fam.pack(fill="x", pady=(2, 6))
            txt_fam.insert("1.0", comp_familia_def)

            tk.Label(body, text="Compromisos de la escuela / seguimiento:", bg=self.BG, fg=fg_bg, font=("Segoe UI", 9, "bold")).pack(anchor="w")
            txt_esc = tk.Text(
                body,
                height=3,
                font=("Segoe UI", 9),
                bg=self.WHITE,
                fg=fg_main,
                insertbackground=fg_main,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                padx=10,
                pady=6,
                wrap="word",
            )
            txt_esc.pack(fill="both", expand=True, pady=(2, 0))
            txt_esc.insert("1.0", comp_escuela_def)

            def _construir_payload_carta():
                tutor_val = var_tutor.get().strip()
                tel_val = var_tel.get().strip()
                lugar_fecha_v = var_lugar_fecha.get().strip()
                return {
                    "titulo": "CARTA COMPROMISO DE ACOMPAÑAMIENTO ESCOLAR",
                    "subtitulo": "Escuela Primaria Nezahualcóyotl — Seguimiento de Asistencia y Bienestar Escolar",
                    "lugar_fecha_val": lugar_fecha_v,
                    "tutor_val": tutor_val,
                    "alumno_val": str(al_nombre).strip(),
                    "grado_val": f"{grado_txt}°" if grado_txt else "",
                    "grupo_val": grupo_letra,
                    "tel_val": tel_val,
                    "casillas": [
                        (var_inasist.get(), "Inasistencias frecuentes"),
                        (var_retard.get(), "Retardos reiterados"),
                        (var_cond.get(), "Incidencia de convivencia / conducta"),
                        (var_salud.get(), "Situación de salud o seguimiento especial"),
                    ],
                    "comp_familia": [ln.strip() for ln in txt_fam.get("1.0", "end").splitlines() if ln.strip()],
                    "comp_escuela": [ln.strip() for ln in txt_esc.get("1.0", "end").splitlines() if ln.strip()],
                    "cierre": "Leído el presente documento y de común acuerdo, firmamos de conformidad:",
                }

            def guardar_carta_bd():
                payload = _construir_payload_carta()
                if not payload["comp_familia"]:
                    messagebox.showwarning("Vacío", "Los compromisos no pueden estar vacíos.", parent=win)
                    return
                tutor_guardar = payload["tutor_val"]
                tel_guardar = payload["tel_val"]
                nota_resumen = (
                    f"[CARTA COMPROMISO · C. {tutor_guardar or '—'} · Tel: {tel_guardar or 'No registrado'}] "
                    f"{al_sit} ({al_ret}R/{al_fal}F)"
                )
                db_r = None
                cur_r = None
                try:
                    db_r = self.conectar(incluir_bd=True)
                    cur_r = db_r.cursor()
                    if tutor_guardar or tel_guardar:
                        cur_r.execute(
                            "UPDATE alumnos SET tutor=%s, telefono=%s WHERE id=%s",
                            (tutor_guardar, tel_guardar, int(al_id)),
                        )
                    cur_r.execute(
                        "INSERT INTO seguimientos (alumno_id, fecha, nota) VALUES (%s, %s, %s)",
                        (int(al_id), hoy_iso, nota_resumen),
                    )
                    cur_r.execute(
                        "INSERT INTO bitacora (fecha, entrada) VALUES (%s, %s)",
                        (hoy_iso, f"Carta compromiso generada para {al_nombre} ({al_grupo}) · C. {tutor_guardar or '—'}."),
                    )
                    db_r.commit()
                    messagebox.showinfo("Guardado", "Carta compromiso registrada en seguimiento y bitácora.", parent=win)
                    win.destroy()
                    self.mostrar("Cartas Compromiso")
                except MySQLError as e:
                    messagebox.showerror("Error MySQL", str(e), parent=win)
                finally:
                    cerrar_conexion(db_r, cur_r)

            def exportar_carta_pdf():
                payload = _construir_payload_carta()
                if not payload["comp_familia"]:
                    messagebox.showwarning("Vacío", "Los compromisos no pueden estar vacíos.", parent=win)
                    return
                nombre_limpio = str(al_nombre).replace(" ", "_")
                ruta = filedialog.asksaveasfilename(
                    parent=win,
                    title="Guardar carta compromiso en PDF",
                    defaultextension=".pdf",
                    initialdir=BASE_DIR,
                    initialfile=f"Carta_Compromiso_{nombre_limpio}_{hoy_iso}.pdf",
                    filetypes=[("Documento PDF", "*.pdf")],
                )
                if not ruta:
                    return
                if not ruta.lower().endswith(".pdf"):
                    ruta += ".pdf"
                try:
                    _escribir_pdf_carta(ruta, payload)
                    messagebox.showinfo("Exportada en PDF", f"Carta compromiso guardada en:\n{ruta}", parent=win)
                except OSError as e:
                    messagebox.showerror("Error al guardar PDF", str(e), parent=win)

            self.boton(pie, "Cerrar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="right", padx=(6, 0))
            self.boton(pie, "Guardar en sistema", guardar_carta_bd, self.GOLD, "#FFFFFF", True).pack(side="right", padx=(6, 0))
            self.boton(pie, "Exportar (.PDF)", exportar_carta_pdf, self.PURPLE, texto_legible_sobre(self.PURPLE), True).pack(side="right")

        self.boton(actions, "📄 Generar carta compromiso", abrir_formato_carta, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, actions, table, "alertas", "Alumnos candidatos a carta compromiso", "candidatos_carta_compromiso",
            subtitulo="Alumnos que alcanzaron el umbral de faltas o retardos",
            cabecera=[("Emite", "Dirección escolar")], pesos=[22, 8, 20, 13, 9, 8, 20],
        )

        sec_seg = self.seccion(self.contenido, "Seguimientos y cartas compromiso registrados")
        sec_seg.pack(fill="both", expand=True, padx=18, pady=6)
        self.crear_tabla(sec_seg.body, ("ID", "Fecha", "Alumno", "Grupo", "Acuerdo / Nota"), seg_rows, {"Alumno": 150, "Acuerdo / Nota": 260}, 5)

    def pagina_alertas(self):
        sec_sum = self.seccion(self.contenido, "Resumen de alertas")
        sec_sum.pack(fill="x", padx=18, pady=(14, 6))
        self.resumen_alertas(sec_sum.body)

        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, nombre, grupo, retardos, faltas FROM alumnos WHERE faltas >= %s OR retardos >= %s ORDER BY faltas DESC, retardos DESC",
                (UMBRAL_FALTAS, UMBRAL_FALTAS),
            )
            rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        # Alertas enviadas por los docentes al registrar asistencia (acumulado de faltas/retardos)
        alertas_doc = []
        db_a = None
        cur_a = None
        try:
            db_a = self.conectar(incluir_bd=True)
            cur_a = db_a.cursor()
            cur_a.execute(
                "SELECT id, fecha_hora, docente, alumno, grupo, tipo, retardos, faltas, visto_direccion "
                "FROM alertas_asistencia ORDER BY id DESC LIMIT 30"
            )
            alertas_doc = cur_a.fetchall()
            cur_a.execute("UPDATE alertas_asistencia SET visto_direccion=1 WHERE visto_direccion=0")
            db_a.commit()
        except MySQLError:
            alertas_doc = []
        finally:
            cerrar_conexion(db_a, cur_a)

        nuevas_n = sum(1 for r in alertas_doc if not int(r[8] or 0))
        sec_ad = self.seccion(self.contenido, f"Alertas enviadas por docentes ({nuevas_n} nuevas)")
        sec_ad.pack(fill="x", padx=18, pady=(6, 6))
        if alertas_doc:
            filas_ad = [
                (r[1], r[2], ("● " if not int(r[8] or 0) else "") + str(r[3]), r[4], r[5], r[6], r[7])
                for r in alertas_doc
            ]
            tabla_ad = self.crear_tabla(
                sec_ad.body,
                ("Fecha", "Docente", "Alumno", "Grupo", "Tipo", "Retardos", "Faltas"),
                filas_ad,
                {"Fecha": 120, "Docente": 140, "Alumno": 160},
                5,
            )
            tabla_ad.tag_configure("nuevo", font=("Segoe UI", 9, "bold"), foreground=self.RED)
            for item, r in zip(tabla_ad.get_children(), alertas_doc):
                if not int(r[8] or 0):
                    tabla_ad.item(item, tags=("nuevo",))
        else:
            tk.Label(sec_ad.body, text="Ningún docente ha enviado alertas todavía.", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9)).pack(anchor="w")

        sec_al = self.seccion(self.contenido, "Alertas de Asistencia")
        sec_al.pack(fill="both", expand=True, padx=18, pady=(6, 14))
        tk.Label(
            sec_al.body,
            text="Alumnos con alertas de asistencia (3 retardos = 1 falta)",
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        filas_al = [(i, n, g, r, f, "Faltas" if f >= UMBRAL_FALTAS else "Retardos") for i, n, g, r, f in rows]
        table = self.crear_tabla(sec_al.body, ("ID", "Alumno", "Grupo", "Retardos", "Faltas", "Motivo"), filas_al, {"Alumno": 150, "Motivo": 110}, 7)
        fg_tag = texto_legible_sobre(self.RED_SOFT)
        table.tag_configure("falta", background=self.RED_SOFT, foreground=fg_tag)
        table.tag_configure("retardo", background=self.YELLOW_SOFT, foreground=texto_legible_sobre(self.YELLOW_SOFT))
        for item in table.get_children():
            v = table.item(item, "values")
            table.item(item, tags=("falta" if int(v[4]) >= UMBRAL_FALTAS else "retardo",))
        aplicar_borde_alerta_tabla(table, self.modo_oscuro, self.RED, col_estado=5)

    def pagina_justificantes_direccion(self):
        just_rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT j.id, COALESCE(a.nombre, j.alumno), j.grupo, j.fecha, j.motivo, j.evidencia_ruta, j.estado "
                "FROM justificantes j LEFT JOIN alumnos a ON a.id = j.alumno_id ORDER BY j.id DESC"
            )
            just_rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        sec = self.seccion(
            self.contenido,
            f"Justificantes recibidos por Dirección ({len(just_rows)})",
        )
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 14))

        tk.Label(
            sec.body,
            text="Consulta los justificantes enviados desde los grupos, revisa su evidencia y valida o elimina registros.",
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(0, 8))

        filas_just = []
        rutas_por_id = {}
        for jid, jal, jgrp, jfch, jmot, jev, jest in just_rows:
            rutas_por_id[str(jid)] = jev or ""
            ev_txt = os.path.basename(jev) if jev else "Sin imagen"
            filas_just.append((jid, jal, jgrp, jfch, jmot, ev_txt, jest))

        jtable = self.crear_tabla(
            sec.body,
            ("ID", "Alumno", "Grupo", "Fecha", "Motivo", "Evidencia", "Estado"),
            filas_just,
            {"Alumno": 150, "Motivo": 200, "Evidencia": 160},
            10,
        )

        barra_j = tk.Frame(sec.body, bg=self.WHITE)
        barra_j.pack(fill="x", pady=(10, 0))

        def ver_evidencia_sel():
            if not jtable.selection():
                messagebox.showwarning("Selecciona", "Selecciona un justificante.")
                return
            jid = str(jtable.item(jtable.selection()[0], "values")[0])
            abrir_visor_evidencia(self.root, ruta_evidencia_para_ver(jid, rutas_por_id.get(jid, "")))

        def validar_justificante():
            if not jtable.selection():
                messagebox.showwarning("Selecciona", "Selecciona un justificante.")
                return
            ident = jtable.item(jtable.selection()[0], "values")[0]
            db_v = None
            cur_v = None
            try:
                db_v = self.conectar(incluir_bd=True)
                cur_v = db_v.cursor()
                cur_v.execute(
                    "UPDATE justificantes SET estado='Validado', visto_docente=0 WHERE id=%s",
                    (ident,),
                )
                db_v.commit()
                self.mostrar("Justificantes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_v, cur_v)

        def rechazar_justificante():
            if not jtable.selection():
                messagebox.showwarning("Selecciona", "Selecciona un justificante.")
                return
            ident = jtable.item(jtable.selection()[0], "values")[0]
            db_x = None
            cur_x = None
            try:
                db_x = self.conectar(incluir_bd=True)
                cur_x = db_x.cursor()
                cur_x.execute(
                    "UPDATE justificantes SET estado='Rechazado', visto_docente=0 WHERE id=%s",
                    (ident,),
                )
                db_x.commit()
                self.mostrar("Justificantes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_x, cur_x)

        def eliminar_justificante():
            if not jtable.selection():
                messagebox.showwarning("Selecciona", "Selecciona un justificante.")
                return
            ident = jtable.item(jtable.selection()[0], "values")[0]
            if not messagebox.askyesno("Eliminar", "¿Deseas eliminar este justificante?"):
                return
            db_e = None
            cur_e = None
            try:
                db_e = self.conectar(incluir_bd=True)
                cur_e = db_e.cursor()
                cur_e.execute("DELETE FROM justificantes WHERE id=%s", (ident,))
                db_e.commit()
                self.mostrar("Justificantes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_e, cur_e)

        self.boton(
            barra_j,
            "Ver evidencia",
            ver_evidencia_sel,
            self.PURPLE,
            texto_legible_sobre(self.PURPLE),
        ).pack(side="left", padx=(0, 6))
        self.boton(
            barra_j,
            "Validar justificante",
            validar_justificante,
            self.GOLD,
            "#FFFFFF",
        ).pack(side="left", padx=(0, 6))
        self.boton(
            barra_j,
            "Rechazar justificante",
            rechazar_justificante,
            self.YELLOW_SOFT,
            texto_legible_sobre(self.YELLOW_SOFT),
        ).pack(side="left", padx=(0, 6))
        self.boton(
            barra_j,
            "Eliminar justificante",
            eliminar_justificante,
            self.RED,
            "#FFFFFF",
        ).pack(side="left")

    def _cambiar_mes_calendario(self, delta):
        mes = self.cal_mes + delta
        anio = self.cal_anio
        if mes < 1:
            mes = 12
            anio -= 1
        elif mes > 12:
            mes = 1
            anio += 1
        self.cal_anio = anio
        self.cal_mes = mes
        self.mostrar("Calendario")

    def _ir_hoy_calendario(self):
        hoy = date.today()
        self.cal_anio = hoy.year
        self.cal_mes = hoy.month
        self.mostrar("Calendario")

    def pagina_calendario(self):
        sec = self.seccion(self.contenido, "Calendario Escolar")
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        box = sec.body

        hoy = date.today()
        nombre_mes = MESES_ES[self.cal_mes] if 1 <= self.cal_mes <= 12 else str(self.cal_mes)

        barra_mes = tk.Frame(box, bg=self.WHITE)
        barra_mes.pack(fill="x", pady=(0, 10))
        self.boton(barra_mes, "◀ Mes anterior", lambda: self._cambiar_mes_calendario(-1), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(barra_mes, "Mes siguiente ▶", lambda: self._cambiar_mes_calendario(1), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(barra_mes, "Hoy", self._ir_hoy_calendario, self.LAVENDER, texto_legible_sobre(self.LAVENDER)).pack(side="left", padx=(0, 12))
        tk.Label(barra_mes, text=f"{nombre_mes} {self.cal_anio}", bg=self.WHITE, fg=self.PURPLE if _color_claro_o_oscuro(self.WHITE) == "oscuro" else self.TEAL, font=("Segoe UI", 12, "bold")).pack(side="left")
        self.boton(barra_mes, "＋ Agregar evento", self.agregar_evento, self.GOLD, "#FFFFFF").pack(side="right")

        todos_eventos = []
        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT fecha, hora, titulo FROM eventos ORDER BY fecha, hora")
            todos_eventos = cur.fetchall()
            cur.execute("SELECT id, fecha, hora, titulo FROM eventos ORDER BY fecha, hora")
            rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        eventos_por_fecha = {}
        for f_ev, h_ev, t_ev in todos_eventos:
            hora_txt = str(h_ev or "08:00")
            eventos_por_fecha.setdefault(str(f_ev), []).append(f"{hora_txt} · {t_ev}")

        grid_cal = tk.Frame(box, bg=self.BORDER, padx=1, pady=1)
        grid_cal.pack(fill="both", expand=True)

        for col_idx, dia_nom in enumerate(DIAS_ES):
            grid_cal.grid_columnconfigure(col_idx, weight=1, uniform="cal_cols")
            tk.Label(grid_cal, text=dia_nom, bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 9, "bold"), pady=8).grid(
                row=0, column=col_idx, sticky="nsew", padx=1, pady=1
            )

        cal_obj = calendar.Calendar(firstweekday=0)
        semanas = cal_obj.monthdayscalendar(self.cal_anio, self.cal_mes)

        for row_idx, semana in enumerate(semanas, start=1):
            grid_cal.grid_rowconfigure(row_idx, weight=1, uniform="cal_rows")
            for col_idx, dia_num in enumerate(semana):
                if dia_num == 0:
                    celda = tk.Frame(grid_cal, bg=self.BG, height=95)
                    celda.grid(row=row_idx, column=col_idx, sticky="nsew", padx=1, pady=1)
                    celda.pack_propagate(False)
                    continue

                fecha_iso = f"{self.cal_anio:04d}-{self.cal_mes:02d}-{dia_num:02d}"
                evs_dia = eventos_por_fecha.get(fecha_iso, [])
                es_hoy = dia_num == hoy.day and self.cal_mes == hoy.month and self.cal_anio == hoy.year

                bg_celda = self.BLUE_SOFT if es_hoy else (self.GREEN_SOFT if evs_dia else self.WHITE)
                celda = tk.Frame(grid_cal, bg=bg_celda, height=95, cursor="hand2")
                celda.grid(row=row_idx, column=col_idx, sticky="nsew", padx=1, pady=1)
                celda.pack_propagate(False)

                top_celda = tk.Frame(celda, bg=bg_celda, padx=8, pady=6)
                top_celda.pack(fill="x")
                lbl_dia = tk.Label(
                    top_celda,
                    text=f"{dia_num} · Hoy" if es_hoy else str(dia_num),
                    bg=bg_celda,
                    fg=texto_legible_sobre(bg_celda),
                    font=("Segoe UI", 10, "bold"),
                )
                lbl_dia.pack(side="left")

                lbl_ev = None
                if evs_dia:
                    resumen_ev = evs_dia[0] if len(evs_dia) == 1 else f"{evs_dia[0]} (+{len(evs_dia) - 1})"
                    lbl_ev = tk.Label(
                        celda,
                        text=resumen_ev,
                        bg=bg_celda,
                        fg=texto_legible_sobre(bg_celda),
                        font=("Segoe UI", 8, "bold"),
                        anchor="w",
                        justify="left",
                        wraplength=160,
                        padx=8,
                    )
                    lbl_ev.pack(fill="x", anchor="w")

                def _clic_fecha(e, f_sel=fecha_iso):
                    self.agregar_evento(fecha_inicial=f_sel)

                for w_c in [celda, top_celda, lbl_dia] + ([lbl_ev] if lbl_ev else []):
                    w_c.bind("<Button-1>", _clic_fecha)

        sec_list = self.seccion(self.contenido, "Eventos Registrados")
        sec_list.pack(fill="both", expand=True, padx=18, pady=6)
        listing = sec_list.body
        table = self.crear_tabla(listing, ("ID", "Fecha", "Hora", "Evento"), rows, {"Hora": 80, "Evento": 240}, 6)
        actions = tk.Frame(listing, bg=self.WHITE)
        actions.pack(fill="x", pady=(8, 0))
        self.boton(actions, "Editar", lambda: self.editar_evento(table), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(actions, "Eliminar", lambda: self.eliminar_evento(table), self.RED, "#FFFFFF").pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, actions, table, "calendario", "Calendario de actividades", "calendario_actividades",
            subtitulo="Eventos escolares registrados", cabecera=[("Emite", "Dirección escolar")], pesos=[16, 10, 74],
        )

    def agregar_evento(self, fecha_inicial=None):
        fecha_def = fecha_inicial or f"{self.cal_anio:04d}-{self.cal_mes:02d}-{min(date.today().day, calendar.monthrange(self.cal_anio, self.cal_mes)[1]):02d}"
        datos = self.formulario_modal(
            "Agregar evento",
            [
                ("Fecha (AAAA-MM-DD)", fecha_def, None),
                ("Hora (HH:MM)", "09:00", None),
                ("Nombre del evento", "", None),
            ],
        )
        if not datos:
            return
        try:
            datetime.strptime(datos["Fecha (AAAA-MM-DD)"], "%Y-%m-%d")
        except ValueError:
            messagebox.showwarning("Formato", "Usa el formato AAAA-MM-DD para la fecha.")
            return
        try:
            datetime.strptime(datos["Hora (HH:MM)"], "%H:%M")
        except ValueError:
            messagebox.showwarning("Formato", "Usa el formato HH:MM para la hora (ejemplo: 09:30).")
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "INSERT INTO eventos (fecha, hora, titulo) VALUES (%s, %s, %s)",
                (datos["Fecha (AAAA-MM-DD)"], datos["Hora (HH:MM)"], datos["Nombre del evento"]),
            )
            db.commit()
            self.mostrar("Calendario")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def editar_evento(self, table):
        if not table.selection():
            messagebox.showwarning("Selecciona", "Selecciona un evento.")
            return
        fila = table.item(table.selection()[0], "values")
        datos = self.formulario_modal(
            "Editar evento",
            [
                ("Fecha (AAAA-MM-DD)", str(fila[1]), None),
                ("Hora (HH:MM)", str(fila[2] or "08:00"), None),
                ("Nombre del evento", fila[3], None),
            ],
        )
        if not datos:
            return
        try:
            datetime.strptime(datos["Fecha (AAAA-MM-DD)"], "%Y-%m-%d")
        except ValueError:
            messagebox.showwarning("Formato", "Usa el formato AAAA-MM-DD para la fecha.")
            return
        try:
            datetime.strptime(datos["Hora (HH:MM)"], "%H:%M")
        except ValueError:
            messagebox.showwarning("Formato", "Usa el formato HH:MM para la hora (ejemplo: 09:30).")
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "UPDATE eventos SET fecha=%s, hora=%s, titulo=%s WHERE id=%s",
                (datos["Fecha (AAAA-MM-DD)"], datos["Hora (HH:MM)"], datos["Nombre del evento"], fila[0]),
            )
            db.commit()
            self.mostrar("Calendario")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def eliminar_evento(self, table):
        if not table.selection():
            messagebox.showwarning("Selecciona", "Selecciona un evento.")
            return
        ident = table.item(table.selection()[0], "values")[0]
        if messagebox.askyesno("Eliminar", "¿Deseas eliminar el evento?"):
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                cur.execute("DELETE FROM eventos WHERE id=%s", (ident,))
                db.commit()
                self.mostrar("Calendario")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db, cur)

    def pagina_reportes(self):
        sec = self.seccion(self.contenido, "Reportes y exportación")
        sec.pack(fill="x", padx=18, pady=(14, 6))
        box = sec.body
        m = self.obtener_metricas()
        fg_m = texto_legible_sobre(self.WHITE)
        for name in ("Alumnos", "Presentes", "Retardos", "Faltas"):
            row = tk.Frame(box, bg=self.WHITE)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=name, bg=self.WHITE, fg=fg_m, font=("Segoe UI", 9)).pack(side="left")
            tk.Label(row, text=str(m.get(name, 0)), bg=self.WHITE, fg=self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE, font=("Segoe UI", 9, "bold")).pack(side="right")
        btns = tk.Frame(box, bg=self.WHITE)
        btns.pack(fill="x", pady=(10, 0))
        self.boton(btns, "📄 Historial de asistencia (PDF)", lambda: self.exportar_csv("exportar"), self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(btns, "🖨 Imprimir historial", lambda: self.exportar_csv("imprimir"), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(btns, "📄 Lista de alumnos (PDF)", lambda: self.exportar_alumnos("exportar"), self.LAVENDER, texto_legible_sobre(self.LAVENDER)).pack(side="left", padx=(0, 6))
        self.boton(btns, "🖨 Imprimir alumnos", lambda: self.exportar_alumnos("imprimir"), self.DARK, self.TEXT_NAV).pack(side="left")

    def exportar_csv(self, accion="exportar"):
        """Historial de asistencia del ciclo en PDF (nombre conservado por compatibilidad)."""
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                """
                SELECT a.fecha, al.nombre, al.grupo, a.estado
                FROM asistencias a JOIN alumnos al ON al.id = a.alumno_id
                ORDER BY a.fecha DESC, al.grupo, al.nombre
                """
            )
            rows = [(str(f), n, g, e) for f, n, g, e in cur.fetchall()]
        except MySQLError as e:
            messagebox.showerror("Error", str(e))
            return
        finally:
            cerrar_conexion(db, cur)
        resumen = [(est, sum(1 for r in rows if r[3] == est)) for est in ("Presente", "Retardo", "Falta", "Justificante")]
        exportar_o_imprimir_pdf(
            self, accion, "asistencia", "Historial de asistencia",
            ["Fecha", "Alumno", "Grupo", "Estado"], rows, "historial_asistencia",
            subtitulo="Registro general de asistencia del ciclo escolar en curso",
            cabecera=[("Emite", "Dirección escolar"), ("Fecha de emisión", date.today().strftime("%d/%m/%Y"))],
            resumen=resumen, pesos=[12, 40, 10, 14],
        )

    def exportar_alumnos(self, accion="exportar"):
        alumnos = self.obtener_alumnos()
        filas = [(n, g, t or "—", tel or "—", r, f) for _i, n, g, r, f, t, tel in alumnos]
        exportar_o_imprimir_pdf(
            self, accion, "alumnos", "Lista general de alumnos",
            ["Alumno", "Grupo", "Tutor/a", "Teléfono", "Retardos", "Faltas"], filas, "lista_alumnos",
            subtitulo="Alumnos inscritos en la escuela",
            cabecera=[("Emite", "Dirección escolar"), ("Total de alumnos", len(filas))],
            pesos=[30, 8, 26, 14, 9, 9],
        )

    def _aplicar_colores_guardados_dir(self, nuevos_colores):
        self.colores_personalizados = dict(nuevos_colores)
        self.actualizar_colores()
        self.configurar_estilos()
        self.crear_panel("Configuración")

    # ------------------------------------------------------------------
    # Cierre de ciclo escolar
    # ------------------------------------------------------------------
    def _en_segundo_plano(self, trabajo, al_terminar):
        """Ejecuta trabajo() en un hilo y llama a al_terminar(resultado, error) en el hilo de la interfaz."""
        estado = {"listo": False, "resultado": None, "error": None}

        def correr():
            try:
                estado["resultado"] = trabajo()
            except Exception as e:
                estado["error"] = e
            finally:
                estado["listo"] = True

        threading.Thread(target=correr, daemon=True).start()

        def revisar():
            if not estado["listo"]:
                self.root.after(150, revisar)
                return
            al_terminar(estado["resultado"], estado["error"])

        self.root.after(150, revisar)

    def _seccion_ciclo_escolar(self):
        sec = self.seccion(self.contenido, "Ciclo escolar")
        sec.pack(fill="x", padx=18, pady=6)
        box = sec.body
        fg_c = texto_legible_sobre(self.WHITE)

        ciclo = ciclo_escolar_por_defecto()
        cerrados = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            ciclo = obtener_ciclo_actual(cur)
            cur.execute("SELECT nombre, cerrado_en FROM ciclos_escolares ORDER BY id DESC LIMIT 5")
            cerrados = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        tk.Label(box, text=f"Ciclo actual: {ciclo}", bg=self.WHITE, fg=fg_c, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(
            box,
            text="Al cerrar el ciclo, el historial de asistencias, incidencias, seguimientos "
                 "y justificantes se archiva (se conserva el texto; las imágenes de evidencia no), los retardos "
                 "y faltas vuelven a 0 y los alumnos pasan al siguiente grado (los de 6° egresan).",
            bg=self.LAVENDER,
            fg=texto_legible_sobre(self.LAVENDER),
            padx=10,
            pady=8,
            justify="left",
            wraplength=340,
        ).pack(fill="x", pady=(4, 8))
        self.boton(box, "Cerrar ciclo escolar…", self.cerrar_ciclo_escolar, self.RED, "#FFFFFF").pack(anchor="w")

        if cerrados:
            tk.Label(box, text="Ciclos archivados", bg=self.WHITE, fg=fg_c, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(10, 2))
            for nombre, cerrado_en in cerrados:
                tk.Label(
                    box, text=f"• {nombre} · cerrado el {str(cerrado_en)[:10]}", bg=self.WHITE, fg=self.MUTED
                ).pack(anchor="w")

    def cerrar_ciclo_escolar(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            ciclo = obtener_ciclo_actual(cur)
            plan = vista_previa_cierre_ciclo(cur)
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
            return
        finally:
            cerrar_conexion(db, cur)

        c = plan["conteos"]
        n_promueven = sum(n for _g, _o, _d, n in plan["promover"])
        n_egresan = sum(n for _g, n in plan["egresan"])
        lineas = [
            f"Ciclo que se cerrará: {ciclo}",
            "",
            "Se archivarán y limpiarán:",
            f"  • {c['asistencias']} registros de asistencia",
            f"  • {c['incidencias']} incidencias",
            f"  • {c['seguimientos']} notas de seguimiento",
            f"  • {c['justificantes']} justificantes",
            f"  • {c['alertas']} alertas de asistencia",
            f"Se reiniciarán a 0 los retardos y faltas de {plan['total_alumnos']} alumnos.",
            "",
            f"Si promueves: {n_promueven} alumnos suben de grado y {n_egresan} egresan (6°).",
        ]
        if plan["sin_destino"]:
            lineas += ["", "⚠ No existen estos grupos destino (créalos antes de promover):"]
            lineas += [f"  • {d}  (para los {n} alumnos de {g})" for g, d, n in plan["sin_destino"]]
        if plan["sin_grado"]:
            lineas += ["", "Estos grupos no tienen formato 'N° X' y no cambiarán de grupo:"]
            lineas += [f"  • {g} ({n} alumnos)" for g, n in plan["sin_grado"]]
        lineas += ["", "Esta acción no se puede deshacer desde el programa.", "", "¿Deseas continuar?"]
        if not messagebox.askyesno("Cerrar ciclo escolar", "\n".join(lineas), icon="warning", parent=self.root):
            return

        opciones_promocion = ["Sí, promover alumnos de grado", "No, solo reiniciar contadores"]
        datos = self.formulario_modal(
            "Confirmar cierre de ciclo",
            [
                ("Nuevo ciclo escolar (AAAA-AAAA)", siguiente_ciclo(ciclo), None),
                ("¿Promover alumnos de grado?", opciones_promocion[0], opciones_promocion),
                ("Escribe CERRAR para confirmar", "", None),
            ],
        )
        if not datos:
            return
        nuevo_ciclo = datos["Nuevo ciclo escolar (AAAA-AAAA)"].strip()
        promover = datos["¿Promover alumnos de grado?"] == opciones_promocion[0]
        if datos["Escribe CERRAR para confirmar"].strip().upper() != "CERRAR":
            messagebox.showwarning("Sin confirmar", "Debes escribir la palabra CERRAR para continuar. No se hizo ningún cambio.")
            return
        if not ciclo_valido(nuevo_ciclo):
            messagebox.showwarning("Ciclo inválido", "Escribe el ciclo como AAAA-AAAA con años consecutivos, por ejemplo 2026-2027.")
            return
        if promover and plan["sin_destino"]:
            messagebox.showwarning(
                "Faltan grupos",
                "No se puede promover porque faltan grupos destino. Crea esos grupos o elige "
                "«No, solo reiniciar contadores».",
            )
            return

        self.root.configure(cursor="watch")

        def terminado(resultado, error):
            try:
                self.root.configure(cursor="")
            except tk.TclError:
                return
            if error:
                messagebox.showerror(
                    "No se cerró el ciclo",
                    f"Ocurrió un error y no se modificó ningún dato:\n{error}",
                    parent=self.root,
                )
                return
            a = resultado["archivados"]
            messagebox.showinfo(
                "Ciclo cerrado",
                f"Ciclo {resultado['ciclo_cerrado']} cerrado. Nuevo ciclo: {resultado['nuevo_ciclo']}.\n\n"
                f"Alumnos promovidos: {resultado['promovidos']}\n"
                f"Alumnos egresados: {resultado['egresados']}\n"
                f"Archivado: {a['asistencias']} asistencias, {a['incidencias']} incidencias, "
                f"{a['seguimientos']} seguimientos, {a['justificantes']} justificantes.",
                parent=self.root,
            )
            if self.pagina == "Configuración":
                self.mostrar("Configuración")

        self._en_segundo_plano(lambda: ejecutar_cierre_ciclo(nuevo_ciclo, promover), terminado)


    def pagina_configuracion(self):
        sec_col = self.seccion(self.contenido, "Personalización de colores por usuario (MySQL)")
        sec_col.pack(fill="x", padx=18, pady=(14, 6))
        construir_bloque_personalizacion_colores(
            self, sec_col.body, "director", self._aplicar_colores_guardados_dir
        )

        sec = self.seccion(self.contenido, "Preferencias y reglas del sistema")
        sec.pack(fill="x", padx=18, pady=6)
        box = sec.body
        fg_c = texto_legible_sobre(self.WHITE)
        tk.Label(box, text="Regla de asistencia", bg=self.WHITE, fg=fg_c, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(
            box,
            text="3 retardos equivalen a 1 falta. Alertas automáticas al llegar a 3 faltas.",
            bg=self.LAVENDER,
            fg=texto_legible_sobre(self.LAVENDER),
            padx=10,
            pady=8,
            justify="left",
            wraplength=340,
        ).pack(fill="x", pady=(4, 10))
        tk.Label(box, text="Base de datos principal MySQL", bg=self.WHITE, fg=fg_c, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(
            box,
            text=f"{MYSQL_CONFIG['host']} / primaria_nezahualcoyotl_db",
            bg=self.WHITE,
            fg=self.MUTED,
            wraplength=340,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))
        self.boton(box, "Volver al inicio", lambda: self.mostrar("Inicio"), self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(anchor="w")

        self._seccion_ciclo_escolar()


class PanelDocente:
    def __init__(self, root, docente_nombre, modo_oscuro=False, grupo_fijo=None, colores_personalizados=None, usuario_login=None):
        self.root = root
        self.docente_nombre = docente_nombre
        self.usuario_login = usuario_login or docente_nombre
        self.grupo_fijo = grupo_fijo
        self.modo_oscuro = modo_oscuro
        self.colores_personalizados = colores_personalizados
        self.actualizar_colores()

        etiqueta_grupo = f" - Grupo {grupo_fijo}" if grupo_fijo else ""
        self.root.title(f"Primaria Nezahualcóyotl | Panel Docente - {self.usuario_login} ({docente_nombre}){etiqueta_grupo}")
        self.root.minsize(320, 480)
        self.root.configure(bg=self.BG)
        self.pagina = "Inicio"
        self.compacto = False
        self._resize_job = None
        self._suspender_resize = False
        inicializar_base_datos_principal()
        self.obtener_grupos_docente()
        self._auto_asist_fecha = None
        self._autoregistrar_asistencia_hoy()
        self.configurar_estilos()
        self.root.bind("<Configure>", self.detectar_tamano)
        self.crear_panel(self.pagina)

    def _autoregistrar_asistencia_hoy(self):
        """Al abrir la aplicación (y al cambiar de día) todos los alumnos del grupo quedan con
        asistencia (Presente) de lunes a viernes. El docente solo corrige las excepciones (F, R, J)."""
        hoy = date.today()
        if getattr(self, "_auto_asist_fecha", None) == hoy.isoformat() or hoy.weekday() >= 5 or not self.grupos:
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            ph = ",".join(["%s"] * len(self.grupos))
            cur.execute(
                f"INSERT IGNORE INTO asistencias (alumno_id, fecha, estado) "
                f"SELECT id, %s, 'Presente' FROM alumnos WHERE grupo IN ({ph})",
                (hoy.isoformat(), *self.grupos),
            )
            db.commit()
            self._auto_asist_fecha = hoy.isoformat()
        except MySQLError as e:
            registrar_evento_app("No se pudo autoregistrar la asistencia del día", e)
        finally:
            cerrar_conexion(db, cur)

    def _cab_docente(self):
        grupo = self.grupos[0] if self.grupos else "Sin grupo"
        return [("Docente", self.docente_nombre), ("Grupo", grupo), ("Usuario", self.usuario_login),
                ("Fecha de emisión", date.today().strftime("%d/%m/%Y"))]

    def _sub_docente(self, texto):
        grupo = self.grupos[0] if self.grupos else "Sin grupo"
        return f"{texto} · Grupo {grupo} · Docente {self.docente_nombre}"

    def actualizar_colores(self):
        t = paleta_base_para(self.colores_personalizados, self.modo_oscuro)
        self.BG = t["BG"]
        self.WHITE = t["WHITE"]
        self.NAVY = t["NAVY"]
        self.DARK = t["DARK"]
        self.PURPLE = t["PURPLE"]
        self.GOLD = t["GOLD"]
        self.GOLD_LIGHT = t.get("GOLD_LIGHT", t["GREEN_SOFT"])
        self.GOLD_DARK = t.get("GOLD_DARK", t["GOLD"])
        self.LAVENDER = t["LAVENDER"]
        self.MUTED = t["MUTED"]
        self.BORDER = t["BORDER"]
        self.BLUE_SOFT = t["BLUE_SOFT"]
        self.GREEN_SOFT = t["GREEN_SOFT"]
        self.YELLOW_SOFT = t["YELLOW_SOFT"]
        self.RED_SOFT = t["RED_SOFT"]
        self.RED = t["RED"]
        self.RED_DARK = t["RED_DARK"]
        self.TEAL = t["TEAL"]
        self.TEXT_NAV = t["TEXT_NAV"]
        self.TEXT_MAIN = t["TEXT_MAIN"]
        self.TEXT_SOFT = texto_legible_sobre(self.WHITE, "#F8FAFC", "#0F172A")

    def cambiar_tema(self):
        _aplicar_cambio_tema_sin_reconstruir(self)
        btn = getattr(self, "_btn_tema", None)
        if btn is not None:
            try:
                btn.configure(
                    text=("Modo Claro" if self.modo_oscuro else "Modo Oscuro"),
                    bg=self.BG,
                    fg=texto_legible_sobre(self.BG),
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                )
            except tk.TclError:
                pass
        if hasattr(self, "_refrescar_barra_rapida"):
            self._refrescar_barra_rapida()
        lbl = getattr(self, "lbl_top_seccion", None)
        if lbl is not None:
            try:
                if lbl.winfo_exists():
                    lbl.configure(bg=self.WHITE, fg=texto_legible_sobre(self.WHITE))
            except tk.TclError:
                pass
        lbl_sub = getattr(self, "lbl_top_sub", None)
        if lbl_sub is not None:
            try:
                if lbl_sub.winfo_exists():
                    lbl_sub.configure(bg=self.WHITE, fg=self.MUTED)
            except tk.TclError:
                pass

    def conectar(self, incluir_bd=True):
        return conectar_mysql(incluir_bd=incluir_bd)

    def obtener_grupos_docente(self):
        if self.grupo_fijo:
            self.grupos = [self.grupo_fijo]
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            if self.docente_nombre.lower() in ("docente", "todos"):
                cur.execute("SELECT grupo FROM grupos ORDER BY id ASC LIMIT 1")
            else:
                cur.execute(
                    "SELECT grupo FROM grupos WHERE LOWER(docente) LIKE LOWER(%s) ORDER BY id ASC LIMIT 1",
                    (f"%{self.docente_nombre}%",),
                )
            self.grupos = [row[0] for row in cur.fetchall()]
            if not self.grupos:
                cur.execute("SELECT grupo FROM grupos ORDER BY id ASC LIMIT 1")
                self.grupos = [row[0] for row in cur.fetchall()]
        except MySQLError:
            self.grupos = []
        finally:
            cerrar_conexion(db, cur)
        if self.grupos:
            self.grupo_fijo = self.grupos[0]

    def configurar_estilos(self):
        s = ttk.Style()
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass

        fg_tabla = texto_legible_sobre(self.WHITE, "#F8FAFC", "#0F172A")
        bg_tabla = self.WHITE
        header_bg = self.DARK if _color_claro_o_oscuro(self.WHITE) == "claro" else "#E2E8F0"
        header_fg = self.TEXT_NAV if _color_claro_o_oscuro(header_bg) == "claro" else "#0F172A"

        s.configure(
            "Treeview",
            background=bg_tabla,
            foreground=fg_tabla,
            fieldbackground=bg_tabla,
            rowheight=40,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        s.configure(
            "Treeview.Heading",
            background=header_bg,
            foreground=header_fg,
            font=("Segoe UI", 9, "bold"),
            padding=(8, 10),
            relief="flat",
        )
        s.map(
            "Treeview",
            background=[("selected", self.PURPLE)],
            foreground=[("selected", texto_legible_sobre(self.PURPLE))],
        )
        s.configure(
            "TCombobox",
            padding=8,
            font=("Segoe UI", 9),
            fieldbackground=bg_tabla,
            background=header_bg,
            foreground=fg_tabla,
            arrowcolor=fg_tabla,
        )
        s.map(
            "TCombobox",
            fieldbackground=[("readonly", bg_tabla)],
            foreground=[("readonly", fg_tabla)],
            selectbackground=[("readonly", self.PURPLE)],
            selectforeground=[("readonly", texto_legible_sobre(self.PURPLE))],
        )
        s.configure(
            "Vertical.TScrollbar",
            background=self.DARK,
            troughcolor=self.BG,
            borderwidth=0,
            arrowsize=16,
            width=14,
        )
        s.configure(
            "Horizontal.TScrollbar",
            background=self.DARK,
            troughcolor=self.BG,
            borderwidth=0,
            arrowsize=16,
            width=14,
        )
        self.root.option_add("*TCombobox*Listbox.background", bg_tabla)
        self.root.option_add("*TCombobox*Listbox.foreground", fg_tabla)
        self.root.option_add("*TCombobox*Listbox.selectBackground", self.PURPLE)
        self.root.option_add("*TCombobox*Listbox.selectForeground", texto_legible_sobre(self.PURPLE))

    def boton(self, parent, texto, comando, color=None, fg=None, compacto=True):
        col = color if color else self.PURPLE
        texto_col = fg if fg else texto_legible_sobre(col)
        return tk.Button(
            parent,
            text=texto,
            command=comando,
            bg=col,
            fg=texto_col,
            activebackground=self.DARK,
            activeforeground=self.TEXT_NAV,
            font=("Segoe UI", 9 if compacto else 10, "bold"),
            bd=0,
            padx=14,
            pady=9 if compacto else 11,
            cursor="hand2",
            wraplength=220,
            relief="flat",
            highlightthickness=0,
        )

    def formulario_modal(self, titulo, campos, permitir_vacios=False):
        ventana = tk.Toplevel(self.root)
        ventana.title(titulo)
        ventana.configure(bg=self.BG)
        ventana.transient(self.root)
        ventana.grab_set()
        ventana.resizable(True, False)
        ventana.geometry(f"450x{min(600, 210 + len(campos) * 72)}")

        franja = tk.Frame(ventana, bg=self.NAVY, padx=18, pady=12)
        franja.pack(fill="x")
        tk.Label(franja, text=titulo, bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 12, "bold"), wraplength=390, justify="left").pack(anchor="w")
        tk.Frame(ventana, bg=self.PURPLE, height=2).pack(fill="x")

        cuerpo = tk.Frame(ventana, bg=self.BG, padx=18, pady=14)
        cuerpo.pack(fill="both", expand=True)
        controles = {}
        fg_l = texto_legible_sobre(self.BG)
        fg_i = texto_legible_sobre(self.WHITE)
        for indice, campo in enumerate(campos):
            etiqueta, valor, opciones = campo
            tk.Label(cuerpo, text=etiqueta, bg=self.BG, fg=fg_l, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(6 if indice else 0, 3))
            if opciones:
                control = ttk.Combobox(cuerpo, values=opciones, state="readonly", font=("Segoe UI", 9))
                if valor is not None:
                    control.set(str(valor))
            else:
                control = tk.Entry(
                    cuerpo,
                    font=("Segoe UI", 10),
                    bg=self.WHITE,
                    fg=fg_i,
                    insertbackground=fg_i,
                    relief="flat",
                    highlightthickness=1,
                    highlightbackground=self.BORDER,
                    highlightcolor=self.PURPLE,
                    bd=0,
                )
                if valor is not None:
                    control.insert(0, str(valor))
            control.pack(fill="x", ipady=6, pady=(0, 4))
            controles[etiqueta] = control

        pie = tk.Frame(ventana, bg=self.WHITE, padx=18, pady=11, highlightbackground=self.BORDER, highlightthickness=1)
        pie.pack(fill="x", side="bottom")
        resultado = {"valores": None}

        def guardar(event=None):
            valores = {nombre: control.get().strip() for nombre, control in controles.items()}
            if not permitir_vacios and any(not valor for valor in valores.values()):
                messagebox.showwarning("Incompletos", "Completa todos los campos.", parent=ventana)
                return
            resultado["valores"] = valores
            ventana.destroy()

        def cancelar():
            ventana.destroy()

        self.boton(pie, "Cancelar", cancelar, self.BG, texto_legible_sobre(self.BG), True).pack(side="right", padx=(8, 0))
        self.boton(pie, "Guardar", guardar, self.GOLD, "#FFFFFF", True).pack(side="right")
        ventana.bind("<Return>", guardar)
        ventana.bind("<Escape>", lambda e: cancelar())
        ventana.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - ventana.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - ventana.winfo_height()) // 2
        ventana.geometry(f"+{max(0, x)}+{max(0, y)}")
        ventana.wait_window()
        return resultado["valores"]

    def _cancelar_reloj_login(self):
        job = getattr(self, "_reloj_login_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._reloj_login_job = None

    def limpiar_raiz(self):
        self._cancelar_reloj_login()
        for w in list(self.root.winfo_children()):
            try:
                w.destroy()
            except tk.TclError:
                pass

    def _mostrar_shell(self, shell):
        self.root.configure(bg=self.BG)
        self._cancelar_reloj_login()
        shell.place(relx=0, rely=0, relwidth=1, relheight=1)
        try:
            shell.lift()
        except tk.TclError:
            pass
        self.root.update_idletasks()
        for w in list(self.root.winfo_children()):
            if w is shell:
                continue
            try:
                w.destroy()
            except tk.TclError:
                pass
        try:
            shell.lift()
        except tk.TclError:
            pass

    def detectar_tamano(self, event):
        if getattr(self, "_suspender_resize", False):
            return
        if event.widget is not self.root:
            return
        compacto = event.width < 930
        if compacto != self.compacto:
            self.compacto = compacto
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
            self._resize_job = self.root.after(180, self.reconstruir_panel)

    def reconstruir_panel(self):
        if getattr(self, "_suspender_resize", False):
            return
        if not hasattr(self, "contenido") or not self.contenido.winfo_exists():
            return
        pagina = self.pagina
        self.crear_panel(pagina)

    def cerrar_sesion(self):
        if messagebox.askyesno("Cerrar sesión", "¿Deseas salir al inicio de sesión?"):
            self.limpiar_raiz()
            PanelDireccion(self.root, self.modo_oscuro)

    def _texto_nav(self, icon, label, conteos):
        n = int((conteos or {}).get(label, 0) or 0)
        if self.compacto:
            return f"{icon} ●" if n else icon
        return f"{icon}  {label}" + (f"   ● {n}" if n else "")

    def _refrescar_menu_lateral(self):
        items = getattr(self, "_items_menu", None) or {}
        if not items:
            return
        conteos = self._conteos_insignias()
        for label, (fila, marca, btn, icon) in items.items():
            try:
                if not btn.winfo_exists():
                    continue
                activa = self.pagina == label
                fila.configure(bg=self.DARK if activa else self.NAVY)
                marca.configure(bg=self.GOLD if activa else self.NAVY, width=5 if activa else 3)
                btn.configure(
                    text=self._texto_nav(icon, label, conteos),
                    bg=self.DARK if activa else self.NAVY,
                    fg=self.TEXT_NAV,
                    activebackground=self.DARK,
                    activeforeground=self.TEXT_NAV,
                    font=("Segoe UI", 10, "bold" if activa else "normal"),
                )
            except tk.TclError:
                pass

    def _refrescar_barra_rapida(self):
        self._refrescar_menu_lateral()
        botones_rapidos = getattr(self, "_botones_rapidos", None)
        if not botones_rapidos:
            return
        for dest, btn in botones_rapidos.items():
            if not btn.winfo_exists():
                continue
            es_act = self.pagina == dest
            btn.configure(
                bg=self.PURPLE if es_act else self.BG,
                fg=texto_legible_sobre(self.PURPLE) if es_act else texto_legible_sobre(self.BG),
                activebackground=self.DARK,
                activeforeground=self.TEXT_NAV,
            )

    def crear_panel(self, pagina="Inicio"):
        self.pagina = pagina
        self._suspender_resize = True
        self.root.configure(bg=self.BG)
        self.configurar_estilos()

        shell = tk.Frame(self.root, bg=self.BG)
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        menu_width = 72 if self.compacto else 240
        self.menu = tk.Frame(shell, bg=self.NAVY, width=menu_width)
        self.menu.pack(side="left", fill="y")
        self.menu.pack_propagate(False)

        if self.compacto:
            tk.Label(
                self.menu,
                text="PN",
                bg=self.PURPLE,
                fg=texto_legible_sobre(self.PURPLE),
                font=("Segoe UI", 12, "bold"),
                pady=10,
            ).pack(fill="x", padx=8, pady=14)
        else:
            brand = tk.Frame(self.menu, bg=self.NAVY, padx=16, pady=16)
            brand.pack(fill="x")
            tk.Label(brand, text="PRIMARIA", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "acento"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
            tk.Label(brand, text="Nezahualcóyotl", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 14, "bold")).pack(anchor="w")
            tk.Label(brand, text=f"{self.usuario_login} · {self.docente_nombre} ({grupo_actual})", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "suave"), font=("Segoe UI", 9), wraplength=200, justify="left").pack(anchor="w", pady=(4, 0))

        tk.Frame(self.menu, bg=self.DARK, height=1).pack(fill="x", padx=14, pady=(0, 10))

        nav = [
            ("⌂", "Inicio"),
            ("♙", "Mis Alumnos"),
            ("✓", "Asistencia"),
            ("▤", "Justificantes"),
            ("▦", "Calendario de Actividades"),
            ("!", "Reportar Incidencia"),
            ("✉", "Comunicados Oficiales"),
            ("💬", "Mensajes a Dirección"),
            ("🕘", "Historial de Asistencia"),
            ("⚙", "Configuración"),
        ]

        self._items_menu = {}
        conteos_nav = self._conteos_insignias()
        for icon, label in nav:
            activa = self.pagina == label
            fila_nav = tk.Frame(self.menu, bg=self.DARK if activa else self.NAVY)
            fila_nav.pack(fill="x", padx=10, pady=2)
            marca = tk.Frame(fila_nav, bg=self.GOLD if activa else self.NAVY, width=5 if activa else 3)
            marca.pack(side="left", fill="y")
            txt = self._texto_nav(icon, label, conteos_nav)
            btn_nav = tk.Button(
                fila_nav,
                text=txt,
                command=lambda p=label: self.mostrar(p),
                bg=self.DARK if activa else self.NAVY,
                fg=self.TEXT_NAV,
                activebackground=self.DARK,
                activeforeground=self.TEXT_NAV,
                font=("Segoe UI", 10, "bold" if activa else "normal"),
                bd=0,
                padx=12,
                pady=9,
                anchor="w" if not self.compacto else "center",
                cursor="hand2",
                relief="flat",
            )
            btn_nav.pack(side="left", fill="both", expand=True)
            self._items_menu[label] = (fila_nav, marca, btn_nav, icon)

        tk.Frame(self.menu, bg=self.NAVY).pack(fill="both", expand=True)
        tk.Frame(self.menu, bg=self.DARK, height=1).pack(fill="x", padx=12, pady=(0, 8))
        if not self.compacto:
            tk.Label(
                self.menu,
                text="CUENTA",
                bg=self.NAVY,
                fg=azul_claro_menu(self.NAVY, "acento"),
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", padx=18, pady=(0, 4))
        btn_salir = self.boton(
            self.menu,
            "⏻" if self.compacto else "⏻  Cerrar sesión",
            self.cerrar_sesion,
            self.RED,
            "#FFFFFF",
            False,
        )
        btn_salir.configure(
            font=("Segoe UI", 10 if self.compacto else 11, "bold"),
            activebackground=self.RED_DARK,
            activeforeground="#FFFFFF",
            pady=10,
        )
        btn_salir.pack(fill="x", padx=10, pady=(0, 14))
        self._btn_cerrar_sesion = btn_salir

        main_col = tk.Frame(shell, bg=self.BG)
        main_col.pack(side="left", fill="both", expand=True)

        top = tk.Frame(main_col, bg=self.WHITE, padx=18, pady=10, highlightbackground=self.BORDER, highlightthickness=1)
        top.pack(fill="x")

        btn_tema_txt = "Modo Oscuro" if not self.modo_oscuro else "Modo Claro"
        self._btn_tema = self.boton(top, btn_tema_txt, self.cambiar_tema, self.BG, texto_legible_sobre(self.BG), True)
        self._btn_tema.pack(side="right", padx=(8, 0))
        crear_barra_campanas_semaforo(self, top, grupos_filtro=self.grupos).pack(side="right", padx=(0, 8))
        tk.Label(top, text=date.today().strftime("%d/%m/%Y"), bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9, "bold")).pack(side="right", padx=8)

        self.lbl_top_seccion = tk.Label(top, text=pagina, bg=self.WHITE, fg=texto_legible_sobre(self.WHITE), font=("Segoe UI", 14, "bold"))
        self.lbl_top_seccion.pack(anchor="w")
        self.lbl_top_sub = tk.Label(
            top,
            text=f"Usuario: {self.usuario_login} · Docente: {self.docente_nombre} · Grupo exclusivo: {grupo_actual}",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8),
        )
        self.lbl_top_sub.pack(anchor="w")

        quick_bar = tk.Frame(main_col, bg=self.WHITE, padx=18, pady=6, highlightbackground=self.BORDER, highlightthickness=1)
        quick_bar.pack(fill="x")
        tk.Label(quick_bar, text="Rápido:", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        self._botones_rapidos = {}
        for q_txt, q_dest in [
            ("Inicio", "Inicio"),
            ("Mis Alumnos", "Mis Alumnos"),
            ("Asistencia", "Asistencia"),
            ("Justificantes", "Justificantes"),
            ("Configuración", "Configuración"),
        ]:
            es_act = self.pagina == q_dest
            btn_q = self.boton(
                quick_bar,
                q_txt,
                lambda p=q_dest: self.mostrar(p),
                self.PURPLE if es_act else self.BG,
                texto_legible_sobre(self.PURPLE) if es_act else texto_legible_sobre(self.BG),
                True,
            )
            btn_q.pack(side="left", padx=(0, 6))
            self._botones_rapidos[q_dest] = btn_q

        area = tk.Frame(main_col, bg=self.BG)
        area.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(area, bg=self.BG, highlightthickness=0)
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.contenido = tk.Frame(self.canvas, bg=self.BG)
        self.window_id = self.canvas.create_window((0, 0), window=self.contenido, anchor="nw")
        self.contenido.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window_id, width=e.width))
        self._tactil_rueda_lista = False
        self.mostrar(pagina)
        self._mostrar_shell(shell)
        self.root.after_idle(lambda: setattr(self, "_suspender_resize", False))
        self.root.after_idle(lambda: _habilitar_soporte_tactil(self))

    def titulo(self, texto, subtitulo="Gestión exclusiva de tu grupo asignado"):
        if hasattr(self, "lbl_top_seccion") and self.lbl_top_seccion.winfo_exists():
            self.lbl_top_seccion.configure(text=texto)
        if hasattr(self, "lbl_top_sub") and self.lbl_top_sub.winfo_exists():
            self.lbl_top_sub.configure(text=subtitulo)

    def seccion(self, parent, texto):
        fg_sec = texto_legible_sobre(self.WHITE)
        outer = tk.Frame(parent, bg=self.WHITE, highlightbackground=self.BORDER, highlightthickness=1)
        head = tk.Frame(outer, bg=self.WHITE, padx=14, pady=10)
        head.pack(fill="x")
        tk.Frame(head, bg=self.PURPLE, width=4, height=16).pack(side="left", padx=(0, 8))
        tk.Label(head, text=texto, bg=self.WHITE, fg=fg_sec, font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Frame(outer, bg=self.BORDER, height=1).pack(fill="x")
        inner = tk.Frame(outer, bg=self.WHITE, padx=14, pady=12)
        inner.pack(fill="both", expand=True)
        outer.body = inner
        return outer

    def crear_tabla(self, parent, columnas, filas, anchos=None, height=7):
        frame = tk.Frame(parent, bg=self.WHITE, highlightbackground=self.BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True)
        tabla = ttk.Treeview(frame, columns=columnas, show="headings", height=height)
        vs = ttk.Scrollbar(frame, orient="vertical", command=tabla.yview)
        hs = ttk.Scrollbar(frame, orient="horizontal", command=tabla.xview)
        tabla.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        tabla.pack(side="left", fill="both", expand=True)
        for col in columnas:
            tabla.heading(col, text=col)
            ancho = (anchos or {}).get(col, 100)
            tabla.column(
                col,
                width=ancho,
                minwidth=40,
                anchor="w" if col in ("Alumno", "Motivo", "Descripción", "Nota", "Título", "Asunto", "Mensaje", "Evidencia") else "center",
                stretch=True,
            )
        for fila in filas:
            tabla.insert("", "end", values=fila)

        def _rueda(event):
            try:
                if getattr(event, "num", None) == 4:
                    self.canvas.yview_scroll(-3, "units")
                elif getattr(event, "num", None) == 5:
                    self.canvas.yview_scroll(3, "units")
                else:
                    self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except tk.TclError:
                pass
            return "break"

        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            tabla.bind(ev, _rueda)
        return tabla

    def mostrar(self, pagina):
        self.pagina = pagina
        self._autoregistrar_asistencia_hoy()
        self._refrescar_barra_rapida()
        for w in self.contenido.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        subtitulos = {
            "Inicio": f"Usuario: {self.usuario_login} · Docente: {self.docente_nombre} · Grupo exclusivo: {grupo_actual}",
            "Mis Alumnos": f"Alumnos inscritos en el grupo {grupo_actual}",
            "Asistencia": f"Pase de lista rápido · Grupo {grupo_actual}",
            "Historial de Asistencia": f"Consulta y corrección de asistencia por fecha · Grupo {grupo_actual}",
            "Justificantes": f"Justificantes y evidencias · Grupo {grupo_actual}",
            "Calendario de Actividades": "Juntas, suspensiones y eventos de la escuela",
            "Reportar Incidencia": f"Incidencias de conducta · Grupo {grupo_actual}",
            "Comunicados Oficiales": "Avisos y comunicados emitidos por la Dirección",
            "Mensajes a Dirección": f"Mensajes de {self.docente_nombre} a Dirección",
            "Configuración": f"Colores, reportes y estadísticas del grupo {grupo_actual}",
        }
        self.titulo(pagina, subtitulos.get(pagina, "Panel Docente"))
        rutas = {
            "Inicio": self.pagina_inicio_docente,
            "Mis Alumnos": self.pagina_mis_alumnos,
            "Asistencia": self.pagina_asistencia,
            "Historial de Asistencia": self.pagina_historial_asistencia,
            "Justificantes": self.pagina_justificantes,
            "Calendario de Actividades": self.pagina_calendario_docente,
            "Reportar Incidencia": self.pagina_reportar_incidencia,
            "Comunicados Oficiales": self.pagina_comunicados_docente,
            "Mensajes a Dirección": self.pagina_mensajes,
            "Configuración": self.pagina_resumen_grupo,
        }
        rutas.get(pagina, self.pagina_inicio_docente)()
        self._refrescar_menu_lateral()
        item = (getattr(self, "_items_menu", None) or {}).get(pagina)
        if item:
            _animar_marca_menu(self, item[1])
        _animar_entrada_contenido(self)
        self.root.after_idle(lambda: _habilitar_soporte_tactil(self))

    def obtener_alumnos_docente(self):
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            if not self.grupos:
                return []
            placeholders = ",".join(["%s"] * len(self.grupos))
            cur.execute(
                f"SELECT id, nombre, grupo, retardos, faltas FROM alumnos WHERE grupo IN ({placeholders}) ORDER BY grupo, nombre",
                tuple(self.grupos),
            )
            return ordenar_alumnos_por_apellido(cur.fetchall())
        except MySQLError:
            return []
        finally:
            cerrar_conexion(db, cur)

    def pagina_inicio_docente(self):
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        alumnos = self.obtener_alumnos_docente()
        total_al = len(alumnos)

        presentes_hoy = 0
        retardos_hoy = 0
        faltas_hoy = 0
        registradas_hoy = 0
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            if alumnos:
                ids = [a[0] for a in alumnos]
                ph = ",".join(["%s"] * len(ids))
                cur.execute(
                    f"""
                    SELECT
                        SUM(CASE WHEN estado='Presente' THEN 1 ELSE 0 END),
                        SUM(CASE WHEN estado='Retardo' THEN 1 ELSE 0 END),
                        SUM(CASE WHEN estado='Falta' THEN 1 ELSE 0 END),
                        COUNT(*)
                    FROM asistencias
                    WHERE fecha=%s AND alumno_id IN ({ph})
                    """,
                    (date.today().isoformat(), *ids),
                )
                row = cur.fetchone()
                if row:
                    presentes_hoy = int(row[0] or 0)
                    retardos_hoy = int(row[1] or 0)
                    faltas_hoy = int(row[2] or 0)
                    registradas_hoy = int(row[3] or 0)
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)

        alertas_al = [a for a in alumnos if int(a[4]) >= UMBRAL_FALTAS or int(a[3]) >= UMBRAL_FALTAS]

        kpi_row = tk.Frame(self.contenido, bg=self.BG)
        kpi_row.pack(fill="x", padx=18, pady=(12, 8))

        kpis = [
            (str(registradas_hoy), "Registradas hoy", self.PURPLE),
            (str(faltas_hoy), "Faltas hoy", self.RED),
            (str(retardos_hoy), "Retardos hoy", "#EAB308"),
        ]
        for idx, (val, lbl, col) in enumerate(kpis):
            c = tk.Frame(
                kpi_row,
                bg=self.WHITE,
                highlightbackground=col,
                highlightthickness=2,
                padx=16,
                pady=12,
            )
            c.pack(side="left", fill="both", expand=True, padx=(0 if idx == 0 else 8, 0))
            tk.Label(c, text=val, bg=self.WHITE, fg=texto_legible_sobre(self.WHITE), font=("Segoe UI", 20, "bold"), anchor="w").pack(anchor="w")
            tk.Label(c, text=lbl, bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8, "bold"), anchor="w").pack(anchor="w")

        grid = tk.Frame(self.contenido, bg=self.BG)
        grid.pack(fill="x", padx=18, pady=(0, 8))
        grid.columnconfigure(0, weight=3)
        grid.columnconfigure(1, weight=2)

        sec_asis = self.seccion(grid, "Estado de Asistencia (Hoy)")
        sec_asis.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        box_asis = sec_asis.body

        top_asis = tk.Frame(box_asis, bg=self.WHITE)
        top_asis.pack(fill="x", pady=(0, 10))
        tk.Label(
            top_asis,
            text=f"Grupo {grupo_actual} · {registradas_hoy}/{total_al} registrados",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left")
        self.boton(top_asis, "Pasar lista ahora", lambda: self.mostrar("Asistencia"), self.GOLD, "#FFFFFF", True).pack(side="right")

        max_val = max(total_al, 1)
        for label, count, color in [
            ("Presentes", presentes_hoy, self.GOLD),
            ("Retardos", retardos_hoy, "#EAB308"),
            ("Faltas", faltas_hoy, self.RED),
        ]:
            line = tk.Frame(box_asis, bg=self.WHITE)
            line.pack(fill="x", pady=3)
            tk.Label(line, text=label, bg=self.WHITE, fg=texto_legible_sobre(self.WHITE), font=("Segoe UI", 8, "bold"), width=10, anchor="w").pack(side="left")
            tk.Label(line, text=str(count), bg=self.WHITE, fg=color, font=("Segoe UI", 9, "bold"), width=5).pack(side="right")

            barbg = tk.Frame(box_asis, bg=self.BORDER, height=10)
            barbg.pack(fill="x", pady=(0, 6))
            bar = tk.Frame(barbg, bg=color, height=10)
            bar.place(relx=0, rely=0, relheight=1, relwidth=min(count / max_val, 1))

        sec_alt = self.seccion(grid, "Alertas del grupo")
        sec_alt.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        box_alt = sec_alt.body

        if alertas_al:
            caja_al = tk.Frame(
                box_alt,
                bg=self.RED_SOFT,
                highlightbackground=self.RED,
                highlightthickness=1,
                padx=12,
                pady=10,
            )
            caja_al.pack(fill="x")
            tk.Label(
                caja_al,
                text=f"{len(alertas_al)} alumno(s) con alertas de asistencia",
                bg=self.RED_SOFT,
                fg=texto_legible_sobre(self.RED_SOFT),
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(0, 8))
            self.boton(caja_al, "Revisar alumnos", lambda: self.mostrar("Mis Alumnos"), self.NAVY, self.TEXT_NAV, True).pack(anchor="e")
        else:
            tk.Label(
                box_alt,
                text="Sin alertas críticas en el grupo.",
                bg=self.GREEN_SOFT,
                fg=texto_legible_sobre(self.GREEN_SOFT),
                font=("Segoe UI", 9, "bold"),
                padx=12,
                pady=10,
                anchor="w",
            ).pack(fill="x")

        sec_lista = self.seccion(self.contenido, f"Lista de alumnos · Grupo {grupo_actual}")
        sec_lista.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        for idx_a, (_, nom_a, _, ret_a, fal_a) in enumerate(alumnos[:8], start=1):
            if int(fal_a) >= UMBRAL_FALTAS:
                estado_txt = f"Alerta ({fal_a} faltas, {ret_a} retardos)"
                b_bg, b_fg, b_bd = self.RED_SOFT, texto_legible_sobre(self.RED_SOFT), self.RED
            elif int(ret_a) > 0:
                estado_txt = f"Seguimiento ({fal_a} faltas, {ret_a} retardos)"
                b_bg, b_fg, b_bd = self.YELLOW_SOFT, texto_legible_sobre(self.YELLOW_SOFT), "#FACC15" if self.modo_oscuro else "#EAB308"
            else:
                estado_txt = "Regular"
                b_bg, b_fg, b_bd = self.BLUE_SOFT, texto_legible_sobre(self.BLUE_SOFT), self.PURPLE

            fila_a = tk.Frame(sec_lista.body, bg=self.BG, padx=12, pady=7)
            fila_a.pack(fill="x", pady=(0, 5))
            tk.Label(fila_a, text=f"{idx_a}. {nom_a}", bg=self.BG, fg=texto_legible_sobre(self.BG), font=("Segoe UI", 9, "bold")).pack(side="left")
            tk.Label(fila_a, text=estado_txt, bg=b_bg, fg=b_fg, font=("Segoe UI", 8, "bold"), padx=8, pady=2, highlightthickness=1, highlightbackground=b_bd).pack(side="right")

    def pagina_mis_alumnos(self):
        sec = self.seccion(self.contenido, f"Alumnos del grupo {', '.join(self.grupos)}")
        sec.pack(fill="both", padx=18, pady=(14, 6))
        box = sec.body
        actions = tk.Frame(box, bg=self.WHITE)
        actions.pack(fill="x", pady=(0, 8))
        self.boton(actions, "Seguimiento", self.seguimiento_docente, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(actions, "Actualizar", lambda: self.mostrar("Mis Alumnos"), self.BG, texto_legible_sobre(self.BG)).pack(side="left")

        filas = []
        for ident, nombre, grupo, retardos, faltas in self.obtener_alumnos_docente():
            estado = "Atención" if faltas >= UMBRAL_FALTAS else "Retardos" if retardos else "Regular"
            filas.append((ident, nombre, grupo, retardos, faltas, estado))
        self.tabla_alumnos_doc = self.crear_tabla(box, ("ID", "Alumno", "Grupo", "Retardos", "Faltas", "Estado"), filas, {"Alumno": 180, "Estado": 120}, 8)
        self.tabla_alumnos_doc.tag_configure("retardo", background=self.YELLOW_SOFT, foreground=texto_legible_sobre(self.YELLOW_SOFT))
        self.tabla_alumnos_doc.tag_configure("falta", background=self.RED_SOFT, foreground=texto_legible_sobre(self.RED_SOFT))
        for item in self.tabla_alumnos_doc.get_children():
            vals = self.tabla_alumnos_doc.item(item, "values")
            if int(vals[4]) >= UMBRAL_FALTAS:
                self.tabla_alumnos_doc.item(item, tags=("falta",))
            elif int(vals[3]) > 0:
                self.tabla_alumnos_doc.item(item, tags=("retardo",))
        aplicar_borde_alerta_tabla(self.tabla_alumnos_doc, self.modo_oscuro, self.RED, col_estado=5)
        agregar_botones_pdf(
            self, actions, self.tabla_alumnos_doc, "alumnos", "Lista de alumnos del grupo", "lista_alumnos_grupo",
            subtitulo=lambda: self._sub_docente("Alumnos inscritos"), cabecera=self._cab_docente,
            pesos=[34, 10, 12, 12, 16],
        )

    def seguimiento_docente(self):
        tabla = getattr(self, "tabla_alumnos_doc", None)
        if not tabla or not tabla.selection():
            messagebox.showwarning("Selecciona", "Selecciona un alumno de la tabla.")
            return
        fila = tabla.item(tabla.selection()[0], "values")
        alumno_id, nombre = int(fila[0]), fila[1]
        datos = self.formulario_modal("Registrar seguimiento", [(f"Nota para {nombre}", "", None)])
        if not datos:
            return
        nota = datos[f"Nota para {nombre}"]
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "INSERT INTO seguimientos (alumno_id, fecha, nota) VALUES (%s, %s, %s)",
                (alumno_id, date.today().isoformat(), nota),
            )
            db.commit()
            messagebox.showinfo("Guardado", "Nota registrada correctamente.")
            self.mostrar("Mis Alumnos")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def _aplicar_delta_contador_alumno(self, cur, alumno_id, estado_nuevo, signo):
        """Suma (+1) o revierte (-1) retardos/faltas y su equivalencia (3 retardos = 1 falta)."""
        if estado_nuevo == "Retardo":
            if signo == 1:
                cur.execute("UPDATE alumnos SET retardos = retardos + 1 WHERE id=%s", (alumno_id,))
                cur.execute("SELECT retardos FROM alumnos WHERE id=%s", (alumno_id,))
                r = int(cur.fetchone()[0] or 0)
                if r > 0 and r % UMBRAL_FALTAS == 0:
                    cur.execute("UPDATE alumnos SET faltas = faltas + 1 WHERE id=%s", (alumno_id,))
            else:
                cur.execute("SELECT retardos FROM alumnos WHERE id=%s", (alumno_id,))
                r_antes = int(cur.fetchone()[0] or 0)
                if r_antes > 0:
                    if r_antes % UMBRAL_FALTAS == 0:
                        cur.execute("UPDATE alumnos SET faltas = IF(faltas > 0, faltas - 1, 0) WHERE id=%s", (alumno_id,))
                    cur.execute("UPDATE alumnos SET retardos = IF(retardos > 0, retardos - 1, 0) WHERE id=%s", (alumno_id,))
        elif estado_nuevo == "Falta":
            if signo == 1:
                cur.execute("UPDATE alumnos SET faltas = faltas + 1 WHERE id=%s", (alumno_id,))
            else:
                cur.execute("UPDATE alumnos SET faltas = IF(faltas > 0, faltas - 1, 0) WHERE id=%s", (alumno_id,))

    def _marcar_asistencia_rapida(self, alumno_id, nombre_alumno, grupo_alumno, codigo_boton):
        """Registra o actualiza con un clic: A=Presente, F=Falta, R=Retardo, J=Justificante."""
        mapa_estados = {
            "A": "Presente",
            "F": "Falta",
            "R": "Retardo",
            "J": "Justificante",
        }
        nuevo_estado = mapa_estados[codigo_boton]
        hoy = date.today().isoformat()

        motivo_just = ""
        if codigo_boton == "J":
            datos = self.formulario_modal(
                "Justificante rápido",
                [(f"Motivo de justificante · {nombre_alumno}", "Justificante médico / familiar", None)],
            )
            if not datos:
                return
            motivo_just = datos[f"Motivo de justificante · {nombre_alumno}"]

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, estado FROM asistencias WHERE alumno_id=%s AND fecha=%s",
                (alumno_id, hoy),
            )
            existente = cur.fetchone()

            if existente:
                id_asis, estado_anterior = existente
                if estado_anterior == nuevo_estado and codigo_boton != "J":
                    return
                self._aplicar_delta_contador_alumno(cur, alumno_id, estado_anterior, -1)
                cur.execute(
                    "UPDATE asistencias SET estado=%s WHERE id=%s",
                    (nuevo_estado, id_asis),
                )
            else:
                cur.execute(
                    "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, %s)",
                    (alumno_id, hoy, nuevo_estado),
                )

            self._aplicar_delta_contador_alumno(cur, alumno_id, nuevo_estado, 1)

            if codigo_boton == "J":
                cur.execute(
                    "INSERT INTO justificantes (alumno_id, alumno, grupo, fecha, motivo, evidencia_ruta, estado) VALUES (%s, %s, %s, %s, %s, '', 'Pendiente')",
                    (alumno_id, nombre_alumno, grupo_alumno, hoy, motivo_just),
                )

            alerta_nueva = self._registrar_alerta_acumulada(cur, alumno_id)
            db.commit()
            if alerta_nueva:
                self._avisar_alerta_docente(alerta_nueva)
            self.mostrar("Asistencia")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def pagina_asistencia(self):
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        hoy = date.today().isoformat()
        alumnos = self.obtener_alumnos_docente()

        estados_hoy = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            if alumnos:
                ids = [a[0] for a in alumnos]
                ph = ",".join(["%s"] * len(ids))
                cur.execute(
                    f"SELECT alumno_id, estado FROM asistencias WHERE fecha=%s AND alumno_id IN ({ph})",
                    (hoy, *ids),
                )
                estados_hoy = {int(al_id): est for al_id, est in cur.fetchall()}
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        sec = self.seccion(self.contenido, f"Pase de lista rápido · Grupo {grupo_actual} ({hoy})")
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        box = sec.body

        if not alumnos:
            tk.Label(box, text="No hay alumnos asignados en este grupo.", bg=self.WHITE, fg=texto_legible_sobre(self.WHITE)).pack(anchor="w")
            return

        barra_sup = tk.Frame(box, bg=self.WHITE)
        barra_sup.pack(fill="x", pady=(0, 10))
        tk.Label(
            barra_sup,
            text="A = Asistencia   |   F = Falta   |   R = Retardo   |   J = Justificante",
            bg=self.BLUE_SOFT,
            fg=texto_legible_sobre(self.BLUE_SOFT),
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left")

        def marcar_todos_presentes():
            if not messagebox.askyesno("Marcar asistencia", "¿Marcar con 'A' (Asistencia) a todos los alumnos pendientes de hoy?"):
                return
            db_t = None
            cur_t = None
            try:
                db_t = self.conectar(incluir_bd=True)
                cur_t = db_t.cursor()
                for al_id, _, _, _, _ in alumnos:
                    if int(al_id) not in estados_hoy:
                        cur_t.execute(
                            "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, 'Presente')",
                            (al_id, hoy),
                        )
                db_t.commit()
                self.mostrar("Asistencia")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_t, cur_t)

        def pdf_lista_hoy(accion):
            filas_pdf = [
                (i, a[1], "Asistencia" if estados_hoy.get(int(a[0])) == "Presente" else estados_hoy.get(int(a[0]), "Sin registro"))
                for i, a in enumerate(alumnos, start=1)
            ]
            resumen = [(e, sum(1 for f in filas_pdf if f[2] == e)) for e in ("Asistencia", "Falta", "Retardo", "Justificante", "Sin registro")]
            exportar_o_imprimir_pdf(
                self, accion, "asistencia", f"Lista de asistencia · {date.today().strftime('%d/%m/%Y')}",
                ["N°", "Alumno", "Estado"], filas_pdf, "lista_asistencia",
                subtitulo=self._sub_docente("Pase de lista del día"), cabecera=self._cab_docente(),
                resumen=resumen, pesos=[6, 60, 20],
            )

        self.boton(barra_sup, "🖨 Imprimir", lambda: pdf_lista_hoy("imprimir"), self.DARK, self.TEXT_NAV).pack(side="right", padx=(6, 0))
        self.boton(barra_sup, "📄 PDF", lambda: pdf_lista_hoy("exportar"), self.LAVENDER, texto_legible_sobre(self.LAVENDER)).pack(side="right", padx=(6, 0))
        self.boton(barra_sup, "⬆ Carga masiva", self.carga_masiva_asistencia, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="right", padx=(6, 0))
        self.boton(barra_sup, "✓ Todos A", marcar_todos_presentes, self.GOLD, "#FFFFFF").pack(side="right")

        head_lista = tk.Frame(box, bg=self.NAVY, padx=12, pady=8)
        head_lista.pack(fill="x", pady=(0, 4))
        tk.Label(head_lista, text="NOMBRE DEL ALUMNO", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(head_lista, text="MARCAR (A / F / R / J)", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 8, "bold")).pack(side="right")

        botones_def = [
            ("A", "Presente", "#16A34A", "#FFFFFF"),
            ("F", "Falta", "#DC2626", "#FFFFFF"),
            ("R", "Retardo", "#EAB308", "#0F172A"),
            ("J", "Justificante", "#2563EB", "#FFFFFF"),
        ]

        for idx, (al_id, nom_al, gpo_al, ret_al, fal_al) in enumerate(alumnos, start=1):
            est_actual = estados_hoy.get(int(al_id))
            fila_bg = self.BG if idx % 2 == 1 else self.WHITE
            fila = tk.Frame(
                box,
                bg=fila_bg,
                padx=12,
                pady=7,
                highlightbackground=self.BORDER,
                highlightthickness=1,
            )
            fila.pack(fill="x", pady=(0, 4))

            info_izq = tk.Frame(fila, bg=fila_bg)
            info_izq.pack(side="left", fill="x", expand=True)

            tk.Label(
                info_izq,
                text=f"{idx}. {nom_al}",
                bg=fila_bg,
                fg=texto_legible_sobre(fila_bg),
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left")

            if est_actual:
                etq_est = "Asistencia (A)" if est_actual == "Presente" else est_actual
                tk.Label(
                    info_izq,
                    text=etq_est,
                    bg=self.LAVENDER,
                    fg=texto_legible_sobre(self.LAVENDER),
                    font=("Segoe UI", 8, "bold"),
                    padx=8,
                    pady=2,
                ).pack(side="left", padx=(10, 0))

            panel_btns = tk.Frame(fila, bg=fila_bg)
            panel_btns.pack(side="right")

            for letra, nombre_est, color_activo, fg_activo in botones_def:
                seleccionado = est_actual == nombre_est
                bg_btn = color_activo if seleccionado else (self.DARK if _color_claro_o_oscuro(fila_bg) == "claro" else "#E2E8F0")
                fg_btn = fg_activo if seleccionado else (self.TEXT_NAV if _color_claro_o_oscuro(bg_btn) == "claro" else "#0F172A")
                btn = tk.Button(
                    panel_btns,
                    text=letra,
                    command=lambda aid=int(al_id), nom=nom_al, gpo=gpo_al, cod=letra: self._marcar_asistencia_rapida(aid, nom, gpo, cod),
                    bg=bg_btn,
                    fg=fg_btn,
                    activebackground=color_activo,
                    activeforeground=fg_activo,
                    font=("Segoe UI", 9, "bold"),
                    width=3,
                    pady=4,
                    bd=0,
                    cursor="hand2",
                    relief="flat",
                    highlightthickness=2 if seleccionado else 0,
                    highlightbackground="#FFFFFF" if seleccionado else bg_btn,
                )
                btn.pack(side="left", padx=3)

        sec_hist = self.seccion(self.contenido, "Historial reciente de asistencia")
        sec_hist.pack(fill="both", padx=18, pady=6)
        rows = []
        db_h = None
        cur_h = None
        try:
            db_h = self.conectar(incluir_bd=True)
            cur_h = db_h.cursor()
            placeholders = ",".join(["%s"] * len(self.grupos)) if self.grupos else "'__NONE__'"
            cur_h.execute(
                f"""
                SELECT a.fecha, al.nombre, al.grupo, a.estado
                FROM asistencias a JOIN alumnos al ON al.id = a.alumno_id
                WHERE al.grupo IN ({placeholders})
                ORDER BY a.id DESC LIMIT 40
                """,
                tuple(self.grupos),
            )
            rows = cur_h.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db_h, cur_h)
        self.crear_tabla(sec_hist.body, ("Fecha", "Alumno", "Grupo", "Estado"), rows, {"Alumno": 180}, 6)

    def carga_masiva_asistencia(self):
        alumnos = self.obtener_alumnos_docente()
        por_id = {str(a[0]): a[0] for a in alumnos}
        por_nombre = {a[1].strip().lower(): a[0] for a in alumnos}
        estados_validos = {
            "a": "Presente",
            "presente": "Presente",
            "asistencia": "Presente",
            "r": "Retardo",
            "retardo": "Retardo",
            "f": "Falta",
            "falta": "Falta",
            "j": "Justificante",
            "justificante": "Justificante",
        }

        def procesar(filas):
            guardados = 0
            omitidos = 0
            errores = []
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                for idx, fila in enumerate(filas, start=1):
                    if len(fila) < 2 or not fila[0] or not fila[1]:
                        errores.append(f"Fila {idx}: faltan alumno/ID o estado.")
                        continue
                    clave_al = fila[0].strip()
                    alumno_id = por_id.get(clave_al) or por_nombre.get(clave_al.lower())
                    if not alumno_id:
                        errores.append(f"Fila {idx}: alumno '{clave_al}' no encontrado en tu grupo.")
                        continue
                    estado = estados_validos.get(fila[1].strip().lower())
                    if not estado:
                        errores.append(f"Fila {idx}: estado inválido '{fila[1]}' (usa A, F, R, J o Presente, Falta, Retardo).")
                        continue
                    fecha_reg = fila[2].strip() if len(fila) >= 3 and fila[2].strip() else date.today().isoformat()
                    try:
                        datetime.strptime(fecha_reg, "%Y-%m-%d")
                    except ValueError:
                        errores.append(f"Fila {idx}: fecha inválida '{fecha_reg}' (usa AAAA-MM-DD).")
                        continue

                    cur.execute("SELECT 1 FROM asistencias WHERE alumno_id=%s AND fecha=%s", (alumno_id, fecha_reg))
                    if cur.fetchone():
                        omitidos += 1
                        continue

                    cur.execute(
                        "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, %s)",
                        (alumno_id, fecha_reg, estado),
                    )
                    self._aplicar_delta_contador_alumno(cur, alumno_id, estado, 1)
                    guardados += 1
                db.commit()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e), parent=self.root)
                return None
            finally:
                cerrar_conexion(db, cur)

            msg = f"Asistencias guardadas: {guardados}\nYa registradas omitidas: {omitidos}"
            if errores:
                msg += f"\nErrores ({len(errores)}):\n" + "\n".join(errores[:8])
            messagebox.showinfo("Carga masiva de asistencia", msg)
            self.mostrar("Asistencia")
            return True

        ejemplo = [[a[1], "A", date.today().isoformat()] for a in alumnos[:2]] or [["Bruno Navarro León", "A", date.today().isoformat()]]
        abrir_modal_carga_masiva(
            self,
            "Carga masiva de asistencia",
            "Registra asistencia de varios alumnos de tu grupo (usa A, F, R, J o nombre completo).",
            ["alumno_o_id", "estado", "fecha"],
            ejemplo,
            procesar,
        )

    def pagina_justificantes(self):
        sec = self.seccion(self.contenido, "Registrar justificante con evidencia (PNG o JPG · máx. 2 MB)")
        sec.pack(fill="x", padx=18, pady=(14, 6))
        box = sec.body
        fg_main = texto_legible_sobre(self.WHITE)

        alumnos = self.obtener_alumnos_docente()
        nombres_alumnos = [a[1] for a in alumnos]
        ruta_evidencia_var = tk.StringVar(value="")

        fila_top = tk.Frame(box, bg=self.WHITE)
        fila_top.pack(fill="x", pady=(0, 8))
        fila_top.grid_columnconfigure(0, weight=1)
        fila_top.grid_columnconfigure(1, weight=2)

        tk.Label(fila_top, text="Alumno", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 8, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        combo_al = ttk.Combobox(fila_top, values=nombres_alumnos, state="readonly", font=("Segoe UI", 9))
        if nombres_alumnos:
            combo_al.set(nombres_alumnos[0])
        combo_al.grid(row=1, column=0, sticky="ew", padx=(0, 8))

        tk.Label(fila_top, text="Motivo del justificante", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 8, "bold")).grid(row=0, column=1, sticky="w")
        ent_motivo = tk.Entry(
            fila_top,
            font=("Segoe UI", 9),
            bg=self.WHITE,
            fg=fg_main,
            insertbackground=fg_main,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.BORDER,
            highlightcolor=self.PURPLE,
            bd=0,
        )
        ent_motivo.grid(row=1, column=1, sticky="ew", ipady=6)

        fila_ev = tk.Frame(box, bg=self.WHITE)
        fila_ev.pack(fill="x", pady=(0, 8))

        def seleccionar_evidencia():
            ruta = filedialog.askopenfilename(
                parent=self.root,
                title="Seleccionar imagen de evidencia (PNG o JPG, máx. 2 MB)",
                filetypes=[("Imágenes PNG y JPG", "*.png *.jpg *.jpeg")],
            )
            if not ruta:
                return
            ruta_p = Path(ruta)
            if ruta_p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                messagebox.showwarning("Formato inválido", "Solo se permiten imágenes PNG o JPG.")
                return
            if ruta_p.stat().st_size > MAX_EVIDENCIA_BYTES:
                mb = ruta_p.stat().st_size / (1024 * 1024)
                messagebox.showwarning("Límite de 2 MB excedido", f"El archivo pesa {mb:.2f} MB y el máximo permitido es 2 MB.")
                return
            ruta_evidencia_var.set(str(ruta_p))

        def limpiar_evidencia():
            ruta_evidencia_var.set("")

        self.boton(fila_ev, "📎 Subir imagen (PNG/JPG · máx 2MB)", seleccionar_evidencia, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 8))
        self.boton(fila_ev, "Quitar", limpiar_evidencia, self.BG, texto_legible_sobre(self.BG)).pack(side="left", padx=(0, 10))
        tk.Label(
            fila_ev,
            textvariable=ruta_evidencia_var,
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8),
        ).pack(side="left", fill="x", expand=True)

        def registrar_justificante():
            nombre_al = combo_al.get().strip()
            motivo_txt = ent_motivo.get().strip()
            if not nombre_al or not motivo_txt:
                messagebox.showwarning("Incompletos", "Selecciona un alumno y escribe el motivo.")
                return

            nombre_ev, datos_ev = "", None
            if ruta_evidencia_var.get().strip():
                res_ev = leer_evidencia_imagen(ruta_evidencia_var.get().strip(), parent_win=self.root)
                if res_ev is None:
                    return
                nombre_ev, datos_ev = res_ev

            grupo_al = next((a[2] for a in alumnos if a[1] == nombre_al), self.grupos[0] if self.grupos else "General")
            id_al = next((a[0] for a in alumnos if a[1] == nombre_al), None)
            db_r = None
            cur_r = None
            try:
                db_r = self.conectar(incluir_bd=True)
                cur_r = db_r.cursor()
                cur_r.execute(
                    "INSERT INTO justificantes (alumno_id, alumno, grupo, fecha, motivo, evidencia_ruta, evidencia_blob, evidencia_nombre, estado) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Pendiente')",
                    (id_al, nombre_al, grupo_al, date.today().isoformat(), motivo_txt, nombre_ev, datos_ev, nombre_ev),
                )
                db_r.commit()
                messagebox.showinfo("Enviado a Dirección", "Justificante registrado y enviado al apartado de Dirección.")
                self.mostrar("Justificantes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_r, cur_r)

        btns = tk.Frame(box, bg=self.WHITE)
        btns.pack(fill="x")
        self.boton(btns, "＋ Guardar y enviar justificante", registrar_justificante, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(btns, "⬆ Carga masiva justificantes", self.carga_masiva_justificantes, self.DARK, self.TEXT_NAV).pack(side="left")

        sec_list = self.seccion(self.contenido, "Justificantes de tu grupo")
        sec_list.pack(fill="both", padx=18, pady=6)
        rows = []
        rutas_doc = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            placeholders = ",".join(["%s"] * len(self.grupos)) if self.grupos else "'__NONE__'"
            cur.execute(
                f"SELECT j.id, COALESCE(a.nombre, j.alumno), j.grupo, j.fecha, j.motivo, j.evidencia_ruta, j.estado, j.visto_docente "
                f"FROM justificantes j LEFT JOIN alumnos a ON a.id = j.alumno_id WHERE j.grupo IN ({placeholders}) ORDER BY j.id DESC",
                tuple(self.grupos),
            )
            for jid, jal, jgrp, jfch, jmot, jev, jest, jvisto in cur.fetchall():
                rutas_doc[str(jid)] = jev or ""
                est_txt = jest
                if not int(jvisto or 0):
                    est_txt = f"● {jest} (nuevo)"
                rows.append((jid, jal, jgrp, jfch, jmot, os.path.basename(jev) if jev else "Sin imagen", est_txt))
            if self.grupos:
                cur.execute(
                    f"UPDATE justificantes SET visto_docente=1 WHERE grupo IN ({placeholders}) AND visto_docente=0",
                    tuple(self.grupos),
                )
                db.commit()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        jtable_doc = self.crear_tabla(
            sec_list.body,
            ("ID", "Alumno", "Grupo", "Fecha", "Motivo", "Evidencia", "Estado"),
            rows,
            {"Alumno": 140, "Motivo": 170, "Evidencia": 140, "Estado": 130},
            6,
        )
        _verde, _rojo, _amar = ("#4ADE80", "#F87171", "#FACC15") if self.modo_oscuro else ("#15803D", "#B91C1C", "#854D0E")
        jtable_doc.tag_configure("validado", foreground=_verde, font=("Segoe UI", 9, "bold"))
        jtable_doc.tag_configure("rechazado", foreground=_rojo, font=("Segoe UI", 9, "bold"))
        jtable_doc.tag_configure("pendiente", foreground=_amar, font=("Segoe UI", 9, "bold"))
        n_val = n_rech = n_pend = 0
        for item in jtable_doc.get_children():
            est = str(jtable_doc.item(item, "values")[6])
            if "Validado" in est:
                jtable_doc.item(item, tags=("validado",)); n_val += 1
            elif "Rechazado" in est:
                jtable_doc.item(item, tags=("rechazado",)); n_rech += 1
            elif "Pendiente" in est:
                jtable_doc.item(item, tags=("pendiente",)); n_pend += 1
        tk.Label(
            sec_list.body,
            text=f"Pendientes: {n_pend}   ·   Validados: {n_val}   ·   Rechazados: {n_rech}",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(6, 0))

        def ver_ev_doc():
            if not jtable_doc.selection():
                messagebox.showwarning("Selecciona", "Selecciona un justificante.")
                return
            jid = str(jtable_doc.item(jtable_doc.selection()[0], "values")[0])
            abrir_visor_evidencia(self.root, ruta_evidencia_para_ver(jid, rutas_doc.get(jid, "")))

        barra_jd = tk.Frame(sec_list.body, bg=self.WHITE)
        barra_jd.pack(fill="x", pady=(8, 0))
        self.boton(barra_jd, "Ver evidencia adjunta", ver_ev_doc, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, barra_jd, jtable_doc, "justificantes", "Justificantes del grupo", "justificantes_grupo",
            subtitulo=lambda: self._sub_docente("Justificantes recibidos"), cabecera=self._cab_docente,
            pesos=[24, 8, 12, 30, 16, 12],
        )

    def carga_masiva_justificantes(self):
        alumnos = self.obtener_alumnos_docente()
        grupo_por_alumno = {a[1].strip().lower(): a[2] for a in alumnos}
        id_por_alumno = {a[1].strip().lower(): a[0] for a in alumnos}
        grupo_defecto = self.grupos[0] if self.grupos else "General"

        def procesar(filas):
            insertados = 0
            errores = []
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                for idx, fila in enumerate(filas, start=1):
                    if len(fila) < 2 or not fila[0] or not fila[1]:
                        errores.append(f"Fila {idx}: faltan alumno o motivo.")
                        continue
                    nombre_al = fila[0]
                    motivo = fila[1]
                    fecha_reg = fila[2] if len(fila) >= 3 and fila[2] else date.today().isoformat()
                    try:
                        fecha_reg = datetime.strptime(str(fecha_reg).strip(), "%Y-%m-%d").date().isoformat()
                    except ValueError:
                        errores.append(f"Fila {idx}: fecha inválida '{fecha_reg}' (usa AAAA-MM-DD).")
                        continue
                    estado = fila[3] if len(fila) >= 4 and fila[3] else "Pendiente"
                    grupo_al = grupo_por_alumno.get(nombre_al.lower(), grupo_defecto)
                    cur.execute(
                        "INSERT INTO justificantes (alumno_id, alumno, grupo, fecha, motivo, evidencia_ruta, estado) VALUES (%s, %s, %s, %s, %s, '', %s)",
                        (id_por_alumno.get(nombre_al.lower()), nombre_al, grupo_al, fecha_reg, motivo, estado),
                    )
                    insertados += 1
                db.commit()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e), parent=self.root)
                return None
            finally:
                cerrar_conexion(db, cur)

            msg = f"Justificantes importados: {insertados}"
            if errores:
                msg += f"\nErrores ({len(errores)}):\n" + "\n".join(errores[:8])
            messagebox.showinfo("Carga masiva de justificantes", msg)
            self.mostrar("Justificantes")
            return True

        ejemplo_nombre = alumnos[0][1] if alumnos else "Bruno Navarro León"
        abrir_modal_carga_masiva(
            self,
            "Carga masiva de justificantes",
            "Registra varios justificantes en lote.",
            ["alumno", "motivo", "fecha", "estado"],
            [[ejemplo_nombre, "Cita médica", date.today().isoformat(), "Pendiente"]],
            procesar,
        )

    def pagina_comunicados_docente(self):
        rows = []
        ultimo_visto = 0
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT ultimo_id FROM lecturas_docente WHERE usuario=%s AND clave='comunicados'", (self.usuario_login,))
            fila_l = cur.fetchone()
            ultimo_visto = int(fila_l[0]) if fila_l else 0
            cur.execute("SELECT id, fecha, titulo, mensaje FROM comunicados ORDER BY id DESC")
            rows = cur.fetchall()
            if rows:
                cur.execute(
                    "INSERT INTO lecturas_docente (usuario, clave, ultimo_id) VALUES (%s, 'comunicados', %s) "
                    "ON DUPLICATE KEY UPDATE ultimo_id=VALUES(ultimo_id)",
                    (self.usuario_login, max(int(r[0]) for r in rows)),
                )
                db.commit()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)
        nuevos = sum(1 for r in rows if int(r[0]) > ultimo_visto)

        sec = self.seccion(self.contenido, f"Comunicados Oficiales de Dirección ({len(rows)} · {nuevos} nuevos)")
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 14))
        tk.Label(
            sec.body,
            text="Avisos y comunicados emitidos por la Dirección escolar. Selecciona uno para leerlo completo.",
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(0, 8))

        filas_vista = [
            (r[0], r[1], ("● NUEVO · " if int(r[0]) > ultimo_visto else "") + str(r[2]), r[3])
            for r in rows
        ]
        tabla = self.crear_tabla(
            sec.body,
            ("ID", "Fecha", "Título", "Mensaje"),
            filas_vista,
            {"Título": 200, "Mensaje": 320},
            8,
        )
        tabla.tag_configure("nuevo", font=("Segoe UI", 9, "bold"), foreground=self.TEAL)
        for item, r in zip(tabla.get_children(), rows):
            if int(r[0]) > ultimo_visto:
                tabla.item(item, tags=("nuevo",))
        completos = {str(r[0]): r for r in rows}

        def ver_comunicado(event=None):
            if not tabla.selection():
                messagebox.showwarning("Selecciona", "Selecciona un comunicado.")
                return
            fila = completos.get(str(tabla.item(tabla.selection()[0], "values")[0]))
            if not fila:
                return
            _, fecha, titulo, mensaje = fila
            win = tk.Toplevel(self.root)
            win.title("Comunicado oficial")
            win.configure(bg=self.WHITE)
            win.geometry("520x340")
            win.transient(self.root)
            fg = texto_legible_sobre(self.WHITE)
            tk.Label(win, text=titulo, bg=self.WHITE, fg=fg, font=("Segoe UI", 12, "bold"), wraplength=480, justify="left").pack(anchor="w", padx=16, pady=(16, 2))
            tk.Label(win, text=f"Dirección escolar   ·   Fecha: {fecha}", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(0, 10))
            tk.Label(win, text=mensaje, bg=self.WHITE, fg=fg, font=("Segoe UI", 10), wraplength=480, justify="left").pack(anchor="w", padx=16)
            self.boton(win, "Cerrar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="bottom", anchor="e", padx=16, pady=14)

        tabla.bind("<Double-1>", ver_comunicado)
        barra = tk.Frame(sec.body, bg=self.WHITE)
        barra.pack(fill="x", pady=(8, 0))
        self.boton(barra, "Ver comunicado completo", ver_comunicado, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, barra, tabla, "comunicados", "Comunicados oficiales de Dirección", "comunicados",
            subtitulo="Avisos y comunicados emitidos por la Dirección escolar", cabecera=self._cab_docente,
            pesos=[12, 28, 60],
        )

    def _conteos_insignias(self):
        cuentas = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT ultimo_id FROM lecturas_docente WHERE usuario=%s AND clave='comunicados'", (self.usuario_login,))
            fila_l = cur.fetchone()
            ultimo = int(fila_l[0]) if fila_l else 0
            cur.execute("SELECT COUNT(*) FROM comunicados WHERE id > %s", (ultimo,))
            cuentas["Comunicados Oficiales"] = int(cur.fetchone()[0] or 0)
            cur.execute(
                "SELECT COUNT(*) FROM mensajes_docente WHERE docente=%s AND estado='Respondido' AND visto_docente=0",
                (self.docente_nombre,),
            )
            cuentas["Mensajes a Dirección"] = int(cur.fetchone()[0] or 0)
            if self.grupos:
                ph = ",".join(["%s"] * len(self.grupos))
                cur.execute(
                    f"SELECT COUNT(*) FROM justificantes WHERE grupo IN ({ph}) AND visto_docente=0",
                    tuple(self.grupos),
                )
                cuentas["Justificantes"] = int(cur.fetchone()[0] or 0)
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)
        return cuentas

    def pagina_mensajes(self):
        sec = self.seccion(self.contenido, "Mensajes y Solicitudes a Dirección")
        sec.pack(fill="x", padx=18, pady=(14, 6))

        def enviar_mensaje():
            datos = self.formulario_modal(
                "Nuevo Mensaje",
                [
                    ("Asunto", "", None),
                    ("Mensaje", "", None),
                ],
            )
            if not datos:
                return
            db_m = None
            cur_m = None
            try:
                db_m = self.conectar(incluir_bd=True)
                cur_m = db_m.cursor()
                cur_m.execute(
                    "INSERT INTO mensajes_docente (docente, fecha, asunto, mensaje, estado) VALUES (%s, %s, %s, %s, 'Enviado')",
                    (self.docente_nombre, date.today().isoformat(), datos["Asunto"], datos["Mensaje"]),
                )
                db_m.commit()
                messagebox.showinfo("Enviado", "Mensaje enviado a la dirección correctamente.")
                self.mostrar("Mensajes a Dirección")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_m, cur_m)

        self.boton(sec.body, "＋ Enviar mensaje a dirección", enviar_mensaje, self.GOLD, "#FFFFFF").pack(anchor="w")

        sec_list = self.seccion(self.contenido, "Historial de Mensajes Enviados")
        sec_list.pack(fill="both", padx=18, pady=6)
        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, fecha, asunto, mensaje, estado, respuesta, fecha_respuesta, visto_docente "
                "FROM mensajes_docente WHERE docente=%s ORDER BY id DESC",
                (self.docente_nombre,),
            )
            rows = cur.fetchall()
            cur.execute(
                "UPDATE mensajes_docente SET visto_docente=1 WHERE docente=%s AND estado='Respondido' AND visto_docente=0",
                (self.docente_nombre,),
            )
            db.commit()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        if not rows:
            tk.Label(
                sec_list.body,
                text="Aún no has enviado mensajes a Dirección.",
                bg=self.WHITE,
                fg=self.MUTED,
                font=("Segoe UI", 9),
            ).pack(anchor="w")
            return

        def _estado_vista(r):
            est, visto = r[4], int(r[7] or 0)
            if est == "Respondido":
                return "● Respondido (nueva respuesta)" if not visto else "Respondido"
            return "Leído" if est == "Leído" else "Enviado"

        filas_vista = [(r[0], r[1], r[2], r[3], _estado_vista(r)) for r in rows]
        tabla = self.crear_tabla(
            sec_list.body,
            ("ID", "Fecha", "Asunto", "Mensaje", "Estado"),
            filas_vista,
            {"Asunto": 160, "Mensaje": 260, "Estado": 170},
            6,
        )
        tabla.tag_configure("nuevo", font=("Segoe UI", 9, "bold"), foreground=self.TEAL)
        for item, r in zip(tabla.get_children(), rows):
            if r[4] == "Respondido" and not int(r[7] or 0):
                tabla.item(item, tags=("nuevo",))
        completos = {str(r[0]): r for r in rows}

        def ver_respuesta():
            if not tabla.selection():
                messagebox.showwarning("Selecciona", "Selecciona un mensaje.")
                return
            fila = completos.get(str(tabla.item(tabla.selection()[0], "values")[0]))
            if not fila:
                return
            _, fecha, asunto, mensaje, estado, respuesta, fecha_resp, _v = fila
            win = tk.Toplevel(self.root)
            win.title("Mensaje y respuesta")
            win.configure(bg=self.WHITE)
            win.geometry("540x400")
            win.transient(self.root)
            fg = texto_legible_sobre(self.WHITE)
            tk.Label(win, text=asunto, bg=self.WHITE, fg=fg, font=("Segoe UI", 12, "bold"), wraplength=500, justify="left").pack(anchor="w", padx=16, pady=(16, 2))
            tk.Label(win, text=f"Enviado: {fecha}   ·   Estado: {estado}", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(0, 10))
            tk.Label(win, text=mensaje, bg=self.WHITE, fg=fg, font=("Segoe UI", 10), wraplength=500, justify="left").pack(anchor="w", padx=16)
            tk.Label(win, text=f"Respuesta de Dirección{f' ({fecha_resp})' if fecha_resp else ''}:", bg=self.WHITE, fg=self.TEAL, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
            tk.Label(
                win,
                text=respuesta if respuesta else "Aún sin respuesta de la Dirección.",
                bg=self.WHITE,
                fg=fg if respuesta else self.MUTED,
                font=("Segoe UI", 10),
                wraplength=500,
                justify="left",
            ).pack(anchor="w", padx=16)
            self.boton(win, "Cerrar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="bottom", anchor="e", padx=16, pady=14)

        tabla.bind("<Double-1>", lambda e: ver_respuesta())
        barra_msg = tk.Frame(sec_list.body, bg=self.WHITE)
        barra_msg.pack(fill="x", pady=(8, 0))
        self.boton(barra_msg, "Ver mensaje y respuesta", ver_respuesta, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, barra_msg, tabla, "mensajes", "Mensajes enviados a Dirección", "mensajes_direccion",
            subtitulo=lambda: self._sub_docente("Historial de mensajes"), cabecera=self._cab_docente,
            pesos=[12, 22, 46, 16],
        )

    def _cambiar_mes_calendario_doc(self, delta):
        hoy = date.today()
        mes = getattr(self, "cal_mes_doc", hoy.month) + delta
        anio = getattr(self, "cal_anio_doc", hoy.year)
        if mes < 1:
            mes, anio = 12, anio - 1
        elif mes > 12:
            mes, anio = 1, anio + 1
        self.cal_mes_doc, self.cal_anio_doc = mes, anio
        self.mostrar("Calendario de Actividades")

    def _detalle_dia_calendario_doc(self, fecha_iso, eventos):
        win = tk.Toplevel(self.root)
        win.title(f"Eventos del {fecha_iso}")
        win.configure(bg=self.WHITE)
        win.geometry("420x300")
        win.transient(self.root)
        fg = texto_legible_sobre(self.WHITE)
        tk.Label(win, text=f"Eventos del {fecha_iso}", bg=self.WHITE, fg=fg, font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=16, pady=(16, 8))
        if eventos:
            for hora, titulo in eventos:
                fila = tk.Frame(win, bg=self.GREEN_SOFT, padx=10, pady=6)
                fila.pack(fill="x", padx=16, pady=3)
                tk.Label(fila, text=hora, bg=self.GREEN_SOFT, fg=texto_legible_sobre(self.GREEN_SOFT), font=("Segoe UI", 9, "bold"), width=7, anchor="w").pack(side="left")
                tk.Label(fila, text=titulo, bg=self.GREEN_SOFT, fg=texto_legible_sobre(self.GREEN_SOFT), font=("Segoe UI", 10), wraplength=300, justify="left", anchor="w").pack(side="left", fill="x", expand=True)
        else:
            tk.Label(win, text="No hay eventos registrados este día.", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 10)).pack(anchor="w", padx=16)
        self.boton(win, "Cerrar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="bottom", anchor="e", padx=16, pady=14)

    def pagina_calendario_docente(self):
        hoy = date.today()
        anio = getattr(self, "cal_anio_doc", hoy.year)
        mes = getattr(self, "cal_mes_doc", hoy.month)
        self.cal_anio_doc, self.cal_mes_doc = anio, mes
        prefijo = f"{anio:04d}-{mes:02d}-"
        eventos_mes = []
        proximos = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            ultimo_dia_mes = calendar.monthrange(anio, mes)[1]
            cur.execute(
                "SELECT fecha, hora, titulo FROM eventos WHERE fecha BETWEEN %s AND %s ORDER BY fecha, hora",
                (f"{anio:04d}-{mes:02d}-01", f"{anio:04d}-{mes:02d}-{ultimo_dia_mes:02d}"),
            )
            eventos_mes = cur.fetchall()
            cur.execute("SELECT fecha, hora, titulo FROM eventos WHERE fecha >= %s ORDER BY fecha, hora LIMIT 8", (hoy.isoformat(),))
            proximos = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        eventos_por_fecha = {}
        for f_ev, h_ev, t_ev in eventos_mes:
            eventos_por_fecha.setdefault(str(f_ev)[:10], []).append((str(h_ev or "08:00"), str(t_ev)))

        nombre_mes = MESES_ES[mes] if 1 <= mes <= 12 else str(mes)
        sec = self.seccion(self.contenido, "Calendario de Actividades")
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        box = sec.body

        barra = tk.Frame(box, bg=self.WHITE)
        barra.pack(fill="x", pady=(0, 10))
        self.boton(barra, "◀ Mes anterior", lambda: self._cambiar_mes_calendario_doc(-1), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(barra, "Mes siguiente ▶", lambda: self._cambiar_mes_calendario_doc(1), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(
            barra, "Hoy",
            lambda: (setattr(self, "cal_anio_doc", hoy.year), setattr(self, "cal_mes_doc", hoy.month), self.mostrar("Calendario de Actividades")),
            self.LAVENDER, texto_legible_sobre(self.LAVENDER),
        ).pack(side="left", padx=(0, 12))
        tk.Label(
            barra, text=f"{nombre_mes} {anio}", bg=self.WHITE,
            fg=self.PURPLE if _color_claro_o_oscuro(self.WHITE) == "oscuro" else self.TEAL,
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left")
        tk.Label(barra, text="Solo consulta · haz clic en un día para ver sus eventos", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8)).pack(side="right")

        def pdf_calendario(accion):
            filas_cal = [(str(f)[:10], str(h or "08:00"), str(t)) for f, h, t in eventos_mes]
            exportar_o_imprimir_pdf(
                self, accion, "calendario", f"Calendario de actividades · {nombre_mes} {anio}",
                ["Fecha", "Hora", "Actividad"], filas_cal, f"calendario_{anio}_{mes:02d}",
                subtitulo=f"Actividades escolares de {nombre_mes} {anio}", cabecera=self._cab_docente(),
                pesos=[16, 10, 74],
            )

        barra_pdf = tk.Frame(box, bg=self.WHITE)
        barra_pdf.pack(fill="x", pady=(0, 8))
        self.boton(barra_pdf, "📄 Exportar mes (PDF)", lambda: pdf_calendario("exportar"), self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        self.boton(barra_pdf, "🖨 Imprimir mes", lambda: pdf_calendario("imprimir"), self.DARK, self.TEXT_NAV).pack(side="left")

        grid_cal = tk.Frame(box, bg=self.BORDER, padx=1, pady=1)
        grid_cal.pack(fill="both", expand=True)
        for col_idx, dia_nom in enumerate(DIAS_ES):
            grid_cal.grid_columnconfigure(col_idx, weight=1, uniform="cal_cols_doc")
            tk.Label(grid_cal, text=dia_nom, bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 9, "bold"), pady=8).grid(
                row=0, column=col_idx, sticky="nsew", padx=1, pady=1
            )

        semanas = calendar.Calendar(firstweekday=0).monthdayscalendar(anio, mes)
        for row_idx, semana in enumerate(semanas, start=1):
            grid_cal.grid_rowconfigure(row_idx, weight=1, uniform="cal_rows_doc")
            for col_idx, dia_num in enumerate(semana):
                if dia_num == 0:
                    celda = tk.Frame(grid_cal, bg=self.BG, height=95)
                    celda.grid(row=row_idx, column=col_idx, sticky="nsew", padx=1, pady=1)
                    celda.pack_propagate(False)
                    continue
                fecha_iso = f"{anio:04d}-{mes:02d}-{dia_num:02d}"
                evs_dia = eventos_por_fecha.get(fecha_iso, [])
                es_hoy = dia_num == hoy.day and mes == hoy.month and anio == hoy.year
                bg_celda = self.BLUE_SOFT if es_hoy else (self.GREEN_SOFT if evs_dia else self.WHITE)
                fg_celda = texto_legible_sobre(bg_celda)
                celda = tk.Frame(grid_cal, bg=bg_celda, height=95, cursor="hand2")
                celda.grid(row=row_idx, column=col_idx, sticky="nsew", padx=1, pady=1)
                celda.pack_propagate(False)

                top_celda = tk.Frame(celda, bg=bg_celda, padx=8, pady=6)
                top_celda.pack(fill="x")
                lbl_dia = tk.Label(top_celda, text=f"{dia_num} · Hoy" if es_hoy else str(dia_num), bg=bg_celda, fg=fg_celda, font=("Segoe UI", 10, "bold"))
                lbl_dia.pack(side="left")
                widgets_clic = [celda, top_celda, lbl_dia]
                if evs_dia:
                    badge = tk.Label(top_celda, text=f"● {len(evs_dia)}", bg=bg_celda, fg=self.GOLD, font=("Segoe UI", 8, "bold"))
                    badge.pack(side="right")
                    widgets_clic.append(badge)
                    resumen = "\n".join(f"{h} · {tt}" for h, tt in evs_dia[:2]) + (f"\n+{len(evs_dia) - 2} más" if len(evs_dia) > 2 else "")
                    lbl_ev = tk.Label(celda, text=resumen, bg=bg_celda, fg=fg_celda, font=("Segoe UI", 8, "bold"), anchor="nw", justify="left", wraplength=150, padx=8)
                    lbl_ev.pack(fill="x", anchor="w")
                    widgets_clic.append(lbl_ev)
                for w_c in widgets_clic:
                    w_c.bind("<Button-1>", lambda e, f=fecha_iso, ev=evs_dia: self._detalle_dia_calendario_doc(f, ev))

        sec_p = self.seccion(self.contenido, "Próximos eventos")
        sec_p.pack(fill="x", padx=18, pady=6)
        if proximos:
            self.crear_tabla(sec_p.body, ("Fecha", "Hora", "Evento"), proximos, {"Evento": 340}, 5)
        else:
            tk.Label(sec_p.body, text="No hay eventos próximos.", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9)).pack(anchor="w")

    def _registrar_alerta_acumulada(self, cur, alumno_id):
        """Si el alumno ya acumula faltas o retardos en el umbral de alerta, deja un aviso para Dirección
        (solo cuando sus conteos cambiaron desde el último aviso, para no repetir). Usa el cursor
        de la misma transacción. Devuelve (nombre, tipo, retardos, faltas) o None."""
        cur.execute("SELECT nombre, grupo, retardos, faltas FROM alumnos WHERE id=%s", (alumno_id,))
        fila = cur.fetchone()
        if not fila:
            return None
        nombre, grupo, ret, fal = fila[0], fila[1], int(fila[2] or 0), int(fila[3] or 0)
        if fal < UMBRAL_FALTAS and ret < UMBRAL_FALTAS:
            return None
        cur.execute(
            "SELECT retardos, faltas FROM alertas_asistencia WHERE alumno_id=%s ORDER BY id DESC LIMIT 1",
            (alumno_id,),
        )
        previa = cur.fetchone()
        if previa and int(previa[0]) == ret and int(previa[1]) == fal:
            return None
        tipo = "Faltas" if fal >= UMBRAL_FALTAS else "Retardos"
        cur.execute(
            "INSERT INTO alertas_asistencia (fecha_hora, docente, alumno_id, alumno, grupo, tipo, retardos, faltas, visto_direccion) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0)",
            (datetime.now().strftime("%Y-%m-%d %H:%M"), self.docente_nombre, alumno_id, nombre, grupo, tipo, ret, fal),
        )
        return nombre, tipo, ret, fal

    def _avisar_alerta_docente(self, info):
        nombre, tipo, ret, fal = info
        messagebox.showwarning(
            "Alerta de asistencia",
            f"⚠ {nombre} ya acumula {fal} falta(s) y {ret} retardo(s) ({tipo}).\n\n"
            "La alerta fue enviada a la Dirección.",
        )

    def _corregir_asistencia_fecha(self, alumno_id, fecha, codigo):
        mapa = {"A": "Presente", "F": "Falta", "R": "Retardo", "J": "Justificante"}
        nuevo = mapa[codigo]
        if fecha > date.today().isoformat():
            messagebox.showwarning("Fecha futura", "No se puede registrar asistencia en una fecha futura.")
            return
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id, estado FROM asistencias WHERE alumno_id=%s AND fecha=%s", (alumno_id, fecha))
            existente = cur.fetchone()
            if existente:
                id_asis, anterior = existente
                if anterior == nuevo:
                    return
                self._aplicar_delta_contador_alumno(cur, alumno_id, anterior, -1)
                cur.execute("UPDATE asistencias SET estado=%s WHERE id=%s", (nuevo, id_asis))
            else:
                cur.execute("INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, %s)", (alumno_id, fecha, nuevo))
            self._aplicar_delta_contador_alumno(cur, alumno_id, nuevo, 1)
            alerta_nueva = self._registrar_alerta_acumulada(cur, alumno_id)
            db.commit()
            if alerta_nueva:
                self._avisar_alerta_docente(alerta_nueva)
            self.mostrar("Historial de Asistencia")
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

    def pagina_historial_asistencia(self):
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        try:
            fecha_dt = date.fromisoformat(getattr(self, "hist_fecha", date.today().isoformat()))
        except ValueError:
            fecha_dt = date.today()
        fecha = fecha_dt.isoformat()
        self.hist_fecha = fecha
        alumnos = self.obtener_alumnos_docente()
        estados = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            if alumnos:
                ids = [a[0] for a in alumnos]
                ph = ",".join(["%s"] * len(ids))
                cur.execute(f"SELECT alumno_id, estado FROM asistencias WHERE fecha=%s AND alumno_id IN ({ph})", (fecha, *ids))
                estados = {int(i): e for i, e in cur.fetchall()}
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        fg = texto_legible_sobre(self.WHITE)
        sec = self.seccion(self.contenido, f"Asistencia del {fecha} · Grupo {grupo_actual}")
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        barra = tk.Frame(sec.body, bg=self.WHITE)
        barra.pack(fill="x", pady=(0, 8))

        def ir_a(nueva):
            self.hist_fecha = nueva.isoformat()
            self.mostrar("Historial de Asistencia")

        self.boton(barra, "◀ Día anterior", lambda: ir_a(fecha_dt - timedelta(days=1)), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(barra, "Día siguiente ▶", lambda: ir_a(fecha_dt + timedelta(days=1)), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 10))
        tk.Label(barra, text="Fecha (AAAA-MM-DD):", bg=self.WHITE, fg=fg, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 4))
        ent_f = tk.Entry(barra, width=12, font=("Segoe UI", 9), bg=self.WHITE, fg=fg, insertbackground=fg, relief="flat", highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE)
        ent_f.insert(0, fecha)
        ent_f.pack(side="left", padx=(0, 6), ipady=3)

        def ir_fecha(event=None):
            try:
                ir_a(date.fromisoformat(ent_f.get().strip()))
            except ValueError:
                messagebox.showwarning("Fecha inválida", "Escribe la fecha como AAAA-MM-DD.")

        ent_f.bind("<Return>", ir_fecha)
        self.boton(barra, "Ir", ir_fecha, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        self.boton(barra, "Hoy", lambda: ir_a(date.today()), self.BG, texto_legible_sobre(self.BG)).pack(side="left")
        self.boton(barra, "📄 Reporte mensual (PDF)", lambda: self.exportar_reporte_grupo("exportar"), self.GOLD, "#FFFFFF").pack(side="right")

        if not alumnos:
            tk.Label(sec.body, text="No hay alumnos asignados en este grupo.", bg=self.WHITE, fg=self.MUTED).pack(anchor="w")
            return

        filas = [(a[0], a[1], estados.get(int(a[0]), "Sin registro")) for a in alumnos]

        # Botones de corrección ARRIBA de la tabla para que siempre estén a la vista
        tk.Label(sec.body, text="Selecciona un alumno de la tabla y corrige su registro en esta fecha:", bg=self.WHITE, fg=fg, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 4))
        fila_btn = tk.Frame(sec.body, bg=self.WHITE)
        fila_btn.pack(fill="x", pady=(0, 8))

        # La tabla muestra todos los alumnos; la página completa se desplaza hacia abajo
        tabla = self.crear_tabla(sec.body, ("ID", "Alumno", "Estado"), filas, {"Alumno": 260, "Estado": 140}, max(5, min(len(filas), 60)))
        tabla.tag_configure("falta", background=self.RED_SOFT, foreground=texto_legible_sobre(self.RED_SOFT))
        tabla.tag_configure("retardo", background=self.YELLOW_SOFT, foreground=texto_legible_sobre(self.YELLOW_SOFT))
        for item in tabla.get_children():
            est = tabla.item(item, "values")[2]
            if est == "Falta":
                tabla.item(item, tags=("falta",))
            elif est == "Retardo":
                tabla.item(item, tags=("retardo",))
        aplicar_borde_alerta_tabla(tabla, self.modo_oscuro, self.RED, col_estado=2)

        def corregir(codigo):
            if not tabla.selection():
                messagebox.showwarning("Selecciona", "Selecciona un alumno de la tabla.")
                return
            aid = int(tabla.item(tabla.selection()[0], "values")[0])
            self._corregir_asistencia_fecha(aid, fecha, codigo)

        for letra, texto_b, bg_b, fg_b in [
            ("A", "A · Asistencia", "#16A34A", "#FFFFFF"),
            ("F", "F · Falta", "#DC2626", "#FFFFFF"),
            ("R", "R · Retardo", "#EAB308", "#0F172A"),
            ("J", "J · Justificante", "#2563EB", "#FFFFFF"),
        ]:
            self.boton(fila_btn, texto_b, lambda c=letra: corregir(c), bg_b, fg_b).pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, fila_btn, tabla, "asistencia", f"Asistencia del {fecha}", f"asistencia_{fecha}",
            subtitulo=lambda: self._sub_docente(f"Registro de asistencia del {fecha}"), cabecera=self._cab_docente,
            side="right", pesos=[70, 20],
        )

    def exportar_reporte_grupo(self, accion="exportar"):
        mes_defecto = date.today().strftime("%Y-%m")
        datos = self.formulario_modal("Reporte mensual del grupo", [("Mes del reporte (AAAA-MM)", mes_defecto, None)])
        if not datos:
            return
        mes = list(datos.values())[0].strip()
        try:
            dt_mes = datetime.strptime(mes + "-01", "%Y-%m-%d")
        except ValueError:
            messagebox.showwarning("Mes inválido", "Escribe el mes como AAAA-MM, por ejemplo 2026-12.")
            return
        alumnos = self.obtener_alumnos_docente()
        if not alumnos:
            messagebox.showinfo("Sin datos", "No hay alumnos en tu grupo.")
            return
        grupo_actual = self.grupos[0] if self.grupos else "Grupo"
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            filas = []
            f_ini = dt_mes.strftime("%Y-%m-01")
            f_fin = dt_mes.replace(day=calendar.monthrange(dt_mes.year, dt_mes.month)[1]).strftime("%Y-%m-%d")
            for aid, nombre, grupo, ret_acum, fal_acum in alumnos:
                cur.execute(
                    "SELECT estado, COUNT(*) FROM asistencias WHERE alumno_id=%s AND fecha BETWEEN %s AND %s GROUP BY estado",
                    (aid, f_ini, f_fin),
                )
                c = {e: int(n) for e, n in cur.fetchall()}
                filas.append([
                    nombre,
                    c.get("Presente", 0), c.get("Retardo", 0), c.get("Falta", 0), c.get("Justificante", 0),
                    sum(c.values()), ret_acum, fal_acum,
                ])
        except MySQLError as e:
            messagebox.showerror("Error", str(e))
            return
        finally:
            cerrar_conexion(db, cur)
        nombre_mes = f"{MESES_ES[dt_mes.month]} {dt_mes.year}"
        resumen = [(t, sum(r[i] for r in filas)) for t, i in
                   (("Asistencias", 1), ("Retardos", 2), ("Faltas", 3), ("Justificantes", 4))]
        exportar_o_imprimir_pdf(
            self, accion, "asistencia", f"Reporte mensual de asistencia · {nombre_mes}",
            ["Alumno", "Asistencias", "Retardos", "Faltas", "Justificantes", "Días registrados", "Retardos acum.", "Faltas acum."],
            filas, f"reporte_{str(grupo_actual).replace(' ', '_').replace('°', '')}_{mes}",
            subtitulo=self._sub_docente(f"Resumen de asistencia de {nombre_mes}"),
            cabecera=self._cab_docente() + [("Periodo", nombre_mes), ("Alumnos", len(filas))],
            resumen=resumen, pesos=[34, 10, 9, 8, 11, 11, 10, 9],
        )

    def pagina_reportar_incidencia(self):
        sec = self.seccion(self.contenido, "Reportar incidencia")
        sec.pack(fill="x", padx=18, pady=(14, 6))
        box = sec.body
        alumnos = self.obtener_alumnos_docente()
        if not alumnos:
            tk.Label(box, text="No hay alumnos.", bg=self.WHITE, fg=texto_legible_sobre(self.WHITE)).pack(anchor="w")
            return
        opts = {f"{a[1]} ({a[2]}) · ID {a[0]}": a[0] for a in alumnos}
        todas = list(opts)
        alumno_var = tk.StringVar(value=todas[0])
        fg_l = texto_legible_sobre(self.WHITE)

        tk.Label(box, text="🔍 Buscar alumno (escribe nombre, apellido o ID)", bg=self.WHITE, fg=fg_l, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        var_busq = tk.StringVar()
        ent_busq = tk.Entry(
            box, textvariable=var_busq, font=("Segoe UI", 9), bg=self.WHITE, fg=fg_l, insertbackground=fg_l,
            relief="flat", highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE, bd=0,
        )
        ent_busq.pack(fill="x", ipady=5, pady=(2, 2))
        lbl_res = tk.Label(box, text=f"{len(todas)} alumno(s)", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8))
        lbl_res.pack(anchor="w")

        tk.Label(box, text="Alumno", bg=self.WHITE, fg=fg_l, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(6, 0))
        combo_al = ttk.Combobox(box, textvariable=alumno_var, values=todas, state="readonly")
        combo_al.pack(fill="x", pady=(2, 8))

        def filtrar(*_args):
            q = _sin_acentos(var_busq.get()).casefold().strip()
            vals = [t for t in todas if q in _sin_acentos(t).casefold()] if q else todas
            combo_al["values"] = vals
            if vals:
                if alumno_var.get() not in vals:
                    alumno_var.set(vals[0])
                lbl_res.configure(text=f"{len(vals)} coincidencia(s)" if q else f"{len(todas)} alumno(s)", fg=self.MUTED)
            else:
                alumno_var.set("")
                lbl_res.configure(text="Sin coincidencias", fg=self.RED)

        var_busq.trace_add("write", filtrar)
        ent_busq.bind("<Return>", lambda e: combo_al.focus_set())

        datos = [("Tipo", "", None), ("Descripción", "", None)]
        controles = {}
        for campo, val, opts_c in datos:
            tk.Label(box, text=campo, bg=self.WHITE, fg=fg_l, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(2, 2))
            c = tk.Entry(
                box,
                font=("Segoe UI", 9),
                bg=self.WHITE,
                fg=fg_l,
                insertbackground=fg_l,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                bd=0,
            )
            c.pack(fill="x", ipady=5, pady=(0, 6))
            controles[campo] = c

        def guardar():
            alumno_id = opts.get(alumno_var.get())
            if alumno_id is None:
                messagebox.showwarning("Selecciona un alumno", "Busca y selecciona un alumno de la lista.")
                return
            tipo = controles["Tipo"].get().strip()
            desc = controles["Descripción"].get().strip()
            if not tipo or not desc:
                messagebox.showwarning("Incompletos", "Completa todos los campos.")
                return
            db_g = None
            cur_g = None
            try:
                db_g = self.conectar(incluir_bd=True)
                cur_g = db_g.cursor()
                cur_g.execute(
                    "INSERT INTO incidencias (alumno_id, fecha, tipo, descripcion, estado) VALUES (%s, %s, %s, %s, 'Pendiente')",
                    (alumno_id, date.today().isoformat(), tipo, desc),
                )
                db_g.commit()
                messagebox.showinfo("Enviado", "Incidencia reportada a dirección.")
                self.mostrar("Reportar Incidencia")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_g, cur_g)

        self.boton(box, "Enviar a dirección", guardar, self.GOLD, "#FFFFFF").pack(anchor="w", pady=(4, 0))

    def _aplicar_colores_guardados_doc(self, nuevos_colores):
        self.colores_personalizados = dict(nuevos_colores)
        self.actualizar_colores()
        self.configurar_estilos()
        self.crear_panel("Configuración")

    def pagina_resumen_grupo(self):
        sec_col = self.seccion(self.contenido, "Personalización de colores del docente (MySQL)")
        sec_col.pack(fill="x", padx=18, pady=(14, 6))
        construir_bloque_personalizacion_colores(
            self, sec_col.body, self.usuario_login, self._aplicar_colores_guardados_doc
        )

        sec = self.seccion(self.contenido, "Estadísticas del Grupo")
        sec.pack(fill="both", padx=18, pady=6)
        box = sec.body
        barra_rep = tk.Frame(box, bg=self.WHITE)
        barra_rep.pack(fill="x", pady=(0, 6))
        self.boton(barra_rep, "🖨 Imprimir reporte mensual", lambda: self.exportar_reporte_grupo("imprimir"), self.DARK, self.TEXT_NAV).pack(side="right")
        self.boton(barra_rep, "📄 Reporte del grupo (PDF)", lambda: self.exportar_reporte_grupo("exportar"), self.GOLD, "#FFFFFF").pack(side="right", padx=(0, 6))
        alumnos = self.obtener_alumnos_docente()
        total = len(alumnos)
        con_faltas = sum(1 for a in alumnos if a[4] >= UMBRAL_FALTAS)
        con_retardos = sum(1 for a in alumnos if a[3] > 0 and a[4] < UMBRAL_FALTAS)
        regulares = total - con_faltas - con_retardos

        fg_lbl = texto_legible_sobre(self.WHITE)
        tk.Label(box, text=f"Usuario: {self.usuario_login} · Docente: {self.docente_nombre}", bg=self.WHITE, fg=fg_lbl, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=2)
        tk.Label(box, text=f"Grupo exclusivo a cargo: {', '.join(self.grupos)}", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=1)
        tk.Label(box, text=f"Total de alumnos matriculados: {total}", bg=self.WHITE, fg=fg_lbl, font=("Segoe UI", 8)).pack(anchor="w", pady=(1, 10))

        tk.Label(box, text="Distribución de Estado del Grupo", bg=self.WHITE, fg=self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(4, 6))

        max_val = max(total, 1)
        categorias = [
            ("Regulares / Normales", regulares, self.GOLD),
            ("Con Retardos", con_retardos, "#EAB308"),
            ("Con Faltas (Alerta)", con_faltas, self.RED),
        ]

        for label, count, color in categorias:
            fila_grafica = tk.Frame(box, bg=self.WHITE)
            fila_grafica.pack(fill="x", pady=3)
            tk.Label(fila_grafica, text=label, bg=self.WHITE, fg=fg_lbl, font=("Segoe UI", 8), width=22, anchor="w").pack(side="left")
            tk.Label(fila_grafica, text=str(count), bg=self.WHITE, fg=color, font=("Segoe UI", 9, "bold"), width=4).pack(side="right")

            barra_fondo = tk.Frame(box, bg=self.BORDER, height=12)
            barra_fondo.pack(fill="x", pady=(0, 5))
            barra_progreso = tk.Frame(barra_fondo, bg=color, height=12)
            barra_progreso.place(relx=0, rely=0, relheight=1, relwidth=min(count / max_val, 1))


if __name__ == "__main__":
    ventana = tk.Tk()
    # Oculta por completo hasta que el login esté armado (sin flash al abrir)
    ventana.withdraw()
    try:
        ventana.attributes("-alpha", 0.0)
    except tk.TclError:
        pass
    ventana.configure(bg=TEMAS["claro"]["BG"])
    app = PanelDireccion(ventana)

    def _revelar_ventana():
        maximizar_ventana(ventana)
        ventana.update_idletasks()
        # Ajusta la tarjeta al tamaño final ya maximizado (un solo paso)
        ajustar = getattr(app, "_ajustar_card_login_fn", None)
        if callable(ajustar):
            try:
                ajustar()
            except Exception:
                pass
        ventana.update_idletasks()
        try:
            ventana.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        ventana.deiconify()
        ventana.lift()
        try:
            ventana.focus_force()
        except tk.TclError:
            pass
        app._suspender_resize = False

    ventana.after(1, _revelar_ventana)
    ventana.mainloop()