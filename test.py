"""
Pruebas unitarias de proyecto.py (Primaria Nezahualcóyotl · Sistema de Alerta Temprana)

Cómo ejecutarlas (desde la carpeta donde están proyecto.py y este archivo):

    python -m unittest test_proyecto -v
    # o, si tienes pytest:
    python -m pytest test_proyecto.py -v

Características:
  * No abren ventanas ni necesitan MySQL: la base de datos se simula y los archivos
    (SQLite local, JSON, logs, PDF, Excel) se crean en una carpeta temporal.
  * Si tkinter o mysql-connector no están instalados, se sustituyen por simulaciones
    para poder importar el módulo (en tu equipo se usan los reales).
  * Para usar otra ruta del programa:  PROYECTO_PATH=/ruta/proyecto.py python -m unittest ...
"""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

# ----------------------------------------------------------------------
# Importación segura del módulo (sin GUI ni MySQL reales)
# ----------------------------------------------------------------------
RUTA_PROYECTO = os.environ.get("PROYECTO_PATH") or str(Path(__file__).resolve().parent / "proyecto.py")


def _simular_si_falta(nombre, fabrica):
    try:
        __import__(nombre)
    except Exception:
        fabrica()


def _simular_tkinter():
    tk = types.ModuleType("tkinter")

    class TclError(Exception):
        pass

    tk.TclError = TclError
    for sub in ("ttk", "messagebox", "filedialog", "colorchooser"):
        m = mock.MagicMock(name=f"tkinter.{sub}")
        setattr(tk, sub, m)
        sys.modules[f"tkinter.{sub}"] = m
    tk.__getattr__ = lambda n: mock.MagicMock(name=f"tkinter.{n}")  # tk.Frame, tk.Label, ...
    sys.modules["tkinter"] = tk


def _simular_mysql():
    pkg = types.ModuleType("mysql")
    con = types.ModuleType("mysql.connector")
    conv = types.ModuleType("mysql.connector.conversion")

    class Error(Exception):
        pass

    class IntegrityError(Error):
        pass

    class MySQLConverter:
        def __init__(self, *a, **k):
            pass

    con.Error = Error
    con.IntegrityError = IntegrityError
    con.connect = mock.MagicMock(name="mysql.connector.connect")
    con.conversion = conv
    conv.MySQLConverter = MySQLConverter
    pkg.connector = con
    sys.modules.update({"mysql": pkg, "mysql.connector": con, "mysql.connector.conversion": conv})


_simular_si_falta("tkinter", _simular_tkinter)
_simular_si_falta("mysql.connector", _simular_mysql)

_spec = importlib.util.spec_from_file_location("proyecto", RUTA_PROYECTO)
P = importlib.util.module_from_spec(_spec)
sys.modules["proyecto"] = P
_spec.loader.exec_module(P)


