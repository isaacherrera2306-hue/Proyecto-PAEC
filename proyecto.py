from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, colorchooser
import mysql.connector
from mysql.connector import Error as MySQLError, IntegrityError
from mysql.connector.conversion import MySQLConverter
try:
    # Obligatorio en .exe: sin este módulo aparece "No localization support for language 'eng'"
    import mysql.connector.locales.eng.client_error  # noqa: F401
except Exception:
    pass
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
import sqlite3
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
# Rutas de la aplicación (soporta .py y ejecutable empaquetado)
# - BASE_DIR: carpeta escribible junto al .exe / script (config, evidencias, logs)
# - DIR_RECURSOS: datos embebidos del instalador (assets, logo)
# Conexión MySQL (red local):
#   Prioridad: variables de entorno > config_bd.json > valores por defecto.
#   En el SERVIDOR usa host "localhost"; en clientes la IP del servidor
#   (botón "⚙ Servidor" en el inicio de sesión).
# ----------------------------------------------------------
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    DIR_RECURSOS = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    try:
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        BASE_DIR = os.getcwd()
    DIR_RECURSOS = BASE_DIR

_DIR_APP = BASE_DIR  # compatibilidad con referencias antiguas
ARCHIVO_CONFIG_BD = os.path.join(BASE_DIR, "config_bd.json")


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

# Motivos alineados con la Carta Compromiso de Acompañamiento Escolar
TIPOS_INCIDENCIA = (
    "Inasistencias frecuentes",
    "Retardos reiterados",
    "Incidencia de convivencia / conducta",
    "Situación de salud o seguimiento especial",
    "Otro",
)

# Gravedad de la incidencia (Grave → campana roja de Dirección)
GRADOS_INCIDENCIA = ("Leve", "Moderada", "Grave")

EVIDENCIAS_DIR = os.path.join(BASE_DIR, "evidencias_justificantes")
CARTAS_DIR = os.path.join(BASE_DIR, "cartas_compromiso")
ARCHIVO_CAMPANAS_VISTAS = os.path.join(BASE_DIR, "campanas_vistas.json")
ARCHIVO_CAMPANAS_DESCARTADAS = os.path.join(BASE_DIR, "campanas_descartadas.json")

GRADOS_ESCOLARES = ["1°", "2°", "3°", "4°", "5°", "6°"]
# Grupos oficiales de la escuela (grado + letra). El director no los crea: solo asigna docentes y alumnos.
GRUPOS_OFICIALES = ["1° A", "2° A", "3° A", "4° A", "5° A", "6° A"]

# Credenciales y perfil de Dirección (acceso fijo del sistema)
DIRECTOR_USUARIO = "director"
DIRECTOR_CLAVE = "1234"
DIRECTOR_NOMBRE = "JERONIMO SOLIS BARRERA"
DIRECTOR_ROL = "Dirección Escolar"
NOMBRE_ESCUELA = "Primaria Nezahualcóyotl"
NOMBRE_SISTEMA = "Sistema de Alerta Temprana para Situaciones de Riesgo"

# Solo grupos vacíos. El director crea docentes (usuario/contraseña) y carga alumnos.
GRUPOS_INICIALES = [(g, "Por asignar", 0) for g in GRUPOS_OFICIALES]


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
    job_m = getattr(app, "_anim_marca_job", None)
    if job_m is not None:
        try:
            app.root.after_cancel(job_m)
        except Exception:
            pass
        app._anim_marca_job = None


LIMITE_LISTADOS = 200  # tope de filas en tablas de consulta (mantiene la UI ágil)


def _animar_entrada_contenido(app, distancia=28, pasos=7, ms=10):
    """Sin animación: el deslizamiento provocaba parpadeo en cada cambio de pantalla."""
    _cancelar_anim_contenido(app)
    canvas = getattr(app, "canvas", None)
    wid = getattr(app, "window_id", None)
    if canvas is None or wid is None:
        return
    try:
        canvas.coords(wid, 0, 0)
    except tk.TclError:
        pass


def _animar_marca_menu(app, marca, ancho_final=5, pasos=8, ms=16):
    """Marca activa al instante (sin pulso animado)."""
    if marca is None:
        return
    job = getattr(app, "_anim_marca_job", None)
    if job is not None:
        try:
            app.root.after_cancel(job)
        except Exception:
            pass
        app._anim_marca_job = None
    try:
        if marca.winfo_exists():
            marca.configure(width=ancho_final)
    except tk.TclError:
        pass


def _ocultar_contenido_canvas(app):
    """Oculta el frame de contenido para no mostrar el destroy/rebuild."""
    canvas = getattr(app, "canvas", None)
    wid = getattr(app, "window_id", None)
    if canvas is None or wid is None:
        return
    try:
        # Mover fuera de vista (más suave que state=hidden en algunos drivers Tk)
        canvas.coords(wid, -8000, -8000)
    except tk.TclError:
        pass


def _mostrar_contenido_canvas(app):
    """Vuelve a mostrar el contenido ya reconstruido, fijo en (0,0)."""
    canvas = getattr(app, "canvas", None)
    wid = getattr(app, "window_id", None)
    if canvas is None or wid is None:
        return
    try:
        canvas.coords(wid, 0, 0)
        canvas.itemconfigure(wid, state="normal")
        canvas.yview_moveto(0)
    except tk.TclError:
        pass


def _limpiar_contenido_pagina(app):
    """Destruye hijos del área de contenido sin dejar basura visual."""
    try:
        _cerrar_doc_glosario(app)
    except Exception:
        pass
    contenido = getattr(app, "contenido", None)
    if contenido is None:
        return
    try:
        hijos = list(contenido.winfo_children())
    except tk.TclError:
        return
    for w in hijos:
        try:
            w.destroy()
        except tk.TclError:
            pass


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
            if getattr(w, "_tactil_ok", False):
                # Ya enlazado: solo recorre hijos nuevos
                for hijo in w.winfo_children():
                    _recorrer(hijo)
                return
            cls = w.winfo_class()
        except tk.TclError:
            return
        if cls in _WIDGETS_SCROLL_TACTIL:
            w.bind("<ButtonPress-1>", _press, add="+")
            w.bind("<B1-Motion>", _motion, add="+")
            w.bind("<ButtonRelease-1>", _release, add="+")
            try:
                w._tactil_ok = True
            except Exception:
                pass
        try:
            for hijo in w.winfo_children():
                _recorrer(hijo)
        except tk.TclError:
            pass

    _recorrer(widget)


def _habilitar_soporte_tactil(app):
    """Activa rueda/touchpad y arrastre táctil en el panel actual (sin acumular binds)."""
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


def _programar_soporte_tactil(app, delay_ms=120):
    """Aplaza el cableado táctil para no competir con el primer pintado (menos tirones)."""
    job = getattr(app, "_tactil_job", None)
    if job is not None:
        try:
            app.root.after_cancel(job)
        except Exception:
            pass
    try:
        app._tactil_job = app.root.after(delay_ms, lambda: _habilitar_soporte_tactil(app))
    except tk.TclError:
        app._tactil_job = None


def _conteos_con_cache(app, calcular, ttl=8.0):
    """Evita consultar MySQL en cada clic de menú (reduce tirones al navegar)."""
    ahora = _monotonic()
    cache = getattr(app, "_conteos_cache", None)
    if cache and (ahora - cache[0]) < ttl and isinstance(cache[1], dict):
        return dict(cache[1])
    cuentas = calcular()
    app._conteos_cache = (ahora, dict(cuentas or {}))
    return dict(cuentas or {})


def _invalidar_caches_ui(app=None):
    """Invalida caches de badges/campanas tras escrituras relevantes."""
    global _CAMPANAS_CACHE
    _CAMPANAS_CACHE = None
    if app is not None:
        app._conteos_cache = None


_CAMPANAS_CACHE = None  # (monotonic, clave_filtro, payload)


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


def _es_hash_password(valor):
    s = str(valor or "").strip()
    return len(s) == 64 and all(c in "0123456789abcdefABCDEF" for c in s)


def password_visible_docente(password_hash, password_plain=""):
    """Recupera la contraseña en claro para Dirección (si está disponible)."""
    plain = str(password_plain or "").strip()
    if plain:
        return plain
    h = str(password_hash or "").strip()
    if not h:
        return None
    # Legado: algunas cuentas guardaron texto plano en password_hash
    if not _es_hash_password(h):
        return h
    return None


def maximizar_ventana(root):
    """Maximiza respetando la barra de tareas (evita cortar el pie en laptops)."""
    # Preferir maximizado nativo: usa el área de trabajo, no toda la pantalla física
    try:
        root.state("zoomed")
        return
    except tk.TclError:
        pass
    try:
        root.attributes("-zoomed", True)
        return
    except tk.TclError:
        pass
    try:
        sw = int(root.winfo_screenwidth() or 1280)
        sh = int(root.winfo_screenheight() or 720)
        # Deja margen inferior por si no hay maximizado real (taskbar)
        root.geometry(f"{sw}x{max(480, sh - 48)}+0+0")
    except tk.TclError:
        pass


def _altura_ventana_efectiva(app):
    """Alto útil de la ventana (o de la pantalla si aún no está medida)."""
    try:
        h = int(app.root.winfo_height() or 0)
    except tk.TclError:
        h = 0
    if h < 120:
        try:
            h = int(app.root.winfo_screenheight() or 800)
        except tk.TclError:
            h = 800
    return h


def _menu_lateral_denso(app):
    """True en pantallas bajas o modo compacto: reduce paddings del menú."""
    return bool(getattr(app, "compacto", False)) or _altura_ventana_efectiva(app) < 760


def _contenedor_nav_scrolleable(menu, bg):
    """Zona media del menú lateral: secciones con scroll si no caben en altura."""
    wrap = tk.Frame(menu, bg=bg)
    wrap.pack(side="top", fill="both", expand=True)
    canvas = tk.Canvas(wrap, bg=bg, highlightthickness=0, bd=0)
    canvas.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(canvas, bg=bg)
    win_id = canvas.create_window((0, 0), window=inner, anchor="nw")

    def _sync_scroll(_event=None):
        try:
            canvas.configure(scrollregion=canvas.bbox("all"))
            canvas.itemconfigure(win_id, width=max(1, int(canvas.winfo_width() or 1)))
        except tk.TclError:
            pass

    def _on_wheel(event):
        try:
            if not canvas.winfo_exists():
                return
            delta = int(getattr(event, "delta", 0) or 0)
            if delta:
                canvas.yview_scroll(int(-1 * (delta / 120)), "units")
            elif getattr(event, "num", None) == 4:
                canvas.yview_scroll(-1, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(1, "units")
        except tk.TclError:
            pass

    def _bind_rueda(widget):
        widget.bind("<MouseWheel>", _on_wheel)
        widget.bind("<Button-4>", _on_wheel)
        widget.bind("<Button-5>", _on_wheel)
        for hijo in widget.winfo_children():
            _bind_rueda(hijo)

    inner.bind("<Configure>", _sync_scroll)
    canvas.bind("<Configure>", _sync_scroll)
    wrap._nav_canvas = canvas
    wrap._nav_inner = inner
    wrap._bind_rueda_nav = lambda: _bind_rueda(inner)
    # Devuelve (inner para ítems, wrap para activar rueda al final)
    return inner, wrap


def _montar_pie_cerrar_sesion(app, menu, comando):
    """Pie fijo del menú: Cerrar sesión siempre visible aunque no quepan las secciones."""
    navy = getattr(app, "NAVY", "#0F172A")
    dark = getattr(app, "DARK", "#1E293B")
    red = getattr(app, "RED", "#DC2626")
    red_dark = getattr(app, "RED_DARK", "#B91C1C")
    denso = _menu_lateral_denso(app)
    pie = tk.Frame(menu, bg=navy)
    pie.pack(side="bottom", fill="x")
    tk.Frame(pie, bg=dark, height=1).pack(fill="x", padx=12, pady=(4, 6 if denso else 8))
    if not getattr(app, "compacto", False):
        tk.Label(
            pie,
            text="CUENTA",
            bg=navy,
            fg=azul_claro_menu(navy, "acento"),
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=18, pady=(0, 2 if denso else 4))
    btn_salir = app.boton(
        pie,
        "⏻" if getattr(app, "compacto", False) else "⏻  Cerrar sesión",
        comando,
        red,
        "#FFFFFF",
        False,
    )
    btn_salir.configure(
        font=("Segoe UI", 10 if getattr(app, "compacto", False) else 11, "bold"),
        activebackground=red_dark,
        activeforeground="#FFFFFF",
        pady=8 if denso else 10,
    )
    btn_salir.pack(fill="x", padx=10, pady=(0, 10 if denso else 14))
    app._btn_cerrar_sesion = btn_salir
    return pie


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
    # Campanas / iconos con color semántico fijo: no tocar fg
    if getattr(widget, "_paec_fg_fijo", False):
        try:
            for hijo in widget.winfo_children():
                _corregir_contraste_arbol(hijo, root)
        except tk.TclError:
            pass
        return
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


def colores_campana_semaforo(modo_oscuro=False):
    """Verde / amarillo / rojo de las campanas según tema (no deben remapearse genéricos)."""
    if modo_oscuro:
        return {"verde": "#4ADE80", "amarillo": "#FACC15", "rojo": "#F87171"}
    return {"verde": "#16A34A", "amarillo": "#CA8A04", "rojo": "#DC2626"}


def _reaplicar_colores_campanas(app):
    """Restaura el semáforo de campanas tras un cambio de tema en vivo."""
    refs = getattr(app, "_botones_campanas", None) or {}
    if not refs:
        return
    cols = colores_campana_semaforo(getattr(app, "modo_oscuro", False))
    bg_barra = None
    barra = getattr(app, "_barra_campanas", None)
    if barra is not None:
        try:
            if barra.winfo_exists():
                bg_barra = barra.cget("bg")
        except tk.TclError:
            bg_barra = None
    if not bg_barra:
        bg_barra = getattr(app, "WHITE", "#FFFFFF")
    for clave, btn in refs.items():
        col = cols.get(clave)
        if not col:
            continue
        try:
            if not btn.winfo_exists():
                continue
            btn.configure(
                bg=bg_barra,
                fg=col,
                activebackground=bg_barra,
                activeforeground=col,
            )
        except tk.TclError:
            pass


def _cancelar_poll_alertas(app):
    poll = getattr(app, "_poll_id", None)
    if poll is not None:
        try:
            app.root.after_cancel(poll)
        except Exception:
            pass
        app._poll_id = None


def _preparar_cambio_tema(app):
    """Alterna claro/oscuro con paleta base limpia (sin mezclar personalizaciones del otro modo)."""
    app.modo_oscuro = not getattr(app, "modo_oscuro", False)
    app.colores_personalizados = None
    app.actualizar_colores()
    app.configurar_estilos()
    try:
        app.root.configure(bg=app.BG)
    except tk.TclError:
        pass
    _cancelar_poll_alertas(app)
    app._botones_campanas = {}
    app._barra_campanas = None


def _cubrir_ui(app, bg=None):
    """Cubre toda la ventana para ocultar destrucción/reconstrucción (anti-flash)."""
    root = getattr(app, "root", None)
    if root is None:
        return None
    job = getattr(app, "_ui_reveal_job", None)
    if job is not None:
        try:
            root.after_cancel(job)
        except Exception:
            pass
        app._ui_reveal_job = None
    ov_prev = getattr(app, "_ui_overlay", None)
    if ov_prev is not None:
        try:
            if ov_prev.winfo_exists():
                ov_prev.destroy()
        except tk.TclError:
            pass
        app._ui_overlay = None
    color = bg if bg else getattr(app, "BG", "#F1F5F9")
    overlay = tk.Frame(root, bg=color, highlightthickness=0, bd=0)
    overlay._paec_ui_overlay = True
    try:
        overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        overlay.lift()
    except tk.TclError:
        pass
    app._ui_overlay = overlay
    app._preservar_ui_overlay = True
    return overlay


def _revelar_ui(app, delay_ms=28):
    """Quita la cubierta cuando la UI nueva ya está montada."""
    def _quitar():
        app._ui_reveal_job = None
        app._preservar_ui_overlay = False
        ov = getattr(app, "_ui_overlay", None)
        app._ui_overlay = None
        if ov is None:
            return
        try:
            if ov.winfo_exists():
                ov.destroy()
        except tk.TclError:
            pass

    root = getattr(app, "root", None)
    if root is None:
        _quitar()
        return
    try:
        app._ui_reveal_job = root.after(max(0, int(delay_ms)), _quitar)
    except tk.TclError:
        _quitar()


def _mostrar_shell_seguro(app, shell):
    """Coloca el shell nuevo, borra el anterior y respeta la cubierta anti-flash si existe."""
    root = app.root
    try:
        root.configure(bg=getattr(app, "BG", "#F1F5F9"))
    except tk.TclError:
        pass
    if hasattr(app, "_cancelar_reloj_login"):
        try:
            app._cancelar_reloj_login()
        except Exception:
            pass
    try:
        shell.place(relx=0, rely=0, relwidth=1, relheight=1)
    except tk.TclError:
        return
    preservar = bool(getattr(app, "_preservar_ui_overlay", False))
    overlay = getattr(app, "_ui_overlay", None)
    if preservar and overlay is not None:
        try:
            if overlay.winfo_exists():
                overlay.lift()
            else:
                shell.lift()
        except tk.TclError:
            try:
                shell.lift()
            except tk.TclError:
                pass
    else:
        try:
            shell.lift()
        except tk.TclError:
            pass
    for w in list(root.winfo_children()):
        if w is shell:
            continue
        if preservar and getattr(w, "_paec_ui_overlay", False):
            continue
        try:
            w.destroy()
        except tk.TclError:
            pass
    if preservar and overlay is not None:
        try:
            if overlay.winfo_exists():
                overlay.lift()
        except tk.TclError:
            pass
    else:
        try:
            shell.lift()
        except tk.TclError:
            pass


def _aplicar_cambio_tema_reconstruyendo(app):
    """Cambia tema con colores correctos y sin flash: cubre → reconstruye → revela."""
    if getattr(app, "_tema_cambiando", False):
        return
    app._tema_cambiando = True
    try:
        _preparar_cambio_tema(app)
        _cubrir_ui(app, getattr(app, "BG", None))
        pagina = getattr(app, "pagina", "Inicio") or "Inicio"
        if hasattr(app, "crear_panel"):
            app.crear_panel(pagina)
        elif hasattr(app, "pantalla_login"):
            app.pantalla_login()
        _revelar_ui(app)
    except Exception:
        app._preservar_ui_overlay = False
        _revelar_ui(app, delay_ms=0)
        raise
    finally:
        def _liberar():
            app._tema_cambiando = False
        try:
            app.root.after(450, _liberar)
        except tk.TclError:
            app._tema_cambiando = False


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
    # Evita fallos de locale 'eng' en .exe empaquetados
    cfg.setdefault("use_pure", True)
    return mysql.connector.connect(**cfg)


def guardar_config_bd(host, puerto, usuario, password):
    """Guarda la conexión en config_bd.json y la aplica de inmediato en este equipo."""
    datos = {"host": host.strip() or "localhost", "port": _puerto_valido(puerto), "user": usuario.strip() or "root", "password": password}
    with open(ARCHIVO_CONFIG_BD, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    MYSQL_CONFIG.update({"host": datos["host"], "port": datos["port"], "user": datos["user"], "password": datos["password"]})


def probar_conexion_mysql(host=None, puerto=None, usuario=None, password=None, timeout=3):
    """Devuelve (ok, mensaje). Sin argumentos usa la configuración actual.

    Nunca propaga excepciones: en PCs sin MySQL o con connector incompleto
    (p. ej. locale 'eng' faltante en el .exe) debe devolver False y dejar seguir offline.
    """
    cfg = dict(MYSQL_CONFIG)
    cfg.pop("database", None)
    if host is not None:
        cfg.update({"host": host.strip() or "localhost", "port": _puerto_valido(puerto), "user": (usuario or "root").strip(), "password": password or ""})
    cfg["connection_timeout"] = timeout
    cfg.setdefault("use_pure", True)
    conn = None
    try:
        conn = mysql.connector.connect(**cfg)
        return True, f"Conectado a {cfg['host']}:{cfg['port']}"
    except Exception as e:
        # Incluye MySQLError y errores de localización del connector empaquetado
        return False, str(e) or "Sin conexión a MySQL"
    finally:
        try:
            cerrar_conexion(conn)
        except Exception:
            pass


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


# ----------------------------------------------------------
# Modo offline + sincronización (SQLite local junto al .exe)
# ----------------------------------------------------------
ARCHIVO_LOCAL_DB = os.path.join(BASE_DIR, "paec_local.db")
_MYSQL_ONLINE = None  # None=desconocido, True/False
_SYNC_LOCK = threading.Lock()


def _local_connect():
    conn = sqlite3.connect(ARCHIVO_LOCAL_DB, timeout=8)
    conn.row_factory = sqlite3.Row
    return conn


def inicializar_bd_local():
    """Crea tablas locales de sesión, caché y cola de pendientes."""
    conn = _local_connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sesion_local (
                usuario TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                rol TEXT NOT NULL,
                nombre TEXT NOT NULL,
                grupo TEXT NOT NULL DEFAULT '',
                preferencias_json TEXT NOT NULL DEFAULT '{}',
                actualizado TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS cache_kv (
                clave TEXT PRIMARY KEY,
                valor TEXT NOT NULL,
                actualizado TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pendientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creado TEXT NOT NULL,
                tipo TEXT NOT NULL,
                payload TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'pendiente',
                intentos INTEGER NOT NULL DEFAULT 0,
                ultimo_error TEXT NOT NULL DEFAULT ''
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def hay_conexion_mysql(timeout=2, forzar=False):
    """Comprueba MySQL y actualiza la bandera global (con caché breve)."""
    global _MYSQL_ONLINE
    if not forzar and _MYSQL_ONLINE is True:
        return True
    try:
        ok, _msg = probar_conexion_mysql(timeout=timeout)
        _MYSQL_ONLINE = bool(ok)
    except Exception:
        _MYSQL_ONLINE = False
    return bool(_MYSQL_ONLINE)


def marcar_mysql_estado(ok):
    global _MYSQL_ONLINE
    _MYSQL_ONLINE = bool(ok)


def cache_local_set(clave, valor):
    inicializar_bd_local()
    conn = _local_connect()
    try:
        conn.execute(
            "INSERT INTO cache_kv(clave, valor, actualizado) VALUES(?,?,?) "
            "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor, actualizado=excluded.actualizado",
            (clave, json.dumps(valor, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
    finally:
        conn.close()


def cache_local_get(clave, defecto=None):
    inicializar_bd_local()
    conn = _local_connect()
    try:
        row = conn.execute("SELECT valor FROM cache_kv WHERE clave=?", (clave,)).fetchone()
        if not row:
            return defecto
        return json.loads(row["valor"])
    except (json.JSONDecodeError, TypeError, sqlite3.Error):
        return defecto
    finally:
        conn.close()


def guardar_sesion_local(usuario, clave_plana, rol, nombre, grupo="", preferencias=None):
    inicializar_bd_local()
    conn = _local_connect()
    try:
        conn.execute(
            "INSERT INTO sesion_local(usuario, password_hash, rol, nombre, grupo, preferencias_json, actualizado) "
            "VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(usuario) DO UPDATE SET "
            "password_hash=excluded.password_hash, rol=excluded.rol, nombre=excluded.nombre, "
            "grupo=excluded.grupo, preferencias_json=excluded.preferencias_json, actualizado=excluded.actualizado",
            (
                (usuario or "").strip().lower(),
                hash_password(clave_plana),
                rol or "",
                nombre or "",
                grupo or "",
                json.dumps(preferencias or {}, ensure_ascii=False),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def validar_sesion_local(usuario, clave_plana):
    """Devuelve dict de sesión si el usuario ya inició sesión en este equipo, o None."""
    inicializar_bd_local()
    u = (usuario or "").strip().lower()
    conn = _local_connect()
    try:
        row = conn.execute(
            "SELECT usuario, password_hash, rol, nombre, grupo, preferencias_json FROM sesion_local WHERE usuario=?",
            (u,),
        ).fetchone()
        if not row:
            return None
        if not verificar_password(clave_plana, row["password_hash"]):
            return None
        prefs = {}
        try:
            prefs = json.loads(row["preferencias_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            prefs = {}
        return {
            "usuario": row["usuario"],
            "rol": row["rol"],
            "nombre": row["nombre"],
            "grupo": row["grupo"] or "",
            "preferencias": prefs if isinstance(prefs, dict) else {},
        }
    finally:
        conn.close()


def encolar_pendiente(tipo, payload):
    inicializar_bd_local()
    conn = _local_connect()
    try:
        conn.execute(
            "INSERT INTO pendientes(creado, tipo, payload, estado) VALUES(?,?,?,'pendiente')",
            (datetime.now().isoformat(timespec="seconds"), tipo, json.dumps(payload, ensure_ascii=False)),
        )
        conn.commit()
        return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    finally:
        conn.close()


def contar_pendientes():
    inicializar_bd_local()
    conn = _local_connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM pendientes WHERE estado='pendiente'").fetchone()
        return int(row["n"] if row else 0)
    finally:
        conn.close()


def listar_pendientes(limite=80):
    inicializar_bd_local()
    conn = _local_connect()
    try:
        rows = conn.execute(
            "SELECT id, tipo, payload, intentos FROM pendientes WHERE estado='pendiente' ORDER BY id ASC LIMIT ?",
            (limite,),
        ).fetchall()
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except (json.JSONDecodeError, TypeError):
                payload = {}
            out.append({"id": r["id"], "tipo": r["tipo"], "payload": payload, "intentos": r["intentos"]})
        return out
    finally:
        conn.close()


def _marcar_pendiente(pid, estado, error=""):
    conn = _local_connect()
    try:
        if estado == "enviado":
            conn.execute("UPDATE pendientes SET estado=?, ultimo_error='' WHERE id=?", (estado, pid))
        else:
            conn.execute(
                "UPDATE pendientes SET estado=?, intentos=intentos+1, ultimo_error=? WHERE id=?",
                (estado, (error or "")[:240], pid),
            )
        conn.commit()
    finally:
        conn.close()


def _aplicar_pendiente_mysql(item):
    """Aplica un ítem de la cola a MySQL. Lanza MySQLError si falla."""
    tipo = item.get("tipo")
    p = item.get("payload") or {}
    db = conectar_mysql(incluir_bd=True)
    cur = db.cursor()
    try:
        if tipo == "asistencia_upsert":
            alumno_id = int(p["alumno_id"])
            fecha = str(p["fecha"])[:10]
            nuevo = p["estado"]
            cur.execute("SELECT id, estado FROM asistencias WHERE alumno_id=%s AND fecha=%s", (alumno_id, fecha))
            ex = cur.fetchone()
            if ex:
                id_asis, estado_ant = ex
                if estado_ant != nuevo:
                    # Ajuste simple de contadores
                    if estado_ant == "Falta":
                        cur.execute("UPDATE alumnos SET faltas=GREATEST(faltas-1,0) WHERE id=%s", (alumno_id,))
                    elif estado_ant == "Retardo":
                        cur.execute("UPDATE alumnos SET retardos=GREATEST(retardos-1,0) WHERE id=%s", (alumno_id,))
                    cur.execute("UPDATE asistencias SET estado=%s WHERE id=%s", (nuevo, id_asis))
                    if nuevo == "Falta":
                        cur.execute("UPDATE alumnos SET faltas=faltas+1 WHERE id=%s", (alumno_id,))
                    elif nuevo == "Retardo":
                        cur.execute("UPDATE alumnos SET retardos=retardos+1 WHERE id=%s", (alumno_id,))
            else:
                cur.execute(
                    "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, %s)",
                    (alumno_id, fecha, nuevo),
                )
                if nuevo == "Falta":
                    cur.execute("UPDATE alumnos SET faltas=faltas+1 WHERE id=%s", (alumno_id,))
                elif nuevo == "Retardo":
                    cur.execute("UPDATE alumnos SET retardos=retardos+1 WHERE id=%s", (alumno_id,))
            db.commit()
            return True

        if tipo == "incidencia":
            cur.execute(
                "INSERT INTO incidencias (alumno_id, fecha, tipo, descripcion, gravedad, estado) "
                "VALUES (%s, %s, %s, %s, %s, 'Pendiente')",
                (int(p["alumno_id"]), str(p.get("fecha") or date.today().isoformat())[:10],
                 p.get("tipo") or "", p.get("descripcion") or "", p.get("gravedad") or "Leve"),
            )
            db.commit()
            return True

        if tipo == "mensaje_docente":
            cur.execute(
                "INSERT INTO mensajes_docente (docente, fecha, asunto, mensaje, estado) VALUES (%s, %s, %s, %s, 'Enviado')",
                (p.get("docente") or "", str(p.get("fecha") or date.today().isoformat())[:10],
                 p.get("asunto") or "", p.get("mensaje") or ""),
            )
            db.commit()
            return True

        # Tipo desconocido: descartar para no bloquear la cola
        return True
    finally:
        cerrar_conexion(db, cur)


def sincronizar_pendientes(app=None, max_items=40):
    """Envía pendientes a MySQL. Devuelve (enviados, errores, quedan)."""
    if not _SYNC_LOCK.acquire(blocking=False):
        return 0, 0, contar_pendientes()
    enviados = errores = 0
    try:
        if not hay_conexion_mysql(timeout=2, forzar=True):
            return 0, 0, contar_pendientes()
        for item in listar_pendientes(limite=max_items):
            try:
                _aplicar_pendiente_mysql(item)
                _marcar_pendiente(item["id"], "enviado")
                enviados += 1
            except MySQLError as e:
                errores += 1
                intentos = int(item.get("intentos") or 0) + 1
                _marcar_pendiente(item["id"], "pendiente" if intentos < 8 else "error", str(e))
                marcar_mysql_estado(False)
                break
            except Exception as e:
                errores += 1
                _marcar_pendiente(item["id"], "error", str(e))
        # Refrescar caché de alumnos si hay app docente
        try:
            if app is not None and getattr(app, "grupos", None):
                refrescar_cache_alumnos_grupos(app.grupos)
        except Exception:
            pass
        if app is not None:
            try:
                app.root.after(0, lambda: getattr(app, "_actualizar_banner_red", lambda: None)())
            except Exception:
                pass
        return enviados, errores, contar_pendientes()
    finally:
        _SYNC_LOCK.release()


def refrescar_cache_alumnos_grupos(grupos):
    if not grupos:
        return
    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        ph = ",".join(["%s"] * len(grupos))
        cur.execute(
            f"SELECT id, nombre, grupo, retardos, faltas FROM alumnos WHERE grupo IN ({ph}) ORDER BY grupo, nombre",
            tuple(grupos),
        )
        filas = [list(r) for r in cur.fetchall()]
        cache_local_set("alumnos:" + ",".join(grupos), filas)
        marcar_mysql_estado(True)
    except MySQLError:
        marcar_mysql_estado(False)
    finally:
        cerrar_conexion(db, cur)


def crear_boton_ojo_password(parent, entry, *, bg, fg, activebackground=None, activeforeground=None, padx=8, pady=2, side="right", font_size=11):
    """Toggle de ojo estilo Fluent (Windows): ver / ocultar contraseña."""
    activo_bg = activebackground if activebackground is not None else bg
    activo_fg = activeforeground if activeforeground is not None else fg
    # Segoe MDL2 Assets: View (ojo) / Hide (ojo tachado)
    icon_ver = "\uE890"
    icon_ocultar = "\uED1A"
    fuente = ("Segoe MDL2 Assets", font_size)

    def _toggle():
        try:
            if entry.cget("show"):
                entry.configure(show="")
                btn.configure(text=icon_ocultar)
            else:
                entry.configure(show="•")
                btn.configure(text=icon_ver)
        except tk.TclError:
            pass

    btn = tk.Button(
        parent,
        text=icon_ver,
        command=_toggle,
        bg=bg,
        fg=fg,
        activebackground=activo_bg,
        activeforeground=activo_fg,
        font=fuente,
        bd=0,
        padx=padx,
        pady=pady,
        cursor="hand2",
        relief="flat",
        highlightthickness=0,
    )
    btn.pack(side=side)
    return btn


def texto_estado_red_amigable(online=None, n_pend=None, contexto="panel"):
    """contexto: 'login' | 'panel'."""
    if online is None:
        online = _MYSQL_ONLINE
    if n_pend is None:
        try:
            n_pend = contar_pendientes()
        except Exception:
            n_pend = 0
    if online is True:
        if contexto == "login":
            return "● Online", "ok"
        if n_pend:
            return f"● Online · {n_pend} cambio(s) por enviar", "ok_pend"
        return "● Online", "ok"
    if online is False:
        if contexto == "login":
            return "● Offline", "off"
        if n_pend:
            return f"● Offline · {n_pend} guardado(s) en este equipo", "off_pend"
        return "● Offline · los cambios se enviarán al recuperar la red", "off"
    return "● …", "wait"


def _color_banner_red(app, kind):
    if kind.startswith("ok"):
        return (app.GREEN_SOFT, texto_legible_sobre(app.GREEN_SOFT))
    if kind.startswith("off"):
        return (app.YELLOW_SOFT, texto_legible_sobre(app.YELLOW_SOFT))
    return (app.BLUE_SOFT, texto_legible_sobre(app.BLUE_SOFT))


def crear_banner_estado_red(app, parent):
    """Banner discreto bajo la barra superior. Se oculta si todo está al día."""
    fr = tk.Frame(parent, bg=app.BG)
    app._banner_red = fr
    app._lbl_banner_red = tk.Label(
        fr,
        text="",
        bg=app.BG,
        fg=app.MUTED,
        font=("Segoe UI", 8, "bold"),
        anchor="w",
        padx=12,
        pady=5,
    )
    app._lbl_banner_red.pack(fill="x")
    return fr


def actualizar_banner_estado_red(app):
    fr = getattr(app, "_banner_red", None)
    lbl = getattr(app, "_lbl_banner_red", None)
    if fr is None or lbl is None:
        return
    try:
        if not fr.winfo_exists() or not lbl.winfo_exists():
            return
    except tk.TclError:
        return
    online = _MYSQL_ONLINE
    if getattr(app, "modo_offline", False) and online is not True:
        online = False
    txt, kind = texto_estado_red_amigable(online=online, contexto="panel")
    bg, fg = _color_banner_red(app, kind)
    if kind == "ok":
        try:
            fr.pack_forget()
        except tk.TclError:
            pass
        return
    try:
        fr.configure(bg=bg)
        lbl.configure(text=txt, bg=bg, fg=fg)
        if not fr.winfo_ismapped():
            qb = getattr(app, "_quick_bar_ref", None)
            if qb is not None:
                try:
                    if qb.winfo_exists():
                        fr.pack(fill="x", before=qb)
                        return
                except tk.TclError:
                    pass
            fr.pack(fill="x")
    except tk.TclError:
        pass


def asegurar_monitor_red(app, intervalo_ms=14000):
    """Comprueba red periódicamente, sincroniza pendientes y actualiza banner."""
    job = getattr(app, "_monitor_red_job", None)
    if job is not None:
        try:
            app.root.after_cancel(job)
        except Exception:
            pass

    def _tick():
        if not getattr(app, "root", None):
            return
        try:
            if not app.root.winfo_exists():
                return
        except tk.TclError:
            return

        def _bg():
            ok = hay_conexion_mysql(timeout=2, forzar=True)
            if ok:
                enviados, _err, _quedan = sincronizar_pendientes(app)
                if enviados:
                    try:
                        app.modo_offline = False
                    except Exception:
                        pass
            else:
                try:
                    app.modo_offline = True
                except Exception:
                    pass
            try:
                app.root.after(0, lambda: actualizar_banner_estado_red(app))
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()
        try:
            app._monitor_red_job = app.root.after(intervalo_ms, _tick)
        except tk.TclError:
            app._monitor_red_job = None

    try:
        app._monitor_red_job = app.root.after(1200, _tick)
    except tk.TclError:
        app._monitor_red_job = None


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


def normalizar_a_grupo_oficial(nombre_grupo, letra_default="A"):
    """Convierte '1°', '1', '1°A', '1 A' → '1° A' (grupo oficial de la escuela)."""
    s = str(nombre_grupo or "").strip()
    if not s:
        return None
    if s in GRUPOS_OFICIALES:
        return s
    grado, resto = _parsear_grupo(s)
    if grado is None:
        m = re.match(r"^\s*([1-6])\s*[°º]?\s*([A-Za-zÁÉÍÓÚÑ]?)\s*$", s)
        if not m:
            return None
        grado = int(m.group(1))
        resto = m.group(2) or ""
    if not (1 <= grado <= GRADO_MAXIMO):
        return None
    let = (resto or letra_default or "A").strip().upper()[:1] or "A"
    return f"{grado}° {let}"


def componer_grupo_oficial(grado_valor, letra="A"):
    """Arma '1° A' a partir de grado (1/'1°') y letra."""
    base = normalizar_a_grupo_oficial(f"{grado_valor} {letra}" if letra else grado_valor, letra_default=letra or "A")
    return base


def _etiqueta_grado_pestana(nombre_grupo):
    """Etiqueta de pestaña: grupo oficial (1° A…) cuando aplica."""
    return normalizar_a_grupo_oficial(nombre_grupo) or _normalizar_a_grado(nombre_grupo) or (
        str(nombre_grupo or "Grupo").strip() or "Grupo"
    )


def _reasignar_grupo_en_tablas(cursor, origen, destino):
    """Mueve referencias de un nombre de grupo a otro (p. ej. '2°' → '2° A')."""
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
    """Asegura los grupos oficiales 1° A…6° A (migra '1°' → '1° A' si hace falta)."""
    try:
        cursor.execute("SELECT id, grupo, docente FROM grupos ORDER BY id ASC")
        filas = list(cursor.fetchall())
    except MySQLError:
        return

    for gid, grupo, _docente in filas:
        destino = normalizar_a_grupo_oficial(grupo)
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

    for grupo in GRUPOS_OFICIALES:
        try:
            cursor.execute(
                "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)",
                (grupo, "Por asignar"),
            )
        except MySQLError:
            pass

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
                password_plain VARCHAR(128) NOT NULL DEFAULT '',
                creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB;

            CREATE TABLE IF NOT EXISTS alumnos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                nombre VARCHAR(200) NOT NULL,
                apellido_paterno VARCHAR(80) NOT NULL DEFAULT '',
                apellido_materno VARCHAR(80) NOT NULL DEFAULT '',
                nombres VARCHAR(120) NOT NULL DEFAULT '',
                grupo VARCHAR(30) NOT NULL,
                letra_grupo VARCHAR(5) NOT NULL DEFAULT '',
                tutor VARCHAR(200) NOT NULL DEFAULT '',
                tutor_apellido_paterno VARCHAR(80) NOT NULL DEFAULT '',
                tutor_apellido_materno VARCHAR(80) NOT NULL DEFAULT '',
                tutor_nombres VARCHAR(120) NOT NULL DEFAULT '',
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
                gravedad VARCHAR(20) NOT NULL DEFAULT 'Leve',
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
            "ALTER TABLE alumnos ADD COLUMN apellido_paterno VARCHAR(80) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN apellido_materno VARCHAR(80) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN nombres VARCHAR(120) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN letra_grupo VARCHAR(5) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN tutor_apellido_paterno VARCHAR(80) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN tutor_apellido_materno VARCHAR(80) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos ADD COLUMN tutor_nombres VARCHAR(120) NOT NULL DEFAULT ''",
            "ALTER TABLE alumnos MODIFY COLUMN nombre VARCHAR(200) NOT NULL",
            "ALTER TABLE alumnos MODIFY COLUMN tutor VARCHAR(200) NOT NULL DEFAULT ''",
            "ALTER TABLE justificantes ADD COLUMN evidencia_ruta VARCHAR(400) NOT NULL DEFAULT ''",
            "ALTER TABLE justificantes ADD COLUMN visto_docente TINYINT NOT NULL DEFAULT 1",
            "ALTER TABLE justificantes ADD COLUMN evidencia_blob LONGBLOB NULL",
            "ALTER TABLE justificantes ADD COLUMN evidencia_nombre VARCHAR(200) NOT NULL DEFAULT ''",
            "ALTER TABLE justificantes ADD COLUMN alumno_id INT NULL",
            "ALTER TABLE justificantes ADD COLUMN visto_direccion TINYINT NOT NULL DEFAULT 1",
            "ALTER TABLE justificantes ADD COLUMN docente VARCHAR(120) NOT NULL DEFAULT ''",
            "ALTER TABLE mensajes_docente ADD COLUMN estado VARCHAR(20) NOT NULL DEFAULT 'Enviado'",
            "ALTER TABLE mensajes_docente ADD COLUMN respuesta VARCHAR(500) NOT NULL DEFAULT ''",
            "ALTER TABLE mensajes_docente ADD COLUMN fecha_respuesta VARCHAR(20) NOT NULL DEFAULT ''",
            "ALTER TABLE mensajes_docente ADD COLUMN visto_docente TINYINT NOT NULL DEFAULT 1",
            "ALTER TABLE incidencias ADD COLUMN gravedad VARCHAR(20) NOT NULL DEFAULT 'Leve'",
            "ALTER TABLE seguimientos ADD COLUMN carta_pdf VARCHAR(400) NOT NULL DEFAULT ''",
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
            "ALTER TABLE docentes ADD UNIQUE KEY uq_docente_grupo (grupo)",
            # Copia recuperable solo para que Dirección pueda ver la clave con el ojito
            "ALTER TABLE docentes ADD COLUMN password_plain VARCHAR(128) NOT NULL DEFAULT ''",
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
                ("Alumnos", 0),
                ("Presentes", 0),
                ("Retardos", 0),
                ("Faltas", 0),
                ("Incidencias", 0),
            ],
        )
        # Grados 1°–6° listos para que el director asigne docentes (sin cuentas de prueba).
        for fila in GRUPOS_INICIALES:
            cur.execute(
                "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, %s)",
                fila,
            )
        normalizar_grupos_a_grados(cur)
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


def obtener_rango_mes_actual(ref_fecha=None):
    """Devuelve (primer_dia_str, ultimo_dia_str) del mes de ref_fecha."""
    hoy_dt = ref_fecha or date.today()
    ini = hoy_dt.replace(day=1)
    fin = hoy_dt.replace(day=calendar.monthrange(hoy_dt.year, hoy_dt.month)[1])
    return ini.isoformat(), fin.isoformat()


def contar_dias_habiles(fecha_ini, fecha_fin, hasta_hoy=True):
    """Cuenta lunes–viernes en el rango (opcionalmente sin días futuros)."""
    try:
        d0 = datetime.strptime(str(fecha_ini)[:10], "%Y-%m-%d").date()
        d1 = datetime.strptime(str(fecha_fin)[:10], "%Y-%m-%d").date()
    except ValueError:
        return 0
    if hasta_hoy:
        d1 = min(d1, date.today())
    if d1 < d0:
        return 0
    n = 0
    cur = d0
    while cur <= d1:
        if cur.weekday() < 5:
            n += 1
        cur += timedelta(days=1)
    return n


def _pct(parte, total, decimales=1):
    if not total:
        return 0.0
    return round(100.0 * float(parte) / float(total), decimales)


def resolver_rango_periodo_reporte(periodo, desde=None, hasta=None, ref=None):
    """periodo: Hoy | Esta semana | Este mes | Rango de fechas → (f0, f1, etiqueta)."""
    hoy = ref or date.today()
    p = (periodo or "Hoy").strip()
    if p == "Hoy":
        iso = hoy.isoformat()
        return iso, iso, f"Hoy ({hoy.strftime('%d/%m/%Y')})"
    if p == "Esta semana":
        f0, f1 = obtener_rango_semana_actual(hoy)
        return f0, f1, f"Semana {f0} → {f1}"
    if p == "Este mes":
        f0, f1 = obtener_rango_mes_actual(hoy)
        return f0, f1, f"Mes {MESES_ES[hoy.month]} {hoy.year}"
    f0 = (desde or hoy.isoformat()).strip()
    f1 = (hasta or hoy.isoformat()).strip()
    return f0, f1, f"Rango {f0} → {f1}"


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
    """Huella estable (alumnos, mensajes M*, justificantes J*)."""
    return ",".join(str(x[0]) for x in sorted(lista, key=lambda r: str(r[0])))


def campana_ya_vista(lunes_str, color, lista, grupos_filtro=None):
    """True si esta campana ya se abrió con exactamente los mismos avisos de la semana."""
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


def _conteos_campanas_visibles(conteos, listas, lunes_str, grupos_filtro=None):
    """Oculta el badge si esa campana ya se leyó con la misma lista de avisos."""
    visibles = {k: int(v or 0) for k, v in (conteos or {}).items()}
    for color, lista in (listas or {}).items():
        if campana_ya_vista(lunes_str, color, lista or [], grupos_filtro):
            visibles[color] = 0
    return visibles


def _cargar_campanas_descartadas():
    try:
        if os.path.isfile(ARCHIVO_CAMPANAS_DESCARTADAS):
            with open(ARCHIVO_CAMPANAS_DESCARTADAS, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _guardar_campanas_descartadas(data):
    try:
        with open(ARCHIVO_CAMPANAS_DESCARTADAS, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _clave_campana_descartes(lunes_str, color, grupos_filtro=None):
    return _clave_campana_vista(lunes_str, color, grupos_filtro)


def descartar_aviso_campana(lunes_str, color, item_id, grupos_filtro=None):
    """Quita un aviso de asistencia de la campana (no borra faltas/retardos reales)."""
    data = _cargar_campanas_descartadas()
    clave = _clave_campana_descartes(lunes_str, color, grupos_filtro)
    ids = set(str(x) for x in (data.get(clave) or []))
    ids.add(str(item_id))
    # Conserva solo la semana actual
    prefijo = f"{lunes_str}|"
    data = {k: v for k, v in data.items() if k.startswith(prefijo)}
    data[clave] = sorted(ids)
    _guardar_campanas_descartadas(data)


def _filtrar_avisos_descartados(listas, lunes_str, grupos_filtro=None):
    data = _cargar_campanas_descartadas()
    out = {}
    for color, lista in (listas or {}).items():
        clave = _clave_campana_descartes(lunes_str, color, grupos_filtro)
        ban = set(str(x) for x in (data.get(clave) or []))
        out[color] = [fila for fila in (lista or []) if str(fila[0]) not in ban]
    return out


def _eliminar_aviso_campana_bd(item_id, criterio=""):
    """Elimina o cierra el aviso en MySQL según tipo (I*/M*/J*). True si hubo cambio."""
    sid = str(item_id)
    db = None
    cur = None
    try:
        db = conectar_mysql(incluir_bd=True)
        cur = db.cursor()
        if sid.startswith("I"):
            cur.execute("DELETE FROM incidencias WHERE id=%s", (int(sid[1:]),))
        elif sid.startswith("M"):
            cur.execute("DELETE FROM mensajes_docente WHERE id=%s", (int(sid[1:]),))
        elif sid.startswith("J"):
            cur.execute(
                "UPDATE justificantes SET estado='Validado', visto_direccion=1 WHERE id=%s",
                (int(sid[1:]),),
            )
        else:
            # Aviso de faltas/retardos: no se borra asistencia aquí
            return False
        db.commit()
        return True
    except (MySQLError, ValueError, TypeError):
        return False
    finally:
        cerrar_conexion(db, cur)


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


def obtener_datos_campanas_mysql(grupos_filtro=None, forzar=False):
    """Consulta MySQL y devuelve (conteos, listas_por_color, lunes_str, domingo_str).

    Usa una sola conexión y cache breve para no demorar cada reconstrucción del panel.
    """
    global _CAMPANAS_CACHE
    lunes_str, domingo_str = obtener_rango_semana_actual()
    clave = (lunes_str, tuple(grupos_filtro) if grupos_filtro else None)
    ahora = _monotonic()
    if (
        not forzar
        and _CAMPANAS_CACHE
        and _CAMPANAS_CACHE[1] == clave
        and (ahora - _CAMPANAS_CACHE[0]) < 45.0
    ):
        return _CAMPANAS_CACHE[2]

    alumnos = []
    asistencias_semana = {}
    listas = {"verde": [], "amarillo": [], "rojo": []}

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

        listas = clasificar_alumnos_campanas(alumnos, asistencias_semana)

        # Incidencias pendientes → campanas (cada una aparte, ID I{n})
        try:
            if grupos_filtro:
                ph = ",".join(["%s"] * len(grupos_filtro))
                cur.execute(
                    f"""
                    SELECT i.id, a.nombre, a.grupo, i.tipo, i.fecha, COALESCE(i.gravedad,'Leve')
                    FROM incidencias i
                    JOIN alumnos a ON a.id = i.alumno_id
                    WHERE i.estado='Pendiente' AND a.grupo IN ({ph})
                    ORDER BY i.id DESC LIMIT 120
                    """,
                    tuple(grupos_filtro),
                )
            else:
                cur.execute(
                    """
                    SELECT i.id, a.nombre, a.grupo, i.tipo, i.fecha, COALESCE(i.gravedad,'Leve')
                    FROM incidencias i
                    JOIN alumnos a ON a.id = i.alumno_id
                    WHERE i.estado='Pendiente'
                    ORDER BY i.id DESC LIMIT 120
                    """
                )
            for iid, nombre, grupo, tipo, fecha_i, grav in cur.fetchall():
                g = str(grav or "Leve").strip().upper()
                if g == "GRAVE":
                    destino, criterio = "rojo", f"⚠ Incidencia GRAVE · {tipo} ({fecha_i})"
                else:
                    etiqueta = "Moderada" if g.startswith("MODER") else "Leve"
                    destino, criterio = "amarillo", f"Incidencia {etiqueta} · {tipo} ({fecha_i})"
                listas[destino].append((f"I{iid}", nombre, grupo, 0, 0, criterio))
        except MySQLError:
            pass

        # Mensajes y avisos pendientes → campana verde (además de 1 falta semanal)
        if not grupos_filtro:
            try:
                cur.execute(
                    "SELECT id, docente, asunto, fecha FROM mensajes_docente "
                    "WHERE estado='Enviado' ORDER BY id DESC LIMIT 40"
                )
                for mid, docente, asunto, fecha_m in cur.fetchall():
                    listas["verde"].append(
                        (
                            f"M{mid}",
                            f"✉ {asunto}",
                            "Mensaje",
                            0,
                            0,
                            f"De {docente} · {fecha_m}",
                        )
                    )
            except MySQLError:
                pass
            try:
                cur.execute(
                    "SELECT j.id, COALESCE(a.nombre, j.alumno), j.grupo, j.fecha, j.motivo "
                    "FROM justificantes j LEFT JOIN alumnos a ON a.id = j.alumno_id "
                    "WHERE j.estado='Pendiente' OR COALESCE(j.visto_direccion,1)=0 "
                    "ORDER BY j.id DESC LIMIT 40"
                )
                for jid, alumno, grupo, fecha_j, motivo in cur.fetchall():
                    listas["verde"].append(
                        (
                            f"J{jid}",
                            alumno,
                            grupo or "—",
                            0,
                            0,
                            f"Aviso justificante · {motivo} ({fecha_j})",
                        )
                    )
            except MySQLError:
                pass
    except MySQLError:
        pass
    finally:
        cerrar_conexion(db, cur)

    listas = _filtrar_avisos_descartados(listas, lunes_str, grupos_filtro)
    conteos = {k: len(v) for k, v in listas.items()}
    payload = (conteos, listas, lunes_str, domingo_str)
    _CAMPANAS_CACHE = (ahora, clave, payload)
    return payload


def _refrescar_campanas_ui(app):
    """Actualiza números de las 3 campanas sin reconstruir el panel."""
    refs = getattr(app, "_botones_campanas", None) or {}
    if not refs:
        return None
    gf = getattr(app, "_campanas_grupos_filtro", None)
    try:
        conteos, listas, lunes_str, domingo_str = obtener_datos_campanas_mysql(
            grupos_filtro=gf, forzar=True
        )
    except Exception:
        return None
    visibles = _conteos_campanas_visibles(conteos, listas, lunes_str, gf)
    app._campanas_snapshot = {
        "conteos": conteos,
        "conteos_visibles": visibles,
        "listas": listas,
        "lunes": lunes_str,
        "domingo": domingo_str,
    }
    for clave, btn in refs.items():
        cant = int((visibles or {}).get(clave, 0) or 0)
        try:
            if btn.winfo_exists():
                btn.configure(text=f"🔔 {cant}" if cant else "🔔")
        except tk.TclError:
            pass
    return app._campanas_snapshot


def _cancelar_reloj_barra(app):
    job = getattr(app, "_reloj_barra_job", None)
    if job is not None:
        try:
            app.root.after_cancel(job)
        except Exception:
            pass
        app._reloj_barra_job = None


def crear_reloj_barra_superior(app, parent):
    """Fecha + hora en vivo junto a las campanas (Dirección y Docente)."""
    _cancelar_reloj_barra(app)
    bg = parent.cget("bg") if hasattr(parent, "cget") else getattr(app, "WHITE", "#FFFFFF")
    fg = getattr(app, "MUTED", "#475569")
    lbl = tk.Label(
        parent,
        text=datetime.now().strftime("%d/%m/%Y  %H:%M:%S"),
        bg=bg,
        fg=fg,
        font=("Segoe UI", 9, "bold"),
    )
    app._lbl_reloj_barra = lbl

    def _tick():
        app._reloj_barra_job = None
        try:
            if not lbl.winfo_exists():
                return
            lbl.configure(text=datetime.now().strftime("%d/%m/%Y  %H:%M:%S"))
        except tk.TclError:
            return
        try:
            app._reloj_barra_job = app.root.after(1000, _tick)
        except tk.TclError:
            app._reloj_barra_job = None

    try:
        app._reloj_barra_job = app.root.after(1000, _tick)
    except tk.TclError:
        app._reloj_barra_job = None
    return lbl


def crear_barra_campanas_semaforo(app, parent, grupos_filtro=None):
    """Crea los 3 botones con signo de campana solo en color, sin recuadro ni fondo."""
    app._campanas_grupos_filtro = grupos_filtro
    conteos, listas, lunes_str, domingo_str = obtener_datos_campanas_mysql(
        grupos_filtro=grupos_filtro, forzar=True
    )
    visibles = _conteos_campanas_visibles(conteos, listas, lunes_str, grupos_filtro)
    app._campanas_snapshot = {
        "conteos": conteos,
        "conteos_visibles": visibles,
        "listas": listas,
        "lunes": lunes_str,
        "domingo": domingo_str,
    }
    bg_barra = parent.cget("bg") if hasattr(parent, "cget") else app.WHITE
    cols_camp = colores_campana_semaforo(getattr(app, "modo_oscuro", False))

    config_botones = [
        (
            "verde",
            cols_camp["verde"],
            app.GREEN_SOFT,
            "Aviso Verde · pendientes suaves",
            "1 falta en la semana, mensajes de docentes y justificantes por revisar",
        ),
        (
            "amarillo",
            cols_camp["amarillo"],
            app.YELLOW_SOFT,
            "Aviso Amarillo · atención",
            "2 faltas/retardos en la semana o incidencias Leve/Moderada pendientes",
        ),
        (
            "rojo",
            cols_camp["rojo"],
            app.RED_SOFT,
            "Aviso Rojo · urgencias",
            "Más de 2 faltas/retardos en la semana o incidencia GRAVE pendiente",
        ),
    ]

    contenedor = tk.Frame(parent, bg=bg_barra, bd=0, highlightthickness=0)
    app._barra_campanas = contenedor
    app._botones_campanas = {}
    for clave, col_campana, bg_aviso, titulo_modal, sub_modal in config_botones:
        cant = int((visibles or {}).get(clave, 0) or 0)
        texto_btn = f"🔔 {cant}" if cant else "🔔"

        def _abrir_notificacion(c=clave, t=titulo_modal, s=sub_modal, b_aviso=bg_aviso):
            snap = _refrescar_campanas_ui(app) or getattr(app, "_campanas_snapshot", {}) or {}
            lst = list((snap.get("listas") or {}).get(c, []))
            lun = snap.get("lunes") or lunes_str
            dom = snap.get("domingo") or domingo_str
            marcar_campana_vista(lun, c, lst, grupos_filtro)
            # Quita el badge de inmediato (ya leída); vuelve si hay avisos nuevos
            try:
                btn_ref = (getattr(app, "_botones_campanas", None) or {}).get(c)
                if btn_ref is not None and btn_ref.winfo_exists():
                    btn_ref.configure(text="🔔")
            except tk.TclError:
                pass
            if isinstance(getattr(app, "_campanas_snapshot", None), dict):
                vis = dict(app._campanas_snapshot.get("conteos_visibles") or {})
                vis[c] = 0
                app._campanas_snapshot["conteos_visibles"] = vis

            win = tk.Toplevel(app.root)
            win.title(t)
            win.configure(bg=app.BG)
            win.transient(app.root)
            try:
                sw = max(800, int(app.root.winfo_screenwidth() * 0.72))
                sh = max(520, int(app.root.winfo_screenheight() * 0.70))
                win.geometry(f"{min(sw, 1100)}x{min(sh, 700)}")
                win.minsize(760, 480)
            except tk.TclError:
                win.geometry("900x560")

            head = tk.Frame(win, bg=app.NAVY, padx=16, pady=12)
            head.pack(fill="x")
            tk.Label(head, text=t, bg=app.NAVY, fg=app.TEXT_NAV, font=("Segoe UI", 12, "bold")).pack(anchor="w")

            body = tk.Frame(win, bg=app.BG, padx=16, pady=12)
            body.pack(fill="both", expand=True)

            lbl_total = tk.Label(
                body,
                text=f"Total en esta notificación: {len(lst)} aviso(s)",
                bg=b_aviso,
                fg=texto_legible_sobre(b_aviso),
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=6,
                anchor="w",
            )
            lbl_total.pack(fill="x", pady=(0, 8))

            frame_t = tk.Frame(body, bg=app.WHITE, highlightbackground=app.BORDER, highlightthickness=1)
            frame_t.pack(fill="both", expand=True)
            canvas = tk.Canvas(frame_t, bg=app.WHITE, highlightthickness=0, bd=0)
            vs = ttk.Scrollbar(frame_t, orient="vertical", command=canvas.yview)
            lista_box = tk.Frame(canvas, bg=app.WHITE)
            lista_box.bind(
                "<Configure>",
                lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
            )
            win_lista = canvas.create_window((0, 0), window=lista_box, anchor="nw")
            canvas.configure(yscrollcommand=vs.set)

            def _sync_ancho(event):
                canvas.itemconfigure(win_lista, width=max(1, event.width))

            canvas.bind("<Configure>", _sync_ancho)
            vs.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)

            filas_refs = []

            def _actualizar_total():
                lbl_total.configure(text=f"Total en esta notificación: {len(filas_refs)} aviso(s)")

            def _quitar_fila_ui(fila_frame, item_id):
                try:
                    fila_frame.destroy()
                except tk.TclError:
                    pass
                filas_refs[:] = [r for r in filas_refs if str(r[0]) != str(item_id)]
                _actualizar_total()
                if not filas_refs:
                    tk.Label(
                        lista_box,
                        text="No hay avisos en esta campana por ahora.",
                        bg=app.WHITE,
                        fg=app.MUTED,
                        font=("Segoe UI", 9),
                        padx=12,
                        pady=16,
                        anchor="w",
                    ).pack(fill="x")
                _refrescar_campanas_ui(app)

            def _eliminar_fila(fila, fila_frame):
                item_id = fila[0]
                nombre = fila[1]
                criterio = fila[5] if len(fila) > 5 else ""
                sid = str(item_id)
                es_docente = grupos_filtro is not None
                # Dirección: borra/cierra en BD. Docente o aviso de faltas: solo lo quita de la campana.
                borrar_bd = (not es_docente) and sid.startswith(("I", "M", "J"))
                if borrar_bd:
                    tipo = "incidencia" if sid.startswith("I") else (
                        "mensaje" if sid.startswith("M") else "justificante"
                    )
                    if not messagebox.askyesno(
                        "Eliminar aviso",
                        f"¿Eliminar este {tipo}?\n\n{nombre}\n{criterio}",
                        parent=win,
                    ):
                        return
                    if not _eliminar_aviso_campana_bd(sid, criterio):
                        messagebox.showerror("Error", "No se pudo eliminar el aviso.", parent=win)
                        return
                else:
                    if not messagebox.askyesno(
                        "Quitar de la campana",
                        f"¿Quitar este aviso de la campana?\n\n{nombre}\n{criterio}",
                        parent=win,
                    ):
                        return
                    descartar_aviso_campana(lun, c, sid, grupos_filtro)
                _invalidar_caches_ui(app)
                queda = [r for r in filas_refs if str(r[0]) != sid]
                marcar_campana_vista(lun, c, queda, grupos_filtro)
                _quitar_fila_ui(fila_frame, sid)
                if hasattr(app, "_refrescar_dashboard_inicio_live"):
                    try:
                        app._refrescar_dashboard_inicio_live()
                    except Exception:
                        pass

            def _pintar_filas(datos):
                for w in lista_box.winfo_children():
                    w.destroy()
                filas_refs.clear()
                if not datos:
                    tk.Label(
                        lista_box,
                        text="No hay avisos en esta campana por ahora.",
                        bg=app.WHITE,
                        fg=app.MUTED,
                        font=("Segoe UI", 9),
                        padx=12,
                        pady=16,
                        anchor="w",
                    ).pack(fill="x")
                    _actualizar_total()
                    return
                for idx, fila in enumerate(datos):
                    filas_refs.append(fila)
                    bg_fila = app.BG if idx % 2 else app.WHITE
                    row = tk.Frame(lista_box, bg=bg_fila, padx=10, pady=8)
                    row.pack(fill="x", padx=4, pady=2)
                    info = tk.Frame(row, bg=bg_fila)
                    info.pack(side="left", fill="both", expand=True)
                    cab = f"{fila[1]}  ·  {fila[2]}  ·  ID {fila[0]}"
                    tk.Label(
                        info,
                        text=cab,
                        bg=bg_fila,
                        fg=texto_legible_sobre(bg_fila),
                        font=("Segoe UI", 9, "bold"),
                        anchor="w",
                        justify="left",
                    ).pack(fill="x")
                    detalle = (
                        f"Ret. sem.: {fila[3]}   Fal. sem.: {fila[4]}   ·   {fila[5]}"
                        if len(fila) > 5
                        else str(fila)
                    )
                    tk.Label(
                        info,
                        text=detalle,
                        bg=bg_fila,
                        fg=app.MUTED,
                        font=("Segoe UI", 8),
                        anchor="w",
                        justify="left",
                        wraplength=720,
                    ).pack(fill="x", pady=(2, 0))
                    tk.Button(
                        row,
                        text="🗑",
                        command=lambda f=fila, fr=row: _eliminar_fila(f, fr),
                        bg=bg_fila,
                        fg=app.RED if hasattr(app, "RED") else "#DC2626",
                        activebackground=bg_fila,
                        activeforeground=app.RED if hasattr(app, "RED") else "#DC2626",
                        font=("Segoe UI", 12),
                        bd=0,
                        padx=8,
                        pady=2,
                        cursor="hand2",
                        relief="flat",
                        highlightthickness=0,
                    ).pack(side="right", padx=(8, 0))

            _pintar_filas(lst)

            pie = tk.Frame(win, bg=app.WHITE, padx=16, pady=10, highlightbackground=app.BORDER, highlightthickness=1)
            pie.pack(fill="x")

            def _ir_destino():
                win.destroy()
                es_docente = grupos_filtro is not None
                actuales = list(filas_refs)
                if es_docente:
                    if c in ("rojo", "amarillo") and any("Incidencia" in str(x[5]) for x in actuales):
                        dest = "Reportar Incidencia"
                    elif c == "verde" and any(str(x[0]).startswith("J") for x in actuales):
                        dest = "Justificantes"
                    else:
                        dest = "Historial de Asistencia"
                elif c == "verde" and any(str(x[0]).startswith("M") for x in actuales):
                    dest = "Mensajes de Docentes"
                elif c == "verde" and any(str(x[0]).startswith("J") for x in actuales):
                    dest = "Justificantes"
                elif c in ("rojo", "amarillo") and any("Incidencia" in str(x[5]) for x in actuales):
                    dest = "Conducta / Incidencias"
                else:
                    dest = "Gestión Docentes, Alumnos y Grupos"
                if hasattr(app, "mostrar"):
                    app.mostrar(dest)

            tk.Button(
                pie,
                text="Abrir sección",
                command=_ir_destino,
                bg=app.PURPLE,
                fg=texto_legible_sobre(app.PURPLE),
                font=("Segoe UI", 9, "bold"),
                bd=0,
                padx=14,
                pady=7,
                cursor="hand2",
                relief="flat",
            ).pack(side="left")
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
            font=("Segoe UI", 11, "bold"),
            bd=0,
            padx=6,
            pady=4,
            relief="flat",
            cursor="hand2",
            highlightthickness=0,
        )
        btn._paec_fg_fijo = True
        btn._paec_campana = clave
        app._botones_campanas[clave] = btn
        btn.configure(command=_abrir_notificacion)
        btn.pack(side="left", padx=(0, 6), pady=2)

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


# Encabezados del Excel escolar de alumnos (mismas etiquetas para alumno y tutor).
COLUMNAS_ALUMNOS_EXCEL = [
    "Apellido Paterno",
    "Apellido Materno",
    "Nombre(s)",
    "Grado",
    "Grupo",
    "Apellido Paterno",
    "Apellido Materno",
    "Nombre(s)",
]
# Variante con tutores etiquetados (plantilla CSV sin columnas duplicadas).
COLUMNAS_ALUMNOS_EXCEL_CSV = [
    "Apellido Paterno",
    "Apellido Materno",
    "Nombre(s)",
    "Grado",
    "Grupo",
    "Apellido Paterno Tutor",
    "Apellido Materno Tutor",
    "Nombre(s) Tutor",
]


def _unir_nombre_partes(*partes):
    return " ".join(p.strip() for p in partes if p and str(p).strip()).strip()


def nombre_completo_alumno(apellido_paterno, apellido_materno, nombres):
    """Nombre para listados: Nombre(s) + apellidos (compatible con el orden actual del sistema)."""
    return _unir_nombre_partes(nombres, apellido_paterno, apellido_materno)


def nombre_completo_tutor(apellido_paterno, apellido_materno, nombres):
    return _unir_nombre_partes(nombres, apellido_paterno, apellido_materno)


def normalizar_grado_desde_excel(valor_grado):
    """Convierte '1', '1°', '1º', 'primero' → '1°' (o None si no es válido)."""
    s = str(valor_grado or "").strip()
    if not s:
        return None
    ya = _normalizar_a_grado(s)
    if ya:
        return ya
    m = re.search(r"([1-6])", s)
    if m:
        return f"{m.group(1)}°"
    return None


def normalizar_letra_grupo(valor_grupo):
    s = str(valor_grupo or "").strip().upper()
    if not s:
        return ""
    m = re.search(r"([A-ZÁÉÍÓÚÑ])", s)
    return m.group(1) if m else s[:1]


def _es_encabezado_alumnos_excel(fila):
    if not fila or len(fila) < 5:
        return False
    c = [_sin_acentos(x).casefold().replace("(s)", "").strip() for x in fila[:5]]
    return (
        "apellido" in c[0] and "paterno" in c[0]
        and "apellido" in c[1]
        and "nombre" in c[2]
        and "grado" in c[3]
        and "grupo" in c[4]
    )


def parsear_filas_masivas(texto_csv, encabezados_esperados):
    """Parsea texto CSV (o pegado desde Excel/bloc) y omite la fila de encabezado si coincide."""
    limpio = texto_csv.strip()
    if not limpio:
        return []
    # Quita la marca ilustrativa "ejemplo" si viene al inicio
    lineas_txt = limpio.splitlines()
    if lineas_txt and lineas_txt[0].strip().casefold() == "ejemplo":
        limpio = "\n".join(lineas_txt[1:]).strip()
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
    if (
        _es_encabezado_alumnos_excel(filas[0])
        or primera_lower == esperados_lower
        or (
            len(primera_lower) >= 2
            and len(esperados_lower) >= 2
            and primera_lower[0] == esperados_lower[0]
            and primera_lower[1] == esperados_lower[1]
        )
    ):
        filas = filas[1:]
    return filas


def leer_filas_excel_alumnos(ruta):
    """Lee todas las hojas de un Excel escolar y devuelve filas de 8 columnas (sin encabezados)."""
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise RuntimeError("Para cargar Excel instala openpyxl:\n  pip install openpyxl") from e

    wb = load_workbook(ruta, read_only=True, data_only=True)
    filas = []
    for hoja in wb.worksheets:
        for row in hoja.iter_rows(values_only=True):
            celdas = [("" if v is None else str(v).strip()) for v in row]
            if not any(celdas):
                continue
            # Tomar solo las primeras 8 columnas relevantes
            celdas = (celdas + [""] * 8)[:8]
            if _es_encabezado_alumnos_excel(celdas):
                continue
            # Fila vacía de nombres
            if not any(celdas[:3]):
                continue
            filas.append(celdas)
    wb.close()
    return filas


def guardar_plantilla_alumnos_excel(ruta, ejemplo_filas=None):
    """Genera plantilla .xlsx con el formato institucional (8 columnas, hojas 1 A … 6 A)."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as e:
        raise RuntimeError("Para generar la plantilla Excel instala openpyxl:\n  pip install openpyxl") from e

    wb = Workbook()
    # Quitar hoja por defecto y crear 1 A … 6 A
    wb.remove(wb.active)
    fill = PatternFill("solid", fgColor="6B7280")
    font_h = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
    ejemplos = ejemplo_filas or [
        ["AGUILAR", "CAMACHO", "EMILIANO", "1", "A", "AGUILAR", "SANCHEZ", "ANA LAURA"],
        ["ALVARADO", "CERVANTES", "XIMENA", "1", "A", "CERVANTES", "MORALES", "MARIA"],
    ]
    for grado in range(1, 7):
        ws = wb.create_sheet(f"{grado} A")
        for i, h in enumerate(COLUMNAS_ALUMNOS_EXCEL, start=1):
            cell = ws.cell(1, i, h)
            cell.fill = fill
            cell.font = font_h
            cell.alignment = Alignment(horizontal="center")
        if grado == 1:
            for r, fila in enumerate(ejemplos, start=2):
                for c, val in enumerate(fila, start=1):
                    ws.cell(r, c, val)
        from openpyxl.utils import get_column_letter
        for i, ancho in enumerate([18, 18, 22, 10, 10, 18, 18, 22], start=1):
            ws.column_dimensions[get_column_letter(i)].width = ancho
    wb.save(ruta)


def abrir_modal_carga_masiva(
    parent_app,
    titulo,
    descripcion,
    columnas_csv,
    ejemplo_filas,
    callback_procesar,
    aceptar_excel=False,
    plantilla_alumnos_excel=False,
):
    """Ventana modal reutilizable para importar registros en lote desde archivo CSV/Excel o texto pegado."""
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
    win.geometry("720x560")
    win.minsize(520, 420)

    franja = tk.Frame(win, bg=navy, padx=18, pady=12)
    franja.pack(fill="x")
    tk.Label(franja, text=titulo, bg=navy, fg=parent_app.TEXT_NAV, font=("Segoe UI", 13, "bold")).pack(anchor="w")
    if (descripcion or "").strip():
        tk.Label(
            franja,
            text=descripcion,
            bg=navy,
            fg=teal,
            font=("Segoe UI", 9),
            wraplength=660,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))
    tk.Frame(win, bg=gold, height=2).pack(fill="x")

    cuerpo = tk.Frame(win, bg=bg, padx=18, pady=14)
    cuerpo.pack(fill="both", expand=True)

    orden_cols = " → ".join(columnas_csv)
    tk.Label(
        cuerpo,
        text=orden_cols,
        bg=bg,
        fg=fg_main,
        font=("Segoe UI", 9, "bold"),
        wraplength=660,
        justify="left",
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

    if plantilla_alumnos_excel and ejemplo_filas:
        # Solo una muestra breve: "ejemplo" + una fila
        texto_ejemplo = "ejemplo\n" + ",".join(str(x) for x in ejemplo_filas[0])
    else:
        texto_ejemplo = "\n".join([",".join(columnas_csv)] + [",".join(str(x) for x in f) for f in ejemplo_filas])
    txt.insert("1.0", texto_ejemplo)
    estado_excel = {"filas": None}  # si se carga .xlsx, se usa directo sin reparsear el Text

    def _filas_a_texto(filas):
        lineas = [",".join(COLUMNAS_ALUMNOS_EXCEL_CSV if plantilla_alumnos_excel else columnas_csv)]
        for f in filas:
            lineas.append(",".join(str(c) for c in f))
        return "\n".join(lineas)

    def cargar_archivo():
        tipos = [("Archivos CSV", "*.csv"), ("Archivos de texto", "*.txt"), ("Todos los archivos", "*.*")]
        if aceptar_excel:
            tipos = [
                ("Excel / CSV", "*.xlsx *.xls *.csv"),
                ("Excel", "*.xlsx *.xls"),
                ("CSV", "*.csv"),
                ("Todos los archivos", "*.*"),
            ]
        ruta = filedialog.askopenfilename(parent=win, title="Seleccionar archivo", filetypes=tipos)
        if not ruta:
            return
        try:
            if aceptar_excel and ruta.lower().endswith((".xlsx", ".xls")):
                filas = leer_filas_excel_alumnos(ruta)
                if not filas:
                    messagebox.showwarning("Sin datos", "El Excel no tiene filas de alumnos legibles.", parent=win)
                    return
                estado_excel["filas"] = filas
                txt.delete("1.0", "end")
                txt.insert("1.0", _filas_a_texto(filas))
                messagebox.showinfo(
                    "Excel cargado",
                    f"Se leyeron {len(filas)} alumno(s) de todas las hojas del archivo.",
                    parent=win,
                )
            else:
                estado_excel["filas"] = None
                contenido = Path(ruta).read_text(encoding="utf-8-sig")
                txt.delete("1.0", "end")
                txt.insert("1.0", contenido)
        except (OSError, RuntimeError) as e:
            messagebox.showerror("Error al leer archivo", str(e), parent=win)

    def descargar_plantilla():
        if plantilla_alumnos_excel:
            ruta = filedialog.asksaveasfilename(
                parent=win,
                title="Guardar plantilla Excel",
                defaultextension=".xlsx",
                initialfile="plantilla_alumnos.xlsx",
                filetypes=[("Excel", "*.xlsx")],
            )
            if not ruta:
                return
            try:
                if not ruta.lower().endswith(".xlsx"):
                    ruta += ".xlsx"
                guardar_plantilla_alumnos_excel(ruta, ejemplo_filas)
                messagebox.showinfo("Plantilla guardada", f"Plantilla Excel creada en:\n{ruta}", parent=win)
            except (OSError, RuntimeError) as e:
                messagebox.showerror("Error al guardar", str(e), parent=win)
            return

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

    btn_cargar = "Cargar Excel / CSV" if aceptar_excel else "Cargar CSV"
    parent_app.boton(barra_arch, btn_cargar, cargar_archivo, dark, parent_app.TEXT_NAV, True).pack(side="left", padx=(0, 8))
    parent_app.boton(barra_arch, "Descargar plantilla", descargar_plantilla, parent_app.BLUE_SOFT, texto_legible_sobre(parent_app.BLUE_SOFT), True).pack(side="left")

    pie = tk.Frame(win, bg=white, padx=18, pady=12, highlightbackground=border, highlightthickness=1)
    pie.pack(fill="x", side="bottom")

    def ejecutar():
        filas = estado_excel["filas"]
        if filas is None:
            filas = parsear_filas_masivas(txt.get("1.0", "end"), columnas_csv)
        if not filas:
            messagebox.showwarning("Sin datos", "Agrega al menos una fila válida para importar.", parent=win)
            return
        resumen = callback_procesar(filas)
        if resumen is not None:
            win.destroy()

    def _invalidar_cache_excel(_event=None):
        estado_excel["filas"] = None

    txt.bind("<Key>", _invalidar_cache_excel)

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
        "nota": f"Reporte de incidencias de conducta registradas en el {NOMBRE_SISTEMA}.",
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
        doc.texto(mi, 42, NOMBRE_SISTEMA, 9, color="#E2E8F0")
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
        pie = f"{NOMBRE_ESCUELA} · {NOMBRE_SISTEMA}"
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


# ----------------------------------------------------------
# Glosario bilingüe (visor PDF interno)
# pymupdf/fitz se empaqueta en el Setup; el PC destino no necesita pip.
# ----------------------------------------------------------
try:
    import fitz as _FITZ_GLOSARIO  # PyMuPDF (incluido en el instalador)
except ImportError:
    _FITZ_GLOSARIO = None

GLOSARIO_ARCHIVOS = (
    ("Español", "glosario_espanol.pdf"),
    ("Inglés", "glosario_ingles.pdf"),
)


def _ruta_glosario_pdf(nombre_archivo):
    """Busca el PDF del glosario en recursos embebidos o junto al proyecto."""
    candidatos = [
        os.path.join(DIR_RECURSOS, "assets", "glosario", nombre_archivo),
        os.path.join(BASE_DIR, "assets", "glosario", nombre_archivo),
        os.path.join(os.path.dirname(BASE_DIR), "assets", "glosario", nombre_archivo),
    ]
    for ruta in candidatos:
        if os.path.isfile(ruta):
            return ruta
    return candidatos[0]


def _cerrar_doc_glosario(app):
    doc = getattr(app, "_glosario_doc", None)
    if doc is not None:
        try:
            doc.close()
        except Exception:
            pass
    app._glosario_doc = None
    app._glosario_ruta = None


def montar_pagina_glosario_bilingue(app):
    """Página compartida Dirección/Docente: cambia entre PDF ES/EN con visor interno."""
    from PIL import Image, ImageTk

    fitz = _FITZ_GLOSARIO

    pad = 10 if getattr(app, "compacto", False) else 18
    _cerrar_doc_glosario(app)

    sec = app.seccion(app.contenido, "Glosario bilingüe · consulta dentro del sistema")
    sec.pack(fill="both", expand=True, padx=pad, pady=(14, 10))
    box = sec.body

    tk.Label(
        box,
        text="Selecciona el idioma del glosario. Puedes navegar páginas y ampliar sin salir de la aplicación.",
        bg=app.WHITE,
        fg=app.MUTED,
        font=("Segoe UI", 9),
        wraplength=max(260, app._ancho_area_contenido() - 80),
        justify="left",
    ).pack(anchor="w", pady=(0, 10))

    estado = {
        "idioma": "Español",
        "pagina": 0,
        "zoom": 1.45,  # un poco más grande por defecto
        "photo": None,
        "img_w": 0,
        "img_h": 0,
    }

    barra = tk.Frame(box, bg=app.WHITE)
    barra.pack(fill="x", pady=(0, 8))
    btns_idioma = {}

    tools = tk.Frame(box, bg=app.WHITE)
    tools.pack(fill="x", pady=(0, 8))
    lbl_pag = tk.Label(tools, text="Página —", bg=app.WHITE, fg=texto_legible_sobre(app.WHITE), font=("Segoe UI", 9, "bold"))
    lbl_pag.pack(side="left")
    lbl_zoom = tk.Label(tools, text="145%", bg=app.WHITE, fg=app.MUTED, font=("Segoe UI", 8, "bold"))
    lbl_zoom.pack(side="right")

    visor_wrap = tk.Frame(box, bg=app.BG, highlightbackground=app.BORDER, highlightthickness=1)
    visor_wrap.pack(fill="both", expand=True)
    canvas = tk.Canvas(visor_wrap, bg=app.BG, highlightthickness=0, bd=0, height=560)
    vsb = ttk.Scrollbar(visor_wrap, orient="vertical", command=canvas.yview)
    hsb = ttk.Scrollbar(visor_wrap, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    vsb.pack(side="right", fill="y")
    hsb.pack(side="bottom", fill="x")
    canvas.pack(side="left", fill="both", expand=True)
    # Ancla superior-centro para centrar horizontalmente
    img_id = canvas.create_image(0, 12, anchor="n")

    def _ruta_actual():
        for nombre, archivo in GLOSARIO_ARCHIVOS:
            if nombre == estado["idioma"]:
                return _ruta_glosario_pdf(archivo)
        return _ruta_glosario_pdf(GLOSARIO_ARCHIVOS[0][1])

    def _asegurar_doc():
        ruta = _ruta_actual()
        if not os.path.isfile(ruta):
            return None, ruta
        if fitz is None:
            return None, ruta
        if getattr(app, "_glosario_ruta", None) != ruta or getattr(app, "_glosario_doc", None) is None:
            _cerrar_doc_glosario(app)
            try:
                app._glosario_doc = fitz.open(ruta)
                app._glosario_ruta = ruta
            except Exception:
                app._glosario_doc = None
                app._glosario_ruta = None
                return None, ruta
        return app._glosario_doc, ruta

    def _centrar_en_canvas():
        """Coloca la página centrada en el ancho visible del visor."""
        try:
            canvas.update_idletasks()
            cw = max(1, int(canvas.winfo_width() or 1))
            ch = max(1, int(canvas.winfo_height() or 1))
            iw = int(estado.get("img_w") or 0)
            ih = int(estado.get("img_h") or 0)
            if iw <= 0 or ih <= 0:
                return
            # Con anchor="n": x = centro horizontal
            x = max(iw // 2 + 12, cw // 2)
            y = 12
            canvas.coords(img_id, x, y)
            region_w = max(cw, iw + 24)
            region_h = max(ch, ih + 24)
            canvas.configure(scrollregion=(0, 0, region_w, region_h))
        except tk.TclError:
            pass

    def _pintar():
        doc, ruta = _asegurar_doc()
        canvas.delete("msg")
        if doc is None:
            canvas.itemconfigure(img_id, image="")
            estado["photo"] = None
            estado["img_w"] = estado["img_h"] = 0
            msg = (
                "No se encontró el archivo del glosario en esta instalación.\n"
                "Reinstala con el Setup oficial o usa «Abrir externo» si el PDF está en el equipo."
                if not os.path.isfile(ruta)
                else "El visor interno no está disponible en esta instalación.\n"
                "Usa «Abrir externo» o reinstala el programa con el Setup completo."
            )
            canvas.create_text(
                max(24, int(canvas.winfo_width() or 400) // 2),
                24,
                anchor="n",
                text=msg,
                fill=app.MUTED,
                font=("Segoe UI", 10),
                width=max(200, int(canvas.winfo_width() or 400) - 40),
                tags="msg",
                justify="center",
            )
            lbl_pag.configure(text="Página —")
            canvas.configure(scrollregion=(0, 0, 400, 200))
            return
        total = max(1, int(doc.page_count or 1))
        estado["pagina"] = max(0, min(int(estado["pagina"]), total - 1))
        try:
            page = doc.load_page(estado["pagina"])
            mat = fitz.Matrix(estado["zoom"], estado["zoom"])
            pix = page.get_pixmap(matrix=mat, alpha=False)
            modo = "RGB" if pix.n < 4 else "RGBA"
            img = Image.frombytes(modo, (pix.width, pix.height), pix.samples)
            photo = ImageTk.PhotoImage(img)
            estado["photo"] = photo
            estado["img_w"] = int(pix.width)
            estado["img_h"] = int(pix.height)
            app._glosario_photo = photo  # evita GC
            canvas.itemconfigure(img_id, image=photo)
            _centrar_en_canvas()
            canvas.yview_moveto(0)
            canvas.xview_moveto(0)
        except Exception as e:
            canvas.itemconfigure(img_id, image="")
            estado["img_w"] = estado["img_h"] = 0
            canvas.create_text(
                max(24, int(canvas.winfo_width() or 400) // 2),
                24,
                anchor="n",
                text=f"No se pudo renderizar la página:\n{e}",
                fill=app.MUTED,
                font=("Segoe UI", 10),
                tags="msg",
                justify="center",
            )
        lbl_pag.configure(text=f"Página {estado['pagina'] + 1} / {total}")
        lbl_zoom.configure(text=f"{int(round(estado['zoom'] * 100))}%")
        _actualizar_btns_idioma()

    def _actualizar_btns_idioma():
        for nombre, btn in btns_idioma.items():
            activo = nombre == estado["idioma"]
            try:
                btn.configure(
                    bg=app.PURPLE if activo else app.BG,
                    fg=texto_legible_sobre(app.PURPLE) if activo else texto_legible_sobre(app.BG),
                )
            except tk.TclError:
                pass

    def _cambiar_idioma(nombre):
        if estado["idioma"] == nombre:
            return
        estado["idioma"] = nombre
        estado["pagina"] = 0
        _pintar()

    def _pagina(delta):
        estado["pagina"] = int(estado["pagina"]) + int(delta)
        _pintar()

    def _zoom(factor):
        estado["zoom"] = max(0.7, min(2.8, float(estado["zoom"]) * float(factor)))
        _pintar()

    def _abrir_externo():
        ruta = _ruta_actual()
        if not os.path.isfile(ruta):
            messagebox.showerror("Glosario", f"No se encontró el archivo:\n{ruta}", parent=app.root)
            return
        abrir_pdf(ruta)

    for nombre, _archivo in GLOSARIO_ARCHIVOS:
        btn = app.boton(
            barra,
            f"📘 {nombre}" if nombre == "Español" else f"📗 {nombre}",
            lambda n=nombre: _cambiar_idioma(n),
            app.BG,
            texto_legible_sobre(app.BG),
            True,
        )
        btn.pack(side="left", padx=(0, 8))
        btns_idioma[nombre] = btn

    app.boton(barra, "Abrir externo", _abrir_externo, app.TEAL, texto_legible_sobre(app.TEAL), True).pack(side="right")

    app.boton(tools, "◀ Anterior", lambda: _pagina(-1), app.BG, texto_legible_sobre(app.BG), True).pack(side="left", padx=(12, 4))
    app.boton(tools, "Siguiente ▶", lambda: _pagina(1), app.BG, texto_legible_sobre(app.BG), True).pack(side="left", padx=4)
    app.boton(tools, "−", lambda: _zoom(1 / 1.2), app.BG, texto_legible_sobre(app.BG), True).pack(side="right", padx=(4, 8))
    app.boton(tools, "+", lambda: _zoom(1.2), app.BG, texto_legible_sobre(app.BG), True).pack(side="right", padx=4)

    def _wheel(event):
        try:
            if event.state & 0x0004:  # Ctrl + rueda = zoom
                _zoom(1.1 if event.delta > 0 else 1 / 1.1)
                return
            if event.delta:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            elif getattr(event, "num", None) == 4:
                canvas.yview_scroll(-1, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(1, "units")
        except tk.TclError:
            pass

    def _on_resize_canvas(_event=None):
        _centrar_en_canvas()

    canvas.bind("<MouseWheel>", _wheel)
    canvas.bind("<Button-4>", _wheel)
    canvas.bind("<Button-5>", _wheel)
    canvas.bind("<Configure>", _on_resize_canvas)
    app._glosario_estado = estado
    app.root.after(80, _pintar)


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
    kw.setdefault(
        "emitido_por",
        getattr(app, "nombre_usuario", None)
        or getattr(app, "usuario_login", "")
        or DIRECTOR_NOMBRE,
    )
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


def generar_excel(ruta, titulo, columnas, filas, subtitulo="", cabecera=None, hoja="Reporte"):
    """Genera un archivo .xlsx con encabezado institucional (openpyxl)."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError as e:
        raise RuntimeError(
            "Para exportar a Excel instala openpyxl:\n  pip install openpyxl"
        ) from e

    wb = Workbook()
    ws = wb.active
    ws.title = (hoja or "Reporte")[:31]
    columnas = [str(c) for c in (columnas or [])]
    filas = [[("" if v is None else str(v)) for v in f] for f in (filas or [])]

    azul = "1E3A8A"
    dorado = "C9A227"
    gris = "F1F5F9"
    borde = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )
    fill_cab = PatternFill("solid", fgColor=azul)
    fill_alt = PatternFill("solid", fgColor=gris)
    fill_meta = PatternFill("solid", fgColor="EEF2FF")
    font_blanco = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
    font_titulo = Font(name="Calibri", bold=True, size=14, color=azul)
    font_sub = Font(name="Calibri", italic=True, size=10, color="475569")
    font_meta = Font(name="Calibri", size=10, color="0F172A")
    font_celda = Font(name="Calibri", size=10)

    n_cols = max(len(columnas), 1)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
    c1 = ws.cell(1, 1, f"PRIMARIA NEZAHUALCÓYOTL · {NOMBRE_SISTEMA}")
    c1.font = Font(name="Calibri", bold=True, size=12, color="FFFFFF")
    c1.fill = fill_cab
    c1.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 22

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n_cols)
    c2 = ws.cell(2, 1, titulo)
    c2.font = font_titulo
    c2.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[2].height = 20

    fila_actual = 3
    if subtitulo:
        ws.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=n_cols)
        cs = ws.cell(fila_actual, 1, subtitulo)
        cs.font = font_sub
        fila_actual += 1

    if cabecera:
        for k, v in cabecera:
            ws.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=n_cols)
            cm = ws.cell(fila_actual, 1, f"{k}: {v}")
            cm.font = font_meta
            cm.fill = fill_meta
            fila_actual += 1

    fila_actual += 1
    for i, col in enumerate(columnas, start=1):
        cell = ws.cell(fila_actual, i, col)
        cell.font = font_blanco
        cell.fill = fill_cab
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = borde
    ws.row_dimensions[fila_actual].height = 18
    fila_enc = fila_actual
    fila_actual += 1

    for n, fila in enumerate(filas):
        for i in range(n_cols):
            val = fila[i] if i < len(fila) else ""
            cell = ws.cell(fila_actual, i + 1, val)
            cell.font = font_celda
            cell.border = borde
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if n % 2 == 0:
                cell.fill = fill_alt
            if str(val) == "Falta":
                cell.font = Font(name="Calibri", size=10, color="B91C1C", bold=True)
        fila_actual += 1

    if not filas:
        ws.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=n_cols)
        vacio = ws.cell(fila_actual, 1, "Sin registros para mostrar")
        vacio.font = font_sub
        vacio.alignment = Alignment(horizontal="center")
        fila_actual += 1

    fila_actual += 1
    ws.cell(fila_actual, 1, f"Total de registros: {len(filas)}").font = Font(name="Calibri", bold=True, size=10)
    fila_actual += 1
    ws.cell(fila_actual, 1, f"Emitido: {datetime.now():%d/%m/%Y %H:%M}").font = font_sub

    for i, col in enumerate(columnas, start=1):
        anchos = [len(str(col))]
        for f in filas[:200]:
            if i - 1 < len(f):
                anchos.append(len(str(f[i - 1])))
        ws.column_dimensions[get_column_letter(i)].width = min(42, max(10, max(anchos) + 2))

    # Franja dorada bajo el encabezado institucional
    for i in range(1, n_cols + 1):
        ws.cell(fila_enc, i).border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="medium", color=dorado),
            bottom=Side(style="thin", color="CBD5E1"),
        )

    wb.save(ruta)


def exportar_excel(app, titulo, columnas, filas, nombre_base, parent=None, subtitulo="", cabecera=None, hoja="Reporte"):
    """Pide ruta y guarda un Excel; ofrece abrirlo al terminar."""
    parent = parent or app.root
    ahora = datetime.now()
    ruta = filedialog.asksaveasfilename(
        parent=parent,
        title="Guardar reporte Excel",
        defaultextension=".xlsx",
        initialdir=BASE_DIR,
        initialfile=f"{nombre_base}_{ahora:%Y-%m-%d}.xlsx",
        filetypes=[("Libro de Excel", "*.xlsx")],
    )
    if not ruta:
        return None
    if not ruta.lower().endswith(".xlsx"):
        ruta += ".xlsx"
    try:
        generar_excel(ruta, titulo, columnas, filas, subtitulo=subtitulo, cabecera=cabecera, hoja=hoja)
    except (OSError, RuntimeError) as e:
        messagebox.showerror("Error al generar Excel", str(e), parent=parent)
        return None
    if messagebox.askyesno("Excel guardado", f"Documento guardado en:\n{ruta}\n\n¿Deseas abrirlo ahora?", parent=parent):
        abrir_pdf(ruta)  # usa el mismo opener del SO
    return ruta


def mostrar_splash_bienvenida(root, *, nombre, rol, grupo=None, modo_oscuro=False, colores=None, al_terminar=None, ms_total=2400):
    """Splash moderno a pantalla completa tras login; luego ejecuta al_terminar()."""
    pal = paleta_base_para(colores, modo_oscuro)
    navy = pal.get("NAVY", "#0B1F3A")
    dark = pal.get("DARK", "#071526")
    gold = pal.get("GOLD", "#C9A227")
    teal = pal.get("TEAL", "#0F766E")
    text_nav = pal.get("TEXT_NAV", "#F8FAFC")

    # Cubre todo el root (encima del login)
    overlay = tk.Frame(root, bg=dark)
    overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
    try:
        overlay.lift()
    except tk.TclError:
        pass

    # Ambientación: franjas laterales + acento dorado
    tk.Frame(overlay, bg=navy).place(relx=0, rely=0, relwidth=0.28, relheight=1)
    tk.Frame(overlay, bg=gold, width=4).place(relx=0.28, rely=0, relheight=1)
    tk.Frame(overlay, bg=gold).place(relx=0, rely=0, relwidth=1, relheight=0.006)

    centro = tk.Frame(overlay, bg=dark)
    centro.place(relx=0.34, rely=0.5, anchor="w")

    lbl_marca = tk.Label(
        centro,
        text="PRIMARIA NEZAHUALCÓYOTL",
        bg=dark,
        fg=gold,
        font=("Segoe UI", 11, "bold"),
        anchor="w",
    )
    lbl_marca.pack(anchor="w")

    lbl_hola = tk.Label(
        centro,
        text="Bienvenido",
        bg=dark,
        fg=text_nav,
        font=("Segoe UI", 36, "bold"),
        anchor="w",
    )
    lbl_hola.pack(anchor="w", pady=(10, 0))

    nombre_corto = (nombre or "Usuario").strip()
    if len(nombre_corto) > 42:
        nombre_corto = nombre_corto[:40] + "…"
    lbl_nombre = tk.Label(
        centro,
        text=nombre_corto,
        bg=dark,
        fg=text_nav,
        font=("Segoe UI", 18),
        anchor="w",
    )
    lbl_nombre.pack(anchor="w", pady=(4, 0))

    detalle = (rol or "Sistema escolar").strip()
    if grupo:
        detalle = f"{detalle}  ·  Grupo {grupo}"
    # Texto secundario en blanco/claro: el gris MUTED casi no se ve sobre navy/dark
    fg_secundario = text_nav
    lbl_rol = tk.Label(
        centro,
        text=detalle,
        bg=dark,
        fg=fg_secundario,
        font=("Segoe UI", 11),
        anchor="w",
    )
    lbl_rol.pack(anchor="w", pady=(14, 0))

    # Barra de progreso fina
    pista = tk.Frame(centro, bg=navy, height=4, width=360)
    pista.pack(anchor="w", pady=(28, 0))
    pista.pack_propagate(False)
    barra = tk.Frame(pista, bg=gold, height=4, width=1)
    barra.place(x=0, y=0, relheight=1)

    lbl_estado = tk.Label(
        centro,
        text="Preparando tu espacio de trabajo…",
        bg=dark,
        fg=teal if teal else text_nav,
        font=("Segoe UI", 9),
        anchor="w",
    )
    lbl_estado.pack(anchor="w", pady=(10, 0))

    pie = tk.Label(
        overlay,
        text=f"{NOMBRE_SISTEMA}  ·  {NOMBRE_ESCUELA}",
        bg=dark,
        fg=text_nav,
        font=("Segoe UI", 8),
        wraplength=520,
        justify="left",
    )
    pie.place(relx=0.34, rely=0.92, anchor="w")

    # Ocultos al inicio; aparecen en cascada
    for w in (lbl_marca, lbl_hola, lbl_nombre, lbl_rol, pista, lbl_estado):
        try:
            w.pack_forget()
        except tk.TclError:
            pass

    estado = {"job": None, "cerrado": False}
    frases = [
        "Verificando sesión…",
        "Cargando preferencias…",
        "Preparando tu espacio de trabajo…",
        "Listo",
    ]
    revelar = [
        (lbl_marca, {}),
        (lbl_hola, {"pady": (10, 0)}),
        (lbl_nombre, {"pady": (4, 0)}),
        (lbl_rol, {"pady": (14, 0)}),
        (pista, {"pady": (28, 0)}),
        (lbl_estado, {"pady": (10, 0)}),
    ]

    def _mostrar_bloque(idx=0):
        if estado["cerrado"]:
            return
        try:
            if not overlay.winfo_exists() or idx >= len(revelar):
                return
            w, kw = revelar[idx]
            w.pack(anchor="w", **kw)
        except tk.TclError:
            return
        root.after(85, lambda: _mostrar_bloque(idx + 1))

    def _animar_barra(t=0):
        if estado["cerrado"]:
            return
        try:
            if not overlay.winfo_exists() or not barra.winfo_exists():
                return
            progreso = min(1.0, t / max(ms_total - 200, 1))
            ease = 1 - (1 - progreso) ** 2.4
            barra.place_configure(width=max(4, int(360 * ease)))
            fi = min(len(frases) - 1, int(progreso * len(frases)))
            lbl_estado.configure(text=frases[fi])
            if progreso < 1.0:
                estado["job"] = root.after(28, lambda: _animar_barra(t + 28))
            else:
                _cerrar()
        except tk.TclError:
            _cerrar()

    def _cerrar():
        if estado["cerrado"]:
            return
        estado["cerrado"] = True
        job = estado.get("job")
        if job is not None:
            try:
                root.after_cancel(job)
            except Exception:
                pass
        try:
            overlay.destroy()
        except tk.TclError:
            pass
        if callable(al_terminar):
            try:
                al_terminar()
            except Exception:
                pass

    root.after(40, _mostrar_bloque)
    root.after(220, lambda: _animar_barra(0))
    root.after(ms_total + 800, _cerrar)  # tope de seguridad
    return overlay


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
        self.usuario_login = DIRECTOR_USUARIO
        self.nombre_usuario = DIRECTOR_NOMBRE
        self.rol_usuario = DIRECTOR_ROL
        self.modo_offline = False
        inicializar_bd_local()
        try:
            if hay_conexion_mysql(timeout=2, forzar=True):
                inicializar_base_datos_principal()
            else:
                self.modo_offline = True
        except Exception:
            # En equipos sin MySQL / connector incompleto la app debe abrir en offline
            self.modo_offline = True
            marcar_mysql_estado(False)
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
        # Reconstrucción completa: el remap en vivo dejaba KPI/grupos con colores del modo anterior
        _aplicar_cambio_tema_reconstruyendo(self)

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
        """Modal legible: pie fijo, mensaje multilínea y sin scroll roto en formularios cortos."""

        def _es_multilinea(etiqueta):
            e = (etiqueta or "").casefold()
            return any(
                k in e
                for k in (
                    "mensaje",
                    "descripci",
                    "nota",
                    "motivo",
                    "detalle",
                    "observ",
                    "respuesta",
                    "compromiso",
                )
            )

        n_multi = sum(1 for c in campos if _es_multilinea(c[0]))
        n_norm = max(0, len(campos) - n_multi)
        alto_ideal = 170 + n_norm * 72 + n_multi * 160
        try:
            alto_root = max(360, int(self.root.winfo_height() or 700))
            ancho_root = max(320, int(self.root.winfo_width() or 900))
            sw = max(320, int(self.root.winfo_screenwidth() or 1280))
            sh = max(480, int(self.root.winfo_screenheight() or 800))
        except tk.TclError:
            alto_root, ancho_root, sw, sh = 700, 900, 1280, 800
        # Modal se adapta al viewport (móvil/tablet/ventana estrecha)
        ancho_max = max(300, min(ancho_root - 24, sw - 40))
        alto_max = max(320, min(alto_root - 40, sh - 80))
        ancho = min(560 if n_multi else 500, ancho_max)
        alto = max(320, min(alto_ideal, alto_max))
        min_w = min(360, max(280, ancho_max - 20))
        min_h = min(320, max(260, alto_max - 20))

        ventana = tk.Toplevel(self.root)
        ventana.title(titulo)
        ventana.configure(bg=self.BG)
        ventana.transient(self.root)
        ventana.grab_set()
        ventana.resizable(True, True)
        ventana.geometry(f"{ancho}x{alto}")
        ventana.minsize(min_w, min_h)

        franja = tk.Frame(ventana, bg=self.NAVY, padx=18, pady=12)
        franja.pack(fill="x")
        tk.Label(
            franja,
            text=titulo,
            bg=self.NAVY,
            fg=self.TEXT_NAV,
            font=("Segoe UI", 12, "bold"),
            wraplength=ancho - 50,
            justify="left",
        ).pack(anchor="w")
        tk.Frame(ventana, bg=self.PURPLE, height=2).pack(fill="x")

        # Pie primero: Guardar/Cancelar siempre visibles
        pie = tk.Frame(ventana, bg=self.WHITE, padx=18, pady=12, highlightbackground=self.BORDER, highlightthickness=1)
        pie.pack(fill="x", side="bottom")

        # Formularios cortos: sin Canvas/Scrollbar (evita el scroll “roto”)
        usar_scroll = len(campos) >= 5
        canvas = None
        if usar_scroll:
            area = tk.Frame(ventana, bg=self.BG)
            area.pack(fill="both", expand=True)
            canvas = tk.Canvas(area, bg=self.BG, highlightthickness=0, bd=0)
            scroll = tk.Scrollbar(area, orient="vertical", command=canvas.yview, width=12)
            canvas.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            cuerpo = tk.Frame(canvas, bg=self.BG, padx=20, pady=16)
            ventana_canvas = canvas.create_window((0, 0), window=cuerpo, anchor="nw")

            def _ajustar_scroll(_event=None):
                try:
                    canvas.configure(scrollregion=canvas.bbox("all"))
                    canvas.itemconfigure(ventana_canvas, width=max(100, canvas.winfo_width()))
                except tk.TclError:
                    pass

            cuerpo.bind("<Configure>", _ajustar_scroll)
            canvas.bind("<Configure>", _ajustar_scroll)

            def _rueda(event):
                if getattr(event, "delta", 0):
                    canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
                elif getattr(event, "num", None) in (4, 5):
                    canvas.yview_scroll(-1 if event.num == 4 else 1, "units")

            def _bind_rueda(_e=None):
                canvas.bind_all("<MouseWheel>", _rueda)
                canvas.bind_all("<Button-4>", _rueda)
                canvas.bind_all("<Button-5>", _rueda)

            def _unbind_rueda(_e=None):
                try:
                    canvas.unbind_all("<MouseWheel>")
                    canvas.unbind_all("<Button-4>")
                    canvas.unbind_all("<Button-5>")
                except tk.TclError:
                    pass

            canvas.bind("<Enter>", _bind_rueda)
            canvas.bind("<Leave>", _unbind_rueda)
        else:
            cuerpo = tk.Frame(ventana, bg=self.BG, padx=20, pady=16)
            cuerpo.pack(fill="both", expand=True)

        controles = {}
        tipos = {}
        fg_label = texto_legible_sobre(self.BG)
        fg_input = texto_legible_sobre(self.WHITE)
        for indice, campo in enumerate(campos):
            etiqueta, valor, opciones = campo[0], campo[1], campo[2]
            tk.Label(
                cuerpo,
                text=etiqueta,
                bg=self.BG,
                fg=fg_label,
                font=("Segoe UI", 9, "bold"),
            ).pack(anchor="w", pady=(8 if indice else 0, 4))
            if opciones:
                control = ttk.Combobox(cuerpo, values=opciones, state="readonly", font=("Segoe UI", 10))
                if valor is not None:
                    control.set(str(valor))
                control.pack(fill="x", ipady=4, pady=(0, 6))
                tipos[etiqueta] = "combo"
            elif _es_multilinea(etiqueta):
                wrap = tk.Frame(
                    cuerpo,
                    bg=self.WHITE,
                    highlightthickness=1,
                    highlightbackground=self.BORDER,
                )
                wrap.pack(fill="both", expand=True, pady=(0, 8))
                control = tk.Text(
                    wrap,
                    height=7,
                    font=("Segoe UI", 10),
                    bg=self.WHITE,
                    fg=fg_input,
                    insertbackground=fg_input,
                    relief="flat",
                    bd=0,
                    padx=10,
                    pady=8,
                    wrap="word",
                )
                control.pack(fill="both", expand=True)
                if valor is not None:
                    control.insert("1.0", str(valor))
                tipos[etiqueta] = "text"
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
                control.pack(fill="x", ipady=7, pady=(0, 6))
                tipos[etiqueta] = "entry"
            controles[etiqueta] = control

        resultado = {"valores": None}

        def _leer(nombre, control):
            if tipos.get(nombre) == "text":
                return control.get("1.0", "end-1c").strip()
            return control.get().strip()

        def guardar(event=None):
            # Enter dentro de un Text = salto de línea, no envío
            if event is not None:
                try:
                    if isinstance(event.widget, tk.Text):
                        return
                except Exception:
                    pass
            valores = {nombre: _leer(nombre, control) for nombre, control in controles.items()}
            if not permitir_vacios and any(not valor for valor in valores.values()):
                messagebox.showwarning("Incompletos", "Completa todos los campos.", parent=ventana)
                return
            resultado["valores"] = valores
            _cerrar()

        def cancelar(event=None):
            _cerrar()

        def _cerrar():
            if canvas is not None:
                try:
                    canvas.unbind_all("<MouseWheel>")
                    canvas.unbind_all("<Button-4>")
                    canvas.unbind_all("<Button-5>")
                except tk.TclError:
                    pass
            try:
                ventana.grab_release()
            except tk.TclError:
                pass
            ventana.destroy()

        ventana.protocol("WM_DELETE_WINDOW", cancelar)
        self.boton(pie, "Cancelar", cancelar, self.BG, texto_legible_sobre(self.BG), True).pack(side="right", padx=(8, 0))
        self.boton(pie, "Enviar" if "mensaje" in titulo.casefold() else "Guardar", guardar, self.GOLD, "#FFFFFF", True).pack(
            side="right"
        )
        ventana.bind("<Escape>", cancelar)
        # Return solo guarda si el foco no está en un Text
        ventana.bind("<Return>", guardar)

        ventana.update_idletasks()
        try:
            rw = max(ancho, self.root.winfo_width())
            rh = max(alto, self.root.winfo_height())
            x = self.root.winfo_rootx() + (rw - ventana.winfo_width()) // 2
            y = self.root.winfo_rooty() + max(20, (rh - ventana.winfo_height()) // 2)
        except tk.TclError:
            x, y = 80, 80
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
        _mostrar_shell_seguro(self, shell)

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
        # Usa el ancho real disponible (sin forzar un mínimo alto que mienta en pantallas chicas)
        return max(160, rw - menu - 36)

    def _columnas_para(self, min_celda=240, max_cols=3):
        ancho = self._ancho_area_contenido()
        return max(1, min(max_cols, ancho // max(min_celda, 1)))

    def _etiqueta_nav_corta(self, label):
        if label == "Gestión Docentes, Alumnos y Grupos" and getattr(self, "_modo_layout_act", "lg") != "lg":
            return "Gestión D·A·G"
        if label == "Glosario Bilingüe" and getattr(self, "_modo_layout_act", "lg") != "lg":
            return "Glosario"
        return label

    def detectar_tamano(self, event):
        if getattr(self, "_suspender_resize", False):
            return
        if event.widget is not self.root:
            return
        modo = self._clasificar_ancho(event.width)
        compacto = modo in ("xs", "sm")
        prev_compacto = bool(self.compacto)
        self._modo_layout_act = modo
        # Reconstruir solo al cruzar compacto ↔ normal (evita freeze/parpadeo al pasar md↔lg)
        if compacto != prev_compacto:
            self.compacto = compacto
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
            self._resize_job = self.root.after(350, self.reconstruir_panel)
        else:
            self.compacto = compacto

    def reconstruir_panel(self):
        if getattr(self, "_suspender_resize", False):
            return
        if not hasattr(self, "contenido") or not self.contenido.winfo_exists():
            return
        pagina = self.pagina
        _cubrir_ui(self, self.BG)
        try:
            self.crear_panel(pagina)
        finally:
            _revelar_ui(self)

    def _crear_logo_institucional(self, parent, tamaño=120):
        """Sello circular nítido con transparencia (sin caja blanca)."""
        # Busca logo embebido (instalador) o junto al proyecto / Final1.0
        candidatos_logo = [
            os.path.join(DIR_RECURSOS, "assets", "logo_sat.png"),
            os.path.join(BASE_DIR, "assets", "logo_sat.png"),
            os.path.join(os.path.dirname(BASE_DIR), "assets", "logo_sat.png"),
        ]
        ruta = next((p for p in candidatos_logo if os.path.isfile(p)), candidatos_logo[0])
        try:
            from PIL import Image, ImageTk, ImageDraw
            if not os.path.isfile(ruta):
                try:
                    from generar_logo import generar_todo
                    generar_todo()
                except Exception:
                    pass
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
        # Ancho real de la ventana (no el de toda la pantalla) para layout responsivo
        try:
            rw = int(self.root.winfo_width() or 0)
            sw_login = rw if rw >= 200 else int(self.root.winfo_screenwidth() or 1280)
        except tk.TclError:
            sw_login = 1280
        login_compacto = sw_login < 980
        if login_compacto:
            root_grid.grid_columnconfigure(0, weight=0, minsize=0)
            root_grid.grid_columnconfigure(1, weight=1, minsize=280)
        else:
            root_grid.grid_columnconfigure(0, weight=30, minsize=220)
            root_grid.grid_columnconfigure(1, weight=70, minsize=360)

        panel_izq = tk.Frame(root_grid, bg=self.NAVY)
        if not login_compacto:
            panel_izq.grid(row=0, column=0, sticky="nsew")
        # En ventanas angostas se omite el panel de marca para dar todo el ancho al login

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
            text=NOMBRE_SISTEMA.upper(),
            bg=self.NAVY,
            fg="#C9A227",
            font=("Segoe UI", 9, "bold"),
            justify="center",
            wraplength=280,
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
        pilares.pack(fill="x", anchor="w", pady=((48 if login_compacto else 120), 0))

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
        # Ajustes de red ocultos: Ctrl+Shift+clic en Online/Offline (o Ctrl+Alt+S)
        self._btn_servidor = None
        self._clics_estado_red = {"n": 0, "t": 0.0}
        lbl_estado_srv = tk.Label(
            top_der,
            text="● …",
            bg=self.BG,
            fg=self.MUTED,
            font=("Segoe UI", 9, "bold"),
        )
        lbl_estado_srv.pack(side="left")
        self._lbl_estado_srv = lbl_estado_srv

        def _gesto_ajustes_red(event=None):
            # Ctrl+Shift+clic en el estado, o 5 clics rápidos
            try:
                ctrl = bool(getattr(event, "state", 0) & 0x4)
                shift = bool(getattr(event, "state", 0) & 0x1)
            except Exception:
                ctrl = shift = False
            if event is not None and ctrl and shift:
                self.abrir_config_servidor()
                return
            ahora = _monotonic()
            if ahora - self._clics_estado_red["t"] > 1.6:
                self._clics_estado_red = {"n": 1, "t": ahora}
            else:
                self._clics_estado_red["n"] += 1
                self._clics_estado_red["t"] = ahora
            if self._clics_estado_red["n"] >= 5:
                self._clics_estado_red = {"n": 0, "t": 0.0}
                self.abrir_config_servidor()

        lbl_estado_srv.bind("<Button-1>", _gesto_ajustes_red)
        try:
            self.root.bind_all("<Control-Alt-s>", lambda e: self.abrir_config_servidor())
            self.root.bind_all("<Control-Alt-S>", lambda e: self.abrir_config_servidor())
        except tk.TclError:
            pass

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

        fg_ojo = self.PURPLE if _color_claro_o_oscuro(self.WHITE) == "oscuro" else self.TEAL
        btn_mostrar = crear_boton_ojo_password(
            marco_clave,
            clave,
            bg=login_input_bg,
            fg=fg_ojo,
            activebackground=login_input_bg,
            activeforeground=der_fg,
            padx=10,
            font_size=13,
        )

        var_recordar = tk.BooleanVar(value=bool(ultimo_usuario))
        chk_recordar = tk.Checkbutton(
            form_box, text="Recordar mi usuario en este equipo", variable=var_recordar,
            bg=self.WHITE, fg=der_fg, activebackground=self.WHITE, activeforeground=der_fg,
            selectcolor=login_input_bg, font=("Segoe UI", 10), bd=0, highlightthickness=0, cursor="hand2",
        )
        chk_recordar.pack(anchor="w", pady=(8, 2))

        lbl_caps = tk.Label(form_box, text="", bg=self.WHITE, fg="#FACC15" if self.modo_oscuro else "#A16207", font=("Segoe UI", 10, "bold"))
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

            online = hay_conexion_mysql(timeout=2, forzar=True)

            if user.lower() == DIRECTOR_USUARIO and passw == DIRECTOR_CLAVE:
                self._login_intentos = 0
                guardar_ultimo_usuario(user, var_recordar.get())
                self.usuario_login = DIRECTOR_USUARIO
                self.nombre_usuario = DIRECTOR_NOMBRE
                self.rol_usuario = DIRECTOR_ROL
                prefs = {}
                if online:
                    try:
                        prefs = cargar_preferencia_usuario_mysql(DIRECTOR_USUARIO) or {}
                    except Exception:
                        prefs = {}
                else:
                    ses = validar_sesion_local(user, passw)
                    prefs = (ses or {}).get("preferencias") or {}
                self.colores_personalizados = paleta_inicial_para_login(prefs)
                # Entrada limpia en claro (paleta oscura guardada se ignora); el usuario elige oscuro después
                self.modo_oscuro = False
                if isinstance(self.colores_personalizados, dict):
                    ref = self.colores_personalizados.get("WHITE") or self.colores_personalizados.get("BG")
                    if ref and _color_claro_o_oscuro(ref) == "claro":
                        self.modo_oscuro = True
                self.actualizar_colores()
                self.configurar_estilos()
                self.modo_offline = not online
                if online:
                    try:
                        guardar_sesion_local(DIRECTOR_USUARIO, passw, DIRECTOR_ROL, DIRECTOR_NOMBRE, "", prefs)
                    except Exception:
                        pass
                modo = self.modo_oscuro
                colores = self.colores_personalizados
                nombre = self.nombre_usuario
                rol = self.rol_usuario

                def _entrar_director():
                    self.crear_panel()

                try:
                    self._cancelar_reloj_login()
                except Exception:
                    pass
                mostrar_splash_bienvenida(
                    self.root,
                    nombre=nombre,
                    rol=rol,
                    modo_oscuro=modo,
                    colores=colores,
                    al_terminar=_entrar_director,
                )
                return

            acceso_docente = None
            if online:
                db = None
                cur = None
                try:
                    db = self.conectar(incluir_bd=True)
                    cur = db.cursor()
                    acceso_docente = validar_acceso_docente(cur, user, passw)
                    marcar_mysql_estado(True)
                except MySQLError:
                    marcar_mysql_estado(False)
                    online = False
                finally:
                    cerrar_conexion(db, cur)

            offline_doc = None
            if acceso_docente is None and not online:
                ses = validar_sesion_local(user, passw)
                if ses and str(ses.get("rol") or "").lower().startswith("doc"):
                    offline_doc = (
                        ses.get("nombre") or user,
                        ses.get("grupo") or "",
                        ses.get("usuario") or user,
                        ses.get("preferencias") or {},
                    )

            if acceso_docente or offline_doc:
                self._login_intentos = 0
                guardar_ultimo_usuario(user, var_recordar.get())
                if acceso_docente:
                    nombre_docente, grupo_asignado, usuario_etiqueta = acceso_docente
                    try:
                        colores_raw = cargar_preferencia_usuario_mysql(usuario_etiqueta) or cargar_preferencia_usuario_mysql(nombre_docente)
                    except Exception:
                        colores_raw = {}
                    colores_doc = paleta_inicial_para_login(colores_raw)
                    try:
                        guardar_sesion_local(
                            usuario_etiqueta, passw, "Docente", nombre_docente, grupo_asignado, colores_raw or {}
                        )
                        refrescar_cache_alumnos_grupos([grupo_asignado] if grupo_asignado else [])
                    except Exception:
                        pass
                    modo_off = False
                else:
                    nombre_docente, grupo_asignado, usuario_etiqueta, prefs_off = offline_doc
                    colores_doc = paleta_inicial_para_login(prefs_off)
                    modo_off = True
                # Entrada limpia en claro (no heredar oscuro del login / sesión previa)
                modo = False
                if isinstance(colores_doc, dict):
                    ref_d = colores_doc.get("WHITE") or colores_doc.get("BG")
                    if ref_d and _color_claro_o_oscuro(ref_d) == "claro":
                        modo = True
                self.modo_oscuro = modo
                self.colores_personalizados = colores_doc
                root_ref = self.root

                def _entrar_docente():
                    for w in list(root_ref.winfo_children()):
                        try:
                            w.destroy()
                        except tk.TclError:
                            pass
                    PanelDocente(
                        root_ref,
                        nombre_docente,
                        modo,
                        grupo_fijo=grupo_asignado,
                        colores_personalizados=colores_doc,
                        usuario_login=usuario_etiqueta,
                        modo_offline=modo_off,
                    )

                mostrar_splash_bienvenida(
                    root_ref,
                    nombre=nombre_docente,
                    rol="Docente",
                    grupo=grupo_asignado,
                    modo_oscuro=modo,
                    colores=colores_doc,
                    al_terminar=_entrar_docente,
                )
            elif not online:
                mostrar_error(
                    "Sin conexión y no hay sesión guardada en este equipo.\n"
                    "Conéctate a la red de la escuela e inicia sesión una vez, o pide ayuda a Dirección.",
                )
                btn_ingresar.configure(text="Ingresar al sistema  →", state="normal")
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
            # Se adapta al panel: mínimo 300 en pantallas chicas, máximo 560
            ancho = max(300, min(560, int(ancho_panel * 0.88) if ancho_panel < 520 else int(ancho_panel * 0.72)))
            if self._card_login_ancho == ancho:
                return
            self._card_login_ancho = ancho
            card.place_configure(width=ancho)
            wrap = max(220, ancho - 80)
            lbl_sublogin.configure(wraplength=wrap)
            lbl_error.configure(wraplength=wrap)

        try:
            sw = int(self.root.winfo_width() or 0)
            if sw < 200:
                sw = int(self.root.winfo_screenwidth() or 1280)
        except tk.TclError:
            sw = 1280
        ancho0 = max(300, min(560, int(sw * 0.55)))
        self._card_login_ancho = None
        card.place_configure(width=ancho0)
        self._card_login_ancho = ancho0
        wrap0 = max(220, ancho0 - 80)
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

        # Estado de red amigable (sin IP/puerto a la vista)
        resultado_srv = {}

        def _comprobar():
            resultado_srv["r"] = probar_conexion_mysql(timeout=3)

        threading.Thread(target=_comprobar, daemon=True).start()

        def _pintar_estado_login(ok):
            marcar_mysql_estado(ok)
            txt, kind = texto_estado_red_amigable(online=ok, contexto="login")
            if kind.startswith("ok"):
                color = "#4ADE80" if self.modo_oscuro else "#16A34A"  # Online verde
            elif kind.startswith("off"):
                color = "#F87171" if self.modo_oscuro else "#DC2626"  # Offline rojo
            else:
                color = self.MUTED
            lbl_estado_srv.configure(text=txt, fg=color)

        def _esperar_resultado():
            try:
                if not lbl_estado_srv.winfo_exists():
                    return
                if "r" in resultado_srv:
                    ok, _msg = resultado_srv["r"]
                    _pintar_estado_login(ok)
                    return
                self.root.after(200, _esperar_resultado)
            except tk.TclError:
                pass

        _esperar_resultado()

    def abrir_config_servidor(self):
        win = tk.Toplevel(self.root)
        win.title("Ajustes de red (personal técnico)")
        win.configure(bg=self.WHITE)
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        fg = texto_legible_sobre(self.WHITE)

        ip_este = obtener_ip_local()
        tk.Label(win, text="Ajustes de red", bg=self.WHITE, fg=fg, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=20, pady=(18, 2))
        tk.Label(
            win,
            text="Todos los equipos deben apuntar al MISMO MySQL.\n"
                 "• PC del servidor (donde está MySQL): escribe localhost\n"
                 "• Esta u otra laptop cliente: escribe la IP del servidor\n"
                 "  (NO uses localhost ni la IP de esta laptop).",
            bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 9), justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 6))
        tk.Label(
            win,
            text=f"IP de ESTA laptop (solo referencia): {ip_este}\n"
                 "Para el campo Servidor, pide la IP en la PC del servidor\n"
                 "(en esa PC abre estos mismos ajustes y copia su IP).",
            bg=self.WHITE,
            fg=self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE,
            font=("Segoe UI", 9, "bold"),
            justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 10))

        cuerpo = tk.Frame(win, bg=self.WHITE)
        cuerpo.pack(fill="x", padx=20)
        entradas = {}
        for etiqueta, clave_cfg, oculto in [
            ("Servidor (IP del PC con MySQL)", "host", False),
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
            host_p, puerto_p, user_p, pass_p = valores()
            ok, msg = probar_conexion_mysql(host_p, puerto_p, user_p, pass_p, timeout=4)
            extra = ""
            if not ok:
                h = (host_p or "").strip().lower()
                if h in ("localhost", "127.0.0.1", ""):
                    extra = (
                        "\n\nEn esta laptop no uses localhost.\n"
                        f"Pon la IP del servidor MySQL (no {ip_este})."
                    )
                elif h == ip_este:
                    extra = (
                        "\n\nEsa es la IP de ESTA laptop.\n"
                        "Debes poner la IP de la PC donde está instalado MySQL."
                    )
            lbl_res.configure(
                text=("✔ " if ok else "✖ ") + msg + extra,
                fg=("#16A34A" if ok else self.RED),
            )

        def guardar():
            host_g, puerto_g, user_g, pass_g = valores()
            ok, msg = probar_conexion_mysql(host_g, puerto_g, user_g, pass_g, timeout=4)
            if not ok:
                if not messagebox.askyesno(
                    "Sin conexión",
                    f"No se pudo conectar:\n{msg}\n\n"
                    "¿Guardar de todos modos? (la app seguirá Offline hasta que MySQL responda)",
                    parent=win,
                ):
                    return
            try:
                guardar_config_bd(host_g, puerto_g, user_g, pass_g)
            except OSError as e:
                messagebox.showerror("Error", f"No se pudo guardar la configuración:\n{e}", parent=win)
                return
            marcar_mysql_estado(ok)
            self.modo_offline = not ok
            win.destroy()
            if ok:
                try:
                    inicializar_base_datos_principal()
                except Exception:
                    pass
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
            lbl = getattr(self, "_lbl_estado_srv", None)
            if lbl is not None and lbl.winfo_exists():
                lbl.configure(bg=self.BG)
                txt = str(lbl.cget("text") or "")
                if "Online" in txt:
                    lbl.configure(fg="#4ADE80" if self.modo_oscuro else "#16A34A")
                elif "Offline" in txt:
                    lbl.configure(fg="#F87171" if self.modo_oscuro else "#DC2626")
                else:
                    lbl.configure(fg=self.MUTED)
        except tk.TclError:
            pass

    def _refrescar_formulario_login(self):
        """Ajusta textos/campos de la tarjeta (Bienvenido, checkbox, etc.) tras cambio de tema."""
        fg = texto_legible_sobre(self.WHITE)
        fg_mostrar = self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE
        fg_caps = "#FACC15" if self.modo_oscuro else "#A16207"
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
        if getattr(self, "_tema_cambiando", False):
            return
        self._tema_cambiando = True
        usuario_prev = ""
        recordar_prev = False
        try:
            if getattr(self, "entry_user", None) and self.entry_user.winfo_exists():
                usuario_prev = self.entry_user.get()
            if getattr(self, "var_recordar", None) is not None:
                recordar_prev = bool(self.var_recordar.get())
        except tk.TclError:
            pass
        try:
            _preparar_cambio_tema(self)
            _cubrir_ui(self, self.BG)
            self.pantalla_login()
            try:
                if usuario_prev and getattr(self, "entry_user", None) and self.entry_user.winfo_exists():
                    self.entry_user.delete(0, "end")
                    self.entry_user.insert(0, usuario_prev)
                if getattr(self, "var_recordar", None) is not None:
                    self.var_recordar.set(recordar_prev)
            except tk.TclError:
                pass
            _revelar_ui(self)
        except Exception:
            self._preservar_ui_overlay = False
            _revelar_ui(self, delay_ms=0)
            raise
        finally:
            try:
                self.root.after(450, lambda: setattr(self, "_tema_cambiando", False))
            except tk.TclError:
                self._tema_cambiando = False

    def cerrar_sesion(self):
        if messagebox.askyesno("Cerrar sesión", "¿Deseas salir al inicio de sesión?"):
            # Siempre volver al login en modo claro limpio (evita arrastrar el oscuro)
            self.modo_oscuro = False
            self.colores_personalizados = None
            self.actualizar_colores()
            self.configurar_estilos()
            _cancelar_poll_alertas(self)
            _cancelar_reloj_barra(self)
            _cubrir_ui(self, self.BG)
            try:
                self.pantalla_login()
            finally:
                _revelar_ui(self)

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
        nombre_dir = getattr(self, "nombre_usuario", DIRECTOR_NOMBRE)
        rol_dir = getattr(self, "rol_usuario", DIRECTOR_ROL)
        self.root.title(f"Primaria Nezahualcóyotl | {nombre_dir} · {rol_dir}")

        shell = tk.Frame(self.root, bg=self.BG)
        menu_width = 72 if self.compacto else (240 if getattr(self, "_modo_layout_act", "lg") != "lg" else 260)
        self.menu = tk.Frame(shell, bg=self.NAVY, width=menu_width)
        self.menu.pack(side="left", fill="y")
        self.menu.pack_propagate(False)

        # Pie primero (side=bottom): Cerrar sesión siempre visible en laptops bajas
        _montar_pie_cerrar_sesion(self, self.menu, self.cerrar_sesion)
        denso = _menu_lateral_denso(self)
        pad_brand = 10 if denso else 16

        if self.compacto:
            tk.Label(
                self.menu,
                text="PN",
                bg=self.PURPLE,
                fg=texto_legible_sobre(self.PURPLE),
                font=("Segoe UI", 12, "bold"),
                pady=8 if denso else 10,
            ).pack(side="top", fill="x", padx=8, pady=10 if denso else 14)
        else:
            brand = tk.Frame(self.menu, bg=self.NAVY, padx=pad_brand, pady=pad_brand)
            brand.pack(side="top", fill="x")
            tk.Label(brand, text="PRIMARIA", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "acento"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
            tk.Label(brand, text="Nezahualcóyotl", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 13 if denso else 14, "bold")).pack(anchor="w")
            tk.Label(
                brand,
                text=getattr(self, "nombre_usuario", DIRECTOR_NOMBRE),
                bg=self.NAVY,
                fg=self.TEXT_NAV,
                font=("Segoe UI", 9 if denso else 10, "bold"),
                wraplength=210,
                justify="left",
            ).pack(anchor="w", pady=(6 if denso else 10, 0))
            tk.Label(
                brand,
                text=f"Rol: {getattr(self, 'rol_usuario', DIRECTOR_ROL)}",
                bg=self.NAVY,
                fg=azul_claro_menu(self.NAVY, "suave"),
                font=("Segoe UI", 8 if denso else 9),
            ).pack(anchor="w", pady=(2, 0))

        tk.Frame(self.menu, bg=self.DARK, height=1).pack(side="top", fill="x", padx=14, pady=(0, 6 if denso else 10))

        nav_host, nav_wrap = _contenedor_nav_scrolleable(self.menu, self.NAVY)
        if not self.compacto:
            tk.Label(
                nav_host,
                text="SECCIONES",
                bg=self.NAVY,
                fg=azul_claro_menu(self.NAVY, "acento"),
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", padx=18, pady=(2, 4 if denso else 6))

        nav = [
            ("⌂", "Inicio"),
            ("▦", "Gestión Docentes, Alumnos y Grupos"),
            ("▤", "Justificantes"),
            ("!", "Conducta / Incidencias"),
            ("◇", "Cartas Compromiso"),
            ("✉", "Comunicados Oficiales"),
            ("💬", "Mensajes de Docentes"),
            ("▦", "Calendario"),
            ("▥", "Reportes Periódicos"),
            ("📖", "Glosario Bilingüe"),
            ("⚙", "Configuración"),
        ]

        self._items_menu = {}
        conteos_nav = self._conteos_insignias()
        nav_pady = 6 if denso else 9
        for icon, label in nav:
            activa = self.pagina == label
            fila_nav = tk.Frame(nav_host, bg=self.DARK if activa else self.NAVY)
            fila_nav.pack(fill="x", padx=10, pady=1 if denso else 2)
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
                font=("Segoe UI", 9 if denso else 10, "bold" if activa else "normal"),
                bd=0,
                padx=12,
                pady=nav_pady,
                anchor="w" if not self.compacto else "center",
                cursor="hand2",
                relief="flat",
                wraplength=200 if not self.compacto else 0,
                justify="left",
            )
            btn_nav.pack(side="left", fill="both", expand=True)
            self._items_menu[label] = (fila_nav, marca, btn_nav, icon)

        try:
            nav_wrap._bind_rueda_nav()
        except Exception:
            pass

        main_col = tk.Frame(shell, bg=self.BG)
        main_col.pack(side="left", fill="both", expand=True)

        pad_x = 10 if self.compacto else (12 if denso else 18)
        top_pady = 8 if denso else 12
        top = tk.Frame(main_col, bg=self.WHITE, padx=pad_x, pady=top_pady, highlightbackground=self.BORDER, highlightthickness=1)
        top.pack(fill="x")

        btn_tema_txt = "Tema" if (self.compacto or denso) else ("Modo Oscuro" if not self.modo_oscuro else "Modo Claro")
        self._btn_tema = self.boton(top, btn_tema_txt, self.cambiar_tema, self.BG, texto_legible_sobre(self.BG), True)
        self._btn_tema.pack(side="right", padx=(8, 0))
        crear_barra_campanas_semaforo(self, top, grupos_filtro=None).pack(side="right", padx=(0, 8), pady=2)
        crear_reloj_barra_superior(self, top).pack(side="right", padx=(0, 10))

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

        crear_banner_estado_red(self, main_col)
        self._actualizar_banner_red = lambda: actualizar_banner_estado_red(self)

        quick_bar = tk.Frame(main_col, bg=self.WHITE, padx=pad_x, pady=4 if denso else 6, highlightbackground=self.BORDER, highlightthickness=1)
        quick_bar.pack(fill="x")
        self._quick_bar_ref = quick_bar
        actualizar_banner_estado_red(self)
        asegurar_monitor_red(self)
        if not self.compacto and not denso:
            tk.Label(quick_bar, text="Rápido:", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        self._botones_rapidos = {}
        q_items = [
            ("Inicio", "Inicio"),
            ("Gestión", "Gestión Docentes, Alumnos y Grupos"),
            ("Justificantes", "Justificantes"),
            ("Calendario", "Calendario"),
            ("Comunicados", "Comunicados Oficiales"),
            ("Reportes", "Reportes Periódicos"),
        ]
        if self.compacto or denso:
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

        # Refs para refrescar KPI en vivo (poll de alertas / campanas)
        card._kpi_nombre = nombre
        card._kpi_lbl_val = lbl_val
        card._kpi_lbl_det = lbl_det
        card._kpi_bar = bar
        card._kpi_lbl_pct = lbl_pct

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
        _cancelar_anim_contenido(self)
        _ocultar_contenido_canvas(self)
        _limpiar_contenido_pagina(self)
        focus = getattr(self, "_grupo_focus", None)
        subtitulos = {
            "Inicio": "Resumen general de la actividad escolar",
            "Gestión Docentes, Alumnos y Grupos": (
                f"Detalle, alumnos y alertas · Grupo {focus}"
                if focus
                else "Altas de docentes, alumnos, grupos y alertas por grado"
            ),
            "Justificantes": "Evidencias enviadas por docentes · validar o rechazar",
            "Comunicados Oficiales": "Envío y visualización de avisos a la comunidad",
            "Mensajes de Docentes": "Mensajes y solicitudes recibidos desde los docentes",
            "Calendario": "Organización de fechas, horas y eventos escolares",
            "Conducta / Incidencias": "Recepción y seguimiento de incidencias reportadas",
            "Cartas Compromiso": "Acuerdos y cartas compromiso con alumnos y tutores",
            "Reportes Periódicos": "Consulta y exportación de información",
            "Glosario Bilingüe": "Glosario SAT en español e inglés · visor interno",
            "Configuración": "Parámetros y estado del sistema",
        }
        titulo_pagina = f"Grupo {focus}" if (pagina == "Gestión Docentes, Alumnos y Grupos" and focus) else pagina
        self.titulo(titulo_pagina, subtitulos.get(pagina, "Gestión escolar"))
        rutas = {
            "Inicio": self.pagina_inicio,
            "Gestión Docentes, Alumnos y Grupos": self.pagina_gestion_docentes_alumnos_grupos,
            "Justificantes": self.pagina_justificantes_direccion,
            "Comunicados Oficiales": self.pagina_comunicados,
            "Mensajes de Docentes": self.pagina_mensajes_docentes,
            "Calendario": self.pagina_calendario,
            "Conducta / Incidencias": self.pagina_conducta,
            "Cartas Compromiso": self.pagina_cartas_compromiso,
            "Reportes Periódicos": self.pagina_reportes,
            "Glosario Bilingüe": self.pagina_glosario_bilingue,
            "Configuración": self.pagina_configuracion,
        }
        try:
            rutas.get(pagina, self.pagina_inicio)()
        finally:
            self._refrescar_barra_rapida()
            self._asegurar_polling_alertas()
            item = (getattr(self, "_items_menu", None) or {}).get(pagina)
            if item:
                _animar_marca_menu(self, item[1])
            _mostrar_contenido_canvas(self)
            _programar_soporte_tactil(self)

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

        # Solo grupos sin docente asignado (1 docente por grupo)
        grupos_ocupados = set()
        db_g = None
        cur_g = None
        try:
            db_g = self.conectar(incluir_bd=True)
            cur_g = db_g.cursor()
            cur_g.execute("SELECT grupo FROM docentes")
            for (g,) in cur_g.fetchall():
                oficial = normalizar_a_grupo_oficial(g) or str(g or "").strip()
                if oficial:
                    grupos_ocupados.add(oficial)
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db_g, cur_g)

        grupos_libres = [g for g in GRUPOS_OFICIALES if g not in grupos_ocupados]
        grupos_existentes = list(grupos_libres)

        grid_f = tk.Frame(box_f, bg=self.WHITE)
        grid_f.pack(fill="x")
        cols_form = 1 if self.compacto else self._columnas_para(min_celda=200, max_cols=4)
        for c_i in range(cols_form):
            grid_f.grid_columnconfigure(c_i, weight=1, uniform="doc_reg")

        if not grupos_libres:
            tk.Label(
                box_f,
                text="Todos los grupos ya tienen docente. Para registrar a alguien nuevo, elimina primero al docente del grupo.",
                bg=self.BLUE_SOFT,
                fg=texto_legible_sobre(self.BLUE_SOFT),
                font=("Segoe UI", 8, "bold"),
                padx=10,
                pady=6,
                anchor="w",
                wraplength=max(280, self._ancho_area_contenido() - 80),
                justify="left",
            ).pack(fill="x", pady=(0, 8))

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
                combo_grupo = ttk.Combobox(
                    grid_f,
                    values=grupos_existentes or ["(sin grupos libres)"],
                    state="readonly" if grupos_existentes else "disabled",
                    font=("Segoe UI", 9),
                )
                if grupos_existentes:
                    combo_grupo.set(grupos_existentes[0])
                else:
                    combo_grupo.set("(sin grupos libres)")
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

        btn_ver = crear_boton_ojo_password(
            box_pwd,
            ent_clave,
            bg=self.WHITE,
            fg=self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE,
            activebackground=self.LAVENDER,
            activeforeground=texto_legible_sobre(self.LAVENDER),
            padx=8,
            pady=4,
            side="left",
            font_size=12,
        )
        btn_ver.pack_configure(padx=(6, 0))

        def guardar_docente():
            usr = " ".join(ent_usuario.get().strip().split())
            nom = " ".join(ent_nombre.get().strip().split())
            grp = normalizar_a_grupo_oficial(combo_grupo.get().strip())
            pwd = ent_clave.get().strip()
            if not usr or not nom or not grp or not pwd:
                messagebox.showwarning("Campos incompletos", "Completa usuario, nombre, grupo (1° A–6° A) y contraseña.")
                return
            if len(pwd) < 4:
                messagebox.showwarning("Contraseña corta", "La contraseña debe tener al menos 4 caracteres.")
                return

            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()

                # Un solo docente por grupo (salvo actualizar el mismo usuario en su propio grupo)
                cur.execute("SELECT id, usuario, nombre FROM docentes WHERE grupo=%s", (grp,))
                ocupantes = cur.fetchall()
                cur.execute("SELECT id, grupo FROM docentes WHERE usuario=%s", (usr,))
                mismo_usr = cur.fetchone()
                for oc_id, oc_usr, oc_nom in ocupantes:
                    if mismo_usr and int(oc_id) == int(mismo_usr[0]):
                        continue
                    messagebox.showwarning(
                        "Grupo ocupado",
                        f"El grupo {grp} ya tiene docente asignado:\n{oc_nom} (usuario: {oc_usr}).\n\n"
                        "Para registrar a otra persona en ese grupo, primero elimínala en la tabla de docentes.",
                    )
                    return

                cur.execute("SELECT id FROM grupos WHERE grupo=%s", (grp,))
                if not cur.fetchone():
                    cur.execute("INSERT INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)", (grp, nom))
                else:
                    cur.execute("UPDATE grupos SET docente=%s WHERE grupo=%s", (nom, grp))

                if mismo_usr:
                    grupo_prev = normalizar_a_grupo_oficial(mismo_usr[1]) or str(mismo_usr[1] or "")
                    cur.execute(
                        "UPDATE docentes SET nombre=%s, grupo=%s, password_hash=%s, password_plain=%s WHERE id=%s",
                        (nom, grp, hash_password(pwd), pwd, int(mismo_usr[0])),
                    )
                    if grupo_prev and grupo_prev != grp:
                        cur.execute("SELECT COUNT(*) FROM docentes WHERE grupo=%s", (grupo_prev,))
                        if int(cur.fetchone()[0] or 0) == 0:
                            cur.execute(
                                "UPDATE grupos SET docente='Por asignar' WHERE grupo=%s",
                                (grupo_prev,),
                            )
                else:
                    cur.execute(
                        """
                        INSERT INTO docentes (usuario, nombre, grupo, password_hash, password_plain)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (usr, nom, grp, hash_password(pwd), pwd),
                    )
                db.commit()
                messagebox.showinfo("Docente registrado", f"Se guardó el acceso para '{usr}' ({nom}) en el grupo {grp}.")
                self.mostrar("Registro Docentes")
            except IntegrityError:
                messagebox.showwarning(
                    "Grupo u usuario duplicado",
                    "Ese usuario ya existe o el grupo ya tiene docente. Revisa la tabla e intenta de nuevo.",
                )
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
        claves_por_id = {}
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            try:
                cur.execute(
                    "SELECT id, usuario, nombre, grupo, password_hash, password_plain "
                    "FROM docentes ORDER BY id ASC"
                )
                for did, dusr, dnom, dgrp, dhash, dplain in cur.fetchall():
                    visible = password_visible_docente(dhash, dplain)
                    claves_por_id[int(did)] = visible
                    filas_doc.append((did, dusr, dnom, dgrp, "••••••••" if visible else "•••• (oculta)"))
            except MySQLError:
                cur.execute("SELECT id, usuario, nombre, grupo, password_hash FROM docentes ORDER BY id ASC")
                for did, dusr, dnom, dgrp, dhash in cur.fetchall():
                    visible = password_visible_docente(dhash, "")
                    claves_por_id[int(did)] = visible
                    filas_doc.append((did, dusr, dnom, dgrp, "••••••••" if visible else "•••• (oculta)"))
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

        def ver_contrasena_sel():
            if not tabla_doc.selection():
                messagebox.showwarning("Selecciona", "Selecciona un docente de la tabla.")
                return
            vals = tabla_doc.item(tabla_doc.selection()[0], "values")
            doc_id, usr_sel, nom_sel = int(vals[0]), vals[1], vals[2]
            clave = claves_por_id.get(doc_id)
            if not clave:
                # Releer por si se acaba de migrar / actualizar
                db_v = None
                cur_v = None
                try:
                    db_v = self.conectar(incluir_bd=True)
                    cur_v = db_v.cursor()
                    try:
                        cur_v.execute(
                            "SELECT password_hash, password_plain FROM docentes WHERE id=%s",
                            (doc_id,),
                        )
                        row = cur_v.fetchone()
                        if row:
                            clave = password_visible_docente(row[0], row[1])
                    except MySQLError:
                        cur_v.execute("SELECT password_hash FROM docentes WHERE id=%s", (doc_id,))
                        row = cur_v.fetchone()
                        if row:
                            clave = password_visible_docente(row[0], "")
                except MySQLError as e:
                    messagebox.showerror("Error MySQL", str(e))
                    return
                finally:
                    cerrar_conexion(db_v, cur_v)
            if not clave:
                messagebox.showinfo(
                    "Contraseña no disponible",
                    f"La contraseña de {nom_sel} ({usr_sel}) quedó cifrada en una versión anterior "
                    "y no se puede recuperar.\n\n"
                    "Usa «Cambiar contraseña» para asignar una nueva; después sí podrás verla con el ojito.",
                    parent=self.root,
                )
                return

            win = tk.Toplevel(self.root)
            win.title(f"Contraseña · {usr_sel}")
            win.configure(bg=self.BG)
            win.transient(self.root)
            win.grab_set()
            win.resizable(False, False)
            win.geometry("420x210")
            head = tk.Frame(win, bg=self.NAVY, padx=16, pady=12)
            head.pack(fill="x")
            tk.Label(
                head,
                text=f"Credencial de {nom_sel}",
                bg=self.NAVY,
                fg=self.TEXT_NAV,
                font=("Segoe UI", 11, "bold"),
            ).pack(anchor="w")
            tk.Label(
                head,
                text=f"Usuario: {usr_sel}",
                bg=self.NAVY,
                fg=azul_claro_menu(self.NAVY, "suave"),
                font=("Segoe UI", 9),
            ).pack(anchor="w", pady=(2, 0))
            cuerpo = tk.Frame(win, bg=self.WHITE, padx=16, pady=14)
            cuerpo.pack(fill="both", expand=True)
            tk.Label(
                cuerpo,
                text="CONTRASEÑA",
                bg=self.WHITE,
                fg=self.MUTED,
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")
            fila_pwd = tk.Frame(cuerpo, bg=self.WHITE)
            fila_pwd.pack(fill="x", pady=(4, 10))
            fg_e = texto_legible_sobre(self.WHITE)
            ent = tk.Entry(
                fila_pwd,
                show="•",
                font=("Segoe UI", 12),
                bg=self.WHITE,
                fg=fg_e,
                insertbackground=fg_e,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.BORDER,
                highlightcolor=self.PURPLE,
                bd=0,
            )
            ent.insert(0, clave)
            ent.configure(state="readonly")
            ent.pack(side="left", fill="x", expand=True, ipady=8)

            # Entry readonly no responde a show="" en todos los temas: togglear state
            def _toggle_readonly_ojo():
                try:
                    actual = ent.cget("show")
                    ent.configure(state="normal")
                    if actual:
                        ent.configure(show="")
                        btn_ojo.configure(text="\uED1A")
                    else:
                        ent.configure(show="•")
                        btn_ojo.configure(text="\uE890")
                    ent.configure(state="readonly")
                except tk.TclError:
                    pass

            btn_ojo = tk.Button(
                fila_pwd,
                text="\uE890",
                command=_toggle_readonly_ojo,
                bg=self.WHITE,
                fg=self.TEAL if _color_claro_o_oscuro(self.WHITE) == "claro" else self.PURPLE,
                activebackground=self.LAVENDER,
                activeforeground=texto_legible_sobre(self.LAVENDER),
                font=("Segoe MDL2 Assets", 12),
                bd=0,
                padx=8,
                pady=4,
                cursor="hand2",
                relief="flat",
                highlightthickness=0,
            )
            btn_ojo.pack(side="left", padx=(6, 0))
            pie = tk.Frame(win, bg=self.WHITE, padx=16, pady=10)
            pie.pack(fill="x")
            self.boton(pie, "Cerrar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="right")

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
                try:
                    cur_u.execute(
                        "UPDATE docentes SET password_hash=%s, password_plain=%s WHERE id=%s",
                        (hash_password(nueva_pwd), nueva_pwd, doc_id),
                    )
                except MySQLError:
                    cur_u.execute(
                        "UPDATE docentes SET password_hash=%s WHERE id=%s",
                        (hash_password(nueva_pwd), doc_id),
                    )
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
            doc_id, usr_sel, nom_sel, grp_sel = int(vals[0]), vals[1], vals[2], vals[3]
            if not messagebox.askyesno(
                "Eliminar docente",
                f"¿Deseas eliminar el usuario '{usr_sel}' ({nom_sel}) del grupo {grp_sel}?\n"
                "Después podrás asignar a otra persona a ese grupo.",
            ):
                return
            db_d = None
            cur_d = None
            try:
                db_d = self.conectar(incluir_bd=True)
                cur_d = db_d.cursor()
                cur_d.execute("SELECT grupo FROM docentes WHERE id=%s", (doc_id,))
                fila_g = cur_d.fetchone()
                grupo_lib = normalizar_a_grupo_oficial(fila_g[0]) if fila_g else normalizar_a_grupo_oficial(grp_sel)
                cur_d.execute("DELETE FROM docentes WHERE id=%s", (doc_id,))
                if grupo_lib:
                    cur_d.execute("SELECT COUNT(*) FROM docentes WHERE grupo=%s", (grupo_lib,))
                    if int(cur_d.fetchone()[0] or 0) == 0:
                        cur_d.execute(
                            "UPDATE grupos SET docente='Por asignar' WHERE grupo=%s",
                            (grupo_lib,),
                        )
                db_d.commit()
                messagebox.showinfo("Docente eliminado", f"Se dio de baja a '{usr_sel}'. El grupo {grupo_lib or grp_sel} quedó libre.")
                self.mostrar("Registro Docentes")
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_d, cur_d)

        self.boton(
            barra_t,
            "👁 Ver contraseña",
            ver_contrasena_sel,
            self.TEAL,
            texto_legible_sobre(self.TEAL),
        ).pack(side="left", padx=(0, 6))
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

        n_tipos = max(1, len(tipos))
        alto_barras = max(150, min(280, 28 + n_tipos * 36))
        cv = tk.Canvas(frame, height=alto_barras, bg=bg, highlightthickness=0)
        cv.pack(fill="both", expand=True)

        paleta = [self.PURPLE, self.TEAL, self.RED, self.GOLD, self.DARK, "#EAB308", self.RED_DARK, self.MUTED]

        def _barras(_e=None):
            cv.delete("all")
            w = max(220, int(cv.winfo_width() or 220))
            h = max(alto_barras, int(cv.winfo_height() or alto_barras))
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
            # Columna de etiqueta a la izquierda; barra a la derecha (sin solaparse)
            label_w = min(150, max(90, int(w * 0.38)))
            m_der = 36
            bar_x0 = 8 + label_w + 8
            bar_max = max(40, w - bar_x0 - m_der)
            fila_h = max(32, min(40, (h - 10) / len(tipos)))
            bar_h = 12
            for i, (tipo, count) in enumerate(tipos):
                y = 8 + i * fila_h
                color = paleta[i % len(paleta)]
                bw = (count / max_c) * bar_max
                etiqueta = str(tipo or "Sin tipo").strip()
                # Truncar según ancho real de la columna de texto
                max_chars = max(10, label_w // 7)
                if len(etiqueta) > max_chars:
                    etiqueta = etiqueta[: max_chars - 1] + "…"
                mid_y = y + fila_h / 2 - 2
                cv.create_text(
                    8,
                    mid_y,
                    text=etiqueta,
                    anchor="w",
                    fill=fg,
                    font=("Segoe UI", 8),
                )
                yb = mid_y - bar_h / 2
                # Pista + barra de valor
                cv.create_rectangle(bar_x0, yb, bar_x0 + bar_max, yb + bar_h, fill=self.BORDER, outline="")
                cv.create_rectangle(bar_x0, yb, bar_x0 + max(bw, 3), yb + bar_h, fill=color, outline="")
                cv.create_text(
                    bar_x0 + bar_max + 6,
                    mid_y,
                    text=str(count),
                    anchor="w",
                    fill=color,
                    font=("Segoe UI", 8, "bold"),
                )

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

    def _valores_kpi_inicio(self):
        """Datos actuales de KPI del dashboard (misma fuente que pagina_inicio)."""
        m = self.obtener_metricas()
        total = int(m.get("Alumnos", 0) or 0)
        presentes = int(m.get("Presentes", 0) or 0)
        retardos = int(m.get("Retardos", 0) or 0)
        faltas = int(m.get("Faltas", 0) or 0)
        incidencias = int(self.contar_incidencias() or 0)
        pct_asist = (presentes / total) if total else 0.0
        base_alerta = max(total, 1)
        return {
            "Alumnos": (total, "Expedientes registrados", 1.0 if total else 0.0),
            "Presentes": (
                presentes,
                f"{pct_asist * 100:.1f}% de asistencia hoy" if total else "Sin registros hoy",
                pct_asist,
            ),
            "Retardos": (retardos, "Registrados hoy", min(retardos / base_alerta, 1.0)),
            "Faltas": (faltas, "Registradas hoy", min(faltas / base_alerta, 1.0)),
            "Incidencias": (
                incidencias,
                "Casos pendientes",
                min(incidencias / max(base_alerta * 0.2, 1), 1.0),
            ),
        }

    def _refrescar_kpis_ui(self):
        """Actualiza cifras de KPI sin reconstruir el panel (mismo ciclo que las campanas)."""
        refs = getattr(self, "_kpi_cards", None) or {}
        if not refs:
            return
        try:
            valores = self._valores_kpi_inicio()
        except Exception:
            return
        for nombre, card in list(refs.items()):
            try:
                if card is None or not card.winfo_exists():
                    refs.pop(nombre, None)
                    continue
            except tk.TclError:
                refs.pop(nombre, None)
                continue
            dato = valores.get(nombre)
            if not dato:
                continue
            valor, detalle, progreso = dato
            try:
                ratio = max(0.0, min(1.0, float(progreso)))
            except (TypeError, ValueError):
                ratio = 0.0
            lbl_val = getattr(card, "_kpi_lbl_val", None)
            lbl_det = getattr(card, "_kpi_lbl_det", None)
            bar = getattr(card, "_kpi_bar", None)
            lbl_pct = getattr(card, "_kpi_lbl_pct", None)
            try:
                if lbl_val is not None and lbl_val.winfo_exists():
                    lbl_val.configure(text=str(valor))
                if lbl_det is not None and lbl_det.winfo_exists():
                    lbl_det.configure(text=detalle)
                if bar is not None and bar.winfo_exists():
                    bar.place(
                        relx=0,
                        rely=0,
                        relheight=1,
                        relwidth=max(ratio, 0.04 if str(valor) not in ("0", "0.0") else 0.0),
                    )
                if lbl_pct is not None and lbl_pct.winfo_exists():
                    lbl_pct.configure(text=f"{int(round(ratio * 100))}%")
            except tk.TclError:
                pass

    def _refrescar_dashboard_inicio_live(self):
        """KPI + bloques del Inicio cuando hay novedades en campanas/alertas."""
        self._refrescar_kpis_ui()
        if getattr(self, "pagina", None) != "Inicio":
            return
        fr = getattr(self, "_dash_live_frame", None)
        if fr is None:
            return
        try:
            if not fr.winfo_exists():
                self._dash_live_frame = None
                return
            for w in fr.winfo_children():
                w.destroy()
            self._pintar_estatus_grupos_dashboard(fr)
            self._pintar_graficas_dashboard(fr)
        except tk.TclError:
            self._dash_live_frame = None
        except Exception:
            pass

    def pagina_inicio(self):
        valores = self._valores_kpi_inicio()
        total = valores["Alumnos"][0]
        presentes = valores["Presentes"][0]
        retardos = valores["Retardos"][0]
        faltas = valores["Faltas"][0]
        incidencias = valores["Incidencias"][0]
        pct_asist = valores["Presentes"][2]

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
        values = [
            ("Alumnos", total, valores["Alumnos"][1], self.PURPLE, lambda: self.abrir_vista_kpi("Alumnos"), "👥", valores["Alumnos"][2]),
            ("Presentes", presentes, valores["Presentes"][1], self.GOLD, lambda: self.abrir_vista_kpi("Presentes"), "✓", pct_asist),
            ("Retardos", retardos, valores["Retardos"][1], self.TEAL, lambda: self.abrir_vista_kpi("Retardos"), "⏱", valores["Retardos"][2]),
            ("Faltas", faltas, valores["Faltas"][1], self.RED, lambda: self.abrir_vista_kpi("Faltas"), "!", valores["Faltas"][2]),
            ("Incidencias", incidencias, valores["Incidencias"][1], self.RED_DARK, lambda: self.abrir_vista_kpi("Incidencias"), "⚠", valores["Incidencias"][2]),
        ]
        cols_kpi = self._columnas_para(min_celda=230, max_cols=3)
        self._kpi_cards = {}
        for i, (nombre, valor, detalle, color, comando, icono, progreso) in enumerate(values):
            card = self.tarjeta(wrap, nombre, valor, detalle, color, comando, icono=icono, progreso=progreso)
            card.grid(row=i // cols_kpi, column=i % cols_kpi, sticky="nsew", padx=5, pady=5)
            wrap.grid_columnconfigure(i % cols_kpi, weight=1, uniform="cards")
            wrap.grid_rowconfigure(i // cols_kpi, weight=1)
            self._kpi_cards[nombre] = card

        live = tk.Frame(self.contenido, bg=self.BG)
        live.pack(fill="both", expand=True)
        self._dash_live_frame = live
        self._pintar_estatus_grupos_dashboard(live)
        self._pintar_graficas_dashboard(live)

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
                ("⬆ Carga masiva alumnos", lambda g=focus: self.carga_masiva_alumnos(grupo_predefinido=g), self.TEAL, "#FFFFFF"),
                ("🗑 Vaciar grupo", lambda g=focus: self._vaciar_alumnos_grupo(g), self.RED, "#FFFFFF"),
                ("Actualizar", lambda g=focus: self._abrir_grupo_desde_dashboard(g), self.BG, texto_legible_sobre(self.BG)),
            ]
        else:
            acciones_items = [
                ("＋ Alta de alumno", self.alta_alumno_individual, self.PURPLE, texto_legible_sobre(self.PURPLE)),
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

        # Índice por grupo oficial (1° A…6° A)
        info_por_grado = {}
        for row in filas:
            grado_row = normalizar_a_grupo_oficial(row[0]) or row[0]
            if grado_row not in info_por_grado:
                info_por_grado[grado_row] = row

        # En vista completa siempre los 6 grupos oficiales; con foco del dashboard solo ese
        if focus:
            grados_mostrar = [normalizar_a_grupo_oficial(focus) or focus]
        else:
            grados_mostrar = list(GRUPOS_OFICIALES)

        # Selector fijo 1°–6° (no depende del Notebook de Windows)
        barra_grados = tk.Frame(box, bg=self.WHITE)
        barra_grados.pack(fill="x", pady=(0, 8))
        tk.Label(
            barra_grados,
            text="Grupos:",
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
                text="Los grupos oficiales (1° A … 6° A) se crean solos. Registra docentes y carga alumnos.",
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
                if (normalizar_a_grupo_oficial(r[4]) or r[4]) == grado and not int(r[8] or 0)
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
                if (normalizar_a_grupo_oficial(a[2]) or a[2]) == grado
            ]
            total_al = len(alumnos_del_grupo)
            retardos_g = sum(int(a[3] or 0) for a in alumnos_del_grupo)
            faltas_g = sum(int(a[4] or 0) for a in alumnos_del_grupo)
            alertas_grupo = [
                r for r in alertas_todas
                if (normalizar_a_grupo_oficial(r[4]) or r[4]) == grado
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
                "🗑 Vaciar grupo",
                lambda g=grupo_nombre: self._vaciar_alumnos_grupo(g),
                self.RED_DARK if hasattr(self, "RED_DARK") else self.RED,
                "#FFFFFF",
            ).pack(side="left", padx=(0, 6))
            self.boton(
                bar_al,
                f"⬆ Cargar alumnos en {grupo_nombre}",
                lambda g=grupo_nombre: self.carga_masiva_alumnos(grupo_predefinido=g),
                self.TEAL,
                "#FFFFFF",
            ).pack(side="left", padx=(0, 6))
            self.boton(
                bar_al,
                "📊 Inasistencias / %",
                lambda g=grupo_nombre: self._ir_a_reporte_inasistencias(g),
                self.PURPLE,
                texto_legible_sobre(self.PURPLE),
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
        grupos_disp = list(GRUPOS_OFICIALES)
        pre = normalizar_a_grupo_oficial(grupo_predefinido) if grupo_predefinido else None
        grupo_ini = pre if pre in grupos_disp else grupos_disp[0]
        datos = self.formulario_modal(
            "Dar de alta alumno",
            [
                ("Apellido paterno del alumno", "", None),
                ("Apellido materno del alumno", "", None),
                ("Nombre(s) del alumno", "", None),
                ("Grupo", grupo_ini, grupos_disp),
                ("Apellido paterno del tutor/a", "", None),
                ("Apellido materno del tutor/a", "", None),
                ("Nombre(s) del tutor/a", "", None),
                ("Número de teléfono", "", None),
            ],
            permitir_vacios=True,
        )
        if not datos:
            return
        ap = datos["Apellido paterno del alumno"].strip()
        am = datos["Apellido materno del alumno"].strip()
        nom = datos["Nombre(s) del alumno"].strip()
        if not ap or not nom:
            messagebox.showwarning("Incompletos", "Captura al menos apellido paterno y nombre(s) del alumno.")
            return
        nombre_al = nombre_completo_alumno(ap, am, nom)
        grupo_al = normalizar_a_grupo_oficial(datos["Grupo"])
        letra = ""
        if grupo_al:
            _g, letra = _parsear_grupo(grupo_al)
            letra = (letra or "A").strip().upper()[:1] or "A"
        tap = datos["Apellido paterno del tutor/a"].strip()
        tam = datos["Apellido materno del tutor/a"].strip()
        tnom = datos["Nombre(s) del tutor/a"].strip()
        tutor_al = nombre_completo_tutor(tap, tam, tnom)
        tel_al = datos["Número de teléfono"].strip()
        if not grupo_al:
            messagebox.showwarning("Grupo inválido", "El grupo debe ser 1° A, 2° A, 3° A, 4° A, 5° A o 6° A.")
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
                """
                INSERT INTO alumnos (
                    nombre, apellido_paterno, apellido_materno, nombres,
                    grupo, letra_grupo, tutor,
                    tutor_apellido_paterno, tutor_apellido_materno, tutor_nombres,
                    telefono, retardos, faltas
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, 0)
                """,
                (nombre_al, ap, am, nom, grupo_al, letra, tutor_al, tap, tam, tnom, tel_al),
            )
            sincronizar_conteo_grupos(cur)
            db.commit()
            messagebox.showinfo(
                "Alumno registrado",
                f"Se dio de alta a '{nombre_al}' en {grupo_al}\nTutor/a: {tutor_al or '—'} · Tel: {tel_al or '—'}",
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
        grupos_disp = list(GRUPOS_OFICIALES)
        grupo_ini = normalizar_a_grupo_oficial(vals[2]) or (grupos_disp[0] if grupos_disp else vals[2])
        tel_act = "" if vals[4] == "—" else vals[4]

        # Cargar campos estructurados si existen
        ap = am = nom = letra = tap = tam = tnom = ""
        tutor_act = "" if vals[3] == "—" else vals[3]
        db_p = None
        cur_p = None
        try:
            db_p = self.conectar(incluir_bd=True)
            cur_p = db_p.cursor()
            cur_p.execute(
                """
                SELECT apellido_paterno, apellido_materno, nombres, letra_grupo,
                       tutor_apellido_paterno, tutor_apellido_materno, tutor_nombres, tutor, telefono
                FROM alumnos WHERE id=%s
                """,
                (alumno_id,),
            )
            row = cur_p.fetchone()
            if row:
                ap, am, nom, letra, tap, tam, tnom, tutor_bd, tel_bd = [x or "" for x in row]
                tutor_act = tutor_bd or tutor_act
                if tel_bd:
                    tel_act = tel_bd
                if not (ap or am or nom) and vals[1]:
                    # Compatibilidad con registros antiguos: Nombre Apellido1 Apellido2
                    partes = str(vals[1]).split()
                    if len(partes) >= 3:
                        nom = " ".join(partes[:-2])
                        ap, am = partes[-2], partes[-1]
                    elif len(partes) == 2:
                        nom, ap = partes[0], partes[1]
                    else:
                        nom = partes[0] if partes else ""
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db_p, cur_p)

        datos = self.formulario_modal(
            "Editar alumno",
            [
                ("Apellido paterno del alumno", ap, None),
                ("Apellido materno del alumno", am, None),
                ("Nombre(s) del alumno", nom, None),
                ("Grupo", grupo_ini, grupos_disp),
                ("Apellido paterno del tutor/a", tap, None),
                ("Apellido materno del tutor/a", tam, None),
                ("Nombre(s) del tutor/a", tnom, None),
                ("Número de teléfono", tel_act, None),
            ],
            permitir_vacios=True,
        )
        if not datos:
            return

        ap = datos["Apellido paterno del alumno"].strip()
        am = datos["Apellido materno del alumno"].strip()
        nom = datos["Nombre(s) del alumno"].strip()
        if not ap or not nom:
            messagebox.showwarning("Incompletos", "Captura al menos apellido paterno y nombre(s) del alumno.")
            return
        nombre_al = nombre_completo_alumno(ap, am, nom)
        grupo_al = normalizar_a_grupo_oficial(datos["Grupo"]) or datos["Grupo"]
        _g, letra = _parsear_grupo(grupo_al)
        letra = (letra or "A").strip().upper()[:1] or "A"
        tap = datos["Apellido paterno del tutor/a"].strip()
        tam = datos["Apellido materno del tutor/a"].strip()
        tnom = datos["Nombre(s) del tutor/a"].strip()
        tutor_al = nombre_completo_tutor(tap, tam, tnom)
        tel_al = datos["Número de teléfono"].strip()

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                """
                UPDATE alumnos SET
                    nombre=%s, apellido_paterno=%s, apellido_materno=%s, nombres=%s,
                    grupo=%s, letra_grupo=%s, tutor=%s,
                    tutor_apellido_paterno=%s, tutor_apellido_materno=%s, tutor_nombres=%s,
                    telefono=%s
                WHERE id=%s
                """,
                (
                    nombre_al, ap, am, nom, grupo_al, letra, tutor_al,
                    tap, tam, tnom, tel_al, alumno_id,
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

    def _vaciar_alumnos_grupo(self, grupo):
        """Elimina masivamente todos los alumnos de un grupo (p. ej. lista nueva / cambio de ciclo parcial)."""
        grupo_oficial = normalizar_a_grupo_oficial(grupo) or str(grupo or "").strip()
        if not grupo_oficial:
            messagebox.showwarning("Grupo", "No se reconoció el grupo.")
            return

        db = None
        cur = None
        total = 0
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT COUNT(*) FROM alumnos WHERE grupo=%s", (grupo_oficial,))
            total = int(cur.fetchone()[0] or 0)
            # Por si hay variantes de nombre de grupo
            if total == 0:
                cur.execute("SELECT COUNT(*) FROM alumnos WHERE grupo=%s", (str(grupo).strip(),))
                total = int(cur.fetchone()[0] or 0)
                if total:
                    grupo_oficial = str(grupo).strip()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
            return
        finally:
            cerrar_conexion(db, cur)

        if total <= 0:
            messagebox.showinfo("Grupo vacío", f"El grupo {grupo_oficial} no tiene alumnos para eliminar.")
            return

        if not messagebox.askyesno(
            "Vaciar grupo",
            f"Se eliminarán TODOS los alumnos del grupo {grupo_oficial} ({total}).\n\n"
            "También se borrarán sus asistencias, incidencias y seguimientos ligados.\n"
            "Esta acción no se puede deshacer desde el programa.\n\n"
            "¿Deseas continuar?",
            icon="warning",
            parent=self.root,
        ):
            return

        datos = self.formulario_modal(
            f"Confirmar vaciado · Grupo {grupo_oficial}",
            [
                (
                    f"Escribe VACIAR para eliminar a los {total} alumno(s)",
                    "",
                    None,
                ),
            ],
        )
        if not datos:
            return
        clave = next(iter(datos.values()), "").strip().upper()
        if clave != "VACIAR":
            messagebox.showwarning(
                "Sin confirmar",
                "Debes escribir la palabra VACIAR para continuar. No se eliminó a nadie.",
            )
            return

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute("SELECT id FROM alumnos WHERE grupo=%s", (grupo_oficial,))
            ids = [int(r[0]) for r in cur.fetchall()]
            if not ids:
                messagebox.showinfo("Grupo vacío", f"El grupo {grupo_oficial} ya no tiene alumnos.")
                return
            ph = ",".join(["%s"] * len(ids))
            # Limpieza explícita de tablas ligadas (además del CASCADE donde exista)
            for tabla, col in (
                ("asistencias", "alumno_id"),
                ("incidencias", "alumno_id"),
                ("seguimientos", "alumno_id"),
                ("alertas_asistencia", "alumno_id"),
            ):
                try:
                    cur.execute(f"DELETE FROM `{tabla}` WHERE `{col}` IN ({ph})", tuple(ids))
                except MySQLError:
                    pass
            try:
                cur.execute(
                    f"DELETE FROM justificantes WHERE alumno_id IN ({ph})",
                    tuple(ids),
                )
            except MySQLError:
                pass
            cur.execute(f"DELETE FROM alumnos WHERE id IN ({ph})", tuple(ids))
            eliminados = cur.rowcount
            sincronizar_conteo_grupos(cur)
            db.commit()
            _invalidar_caches_ui(self)
            messagebox.showinfo(
                "Grupo vaciado",
                f"Se eliminaron {eliminados} alumno(s) del grupo {grupo_oficial}.\n"
                "Ya puedes cargar la nueva lista con «Carga masiva alumnos».",
            )
            if getattr(self, "_grupo_focus", None):
                self._preservar_grupo_focus = True
                self._abrir_grupo_desde_dashboard(grupo_oficial)
            else:
                self.mostrar("Gestión Docentes, Alumnos y Grupos")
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
        def _celda(fila, i):
            return str(fila[i]).strip() if len(fila) > i and fila[i] is not None else ""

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
                    # Formato institucional Excel:
                    # 0 Apellido Pat · 1 Apellido Mat · 2 Nombre(s) · 3 Grado · 4 Grupo
                    # 5 Ap. Pat Tutor · 6 Ap. Mat Tutor · 7 Nombre(s) Tutor
                    ap = _celda(fila, 0)
                    am = _celda(fila, 1)
                    nom = _celda(fila, 2)
                    if not ap and not am and not nom:
                        errores.append(f"Fila {idx}: sin datos del alumno.")
                        continue
                    if not ap or not nom:
                        errores.append(f"Fila {idx}: faltan apellido paterno o nombre(s).")
                        continue

                    letra = normalizar_letra_grupo(_celda(fila, 4)) or "A"
                    if grupo_predefinido:
                        grupo = normalizar_a_grupo_oficial(grupo_predefinido) or str(grupo_predefinido)
                        _g, let_pre = _parsear_grupo(grupo)
                        letra = (let_pre or letra or "A").strip().upper()[:1] or "A"
                    else:
                        grado_txt = normalizar_grado_desde_excel(_celda(fila, 3))
                        if not grado_txt:
                            errores.append(f"Fila {idx}: grado inválido ('{_celda(fila, 3)}'). Usa 1 a 6.")
                            continue
                        grupo = componer_grupo_oficial(grado_txt, letra)
                        if not grupo:
                            errores.append(f"Fila {idx}: no se pudo armar el grupo ({grado_txt} {letra}).")
                            continue

                    tap = _celda(fila, 5)
                    tam = _celda(fila, 6)
                    tnom = _celda(fila, 7)
                    nombre = nombre_completo_alumno(ap, am, nom)
                    tutor = nombre_completo_tutor(tap, tam, tnom)

                    cur.execute(
                        "INSERT IGNORE INTO grupos (grupo, docente, alumnos) VALUES (%s, %s, 0)",
                        (grupo, "Por asignar"),
                    )
                    cur.execute(
                        """
                        INSERT IGNORE INTO alumnos (
                            nombre, apellido_paterno, apellido_materno, nombres,
                            grupo, letra_grupo, tutor,
                            tutor_apellido_paterno, tutor_apellido_materno, tutor_nombres,
                            telefono, retardos, faltas
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '', 0, 0)
                        """,
                        (nombre, ap, am, nom, grupo, letra, tutor, tap, tam, tnom),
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
                msg += f"\nErrores ({len(errores)}):\n" + "\n".join(errores[:10])
                if len(errores) > 10:
                    msg += f"\n… y {len(errores) - 10} más"
            messagebox.showinfo("Carga masiva completada", msg)
            self.mostrar("Grupos y Docentes")
            return True

        ejemplo = [
            ["AGUILAR", "CAMACHO", "EMILIANO", "1", "A", "AGUILAR", "SANCHEZ", "ANA LAURA"],
            ["ALVARADO", "CERVANTES", "XIMENA", "1", "A", "CERVANTES", "MORALES", "MARIA"],
        ]
        if grupo_predefinido:
            grado_num = re.sub(r"[^\d]", "", str(grupo_predefinido)) or "1"
            ejemplo = [
                ["AGUILAR", "CAMACHO", "EMILIANO", grado_num, "A", "AGUILAR", "SANCHEZ", "ANA LAURA"],
            ]
            titulo = f"Carga masiva de alumnos ({grupo_predefinido})"
        else:
            titulo = "Carga masiva de alumnos"

        abrir_modal_carga_masiva(
            self,
            titulo,
            "",
            COLUMNAS_ALUMNOS_EXCEL_CSV,
            ejemplo,
            procesar,
            aceptar_excel=True,
            plantilla_alumnos_excel=True,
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
            cur.execute(
                "SELECT id, fecha, titulo, mensaje FROM comunicados ORDER BY id DESC LIMIT %s",
                (LIMITE_LISTADOS,),
            )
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
        def _calcular():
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
                cur.execute(
                    "SELECT COUNT(*) FROM justificantes WHERE visto_direccion=0 OR estado='Pendiente'"
                )
                cuentas["Justificantes"] = int(cur.fetchone()[0] or 0)
                cur.execute("SELECT COUNT(*) FROM incidencias WHERE estado='Pendiente'")
                cuentas["Conducta / Incidencias"] = int(cur.fetchone()[0] or 0)
            except MySQLError:
                pass
            finally:
                cerrar_conexion(db, cur)
            return cuentas

        return _conteos_con_cache(self, _calcular)

    def _firma_novedades_direccion(self):
        """Huella compacta de novedades para detectar cambios en red sin recargar todo."""
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT "
                "(SELECT COALESCE(MAX(id),0) FROM alertas_asistencia), "
                "(SELECT COALESCE(MAX(id),0) FROM incidencias), "
                "(SELECT COALESCE(MAX(id),0) FROM mensajes_docente), "
                "(SELECT COALESCE(MAX(id),0) FROM justificantes), "
                "(SELECT COUNT(*) FROM incidencias WHERE estado='Pendiente'), "
                "(SELECT COUNT(*) FROM mensajes_docente WHERE estado='Enviado'), "
                "(SELECT COUNT(*) FROM justificantes WHERE estado='Pendiente' OR visto_direccion=0), "
                "(SELECT COUNT(*) FROM alertas_asistencia WHERE visto_direccion=0)"
            )
            fila = cur.fetchone() or (0, 0, 0, 0, 0, 0, 0, 0)
            return tuple(int(x or 0) for x in fila)
        except MySQLError:
            return getattr(self, "_ultima_firma_novedades", (0, 0, 0, 0, 0, 0, 0, 0))
        finally:
            cerrar_conexion(db, cur)

    def _asegurar_polling_alertas(self):
        """Revisa cada 5 s novedades de docentes (alertas, incidencias, mensajes, justificantes)."""
        if getattr(self, "_poll_id", None) is not None:
            return
        if getattr(self, "_ultima_firma_novedades", None) is None:
            self._ultima_firma_novedades = self._firma_novedades_direccion()
        try:
            self._poll_id = self.root.after(5000, self._poll_alertas)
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
            return
        firma = self._firma_novedades_direccion()
        previa = getattr(self, "_ultima_firma_novedades", None)
        if previa is not None and firma != previa:
            self._ultima_firma_novedades = firma
            _invalidar_caches_ui(self)
            _refrescar_campanas_ui(self)
            self._refrescar_menu_lateral()
            # KPIs / dashboard al mismo tiempo que la campana (sin forzar recarga manual)
            try:
                self._refrescar_dashboard_inicio_live()
            except Exception:
                pass
            # Aviso solo si aumentaron pendientes / ids (novedad real)
            max_a, max_i, max_m, max_j, n_inc, n_msg, n_just, n_al = firma
            p_a, p_i, p_m, p_j, p_inc, p_msg, p_just, p_al = previa
            lineas = []
            dest = "Inicio"
            if max_i > p_i or n_inc > p_inc:
                lineas.append(f"Incidencias pendientes: {n_inc}")
                dest = "Conducta / Incidencias"
            if max_m > p_m or n_msg > p_msg:
                lineas.append(f"Mensajes de docentes: {n_msg}")
                dest = "Mensajes de Docentes" if not lineas[:-1] else dest
            if max_j > p_j or n_just > p_just:
                lineas.append(f"Justificantes por revisar: {n_just}")
            if max_a > p_a or n_al > p_al:
                lineas.append(f"Alertas de asistencia: {n_al}")
            if lineas:
                self._mostrar_aviso_novedades(lineas, dest)
        elif previa is None:
            self._ultima_firma_novedades = firma
        self._asegurar_polling_alertas()

    def _mostrar_aviso_novedades(self, lineas, destino="Inicio"):
        try:
            toast = tk.Toplevel(self.root)
            toast.overrideredirect(True)
            toast.attributes("-topmost", True)
            toast.configure(bg=self.RED, padx=2, pady=2)
            cuerpo = tk.Frame(toast, bg=self.WHITE, padx=16, pady=12)
            cuerpo.pack()
            fg = texto_legible_sobre(self.WHITE)
            tk.Label(
                cuerpo,
                text="🔔 Novedad de docentes",
                bg=self.WHITE,
                fg=self.RED,
                font=("Segoe UI", 10, "bold"),
            ).pack(anchor="w")
            for txt in lineas[:4]:
                tk.Label(
                    cuerpo,
                    text=txt,
                    bg=self.WHITE,
                    fg=fg,
                    font=("Segoe UI", 9),
                    justify="left",
                ).pack(anchor="w", pady=(6, 0))
            botones = tk.Frame(cuerpo, bg=self.WHITE)
            botones.pack(fill="x", pady=(10, 0))

            def ver():
                toast.destroy()
                self.mostrar(destino)

            self.boton(botones, "Abrir", ver, self.RED, "#FFFFFF").pack(side="left", padx=(0, 6))
            self.boton(botones, "Cerrar", toast.destroy, self.BG, texto_legible_sobre(self.BG)).pack(side="left")
            toast.update_idletasks()
            x = self.root.winfo_rootx() + self.root.winfo_width() - toast.winfo_width() - 24
            y = self.root.winfo_rooty() + self.root.winfo_height() - toast.winfo_height() - 48
            toast.geometry(f"+{max(0, x)}+{max(0, y)}")
            toast.after(10000, lambda: toast.winfo_exists() and toast.destroy())
        except tk.TclError:
            pass

    def _mostrar_aviso_alerta(self, filas):
        lineas = [
            f"{alumno} · {grupo}: {fal} falta(s), {ret} retardo(s) (por {docente})"
            for _id, docente, alumno, grupo, _tipo, ret, fal in filas[:3]
        ]
        if len(filas) > 3:
            lineas.append(f"+ {len(filas) - 3} alerta(s) más")
        self._mostrar_aviso_novedades(lineas or ["Nueva alerta de asistencia"], "Gestión Docentes, Alumnos y Grupos")

    def pagina_mensajes_docentes(self):
        rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, fecha, docente, asunto, mensaje, estado, respuesta "
                "FROM mensajes_docente ORDER BY id DESC LIMIT %s",
                (LIMITE_LISTADOS,),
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
            cur.execute(
                "SELECT id, fecha, entrada FROM bitacora ORDER BY id DESC LIMIT %s",
                (LIMITE_LISTADOS,),
            )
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
        alumnos = inc = alertas_nuevas = just_pend = 0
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
            cur.execute(
                "SELECT COUNT(*) FROM justificantes WHERE visto_direccion=0 OR estado='Pendiente'"
            )
            just_pend = cur.fetchone()[0]
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)
        items = []
        if just_pend:
            items.append((
                f"{just_pend} justificante(s) de docentes",
                "Revisa la evidencia y valida o rechaza.",
                self.BLUE_SOFT,
                "Justificantes",
            ))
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
            try:
                cur.execute(
                    """
                    SELECT i.id, i.fecha, a.nombre, a.grupo, i.tipo, COALESCE(i.gravedad, 'Leve'), i.descripcion, i.estado
                    FROM incidencias i JOIN alumnos a ON a.id = i.alumno_id
                    ORDER BY (CASE WHEN UPPER(COALESCE(i.gravedad,'Leve'))='GRAVE' AND i.estado='Pendiente' THEN 0 ELSE 1 END),
                             i.id DESC
                    LIMIT %s
                    """,
                    (LIMITE_LISTADOS,),
                )
            except MySQLError:
                cur.execute(
                    """
                    SELECT i.id, i.fecha, a.nombre, a.grupo, i.tipo, 'Leve', i.descripcion, i.estado
                    FROM incidencias i JOIN alumnos a ON a.id = i.alumno_id
                    ORDER BY i.id DESC
                    LIMIT %s
                    """,
                    (LIMITE_LISTADOS,),
                )
            incs = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        itable = self.crear_tabla(
            incbox,
            ("ID", "Fecha", "Alumno", "Grupo", "Tipo", "Grado", "Descripción", "Estado"),
            incs,
            {"Alumno": 130, "Tipo": 100, "Grado": 80, "Descripción": 180},
            10,
        )
        itable.tag_configure("grave", background=self.RED_SOFT, foreground=texto_legible_sobre(self.RED_SOFT))
        for item in itable.get_children():
            vals = itable.item(item, "values")
            if len(vals) >= 6 and str(vals[5]).strip().casefold() == "grave" and str(vals[-1]).strip() == "Pendiente":
                itable.item(item, tags=("grave",))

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
                _invalidar_caches_ui(self)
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
                _invalidar_caches_ui(self)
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
            pesos=[7, 12, 14, 8, 12, 8, 26, 8],
        )

   # Reemplaza el método `pagina_cartas_compromiso` dentro de `PanelDireccion` con esta versión:

    def pagina_cartas_compromiso(self):
        if not getattr(self, "_cartas_f_desde", None):
            self._cartas_f_desde = (date.today() - timedelta(days=90)).isoformat()
        if not getattr(self, "_cartas_f_hasta", None):
            self._cartas_f_hasta = date.today().isoformat()
        if not hasattr(self, "_cartas_busq"):
            self._cartas_busq = ""
        if not hasattr(self, "_cartas_solo_pdf"):
            self._cartas_solo_pdf = True

        sec_cc = self.seccion(self.contenido, "Alumnos candidatos a Carta Compromiso")
        sec_cc.pack(fill="both", expand=True, padx=18, pady=(14, 6))
        box = sec_cc.body

        tk.Label(
            box,
            text="Aparecen alumnos con 3+ faltas, 3+ retardos o una incidencia GRAVE pendiente. "
            "Selecciona uno y pulsa «Generar carta compromiso».",
            bg=self.BLUE_SOFT,
            fg=texto_legible_sobre(self.BLUE_SOFT),
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=6,
            anchor="w",
            wraplength=780,
            justify="left",
        ).pack(fill="x", pady=(0, 8))

        rows = []
        graves_ids = set()
        seg_rows = []
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, nombre, grupo, retardos, faltas, tutor, telefono FROM alumnos "
                "WHERE faltas >= %s OR retardos >= %s ORDER BY faltas DESC, retardos DESC",
                (UMBRAL_FALTAS, UMBRAL_FALTAS),
            )
            rows = list(cur.fetchall())
            try:
                cur.execute(
                    """
                    SELECT DISTINCT a.id, a.nombre, a.grupo, a.retardos, a.faltas, a.tutor, a.telefono
                    FROM incidencias i
                    JOIN alumnos a ON a.id = i.alumno_id
                    WHERE i.estado='Pendiente' AND UPPER(COALESCE(i.gravedad,'Leve'))='GRAVE'
                    """
                )
                for fila in cur.fetchall():
                    graves_ids.add(int(fila[0]))
                    if not any(int(r[0]) == int(fila[0]) for r in rows):
                        rows.append(fila)
            except MySQLError:
                pass
            f_desde = getattr(self, "_cartas_f_desde", "") or ""
            f_hasta = getattr(self, "_cartas_f_hasta", "") or ""
            busq_al = (getattr(self, "_cartas_busq", "") or "").strip()
            solo_cartas = bool(getattr(self, "_cartas_solo_pdf", True))
            sql = (
                "SELECT s.id, s.fecha, a.nombre, a.grupo, s.nota, COALESCE(s.carta_pdf, '') "
                "FROM seguimientos s JOIN alumnos a ON a.id = s.alumno_id WHERE 1=1"
            )
            params = []
            if f_desde:
                sql += " AND s.fecha >= %s"
                params.append(f_desde)
            if f_hasta:
                sql += " AND s.fecha <= %s"
                params.append(f_hasta)
            if busq_al:
                sql += " AND (a.nombre LIKE %s OR a.grupo LIKE %s)"
                params.extend([f"%{busq_al}%", f"%{busq_al}%"])
            if solo_cartas:
                sql += " AND (s.nota LIKE %s OR COALESCE(s.carta_pdf,'') <> '')"
                params.append("[CARTA COMPROMISO%")
            sql += " ORDER BY s.fecha DESC, s.id DESC LIMIT %s"
            params.append(LIMITE_LISTADOS)
            try:
                cur.execute(sql, tuple(params))
            except MySQLError:
                # Sin columna carta_pdf (BD antigua)
                sql2 = sql.replace("COALESCE(s.carta_pdf, '')", "''").replace(
                    "OR COALESCE(s.carta_pdf,'') <> ''", "OR 0=1"
                )
                try:
                    cur.execute(sql2, tuple(params))
                except MySQLError:
                    cur.execute(
                        "SELECT s.id, s.fecha, a.nombre, a.grupo, s.nota, '' "
                        "FROM seguimientos s JOIN alumnos a ON a.id = s.alumno_id "
                        "ORDER BY s.id DESC LIMIT %s",
                        (LIMITE_LISTADOS,),
                    )
            seg_rows = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        def _situacion(aid, r, f):
            partes = []
            if int(aid) in graves_ids:
                partes.append("Incidencia grave")
            if int(f) >= UMBRAL_FALTAS:
                partes.append("Inasistencias frecuentes")
            if int(r) >= UMBRAL_FALTAS:
                partes.append("Retardos reiterados")
            return " · ".join(partes) if partes else "Seguimiento"

        filas = [
            (
                i,
                n,
                g,
                t or "—",
                tel or "—",
                r,
                f,
                _situacion(i, r, f),
            )
            for i, n, g, r, f, t, tel in rows
        ]
        table = self.crear_tabla(
            box,
            ("ID", "Alumno", "Grupo", "Tutor/a", "Teléfono", "Retardos", "Faltas", "Situación"),
            filas,
            {"Alumno": 155, "Tutor/a": 135, "Teléfono": 105, "Situación": 180},
            6,
        )
        table.tag_configure("grave", background=self.RED_SOFT, foreground=texto_legible_sobre(self.RED_SOFT))
        for item in table.get_children():
            vals = table.item(item, "values")
            if vals and "grave" in str(vals[7]).casefold():
                table.item(item, tags=("grave",))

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
            var_cond = tk.BooleanVar(value=int(al_id) in graves_ids)
            var_salud = tk.BooleanVar(value=False)

            fila_chks = tk.Frame(chk_frame, bg=self.WHITE)
            fila_chks.pack(fill="x")
            # Cuadrícula de 2 columnas: los 4 motivos siempre quedan visibles,
            # sin importar el ancho de la ventana.
            fila_chks.grid_columnconfigure(0, weight=1, uniform="motivos_carta")
            fila_chks.grid_columnconfigure(1, weight=1, uniform="motivos_carta")
            for idx_c, (texto_c, var_c) in enumerate([
                ("Inasistencias frecuentes", var_inasist),
                ("Retardos reiterados", var_retard),
                ("Incidencia de convivencia / conducta", var_cond),
                ("Situación de salud o seguimiento especial", var_salud),
            ]):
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
                    anchor="w",
                ).grid(row=idx_c // 2, column=idx_c % 2, sticky="w", padx=(0, 10), pady=1)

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
                )[:480]
                # Guarda PDF en carpeta del sistema para poder reabrirla después
                os.makedirs(CARTAS_DIR, exist_ok=True)
                nombre_limpio = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in str(al_nombre))[:60]
                ruta_pdf = os.path.join(CARTAS_DIR, f"Carta_{nombre_limpio}_{hoy_iso}_{al_id}.pdf")
                try:
                    _escribir_pdf_carta(ruta_pdf, payload)
                except OSError as e:
                    messagebox.showerror("Error al guardar PDF", str(e), parent=win)
                    return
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
                    try:
                        cur_r.execute(
                            "INSERT INTO seguimientos (alumno_id, fecha, nota, carta_pdf) VALUES (%s, %s, %s, %s)",
                            (int(al_id), hoy_iso, nota_resumen, ruta_pdf),
                        )
                    except MySQLError:
                        cur_r.execute(
                            "INSERT INTO seguimientos (alumno_id, fecha, nota) VALUES (%s, %s, %s)",
                            (int(al_id), hoy_iso, nota_resumen),
                        )
                    cur_r.execute(
                        "INSERT INTO bitacora (fecha, entrada) VALUES (%s, %s)",
                        (hoy_iso, f"Carta compromiso generada para {al_nombre} ({al_grupo}) · C. {tutor_guardar or '—'}."),
                    )
                    db_r.commit()
                    messagebox.showinfo(
                        "Guardado",
                        "Carta compromiso registrada.\n\n"
                        "Para volver a verla: Cartas Compromiso → tabla inferior → "
                        "selecciona el registro → «Abrir carta (PDF)».",
                        parent=win,
                    )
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

        filas_seg = []
        rutas_carta = {}
        for sid, fecha_s, nom_s, gpo_s, nota_s, pdf_s in seg_rows:
            pdf_ruta = str(pdf_s or "").strip()
            rutas_carta[int(sid)] = pdf_ruta
            tiene = "Sí · PDF" if pdf_ruta and os.path.isfile(pdf_ruta) else (
                "Registrada" if str(nota_s).startswith("[CARTA") else "Nota"
            )
            filas_seg.append((sid, fecha_s, nom_s, gpo_s, nota_s, tiene))

        # Referencia se asigna al crear la tabla inferior (más abajo)
        estado_tabla_seg = {"tabla": None}

        def abrir_carta_guardada():
            tabla_seg = estado_tabla_seg.get("tabla")
            if tabla_seg is None or not tabla_seg.winfo_exists():
                messagebox.showwarning("Sin historial", "Desplázate a la tabla de seguimientos y selecciona una carta.")
                return
            if not tabla_seg.selection():
                messagebox.showwarning(
                    "Selecciona",
                    "En la tabla «Seguimientos y cartas…» selecciona la fila de la carta y vuelve a pulsar Abrir.",
                )
                return
            sid = int(tabla_seg.item(tabla_seg.selection()[0], "values")[0])
            ruta = rutas_carta.get(sid, "")
            if not ruta or not os.path.isfile(ruta):
                messagebox.showinfo(
                    "Sin PDF en el sistema",
                    "Este registro no tiene PDF guardado en el sistema.\n\n"
                    "Vuelve a generar la carta y pulsa «Guardar en sistema» "
                    "(así se crea el PDF para reabrirla).\n\n"
                    f"También puedes revisar la carpeta:\n{CARTAS_DIR}",
                )
                return
            try:
                if sys.platform.startswith("win"):
                    os.startfile(ruta)  # noqa: S606
                elif sys.platform == "darwin":
                    import subprocess
                    subprocess.Popen(["open", ruta])
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", ruta])
            except OSError as e:
                messagebox.showerror("No se pudo abrir", f"{e}\n\nRuta:\n{ruta}")

        def revelar_carpeta_cartas():
            os.makedirs(CARTAS_DIR, exist_ok=True)
            try:
                if sys.platform.startswith("win"):
                    os.startfile(CARTAS_DIR)  # noqa: S606
                else:
                    messagebox.showinfo("Carpeta de cartas", CARTAS_DIR)
            except OSError as e:
                messagebox.showerror("Error", str(e))

        self.boton(actions, "📄 Generar carta compromiso", abrir_formato_carta, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(actions, "📂 Abrir carta (PDF)", abrir_carta_guardada, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(
            side="left", padx=(0, 6)
        )
        self.boton(actions, "📁 Carpeta de cartas", revelar_carpeta_cartas, self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        agregar_botones_pdf(
            self, actions, table, "alertas", "Alumnos candidatos a carta compromiso", "candidatos_carta_compromiso",
            subtitulo="Alumnos que alcanzaron el umbral de faltas o retardos",
            cabecera=[("Emite", "Dirección escolar")], pesos=[22, 8, 20, 13, 9, 8, 20],
        )

        sec_seg = self.seccion(self.contenido, "Historial de cartas / seguimientos · consulta por fechas")
        sec_seg.pack(fill="both", expand=True, padx=18, pady=6)
        fg_seg = texto_legible_sobre(self.WHITE)

        filt = tk.Frame(sec_seg.body, bg=self.WHITE)
        filt.pack(fill="x", pady=(0, 8))
        tk.Label(filt, text="Desde", bg=self.WHITE, fg=fg_seg, font=("Segoe UI", 8, "bold")).pack(side="left")
        ent_desde = tk.Entry(
            filt, width=12, font=("Segoe UI", 9), bg=self.WHITE, fg=fg_seg, insertbackground=fg_seg,
            relief="flat", highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE, bd=0,
        )
        ent_desde.insert(0, self._cartas_f_desde)
        ent_desde.pack(side="left", padx=(4, 10), ipady=3)
        tk.Label(filt, text="Hasta", bg=self.WHITE, fg=fg_seg, font=("Segoe UI", 8, "bold")).pack(side="left")
        ent_hasta = tk.Entry(
            filt, width=12, font=("Segoe UI", 9), bg=self.WHITE, fg=fg_seg, insertbackground=fg_seg,
            relief="flat", highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE, bd=0,
        )
        ent_hasta.insert(0, self._cartas_f_hasta)
        ent_hasta.pack(side="left", padx=(4, 10), ipady=3)
        tk.Label(filt, text="Alumno / grupo", bg=self.WHITE, fg=fg_seg, font=("Segoe UI", 8, "bold")).pack(side="left")
        ent_busq = tk.Entry(
            filt, width=22, font=("Segoe UI", 9), bg=self.WHITE, fg=fg_seg, insertbackground=fg_seg,
            relief="flat", highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE, bd=0,
        )
        ent_busq.insert(0, self._cartas_busq)
        ent_busq.pack(side="left", padx=(4, 10), ipady=3)
        var_solo = tk.BooleanVar(value=bool(self._cartas_solo_pdf))
        tk.Checkbutton(
            filt,
            text="Solo cartas compromiso",
            variable=var_solo,
            bg=self.WHITE,
            fg=fg_seg,
            selectcolor=self.WHITE,
            activebackground=self.WHITE,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(0, 8))

        def aplicar_filtro_cartas():
            d1 = ent_desde.get().strip()
            d2 = ent_hasta.get().strip()
            for etiqueta, valor in (("Desde", d1), ("Hasta", d2)):
                if valor:
                    try:
                        date.fromisoformat(valor)
                    except ValueError:
                        messagebox.showwarning("Fecha inválida", f"{etiqueta}: usa AAAA-MM-DD.")
                        return
            self._cartas_f_desde = d1
            self._cartas_f_hasta = d2
            self._cartas_busq = ent_busq.get().strip()
            self._cartas_solo_pdf = bool(var_solo.get())
            self.mostrar("Cartas Compromiso")

        def limpiar_filtro_cartas():
            self._cartas_f_desde = (date.today() - timedelta(days=90)).isoformat()
            self._cartas_f_hasta = date.today().isoformat()
            self._cartas_busq = ""
            self._cartas_solo_pdf = True
            self.mostrar("Cartas Compromiso")

        def ir_calendario_cartas():
            # Abre el calendario en el mes del filtro "Hasta" (o hoy)
            try:
                ref = date.fromisoformat(self._cartas_f_hasta or date.today().isoformat())
            except ValueError:
                ref = date.today()
            self.cal_anio, self.cal_mes = ref.year, ref.month
            self.mostrar("Calendario")

        self.boton(filt, "Buscar", aplicar_filtro_cartas, self.GOLD, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(filt, "Limpiar", limpiar_filtro_cartas, self.BG, texto_legible_sobre(self.BG)).pack(side="left", padx=(0, 6))
        self.boton(filt, "Ver en calendario", ir_calendario_cartas, self.TEAL, texto_legible_sobre(self.TEAL)).pack(side="left")

        barra_seg = tk.Frame(sec_seg.body, bg=self.WHITE)
        barra_seg.pack(fill="x", pady=(0, 8))
        self.boton(barra_seg, "📂 Abrir carta (PDF)", abrir_carta_guardada, self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(
            side="left", padx=(0, 6)
        )
        self.boton(barra_seg, "📁 Carpeta de cartas", revelar_carpeta_cartas, self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        tk.Label(
            barra_seg,
            text=f"{len(filas_seg)} registro(s) · selecciona una fila y ábrela (doble clic también sirve)",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(8, 0))

        tabla_seg = self.crear_tabla(
            sec_seg.body,
            ("ID", "Fecha", "Alumno", "Grupo", "Acuerdo / Nota", "Documento"),
            filas_seg,
            {"Alumno": 140, "Acuerdo / Nota": 220, "Documento": 90},
            6,
        )
        estado_tabla_seg["tabla"] = tabla_seg
        tabla_seg.bind("<Double-1>", lambda e: abrir_carta_guardada())
        ent_busq.bind("<Return>", lambda e: aplicar_filtro_cartas())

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
                "SELECT j.id, COALESCE(a.nombre, j.alumno), j.grupo, j.fecha, j.motivo, "
                "j.evidencia_ruta, j.estado, COALESCE(j.docente, ''), "
                "COALESCE(j.visto_direccion, 1), "
                "(j.evidencia_blob IS NOT NULL AND LENGTH(j.evidencia_blob) > 0) AS tiene_blob, "
                "COALESCE(j.evidencia_nombre, '') "
                "FROM justificantes j LEFT JOIN alumnos a ON a.id = j.alumno_id "
                "ORDER BY (j.estado='Pendiente') DESC, j.visto_direccion ASC, j.id DESC"
            )
            just_rows = cur.fetchall()
            # Al abrir la bandeja, marcar como vistos (la evidencia queda registrada)
            cur.execute(
                "UPDATE justificantes SET visto_direccion=1 "
                "WHERE visto_direccion=0"
            )
            db.commit()
            _invalidar_caches_ui(self)
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        try:
            self._refrescar_menu_lateral()
        except Exception:
            pass

        pendientes = sum(1 for r in just_rows if str(r[6] or "") == "Pendiente")
        nuevos = sum(1 for r in just_rows if not int(r[8] or 0))
        sec = self.seccion(
            self.contenido,
            f"Justificantes recibidos por Dirección ({len(just_rows)} · {pendientes} pendientes)",
        )
        sec.pack(fill="both", expand=True, padx=18, pady=(14, 14))

        tk.Label(
            sec.body,
            text=(
                "Evidencia enviada por docentes con «Guardar y enviar». "
                "Revisa la imagen, valida o rechaza. "
                + (f"Hay {nuevos} sin revisar." if nuevos else "Todos los enviados ya fueron abiertos.")
            ),
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(0, 8))

        filas_just = []
        rutas_por_id = {}
        for jid, jal, jgrp, jfch, jmot, jev, jest, jdoc, jvisto, tiene_blob, jev_nom in just_rows:
            rutas_por_id[str(jid)] = jev or ""
            if int(tiene_blob or 0) or (jev and str(jev).strip()):
                ev_txt = os.path.basename(jev_nom or jev) if (jev_nom or jev) else "Con imagen"
                if not ev_txt or ev_txt in (".",):
                    ev_txt = "Con imagen"
            else:
                ev_txt = "Sin imagen"
            marca = "● " if (not int(jvisto or 0) or str(jest) == "Pendiente") else ""
            alumno_txt = f"{marca}{jal}"
            filas_just.append((jid, alumno_txt, jgrp, jfch, (jdoc or "—"), jmot, ev_txt, jest))

        jtable = self.crear_tabla(
            sec.body,
            ("ID", "Alumno", "Grupo", "Fecha", "Docente", "Motivo", "Evidencia", "Estado"),
            filas_just,
            {"Alumno": 150, "Docente": 120, "Motivo": 180, "Evidencia": 120},
            10,
        )
        jtable.tag_configure("pendiente", background=self.BLUE_SOFT, foreground=texto_legible_sobre(self.BLUE_SOFT))
        jtable.tag_configure("con_ev", background=self.GREEN_SOFT, foreground=texto_legible_sobre(self.GREEN_SOFT))
        for item in jtable.get_children():
            vals = jtable.item(item, "values")
            tags = []
            if str(vals[7]) == "Pendiente":
                tags.append("pendiente")
            elif str(vals[6]) not in ("Sin imagen",):
                tags.append("con_ev")
            if tags:
                jtable.item(item, tags=tuple(tags))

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

    def _detalle_dia_cartas_calendario(self, fecha_iso, cartas_dia, eventos_dia=None):
        """Consulta rápida: cartas del día + atajo al historial filtrado."""
        try:
            fecha_fmt = date.fromisoformat(fecha_iso).strftime("%d/%m/%Y")
        except ValueError:
            fecha_fmt = fecha_iso
        win = tk.Toplevel(self.root)
        win.title(f"Día {fecha_fmt}")
        win.configure(bg=self.BG)
        win.transient(self.root)
        win.geometry("560x420")
        win.minsize(480, 320)

        head = tk.Frame(win, bg=self.NAVY, padx=16, pady=12)
        head.pack(fill="x")
        tk.Label(head, text=f"Cartas compromiso · {fecha_fmt}", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(
            head,
            text=f"{len(cartas_dia)} carta(s) este día" + (f" · {len(eventos_dia)} evento(s)" if eventos_dia else ""),
            bg=self.NAVY,
            fg=self.TEAL,
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        body = tk.Frame(win, bg=self.BG, padx=16, pady=12)
        body.pack(fill="both", expand=True)
        filas = []
        rutas = {}
        for idx, (nom, gpo, pdf, _nota) in enumerate(cartas_dia):
            clave = f"{idx}:{nom}"
            rutas[clave] = pdf
            filas.append((nom, gpo, "Sí · PDF" if pdf and os.path.isfile(pdf) else "Sin PDF"))
        tabla = self.crear_tabla(body, ("Alumno", "Grupo", "Documento"), filas, {"Alumno": 200, "Documento": 100}, min(8, max(3, len(filas))))

        def abrir_sel():
            if not tabla.selection():
                messagebox.showwarning("Selecciona", "Selecciona una carta de la lista.", parent=win)
                return
            vals = tabla.item(tabla.selection()[0], "values")
            # Busca PDF por nombre+grupo
            for nom, gpo, pdf, _n in cartas_dia:
                if nom == vals[0] and gpo == vals[1]:
                    if pdf and os.path.isfile(pdf):
                        try:
                            os.startfile(pdf)  # noqa: S606
                        except OSError as e:
                            messagebox.showerror("Error", str(e), parent=win)
                    else:
                        messagebox.showinfo("Sin PDF", "Esta carta no tiene PDF guardado en el sistema.", parent=win)
                    return

        def ver_en_historial():
            self._cartas_f_desde = fecha_iso
            self._cartas_f_hasta = fecha_iso
            self._cartas_busq = ""
            self._cartas_solo_pdf = True
            win.destroy()
            self.mostrar("Cartas Compromiso")

        pie = tk.Frame(win, bg=self.WHITE, padx=16, pady=10, highlightbackground=self.BORDER, highlightthickness=1)
        pie.pack(fill="x")
        self.boton(pie, "Cerrar", win.destroy, self.BG, texto_legible_sobre(self.BG), True).pack(side="right", padx=(6, 0))
        self.boton(pie, "📂 Abrir PDF", abrir_sel, self.PURPLE, texto_legible_sobre(self.PURPLE), True).pack(side="right", padx=(6, 0))
        self.boton(pie, "Ver en historial", ver_en_historial, self.GOLD, "#FFFFFF", True).pack(side="right")
        tabla.bind("<Double-1>", lambda e: abrir_sel())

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
        cartas_mes = []
        db = None
        cur = None
        f_ini_mes = f"{self.cal_anio:04d}-{self.cal_mes:02d}-01"
        f_fin_mes = f"{self.cal_anio:04d}-{self.cal_mes:02d}-{calendar.monthrange(self.cal_anio, self.cal_mes)[1]:02d}"
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            # Solo el mes visible (evita cargar todo el historial dos veces)
            cur.execute(
                "SELECT id, fecha, hora, titulo FROM eventos WHERE fecha BETWEEN %s AND %s ORDER BY fecha, hora",
                (f_ini_mes, f_fin_mes),
            )
            rows = cur.fetchall()
            todos_eventos = [(f, h, t) for _id, f, h, t in rows]
            try:
                cur.execute(
                    """
                    SELECT s.fecha, a.nombre, a.grupo, COALESCE(s.carta_pdf, ''), s.nota
                    FROM seguimientos s JOIN alumnos a ON a.id = s.alumno_id
                    WHERE s.fecha BETWEEN %s AND %s
                      AND (s.nota LIKE %s OR COALESCE(s.carta_pdf,'') <> '')
                    ORDER BY s.fecha, a.nombre
                    """,
                    (f_ini_mes, f_fin_mes, "[CARTA COMPROMISO%"),
                )
                cartas_mes = cur.fetchall()
            except MySQLError:
                cur.execute(
                    """
                    SELECT s.fecha, a.nombre, a.grupo, '', s.nota
                    FROM seguimientos s JOIN alumnos a ON a.id = s.alumno_id
                    WHERE s.fecha BETWEEN %s AND %s AND s.nota LIKE %s
                    ORDER BY s.fecha, a.nombre
                    """,
                    (f_ini_mes, f_fin_mes, "[CARTA COMPROMISO%"),
                )
                cartas_mes = cur.fetchall()
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
        finally:
            cerrar_conexion(db, cur)

        eventos_por_fecha = {}
        for f_ev, h_ev, t_ev in todos_eventos:
            hora_txt = str(h_ev or "08:00")
            eventos_por_fecha.setdefault(str(f_ev)[:10], []).append(f"{hora_txt} · {t_ev}")

        cartas_por_fecha = {}
        for f_c, nom_c, gpo_c, pdf_c, nota_c in cartas_mes:
            cartas_por_fecha.setdefault(str(f_c)[:10], []).append(
                (nom_c, gpo_c, str(pdf_c or "").strip(), str(nota_c or ""))
            )

        tk.Label(
            box,
            text="Verde = eventos escolares  ·  Dorado = día con carta(s) compromiso  ·  Clic en día con carta para consultarlas",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        grid_cal = tk.Frame(box, bg=self.BORDER, padx=1, pady=1)
        grid_cal.pack(fill="both", expand=True)

        for col_idx, dia_nom in enumerate(DIAS_ES):
            grid_cal.grid_columnconfigure(col_idx, weight=1, uniform="cal_cols")
            tk.Label(grid_cal, text=dia_nom, bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 9, "bold"), pady=8).grid(
                row=0, column=col_idx, sticky="nsew", padx=1, pady=1
            )

        cal_obj = calendar.Calendar(firstweekday=0)
        semanas = cal_obj.monthdayscalendar(self.cal_anio, self.cal_mes)

        def _abrir_dia_calendario(fecha_iso, evs_dia, cartas_dia):
            if cartas_dia:
                self._detalle_dia_cartas_calendario(fecha_iso, cartas_dia, evs_dia)
            else:
                self.agregar_evento(fecha_inicial=fecha_iso)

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
                cartas_dia = cartas_por_fecha.get(fecha_iso, [])
                es_hoy = dia_num == hoy.day and self.cal_mes == hoy.month and self.cal_anio == hoy.year

                if cartas_dia:
                    bg_celda = self.YELLOW_SOFT if not es_hoy else _mezclar_hex(self.BLUE_SOFT, self.GOLD, 0.35)
                elif es_hoy:
                    bg_celda = self.BLUE_SOFT
                elif evs_dia:
                    bg_celda = self.GREEN_SOFT
                else:
                    bg_celda = self.WHITE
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
                widgets_clic = [celda, top_celda, lbl_dia]
                if cartas_dia:
                    badge = tk.Label(
                        top_celda,
                        text=f"📄 {len(cartas_dia)}",
                        bg=bg_celda,
                        fg=self.GOLD if _color_claro_o_oscuro(bg_celda) == "oscuro" else "#92400E",
                        font=("Segoe UI", 8, "bold"),
                    )
                    badge.pack(side="right")
                    widgets_clic.append(badge)

                lineas = []
                if cartas_dia:
                    lineas.append(f"Carta: {cartas_dia[0][0]}" + (f" (+{len(cartas_dia) - 1})" if len(cartas_dia) > 1 else ""))
                if evs_dia:
                    lineas.append(evs_dia[0] if len(evs_dia) == 1 else f"{evs_dia[0]} (+{len(evs_dia) - 1})")
                lbl_ev = None
                if lineas:
                    lbl_ev = tk.Label(
                        celda,
                        text="\n".join(lineas),
                        bg=bg_celda,
                        fg=texto_legible_sobre(bg_celda),
                        font=("Segoe UI", 8, "bold"),
                        anchor="w",
                        justify="left",
                        wraplength=160,
                        padx=8,
                    )
                    lbl_ev.pack(fill="x", anchor="w")
                    widgets_clic.append(lbl_ev)

                for w_c in widgets_clic:
                    w_c.bind(
                        "<Button-1>",
                        lambda e, f=fecha_iso, ev=list(evs_dia), ct=list(cartas_dia): _abrir_dia_calendario(f, ev, ct),
                    )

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

        if cartas_mes:
            sec_cartas = self.seccion(
                self.contenido,
                f"Cartas compromiso de {nombre_mes} {self.cal_anio} ({len(cartas_mes)})",
            )
            sec_cartas.pack(fill="x", padx=18, pady=(0, 14))
            filas_c = [
                (str(f), n, g, "Sí" if (p and os.path.isfile(p)) else "No", (nota[:80] + "…") if len(nota) > 80 else nota)
                for f, n, g, p, nota in cartas_mes
            ]
            self.crear_tabla(
                sec_cartas.body,
                ("Fecha", "Alumno", "Grupo", "PDF", "Nota"),
                filas_c,
                {"Alumno": 160, "Nota": 260},
                min(6, max(3, len(filas_c))),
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

        # ---- Asistencia / inasistencias con porcentajes ----
        pref_grupo = getattr(self, "_pref_reporte_grupo", None)
        self._pref_reporte_grupo = None
        self._construir_ui_reporte_inasistencias(self.contenido, grupo_inicial=pref_grupo)

    def _ir_a_reporte_inasistencias(self, grupo=None):
        """Abre Reportes con el grupo preseleccionado (desde la ficha de cada grupo)."""
        self._pref_reporte_grupo = grupo
        self.mostrar("Reportes Periódicos")

    def _construir_ui_reporte_inasistencias(self, parent, grupo_inicial=None):
        """Panel de consulta/impresión: día, semana, mes o rango · general o por grupo · con %."""
        sec_ina = self.seccion(parent, "Asistencia e inasistencias · con porcentajes")
        sec_ina.pack(fill="both", expand=True, padx=18, pady=6)
        ina = sec_ina.body
        fg_i = texto_legible_sobre(self.WHITE)

        tk.Label(
            ina,
            text="Consulta e imprime asistencia/inasistencias por día, semana, mes o rango. "
                 "General (todos los grupos) o un grupo. Incluye porcentajes.",
            bg=self.BLUE_SOFT,
            fg=texto_legible_sobre(self.BLUE_SOFT),
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=6,
            anchor="w",
            wraplength=max(280, self._ancho_area_contenido() - 80),
            justify="left",
        ).pack(fill="x", pady=(0, 10))

        grupos_opts = ["Todos los grupos"] + list(GRUPOS_OFICIALES)
        for g in self.obtener_grupos():
            nom = normalizar_a_grupo_oficial(g[1]) or g[1]
            if nom and nom not in grupos_opts:
                grupos_opts.append(nom)

        hoy_iso = date.today().isoformat()
        alcance_ini = (
            (normalizar_a_grupo_oficial(grupo_inicial) or grupo_inicial)
            if grupo_inicial
            else "Todos los grupos"
        )
        if alcance_ini not in grupos_opts:
            alcance_ini = "Todos los grupos"
        var_alcance = tk.StringVar(value=alcance_ini)
        var_periodo = tk.StringVar(value="Hoy")
        var_desde = tk.StringVar(value=hoy_iso)
        var_hasta = tk.StringVar(value=hoy_iso)
        var_vista = tk.StringVar(value="Resumen por grupo")

        fila1 = tk.Frame(ina, bg=self.WHITE)
        fila1.pack(fill="x", pady=(0, 6))
        tk.Label(fila1, text="Alcance", bg=self.WHITE, fg=fg_i, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        combo_grupo = ttk.Combobox(fila1, textvariable=var_alcance, values=grupos_opts, state="readonly", width=18)
        combo_grupo.pack(side="left", padx=(0, 14))
        tk.Label(fila1, text="Periodo", bg=self.WHITE, fg=fg_i, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        combo_periodo = ttk.Combobox(
            fila1,
            textvariable=var_periodo,
            values=["Hoy", "Esta semana", "Este mes", "Rango de fechas"],
            state="readonly",
            width=16,
        )
        combo_periodo.pack(side="left", padx=(0, 14))
        tk.Label(fila1, text="Vista", bg=self.WHITE, fg=fg_i, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        combo_vista = ttk.Combobox(
            fila1,
            textvariable=var_vista,
            values=["Resumen por grupo", "Por día y grupo", "Detalle de faltas"],
            state="readonly",
            width=20,
        )
        combo_vista.pack(side="left")

        fila_fechas = tk.Frame(ina, bg=self.WHITE)
        fila_fechas.pack(fill="x", pady=(0, 8))
        tk.Label(fila_fechas, text="Desde", bg=self.WHITE, fg=fg_i, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
        ent_desde = tk.Entry(
            fila_fechas, textvariable=var_desde, font=("Segoe UI", 9), width=12,
            bg=self.WHITE, fg=fg_i, insertbackground=fg_i, relief="flat",
            highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE, bd=0,
        )
        ent_desde.pack(side="left", ipady=4, padx=(0, 12))
        tk.Label(fila_fechas, text="Hasta", bg=self.WHITE, fg=fg_i, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
        ent_hasta = tk.Entry(
            fila_fechas, textvariable=var_hasta, font=("Segoe UI", 9), width=12,
            bg=self.WHITE, fg=fg_i, insertbackground=fg_i, relief="flat",
            highlightthickness=1, highlightbackground=self.BORDER, highlightcolor=self.PURPLE, bd=0,
        )
        ent_hasta.pack(side="left", ipady=4)

        def _sync_periodo(*_a):
            p = var_periodo.get()
            es_rango = p == "Rango de fechas"
            estado = "normal" if es_rango else "disabled"
            ent_desde.configure(state=estado)
            ent_hasta.configure(state=estado)
            if not es_rango:
                f0, f1, _etq = resolver_rango_periodo_reporte(p)
                var_desde.set(f0)
                var_hasta.set(f1)

        combo_periodo.bind("<<ComboboxSelected>>", _sync_periodo)
        _sync_periodo()

        kpi = tk.Frame(ina, bg=self.WHITE)
        kpi.pack(fill="x", pady=(0, 8))
        lbl_kpi = tk.Label(
            kpi,
            text="Pulsa «Consultar» para ver porcentajes y tablas.",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=max(280, self._ancho_area_contenido() - 80),
        )
        lbl_kpi.pack(fill="x")

        holder_tabla = tk.Frame(ina, bg=self.WHITE)
        holder_tabla.pack(fill="both", expand=True, pady=(0, 8))
        estado_ui = {"tabla": None, "payload": None}

        def _params_actuales():
            alcance = var_alcance.get().strip() or "Todos los grupos"
            grupo = None if alcance == "Todos los grupos" else alcance
            f0, f1, etq = resolver_rango_periodo_reporte(
                var_periodo.get(), var_desde.get().strip(), var_hasta.get().strip()
            )
            return grupo, f0, f1, etq, var_vista.get()

        def _validar_fechas(f0, f1):
            try:
                d0 = datetime.strptime(f0, "%Y-%m-%d").date()
                d1 = datetime.strptime(f1, "%Y-%m-%d").date()
            except ValueError:
                messagebox.showwarning("Fecha inválida", "Usa el formato AAAA-MM-DD (ejemplo: 2026-12-10).")
                return None
            if d1 < d0:
                messagebox.showwarning("Rango inválido", "La fecha 'Hasta' no puede ser anterior a 'Desde'.")
                return None
            return f0, f1

        def _limpiar_tabla():
            for w in holder_tabla.winfo_children():
                try:
                    w.destroy()
                except tk.TclError:
                    pass
            estado_ui["tabla"] = None

        def consultar():
            grupo, f0, f1, etq, vista = _params_actuales()
            fechas = _validar_fechas(f0, f1)
            if not fechas:
                return
            payload = self.obtener_reporte_asistencia_periodo(fechas[0], fechas[1], grupo)
            estado_ui["payload"] = payload
            tot = payload["totales"]
            alcance_txt = "todos los grupos" if grupo is None else f"grupo {grupo}"
            lbl_kpi.configure(
                text=(
                    f"{etq} · {alcance_txt} · {tot['dias_habiles']} día(s) hábil(es) · "
                    f"{tot['alumnos']} alumno(s)\n"
                    f"Asistencia {tot['pct_asistencia']}%  ·  Inasistencia {tot['pct_inasistencia']}%  ·  "
                    f"Retardos {tot['pct_retardos']}%  ·  "
                    f"P:{tot['presentes']}  F:{tot['faltas']}  R:{tot['retardos']}  J:{tot['justificantes']}"
                ),
                fg=texto_legible_sobre(self.WHITE),
            )
            _limpiar_tabla()
            if vista == "Detalle de faltas":
                cols = ("Fecha", "Alumno", "Grupo", "Estado", "Tutor/a", "Teléfono")
                filas = payload["detalle_faltas"]
                anchos = {"Alumno": 180, "Tutor/a": 140, "Teléfono": 100}
            elif vista == "Por día y grupo":
                cols = ("Fecha", "Grupo", "Presentes", "Faltas", "Retardos", "Justif.", "Registros", "% Asist.", "% Inasist.")
                filas = payload["por_dia_grupo"]
                anchos = {"Fecha": 100, "Grupo": 70, "% Asist.": 70, "% Inasist.": 70}
            else:
                cols = ("Grupo", "Alumnos", "Presentes", "Faltas", "Retardos", "Justif.", "Registros", "% Asist.", "% Inasist.")
                filas = payload["por_grupo"]
                anchos = {"Grupo": 70, "% Asist.": 70, "% Inasist.": 70}
            if not filas:
                tk.Label(
                    holder_tabla,
                    text="Sin datos para esta vista en el periodo seleccionado.",
                    bg=self.WHITE,
                    fg=self.MUTED,
                    font=("Segoe UI", 9),
                ).pack(anchor="w")
                return
            estado_ui["tabla"] = self.crear_tabla(
                holder_tabla, cols, filas, anchos, min(10, max(4, len(filas)))
            )

        def emitir(formato, forzar_vista=None):
            grupo, f0, f1, etq, vista = _params_actuales()
            fechas = _validar_fechas(f0, f1)
            if not fechas:
                return
            self.exportar_reporte_asistencia(
                formato, fechas[0], fechas[1], grupo,
                vista=forzar_vista or vista,
                etiqueta_periodo=etq,
            )

        barra_ina = tk.Frame(ina, bg=self.WHITE)
        barra_ina.pack(fill="x", pady=(4, 0))
        self.boton(barra_ina, "Consultar", consultar, self.TEAL, "#FFFFFF").pack(side="left", padx=(0, 6))
        self.boton(barra_ina, "📄 PDF resumen", lambda: emitir("pdf", "Resumen por grupo"), self.PURPLE, texto_legible_sobre(self.PURPLE)).pack(side="left", padx=(0, 6))
        self.boton(barra_ina, "📄 PDF vista", lambda: emitir("pdf"), self.LAVENDER, texto_legible_sobre(self.LAVENDER)).pack(side="left", padx=(0, 6))
        self.boton(barra_ina, "🖨 Imprimir", lambda: emitir("imprimir"), self.DARK, self.TEXT_NAV).pack(side="left", padx=(0, 6))
        self.boton(barra_ina, "📊 Excel", lambda: emitir("excel"), self.GOLD, "#FFFFFF").pack(side="left")

        # Consulta inicial
        self.root.after_idle(consultar)

    def consultar_inasistencias(self, fecha_ini, fecha_fin, grupo=None):
        """Devuelve filas (fecha, alumno, grupo, estado, tutor, teléfono) de faltas en el periodo."""
        return self.obtener_reporte_asistencia_periodo(fecha_ini, fecha_fin, grupo).get("detalle_faltas", [])

    def obtener_reporte_asistencia_periodo(self, fecha_ini, fecha_fin, grupo=None):
        """Resumen con porcentajes: por grupo, por día×grupo y detalle de faltas."""
        vacio = {
            "por_grupo": [],
            "por_dia_grupo": [],
            "detalle_faltas": [],
            "totales": {
                "alumnos": 0, "dias_habiles": 0, "presentes": 0, "faltas": 0,
                "retardos": 0, "justificantes": 0, "registros": 0,
                "pct_asistencia": 0.0, "pct_inasistencia": 0.0, "pct_retardos": 0.0,
            },
        }
        dias_habiles = contar_dias_habiles(fecha_ini, fecha_fin)
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()

            if grupo:
                cur.execute("SELECT id, nombre, grupo FROM alumnos WHERE grupo=%s ORDER BY nombre", (grupo,))
            else:
                cur.execute("SELECT id, nombre, grupo FROM alumnos ORDER BY grupo, nombre")
            alumnos = cur.fetchall()
            alumnos_por_grupo = {}
            for _id, _nom, g in alumnos:
                g_norm = normalizar_a_grupo_oficial(g) or g
                alumnos_por_grupo.setdefault(g_norm, 0)
                alumnos_por_grupo[g_norm] += 1

            sql_cnt = """
                SELECT al.grupo, a.estado, COUNT(*)
                FROM asistencias a
                JOIN alumnos al ON al.id = a.alumno_id
                WHERE a.fecha BETWEEN %s AND %s
            """
            params = [fecha_ini, fecha_fin]
            if grupo:
                sql_cnt += " AND al.grupo = %s"
                params.append(grupo)
            sql_cnt += " GROUP BY al.grupo, a.estado"
            cur.execute(sql_cnt, tuple(params))
            contadores = {}
            for g, est, n in cur.fetchall():
                g_norm = normalizar_a_grupo_oficial(g) or g
                bucket = contadores.setdefault(g_norm, {"Presente": 0, "Falta": 0, "Retardo": 0, "Justificante": 0})
                if est in bucket:
                    bucket[est] += int(n or 0)

            sql_dia = """
                SELECT a.fecha, al.grupo, a.estado, COUNT(*)
                FROM asistencias a
                JOIN alumnos al ON al.id = a.alumno_id
                WHERE a.fecha BETWEEN %s AND %s
            """
            params_d = [fecha_ini, fecha_fin]
            if grupo:
                sql_dia += " AND al.grupo = %s"
                params_d.append(grupo)
            sql_dia += " GROUP BY a.fecha, al.grupo, a.estado ORDER BY a.fecha, al.grupo"
            cur.execute(sql_dia, tuple(params_d))
            dia_map = {}
            for f, g, est, n in cur.fetchall():
                g_norm = normalizar_a_grupo_oficial(g) or g
                clave = (str(f)[:10], g_norm)
                bucket = dia_map.setdefault(clave, {"Presente": 0, "Falta": 0, "Retardo": 0, "Justificante": 0})
                if est in bucket:
                    bucket[est] += int(n or 0)

            sql_fal = """
                SELECT a.fecha, al.nombre, al.grupo, a.estado,
                       COALESCE(al.tutor, ''), COALESCE(al.telefono, '')
                FROM asistencias a
                JOIN alumnos al ON al.id = a.alumno_id
                WHERE a.estado = 'Falta' AND a.fecha BETWEEN %s AND %s
            """
            params_f = [fecha_ini, fecha_fin]
            if grupo:
                sql_fal += " AND al.grupo = %s"
                params_f.append(grupo)
            sql_fal += " ORDER BY a.fecha ASC, al.grupo ASC, al.nombre ASC"
            cur.execute(sql_fal, tuple(params_f))
            detalle = [
                (str(f)[:10], n, normalizar_a_grupo_oficial(g) or g, e, t or "—", tel or "—")
                for f, n, g, e, t, tel in cur.fetchall()
            ]
        except MySQLError as e:
            messagebox.showerror("Error MySQL", str(e))
            return vacio
        finally:
            cerrar_conexion(db, cur)

        grupos_orden = list(GRUPOS_OFICIALES) if not grupo else [normalizar_a_grupo_oficial(grupo) or grupo]
        for g in sorted(set(list(alumnos_por_grupo) + list(contadores))):
            if g not in grupos_orden:
                grupos_orden.append(g)

        por_grupo = []
        tot_p = tot_f = tot_r = tot_j = tot_al = 0
        for g in grupos_orden:
            n_al = int(alumnos_por_grupo.get(g, 0) or 0)
            if grupo and g != (normalizar_a_grupo_oficial(grupo) or grupo):
                continue
            if not grupo and n_al == 0 and g not in contadores:
                continue
            b = contadores.get(g) or {"Presente": 0, "Falta": 0, "Retardo": 0, "Justificante": 0}
            p, f, r, j = b["Presente"], b["Falta"], b["Retardo"], b["Justificante"]
            reg = p + f + r + j
            por_grupo.append((
                g, n_al, p, f, r, j, reg,
                f"{_pct(p, reg):.1f}%",
                f"{_pct(f, reg):.1f}%",
            ))
            tot_p += p
            tot_f += f
            tot_r += r
            tot_j += j
            tot_al += n_al

        por_dia = []
        for (fiso, g), b in sorted(dia_map.items()):
            p, f, r, j = b["Presente"], b["Falta"], b["Retardo"], b["Justificante"]
            reg = p + f + r + j
            por_dia.append((
                fiso, g, p, f, r, j, reg,
                f"{_pct(p, reg):.1f}%",
                f"{_pct(f, reg):.1f}%",
            ))

        reg_tot = tot_p + tot_f + tot_r + tot_j
        return {
            "por_grupo": por_grupo,
            "por_dia_grupo": por_dia,
            "detalle_faltas": detalle,
            "totales": {
                "alumnos": tot_al,
                "dias_habiles": dias_habiles,
                "presentes": tot_p,
                "faltas": tot_f,
                "retardos": tot_r,
                "justificantes": tot_j,
                "registros": reg_tot,
                "pct_asistencia": _pct(tot_p, reg_tot),
                "pct_inasistencia": _pct(tot_f, reg_tot),
                "pct_retardos": _pct(tot_r, reg_tot),
            },
        }

    def exportar_reporte_asistencia(self, formato, fecha_ini, fecha_fin, grupo=None, vista="Resumen por grupo", etiqueta_periodo=""):
        """formato: 'pdf' | 'imprimir' | 'excel'. Exporta la vista elegida con % en cabecera."""
        payload = self.obtener_reporte_asistencia_periodo(fecha_ini, fecha_fin, grupo)
        tot = payload["totales"]
        alcance = "Todos los grupos" if not grupo else f"Grupo {grupo}"
        etq = etiqueta_periodo or (fecha_ini if fecha_ini == fecha_fin else f"{fecha_ini} → {fecha_fin}")
        titulo = "Reporte de asistencia e inasistencias"
        nombre_base = f"asistencia_{fecha_ini}" if fecha_ini == fecha_fin else f"asistencia_{fecha_ini}_a_{fecha_fin}"
        if grupo:
            nombre_base += f"_{str(grupo).replace('°', '').replace(' ', '_')}"
        subtitulo = f"{etq} · {alcance} · Asistencia {tot['pct_asistencia']}% · Inasistencia {tot['pct_inasistencia']}%"
        cabecera = [
            ("Emite", "Dirección escolar"),
            ("Alcance", alcance),
            ("Periodo", etq),
            ("Días hábiles", tot["dias_habiles"]),
            ("Alumnos", tot["alumnos"]),
            ("% Asistencia", f"{tot['pct_asistencia']}%"),
            ("% Inasistencia", f"{tot['pct_inasistencia']}%"),
            ("% Retardos", f"{tot['pct_retardos']}%"),
            ("Presentes / Faltas / Retardos / Justif.", f"{tot['presentes']} / {tot['faltas']} / {tot['retardos']} / {tot['justificantes']}"),
        ]
        resumen = [
            ("Asistencia %", f"{tot['pct_asistencia']}%"),
            ("Inasistencia %", f"{tot['pct_inasistencia']}%"),
            ("Faltas", tot["faltas"]),
            ("Presentes", tot["presentes"]),
        ]

        if vista == "Detalle de faltas":
            columnas = ["Fecha", "Alumno", "Grupo", "Estado", "Tutor/a", "Teléfono"]
            filas = payload["detalle_faltas"]
            pesos = [12, 28, 8, 10, 24, 14]
            hoja = "Faltas"
        elif vista == "Por día y grupo":
            columnas = ["Fecha", "Grupo", "Presentes", "Faltas", "Retardos", "Justif.", "Registros", "% Asist.", "% Inasist."]
            filas = payload["por_dia_grupo"]
            pesos = [12, 8, 10, 8, 9, 8, 10, 10, 10]
            hoja = "Por dia"
        else:
            columnas = ["Grupo", "Alumnos", "Presentes", "Faltas", "Retardos", "Justif.", "Registros", "% Asist.", "% Inasist."]
            filas = payload["por_grupo"]
            pesos = [10, 9, 10, 8, 9, 8, 10, 10, 10]
            hoja = "Resumen"

        if not filas:
            if not messagebox.askyesno(
                "Sin datos",
                "No hay registros para la vista y periodo seleccionados.\n\n¿Deseas generar el documento vacío de todas formas?",
            ):
                return

        if formato == "excel":
            exportar_excel(
                self, titulo, columnas, filas, nombre_base,
                subtitulo=subtitulo, cabecera=cabecera, hoja=hoja,
            )
            return

        exportar_o_imprimir_pdf(
            self, "imprimir" if formato == "imprimir" else "exportar",
            "asistencia", titulo, columnas, filas, nombre_base,
            subtitulo=subtitulo, cabecera=cabecera, resumen=resumen,
            pesos=pesos,
        )

    def exportar_inasistencias(self, formato, fecha_ini, fecha_fin, grupo=None):
        """Compatibilidad: exporta detalle de faltas (o resumen si se prefiere desde UI nueva)."""
        self.exportar_reporte_asistencia(
            formato, fecha_ini, fecha_fin, grupo, vista="Detalle de faltas"
        )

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
        ref = nuevos_colores.get("WHITE") or nuevos_colores.get("BG")
        if ref:
            self.modo_oscuro = _color_claro_o_oscuro(ref) == "claro"
        self.actualizar_colores()
        self.configurar_estilos()
        _cubrir_ui(self, self.BG)
        try:
            self.crear_panel("Configuración")
        finally:
            _revelar_ui(self)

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


    def pagina_glosario_bilingue(self):
        montar_pagina_glosario_bilingue(self)

    def pagina_configuracion(self):
        sec_perfil = self.seccion(self.contenido, "Perfil de sesión")
        sec_perfil.pack(fill="x", padx=18, pady=(14, 6))
        box_p = sec_perfil.body
        fg_p = texto_legible_sobre(self.WHITE)
        tk.Label(
            box_p,
            text=getattr(self, "nombre_usuario", DIRECTOR_NOMBRE),
            bg=self.WHITE,
            fg=fg_p,
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        tk.Label(
            box_p,
            text=f"Rol: {getattr(self, 'rol_usuario', DIRECTOR_ROL)}",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))
        tk.Label(
            box_p,
            text=f"Usuario de acceso: {getattr(self, 'usuario_login', DIRECTOR_USUARIO)}",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(2, 0))

        sec_col = self.seccion(self.contenido, "Personalización de colores por usuario (MySQL)")
        sec_col.pack(fill="x", padx=18, pady=6)
        construir_bloque_personalizacion_colores(
            self, sec_col.body, DIRECTOR_USUARIO, self._aplicar_colores_guardados_dir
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
    def __init__(self, root, docente_nombre, modo_oscuro=False, grupo_fijo=None, colores_personalizados=None, usuario_login=None, modo_offline=False):
        self.root = root
        self.docente_nombre = docente_nombre
        self.usuario_login = usuario_login or docente_nombre
        self.grupo_fijo = grupo_fijo
        self.modo_oscuro = modo_oscuro
        self.colores_personalizados = colores_personalizados
        self.modo_offline = bool(modo_offline)
        self.actualizar_colores()

        etiqueta_grupo = f" - Grupo {grupo_fijo}" if grupo_fijo else ""
        self.root.title(f"Primaria Nezahualcóyotl | Panel Docente - {self.usuario_login} ({docente_nombre}){etiqueta_grupo}")
        self.root.minsize(320, 480)
        self.root.configure(bg=self.BG)
        self.pagina = "Inicio"
        try:
            sw0 = int(self.root.winfo_screenwidth() or 1280)
        except tk.TclError:
            sw0 = 1280
        self._modo_layout_act = PanelDireccion._clasificar_ancho(sw0)
        self.compacto = self._modo_layout_act in ("xs", "sm")
        self._resize_job = None
        self._suspender_resize = False
        inicializar_bd_local()
        if not self.modo_offline:
            try:
                if hay_conexion_mysql(timeout=2, forzar=True):
                    inicializar_base_datos_principal()
                else:
                    self.modo_offline = True
            except Exception:
                self.modo_offline = True
                marcar_mysql_estado(False)
        self.obtener_grupos_docente()
        self._auto_asist_fecha = None
        if not self.modo_offline:
            try:
                self._autoregistrar_asistencia_hoy()
            except Exception:
                self.modo_offline = True
                marcar_mysql_estado(False)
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
        _aplicar_cambio_tema_reconstruyendo(self)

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
        """Misma implementación responsiva (scroll + pie fijo) que Dirección."""
        return PanelDireccion.formulario_modal(self, titulo, campos, permitir_vacios=permitir_vacios)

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
        _mostrar_shell_seguro(self, shell)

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
        menu = 72 if self.compacto else 240
        return max(160, rw - menu - 36)

    def _columnas_para(self, min_celda=240, max_cols=3):
        ancho = self._ancho_area_contenido()
        return max(1, min(max_cols, ancho // max(min_celda, 1)))

    def detectar_tamano(self, event):
        if getattr(self, "_suspender_resize", False):
            return
        if event.widget is not self.root:
            return
        modo = PanelDireccion._clasificar_ancho(event.width)
        compacto = modo in ("xs", "sm")
        prev_compacto = bool(self.compacto)
        self._modo_layout_act = modo
        # Solo reconstruir al cruzar compacto ↔ normal (evita parpadeo md↔lg)
        if compacto != prev_compacto:
            self.compacto = compacto
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
            self._resize_job = self.root.after(350, self.reconstruir_panel)
        else:
            self.compacto = compacto

    def reconstruir_panel(self):
        if getattr(self, "_suspender_resize", False):
            return
        if not hasattr(self, "contenido") or not self.contenido.winfo_exists():
            return
        pagina = self.pagina
        _cubrir_ui(self, self.BG)
        try:
            self.crear_panel(pagina)
        finally:
            _revelar_ui(self)

    def cerrar_sesion(self):
        if not self._confirmar_salida_asistencia(destino="__cerrar_sesion__", forzar_chequeo=True):
            return
        if messagebox.askyesno("Cerrar sesión", "¿Deseas salir al inicio de sesión?"):
            self._asist_dirty = False
            _cancelar_reloj_barra(self)
            self.limpiar_raiz()
            # Login siempre en modo claro; no heredar oscuro de la sesión docente
            PanelDireccion(self.root, False)

    def _alumnos_sin_asistencia(self):
        """Cuántos alumnos del pase actual aún no tienen marca."""
        ui = getattr(self, "_asist_ui", None) or {}
        total = int(ui.get("total") or 0)
        estados = ui.get("estados") or {}
        if total <= 0:
            return 0
        return max(0, total - len(estados))

    def _marcar_asistencia_dirty(self):
        """El docente modificó el pase: debe confirmar con GUARDAR antes de salir."""
        self._asist_dirty = True

    def _asistencia_confirmada_ok(self):
        self._asist_dirty = False

    def _confirmar_salida_asistencia(self, destino=None, forzar_chequeo=False):
        """Evita cambiar de pestaña si el pase no se ha confirmado con GUARDAR ASISTENCIA."""
        paginas_pase = {"Inicio", "Asistencia"}
        actual = getattr(self, "pagina", None)
        # Justificantes forma parte del flujo (botón J); no bloquear
        if destino == "Justificantes":
            return True
        # Moverse entre pantallas del pase no pide confirmación
        if destino in paginas_pase and not forzar_chequeo:
            return True
        dirty = bool(getattr(self, "_asist_dirty", False))
        pendientes = self._alumnos_sin_asistencia() if (actual in paginas_pase or forzar_chequeo) else 0
        if not dirty and pendientes <= 0:
            return True
        if pendientes > 0:
            msg = (
                f"Aún hay {pendientes} alumno(s) sin registrar en el pase de lista.\n\n"
                "Usa «GUARDAR ASISTENCIA» para confirmar el pase completo.\n\n"
                "¿Salir de todos modos sin confirmar?"
            )
        else:
            msg = (
                "Hay cambios en el pase de lista que aún no confirmaste con «GUARDAR ASISTENCIA».\n"
                "(Cada marca A/F/R ya se guarda en la base, pero conviene confirmar el pase completo.)\n\n"
                "¿Salir de todos modos?"
            )
        if messagebox.askyesno("Pase de lista sin confirmar", msg, parent=self.root):
            self._asist_dirty = False
            return True
        return False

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

        _montar_pie_cerrar_sesion(self, self.menu, self.cerrar_sesion)
        denso = _menu_lateral_denso(self)
        pad_brand = 10 if denso else 16

        if self.compacto:
            tk.Label(
                self.menu,
                text="PN",
                bg=self.PURPLE,
                fg=texto_legible_sobre(self.PURPLE),
                font=("Segoe UI", 12, "bold"),
                pady=8 if denso else 10,
            ).pack(side="top", fill="x", padx=8, pady=10 if denso else 14)
        else:
            brand = tk.Frame(self.menu, bg=self.NAVY, padx=pad_brand, pady=pad_brand)
            brand.pack(side="top", fill="x")
            tk.Label(brand, text="PRIMARIA", bg=self.NAVY, fg=azul_claro_menu(self.NAVY, "acento"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
            tk.Label(brand, text="Nezahualcóyotl", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 13 if denso else 14, "bold")).pack(anchor="w")
            tk.Label(
                brand,
                text=f"{self.usuario_login} · {self.docente_nombre} ({grupo_actual})",
                bg=self.NAVY,
                fg=azul_claro_menu(self.NAVY, "suave"),
                font=("Segoe UI", 8 if denso else 9),
                wraplength=200,
                justify="left",
            ).pack(anchor="w", pady=(4, 0))

        tk.Frame(self.menu, bg=self.DARK, height=1).pack(side="top", fill="x", padx=14, pady=(0, 6 if denso else 10))

        # Sin "Asistencia": el pase de lista diario vive en Inicio (J abre Justificantes).
        nav_host, nav_wrap = _contenedor_nav_scrolleable(self.menu, self.NAVY)
        nav = [
            ("⌂", "Inicio"),
            ("♙", "Mis Alumnos"),
            ("▤", "Justificantes"),
            ("🕘", "Historial de Asistencia"),
            ("▦", "Calendario de Actividades"),
            ("!", "Reportar Incidencia"),
            ("✉", "Comunicados Oficiales"),
            ("💬", "Mensajes a Dirección"),
            ("📖", "Glosario Bilingüe"),
            ("⚙", "Configuración"),
        ]

        self._items_menu = {}
        conteos_nav = self._conteos_insignias()
        nav_pady = 6 if denso else 9
        for icon, label in nav:
            activa = self.pagina == label
            fila_nav = tk.Frame(nav_host, bg=self.DARK if activa else self.NAVY)
            fila_nav.pack(fill="x", padx=10, pady=1 if denso else 2)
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
                font=("Segoe UI", 9 if denso else 10, "bold" if activa else "normal"),
                bd=0,
                padx=12,
                pady=nav_pady,
                anchor="w" if not self.compacto else "center",
                cursor="hand2",
                relief="flat",
            )
            btn_nav.pack(side="left", fill="both", expand=True)
            self._items_menu[label] = (fila_nav, marca, btn_nav, icon)

        try:
            nav_wrap._bind_rueda_nav()
        except Exception:
            pass

        main_col = tk.Frame(shell, bg=self.BG)
        main_col.pack(side="left", fill="both", expand=True)

        pad_x = 10 if self.compacto else 18
        top = tk.Frame(main_col, bg=self.WHITE, padx=pad_x, pady=10 if self.compacto else 12, highlightbackground=self.BORDER, highlightthickness=1)
        top.pack(fill="x")

        btn_tema_txt = "Tema" if self.compacto else ("Modo Oscuro" if not self.modo_oscuro else "Modo Claro")
        self._btn_tema = self.boton(top, btn_tema_txt, self.cambiar_tema, self.BG, texto_legible_sobre(self.BG), True)
        self._btn_tema.pack(side="right", padx=(8, 0))
        crear_barra_campanas_semaforo(self, top, grupos_filtro=self.grupos).pack(side="right", padx=(0, 8), pady=2)
        crear_reloj_barra_superior(self, top).pack(side="right", padx=(0, 10))

        self.lbl_top_seccion = tk.Label(
            top,
            text=pagina,
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 12 if self.compacto else 14, "bold"),
            wraplength=max(140, self._ancho_area_contenido() - (120 if self.compacto else 220)),
            justify="left",
        )
        self.lbl_top_seccion.pack(anchor="w")
        self.lbl_top_sub = tk.Label(
            top,
            text=f"{self.usuario_login} · {self.docente_nombre} · {grupo_actual}",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8),
            wraplength=max(140, self._ancho_area_contenido() - 40),
            justify="left",
        )
        self.lbl_top_sub.pack(anchor="w")

        crear_banner_estado_red(self, main_col)
        self._actualizar_banner_red = lambda: actualizar_banner_estado_red(self)

        quick_bar = tk.Frame(main_col, bg=self.WHITE, padx=pad_x, pady=6, highlightbackground=self.BORDER, highlightthickness=1)
        quick_bar.pack(fill="x")
        self._quick_bar_ref = quick_bar
        actualizar_banner_estado_red(self)
        asegurar_monitor_red(self)
        if not self.compacto:
            tk.Label(quick_bar, text="Rápido:", bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
        self._botones_rapidos = {}
        for q_txt, q_dest in [
            ("Inicio", "Inicio"),
            ("Alumnos" if self.compacto else "Mis Alumnos", "Mis Alumnos"),
            ("Historial", "Historial de Asistencia"),
            ("Config" if self.compacto else "Configuración", "Configuración"),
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
        if pagina != getattr(self, "pagina", None):
            if not self._confirmar_salida_asistencia(destino=pagina):
                return
        self.pagina = pagina
        self._asist_ui = None
        # Autoregistro solo al abrir sesión / cambiar de día (no en cada clic de menú)
        if pagina == "Inicio":
            self._autoregistrar_asistencia_hoy()
        _cancelar_anim_contenido(self)
        _ocultar_contenido_canvas(self)
        _limpiar_contenido_pagina(self)
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        subtitulos = {
            "Inicio": f"Pase de lista del día · {self.docente_nombre} · Grupo {grupo_actual}",
            "Mis Alumnos": f"Alumnos inscritos en el grupo {grupo_actual}",
            "Asistencia": f"Pase de lista (PDF / carga masiva) · Grupo {grupo_actual}",
            "Historial de Asistencia": f"Consulta y corrección de asistencia por fecha · Grupo {grupo_actual}",
            "Justificantes": f"Justificantes y evidencias · Grupo {grupo_actual}",
            "Calendario de Actividades": "Juntas, suspensiones y eventos de la escuela",
            "Reportar Incidencia": f"Incidencias de conducta · Grupo {grupo_actual}",
            "Comunicados Oficiales": "Avisos y comunicados emitidos por la Dirección",
            "Mensajes a Dirección": f"Mensajes de {self.docente_nombre} a Dirección",
            "Glosario Bilingüe": "Glosario SAT en español e inglés · visor interno",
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
            "Glosario Bilingüe": self.pagina_glosario_bilingue,
            "Configuración": self.pagina_resumen_grupo,
        }
        try:
            rutas.get(pagina, self.pagina_inicio_docente)()
        finally:
            self._refrescar_barra_rapida()
            item = (getattr(self, "_items_menu", None) or {}).get(pagina)
            if item:
                _animar_marca_menu(self, item[1])
            _mostrar_contenido_canvas(self)
            _programar_soporte_tactil(self)

    def obtener_alumnos_docente(self):
        if not self.grupos:
            return []
        clave_cache = "alumnos:" + ",".join(self.grupos)
        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            placeholders = ",".join(["%s"] * len(self.grupos))
            cur.execute(
                f"SELECT id, nombre, grupo, retardos, faltas FROM alumnos WHERE grupo IN ({placeholders}) ORDER BY grupo, nombre",
                tuple(self.grupos),
            )
            filas = ordenar_alumnos_por_apellido(cur.fetchall())
            try:
                cache_local_set(clave_cache, [list(r) for r in filas])
            except Exception:
                pass
            marcar_mysql_estado(True)
            self.modo_offline = False
            return filas
        except MySQLError:
            marcar_mysql_estado(False)
            self.modo_offline = True
            cached = cache_local_get(clave_cache, [])
            return ordenar_alumnos_por_apellido([tuple(r) for r in cached]) if cached else []
        finally:
            cerrar_conexion(db, cur)

    def _cambiar_fecha_asistencia_inicio(self, nueva_fecha):
        """Cambia el día del pase de lista en Inicio (no permite fechas futuras)."""
        if isinstance(nueva_fecha, str):
            try:
                nueva_fecha = date.fromisoformat(nueva_fecha)
            except ValueError:
                return
        if nueva_fecha > date.today():
            messagebox.showwarning("Fecha futura", "No se puede consultar asistencia en una fecha futura.")
            return
        try:
            actual = date.fromisoformat(getattr(self, "asist_fecha", date.today().isoformat()))
        except ValueError:
            actual = date.today()
        if nueva_fecha != actual:
            if not self._confirmar_salida_asistencia(destino="__cambio_fecha__", forzar_chequeo=True):
                return
        self.asist_fecha = nueva_fecha.isoformat()
        self.asist_cal_anio = nueva_fecha.year
        self.asist_cal_mes = nueva_fecha.month
        self.mostrar("Inicio")

    def pagina_inicio_docente(self):
        """Inicio práctico: KPI + pase de lista (A/F/R/J) + calendario para justificar otros días."""
        grupo_actual = self.grupos[0] if self.grupos else "Sin grupo"
        hoy_dt = date.today()
        try:
            fecha_dt = date.fromisoformat(getattr(self, "asist_fecha", hoy_dt.isoformat()))
        except ValueError:
            fecha_dt = hoy_dt
        if fecha_dt > hoy_dt:
            fecha_dt = hoy_dt
        fecha = fecha_dt.isoformat()
        self.asist_fecha = fecha
        es_hoy = fecha_dt == hoy_dt
        fecha_fmt = fecha_dt.strftime("%d/%m/%Y")
        etiqueta_dia = "hoy" if es_hoy else fecha_fmt

        if not hasattr(self, "asist_cal_anio") or not getattr(self, "asist_cal_mes", None):
            self.asist_cal_anio = fecha_dt.year
            self.asist_cal_mes = fecha_dt.month
        cal_anio = int(self.asist_cal_anio)
        cal_mes = int(self.asist_cal_mes)

        alumnos = self.obtener_alumnos_docente()
        total_al = len(alumnos)

        estados_dia = {}
        faltas_mes = {}
        presentes_n = retardos_n = faltas_n = registradas_n = 0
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
                    (fecha, *ids),
                )
                estados_dia = {int(al_id): est for al_id, est in cur.fetchall()}
                for est in estados_dia.values():
                    registradas_n += 1
                    if est == "Presente":
                        presentes_n += 1
                    elif est == "Retardo":
                        retardos_n += 1
                    elif est == "Falta":
                        faltas_n += 1
                f_ini = f"{cal_anio:04d}-{cal_mes:02d}-01"
                f_fin = f"{cal_anio:04d}-{cal_mes:02d}-{calendar.monthrange(cal_anio, cal_mes)[1]:02d}"
                cur.execute(
                    f"""
                    SELECT a.fecha, COUNT(*)
                    FROM asistencias a
                    WHERE a.fecha BETWEEN %s AND %s
                      AND a.estado = 'Falta'
                      AND a.alumno_id IN ({ph})
                    GROUP BY a.fecha
                    """,
                    (f_ini, f_fin, *ids),
                )
                faltas_mes = {str(f): int(n) for f, n in cur.fetchall()}
        except MySQLError:
            pass
        finally:
            cerrar_conexion(db, cur)

        alertas_al = [a for a in alumnos if int(a[4]) >= UMBRAL_FALTAS or int(a[3]) >= UMBRAL_FALTAS]
        pendientes = total_al - registradas_n

        # --- KPI (2×2 en pantalla estrecha) ---
        pad_ui = 10 if self.compacto else 18
        kpi_row = tk.Frame(self.contenido, bg=self.BG)
        kpi_row.pack(fill="x", padx=pad_ui, pady=(12, 8))
        kpi_defs = [
            ("registradas", str(registradas_n), f"Registradas {etiqueta_dia}", self.PURPLE),
            ("faltas", str(faltas_n), f"Faltas {etiqueta_dia}", self.RED),
            ("retardos", str(retardos_n), f"Retardos {etiqueta_dia}", "#EAB308"),
            ("pendientes", str(max(0, pendientes)), "Sin registrar", self.TEAL),
        ]
        kpi_labels = {}
        cols_kpi = 2 if self.compacto or self._columnas_para(min_celda=160, max_cols=4) < 4 else 4
        for idx, (clave, val, lbl, col) in enumerate(kpi_defs):
            c = tk.Frame(
                kpi_row,
                bg=self.WHITE,
                highlightbackground=col,
                highlightthickness=2,
                padx=10 if self.compacto else 14,
                pady=8 if self.compacto else 10,
            )
            if cols_kpi < 4:
                r, col_i = divmod(idx, 2)
                c.grid(row=r, column=col_i, sticky="nsew", padx=(0 if col_i == 0 else 6, 0), pady=(0 if r == 0 else 6, 0))
                kpi_row.grid_columnconfigure(col_i, weight=1)
            else:
                c.pack(side="left", fill="both", expand=True, padx=(0 if idx == 0 else 6, 0))
            lbl_val = tk.Label(
                c,
                text=val,
                bg=self.WHITE,
                fg=texto_legible_sobre(self.WHITE),
                font=("Segoe UI", 16 if self.compacto else 18, "bold"),
                anchor="w",
            )
            lbl_val.pack(anchor="w")
            tk.Label(c, text=lbl, bg=self.WHITE, fg=self.MUTED, font=("Segoe UI", 8, "bold"), anchor="w").pack(anchor="w")
            kpi_labels[clave] = lbl_val

        if alertas_al:
            aviso = tk.Frame(self.contenido, bg=self.RED_SOFT, padx=14, pady=8)
            aviso.pack(fill="x", padx=pad_ui, pady=(0, 8))
            tk.Label(
                aviso,
                text=f"⚠ {len(alertas_al)} alumno(s) con alertas de faltas/retardos acumulados",
                bg=self.RED_SOFT,
                fg=texto_legible_sobre(self.RED_SOFT),
                font=("Segoe UI", 8, "bold"),
                anchor="w",
                wraplength=max(180, self._ancho_area_contenido() - 120),
            ).pack(side="left", fill="x", expand=True)
            self.boton(aviso, "Ver alumnos", lambda: self.mostrar("Mis Alumnos"), self.NAVY, self.TEXT_NAV, True).pack(side="right")

        # --- Contenedor: lista + calendario (apilado en compacto) ---
        wrap = tk.Frame(self.contenido, bg=self.BG)
        wrap.pack(fill="both", expand=True, padx=pad_ui, pady=(0, 14))
        apilar_inicio = self.compacto or self._columnas_para(min_celda=520, max_cols=2) < 2

        sec_lista = self.seccion(
            wrap,
            f"Pase de lista · Grupo {grupo_actual} · {fecha_fmt}" + ("" if es_hoy else " (consulta / justificar)"),
        )
        if apilar_inicio:
            sec_lista.pack(fill="both", expand=True, pady=(0, 10))
        else:
            sec_lista.pack(side="left", fill="both", expand=True, padx=(0, 10))
        box = sec_lista.body

        # Mini calendario (cambiar día para justificar faltas)
        sec_cal = self.seccion(wrap, "Calendario · elige el día")
        if apilar_inicio:
            sec_cal.pack(fill="x")
        else:
            sec_cal.pack(side="right", fill="y")
        cal_box = sec_cal.body
        if not apilar_inicio:
            cal_box.configure(width=250)
        nav_cal = tk.Frame(cal_box, bg=self.WHITE)
        nav_cal.pack(fill="x", pady=(0, 6))

        def mes_anterior():
            m, y = cal_mes - 1, cal_anio
            if m < 1:
                m, y = 12, y - 1
            self.asist_cal_mes, self.asist_cal_anio = m, y
            self.mostrar("Inicio")

        def mes_siguiente():
            m, y = cal_mes + 1, cal_anio
            if m > 12:
                m, y = 1, y + 1
            if date(y, m, 1) > hoy_dt.replace(day=1):
                return
            self.asist_cal_mes, self.asist_cal_anio = m, y
            self.mostrar("Inicio")

        self.boton(nav_cal, "◀", mes_anterior, self.DARK, self.TEXT_NAV, True).pack(side="left")
        self.boton(nav_cal, "▶", mes_siguiente, self.DARK, self.TEXT_NAV, True).pack(side="right")
        tk.Label(
            nav_cal,
            text=f"{MESES_ES[cal_mes]} {cal_anio}",
            bg=self.WHITE,
            fg=texto_legible_sobre(self.WHITE),
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", expand=True)
        self.boton(cal_box, "Hoy", lambda: self._cambiar_fecha_asistencia_inicio(hoy_dt), self.GOLD, "#FFFFFF", True).pack(
            fill="x", pady=(0, 6)
        )

        grid = tk.Frame(cal_box, bg=self.WHITE)
        grid.pack(fill="x")
        for i, dn in enumerate(("Lu", "Ma", "Mi", "Ju", "Vi", "Sa", "Do")):
            grid.grid_columnconfigure(i, weight=1, uniform="asist_cal")
            tk.Label(grid, text=dn, bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 7, "bold"), pady=3).grid(
                row=0, column=i, sticky="nsew", padx=1, pady=1
            )
        for r_idx, semana in enumerate(calendar.Calendar(firstweekday=0).monthdayscalendar(cal_anio, cal_mes), start=1):
            for c_idx, dia_n in enumerate(semana):
                if dia_n == 0:
                    tk.Frame(grid, bg=self.BG, height=28).grid(row=r_idx, column=c_idx, sticky="nsew", padx=1, pady=1)
                    continue
                f_iso = f"{cal_anio:04d}-{cal_mes:02d}-{dia_n:02d}"
                f_dt = date(cal_anio, cal_mes, dia_n)
                es_sel = f_iso == fecha
                es_hoy_cel = f_dt == hoy_dt
                tiene_falta = faltas_mes.get(f_iso, 0) > 0
                futuro = f_dt > hoy_dt
                if futuro:
                    bg_c = self.BG
                    fg_c = self.MUTED
                elif es_sel:
                    bg_c = self.PURPLE
                    fg_c = texto_legible_sobre(self.PURPLE)
                elif tiene_falta:
                    bg_c = self.RED_SOFT
                    fg_c = texto_legible_sobre(self.RED_SOFT)
                elif es_hoy_cel:
                    bg_c = self.BLUE_SOFT
                    fg_c = texto_legible_sobre(self.BLUE_SOFT)
                else:
                    bg_c = self.WHITE
                    fg_c = texto_legible_sobre(self.WHITE)
                cel = tk.Label(
                    grid,
                    text=str(dia_n),
                    bg=bg_c,
                    fg=fg_c,
                    font=("Segoe UI", 8, "bold"),
                    pady=5,
                    cursor="arrow" if futuro else "hand2",
                )
                cel.grid(row=r_idx, column=c_idx, sticky="nsew", padx=1, pady=1)
                if not futuro:
                    cel.bind("<Button-1>", lambda e, d=f_dt: self._cambiar_fecha_asistencia_inicio(d))
        tk.Label(
            cal_box,
            text="Rojo = día con faltas · clic para abrir lista y justificar con J",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 7),
            wraplength=230,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        if not alumnos:
            self._asist_ui = None
            tk.Label(box, text="No hay alumnos en este grupo.", bg=self.WHITE, fg=self.MUTED).pack(anchor="w")
            return

        barra = tk.Frame(box, bg=self.WHITE)
        barra.pack(fill="x", pady=(0, 8))
        tk.Label(
            barra,
            text="A = Asistencia   ·   F = Falta   ·   R = Retardo   ·   J = Justificante",
            bg=self.BLUE_SOFT,
            fg=texto_legible_sobre(self.BLUE_SOFT),
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left")
        lbl_cont = tk.Label(
            barra,
            text=f"{registradas_n}/{total_al} registrados",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8, "bold"),
        )
        lbl_cont.pack(side="left", padx=(10, 0))

        botones_def = [
            ("A", "Presente", "#16A34A", "#FFFFFF"),
            ("F", "Falta", "#DC2626", "#FFFFFF"),
            ("R", "Retardo", "#EAB308", "#0F172A"),
            ("J", "Justificante", "#2563EB", "#FFFFFF"),
        ]
        pad_btns_der = 52

        def marcar_todos_presentes():
            faltan = [a for a in alumnos if int(a[0]) not in estados_dia]
            if not faltan:
                messagebox.showinfo("Lista completa", f"Todos los alumnos ya tienen registro el {fecha_fmt}.")
                return
            if not messagebox.askyesno(
                "Marcar asistencia",
                f"¿Marcar con A (Asistencia) a los {len(faltan)} alumno(s) pendientes del {fecha_fmt}?",
            ):
                return
            db_t = None
            cur_t = None
            try:
                db_t = self.conectar(incluir_bd=True)
                cur_t = db_t.cursor()
                for al_id, _, _, _, _ in faltan:
                    cur_t.execute(
                        "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, 'Presente')",
                        (al_id, fecha),
                    )
                    estados_dia[int(al_id)] = "Presente"
                db_t.commit()
                self._marcar_asistencia_dirty()
                self._refrescar_ui_asistencia_local()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_t, cur_t)

        def guardar_asistencia_dia():
            """Confirma el pase completo del día (habilita salir a otras pestañas)."""
            pend = max(0, total_al - len(estados_dia))
            detalle_pend = (
                f"Pendientes ({pend}) se marcarán como Asistencia (A).\n\n"
                if pend
                else "Todos ya tienen marca; solo se confirmará el pase.\n\n"
            )
            if not messagebox.askyesno(
                "Guardar asistencia",
                f"¿Confirmar y guardar la asistencia del {fecha_fmt}?\n\n"
                f"Registrados: {len(estados_dia)}/{total_al}\n"
                f"{detalle_pend}"
                "Después podrás cambiar de sección con normalidad.",
            ):
                return
            db_g = None
            cur_g = None
            try:
                db_g = self.conectar(incluir_bd=True)
                cur_g = db_g.cursor()
                for al_id, _, _, _, _ in alumnos:
                    aid = int(al_id)
                    if aid in estados_dia:
                        continue
                    cur_g.execute(
                        "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, 'Presente')",
                        (aid, fecha),
                    )
                    estados_dia[aid] = "Presente"
                db_g.commit()
                self._asistencia_confirmada_ok()
                self._refrescar_ui_asistencia_local()
                messagebox.showinfo(
                    "Asistencia guardada",
                    f"Asistencia del {fecha_fmt} confirmada correctamente.\n"
                    f"{len(estados_dia)}/{total_al} alumnos registrados.\n\n"
                    "Ya puedes cambiar de pestaña con seguridad.",
                )
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_g, cur_g)

        def pdf_lista_dia(accion):
            filas_pdf = [
                (
                    i,
                    a[1],
                    "Asistencia" if estados_dia.get(int(a[0])) == "Presente" else estados_dia.get(int(a[0]), "Sin registro"),
                )
                for i, a in enumerate(alumnos, start=1)
            ]
            resumen = [
                (e, sum(1 for f in filas_pdf if f[2] == e))
                for e in ("Asistencia", "Falta", "Retardo", "Justificante", "Sin registro")
            ]
            exportar_o_imprimir_pdf(
                self,
                accion,
                "asistencia",
                f"Lista de asistencia · {fecha_fmt}",
                ["N°", "Alumno", "Estado"],
                filas_pdf,
                f"lista_asistencia_{fecha}",
                subtitulo=self._sub_docente(f"Pase de lista del {fecha_fmt}"),
                cabecera=self._cab_docente(),
                resumen=resumen,
                pesos=[6, 60, 20],
            )

        self.boton(barra, "✓ Todos A", marcar_todos_presentes, self.GOLD, "#FFFFFF").pack(side="right")
        self.boton(barra, "📄 PDF", lambda: pdf_lista_dia("exportar"), self.LAVENDER, texto_legible_sobre(self.LAVENDER)).pack(
            side="right", padx=(0, 6)
        )
        self.boton(barra, "🖨", lambda: pdf_lista_dia("imprimir"), self.DARK, self.TEXT_NAV).pack(side="right", padx=(0, 6))
        self.boton(
            barra,
            "GUARDAR ASISTENCIA",
            guardar_asistencia_dia,
            self.PURPLE,
            texto_legible_sobre(self.PURPLE),
        ).pack(side="right", padx=(0, 6))

        head = tk.Frame(box, bg=self.NAVY, padx=12, pady=7)
        head.pack(fill="x", pady=(0, 4))
        tk.Label(head, text="ALUMNO", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(
            head,
            text="MARCAR" if es_hoy else f"MARCAR · {fecha_fmt}",
            bg=self.NAVY,
            fg=self.TEXT_NAV,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="right", padx=(0, pad_btns_der))

        btns_por_alumno = {}
        fila_bg_por_alumno = {}
        for idx, (al_id, nom_al, gpo_al, _ret, _fal) in enumerate(alumnos, start=1):
            aid = int(al_id)
            est_actual = estados_dia.get(aid)
            fila_bg = self.BG if idx % 2 == 1 else self.WHITE
            fila_bg_por_alumno[aid] = fila_bg
            fila = tk.Frame(
                box,
                bg=fila_bg,
                padx=10,
                pady=6,
                highlightbackground=self.BORDER,
                highlightthickness=1,
            )
            fila.pack(fill="x", pady=(0, 3))

            izq = tk.Frame(fila, bg=fila_bg)
            izq.pack(side="left", fill="x", expand=True)
            tk.Label(
                izq,
                text=f"{idx}. {nom_al}",
                bg=fila_bg,
                fg=texto_legible_sobre(fila_bg),
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(side="left")

            panel_btns = tk.Frame(fila, bg=fila_bg)
            panel_btns.pack(side="right", padx=(0, pad_btns_der))
            mapa_btns = {}
            for letra, nombre_est, color_activo, fg_activo in botones_def:
                seleccionado = est_actual == nombre_est
                bg_btn = color_activo if seleccionado else (
                    self.DARK if _color_claro_o_oscuro(fila_bg) == "claro" else "#E2E8F0"
                )
                fg_btn = fg_activo if seleccionado else (
                    self.TEXT_NAV if _color_claro_o_oscuro(bg_btn) == "claro" else "#0F172A"
                )
                btn = tk.Button(
                    panel_btns,
                    text=letra,
                    command=lambda a=aid, nom=nom_al, gpo=gpo_al, cod=letra: self._marcar_asistencia_rapida(
                        a, nom, gpo, cod
                    ),
                    bg=bg_btn,
                    fg=fg_btn,
                    activebackground=color_activo,
                    activeforeground=fg_activo,
                    font=("Segoe UI", 9, "bold"),
                    width=3,
                    pady=3,
                    bd=0,
                    cursor="hand2",
                    relief="flat",
                    highlightthickness=2 if seleccionado else 0,
                    highlightbackground="#FFFFFF" if seleccionado else bg_btn,
                )
                btn.pack(side="left", padx=2)
                mapa_btns[letra] = btn
            btns_por_alumno[aid] = mapa_btns

        self._asist_ui = {
            "fecha": fecha,
            "estados": estados_dia,
            "total": total_al,
            "btns": btns_por_alumno,
            "fila_bg": fila_bg_por_alumno,
            "botones_def": botones_def,
            "kpi": kpi_labels,
            "lbl_cont": lbl_cont,
        }
        # Si faltan marcas, exigir GUARDAR antes de salir a otra sección
        if pendientes > 0:
            self._marcar_asistencia_dirty()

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

    def _refrescar_ui_asistencia_local(self, alumno_id=None):
        """Actualiza botones/KPI sin destruir la pantalla (evita pestañeo)."""
        ui = getattr(self, "_asist_ui", None)
        if not ui:
            return
        estados = ui.get("estados") or {}
        botones_def = ui.get("botones_def") or []
        fila_bgs = ui.get("fila_bg") or {}
        btns_map = ui.get("btns") or {}

        ids = [int(alumno_id)] if alumno_id is not None else list(btns_map.keys())
        for aid in ids:
            est = estados.get(int(aid))
            mapa = btns_map.get(int(aid)) or {}
            fila_bg = fila_bgs.get(int(aid), self.WHITE)
            for letra, nombre_est, color_activo, fg_activo in botones_def:
                btn = mapa.get(letra)
                if btn is None:
                    continue
                try:
                    if not btn.winfo_exists():
                        continue
                except tk.TclError:
                    continue
                seleccionado = est == nombre_est
                bg_btn = color_activo if seleccionado else (
                    self.DARK if _color_claro_o_oscuro(fila_bg) == "claro" else "#E2E8F0"
                )
                fg_btn = fg_activo if seleccionado else (
                    self.TEXT_NAV if _color_claro_o_oscuro(bg_btn) == "claro" else "#0F172A"
                )
                btn.configure(
                    bg=bg_btn,
                    fg=fg_btn,
                    highlightthickness=2 if seleccionado else 0,
                    highlightbackground="#FFFFFF" if seleccionado else bg_btn,
                )

        total = int(ui.get("total") or 0)
        registradas = len(estados)
        faltas = sum(1 for e in estados.values() if e == "Falta")
        retardos = sum(1 for e in estados.values() if e == "Retardo")
        pendientes = max(0, total - registradas)
        kpi = ui.get("kpi") or {}
        for clave, valor in (
            ("registradas", registradas),
            ("faltas", faltas),
            ("retardos", retardos),
            ("pendientes", pendientes),
        ):
            lbl = kpi.get(clave)
            if lbl is None:
                continue
            try:
                if lbl.winfo_exists():
                    lbl.configure(text=str(valor))
            except tk.TclError:
                pass
        lbl_cont = ui.get("lbl_cont")
        if lbl_cont is not None:
            try:
                if lbl_cont.winfo_exists():
                    lbl_cont.configure(text=f"{registradas}/{total} registrados")
            except tk.TclError:
                pass

    def _marcar_asistencia_rapida(self, alumno_id, nombre_alumno, grupo_alumno, codigo_boton):
        """Registra o actualiza con un clic: A=Presente, F=Falta, R=Retardo, J=Justificante."""
        mapa_estados = {
            "A": "Presente",
            "F": "Falta",
            "R": "Retardo",
            "J": "Justificante",
        }
        nuevo_estado = mapa_estados[codigo_boton]
        ui = getattr(self, "_asist_ui", None) or {}
        fecha = ui.get("fecha") or getattr(self, "asist_fecha", None) or date.today().isoformat()
        try:
            if date.fromisoformat(fecha) > date.today():
                messagebox.showwarning("Fecha futura", "No se puede registrar asistencia en una fecha futura.")
                return
        except ValueError:
            fecha = date.today().isoformat()
        ir_a_justificantes = codigo_boton == "J"

        def _aplicar_ui_local():
            self._marcar_asistencia_dirty()
            if ir_a_justificantes:
                self._justificante_preselect = nombre_alumno
                self._justificante_fecha = fecha
                self.mostrar("Justificantes")
                return
            if ui and isinstance(ui.get("estados"), dict):
                ui["estados"][int(alumno_id)] = nuevo_estado
                self._refrescar_ui_asistencia_local(alumno_id)
            else:
                self.mostrar(getattr(self, "pagina", "Inicio") or "Inicio")

        def _guardar_offline():
            encolar_pendiente(
                "asistencia_upsert",
                {
                    "alumno_id": int(alumno_id),
                    "fecha": fecha,
                    "estado": nuevo_estado,
                    "nombre": nombre_alumno,
                    "grupo": grupo_alumno,
                },
            )
            marcar_mysql_estado(False)
            self.modo_offline = True
            actualizar_banner_estado_red(self)
            _aplicar_ui_local()

        if getattr(self, "modo_offline", False) or _MYSQL_ONLINE is False:
            _guardar_offline()
            return

        db = None
        cur = None
        try:
            db = self.conectar(incluir_bd=True)
            cur = db.cursor()
            cur.execute(
                "SELECT id, estado FROM asistencias WHERE alumno_id=%s AND fecha=%s",
                (alumno_id, fecha),
            )
            existente = cur.fetchone()

            if existente:
                id_asis, estado_anterior = existente
                if estado_anterior == nuevo_estado and not ir_a_justificantes:
                    return
                if estado_anterior != nuevo_estado:
                    self._aplicar_delta_contador_alumno(cur, alumno_id, estado_anterior, -1)
                    cur.execute(
                        "UPDATE asistencias SET estado=%s WHERE id=%s",
                        (nuevo_estado, id_asis),
                    )
                    self._aplicar_delta_contador_alumno(cur, alumno_id, nuevo_estado, 1)
            else:
                cur.execute(
                    "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, %s)",
                    (alumno_id, fecha, nuevo_estado),
                )
                self._aplicar_delta_contador_alumno(cur, alumno_id, nuevo_estado, 1)

            alerta_nueva = self._registrar_alerta_acumulada(cur, alumno_id)
            db.commit()
            marcar_mysql_estado(True)
            self.modo_offline = False
            if alerta_nueva:
                self._avisar_alerta_docente(alerta_nueva)
            _aplicar_ui_local()
        except MySQLError:
            _guardar_offline()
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

        botones_def = [
            ("A", "Presente", "#16A34A", "#FFFFFF"),
            ("F", "Falta", "#DC2626", "#FFFFFF"),
            ("R", "Retardo", "#EAB308", "#0F172A"),
            ("J", "Justificante", "#2563EB", "#FFFFFF"),
        ]
        pad_btns_der = 52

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
                        estados_hoy[int(al_id)] = "Presente"
                db_t.commit()
                self._marcar_asistencia_dirty()
                self._refrescar_ui_asistencia_local()
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_t, cur_t)

        def guardar_asistencia_hoy():
            pend = max(0, len(alumnos) - len(estados_hoy))
            if not messagebox.askyesno(
                "Guardar asistencia",
                f"¿Confirmar el pase de lista de hoy?\n\n"
                f"Registrados: {len(estados_hoy)}/{len(alumnos)}\n"
                + (f"Pendientes ({pend}) se marcarán como Asistencia (A).\n\n" if pend else "")
                + "Después podrás cambiar de sección con normalidad.",
            ):
                return
            db_g = None
            cur_g = None
            try:
                db_g = self.conectar(incluir_bd=True)
                cur_g = db_g.cursor()
                for al_id, _, _, _, _ in alumnos:
                    aid = int(al_id)
                    if aid in estados_hoy:
                        continue
                    cur_g.execute(
                        "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, 'Presente')",
                        (aid, hoy),
                    )
                    estados_hoy[aid] = "Presente"
                db_g.commit()
                self._asistencia_confirmada_ok()
                self._refrescar_ui_asistencia_local()
                messagebox.showinfo(
                    "Asistencia guardada",
                    f"Pase de hoy confirmado ({len(estados_hoy)}/{len(alumnos)}).\n"
                    "Ya puedes cambiar de pestaña con seguridad.",
                )
            except MySQLError as e:
                messagebox.showerror("Error MySQL", str(e))
            finally:
                cerrar_conexion(db_g, cur_g)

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
        self.boton(barra_sup, "✓ Todos A", marcar_todos_presentes, self.GOLD, "#FFFFFF").pack(side="right", padx=(6, 0))
        self.boton(
            barra_sup,
            "GUARDAR ASISTENCIA",
            guardar_asistencia_hoy,
            self.PURPLE,
            texto_legible_sobre(self.PURPLE),
        ).pack(side="right")

        head_lista = tk.Frame(box, bg=self.NAVY, padx=12, pady=8)
        head_lista.pack(fill="x", pady=(0, 4))
        tk.Label(head_lista, text="NOMBRE DEL ALUMNO", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(head_lista, text="MARCAR (A / F / R / J)", bg=self.NAVY, fg=self.TEXT_NAV, font=("Segoe UI", 8, "bold")).pack(
            side="right", padx=(0, pad_btns_der)
        )

        btns_por_alumno = {}
        fila_bg_por_alumno = {}
        for idx, (al_id, nom_al, gpo_al, ret_al, fal_al) in enumerate(alumnos, start=1):
            aid = int(al_id)
            est_actual = estados_hoy.get(aid)
            fila_bg = self.BG if idx % 2 == 1 else self.WHITE
            fila_bg_por_alumno[aid] = fila_bg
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

            panel_btns = tk.Frame(fila, bg=fila_bg)
            panel_btns.pack(side="right", padx=(0, pad_btns_der))

            mapa_btns = {}
            for letra, nombre_est, color_activo, fg_activo in botones_def:
                seleccionado = est_actual == nombre_est
                bg_btn = color_activo if seleccionado else (self.DARK if _color_claro_o_oscuro(fila_bg) == "claro" else "#E2E8F0")
                fg_btn = fg_activo if seleccionado else (self.TEXT_NAV if _color_claro_o_oscuro(bg_btn) == "claro" else "#0F172A")
                btn = tk.Button(
                    panel_btns,
                    text=letra,
                    command=lambda a=aid, nom=nom_al, gpo=gpo_al, cod=letra: self._marcar_asistencia_rapida(a, nom, gpo, cod),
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
                mapa_btns[letra] = btn
            btns_por_alumno[aid] = mapa_btns

        self._asist_ui = {
            "fecha": hoy,
            "estados": estados_hoy,
            "total": len(alumnos),
            "btns": btns_por_alumno,
            "fila_bg": fila_bg_por_alumno,
            "botones_def": botones_def,
            "kpi": {},
            "lbl_cont": None,
        }
        if len(alumnos) - len(estados_hoy) > 0:
            self._marcar_asistencia_dirty()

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
            self.mostrar("Inicio")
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

        fecha_just = getattr(self, "_justificante_fecha", None) or date.today().isoformat()
        self._justificante_fecha = None
        try:
            fecha_just_fmt = date.fromisoformat(fecha_just).strftime("%d/%m/%Y")
        except ValueError:
            fecha_just = date.today().isoformat()
            fecha_just_fmt = date.today().strftime("%d/%m/%Y")

        fila_top.grid_columnconfigure(2, weight=0)
        tk.Label(fila_top, text="Alumno", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 8, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        combo_al = ttk.Combobox(fila_top, values=nombres_alumnos, state="readonly", font=("Segoe UI", 9))
        preselect = getattr(self, "_justificante_preselect", None)
        self._justificante_preselect = None
        if preselect and preselect in nombres_alumnos:
            combo_al.set(preselect)
        elif nombres_alumnos:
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
        ent_motivo.grid(row=1, column=1, sticky="ew", padx=(0, 8), ipady=6)

        tk.Label(fila_top, text="Fecha a justificar", bg=self.WHITE, fg=fg_main, font=("Segoe UI", 8, "bold")).grid(row=0, column=2, sticky="w")
        tk.Label(
            fila_top,
            text=fecha_just_fmt,
            bg=self.BLUE_SOFT,
            fg=texto_legible_sobre(self.BLUE_SOFT),
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=6,
        ).grid(row=1, column=2, sticky="w")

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
                    "INSERT INTO justificantes (alumno_id, alumno, grupo, fecha, motivo, evidencia_ruta, "
                    "evidencia_blob, evidencia_nombre, estado, docente, visto_direccion, visto_docente) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Pendiente', %s, 0, 1)",
                    (
                        id_al,
                        nombre_al,
                        grupo_al,
                        fecha_just,
                        motivo_txt,
                        nombre_ev,
                        datos_ev,
                        nombre_ev,
                        getattr(self, "docente_nombre", "") or self.usuario_login,
                    ),
                )
                # Deja constancia en asistencia del día y no regenera alertas ya vistas
                if id_al:
                    cur_r.execute(
                        "SELECT id, estado FROM asistencias WHERE alumno_id=%s AND fecha=%s",
                        (id_al, fecha_just),
                    )
                    asis = cur_r.fetchone()
                    if asis:
                        id_asis, estado_ant = asis
                        if estado_ant != "Justificante":
                            self._aplicar_delta_contador_alumno(cur_r, id_al, estado_ant, -1)
                            cur_r.execute(
                                "UPDATE asistencias SET estado='Justificante' WHERE id=%s",
                                (id_asis,),
                            )
                            self._aplicar_delta_contador_alumno(cur_r, id_al, "Justificante", 1)
                    else:
                        cur_r.execute(
                            "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, 'Justificante')",
                            (id_al, fecha_just),
                        )
                        self._aplicar_delta_contador_alumno(cur_r, id_al, "Justificante", 1)
                    # Las alertas previas de ese alumno quedan como revisadas: la evidencia es el justificante
                    cur_r.execute(
                        "UPDATE alertas_asistencia SET visto_direccion=1 "
                        "WHERE alumno_id=%s AND visto_direccion=0",
                        (id_al,),
                    )
                db_r.commit()
                _invalidar_caches_ui(self)
                messagebox.showinfo(
                    "Enviado a Dirección",
                    "Justificante registrado con evidencia.\n"
                    "Dirección lo verá en el menú «Justificantes» (alumno, motivo, docente e imagen).",
                )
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
                        "INSERT INTO justificantes (alumno_id, alumno, grupo, fecha, motivo, evidencia_ruta, estado, docente, visto_direccion) "
                        "VALUES (%s, %s, %s, %s, %s, '', %s, %s, 0)",
                        (
                            id_por_alumno.get(nombre_al.lower()),
                            nombre_al,
                            grupo_al,
                            fecha_reg,
                            motivo,
                            estado,
                            getattr(self, "docente_nombre", "") or self.usuario_login,
                        ),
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
            cur.execute(
                "SELECT id, fecha, titulo, mensaje FROM comunicados ORDER BY id DESC LIMIT %s",
                (LIMITE_LISTADOS,),
            )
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
        def _calcular():
            cuentas = {}
            db = None
            cur = None
            try:
                db = self.conectar(incluir_bd=True)
                cur = db.cursor()
                cur.execute(
                    "SELECT ultimo_id FROM lecturas_docente WHERE usuario=%s AND clave='comunicados'",
                    (self.usuario_login,),
                )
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

        return _conteos_con_cache(self, _calcular)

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
            payload = {
                "docente": self.docente_nombre,
                "fecha": date.today().isoformat(),
                "asunto": datos["Asunto"],
                "mensaje": datos["Mensaje"],
            }

            def _offline_msg():
                encolar_pendiente("mensaje_docente", payload)
                marcar_mysql_estado(False)
                self.modo_offline = True
                actualizar_banner_estado_red(self)
                messagebox.showinfo(
                    "Guardado en este equipo",
                    "Sin conexión: el mensaje se enviará automáticamente cuando vuelva la red.",
                )
                self.mostrar("Mensajes a Dirección")

            if getattr(self, "modo_offline", False) or _MYSQL_ONLINE is False:
                _offline_msg()
                return

            db_m = None
            cur_m = None
            try:
                db_m = self.conectar(incluir_bd=True)
                cur_m = db_m.cursor()
                cur_m.execute(
                    "INSERT INTO mensajes_docente (docente, fecha, asunto, mensaje, estado) VALUES (%s, %s, %s, %s, 'Enviado')",
                    (payload["docente"], payload["fecha"], payload["asunto"], payload["mensaje"]),
                )
                db_m.commit()
                marcar_mysql_estado(True)
                messagebox.showinfo("Enviado", "Mensaje enviado a la dirección correctamente.")
                self.mostrar("Mensajes a Dirección")
            except MySQLError:
                _offline_msg()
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
                "FROM mensajes_docente WHERE docente=%s ORDER BY id DESC LIMIT %s",
                (self.docente_nombre, LIMITE_LISTADOS),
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
        (solo cuando los conteos SUBEN desde el último aviso). Al justificar/bajar faltas no se regenera
        una alerta «nueva» que el director ya había visto. Devuelve (nombre, tipo, retardos, faltas) o None."""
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
        if previa:
            prev_r, prev_f = int(previa[0] or 0), int(previa[1] or 0)
            # Misma cifra o bajó (p. ej. al pasar Falta → Justificante): no reabrir alerta
            if ret <= prev_r and fal <= prev_f:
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

        tk.Label(
            box,
            text="Tipo (misma clasificación que Carta Compromiso)",
            bg=self.WHITE,
            fg=fg_l,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(2, 2))
        tipo_var = tk.StringVar(value=TIPOS_INCIDENCIA[0])
        combo_tipo = ttk.Combobox(box, textvariable=tipo_var, values=list(TIPOS_INCIDENCIA), state="readonly")
        combo_tipo.pack(fill="x", pady=(0, 4))

        frame_otro = tk.Frame(box, bg=self.WHITE)
        tk.Label(
            frame_otro,
            text="Especificar cuál (si elegiste Otro)",
            bg=self.WHITE,
            fg=fg_l,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(2, 2))
        ent_otro = tk.Entry(
            frame_otro,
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
        ent_otro.pack(fill="x", ipady=5, pady=(0, 6))

        def toggle_otro(*_a):
            if tipo_var.get() == "Otro":
                if not frame_otro.winfo_ismapped():
                    frame_otro.pack(fill="x", after=combo_tipo)
                ent_otro.focus_set()
            else:
                if frame_otro.winfo_ismapped():
                    frame_otro.pack_forget()
                ent_otro.delete(0, "end")

        tipo_var.trace_add("write", toggle_otro)

        tk.Label(box, text="Grado de la incidencia", bg=self.WHITE, fg=fg_l, font=("Segoe UI", 8, "bold")).pack(
            anchor="w", pady=(2, 2)
        )
        grado_var = tk.StringVar(value="Leve")
        combo_grado = ttk.Combobox(box, textvariable=grado_var, values=list(GRADOS_INCIDENCIA), state="readonly")
        combo_grado.pack(fill="x", pady=(0, 2))
        lbl_grado_ayuda = tk.Label(
            box,
            text="Grave → campana roja · Leve/Moderada → campana amarilla (se actualiza sola)",
            bg=self.WHITE,
            fg=self.MUTED,
            font=("Segoe UI", 8),
        )
        lbl_grado_ayuda.pack(anchor="w", pady=(0, 6))

        def _ayuda_grado(*_a):
            g = grado_var.get()
            if g == "Grave":
                lbl_grado_ayuda.configure(
                    text="Grave → notificación roja inmediata en Dirección",
                    fg=self.RED,
                )
            elif g == "Moderada":
                lbl_grado_ayuda.configure(
                    text="Moderada → queda en la bandeja de Conducta / Incidencias",
                    fg=self.MUTED,
                )
            else:
                lbl_grado_ayuda.configure(
                    text="Leve → registro normal en la bandeja de Dirección",
                    fg=self.MUTED,
                )

        grado_var.trace_add("write", _ayuda_grado)

        tk.Label(box, text="Descripción", bg=self.WHITE, fg=fg_l, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(2, 2))
        ent_desc = tk.Entry(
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
        ent_desc.pack(fill="x", ipady=5, pady=(0, 6))

        def guardar():
            alumno_id = opts.get(alumno_var.get())
            if alumno_id is None:
                messagebox.showwarning("Selecciona un alumno", "Busca y selecciona un alumno de la lista.")
                return
            tipo_sel = tipo_var.get().strip()
            if tipo_sel == "Otro":
                detalle = ent_otro.get().strip()
                if not detalle:
                    messagebox.showwarning("Especifica el tipo", "Elegiste Otro: indica cuál es el tipo de incidencia.")
                    ent_otro.focus_set()
                    return
                tipo = f"Otro: {detalle}"
            else:
                tipo = tipo_sel
            grado = grado_var.get().strip() or "Leve"
            if grado not in GRADOS_INCIDENCIA:
                grado = "Leve"
            desc = ent_desc.get().strip()
            if not tipo or not desc:
                messagebox.showwarning("Incompletos", "Selecciona el tipo y escribe la descripción.")
                return
            payload = {
                "alumno_id": int(alumno_id),
                "fecha": date.today().isoformat(),
                "tipo": tipo,
                "descripcion": desc,
                "gravedad": grado,
            }

            def _offline_inc():
                encolar_pendiente("incidencia", payload)
                marcar_mysql_estado(False)
                self.modo_offline = True
                actualizar_banner_estado_red(self)
                messagebox.showinfo(
                    "Guardado en este equipo",
                    "Sin conexión: la incidencia se enviará automáticamente cuando vuelva la red.",
                )
                self.mostrar("Reportar Incidencia")

            if getattr(self, "modo_offline", False) or _MYSQL_ONLINE is False:
                _offline_inc()
                return

            db_g = None
            cur_g = None
            try:
                db_g = self.conectar(incluir_bd=True)
                cur_g = db_g.cursor()
                cur_g.execute(
                    "INSERT INTO incidencias (alumno_id, fecha, tipo, descripcion, gravedad, estado) "
                    "VALUES (%s, %s, %s, %s, %s, 'Pendiente')",
                    (payload["alumno_id"], payload["fecha"], payload["tipo"], payload["descripcion"], payload["gravedad"]),
                )
                db_g.commit()
                marcar_mysql_estado(True)
                _invalidar_caches_ui(self)
                if grado == "Grave":
                    messagebox.showinfo(
                        "Enviado",
                        "Incidencia GRAVE reportada a Dirección.\n"
                        "Aparecerá en la campana roja (se actualiza sola en unos segundos).",
                    )
                else:
                    messagebox.showinfo(
                        "Enviado",
                        f"Incidencia ({grado}) reportada a Dirección.\n"
                        "Aparecerá en la campana amarilla.",
                    )
                self.mostrar("Reportar Incidencia")
            except MySQLError:
                _offline_inc()
            finally:
                cerrar_conexion(db_g, cur_g)

        self.boton(box, "Enviar a dirección", guardar, self.GOLD, "#FFFFFF").pack(anchor="w", pady=(4, 0))

    def _aplicar_colores_guardados_doc(self, nuevos_colores):
        self.colores_personalizados = dict(nuevos_colores)
        ref = nuevos_colores.get("WHITE") or nuevos_colores.get("BG")
        if ref:
            self.modo_oscuro = _color_claro_o_oscuro(ref) == "claro"
        self.actualizar_colores()
        self.configurar_estilos()
        _cubrir_ui(self, self.BG)
        try:
            self.crear_panel("Configuración")
        finally:
            _revelar_ui(self)

    def pagina_glosario_bilingue(self):
        montar_pagina_glosario_bilingue(self)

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
    try:
        app = PanelDireccion(ventana)
    except Exception as e:
        # Último recurso: no dejar un diálogo críptico de PyInstaller
        try:
            ventana.deiconify()
            messagebox.showerror(
                "Error al iniciar",
                "No se pudo iniciar la aplicación.\n\n"
                f"{e}\n\n"
                "Si el equipo no tiene MySQL en red, aún así debería abrir en modo Offline.\n"
                "Reinstala con el Setup más reciente o contacta a Dirección.",
            )
        except Exception:
            pass
        raise SystemExit(1)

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