# ----------------------------------------------------------------------
# Utilidades de prueba
# ----------------------------------------------------------------------
class BaseConArchivos(unittest.TestCase):
    """Redirige todos los archivos del programa a una carpeta temporal."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        rutas = {
            "BASE_DIR": self.dir,
            "ARCHIVO_LOCAL_DB": os.path.join(self.dir, "paec_local.db"),
            "ARCHIVO_CONFIG_BD": os.path.join(self.dir, "config_bd.json"),
            "ARCHIVO_CAMPANAS_VISTAS": os.path.join(self.dir, "campanas_vistas.json"),
            "ARCHIVO_CAMPANAS_DESCARTADAS": os.path.join(self.dir, "campanas_descartadas.json"),
            "ARCHIVO_LOG_ERRORES": os.path.join(self.dir, "registro_errores.log"),
            "EVIDENCIAS_DIR": os.path.join(self.dir, "evidencias"),
        }
        for nombre, valor in rutas.items():
            p = mock.patch.object(P, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        # estado global de red limpio
        p = mock.patch.object(P, "_MYSQL_ONLINE", None)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)

    def ruta(self, nombre):
        return os.path.join(self.dir, nombre)


class CursorFalso:
    """Cursor mínimo: registra los SQL y devuelve filas programadas."""

    def __init__(self, filas=None, filas_por_consulta=None):
        self.filas = list(filas or [])
        self.por_consulta = filas_por_consulta or {}
        self.ejecutadas = []
        self.cerrado = False

    def execute(self, sql, params=None):
        self.ejecutadas.append((" ".join(sql.split()), params))
        self._actual = None
        for clave, valor in self.por_consulta.items():
            if clave in sql:
                self._actual = list(valor)
                break

    def fetchall(self):
        return list(self._actual if self._actual is not None else self.filas)

    def fetchone(self):
        datos = self._actual if self._actual is not None else self.filas
        return datos[0] if datos else None

    def close(self):
        self.cerrado = True


# ======================================================================
# 1. COLORES Y TEMAS
# ======================================================================
class TestColores(unittest.TestCase):
    def test_color_claro_devuelve_oscuro(self):
        self.assertEqual(P._color_claro_o_oscuro("#FFFFFF"), "oscuro")

    def test_color_oscuro_devuelve_claro(self):
        self.assertEqual(P._color_claro_o_oscuro("#0B192C"), "claro")

    def test_color_invalido_devuelve_oscuro_por_defecto(self):
        for malo in (None, "", "rojo", "#FFF", "#GGGGGG", 123):
            self.assertEqual(P._color_claro_o_oscuro(malo), "oscuro", malo)

    def test_texto_legible_sobre_fondos(self):
        self.assertEqual(P.texto_legible_sobre("#FFFFFF"), "#0F172A")
        self.assertEqual(P.texto_legible_sobre("#000000"), "#F8FAFC")

    def test_texto_legible_respeta_fallbacks(self):
        self.assertEqual(P.texto_legible_sobre("#000000", fallback_claro="#EEEEEE"), "#EEEEEE")
        self.assertEqual(P.texto_legible_sobre("#FFFFFF", fallback_oscuro="#111111"), "#111111")

    def test_mezclar_hex_extremos_y_mitad(self):
        self.assertEqual(P._mezclar_hex("#000000", "#FFFFFF", 0), "#000000")
        self.assertEqual(P._mezclar_hex("#000000", "#FFFFFF", 1), "#FFFFFF")
        self.assertEqual(P._mezclar_hex("#000000", "#FFFFFF", 0.5), "#7F7F7F")

    def test_mezclar_hex_limita_t_fuera_de_rango(self):
        self.assertEqual(P._mezclar_hex("#000000", "#FFFFFF", 5), "#FFFFFF")
        self.assertEqual(P._mezclar_hex("#000000", "#FFFFFF", -3), "#000000")

    def test_mezclar_hex_entradas_invalidas(self):
        self.assertEqual(P._mezclar_hex("malo", "#123456"), "#123456")
        self.assertEqual(P._mezclar_hex("#123456", "malo"), "#123456")
        self.assertEqual(P._mezclar_hex("#123456", "#FFFFFF", "x"), "#123456")

    def test_es_color_claro(self):
        self.assertTrue(P._es_color_claro("#FFFFFF"))
        self.assertFalse(P._es_color_claro("#000000"))

    def test_norm_color_tk(self):
        self.assertEqual(P._norm_color_tk("#ABC"), "#aabbcc")
        self.assertEqual(P._norm_color_tk("#AABBCC"), "#aabbcc")
        self.assertIsNone(P._norm_color_tk(None))
        self.assertEqual(P._norm_color_tk("  White "), "white")

    def test_norm_color_tk_usa_root_para_nombres(self):
        root = mock.Mock()
        root.winfo_rgb.return_value = (65535, 0, 0)
        self.assertEqual(P._norm_color_tk("red", root), "#ff0000")

    def test_azul_claro_menu_devuelve_hex_valido(self):
        for nivel in ("acento", "suave"):
            c = P.azul_claro_menu("#0B192C", nivel)
            self.assertRegex(c, r"^#[0-9A-F]{6}$")
            self.assertTrue(P._es_color_claro(c))

    def test_azul_claro_menu_color_invalido(self):
        self.assertEqual(P.azul_claro_menu("no-es-color"), "#BFDBFE")
        self.assertEqual(P.azul_claro_menu(None), "#BFDBFE")

    def test_colores_campana_semaforo_claro_y_oscuro(self):
        claro = P.colores_campana_semaforo(False)
        oscuro = P.colores_campana_semaforo(True)
        self.assertEqual(set(claro), {"verde", "amarillo", "rojo"})
        self.assertEqual(set(oscuro), {"verde", "amarillo", "rojo"})
        self.assertNotEqual(claro, oscuro)


class TestMapaColores(unittest.TestCase):
    def test_acumular_y_mapa_sin_ambiguedades(self):
        cand = {}
        P._acumular_mapa_color(cand, "#FFFFFF", "#111111")
        P._acumular_mapa_color(cand, "#F8FAFC", "#222222")
        P._acumular_mapa_color(cand, "#F8FAFC", "#333333")  # ambiguo
        mapa = P._mapa_sin_ambiguedades(cand)
        self.assertEqual(mapa, {"#ffffff": "#111111"})

    def test_acumular_ignora_vacios(self):
        cand = {}
        P._acumular_mapa_color(cand, "", "#111111")
        P._acumular_mapa_color(cand, "#111111", None)
        self.assertEqual(cand, {})

    def test_acumular_normaliza_color_corto(self):
        cand = {}
        P._acumular_mapa_color(cand, "#FFF", "#000000")
        self.assertIn("#ffffff", cand)

    def test_snapshot_paleta_app(self):
        app = types.SimpleNamespace(BG="#111111", WHITE="#222222", OTRO="x")
        snap = P._snapshot_paleta_app(app)
        self.assertEqual(snap, {"BG": "#111111", "WHITE": "#222222"})


class TestTemasYPaletas(unittest.TestCase):
    def test_temas_tienen_las_mismas_claves(self):
        self.assertEqual(set(P.TEMAS["claro"]), set(P.TEMAS["oscuro"]))

    def test_paleta_base_segun_modo(self):
        self.assertEqual(P.paleta_base_para(None, False)["WHITE"], P.TEMAS["claro"]["WHITE"])
        self.assertEqual(P.paleta_base_para(None, True)["WHITE"], P.TEMAS["oscuro"]["WHITE"])

    def test_paleta_base_no_modifica_los_temas(self):
        antes = dict(P.TEMAS["claro"])
        P.paleta_base_para({"PURPLE": "#123456"}, False)
        self.assertEqual(P.TEMAS["claro"], antes)

    def test_paleta_personalizada_se_aplica(self):
        t = P.paleta_base_para({"PURPLE": "#123456"}, False)
        self.assertEqual(t["PURPLE"], "#123456")
        self.assertEqual(t["BG"], P.TEMAS["claro"]["BG"])

    def test_paleta_guardada_oscura_usa_base_oscura_aunque_modo_sea_claro(self):
        oscuro_bg = P.TEMAS["oscuro"]["WHITE"]
        t = P.paleta_base_para({"WHITE": oscuro_bg}, False)
        self.assertEqual(t["NAVY"], P.TEMAS["oscuro"]["NAVY"])

    def test_paleta_inicial_para_login(self):
        self.assertIsNone(P.paleta_inicial_para_login(None))
        self.assertIsNone(P.paleta_inicial_para_login("texto"))
        # Se arranca en modo claro: una paleta guardada OSCURA se ignora, una clara se conserva
        self.assertIsNone(P.paleta_inicial_para_login({"WHITE": "#0F172A"}))
        clara = {"WHITE": "#FFFFFF", "PURPLE": "#123456"}
        self.assertEqual(P.paleta_inicial_para_login(clara), clara)
        self.assertEqual(P.paleta_inicial_para_login({"PURPLE": "#123456"}), {"PURPLE": "#123456"})  # sin fondo guardado


# ======================================================================
# 2. CONTRASEÑAS Y ACCESO
# ======================================================================
class TestPasswords(unittest.TestCase):
    def test_hash_es_sha256_hex_de_64(self):
        h = P.hash_password("1234")
        self.assertEqual(len(h), 64)
        self.assertEqual(h, "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4")

    def test_hash_es_determinista_y_distinto_por_clave(self):
        self.assertEqual(P.hash_password("a"), P.hash_password("a"))
        self.assertNotEqual(P.hash_password("a"), P.hash_password("b"))

    def test_hash_de_none_equivale_a_cadena_vacia(self):
        self.assertEqual(P.hash_password(None), P.hash_password(""))

    def test_verificar_contra_hash(self):
        self.assertTrue(P.verificar_password("secreto", P.hash_password("secreto")))
        self.assertFalse(P.verificar_password("otro", P.hash_password("secreto")))

    def test_verificar_acepta_hash_en_mayusculas(self):
        self.assertTrue(P.verificar_password("secreto", P.hash_password("secreto").upper()))

    def test_verificar_texto_plano_legado(self):
        self.assertTrue(P.verificar_password("abc", "abc"))
        self.assertFalse(P.verificar_password("abc", "abd"))

    def test_verificar_vacios_son_falsos(self):
        self.assertFalse(P.verificar_password("", "abc"))
        self.assertFalse(P.verificar_password("abc", ""))
        self.assertFalse(P.verificar_password(None, None))

    def test_verificar_ignora_espacios_del_guardado(self):
        self.assertTrue(P.verificar_password("abc", "  abc  "))


class TestValidarAccesoDocente(unittest.TestCase):
    def cursor(self):
        return CursorFalso(filas=[
            ("docente 1", "Ana López", "1° A", P.hash_password("clave1")),
            ("maria", "María Pérez", "2° A", "plana"),
        ])

    def test_credenciales_correctas(self):
        r = P.validar_acceso_docente(self.cursor(), "docente 1", "clave1")
        self.assertEqual(r, ("Ana López", "1° A", "docente 1"))

    def test_usuario_sin_importar_mayusculas_ni_espacios_extra(self):
        r = P.validar_acceso_docente(self.cursor(), "  DOCENTE    1 ", "clave1")
        self.assertEqual(r[0], "Ana López")

    def test_clave_incorrecta(self):
        self.assertIsNone(P.validar_acceso_docente(self.cursor(), "docente 1", "mal"))

    def test_clave_texto_plano_legada(self):
        self.assertEqual(P.validar_acceso_docente(self.cursor(), "maria", "plana")[1], "2° A")

    def test_campos_vacios(self):
        self.assertIsNone(P.validar_acceso_docente(self.cursor(), "", "x"))
        self.assertIsNone(P.validar_acceso_docente(self.cursor(), "x", ""))
        self.assertIsNone(P.validar_acceso_docente(self.cursor(), None, None))

    def test_usuario_inexistente(self):
        self.assertIsNone(P.validar_acceso_docente(self.cursor(), "nadie", "clave1"))

    def test_error_mysql_devuelve_none(self):
        cur = mock.Mock()
        cur.execute.side_effect = P.MySQLError("caída")
        self.assertIsNone(P.validar_acceso_docente(cur, "docente 1", "clave1"))


class TestConstantesDirector(unittest.TestCase):
    def test_constantes_basicas(self):
        self.assertEqual(P.UMBRAL_FALTAS, 3)
        self.assertEqual(P.GRUPOS_OFICIALES, ["1° A", "2° A", "3° A", "4° A", "5° A", "6° A"])
        self.assertEqual(len(P.GRADOS_ESCOLARES), 6)
        self.assertEqual(len(P.MESES_ES), 13)
        self.assertEqual(len(P.DIAS_ES), 7)
        self.assertIn("Grave", P.GRADOS_INCIDENCIA)

    def test_grupos_iniciales_vacios(self):
        self.assertEqual(len(P.GRUPOS_INICIALES), 6)
        for nombre, docente, alumnos in P.GRUPOS_INICIALES:
            self.assertIn(nombre, P.GRUPOS_OFICIALES)
            self.assertEqual(alumnos, 0)


# ======================================================================
# 3. CONFIGURACIÓN DE BASE DE DATOS
# ======================================================================
class TestConfigBD(BaseConArchivos):
    def test_puerto_valido(self):
        self.assertEqual(P._puerto_valido("3307"), 3307)
        self.assertEqual(P._puerto_valido(1), 1)
        self.assertEqual(P._puerto_valido(65535), 65535)

    def test_puerto_invalido_usa_defecto(self):
        for malo in (0, -5, 70000, "abc", None, ""):
            self.assertEqual(P._puerto_valido(malo), 3306, malo)
        self.assertEqual(P._puerto_valido("x", defecto=1234), 1234)

    def test_leer_config_inexistente(self):
        self.assertEqual(P._leer_config_bd_archivo(), {})

    def test_leer_config_json_valido(self):
        Path(P.ARCHIVO_CONFIG_BD).write_text(json.dumps({"host": "10.0.0.5"}), encoding="utf-8")
        self.assertEqual(P._leer_config_bd_archivo(), {"host": "10.0.0.5"})

    def test_leer_config_json_roto_o_no_dict(self):
        Path(P.ARCHIVO_CONFIG_BD).write_text("{no es json", encoding="utf-8")
        self.assertEqual(P._leer_config_bd_archivo(), {})
        Path(P.ARCHIVO_CONFIG_BD).write_text("[1,2,3]", encoding="utf-8")
        self.assertEqual(P._leer_config_bd_archivo(), {})

    def test_guardar_config_escribe_y_actualiza_memoria(self):
        copia = dict(P.MYSQL_CONFIG)
        self.addCleanup(lambda: (P.MYSQL_CONFIG.clear(), P.MYSQL_CONFIG.update(copia)))
        P.guardar_config_bd("  192.168.1.9 ", "3310", " admin ", "pw")
        datos = json.loads(Path(P.ARCHIVO_CONFIG_BD).read_text(encoding="utf-8"))
        self.assertEqual(datos, {"host": "192.168.1.9", "port": 3310, "user": "admin", "password": "pw"})
        self.assertEqual(P.MYSQL_CONFIG["host"], "192.168.1.9")
        self.assertEqual(P.MYSQL_CONFIG["port"], 3310)

    def test_guardar_config_valores_vacios_usan_defecto(self):
        copia = dict(P.MYSQL_CONFIG)
        self.addCleanup(lambda: (P.MYSQL_CONFIG.clear(), P.MYSQL_CONFIG.update(copia)))
        P.guardar_config_bd("", "", "", "")
        datos = json.loads(Path(P.ARCHIVO_CONFIG_BD).read_text(encoding="utf-8"))
        self.assertEqual(datos["host"], "localhost")
        self.assertEqual(datos["user"], "root")
        self.assertEqual(datos["port"], 3306)

    def test_probar_conexion_ok(self):
        with mock.patch.object(P.mysql.connector, "connect", return_value=mock.Mock()) as con:
            ok, msg = P.probar_conexion_mysql(host="srv", puerto="3306", usuario="u", password="p")
        self.assertTrue(ok)
        self.assertIn("srv", msg)
        self.assertNotIn("database", con.call_args.kwargs)

    def test_probar_conexion_falla_sin_propagar(self):
        with mock.patch.object(P.mysql.connector, "connect", side_effect=Exception("sin red")):
            ok, msg = P.probar_conexion_mysql(host="x", puerto=1, usuario="u", password="")
        self.assertFalse(ok)
        self.assertIn("sin red", msg)

    def test_probar_conexion_falla_con_mensaje_vacio(self):
        with mock.patch.object(P.mysql.connector, "connect", side_effect=Exception("")):
            ok, msg = P.probar_conexion_mysql()
        self.assertFalse(ok)
        self.assertEqual(msg, "Sin conexión a MySQL")

    def test_conectar_mysql_con_y_sin_base(self):
        with mock.patch.object(P.mysql.connector, "connect", return_value="conn") as con:
            self.assertEqual(P.conectar_mysql(True), "conn")
            self.assertIn("database", con.call_args.kwargs)
            P.conectar_mysql(False)
            self.assertNotIn("database", con.call_args.kwargs)

    def test_obtener_ip_local_devuelve_ip(self):
        ip = P.obtener_ip_local()
        self.assertRegex(ip, r"^\d{1,3}(\.\d{1,3}){3}$")

    def test_obtener_ip_local_sin_red(self):
        with mock.patch("socket.socket", side_effect=OSError):
            self.assertEqual(P.obtener_ip_local(), "127.0.0.1")


class TestCerrarConexion(unittest.TestCase):
    def test_cierra_cursor_y_conexion(self):
        db, cur = mock.Mock(), mock.Mock()
        P.cerrar_conexion(db, cur)
        cur.close.assert_called_once()
        db.close.assert_called_once()

    def test_tolera_none_y_errores(self):
        P.cerrar_conexion(None, None)
        db, cur = mock.Mock(), mock.Mock()
        cur.close.side_effect = Exception("x")
        db.close.side_effect = Exception("y")
        P.cerrar_conexion(db, cur)  # no debe lanzar


# ======================================================================
# 4. MODO OFFLINE: SQLITE LOCAL, SESIÓN, CACHÉ Y COLA DE PENDIENTES
# ======================================================================
class TestBDLocal(BaseConArchivos):
    def test_inicializar_crea_tablas_y_es_idempotente(self):
        P.inicializar_bd_local()
        P.inicializar_bd_local()
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        tablas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
        self.assertTrue({"sesion_local", "cache_kv", "pendientes"} <= tablas)

    def test_cache_set_get_roundtrip(self):
        P.cache_local_set("k", {"a": [1, 2], "ñ": "á"})
        self.assertEqual(P.cache_local_get("k"), {"a": [1, 2], "ñ": "á"})

    def test_cache_set_sobrescribe(self):
        P.cache_local_set("k", 1)
        P.cache_local_set("k", 2)
        self.assertEqual(P.cache_local_get("k"), 2)

    def test_cache_get_inexistente_devuelve_defecto(self):
        self.assertIsNone(P.cache_local_get("nada"))
        self.assertEqual(P.cache_local_get("nada", defecto=[]), [])

    def test_cache_get_con_json_corrupto_devuelve_defecto(self):
        P.inicializar_bd_local()
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        con.execute("INSERT INTO cache_kv VALUES('mal','{no json','x')")
        con.commit()
        con.close()
        self.assertEqual(P.cache_local_get("mal", defecto="d"), "d")


class TestSesionLocal(BaseConArchivos):
    def test_guardar_y_validar(self):
        P.guardar_sesion_local("Docente 1", "clave", "docente", "Ana", "1° A", {"tema": "oscuro"})
        s = P.validar_sesion_local("docente 1", "clave")
        self.assertEqual(s["usuario"], "docente 1")
        self.assertEqual(s["rol"], "docente")
        self.assertEqual(s["nombre"], "Ana")
        self.assertEqual(s["grupo"], "1° A")
        self.assertEqual(s["preferencias"], {"tema": "oscuro"})

    def test_usuario_no_distingue_mayusculas(self):
        P.guardar_sesion_local("ANA", "x", "docente", "Ana")
        self.assertIsNotNone(P.validar_sesion_local("  ana ", "x"))

    def test_clave_incorrecta_o_usuario_desconocido(self):
        P.guardar_sesion_local("ana", "x", "docente", "Ana")
        self.assertIsNone(P.validar_sesion_local("ana", "y"))
        self.assertIsNone(P.validar_sesion_local("otra", "x"))

    def test_no_guarda_la_clave_en_texto_plano(self):
        P.guardar_sesion_local("ana", "secreta", "docente", "Ana")
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        fila = con.execute("SELECT password_hash FROM sesion_local").fetchone()
        con.close()
        self.assertNotEqual(fila[0], "secreta")
        self.assertEqual(fila[0], P.hash_password("secreta"))

    def test_guardar_dos_veces_actualiza(self):
        P.guardar_sesion_local("ana", "x", "docente", "Ana", "1° A")
        P.guardar_sesion_local("ana", "z", "docente", "Ana M.", "2° A")
        self.assertIsNone(P.validar_sesion_local("ana", "x"))
        s = P.validar_sesion_local("ana", "z")
        self.assertEqual((s["nombre"], s["grupo"]), ("Ana M.", "2° A"))

    def test_preferencias_corruptas_se_ignoran(self):
        P.guardar_sesion_local("ana", "x", "docente", "Ana")
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        con.execute("UPDATE sesion_local SET preferencias_json='{roto'")
        con.commit()
        con.close()
        self.assertEqual(P.validar_sesion_local("ana", "x")["preferencias"], {})


class TestColaPendientes(BaseConArchivos):
    def test_encolar_contar_listar(self):
        self.assertEqual(P.contar_pendientes(), 0)
        id1 = P.encolar_pendiente("incidencia", {"alumno_id": 1})
        id2 = P.encolar_pendiente("mensaje_docente", {"asunto": "Hola"})
        self.assertLess(id1, id2)
        self.assertEqual(P.contar_pendientes(), 2)
        lista = P.listar_pendientes()
        self.assertEqual([x["tipo"] for x in lista], ["incidencia", "mensaje_docente"])
        self.assertEqual(lista[0]["payload"], {"alumno_id": 1})
        self.assertEqual(lista[0]["intentos"], 0)

    def test_listar_respeta_limite(self):
        for i in range(5):
            P.encolar_pendiente("t", {"i": i})
        self.assertEqual(len(P.listar_pendientes(limite=3)), 3)

    def test_marcar_enviado_sale_de_la_cola(self):
        pid = P.encolar_pendiente("t", {})
        P._marcar_pendiente(pid, "enviado")
        self.assertEqual(P.contar_pendientes(), 0)

    def test_marcar_error_incrementa_intentos_y_trunca(self):
        pid = P.encolar_pendiente("t", {})
        P._marcar_pendiente(pid, "pendiente", "x" * 500)
        item = P.listar_pendientes()[0]
        self.assertEqual(item["intentos"], 1)
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        err = con.execute("SELECT ultimo_error FROM pendientes WHERE id=?", (pid,)).fetchone()[0]
        con.close()
        self.assertEqual(len(err), 240)

    def test_estado_error_deja_de_listarse(self):
        pid = P.encolar_pendiente("t", {})
        P._marcar_pendiente(pid, "error", "fallo")
        self.assertEqual(P.contar_pendientes(), 0)
        self.assertEqual(P.listar_pendientes(), [])

    def test_payload_corrupto_se_lista_como_dict_vacio(self):
        P.encolar_pendiente("t", {})
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        con.execute("UPDATE pendientes SET payload='{roto'")
        con.commit()
        con.close()
        self.assertEqual(P.listar_pendientes()[0]["payload"], {})


class TestAplicarPendienteMySQL(BaseConArchivos):
    def _aplicar(self, item, filas_select=None):
        cur = CursorFalso(filas=filas_select or [])
        db = mock.Mock()
        db.cursor.return_value = cur
        with mock.patch.object(P, "conectar_mysql", return_value=db):
            r = P._aplicar_pendiente_mysql(item)
        return r, cur, db

    def sqls(self, cur):
        return [s for s, _ in cur.ejecutadas]

    def test_asistencia_nueva_falta_inserta_y_suma_falta(self):
        r, cur, db = self._aplicar({"tipo": "asistencia_upsert",
                                    "payload": {"alumno_id": 7, "fecha": "2026-12-10", "estado": "Falta"}})
        self.assertTrue(r)
        s = self.sqls(cur)
        self.assertTrue(any(x.startswith("INSERT INTO asistencias") for x in s))
        self.assertTrue(any("faltas=faltas+1" in x for x in s))
        db.commit.assert_called_once()
        self.assertTrue(cur.cerrado)

    def test_asistencia_nueva_retardo_suma_retardo(self):
        _, cur, _ = self._aplicar({"tipo": "asistencia_upsert",
                                   "payload": {"alumno_id": 7, "fecha": "2026-12-10", "estado": "Retardo"}})
        self.assertTrue(any("retardos=retardos+1" in x for x in self.sqls(cur)))

    def test_asistencia_nueva_presente_no_toca_contadores(self):
        _, cur, _ = self._aplicar({"tipo": "asistencia_upsert",
                                   "payload": {"alumno_id": 7, "fecha": "2026-12-10", "estado": "Presente"}})
        self.assertFalse(any("UPDATE alumnos" in x for x in self.sqls(cur)))

    def test_cambio_de_falta_a_presente_resta_falta(self):
        _, cur, _ = self._aplicar(
            {"tipo": "asistencia_upsert", "payload": {"alumno_id": 7, "fecha": "2026-12-10", "estado": "Presente"}},
            filas_select=[(99, "Falta")],
        )
        s = self.sqls(cur)
        self.assertTrue(any("GREATEST(faltas-1,0)" in x for x in s))
        self.assertTrue(any(x.startswith("UPDATE asistencias SET estado") for x in s))

    def test_cambio_de_retardo_a_falta_ajusta_ambos(self):
        _, cur, _ = self._aplicar(
            {"tipo": "asistencia_upsert", "payload": {"alumno_id": 7, "fecha": "2026-12-10", "estado": "Falta"}},
            filas_select=[(99, "Retardo")],
        )
        s = self.sqls(cur)
        self.assertTrue(any("GREATEST(retardos-1,0)" in x for x in s))
        self.assertTrue(any("faltas=faltas+1" in x for x in s))

    def test_mismo_estado_no_modifica_nada(self):
        _, cur, _ = self._aplicar(
            {"tipo": "asistencia_upsert", "payload": {"alumno_id": 7, "fecha": "2026-12-10", "estado": "Falta"}},
            filas_select=[(99, "Falta")],
        )
        self.assertFalse(any(x.startswith("UPDATE") for x in self.sqls(cur)))

    def test_incidencia(self):
        r, cur, db = self._aplicar({"tipo": "incidencia", "payload": {
            "alumno_id": "5", "fecha": "2026-12-10T08:00", "tipo": "Otro", "descripcion": "d", "gravedad": "Grave"}})
        self.assertTrue(r)
        sql, params = cur.ejecutadas[0]
        self.assertIn("INSERT INTO incidencias", sql)
        self.assertEqual(params, (5, "2026-12-10", "Otro", "d", "Grave"))
        db.commit.assert_called_once()

    def test_incidencia_valores_por_defecto(self):
        _, cur, _ = self._aplicar({"tipo": "incidencia", "payload": {"alumno_id": 1}})
        _, params = cur.ejecutadas[0]
        self.assertEqual(params[1], date.today().isoformat())
        self.assertEqual(params[4], "Leve")

    def test_mensaje_docente(self):
        r, cur, _ = self._aplicar({"tipo": "mensaje_docente", "payload": {
            "docente": "Ana", "fecha": "2026-12-01", "asunto": "A", "mensaje": "M"}})
        self.assertTrue(r)
        self.assertEqual(cur.ejecutadas[0][1], ("Ana", "2026-12-01", "A", "M"))

    def test_tipo_desconocido_se_descarta_sin_error(self):
        r, cur, _ = self._aplicar({"tipo": "raro", "payload": {}})
        self.assertTrue(r)
        self.assertEqual(cur.ejecutadas, [])


class TestSincronizarPendientes(BaseConArchivos):
    def test_sin_conexion_no_envia_nada(self):
        P.encolar_pendiente("incidencia", {"alumno_id": 1})
        with mock.patch.object(P, "hay_conexion_mysql", return_value=False):
            self.assertEqual(P.sincronizar_pendientes(), (0, 0, 1))

    def test_envia_todo_cuando_hay_conexion(self):
        P.encolar_pendiente("incidencia", {"alumno_id": 1})
        P.encolar_pendiente("mensaje_docente", {})
        with mock.patch.object(P, "hay_conexion_mysql", return_value=True), \
             mock.patch.object(P, "_aplicar_pendiente_mysql", return_value=True) as ap:
            env, err, quedan = P.sincronizar_pendientes()
        self.assertEqual((env, err, quedan), (2, 0, 0))
        self.assertEqual(ap.call_count, 2)

    def test_error_mysql_detiene_y_marca_offline(self):
        P.encolar_pendiente("a", {})
        P.encolar_pendiente("b", {})
        with mock.patch.object(P, "hay_conexion_mysql", return_value=True), \
             mock.patch.object(P, "_aplicar_pendiente_mysql", side_effect=P.MySQLError("x")):
            env, err, quedan = P.sincronizar_pendientes()
        self.assertEqual((env, err, quedan), (0, 1, 2))
        self.assertIs(P._MYSQL_ONLINE, False)
        self.assertEqual(P.listar_pendientes()[0]["intentos"], 1)

    def test_error_inesperado_pasa_a_estado_error_y_continua(self):
        P.encolar_pendiente("a", {})
        P.encolar_pendiente("b", {})
        llamadas = {"n": 0}

        def falla_primero(item):
            llamadas["n"] += 1
            if llamadas["n"] == 1:
                raise ValueError("payload malo")
            return True

        with mock.patch.object(P, "hay_conexion_mysql", return_value=True), \
             mock.patch.object(P, "_aplicar_pendiente_mysql", side_effect=falla_primero):
            env, err, quedan = P.sincronizar_pendientes()
        self.assertEqual((env, err, quedan), (1, 1, 0))

    def test_tras_ocho_intentos_pasa_a_error(self):
        pid = P.encolar_pendiente("a", {})
        con = sqlite3.connect(P.ARCHIVO_LOCAL_DB)
        con.execute("UPDATE pendientes SET intentos=7 WHERE id=?", (pid,))
        con.commit()
        con.close()
        with mock.patch.object(P, "hay_conexion_mysql", return_value=True), \
             mock.patch.object(P, "_aplicar_pendiente_mysql", side_effect=P.MySQLError("x")):
            P.sincronizar_pendientes()
        self.assertEqual(P.contar_pendientes(), 0)  # ya no queda como 'pendiente'

    def test_si_ya_hay_una_sincronizacion_en_curso_no_duplica(self):
        P.encolar_pendiente("a", {})
        self.assertTrue(P._SYNC_LOCK.acquire(blocking=False))
        try:
            self.assertEqual(P.sincronizar_pendientes(), (0, 0, 1))
        finally:
            P._SYNC_LOCK.release()

    def test_respeta_max_items(self):
        for _ in range(5):
            P.encolar_pendiente("a", {})
        with mock.patch.object(P, "hay_conexion_mysql", return_value=True), \
             mock.patch.object(P, "_aplicar_pendiente_mysql", return_value=True):
            env, _, quedan = P.sincronizar_pendientes(max_items=2)
        self.assertEqual((env, quedan), (2, 3))


class TestEstadoRed(BaseConArchivos):
    def test_marcar_mysql_estado(self):
        P.marcar_mysql_estado(True)
        self.assertIs(P._MYSQL_ONLINE, True)
        P.marcar_mysql_estado(0)
        self.assertIs(P._MYSQL_ONLINE, False)

    def test_hay_conexion_usa_cache_si_ya_estaba_online(self):
        P.marcar_mysql_estado(True)
        with mock.patch.object(P, "probar_conexion_mysql") as pr:
            self.assertTrue(P.hay_conexion_mysql())
            pr.assert_not_called()

    def test_hay_conexion_forzar_vuelve_a_probar(self):
        P.marcar_mysql_estado(True)
        with mock.patch.object(P, "probar_conexion_mysql", return_value=(False, "x")) as pr:
            self.assertFalse(P.hay_conexion_mysql(forzar=True))
            pr.assert_called_once()

    def test_hay_conexion_excepcion_es_offline(self):
        with mock.patch.object(P, "probar_conexion_mysql", side_effect=RuntimeError):
            self.assertFalse(P.hay_conexion_mysql())

    def test_texto_online(self):
        self.assertEqual(P.texto_estado_red_amigable(True, 0), ("● Online", "ok"))
        self.assertEqual(P.texto_estado_red_amigable(True, 0, "login"), ("● Online", "ok"))

    def test_texto_online_con_pendientes(self):
        txt, tipo = P.texto_estado_red_amigable(True, 3)
        self.assertEqual(tipo, "ok_pend")
        self.assertIn("3", txt)

    def test_texto_online_con_pendientes_en_login_no_los_muestra(self):
        self.assertEqual(P.texto_estado_red_amigable(True, 3, "login"), ("● Online", "ok"))

    def test_texto_offline(self):
        txt, tipo = P.texto_estado_red_amigable(False, 0)
        self.assertEqual(tipo, "off")
        self.assertIn("Offline", txt)
        self.assertEqual(P.texto_estado_red_amigable(False, 0, "login"), ("● Offline", "off"))

    def test_texto_offline_con_pendientes(self):
        txt, tipo = P.texto_estado_red_amigable(False, 2)
        self.assertEqual(tipo, "off_pend")
        self.assertIn("2", txt)

    def test_texto_estado_desconocido(self):
        self.assertEqual(P.texto_estado_red_amigable(None, 0)[1], "ok" if P._MYSQL_ONLINE else "wait")

    def test_texto_usa_cola_real_si_no_se_indica(self):
        P.encolar_pendiente("a", {})
        txt, tipo = P.texto_estado_red_amigable(True)
        self.assertEqual(tipo, "ok_pend")


# ======================================================================
# 5. LOG, TEXTO Y MIGRACIONES
# ======================================================================
class TestLogYTexto(BaseConArchivos):
    def test_registrar_evento_escribe_linea_con_fecha(self):
        P.registrar_evento_app("Algo pasó")
        txt = Path(P.ARCHIVO_LOG_ERRORES).read_text(encoding="utf-8")
        self.assertRegex(txt, r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] Algo pasó\n$")

    def test_registrar_evento_con_error_y_acumula(self):
        P.registrar_evento_app("uno", ValueError("detalle"))
        P.registrar_evento_app("dos")
        lineas = Path(P.ARCHIVO_LOG_ERRORES).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lineas), 2)
        self.assertTrue(lineas[0].endswith("uno · detalle"))

    def test_registrar_evento_no_lanza_si_no_puede_escribir(self):
        with mock.patch.object(P, "ARCHIVO_LOG_ERRORES", os.path.join(self.dir, "no_existe", "x.log")):
            P.registrar_evento_app("no debe fallar")

    def test_texto_helper(self):
        self.assertEqual(P._texto(None), "")
        self.assertEqual(P._texto(b"caf\xc3\xa9"), "café")
        self.assertEqual(P._texto(bytearray(b"ab")), "ab")
        self.assertEqual(P._texto(12), "12")

    def test_texto_bytes_invalidos_no_revientan(self):
        self.assertIsInstance(P._texto(b"\xff\xfe"), str)


class TestMigraciones(BaseConArchivos):
    def test_sincronizar_conteo_grupos(self):
        cur = mock.Mock()
        cur.fetchall.return_value = [(1, "1° A", 0), (2, "2° A", 5), (3, "3° A", 0)]
        conteos = iter([(10,), (0,), (0,)])
        cur.fetchone.side_effect = lambda: next(conteos)
        P.sincronizar_conteo_grupos(cur)
        updates = [c.args for c in cur.execute.call_args_list if c.args[0].startswith("UPDATE")]
        # 1° A: 10 reales → actualiza; 2° A: 0 reales pero meta 5 → NO pisa; 3° A: 0 y meta 0 → pone 0
        self.assertIn(("UPDATE grupos SET alumnos=%s WHERE id=%s", (10, 1)), updates)
        self.assertIn(("UPDATE grupos SET alumnos=%s WHERE id=%s", (0, 3)), updates)
        self.assertEqual(len(updates), 2)

    def test_migrar_justificantes_agrega_fk_si_no_existe(self):
        cur = CursorFalso(filas_por_consulta={"information_schema": [(0,)]})
        P.migrar_justificantes_a_alumno_id(cur)
        self.assertTrue(any("ADD CONSTRAINT fk_justificante_alumno" in s for s, _ in cur.ejecutadas))

    def test_migrar_justificantes_no_repite_fk(self):
        cur = CursorFalso(filas_por_consulta={"information_schema": [(1,)]})
        P.migrar_justificantes_a_alumno_id(cur)
        self.assertFalse(any("ADD CONSTRAINT" in s for s, _ in cur.ejecutadas))

    def test_migrar_justificantes_registra_error_mysql(self):
        cur = mock.Mock()
        cur.execute.side_effect = P.MySQLError("boom")
        P.migrar_justificantes_a_alumno_id(cur)
        self.assertIn("Migración justificantes", Path(P.ARCHIVO_LOG_ERRORES).read_text(encoding="utf-8"))


# ======================================================================
# 6. GRUPOS, GRADOS Y CICLO ESCOLAR
# ======================================================================
class TestGrupos(unittest.TestCase):
    def test_parsear_grupo(self):
        self.assertEqual(P._parsear_grupo("5° A"), (5, "A"))
        self.assertEqual(P._parsear_grupo("2º"), (2, ""))
        self.assertEqual(P._parsear_grupo("  3°   B  "), (3, "B"))
        self.assertEqual(P._parsear_grupo("Grupo X"), (None, ""))
        self.assertEqual(P._parsear_grupo(None), (None, ""))

    def test_normalizar_a_grado(self):
        self.assertEqual(P._normalizar_a_grado("2° A"), "2°")
        self.assertEqual(P._normalizar_a_grado("2º B"), "2°")
        self.assertEqual(P._normalizar_a_grado("6°"), "6°")

    def test_normalizar_a_grado_fuera_de_rango_o_invalido(self):
        self.assertIsNone(P._normalizar_a_grado("7° A"))
        self.assertIsNone(P._normalizar_a_grado("0°"))
        self.assertIsNone(P._normalizar_a_grado("abc"))
        self.assertIsNone(P._normalizar_a_grado(None))

    def test_normalizar_a_grupo_oficial_variantes(self):
        for entrada, esperado in [
            ("1° A", "1° A"), ("1°", "1° A"), ("1", "1° A"), ("1°A", "1° A"), ("1 A", "1° A"),
            ("3 b", "3° B"), ("4°c", "4° C"), ("6º", "6° A"),
        ]:
            self.assertEqual(P.normalizar_a_grupo_oficial(entrada), esperado, entrada)

    def test_normalizar_a_grupo_oficial_letra_por_defecto(self):
        self.assertEqual(P.normalizar_a_grupo_oficial("2°", letra_default="B"), "2° B")

    def test_normalizar_a_grupo_oficial_invalidos(self):
        for malo in ("", None, "7", "7° A", "abc", "0° A", "°"):
            self.assertIsNone(P.normalizar_a_grupo_oficial(malo), malo)

    def test_componer_grupo_oficial(self):
        self.assertEqual(P.componer_grupo_oficial(3, "B"), "3° B")
        self.assertEqual(P.componer_grupo_oficial("4°", "a"), "4° A")
        self.assertEqual(P.componer_grupo_oficial(2), "2° A")
        self.assertIsNone(P.componer_grupo_oficial(9, "A"))

    def test_etiqueta_grado_pestana(self):
        self.assertEqual(P._etiqueta_grado_pestana("3° A"), "3° A")
        self.assertEqual(P._etiqueta_grado_pestana("3"), "3° A")
        self.assertEqual(P._etiqueta_grado_pestana("Taller"), "Taller")
        self.assertEqual(P._etiqueta_grado_pestana(""), "Grupo")
        self.assertEqual(P._etiqueta_grado_pestana(None), "Grupo")

    def test_todos_los_grupos_oficiales_son_estables(self):
        for g in P.GRUPOS_OFICIALES:
            self.assertEqual(P.normalizar_a_grupo_oficial(g), g)


class TestCicloEscolar(unittest.TestCase):
    def test_ciclo_por_defecto_segun_mes(self):
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2026, 8, 1)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2026, 12, 12)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2027, 1, 15)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2027, 7, 31)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2027, 8, 1)), "2027-2028")

    def test_siguiente_ciclo(self):
        self.assertEqual(P.siguiente_ciclo("2026-2027"), "2027-2028")
        self.assertEqual(P.siguiente_ciclo(" 2030 - 2031 "), "2031-2032")

    def test_siguiente_ciclo_invalido_usa_el_actual(self):
        esperado_fin = int(P.ciclo_escolar_por_defecto().split("-")[1])
        self.assertEqual(P.siguiente_ciclo("basura"), f"{esperado_fin}-{esperado_fin + 1}")

    def test_ciclo_valido(self):
        self.assertTrue(P.ciclo_valido("2026-2027"))
        self.assertTrue(P.ciclo_valido(" 2026-2027 "))
        for malo in ("2026-2028", "2026-2026", "26-27", "2026/2027", "", None, "2027-2026"):
            self.assertFalse(P.ciclo_valido(malo), malo)

    def test_obtener_ciclo_actual(self):
        cur = CursorFalso(filas=[("2025-2026",)])
        self.assertEqual(P.obtener_ciclo_actual(cur), "2025-2026")

    def test_obtener_ciclo_actual_sin_dato_usa_por_defecto(self):
        cur = CursorFalso(filas=[])
        self.assertEqual(P.obtener_ciclo_actual(cur), P.ciclo_escolar_por_defecto())


# ======================================================================
# 7. FECHAS Y PERIODOS
# ======================================================================
class TestFechas(unittest.TestCase):
    def test_rango_semana_es_lunes_a_domingo(self):
        # 2026-12-09 es miércoles
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 12, 9)), ("2026-12-07", "2026-12-13"))

    def test_rango_semana_si_hoy_es_lunes_o_domingo(self):
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 12, 7)), ("2026-12-07", "2026-12-13"))
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 12, 13)), ("2026-12-07", "2026-12-13"))

    def test_rango_semana_cruza_de_anio(self):
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 12, 31)), ("2026-12-28", "2027-01-03"))

    def test_rango_mes(self):
        self.assertEqual(P.obtener_rango_mes_actual(date(2026, 12, 9)), ("2026-12-01", "2026-12-31"))
        self.assertEqual(P.obtener_rango_mes_actual(date(2026, 2, 10)), ("2026-02-01", "2026-02-28"))

    def test_rango_mes_bisiesto(self):
        self.assertEqual(P.obtener_rango_mes_actual(date(2028, 2, 3)), ("2028-02-01", "2028-02-29"))

    def test_dias_habiles_semana_completa(self):
        self.assertEqual(P.contar_dias_habiles("2026-12-07", "2026-12-13", hasta_hoy=False), 5)

    def test_dias_habiles_solo_fin_de_semana(self):
        self.assertEqual(P.contar_dias_habiles("2026-12-12", "2026-12-13", hasta_hoy=False), 0)

    def test_dias_habiles_un_dia(self):
        self.assertEqual(P.contar_dias_habiles("2026-12-09", "2026-12-09", hasta_hoy=False), 1)

    def test_dias_habiles_mes_completo(self):
        # Diciembre 2026: 23 días hábiles
        self.assertEqual(P.contar_dias_habiles("2026-12-01", "2026-12-31", hasta_hoy=False), 23)

    def test_dias_habiles_rango_invertido_o_invalido(self):
        self.assertEqual(P.contar_dias_habiles("2026-12-10", "2026-12-01", hasta_hoy=False), 0)
        self.assertEqual(P.contar_dias_habiles("mal", "2026-12-01"), 0)
        self.assertEqual(P.contar_dias_habiles(None, None), 0)

    def test_dias_habiles_no_cuenta_el_futuro(self):
        hoy = date.today()
        manana = hoy + timedelta(days=400)
        con_tope = P.contar_dias_habiles(hoy.isoformat(), manana.isoformat(), hasta_hoy=True)
        self.assertLessEqual(con_tope, 1)

    def test_dias_habiles_acepta_datetime_en_texto(self):
        self.assertEqual(P.contar_dias_habiles("2026-12-07 08:00:00", "2026-12-11 23:59:59", hasta_hoy=False), 5)

    def test_pct(self):
        self.assertEqual(P._pct(1, 3), 33.3)
        self.assertEqual(P._pct(1, 3, 0), 33.0)
        self.assertEqual(P._pct(5, 5), 100.0)
        self.assertEqual(P._pct(0, 10), 0.0)

    def test_pct_total_cero(self):
        self.assertEqual(P._pct(5, 0), 0.0)
        self.assertEqual(P._pct(5, None), 0.0)


class TestResolverPeriodo(unittest.TestCase):
    REF = date(2026, 12, 9)

    def test_hoy(self):
        f0, f1, et = P.resolver_rango_periodo_reporte("Hoy", ref=self.REF)
        self.assertEqual((f0, f1), ("2026-12-09", "2026-12-09"))
        self.assertIn("09/12/2026", et)

    def test_periodo_por_defecto_es_hoy(self):
        self.assertEqual(P.resolver_rango_periodo_reporte(None, ref=self.REF)[0], "2026-12-09")

    def test_semana(self):
        f0, f1, et = P.resolver_rango_periodo_reporte("Esta semana", ref=self.REF)
        self.assertEqual((f0, f1), ("2026-12-07", "2026-12-13"))
        self.assertIn("Semana", et)

    def test_mes(self):
        f0, f1, et = P.resolver_rango_periodo_reporte("Este mes", ref=self.REF)
        self.assertEqual((f0, f1), ("2026-12-01", "2026-12-31"))
        self.assertEqual(et, "Mes Diciembre 2026")

    def test_rango_personalizado(self):
        f0, f1, et = P.resolver_rango_periodo_reporte("Rango de fechas", "2026-01-01", "2026-01-31", ref=self.REF)
        self.assertEqual((f0, f1), ("2026-01-01", "2026-01-31"))
        self.assertIn("→", et)

    def test_rango_sin_fechas_usa_hoy(self):
        f0, f1, _ = P.resolver_rango_periodo_reporte("Rango de fechas", ref=self.REF)
        self.assertEqual((f0, f1), ("2026-12-09", "2026-12-09"))

    def test_periodo_con_espacios(self):
        self.assertEqual(P.resolver_rango_periodo_reporte("  Hoy ", ref=self.REF)[0], "2026-12-09")


# ======================================================================
# 8. CAMPANAS (SEMÁFORO DE ALERTAS)
# ======================================================================
class TestClasificarCampanas(unittest.TestCase):
    ALUMNOS = [
        (1, "Ana", "1° A", 0, 0),
        (2, "Beto", "1° A", 0, 0),
        (3, "Carla", "1° A", 0, 0),
        (4, "Dani", "1° A", 0, 0),
        (5, "Eva", "1° A", 0, 0),
        (6, "Fer", "1° A", 0, 0),
    ]

    def clasificar(self, sem):
        return P.clasificar_alumnos_campanas(self.ALUMNOS, sem)

    def test_una_falta_es_verde(self):
        r = self.clasificar({1: (0, 1)})
        self.assertEqual([x[0] for x in r["verde"]], [1])
        self.assertEqual((r["amarillo"], r["rojo"]), ([], []))

    def test_dos_faltas_o_dos_retardos_es_amarillo(self):
        r = self.clasificar({1: (0, 2), 2: (2, 0)})
        self.assertEqual(sorted(x[0] for x in r["amarillo"]), [1, 2])

    def test_mas_de_dos_es_rojo(self):
        r = self.clasificar({1: (0, 3), 2: (3, 0), 3: (5, 5)})
        self.assertEqual(sorted(x[0] for x in r["rojo"]), [1, 2, 3])

    def test_un_retardo_solo_no_genera_aviso(self):
        r = self.clasificar({1: (1, 0)})
        self.assertEqual((r["verde"], r["amarillo"], r["rojo"]), ([], [], []))

    def test_alumno_en_una_sola_categoria(self):
        r = self.clasificar({1: (2, 3)})
        self.assertEqual(len(r["rojo"]), 1)
        self.assertEqual((r["verde"], r["amarillo"]), ([], []))

    def test_sin_asistencias(self):
        for sem in (None, {}):
            r = self.clasificar(sem)
            self.assertEqual((r["verde"], r["amarillo"], r["rojo"]), ([], [], []))

    def test_estructura_de_la_fila(self):
        fila = self.clasificar({1: (0, 1)})["verde"][0]
        self.assertEqual(fila[:5], (1, "Ana", "1° A", 0, 1))
        self.assertIn("1 falta", fila[5])

    def test_alumno_sin_registro_en_semana_se_ignora(self):
        r = self.clasificar({99: (0, 3)})
        self.assertEqual(r["rojo"], [])


class TestCampanasVistas(BaseConArchivos):
    LUNES = "2026-12-07"
    LISTA = [(1, "Ana"), (2, "Beto")]

    def test_clave_incluye_alcance(self):
        self.assertEqual(P._clave_campana_vista(self.LUNES, "rojo"), "2026-12-07|rojo|direccion")
        self.assertEqual(P._clave_campana_vista(self.LUNES, "rojo", ["1° A", "2° A"]), "2026-12-07|rojo|1° A,2° A")

    def test_huella_es_estable_sin_importar_el_orden(self):
        self.assertEqual(P._huella_alumnos_campana([(2, "x"), (1, "y")]), P._huella_alumnos_campana([(1, "y"), (2, "x")]))
        self.assertEqual(P._huella_alumnos_campana(self.LISTA), "1,2")
        self.assertEqual(P._huella_alumnos_campana([]), "")

    def test_lista_vacia_cuenta_como_vista(self):
        self.assertTrue(P.campana_ya_vista(self.LUNES, "rojo", []))

    def test_no_vista_hasta_marcarla(self):
        self.assertFalse(P.campana_ya_vista(self.LUNES, "rojo", self.LISTA))
        P.marcar_campana_vista(self.LUNES, "rojo", self.LISTA)
        self.assertTrue(P.campana_ya_vista(self.LUNES, "rojo", self.LISTA))

    def test_si_cambia_la_lista_vuelve_a_ser_nueva(self):
        P.marcar_campana_vista(self.LUNES, "rojo", self.LISTA)
        self.assertFalse(P.campana_ya_vista(self.LUNES, "rojo", self.LISTA + [(3, "Carla")]))

    def test_colores_y_alcances_son_independientes(self):
        P.marcar_campana_vista(self.LUNES, "rojo", self.LISTA)
        self.assertFalse(P.campana_ya_vista(self.LUNES, "verde", self.LISTA))
        self.assertFalse(P.campana_ya_vista(self.LUNES, "rojo", self.LISTA, ["1° A"]))

    def test_marcar_limpia_semanas_viejas(self):
        P.marcar_campana_vista("2026-11-30", "rojo", self.LISTA)
        P.marcar_campana_vista(self.LUNES, "rojo", self.LISTA)
        data = json.loads(Path(P.ARCHIVO_CAMPANAS_VISTAS).read_text(encoding="utf-8"))
        self.assertTrue(all(k.startswith(self.LUNES) for k in data))

    def test_archivo_corrupto_se_trata_como_vacio(self):
        Path(P.ARCHIVO_CAMPANAS_VISTAS).write_text("{roto", encoding="utf-8")
        self.assertEqual(P._cargar_campanas_vistas(), {})
        Path(P.ARCHIVO_CAMPANAS_VISTAS).write_text("[1]", encoding="utf-8")
        self.assertEqual(P._cargar_campanas_vistas(), {})

    def test_conteos_visibles_oculta_las_ya_vistas(self):
        P.marcar_campana_vista(self.LUNES, "rojo", self.LISTA)
        conteos = {"rojo": 2, "amarillo": 1, "verde": 0}
        listas = {"rojo": self.LISTA, "amarillo": [(9, "Z")], "verde": []}
        vis = P._conteos_campanas_visibles(conteos, listas, self.LUNES)
        self.assertEqual(vis["rojo"], 0)      # ya vista
        self.assertEqual(vis["amarillo"], 1)  # nueva
        self.assertEqual(vis["verde"], 0)     # vacía

    def test_conteos_visibles_con_entradas_nulas(self):
        self.assertEqual(P._conteos_campanas_visibles(None, None, self.LUNES), {})
        self.assertEqual(P._conteos_campanas_visibles({"rojo": None}, {}, self.LUNES), {"rojo": 0})


class TestCampanasDescartadas(BaseConArchivos):
    LUNES = "2026-12-07"

    def test_descartar_y_filtrar(self):
        P.descartar_aviso_campana(self.LUNES, "rojo", 2)
        listas = {"rojo": [(1, "A"), (2, "B"), (3, "C")], "verde": [(2, "B")]}
        out = P._filtrar_avisos_descartados(listas, self.LUNES)
        self.assertEqual([x[0] for x in out["rojo"]], [1, 3])
        self.assertEqual([x[0] for x in out["verde"]], [2])  # otro color: no afectado

    def test_descartar_varios_acumula_sin_duplicar(self):
        P.descartar_aviso_campana(self.LUNES, "rojo", 1)
        P.descartar_aviso_campana(self.LUNES, "rojo", 1)
        P.descartar_aviso_campana(self.LUNES, "rojo", 3)
        data = json.loads(Path(P.ARCHIVO_CAMPANAS_DESCARTADAS).read_text(encoding="utf-8"))
        self.assertEqual(data[P._clave_campana_descartes(self.LUNES, "rojo")], ["1", "3"])

    def test_semana_nueva_olvida_descartes_viejos(self):
        P.descartar_aviso_campana("2026-11-30", "rojo", 1)
        P.descartar_aviso_campana(self.LUNES, "rojo", 2)
        data = json.loads(Path(P.ARCHIVO_CAMPANAS_DESCARTADAS).read_text(encoding="utf-8"))
        self.assertTrue(all(k.startswith(self.LUNES) for k in data))

    def test_filtrar_sin_datos(self):
        self.assertEqual(P._filtrar_avisos_descartados(None, self.LUNES), {})
        self.assertEqual(P._filtrar_avisos_descartados({"rojo": None}, self.LUNES), {"rojo": []})

    def test_descartes_por_alcance_de_grupo(self):
        P.descartar_aviso_campana(self.LUNES, "rojo", 1, ["1° A"])
        listas = {"rojo": [(1, "A")]}
        self.assertEqual(len(P._filtrar_avisos_descartados(listas, self.LUNES, ["1° A"])["rojo"]), 0)
        self.assertEqual(len(P._filtrar_avisos_descartados(listas, self.LUNES)["rojo"]), 1)


# ======================================================================
# 9. NOMBRES, ORDEN Y CARGA MASIVA
# ======================================================================
class TestOrdenAlfabetico(unittest.TestCase):
    def test_sin_acentos(self):
        self.assertEqual(P._sin_acentos("Ángel Ñandú Güemes"), "Angel Nandu Guemes")
        self.assertEqual(P._sin_acentos(None), "None")

    def test_clave_apellidos_son_los_dos_ultimos(self):
        self.assertEqual(P.clave_orden_apellido("Camila Ortiz Mendoza"), ("ortiz mendoza", "camila"))

    def test_clave_con_particulas(self):
        self.assertEqual(P.clave_orden_apellido("Juan de la Cruz Pérez"), ("de la cruz perez", "juan"))
        self.assertEqual(P.clave_orden_apellido("Ana del Río Soto"), ("del rio soto", "ana"))

    def test_clave_nombres_cortos_y_vacios(self):
        self.assertEqual(P.clave_orden_apellido("Madonna"), ("madonna", ""))
        self.assertEqual(P.clave_orden_apellido("Ana Pérez"), ("perez", "ana"))
        self.assertEqual(P.clave_orden_apellido(""), ("", ""))
        self.assertEqual(P.clave_orden_apellido(None), ("", ""))

    def test_clave_ignora_acentos_y_mayusculas(self):
        self.assertEqual(P.clave_orden_apellido("Ana ÁLVAREZ Núñez"), P.clave_orden_apellido("ana alvarez nunez"))

    def test_ordenar_por_grupo_y_luego_apellido(self):
        filas = [
            (1, "Luis Zamora Vega", "2° A"),
            (2, "Ana Álvarez Soto", "2° A"),
            (3, "Zoe Pérez Lara", "1° A"),
            (4, "Ema Bravo Ríos", "2° A"),
        ]
        orden = [f[0] for f in P.ordenar_alumnos_por_apellido(filas)]
        self.assertEqual(orden, [3, 2, 4, 1])

    def test_ordenar_no_modifica_la_lista_original(self):
        filas = [(1, "B B B", "1° A"), (2, "A A A", "1° A")]
        copia = list(filas)
        P.ordenar_alumnos_por_apellido(filas)
        self.assertEqual(filas, copia)


class TestNombresDeAlumnos(unittest.TestCase):
    def test_nombre_completo(self):
        self.assertEqual(P.nombre_completo_alumno("Pérez", "López", "Ana María"), "Ana María Pérez López")

    def test_nombre_completo_con_partes_vacias(self):
        self.assertEqual(P.nombre_completo_alumno("Pérez", "", "Ana"), "Ana Pérez")
        self.assertEqual(P.nombre_completo_alumno(None, None, "Ana"), "Ana")
        self.assertEqual(P.nombre_completo_alumno("  ", "  ", "  "), "")

    def test_nombre_completo_recorta_espacios(self):
        self.assertEqual(P.nombre_completo_alumno(" Pérez ", " López ", " Ana "), "Ana Pérez López")

    def test_nombre_completo_tutor(self):
        self.assertEqual(P.nombre_completo_tutor("Gómez", "Ruiz", "Marta"), "Marta Gómez Ruiz")

    def test_normalizar_grado_desde_excel(self):
        for entrada, esperado in [("1", "1°"), ("1°", "1°"), ("3º", "3°"), ("Grado 4", "4°"),
                                  (5, "5°"), (" 6 ", "6°")]:
            self.assertEqual(P.normalizar_grado_desde_excel(entrada), esperado, entrada)

    def test_normalizar_grado_invalido(self):
        for malo in ("", None, "abc", "7", "0"):
            self.assertIsNone(P.normalizar_grado_desde_excel(malo), malo)

    def test_normalizar_letra_grupo(self):
        self.assertEqual(P.normalizar_letra_grupo("a"), "A")
        self.assertEqual(P.normalizar_letra_grupo(" b "), "B")
        self.assertEqual(P.normalizar_letra_grupo("Grupo C"), "G")
        self.assertEqual(P.normalizar_letra_grupo(""), "")
        self.assertEqual(P.normalizar_letra_grupo(None), "")
        self.assertEqual(P.normalizar_letra_grupo("ñ"), "Ñ")


class TestEncabezadoExcel(unittest.TestCase):
    def test_reconoce_encabezado_institucional(self):
        fila = ["Apellido Paterno", "Apellido Materno", "Nombre(s)", "Grado", "Grupo", "x", "y", "z"]
        self.assertTrue(P._es_encabezado_alumnos_excel(fila))

    def test_reconoce_con_acentos_y_mayusculas(self):
        fila = ["APELLIDO PATERNO", "apellido materno", "NOMBRE", "GRADO", "GRUPO"]
        self.assertTrue(P._es_encabezado_alumnos_excel(fila))

    def test_filas_de_datos_no_son_encabezado(self):
        self.assertFalse(P._es_encabezado_alumnos_excel(["AGUILAR", "CAMACHO", "EMILIANO", "1", "A"]))

    def test_filas_incompletas_o_vacias(self):
        self.assertFalse(P._es_encabezado_alumnos_excel([]))
        self.assertFalse(P._es_encabezado_alumnos_excel(None))
        self.assertFalse(P._es_encabezado_alumnos_excel(["Apellido Paterno", "Apellido Materno"]))

    def test_columnas_de_plantilla(self):
        self.assertEqual(len(P.COLUMNAS_ALUMNOS_EXCEL), 8)
        self.assertEqual(len(P.COLUMNAS_ALUMNOS_EXCEL_CSV), 8)
        self.assertTrue(P._es_encabezado_alumnos_excel(P.COLUMNAS_ALUMNOS_EXCEL))
        self.assertTrue(P._es_encabezado_alumnos_excel(P.COLUMNAS_ALUMNOS_EXCEL_CSV))


class TestParsearFilasMasivas(unittest.TestCase):
    ENC = ["Nombre", "Grupo"]

    def test_texto_vacio(self):
        self.assertEqual(P.parsear_filas_masivas("", self.ENC), [])
        self.assertEqual(P.parsear_filas_masivas("  \n  ", self.ENC), [])

    def test_csv_con_comas_sin_encabezado(self):
        self.assertEqual(P.parsear_filas_masivas("Ana,1° A\nLuis,2° A", self.ENC), [["Ana", "1° A"], ["Luis", "2° A"]])

    def test_omite_encabezado_coincidente(self):
        r = P.parsear_filas_masivas("Nombre,Grupo\nAna,1° A", self.ENC)
        self.assertEqual(r, [["Ana", "1° A"]])

    def test_encabezado_sin_importar_mayusculas(self):
        r = P.parsear_filas_masivas("NOMBRE,GRUPO\nAna,1° A", self.ENC)
        self.assertEqual(r, [["Ana", "1° A"]])

    def test_detecta_punto_y_coma(self):
        r = P.parsear_filas_masivas("Ana;1° A\nLuis;2° A", self.ENC)
        self.assertEqual(r, [["Ana", "1° A"], ["Luis", "2° A"]])

    def test_ignora_lineas_vacias_y_recorta_espacios(self):
        r = P.parsear_filas_masivas("  Ana , 1° A \n\n ,\n Luis,2° A\n", self.ENC)
        self.assertEqual(r, [["Ana", "1° A"], ["Luis", "2° A"]])

    def test_quita_marca_ejemplo(self):
        r = P.parsear_filas_masivas("EJEMPLO\nAna,1° A", self.ENC)
        self.assertEqual(r, [["Ana", "1° A"]])

    def test_solo_marca_ejemplo(self):
        self.assertEqual(P.parsear_filas_masivas("ejemplo", self.ENC), [])

    def test_encabezado_institucional_de_alumnos(self):
        txt = ",".join(P.COLUMNAS_ALUMNOS_EXCEL_CSV) + "\nAGUILAR,CAMACHO,EMILIANO,1,A,X,Y,Z"
        r = P.parsear_filas_masivas(txt, ["a", "b"])
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0][0], "AGUILAR")

    def test_respeta_comas_entre_comillas(self):
        r = P.parsear_filas_masivas('"Pérez, Ana",1° A', self.ENC)
        self.assertEqual(r, [["Pérez, Ana", "1° A"]])

    def test_solo_encabezado_devuelve_vacio(self):
        self.assertEqual(P.parsear_filas_masivas("Nombre,Grupo", self.ENC), [])


# ======================================================================
# 10. EXCEL
# ======================================================================
try:
    import openpyxl  # noqa: F401
    HAY_OPENPYXL = True
except ImportError:
    HAY_OPENPYXL = False


@unittest.skipUnless(HAY_OPENPYXL, "openpyxl no está instalado")
class TestExcel(BaseConArchivos):
    def test_plantilla_tiene_seis_hojas_y_encabezados(self):
        ruta = self.ruta("plantilla.xlsx")
        P.guardar_plantilla_alumnos_excel(ruta)
        wb = openpyxl.load_workbook(ruta)
        self.assertEqual(wb.sheetnames, ["1 A", "2 A", "3 A", "4 A", "5 A", "6 A"])
        encabezado = [c.value for c in wb["1 A"][1]]
        self.assertEqual(encabezado, P.COLUMNAS_ALUMNOS_EXCEL)
        self.assertEqual(wb["1 A"]["A2"].value, "AGUILAR")  # ejemplos solo en la hoja 1
        self.assertIsNone(wb["2 A"]["A2"].value)

    def test_plantilla_con_ejemplos_propios(self):
        ruta = self.ruta("p.xlsx")
        P.guardar_plantilla_alumnos_excel(ruta, [["X", "Y", "Z", "1", "A", "T1", "T2", "T3"]])
        wb = openpyxl.load_workbook(ruta)
        self.assertEqual(wb["1 A"]["A2"].value, "X")
        self.assertIsNone(wb["1 A"]["A3"].value)

    def test_leer_filas_excel_omite_encabezados_y_vacias(self):
        ruta = self.ruta("alumnos.xlsx")
        P.guardar_plantilla_alumnos_excel(ruta)
        filas = P.leer_filas_excel_alumnos(ruta)
        self.assertEqual(len(filas), 2)
        self.assertTrue(all(len(f) == 8 for f in filas))
        self.assertEqual(filas[0][:5], ["AGUILAR", "CAMACHO", "EMILIANO", "1", "A"])

    def test_leer_filas_excel_lee_todas_las_hojas(self):
        wb = openpyxl.Workbook()
        wb.active.append(["Ana", "Pérez", "Sol", 1, "A"])
        ws2 = wb.create_sheet("otra")
        ws2.append(["Beto", "Ruiz", "Luz", 2, "A"])
        ws2.append([None, None, None, None, None])   # vacía
        ws2.append(["", "", "", 3, "A"])              # sin nombres
        ruta = self.ruta("m.xlsx")
        wb.save(ruta)
        filas = P.leer_filas_excel_alumnos(ruta)
        self.assertEqual([f[0] for f in filas], ["Ana", "Beto"])
        self.assertEqual(filas[0][3], "1")  # números convertidos a texto

    def test_generar_excel_contenido(self):
        ruta = self.ruta("rep.xlsx")
        P.generar_excel(ruta, "Reporte X", ["Alumno", "Estado"], [["Ana", "Falta"], ["Luis", "Presente"]],
                        subtitulo="Sub", cabecera=[("Docente", "Ana")], hoja="H" * 40)
        wb = openpyxl.load_workbook(ruta)
        ws = wb.active
        self.assertEqual(len(ws.title), 31)  # Excel limita a 31 caracteres
        valores = [c.value for fila in ws.iter_rows() for c in fila if c.value is not None]
        self.assertIn("Reporte X", valores)
        self.assertIn("Sub", valores)
        self.assertIn("Docente: Ana", valores)
        self.assertIn("Ana", valores)
        self.assertIn("Total de registros: 2", valores)

    def test_generar_excel_sin_filas(self):
        ruta = self.ruta("vacio.xlsx")
        P.generar_excel(ruta, "Vacío", ["A", "B"], [])
        ws = openpyxl.load_workbook(ruta).active
        valores = [c.value for fila in ws.iter_rows() for c in fila if c.value is not None]
        self.assertIn("Sin registros para mostrar", valores)
        self.assertIn("Total de registros: 0", valores)

    def test_generar_excel_none_y_filas_cortas(self):
        ruta = self.ruta("c.xlsx")
        P.generar_excel(ruta, "T", ["A", "B", "C"], [[None, "x"]])
        self.assertTrue(os.path.getsize(ruta) > 0)

    def test_exportar_excel_cancelado(self):
        app = types.SimpleNamespace(root=object())
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=""):
            self.assertIsNone(P.exportar_excel(app, "T", ["A"], [["1"]], "base"))

    def test_exportar_excel_agrega_extension_y_pregunta_abrir(self):
        app = types.SimpleNamespace(root=object())
        destino = self.ruta("salida")
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=destino), \
             mock.patch.object(P.messagebox, "askyesno", return_value=False) as pregunta, \
             mock.patch.object(P, "abrir_pdf") as abrir:
            r = P.exportar_excel(app, "T", ["A"], [["1"]], "base")
        self.assertEqual(r, destino + ".xlsx")
        self.assertTrue(os.path.exists(r))
        pregunta.assert_called_once()
        abrir.assert_not_called()

    def test_exportar_excel_abre_si_el_usuario_acepta(self):
        app = types.SimpleNamespace(root=object())
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=self.ruta("a.xlsx")), \
             mock.patch.object(P.messagebox, "askyesno", return_value=True), \
             mock.patch.object(P, "abrir_pdf") as abrir:
            P.exportar_excel(app, "T", ["A"], [["1"]], "base")
        abrir.assert_called_once()

    def test_exportar_excel_error_de_escritura(self):
        app = types.SimpleNamespace(root=object())
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=self.ruta("a.xlsx")), \
             mock.patch.object(P, "generar_excel", side_effect=OSError("disco lleno")), \
             mock.patch.object(P.messagebox, "showerror") as err:
            self.assertIsNone(P.exportar_excel(app, "T", ["A"], [["1"]], "base"))
        err.assert_called_once()


# ======================================================================
# 11. PDF: MEDICIÓN Y PARTIDO DE TEXTO
# ======================================================================
class TestTextoPDF(unittest.TestCase):
    def test_tabla_de_anchos_cubre_ascii_imprimible(self):
        self.assertEqual(len(P._ANCHOS_HELV), 95)  # caracteres 32..126

    def test_ancho_proporcional_al_tamano(self):
        a10 = P._ancho_texto_pdf("Hola", 10)
        a20 = P._ancho_texto_pdf("Hola", 20)
        self.assertAlmostEqual(a20, a10 * 2)

    def test_ancho_texto_vacio_es_cero(self):
        self.assertEqual(P._ancho_texto_pdf("", 10), 0)

    def test_negrita_es_mas_ancha(self):
        self.assertGreater(P._ancho_texto_pdf("Hola", 10, True), P._ancho_texto_pdf("Hola", 10))

    def test_ancho_de_espacio(self):
        self.assertAlmostEqual(P._ancho_texto_pdf(" ", 1000), 278)

    def test_acentos_miden_como_su_letra_base(self):
        self.assertAlmostEqual(P._ancho_texto_pdf("é", 10), P._ancho_texto_pdf("e", 10))
        self.assertAlmostEqual(P._ancho_texto_pdf("Ñ", 10), P._ancho_texto_pdf("N", 10))

    def test_caracter_raro_no_revienta(self):
        self.assertGreater(P._ancho_texto_pdf("🙂", 10), 0)

    def test_partir_texto_corto_queda_en_una_linea(self):
        self.assertEqual(P._partir_texto_pdf("Hola mundo", 10, 500), ["Hola mundo"])

    def test_partir_texto_largo_en_varias_lineas_que_caben(self):
        texto = "palabra " * 40
        lineas = P._partir_texto_pdf(texto, 10, 120)
        self.assertGreater(len(lineas), 1)
        for ln in lineas:
            self.assertLessEqual(P._ancho_texto_pdf(ln, 10), 120.01)
        self.assertEqual(" ".join(lineas).split(), texto.split())

    def test_partir_respeta_saltos_de_linea(self):
        self.assertEqual(P._partir_texto_pdf("uno\ndos", 10, 500), ["uno", "dos"])

    def test_partir_palabra_gigante_se_corta(self):
        lineas = P._partir_texto_pdf("x" * 200, 10, 60)
        self.assertGreater(len(lineas), 1)
        self.assertEqual("".join(lineas), "x" * 200)
        for ln in lineas:
            self.assertLessEqual(P._ancho_texto_pdf(ln, 10), 60.01)

    def test_partir_none_o_vacio(self):
        self.assertEqual(P._partir_texto_pdf(None, 10, 100), [""])
        self.assertEqual(P._partir_texto_pdf("", 10, 100), [""])

    def test_rgb_pdf(self):
        self.assertEqual(P._rgb_pdf("#FF0000"), "1.000 0.000 0.000")
        self.assertEqual(P._rgb_pdf("#000000"), "0.000 0.000 0.000")
        self.assertEqual(P._rgb_pdf("#808080"), "0.502 0.502 0.502")

    def test_rgb_pdf_invalido_es_negro(self):
        for malo in (None, "", "rojo", "#12", "#GGGGGG"):
            self.assertEqual(P._rgb_pdf(malo), "0 0 0", malo)


class TestPdfDoc(BaseConArchivos):
    def test_escapar_texto(self):
        self.assertEqual(P._PdfDoc._esc("a(b)c\\d"), "a\\(b\\)c\\\\d")
        self.assertEqual(P._PdfDoc._esc("●"), "\\267" if False else P._PdfDoc._esc("•"))

    def test_documento_minimo_es_pdf_valido(self):
        d = P._PdfDoc(612, 792)
        d.nueva_pagina()
        d.texto(10, 20, "Hola")
        d.rect(10, 30, 50, 20, relleno="#FF0000", borde="#000000")
        d.linea(0, 0, 10, 10)
        d.texto_der(100, 50, "der")
        d.texto_centro(100, 60, "centro")
        ruta = self.ruta("min.pdf")
        d.guardar(ruta)
        datos = Path(ruta).read_bytes()
        self.assertTrue(datos.startswith(b"%PDF-1.4"))
        self.assertTrue(datos.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"/Count 1", datos)
        self.assertIn(b"startxref", datos)

    def test_xref_apunta_a_los_objetos(self):
        d = P._PdfDoc(612, 792)
        d.nueva_pagina()
        d.texto(10, 20, "x")
        ruta = self.ruta("x.pdf")
        d.guardar(ruta)
        datos = Path(ruta).read_bytes()
        inicio_xref = int(datos.split(b"startxref\n")[1].split(b"\n")[0])
        self.assertTrue(datos[inicio_xref:].startswith(b"xref"))
        lineas = datos[inicio_xref:].split(b"\n")
        offset_obj1 = int(lineas[3].split()[0])
        self.assertTrue(datos[offset_obj1:].startswith(b"1 0 obj"))

    def test_multiples_paginas(self):
        d = P._PdfDoc(612, 792)
        for _ in range(3):
            d.nueva_pagina()
            d.texto(10, 10, "p")
        ruta = self.ruta("3.pdf")
        d.guardar(ruta)
        self.assertIn(b"/Count 3", Path(ruta).read_bytes())


# ======================================================================
# 12. PDF: GENERACIÓN COMPLETA
# ======================================================================
class TestGenerarPDF(BaseConArchivos):
    def leer(self, ruta):
        return Path(ruta).read_bytes()

    def paginas(self, ruta):
        import re
        return int(re.search(rb"/Count (\d+)", self.leer(ruta)).group(1))

    def test_todas_las_plantillas_generan_pdf_valido(self):
        for nombre in P.PLANTILLAS_PDF:
            ruta = self.ruta(f"{nombre}.pdf")
            P.generar_pdf(ruta, f"Doc {nombre}", ["A", "B"], [["1", "2"]], plantilla=nombre)
            datos = self.leer(ruta)
            self.assertTrue(datos.startswith(b"%PDF"), nombre)
            self.assertTrue(datos.rstrip().endswith(b"%%EOF"), nombre)

    def test_plantilla_desconocida_usa_la_general(self):
        ruta = self.ruta("g.pdf")
        P.generar_pdf(ruta, "T", ["A"], [["1"]], plantilla="no_existe")
        self.assertTrue(os.path.exists(ruta))

    def test_plantillas_tienen_color_y_firmas(self):
        for nombre, cfg in P.PLANTILLAS_PDF.items():
            self.assertRegex(cfg["color"], r"^#[0-9A-Fa-f]{6}$", nombre)
            self.assertIsInstance(cfg["firmas"], list, nombre)
            self.assertIn("nota", cfg, nombre)

    def test_pocas_filas_una_pagina(self):
        ruta = self.ruta("1.pdf")
        P.generar_pdf(ruta, "T", ["A", "B"], [[str(i), "x"] for i in range(5)])
        self.assertEqual(self.paginas(ruta), 1)

    def test_muchas_filas_paginan(self):
        ruta = self.ruta("n.pdf")
        P.generar_pdf(ruta, "T", ["A", "B"], [[str(i), "x"] for i in range(200)])
        self.assertGreater(self.paginas(ruta), 2)

    def test_numeracion_de_paginas(self):
        ruta = self.ruta("n.pdf")
        P.generar_pdf(ruta, "T", ["A"], [[str(i)] for i in range(200)])
        n = self.paginas(ruta)
        datos = self.leer(ruta)
        self.assertIn(f"Página 1 de {n}".encode("latin-1"), datos)
        self.assertIn(f"Página {n} de {n}".encode("latin-1"), datos)

    def test_orientacion_automatica(self):
        ruta_v = self.ruta("v.pdf")
        ruta_h = self.ruta("h.pdf")
        P.generar_pdf(ruta_v, "T", ["A", "B"], [["1", "2"]])
        P.generar_pdf(ruta_h, "T", list("ABCDEFGH"), [list("12345678")])
        self.assertIn(b"/MediaBox [0 0 612 792]", self.leer(ruta_v))
        self.assertIn(b"/MediaBox [0 0 792 612]", self.leer(ruta_h))

    def test_orientacion_forzada(self):
        ruta = self.ruta("f.pdf")
        P.generar_pdf(ruta, "T", ["A"], [["1"]], orientacion="horizontal")
        self.assertIn(b"/MediaBox [0 0 792 612]", self.leer(ruta))

    def test_sin_filas_muestra_mensaje(self):
        ruta = self.ruta("e.pdf")
        P.generar_pdf(ruta, "T", ["A", "B"], [])
        self.assertIn(b"Sin registros para mostrar", self.leer(ruta))

    def test_total_de_registros(self):
        ruta = self.ruta("t.pdf")
        P.generar_pdf(ruta, "T", ["A"], [["1"], ["2"], ["3"]])
        self.assertIn(b"Total de registros: 3", self.leer(ruta))

    def test_titulo_subtitulo_y_cabecera_aparecen(self):
        ruta = self.ruta("c.pdf")
        P.generar_pdf(ruta, "Mi título", ["A"], [["1"]], subtitulo="Mi subtítulo",
                      cabecera=[("Docente", "Ana"), ("Grupo", "1° A"), ("Fecha", "hoy")])
        datos = self.leer(ruta)
        for esperado in (b"Mi t\xedtulo", b"Mi subt\xedtulo", b"Docente:", b"Ana", b"Grupo:"):
            self.assertIn(esperado, datos)

    def test_resumen_y_parrafos(self):
        ruta = self.ruta("r.pdf")
        P.generar_pdf(ruta, "T", [], [], plantilla="comunicados",
                      parrafos=["Estimados padres de familia."], resumen=[("Faltas", 3)])
        datos = self.leer(ruta)
        self.assertIn(b"Estimados padres de familia.", datos)
        self.assertIn(b"Faltas: 3", datos)

    def test_firmas_por_defecto_y_personalizadas(self):
        r1, r2 = self.ruta("a.pdf"), self.ruta("b.pdf")
        P.generar_pdf(r1, "T", ["A"], [["1"]], plantilla="asistencia")
        P.generar_pdf(r2, "T", ["A"], [["1"]], plantilla="asistencia", firmas=["Firma especial"])
        self.assertIn(b"Nombre y firma del docente", self.leer(r1))
        self.assertIn(b"Firma especial", self.leer(r2))
        self.assertNotIn(b"Nombre y firma del docente", self.leer(r2))

    def test_sin_firmas(self):
        ruta = self.ruta("sf.pdf")
        P.generar_pdf(ruta, "T", ["A"], [["1"]], plantilla="asistencia", firmas=[])
        self.assertNotIn(b"Nombre y firma", self.leer(ruta))

    def test_emitido_por_en_el_pie(self):
        ruta = self.ruta("e.pdf")
        P.generar_pdf(ruta, "T", ["A"], [["1"]], emitido_por="docente 1")
        self.assertIn(b"Emitido por docente 1", self.leer(ruta))

    def test_valores_none_y_filas_cortas_o_largas(self):
        ruta = self.ruta("n.pdf")
        P.generar_pdf(ruta, "T", ["A", "B", "C"], [[None, "x"], ["1", "2", "3", "4", "5"], []])
        self.assertTrue(os.path.exists(ruta))

    def test_pesos_personalizados(self):
        ruta = self.ruta("p.pdf")
        P.generar_pdf(ruta, "T", ["A", "B"], [["1", "2"]], pesos=[80, 20])
        self.assertTrue(os.path.exists(ruta))

    def test_pesos_de_longitud_incorrecta_se_ignoran(self):
        ruta = self.ruta("p.pdf")
        P.generar_pdf(ruta, "T", ["A", "B"], [["1", "2"]], pesos=[1])
        self.assertTrue(os.path.exists(ruta))

    def test_texto_largo_en_celda_no_rompe(self):
        ruta = self.ruta("l.pdf")
        P.generar_pdf(ruta, "T", ["Nombre", "Notas"], [["Ana", "palabra " * 300]])
        self.assertTrue(os.path.exists(ruta))

    def test_caracteres_especiales_en_espanol(self):
        ruta = self.ruta("es.pdf")
        P.generar_pdf(ruta, "Niño con ñandú (año) \\ 100%", ["Alumno"], [["José Ángel Peña — “comillas”"]])
        self.assertTrue(self.leer(ruta).startswith(b"%PDF"))

    def test_solo_titulo_sin_tabla(self):
        ruta = self.ruta("s.pdf")
        P.generar_pdf(ruta, "Solo título", [], [])
        self.assertEqual(self.paginas(ruta), 1)

    def test_firmas_pasan_a_pagina_nueva_si_no_caben(self):
        # Tabla que llena casi toda la hoja: las firmas no deben quedar cortadas ni perderse
        ruta = self.ruta("lleno.pdf")
        for n in range(20, 60):
            P.generar_pdf(ruta, "T", ["A"], [[str(i)] for i in range(n)], plantilla="incidencias")
            datos = self.leer(ruta)
            self.assertIn(b"Docente que reporta", datos, f"faltan firmas con {n} filas")
            self.assertIn(b"Direcci\xf3n escolar", datos, f"faltan firmas con {n} filas")


class TestAbrirEImprimirPDF(unittest.TestCase):
    def test_abrir_pdf_linux(self):
        with mock.patch.object(P.sys, "platform", "linux"), mock.patch("subprocess.Popen") as po:
            self.assertTrue(P.abrir_pdf("/tmp/x.pdf"))
        self.assertEqual(po.call_args.args[0], ["xdg-open", "/tmp/x.pdf"])

    def test_abrir_pdf_mac(self):
        with mock.patch.object(P.sys, "platform", "darwin"), mock.patch("subprocess.Popen") as po:
            self.assertTrue(P.abrir_pdf("/tmp/x.pdf"))
        self.assertEqual(po.call_args.args[0], ["open", "/tmp/x.pdf"])

    def test_abrir_pdf_windows(self):
        with mock.patch.object(P.sys, "platform", "win32"), \
             mock.patch.object(P.os, "startfile", create=True) as sf:
            self.assertTrue(P.abrir_pdf("C:\\x.pdf"))
        sf.assert_called_once_with("C:\\x.pdf")

    def test_abrir_pdf_error_muestra_mensaje(self):
        with mock.patch.object(P.sys, "platform", "linux"), \
             mock.patch("subprocess.Popen", side_effect=OSError("no hay visor")), \
             mock.patch.object(P.messagebox, "showerror") as err:
            self.assertFalse(P.abrir_pdf("/tmp/x.pdf"))
        err.assert_called_once()

    def test_imprimir_en_windows_usa_verbo_print(self):
        with mock.patch.object(P.sys, "platform", "win32"), \
             mock.patch.object(P.os, "startfile", create=True) as sf:
            self.assertTrue(P.imprimir_pdf("C:\\x.pdf"))
        sf.assert_called_once_with("C:\\x.pdf", "print")

    def test_imprimir_en_windows_si_falla_print_abre_el_archivo(self):
        with mock.patch.object(P.sys, "platform", "win32"), \
             mock.patch.object(P.os, "startfile", create=True, side_effect=[OSError("sin impresora"), None]) as sf:
            self.assertTrue(P.imprimir_pdf("C:\\x.pdf"))
        self.assertEqual(sf.call_count, 2)

    def test_imprimir_en_linux_usa_lp_si_existe(self):
        with mock.patch.object(P.sys, "platform", "linux"), \
             mock.patch.object(P.shutil, "which", return_value="/usr/bin/lp"), \
             mock.patch("subprocess.Popen") as po:
            self.assertTrue(P.imprimir_pdf("/tmp/x.pdf"))
        self.assertEqual(po.call_args.args[0], ["lp", "/tmp/x.pdf"])

    def test_imprimir_en_linux_sin_lp_abre_el_visor(self):
        with mock.patch.object(P.sys, "platform", "linux"), \
             mock.patch.object(P.shutil, "which", return_value=None), \
             mock.patch("subprocess.Popen") as po:
            P.imprimir_pdf("/tmp/x.pdf")
        self.assertEqual(po.call_args.args[0][0], "xdg-open")

    def test_imprimir_error_muestra_mensaje(self):
        with mock.patch.object(P.sys, "platform", "linux"), \
             mock.patch.object(P.shutil, "which", return_value="/usr/bin/lp"), \
             mock.patch("subprocess.Popen", side_effect=OSError("x")), \
             mock.patch.object(P.messagebox, "showerror") as err:
            self.assertFalse(P.imprimir_pdf("/tmp/x.pdf"))
        err.assert_called_once()


class TestExportarOImprimirPDF(BaseConArchivos):
    def app(self):
        return types.SimpleNamespace(root=object(), usuario_login="docente 1")

    def test_exportar_cancelado(self):
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=""):
            self.assertIsNone(P.exportar_o_imprimir_pdf(self.app(), "exportar", "general", "T", ["A"], [["1"]], "b"))

    def test_exportar_guarda_y_agrega_extension(self):
        destino = self.ruta("doc")
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=destino), \
             mock.patch.object(P.messagebox, "askyesno", return_value=False), \
             mock.patch.object(P, "abrir_pdf") as abrir:
            r = P.exportar_o_imprimir_pdf(self.app(), "exportar", "general", "T", ["A"], [["1"]], "b")
        self.assertEqual(r, destino + ".pdf")
        self.assertTrue(Path(r).read_bytes().startswith(b"%PDF"))
        abrir.assert_not_called()

    def test_exportar_abre_si_el_usuario_acepta(self):
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=self.ruta("d.pdf")), \
             mock.patch.object(P.messagebox, "askyesno", return_value=True), \
             mock.patch.object(P, "abrir_pdf") as abrir:
            P.exportar_o_imprimir_pdf(self.app(), "exportar", "general", "T", ["A"], [["1"]], "b")
        abrir.assert_called_once()

    def test_el_nombre_sugerido_lleva_fecha_y_extension_pdf(self):
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value="") as dlg:
            P.exportar_o_imprimir_pdf(self.app(), "exportar", "general", "T", ["A"], [["1"]], "lista")
        self.assertRegex(dlg.call_args.kwargs["initialfile"], r"^lista_\d{4}-\d{2}-\d{2}\.pdf$")
        self.assertEqual(dlg.call_args.kwargs["defaultextension"], ".pdf")

    def test_imprimir_genera_temporal_y_manda_a_imprimir(self):
        with mock.patch.object(P, "imprimir_pdf") as imp:
            ruta = P.exportar_o_imprimir_pdf(self.app(), "imprimir", "general", "T", ["A"], [["1"]], "base_prueba")
        self.addCleanup(lambda: os.path.exists(ruta) and os.remove(ruta))
        imp.assert_called_once_with(ruta)
        self.assertTrue(os.path.basename(ruta).startswith("base_prueba_"))
        self.assertTrue(Path(ruta).read_bytes().startswith(b"%PDF"))

    def test_emitido_por_toma_el_usuario_del_panel(self):
        with mock.patch.object(P, "imprimir_pdf"):
            ruta = P.exportar_o_imprimir_pdf(self.app(), "imprimir", "general", "T", ["A"], [["1"]], "emi")
        self.addCleanup(lambda: os.path.exists(ruta) and os.remove(ruta))
        self.assertIn(b"Emitido por docente 1", Path(ruta).read_bytes())

    def test_error_de_escritura_muestra_mensaje(self):
        with mock.patch.object(P.filedialog, "asksaveasfilename", return_value=self.ruta("x.pdf")), \
             mock.patch.object(P, "generar_pdf", side_effect=OSError("disco lleno")), \
             mock.patch.object(P.messagebox, "showerror") as err:
            self.assertIsNone(P.exportar_o_imprimir_pdf(self.app(), "exportar", "general", "T", ["A"], [["1"]], "b"))
        err.assert_called_once()


class FakeTabla:
    """Imita el Treeview lo justo para datos_desde_tabla."""

    def __init__(self, columnas, filas):
        self._cols = columnas
        self._filas = {f"I{i}": f for i, f in enumerate(filas)}

    def __getitem__(self, clave):
        assert clave == "columns"
        return tuple(self._cols)

    def get_children(self):
        return list(self._filas)

    def item(self, iid, opcion):
        assert opcion == "values"
        return self._filas[iid]


class TestDatosDesdeTabla(unittest.TestCase):
    def test_excluye_columna_id_por_defecto(self):
        t = FakeTabla(("ID", "Alumno", "Estado"), [(1, "Ana", "Falta"), (2, "Luis", "Presente")])
        cols, filas = P.datos_desde_tabla(t)
        self.assertEqual(cols, ["Alumno", "Estado"])
        self.assertEqual(filas, [["Ana", "Falta"], ["Luis", "Presente"]])

    def test_sin_exclusiones(self):
        t = FakeTabla(("ID", "X"), [(1, "a")])
        cols, filas = P.datos_desde_tabla(t, excluir=())
        self.assertEqual(cols, ["ID", "X"])
        self.assertEqual(filas, [["1", "a"]])

    def test_limpia_vinetas_y_marca_nuevo(self):
        t = FakeTabla(("ID", "Estado"), [(1, "● Falta"), (2, "●  Retardo"), (3, "● NUEVO · Mensaje")])
        _, filas = P.datos_desde_tabla(t)
        self.assertEqual([f[0] for f in filas], ["Falta", "Retardo", "Mensaje"])

    def test_tabla_vacia(self):
        cols, filas = P.datos_desde_tabla(FakeTabla(("ID", "A"), []))
        self.assertEqual((cols, filas), (["A"], []))

    def test_filas_mas_cortas_que_las_columnas(self):
        t = FakeTabla(("ID", "A", "B"), [(1, "x")])
        _, filas = P.datos_desde_tabla(t)
        self.assertEqual(filas, [["x", ""]])


class TestAgregarBotonesPDF(unittest.TestCase):
    def test_crea_dos_botones_y_ejecutan_la_accion(self):
        botones = {}
        app = mock.Mock()
        app.PURPLE, app.DARK, app.TEXT_NAV = "#1E3A8A", "#162D4D", "#F8FAFC"

        def boton(padre, texto, cmd, bg, fg):
            botones[texto] = cmd
            return mock.Mock()

        app.boton.side_effect = boton
        tabla = FakeTabla(("ID", "A"), [(1, "x")])
        P.agregar_botones_pdf(app, mock.Mock(), tabla, "general", "Título", "base",
                              subtitulo=lambda: "sub", cabecera=lambda: [("K", "V")])
        self.assertEqual(len(botones), 2)
        with mock.patch.object(P, "exportar_o_imprimir_pdf") as ex:
            botones["📄 Exportar PDF"]()
            botones["🖨 Imprimir"]()
        self.assertEqual([c.args[1] for c in ex.call_args_list], ["exportar", "imprimir"])
        kw = ex.call_args.kwargs
        self.assertEqual(kw["subtitulo"], "sub")
        self.assertEqual(kw["cabecera"], [("K", "V")])
        self.assertEqual(ex.call_args.args[4], ["A"])      # columnas sin ID
        self.assertEqual(ex.call_args.args[5], [["x"]])    # filas


# ======================================================================
# 13. EVIDENCIAS (IMÁGENES DE JUSTIFICANTES)
# ======================================================================
class TestEvidencias(BaseConArchivos):
    def crear(self, nombre, tam=100):
        ruta = self.ruta(nombre)
        Path(ruta).write_bytes(b"\x89PNG" + b"0" * (tam - 4))
        return ruta

    def setUp(self):
        super().setUp()
        p = mock.patch.object(P.messagebox, "showwarning")
        self.aviso = p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(P.messagebox, "showerror")
        self.error = p.start()
        self.addCleanup(p.stop)

    # --- guardar_evidencia_imagen
    def test_guardar_sin_ruta_devuelve_vacio(self):
        self.assertEqual(P.guardar_evidencia_imagen(""), "")
        self.assertEqual(P.guardar_evidencia_imagen(None), "")

    def test_guardar_archivo_inexistente(self):
        self.assertIsNone(P.guardar_evidencia_imagen(self.ruta("no.png")))
        self.aviso.assert_called_once()

    def test_guardar_formato_no_permitido(self):
        ruta = self.crear("doc.pdf")
        self.assertIsNone(P.guardar_evidencia_imagen(ruta))
        self.assertIn("PNG o JPG", self.aviso.call_args.args[1])

    def test_guardar_demasiado_pesada(self):
        ruta = self.crear("grande.png", P.MAX_EVIDENCIA_BYTES + 1)
        self.assertIsNone(P.guardar_evidencia_imagen(ruta))
        self.assertIn("2 MB", self.aviso.call_args.args[1])

    def test_guardar_exactamente_en_el_limite_se_acepta(self):
        ruta = self.crear("limite.png", P.MAX_EVIDENCIA_BYTES)
        self.assertTrue(P.guardar_evidencia_imagen(ruta))

    def test_guardar_copia_al_directorio_de_evidencias(self):
        ruta = self.crear("mi foto.JPG", 500)
        destino = P.guardar_evidencia_imagen(ruta)
        self.assertTrue(os.path.exists(destino))
        self.assertTrue(destino.startswith(P.EVIDENCIAS_DIR))
        self.assertNotIn(" ", os.path.basename(destino))
        self.assertEqual(Path(destino).read_bytes(), Path(ruta).read_bytes())

    def test_guardar_error_al_copiar(self):
        ruta = self.crear("a.png")
        with mock.patch.object(P.shutil, "copy2", side_effect=OSError("sin permiso")):
            self.assertIsNone(P.guardar_evidencia_imagen(ruta))
        self.error.assert_called_once()

    # --- leer_evidencia_imagen
    def test_leer_sin_ruta(self):
        self.assertEqual(P.leer_evidencia_imagen(""), ("", None))

    def test_leer_devuelve_nombre_y_bytes(self):
        ruta = self.crear("foto uno.png", 300)
        nombre, datos = P.leer_evidencia_imagen(ruta)
        self.assertTrue(nombre.endswith("foto_uno.png"))
        self.assertEqual(datos, Path(ruta).read_bytes())

    def test_leer_valida_igual_que_guardar(self):
        self.assertIsNone(P.leer_evidencia_imagen(self.ruta("no.png")))
        self.assertIsNone(P.leer_evidencia_imagen(self.crear("x.gif")))
        self.assertIsNone(P.leer_evidencia_imagen(self.crear("big.jpg", P.MAX_EVIDENCIA_BYTES + 1)))
        self.assertEqual(self.aviso.call_count, 3)

    def test_leer_extension_jpeg_y_mayusculas(self):
        self.assertIsNotNone(P.leer_evidencia_imagen(self.crear("A.JPEG")))

    def test_leer_error_de_lectura(self):
        ruta = self.crear("a.png")
        with mock.patch("builtins.open", side_effect=OSError("x")):
            self.assertIsNone(P.leer_evidencia_imagen(ruta))
        self.error.assert_called_once()

    # --- ruta_evidencia_para_ver
    def test_ver_desde_blob_de_mysql(self):
        cur = CursorFalso(filas=[(b"IMG", "foto.png")])
        db = mock.Mock()
        db.cursor.return_value = cur
        with mock.patch.object(P, "conectar_mysql", return_value=db):
            ruta = P.ruta_evidencia_para_ver(42)
        self.addCleanup(lambda: os.path.exists(ruta) and os.remove(ruta))
        self.assertTrue(os.path.basename(ruta).startswith("42_"))
        self.assertEqual(Path(ruta).read_bytes(), b"IMG")

    def test_ver_sin_blob_usa_ruta_local_si_existe(self):
        local = self.crear("vieja.png")
        cur = CursorFalso(filas=[(None, None)])
        db = mock.Mock()
        db.cursor.return_value = cur
        with mock.patch.object(P, "conectar_mysql", return_value=db):
            self.assertEqual(P.ruta_evidencia_para_ver(1, local), local)

    def test_ver_sin_nada_devuelve_vacio(self):
        cur = CursorFalso(filas=[])
        db = mock.Mock()
        db.cursor.return_value = cur
        with mock.patch.object(P, "conectar_mysql", return_value=db):
            self.assertEqual(P.ruta_evidencia_para_ver(1, "/no/existe.png"), "")

    def test_ver_con_mysql_caido_usa_ruta_local(self):
        local = self.crear("vieja.png")
        with mock.patch.object(P, "conectar_mysql", side_effect=P.MySQLError("x")):
            self.assertEqual(P.ruta_evidencia_para_ver(1, local), local)

    def test_ver_no_permite_escapar_de_la_carpeta_temporal(self):
        cur = CursorFalso(filas=[(b"X", "../../../etc/malo.png")])
        db = mock.Mock()
        db.cursor.return_value = cur
        with mock.patch.object(P, "conectar_mysql", return_value=db):
            ruta = P.ruta_evidencia_para_ver(7)
        self.addCleanup(lambda: os.path.exists(ruta) and os.remove(ruta))
        self.assertEqual(os.path.basename(os.path.dirname(ruta)), "paec_evidencias")


# ======================================================================
# 14. ÚLTIMO USUARIO RECORDADO
# ======================================================================
class TestUltimoUsuario(BaseConArchivos):
    def test_sin_archivo_devuelve_vacio(self):
        self.assertEqual(P.cargar_ultimo_usuario(), "")

    def test_guardar_y_cargar(self):
        P.guardar_ultimo_usuario("  docente 1 ", True)
        self.assertEqual(P.cargar_ultimo_usuario(), "docente 1")

    def test_no_recordar_borra_el_archivo(self):
        P.guardar_ultimo_usuario("docente 1", True)
        P.guardar_ultimo_usuario("docente 1", False)
        self.assertEqual(P.cargar_ultimo_usuario(), "")
        self.assertFalse(os.path.exists(P._ruta_ultimo_usuario()))

    def test_no_recordar_sin_archivo_no_falla(self):
        P.guardar_ultimo_usuario("x", False)

    def test_nunca_guarda_contrasenas(self):
        P.guardar_ultimo_usuario("docente 1", True)
        self.assertEqual(Path(P._ruta_ultimo_usuario()).read_text(encoding="utf-8"), "docente 1")


# ======================================================================
# 15. MÉTODOS DE LOS PANELES (sin abrir ventanas)
# ======================================================================
class FechaFalsa(date):
    """date.today() controlable."""
    _hoy = date(2026, 12, 9)  # miércoles

    @classmethod
    def today(cls):
        return cls._hoy


def panel_docente_sin_gui(**atributos):
    """Instancia PanelDocente sin ejecutar __init__ (que abriría la interfaz)."""
    panel = object.__new__(P.PanelDocente)
    panel.docente_nombre = "Ana López"
    panel.usuario_login = "docente 1"
    panel.grupos = ["1° A"]
    for k, v in atributos.items():
        setattr(panel, k, v)
    return panel


class TestPanelDocenteSinGUI(BaseConArchivos):
    def preparar_fecha(self, hoy):
        FechaFalsa._hoy = hoy
        p = mock.patch.object(P, "date", FechaFalsa)
        p.start()
        self.addCleanup(p.stop)

    def conectar_falso(self, panel):
        cur = CursorFalso()
        db = mock.Mock()
        db.cursor.return_value = cur
        panel.conectar = mock.Mock(return_value=db)
        return db, cur

    def test_cabecera_docente(self):
        self.preparar_fecha(date(2026, 12, 9))
        cab = dict(panel_docente_sin_gui()._cab_docente())
        self.assertEqual(cab["Docente"], "Ana López")
        self.assertEqual(cab["Grupo"], "1° A")
        self.assertEqual(cab["Usuario"], "docente 1")
        self.assertEqual(cab["Fecha de emisión"], "09/12/2026")

    def test_cabecera_sin_grupo(self):
        cab = dict(panel_docente_sin_gui(grupos=[])._cab_docente())
        self.assertEqual(cab["Grupo"], "Sin grupo")

    def test_subtitulo_docente(self):
        s = panel_docente_sin_gui()._sub_docente("Alumnos inscritos")
        self.assertEqual(s, "Alumnos inscritos · Grupo 1° A · Docente Ana López")

    def test_autoasistencia_entre_semana_inserta_presentes(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui()
        db, cur = self.conectar_falso(panel)
        panel._autoregistrar_asistencia_hoy()
        sql, params = cur.ejecutadas[0]
        self.assertIn("INSERT IGNORE INTO asistencias", sql)
        self.assertIn("'Presente'", sql)
        self.assertEqual(params, ("2026-12-09", "1° A"))
        db.commit.assert_called_once()
        self.assertEqual(panel._auto_asist_fecha, "2026-12-09")

    def test_autoasistencia_varios_grupos(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui(grupos=["1° A", "2° A"])
        _, cur = self.conectar_falso(panel)
        panel._autoregistrar_asistencia_hoy()
        sql, params = cur.ejecutadas[0]
        self.assertIn("IN (%s,%s)", sql)
        self.assertEqual(params, ("2026-12-09", "1° A", "2° A"))

    def test_autoasistencia_no_corre_en_fin_de_semana(self):
        for dia in (date(2026, 12, 12), date(2026, 12, 13)):  # sábado y domingo
            self.preparar_fecha(dia)
            panel = panel_docente_sin_gui()
            self.conectar_falso(panel)
            panel._autoregistrar_asistencia_hoy()
            panel.conectar.assert_not_called()

    def test_autoasistencia_solo_una_vez_por_dia(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui()
        self.conectar_falso(panel)
        panel._autoregistrar_asistencia_hoy()
        panel._autoregistrar_asistencia_hoy()
        self.assertEqual(panel.conectar.call_count, 1)

    def test_autoasistencia_se_repite_al_cambiar_de_dia(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui()
        self.conectar_falso(panel)
        panel._autoregistrar_asistencia_hoy()
        FechaFalsa._hoy = date(2026, 12, 10)
        panel._autoregistrar_asistencia_hoy()
        self.assertEqual(panel.conectar.call_count, 2)

    def test_autoasistencia_sin_grupos_no_hace_nada(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui(grupos=[])
        self.conectar_falso(panel)
        panel._autoregistrar_asistencia_hoy()
        panel.conectar.assert_not_called()

    def test_autoasistencia_error_mysql_se_registra_y_reintenta_despues(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui()
        panel.conectar = mock.Mock(side_effect=P.MySQLError("caído"))
        panel._autoregistrar_asistencia_hoy()  # no debe lanzar
        self.assertIsNone(getattr(panel, "_auto_asist_fecha", None))  # reintentará
        self.assertIn("autoregistrar", Path(P.ARCHIVO_LOG_ERRORES).read_text(encoding="utf-8"))

    def test_autoasistencia_cierra_la_conexion(self):
        self.preparar_fecha(date(2026, 12, 9))
        panel = panel_docente_sin_gui()
        db, cur = self.conectar_falso(panel)
        panel._autoregistrar_asistencia_hoy()
        self.assertTrue(cur.cerrado)
        db.close.assert_called_once()


class TestColumnasResponsivas(unittest.TestCase):
    """_columnas_para decide cuántas tarjetas caben según el ancho disponible."""

    def panel(self, ancho):
        p = object.__new__(P.PanelDocente)
        p._ancho_area_contenido = lambda: ancho
        return p

    def test_mas_ancho_mas_columnas(self):
        self.assertEqual(self.panel(1200)._columnas_para(min_celda=240, max_cols=4), 4)
        self.assertEqual(self.panel(500)._columnas_para(min_celda=240, max_cols=4), 2)

    def test_siempre_al_menos_una_columna(self):
        self.assertEqual(self.panel(50)._columnas_para(min_celda=240, max_cols=4), 1)

    def test_no_pasa_del_maximo(self):
        self.assertEqual(self.panel(5000)._columnas_para(min_celda=100, max_cols=3), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)