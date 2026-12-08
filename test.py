"""
Pruebas unitarias de proyecto.py (Primaria Nezahualcóyotl).

Cómo ejecutarlas (con test_proyecto.py en la MISMA carpeta que proyecto.py):

    python -m unittest test_proyecto -v

o simplemente:

    python test_proyecto.py

Importante:
  * NO necesitan MySQL encendido: la base de datos se simula con una clase falsa
    que, además, comprueba que cada %s de una consulta tenga su parámetro.
  * NO abren ventanas: solo se prueban funciones de lógica (no la interfaz).
  * Si tkinter o mysql-connector no estuvieran instalados, se sustituyen por
    objetos de mentira para poder correr las pruebas igualmente.
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock


# ======================================================================
# Carga del módulo bajo prueba
# ======================================================================
def _instalar_stubs_si_faltan():
    try:
        import tkinter  # noqa: F401
        import tkinter.ttk, tkinter.messagebox, tkinter.filedialog, tkinter.colorchooser  # noqa: F401,E401
    except ImportError:
        for nombre in ("tkinter", "tkinter.ttk", "tkinter.messagebox", "tkinter.filedialog", "tkinter.colorchooser"):
            sys.modules[nombre] = mock.MagicMock()
        for sub in ("ttk", "messagebox", "filedialog", "colorchooser"):
            setattr(sys.modules["tkinter"], sub, sys.modules["tkinter." + sub])

    try:
        import mysql.connector  # noqa: F401
        import mysql.connector.conversion  # noqa: F401
    except ImportError:
        class ErrorMySQL(Exception):
            pass

        class ErrorIntegridad(ErrorMySQL):
            pass

        class ConversorBase:
            def __init__(self, *a, **k):
                pass

        mysql = types.ModuleType("mysql")
        conector = types.ModuleType("mysql.connector")
        conversion = types.ModuleType("mysql.connector.conversion")
        conector.Error = ErrorMySQL
        conector.IntegrityError = ErrorIntegridad
        conector.connect = mock.MagicMock()
        conversion.MySQLConverter = ConversorBase
        mysql.connector = conector
        sys.modules.update({"mysql": mysql, "mysql.connector": conector, "mysql.connector.conversion": conversion})


def _cargar_proyecto():
    _instalar_stubs_si_faltan()
    ruta = Path(__file__).resolve().with_name("proyecto.py")
    if not ruta.exists():
        raise FileNotFoundError(f"No encuentro {ruta}. Pon test_proyecto.py junto a proyecto.py.")
    spec = importlib.util.spec_from_file_location("proyecto_bajo_prueba", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo, ruta


P, RUTA_PROYECTO = _cargar_proyecto()


# ======================================================================
# Base de datos falsa
# ======================================================================
class CursorFalso:
    def __init__(self, bd):
        self.bd = bd
        self.rowcount = 0
        self.lastrowid = 7
        self._filas = []

    @staticmethod
    def _verificar_marcadores(sql, params):
        marcadores = sql.count("%s")
        recibidos = len(params) if params is not None else 0
        assert marcadores == recibidos, f"{marcadores} marcador(es) %s pero {recibidos} parámetro(s) en: {sql[:140]}"

    def execute(self, sql, params=None):
        self._verificar_marcadores(sql, params)
        limpio = " ".join(sql.split())
        self.bd.registro.append((limpio, params))
        for fragmento, excepcion in self.bd.fallas:
            if fragmento in limpio:
                raise excepcion
        self._filas = list(self.bd.responder(limpio, params))
        self.rowcount = next((n for pref, n in self.bd.rowcounts.items() if limpio.startswith(pref)), 1)

    def executemany(self, sql, secuencia):
        secuencia = list(secuencia)
        if secuencia:
            self._verificar_marcadores(sql, secuencia[0])
        self.bd.registro.append((" ".join(sql.split()), secuencia))
        self.rowcount = len(secuencia)

    def fetchone(self):
        return self._filas.pop(0) if self._filas else None

    def fetchall(self):
        filas, self._filas = self._filas, []
        return filas

    def close(self):
        pass


class BaseFalsa:
    """Conexión MySQL simulada. Registra todo en .registro como (sql, parámetros)."""

    def __init__(self):
        self.registro = []
        self.commits = 0
        self.rollbacks = 0
        self.por_grupo = [("1° A", 30), ("5° A", 28), ("6° A", 25)]
        self.grupos = ["1° A", "2° A", "3° A", "4° A", "5° A", "6° A"]
        self.conteo = 3
        self.ciclo = None  # valor guardado en config_sistema (None = no existe)
        self.tipos_columna = {}  # tabla -> tipo de la columna fecha (si falta: no existe)
        self.fechas_malas = {}  # tabla -> cuántas fechas inválidas
        self.fk_existe = False
        self.rowcounts = {}  # prefijo SQL -> rowcount
        self.fallas = []  # [(fragmento_sql, excepción)]
        self.respuestas = {}  # fragmento_sql -> filas

    def responder(self, sql, params):
        for fragmento, filas in self.respuestas.items():
            if fragmento in sql:
                return filas
        if sql.startswith("SELECT grupo, COUNT(*) FROM alumnos GROUP BY grupo"):
            return self.por_grupo
        if sql.startswith("SELECT grupo FROM grupos"):
            return [(g,) for g in self.grupos]
        if "FROM config_sistema" in sql:
            return [(self.ciclo,)] if self.ciclo else []
        if "information_schema.COLUMNS" in sql:
            tipo = self.tipos_columna.get(params[1])
            return [(tipo,)] if tipo else []
        if "information_schema.TABLE_CONSTRAINTS" in sql:
            return [(1 if self.fk_existe else 0,)]
        if sql.startswith("SELECT COUNT(*) FROM `"):
            tabla = sql.split("`")[1]
            return [(self.fechas_malas.get(tabla, 0),)] if "REGEXP" in sql else [(self.conteo,)]
        if sql.startswith("SELECT COUNT(*) FROM"):
            return [(self.conteo,)]
        return []

    def cursor(self):
        return CursorFalso(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass

    # utilidades para las aserciones
    def sentencias(self):
        return [s for s, _p in self.registro]

    def buscar(self, prefijo):
        return [(s, p) for s, p in self.registro if s.startswith(prefijo)]


class PruebaConBD(unittest.TestCase):
    """Base para pruebas que necesitan una BD simulada."""

    def setUp(self):
        self.bd = BaseFalsa()
        parche = mock.patch.object(P, "conectar_mysql", lambda incluir_bd=True: self.bd)
        parche.start()
        self.addCleanup(parche.stop)
        log = mock.patch.object(P, "registrar_evento_app")
        self.log = log.start()
        self.addCleanup(log.stop)


# ======================================================================
# 1. Utilidades generales
# ======================================================================
class PruebasPuertoYContrasenas(unittest.TestCase):
    def test_puerto_valido(self):
        self.assertEqual(P._puerto_valido("3307"), 3307)
        self.assertEqual(P._puerto_valido(3306), 3306)
        self.assertEqual(P._puerto_valido(1), 1)
        self.assertEqual(P._puerto_valido(65535), 65535)

    def test_puerto_invalido_usa_el_defecto(self):
        for malo in (0, -5, 65536, 70000, "abc", "", None, 3.5e10):
            with self.subTest(valor=malo):
                self.assertEqual(P._puerto_valido(malo), 3306)
        self.assertEqual(P._puerto_valido("x", defecto=1234), 1234)

    def test_hash_conocido_de_sha256(self):
        self.assertEqual(P.hash_password("1234"), "03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4")

    def test_hash_de_vacio_o_none_no_falla(self):
        self.assertEqual(P.hash_password(""), P.hash_password(None))
        self.assertEqual(len(P.hash_password("abc")), 64)

    def test_verificar_password_con_hash(self):
        guardado = P.hash_password("secreto")
        self.assertTrue(P.verificar_password("secreto", guardado))
        self.assertTrue(P.verificar_password("secreto", guardado.upper()))
        self.assertFalse(P.verificar_password("otra", guardado))

    def test_verificar_password_texto_plano_legado(self):
        self.assertTrue(P.verificar_password("1234", "1234"))
        self.assertFalse(P.verificar_password("1235", "1234"))

    def test_cadena_de_64_caracteres_no_hex_se_trata_como_texto_plano(self):
        guardado = "z" * 64
        self.assertTrue(P.verificar_password(guardado, guardado))

    def test_verificar_password_rechaza_vacios(self):
        self.assertFalse(P.verificar_password("", "1234"))
        self.assertFalse(P.verificar_password("1234", ""))
        self.assertFalse(P.verificar_password(None, "1234"))
        self.assertFalse(P.verificar_password("1234", None))


class PruebasColores(unittest.TestCase):
    def test_color_claro_o_oscuro(self):
        self.assertEqual(P._color_claro_o_oscuro("#FFFFFF"), "oscuro")  # fondo claro -> texto oscuro
        self.assertEqual(P._color_claro_o_oscuro("#000000"), "claro")
        self.assertEqual(P._color_claro_o_oscuro("#0B192C"), "claro")

    def test_color_invalido_devuelve_oscuro(self):
        for malo in (None, 123, "", "FFFFFF", "#FFF", "#GGGGGG", "#1234567"):
            with self.subTest(valor=malo):
                self.assertEqual(P._color_claro_o_oscuro(malo), "oscuro")

    def test_texto_legible_sobre(self):
        self.assertEqual(P.texto_legible_sobre("#FFFFFF"), "#0F172A")
        self.assertEqual(P.texto_legible_sobre("#000000"), "#F8FAFC")
        self.assertEqual(P.texto_legible_sobre("#000000", "#111111", "#222222"), "#111111")

    def test_azul_claro_menu_devuelve_hex_valido(self):
        for nivel in ("acento", "suave"):
            self.assertRegex(P.azul_claro_menu("#0B192C", nivel), r"^#[0-9A-F]{6}$")

    def test_azul_claro_menu_niveles_distintos(self):
        self.assertNotEqual(P.azul_claro_menu("#0B192C", "acento"), P.azul_claro_menu("#0B192C", "suave"))

    def test_azul_claro_menu_entrada_invalida(self):
        for malo in (None, "zz", "#GGGGGG"):
            with self.subTest(valor=malo):
                self.assertEqual(P.azul_claro_menu(malo), "#BFDBFE")

    def test_paleta_base_claro_y_oscuro(self):
        self.assertEqual(P.paleta_base_para(None, False), P.TEMAS["claro"])
        self.assertEqual(P.paleta_base_para(None, True), P.TEMAS["oscuro"])

    def test_paleta_base_devuelve_copia(self):
        paleta = P.paleta_base_para(None, False)
        paleta["BG"] = "#123456"
        self.assertNotEqual(P.TEMAS["claro"]["BG"], "#123456")

    def test_paleta_personalizada_oscura_usa_base_oscura(self):
        paleta = P.paleta_base_para({"WHITE": "#0F1E36"}, modo_oscuro=False)
        self.assertEqual(paleta["WHITE"], "#0F1E36")
        self.assertEqual(paleta["BG"], P.TEMAS["oscuro"]["BG"])

    def test_paleta_personalizada_clara_usa_base_clara(self):
        paleta = P.paleta_base_para({"WHITE": "#FFFFFF"}, modo_oscuro=True)
        self.assertEqual(paleta["BG"], P.TEMAS["claro"]["BG"])

    def test_paleta_inicial_para_login(self):
        oscura = {"WHITE": "#0F1E36"}
        clara = {"WHITE": "#FFFFFF"}
        # Al iniciar sesión se arranca en modo claro: una paleta guardada OSCURA se ignora.
        self.assertIsNone(P.paleta_inicial_para_login(oscura))
        self.assertIs(P.paleta_inicial_para_login(clara), clara)
        self.assertIsNone(P.paleta_inicial_para_login(None))
        self.assertIsNone(P.paleta_inicial_para_login("no es dict"))

    def test_todas_las_paletas_tienen_colores_hex_validos(self):
        for nombre, paleta in P.PALETAS_USUARIO.items():
            for clave, valor in paleta.items():
                with self.subTest(paleta=nombre, color=clave):
                    self.assertRegex(valor, r"^#[0-9A-Fa-f]{6}$")

    def test_todas_las_paletas_completan_las_claves_del_tema(self):
        claves = set(P.TEMAS["claro"])
        for nombre, paleta in P.PALETAS_USUARIO.items():
            with self.subTest(paleta=nombre):
                self.assertTrue(claves <= set(P.paleta_base_para(paleta)))

    def test_temas_claro_y_oscuro_tienen_las_mismas_claves(self):
        self.assertEqual(set(P.TEMAS["claro"]), set(P.TEMAS["oscuro"]))


class PruebasOrdenAlfabetico(unittest.TestCase):
    def test_sin_acentos(self):
        self.assertEqual(P._sin_acentos("Sofía Núñez Ñandú"), "Sofia Nunez Nandu")

    def test_clave_orden_dos_apellidos(self):
        self.assertEqual(P.clave_orden_apellido("Camila Ortiz Mendoza"), ("ortiz mendoza", "camila"))

    def test_clave_orden_con_particulas(self):
        self.assertEqual(P.clave_orden_apellido("Juan De la Cruz Pérez"), ("de la cruz perez", "juan"))
        self.assertEqual(P.clave_orden_apellido("María José del Valle Soto"), ("del valle soto", "maria jose"))

    def test_clave_orden_nombres_cortos_y_vacios(self):
        self.assertEqual(P.clave_orden_apellido("Ana López"), ("lopez", "ana"))
        self.assertEqual(P.clave_orden_apellido("Anabel"), ("anabel", ""))
        self.assertEqual(P.clave_orden_apellido(""), ("", ""))
        self.assertEqual(P.clave_orden_apellido(None), ("", ""))

    def test_ordenar_por_grupo_y_luego_apellido(self):
        filas = [
            (1, "Zoe Álvarez Pérez", "2° A"),
            (2, "Ana Zúñiga Ríos", "2° A"),
            (3, "Luis Ramírez Díaz", "1° A"),
        ]
        self.assertEqual([f[0] for f in P.ordenar_alumnos_por_apellido(filas)], [3, 1, 2])

    def test_ordenar_no_modifica_la_lista_original(self):
        filas = [(2, "B B B", "1° A"), (1, "A A A", "1° A")]
        copia = list(filas)
        P.ordenar_alumnos_por_apellido(filas)
        self.assertEqual(filas, copia)


class PruebasCargaMasivaYCampanas(unittest.TestCase):
    def test_parsear_con_comas_y_encabezado(self):
        filas = P.parsear_filas_masivas("alumno,motivo\nAna,Gripa\nLuis,Cita médica\n", ["alumno", "motivo"])
        self.assertEqual(filas, [["Ana", "Gripa"], ["Luis", "Cita médica"]])

    def test_parsear_con_punto_y_coma(self):
        self.assertEqual(P.parsear_filas_masivas("Ana;Gripa;2026-01-02", ["alumno", "motivo"]), [["Ana", "Gripa", "2026-01-02"]])

    def test_encabezado_sin_importar_mayusculas(self):
        self.assertEqual(P.parsear_filas_masivas("ALUMNO,MOTIVO\nAna,Gripa", ["alumno", "motivo"]), [["Ana", "Gripa"]])

    def test_encabezado_parcial_se_omite(self):
        texto = "Alumno, Motivo, Fecha\nAna,Gripa,2026-01-02"
        self.assertEqual(P.parsear_filas_masivas(texto, ["alumno", "motivo", "fecha", "estado"]), [["Ana", "Gripa", "2026-01-02"]])

    def test_sin_encabezado_conserva_todas_las_filas(self):
        self.assertEqual(len(P.parsear_filas_masivas("Ana,Gripa\nLuis,Fiebre", ["alumno", "motivo"])), 2)

    def test_ignora_lineas_vacias_y_espacios(self):
        self.assertEqual(P.parsear_filas_masivas("\n  Ana , Gripa  \n\n,,\n", ["alumno", "motivo"]), [["Ana", "Gripa"]])

    def test_texto_vacio_o_solo_encabezado(self):
        self.assertEqual(P.parsear_filas_masivas("", ["a", "b"]), [])
        self.assertEqual(P.parsear_filas_masivas("   \n  ", ["a", "b"]), [])
        self.assertEqual(P.parsear_filas_masivas("a,b", ["a", "b"]), [])

    def test_rango_de_semana(self):
        # Sábado 5-dic-2026 -> semana del lunes 30-nov al domingo 6-dic
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 12, 5)), ("2026-11-30", "2026-12-06"))
        # Un lunes es el inicio de su propia semana; un domingo, el final
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 11, 30)), ("2026-11-30", "2026-12-06"))
        self.assertEqual(P.obtener_rango_semana_actual(date(2026, 12, 6)), ("2026-11-30", "2026-12-06"))

    def test_rango_de_semana_sin_argumento_devuelve_texto_iso(self):
        lunes, domingo = P.obtener_rango_semana_actual()
        self.assertRegex(lunes, r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual((date.fromisoformat(domingo) - date.fromisoformat(lunes)).days, 6)
        self.assertEqual(date.fromisoformat(lunes).weekday(), 0)

    def test_clasificacion_de_campanas(self):
        alumnos = [
            (1, "Uno", "A", 0, 0),
            (2, "Dos", "A", 0, 0),
            (3, "Tres", "A", 0, 0),
            (4, "Cuatro", "A", 0, 0),
            (5, "Cinco", "A", 0, 0),
            (6, "Seis", "A", 0, 0),
            (7, "Siete", "A", 0, 0),
        ]
        semana = {1: (0, 1), 2: (0, 2), 3: (2, 0), 4: (0, 3), 5: (3, 0), 6: (3, 2), 7: (0, 0)}
        r = P.clasificar_alumnos_campanas(alumnos, semana)
        self.assertEqual([f[0] for f in r["verde"]], [1])
        self.assertEqual([f[0] for f in r["amarillo"]], [2, 3])
        self.assertEqual([f[0] for f in r["rojo"]], [4, 5, 6])

    def test_clasificacion_sin_datos_de_la_semana(self):
        r = P.clasificar_alumnos_campanas([(1, "Uno", "A", 5, 5)], None)
        self.assertEqual(r, {"verde": [], "amarillo": [], "rojo": []})

    def test_retardos_amarillo_con_una_falta_no_es_verde(self):
        r = P.clasificar_alumnos_campanas([(1, "Uno", "A", 0, 0)], {1: (2, 1)})
        self.assertEqual(len(r["amarillo"]), 1)
        self.assertEqual(r["verde"], [])


class PruebasDatosIniciales(unittest.TestCase):
    def test_los_grupos_de_los_alumnos_existen(self):
        grupos = {g[0] for g in P.GRUPOS_INICIALES}
        for alumno in P.ALUMNOS_INICIALES:
            with self.subTest(alumno=alumno[0]):
                self.assertIn(alumno[1], grupos)

    def test_alumnos_iniciales_no_se_repiten_en_el_mismo_grupo(self):
        pares = [(a[0], a[1]) for a in P.ALUMNOS_INICIALES]
        self.assertEqual(len(pares), len(set(pares)))

    def test_telefonos_de_10_digitos(self):
        for alumno in P.ALUMNOS_INICIALES:
            with self.subTest(alumno=alumno[0]):
                self.assertRegex(alumno[5], r"^\d{10}$")

    def test_contadores_no_negativos(self):
        for alumno in P.ALUMNOS_INICIALES:
            self.assertGreaterEqual(alumno[2], 0)
            self.assertGreaterEqual(alumno[3], 0)

    def test_grupos_iniciales_con_formato_de_grado(self):
        for grupo, _docente, _n in P.GRUPOS_INICIALES:
            with self.subTest(grupo=grupo):
                self.assertIsNotNone(P._parsear_grupo(grupo)[0])


# ======================================================================
# 2. Acceso de docentes
# ======================================================================
class PruebasAccesoDocente(unittest.TestCase):
    def _cursor(self, filas):
        cur = mock.MagicMock()
        cur.fetchall.return_value = filas
        return cur

    def setUp(self):
        self.filas = [
            ("docente 1", "Sofía Hernández", "1° A", P.hash_password("1234")),
            ("maria.lopez", "María López", "2° A", "clave-vieja"),  # texto plano legado
        ]

    def test_acceso_correcto(self):
        self.assertEqual(
            P.validar_acceso_docente(self._cursor(self.filas), "docente 1", "1234"),
            ("Sofía Hernández", "1° A", "docente 1"),
        )

    def test_usuario_ignora_mayusculas_y_espacios_extra(self):
        self.assertIsNotNone(P.validar_acceso_docente(self._cursor(self.filas), "  DOCENTE    1 ", "1234"))

    def test_contrasena_con_espacios_en_los_extremos(self):
        self.assertIsNotNone(P.validar_acceso_docente(self._cursor(self.filas), "docente 1", " 1234 "))

    def test_contrasena_incorrecta(self):
        self.assertIsNone(P.validar_acceso_docente(self._cursor(self.filas), "docente 1", "9999"))

    def test_usuario_inexistente(self):
        self.assertIsNone(P.validar_acceso_docente(self._cursor(self.filas), "nadie", "1234"))

    def test_contrasena_de_otro_docente_no_sirve(self):
        self.assertIsNone(P.validar_acceso_docente(self._cursor(self.filas), "maria.lopez", "1234"))

    def test_acceso_con_contrasena_en_texto_plano_legado(self):
        self.assertEqual(P.validar_acceso_docente(self._cursor(self.filas), "maria.lopez", "clave-vieja")[0], "María López")

    def test_vacios_no_consultan_la_base(self):
        cur = self._cursor(self.filas)
        for usuario, clave in (("", "1234"), ("docente 1", ""), (None, None), ("  ", "  ")):
            with self.subTest(usuario=usuario, clave=clave):
                self.assertIsNone(P.validar_acceso_docente(cur, usuario, clave))
        cur.execute.assert_not_called()

    def test_error_de_mysql_devuelve_none(self):
        cur = mock.MagicMock()
        cur.execute.side_effect = P.MySQLError("sin conexión")
        self.assertIsNone(P.validar_acceso_docente(cur, "docente 1", "1234"))


# ======================================================================
# 3. Configuración, archivos y conexión
# ======================================================================
class PruebasConfiguracion(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.carpeta, ignore_errors=True))
        self.ruta_config = os.path.join(self.carpeta, "config_bd.json")
        parche = mock.patch.object(P, "ARCHIVO_CONFIG_BD", self.ruta_config)
        parche.start()
        self.addCleanup(parche.stop)
        copia = dict(P.MYSQL_CONFIG)
        self.addCleanup(lambda: (P.MYSQL_CONFIG.clear(), P.MYSQL_CONFIG.update(copia)))

    def test_config_inexistente_devuelve_dict_vacio(self):
        self.assertEqual(P._leer_config_bd_archivo(), {})

    def test_config_con_json_invalido_devuelve_dict_vacio(self):
        Path(self.ruta_config).write_text("{no es json", encoding="utf-8")
        self.assertEqual(P._leer_config_bd_archivo(), {})

    def test_config_que_no_es_diccionario_devuelve_dict_vacio(self):
        Path(self.ruta_config).write_text("[1, 2, 3]", encoding="utf-8")
        self.assertEqual(P._leer_config_bd_archivo(), {})

    def test_guardar_config_limpia_valores_y_actualiza_memoria(self):
        P.guardar_config_bd("  192.168.1.5 ", "3307", " escuela ", "clave")
        guardado = json.loads(Path(self.ruta_config).read_text(encoding="utf-8"))
        self.assertEqual(guardado, {"host": "192.168.1.5", "port": 3307, "user": "escuela", "password": "clave"})
        self.assertEqual(P.MYSQL_CONFIG["host"], "192.168.1.5")
        self.assertEqual(P.MYSQL_CONFIG["port"], 3307)
        self.assertEqual(P.MYSQL_CONFIG["user"], "escuela")
        self.assertEqual(P.MYSQL_CONFIG["password"], "clave")

    def test_guardar_config_con_valores_vacios_usa_defectos(self):
        P.guardar_config_bd("", "puerto-malo", "", "")
        guardado = json.loads(Path(self.ruta_config).read_text(encoding="utf-8"))
        self.assertEqual((guardado["host"], guardado["port"], guardado["user"]), ("localhost", 3306, "root"))

    def test_config_guardada_se_puede_volver_a_leer(self):
        P.guardar_config_bd("servidor", 3306, "root", "")
        self.assertEqual(P._leer_config_bd_archivo()["host"], "servidor")

    def test_probar_conexion_exitosa(self):
        with mock.patch.object(P.mysql.connector, "connect", return_value=mock.MagicMock()) as conectar:
            ok, mensaje = P.probar_conexion_mysql("miservidor", 3307, "root", "x")
        self.assertTrue(ok)
        self.assertIn("miservidor:3307", mensaje)
        self.assertNotIn("database", conectar.call_args.kwargs)

    def test_probar_conexion_fallida(self):
        with mock.patch.object(P.mysql.connector, "connect", side_effect=P.MySQLError("rechazada")):
            ok, mensaje = P.probar_conexion_mysql("miservidor", 3306, "root", "")
        self.assertFalse(ok)
        self.assertIn("rechazada", mensaje)

    def test_ip_local_tiene_formato_de_ip(self):
        self.assertRegex(P.obtener_ip_local(), r"^\d{1,3}(\.\d{1,3}){3}$")


class PruebasArchivosDeUsuario(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.carpeta, ignore_errors=True))
        parche = mock.patch.object(P, "BASE_DIR", self.carpeta)
        parche.start()
        self.addCleanup(parche.stop)

    def test_sin_archivo_no_hay_ultimo_usuario(self):
        self.assertEqual(P.cargar_ultimo_usuario(), "")

    def test_recordar_usuario(self):
        P.guardar_ultimo_usuario("  docente 1  ", True)
        self.assertEqual(P.cargar_ultimo_usuario(), "docente 1")

    def test_no_recordar_borra_el_archivo(self):
        P.guardar_ultimo_usuario("docente 1", True)
        P.guardar_ultimo_usuario("docente 1", False)
        self.assertEqual(P.cargar_ultimo_usuario(), "")
        self.assertFalse(os.path.exists(os.path.join(self.carpeta, "ultimo_usuario.txt")))

    def test_no_recordar_sin_archivo_no_falla(self):
        P.guardar_ultimo_usuario("x", False)

    def test_nunca_se_guarda_la_contrasena(self):
        P.guardar_ultimo_usuario("docente 1", True)
        contenido = Path(self.carpeta, "ultimo_usuario.txt").read_text(encoding="utf-8")
        self.assertEqual(contenido, "docente 1")

    def test_registrar_evento_escribe_en_el_log(self):
        ruta = os.path.join(self.carpeta, "registro.log")
        with mock.patch.object(P, "ARCHIVO_LOG_ERRORES", ruta):
            P.registrar_evento_app("Algo pasó", ValueError("detalle"))
            P.registrar_evento_app("Otro aviso")
        lineas = Path(ruta).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lineas), 2)
        self.assertRegex(lineas[0], r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] Algo pasó · detalle$")
        self.assertTrue(lineas[1].endswith("Otro aviso"))

    def test_registrar_evento_en_ruta_imposible_no_lanza_error(self):
        with mock.patch.object(P, "ARCHIVO_LOG_ERRORES", os.path.join(self.carpeta, "no_existe", "x.log")):
            P.registrar_evento_app("no debe fallar")


class PruebasUtilidadesDeBD(unittest.TestCase):
    def test_cerrar_conexion_tolera_errores_y_none(self):
        db, cur = mock.MagicMock(), mock.MagicMock()
        cur.close.side_effect = RuntimeError("x")
        db.close.side_effect = RuntimeError("y")
        P.cerrar_conexion(db, cur)
        P.cerrar_conexion(None, None)
        P.cerrar_conexion(db)

    def test_cerrar_conexion_cierra_cursor_y_conexion(self):
        db, cur = mock.MagicMock(), mock.MagicMock()
        P.cerrar_conexion(db, cur)
        cur.close.assert_called_once()
        db.close.assert_called_once()

    def test_ejecutar_script_ejecuta_cada_sentencia(self):
        cur = mock.MagicMock()
        P._ejecutar_script_mysql(cur, "A;\n  B ;\n ; C")
        self.assertEqual([c.args[0] for c in cur.execute.call_args_list], ["A", "B", "C"])

    def test_sincronizar_conteo_grupos(self):
        bd = BaseFalsa()
        bd.respuestas = {"SELECT id, grupo, alumnos FROM grupos": [(1, "1° A", 31), (2, "2° A", 0), (3, "3° B", 10)]}
        reales = {"1° A": 0, "2° A": 0, "3° B": 5}
        cur = bd.cursor()
        original = bd.responder

        def responder(sql, params):
            if sql.startswith("SELECT COUNT(*) FROM alumnos WHERE grupo"):
                return [(reales[params[0]],)]
            return original(sql, params)

        bd.responder = responder
        P.sincronizar_conteo_grupos(cur)
        actualizaciones = {p[1]: p[0] for s, p in bd.buscar("UPDATE grupos SET alumnos")}
        # 1° A: sin alumnos reales pero con meta -> se conserva la meta (no se actualiza)
        self.assertNotIn(1, actualizaciones)
        # 2° A: sin meta y sin alumnos -> queda en 0
        self.assertEqual(actualizaciones[2], 0)
        # 3° B: tiene alumnos reales -> se actualiza al conteo real
        self.assertEqual(actualizaciones[3], 5)


# ======================================================================
# 4. Conversor de fechas
# ======================================================================
class PruebasConvertidorFechas(unittest.TestCase):
    def setUp(self):
        self.c = P._ConvertidorFechaTexto()

    def test_date_se_entrega_como_texto_iso(self):
        self.assertEqual(self.c._DATE_to_python(b"2026-12-05"), "2026-12-05")
        self.assertEqual(self.c._DATE_to_python(bytearray(b"2026-01-31")), "2026-01-31")
        self.assertEqual(self.c._DATE_to_python("2026-03-04"), "2026-03-04")

    def test_none_y_fecha_cero(self):
        self.assertIsNone(self.c._DATE_to_python(None))
        self.assertIsNone(self.c._DATE_to_python(b"0000-00-00"))

    def test_newdate_usa_el_mismo_comportamiento(self):
        self.assertEqual(self.c._NEWDATE_to_python(b"2026-12-05"), "2026-12-05")

    def test_to_python_real_del_conector_usa_el_convertidor(self):
        """Prueba el despacho REAL del conector (no solo el método suelto): una columna DATE
        debe llegar como texto. Se omite si mysql-connector no está instalado (stub)."""
        try:
            from mysql.connector.constants import FieldType
            vtype = ("fecha", FieldType.DATE, None, None, None, None, True, 0)
        except Exception:
            self.skipTest("mysql-connector no está instalado")
        self.assertEqual(self.c.to_python(vtype, b"2026-12-05"), "2026-12-05")
        self.assertIsNone(self.c.to_python(vtype, b"0000-00-00"))

    def test_la_configuracion_usa_el_convertidor(self):
        self.assertIs(P.MYSQL_CONFIG["converter_class"], P._ConvertidorFechaTexto)
        self.assertTrue(P.MYSQL_CONFIG["use_pure"])


# ======================================================================
# 5. Creación de la base y migraciones
# ======================================================================
class PruebasInicializacion(PruebaConBD):
    def setUp(self):
        super().setUp()
        self.bd.respuestas = {
            "SELECT grupo, docente FROM grupos ORDER BY id ASC": [("1° A", "Sofía Hernández"), ("2° A", "María López")],
            "SELECT COUNT(*) FROM alumnos": [(0,)],
        }
        carpeta = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(carpeta, ignore_errors=True))
        for parche in (
            mock.patch.object(P, "EVIDENCIAS_DIR", os.path.join(carpeta, "evidencias")),
            mock.patch.object(P, "messagebox"),
        ):
            self.msg = parche.start() if parche.attribute == "messagebox" else (parche.start() and None)
            self.addCleanup(parche.stop)

    def _ejecutar(self):
        P.inicializar_base_datos_principal()

    def test_crea_todas_las_tablas(self):
        self._ejecutar()
        tablas = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", " ".join(self.bd.sentencias())))
        esperadas = {
            "metricas", "grupos", "docentes", "alumnos", "asistencias", "justificantes", "seguimientos",
            "incidencias", "eventos", "comunicados", "bitacora", "mensajes_docente", "preferencias_usuario",
            "config_sistema", "ciclos_escolares", "historial_alumnos", "historial_asistencias",
            "historial_incidencias", "historial_seguimientos", "historial_justificantes",
            "horario_franjas", "horario_clases", "alertas_asistencia", "lecturas_docente",
        }
        self.assertEqual(esperadas - tablas, set())

    def test_las_fechas_se_crean_como_date(self):
        self._ejecutar()
        sql = " ".join(self.bd.sentencias())
        self.assertNotRegex(sql, r"\bfecha VARCHAR")
        self.assertGreaterEqual(len(re.findall(r"\bfecha DATE NOT NULL", sql)), 12)

    def test_agrega_alumno_id_a_justificantes(self):
        self._ejecutar()
        self.assertIn("ALTER TABLE justificantes ADD COLUMN alumno_id INT NULL", self.bd.sentencias())

    def test_docentes_iniciales_se_guardan_con_hash(self):
        self._ejecutar()
        insertados = self.bd.buscar("INSERT IGNORE INTO docentes")
        self.assertEqual(len(insertados), 2)
        for _sql, (usuario, _nombre, _grupo, clave) in insertados:
            self.assertEqual(clave, P.hash_password("1234"))
            self.assertNotEqual(clave, "1234")
        self.assertEqual([p[0] for _s, p in insertados], ["docente 1", "docente 2"])

    def test_inserta_alumnos_de_ejemplo_si_la_tabla_esta_vacia(self):
        self._ejecutar()
        inserciones = [r for r in self.bd.registro if r[0].startswith("INSERT INTO alumnos")]
        self.assertEqual(len(inserciones), 1)
        self.assertEqual(len(inserciones[0][1]), len(P.ALUMNOS_INICIALES))

    def test_no_duplica_alumnos_si_ya_hay_datos(self):
        self.bd.respuestas["SELECT COUNT(*) FROM alumnos"] = [(50,)]
        self._ejecutar()
        self.assertEqual([r for r in self.bd.registro if r[0].startswith("INSERT INTO alumnos")], [])

    def test_hace_commit_y_no_muestra_errores(self):
        self._ejecutar()
        self.assertGreaterEqual(self.bd.commits, 1)
        P.messagebox.showerror.assert_not_called()

    def test_error_de_mysql_se_muestra_al_usuario(self):
        self.bd.fallas = [("CREATE DATABASE", P.MySQLError("sin permiso"))]
        self._ejecutar()
        P.messagebox.showerror.assert_called_once()

    def test_es_idempotente(self):
        self._ejecutar()
        self._ejecutar()
        P.messagebox.showerror.assert_not_called()


class PruebasMigracionFechas(PruebaConBD):
    TABLAS = [t for t, _c in P.COLUMNAS_FECHA_A_DATE]

    def _cursor(self):
        return self.bd.cursor()

    def _alters(self):
        return [s for s in self.bd.sentencias() if s.startswith("ALTER TABLE")]

    def test_convierte_todas_las_columnas_varchar_validas(self):
        self.bd.tipos_columna = {t: "varchar" for t in self.TABLAS}
        P.migrar_fechas_a_date(self._cursor())
        self.assertEqual(len(self._alters()), 8)
        for alter in self._alters():
            self.assertIn("MODIFY COLUMN `fecha` DATE NOT NULL", alter)

    def test_no_toca_columnas_que_ya_son_date(self):
        self.bd.tipos_columna = {t: "date" for t in self.TABLAS}
        P.migrar_fechas_a_date(self._cursor())
        self.assertEqual(self._alters(), [])

    def test_omite_la_tabla_con_fechas_invalidas_y_lo_registra(self):
        self.bd.tipos_columna = {t: "varchar" for t in self.TABLAS}
        self.bd.fechas_malas = {"eventos": 2}
        P.migrar_fechas_a_date(self._cursor())
        convertidas = " ".join(self._alters())
        self.assertNotIn("`eventos`", convertidas)
        self.assertEqual(len(self._alters()), 7)
        self.assertTrue(any("eventos.fecha" in c.args[0] for c in self.log.call_args_list))

    def test_si_las_columnas_no_existen_no_hace_nada(self):
        P.migrar_fechas_a_date(self._cursor())
        self.assertEqual(self._alters(), [])

    def test_un_error_de_mysql_se_registra_y_no_se_propaga(self):
        self.bd.tipos_columna = {t: "varchar" for t in self.TABLAS}
        self.bd.fallas = [("ALTER TABLE", P.MySQLError("fallo"))]
        P.migrar_fechas_a_date(self._cursor())
        self.log.assert_called()

    def test_es_idempotente_la_segunda_vez_no_hace_nada(self):
        self.bd.tipos_columna = {t: "varchar" for t in self.TABLAS}
        P.migrar_fechas_a_date(self._cursor())
        self.bd.tipos_columna = {t: "date" for t in self.TABLAS}
        self.bd.registro.clear()
        P.migrar_fechas_a_date(self._cursor())
        self.assertEqual(self._alters(), [])


class PruebasMigracionJustificantes(PruebaConBD):
    def test_vincula_por_nombre_y_grupo_y_luego_solo_por_nombre(self):
        P.migrar_justificantes_a_alumno_id(self.bd.cursor())
        updates = self.bd.buscar("UPDATE justificantes j")
        self.assertEqual(len(updates), 2)
        self.assertIn("a.grupo = j.grupo", updates[0][0])
        self.assertIn("HAVING COUNT(*) = 1", updates[1][0])
        for sql, _p in updates:
            self.assertIn("j.alumno_id IS NULL", sql)

    def test_agrega_la_llave_foranea_si_no_existe(self):
        self.bd.fk_existe = False
        P.migrar_justificantes_a_alumno_id(self.bd.cursor())
        alters = self.bd.buscar("ALTER TABLE justificantes ADD CONSTRAINT fk_justificante_alumno")
        self.assertEqual(len(alters), 1)
        self.assertIn("ON DELETE SET NULL", alters[0][0])

    def test_no_repite_la_llave_foranea(self):
        self.bd.fk_existe = True
        P.migrar_justificantes_a_alumno_id(self.bd.cursor())
        self.assertEqual(self.bd.buscar("ALTER TABLE"), [])

    def test_error_se_registra_sin_propagarse(self):
        self.bd.fallas = [("UPDATE justificantes", P.MySQLError("collation"))]
        P.migrar_justificantes_a_alumno_id(self.bd.cursor())
        self.log.assert_called_once()


# ======================================================================
# 6. Ciclo escolar
# ======================================================================
class PruebasCiclosYGrupos(unittest.TestCase):
    def test_parsear_grupo(self):
        self.assertEqual(P._parsear_grupo("5° A"), (5, "A"))
        self.assertEqual(P._parsear_grupo("6°B"), (6, "B"))
        self.assertEqual(P._parsear_grupo("  2 °  C  "), (2, "C"))
        self.assertEqual(P._parsear_grupo("3°"), (3, ""))

    def test_parsear_grupo_acepta_ordinal_masculino(self):
        # Mucha gente escribe "5º A" (ordinal) en lugar de "5° A" (grados).
        self.assertEqual(P._parsear_grupo("5º A"), (5, "A"))
        self.assertEqual(P._parsear_grupo("6ºB"), (6, "B"))

    def test_parsear_grupo_sin_formato(self):
        for raro in ("Kinder", "", None, "A 5°", "°A"):
            with self.subTest(valor=raro):
                self.assertEqual(P._parsear_grupo(raro), (None, ""))

    def test_ciclo_por_defecto_segun_el_mes(self):
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2026, 8, 1)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2026, 12, 5)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2027, 1, 15)), "2026-2027")
        self.assertEqual(P.ciclo_escolar_por_defecto(date(2026, 7, 31)), "2025-2026")

    def test_siguiente_ciclo(self):
        self.assertEqual(P.siguiente_ciclo("2025-2026"), "2026-2027")
        self.assertEqual(P.siguiente_ciclo(" 2025 - 2026 "), "2026-2027")

    def test_siguiente_ciclo_con_texto_invalido_usa_el_actual(self):
        resultado = P.siguiente_ciclo("basura")
        self.assertTrue(P.ciclo_valido(resultado))

    def test_ciclo_valido(self):
        self.assertTrue(P.ciclo_valido("2026-2027"))
        self.assertTrue(P.ciclo_valido(" 2026-2027 "))
        for malo in ("2026-2028", "2027-2026", "26-27", "2026/2027", "", None, "2026-2027-2028"):
            with self.subTest(valor=malo):
                self.assertFalse(P.ciclo_valido(malo))


class PruebasCicloActual(PruebaConBD):
    def test_lee_el_ciclo_guardado(self):
        self.bd.ciclo = "2025-2026"
        self.assertEqual(P.obtener_ciclo_actual(self.bd.cursor()), "2025-2026")

    def test_sin_ciclo_guardado_usa_el_calculado(self):
        self.bd.ciclo = None
        self.assertEqual(P.obtener_ciclo_actual(self.bd.cursor()), P.ciclo_escolar_por_defecto())

    def test_si_la_tabla_falla_usa_el_calculado(self):
        self.bd.fallas = [("config_sistema", P.MySQLError("no existe"))]
        self.assertEqual(P.obtener_ciclo_actual(self.bd.cursor()), P.ciclo_escolar_por_defecto())


class PruebasVistaPreviaCierre(PruebaConBD):
    def test_plan_normal(self):
        plan = P.vista_previa_cierre_ciclo(self.bd.cursor())
        self.assertEqual(plan["total_alumnos"], 83)
        self.assertEqual(plan["egresan"], [("6° A", 25)])
        self.assertEqual([(o, d, n) for _g, o, d, n in plan["promover"]], [("5° A", "6° A", 28), ("1° A", "2° A", 30)])
        self.assertEqual(plan["sin_destino"], [])
        self.assertEqual(plan["sin_grado"], [])

    def test_promueve_del_grado_mas_alto_al_mas_bajo(self):
        self.bd.por_grupo = [("1° A", 1), ("3° A", 1), ("2° A", 1), ("5° A", 1), ("4° A", 1)]
        plan = P.vista_previa_cierre_ciclo(self.bd.cursor())
        self.assertEqual([g for g, _o, _d, _n in plan["promover"]], [5, 4, 3, 2, 1])

    def test_detecta_grupos_destino_que_faltan(self):
        self.bd.grupos = ["1° A", "5° A", "6° A"]
        plan = P.vista_previa_cierre_ciclo(self.bd.cursor())
        self.assertEqual(plan["sin_destino"], [("1° A", "2° A", 30)])
        self.assertEqual([o for _g, o, _d, _n in plan["promover"]], ["5° A"])

    def test_grupos_sin_formato_no_se_mueven(self):
        self.bd.por_grupo = [("Taller", 10), ("1° A", 5)]
        plan = P.vista_previa_cierre_ciclo(self.bd.cursor())
        self.assertEqual(plan["sin_grado"], [("Taller", 10)])

    def test_destino_se_compara_sin_importar_mayusculas(self):
        self.bd.por_grupo = [("1° a", 3)]
        self.bd.grupos = ["2° A"]
        self.assertEqual(P.vista_previa_cierre_ciclo(self.bd.cursor())["sin_destino"], [])

    def test_conteos_de_registros_a_archivar(self):
        self.bd.conteo = 9
        conteos = P.vista_previa_cierre_ciclo(self.bd.cursor())["conteos"]
        self.assertEqual(set(conteos), {"asistencias", "incidencias", "seguimientos", "justificantes", "alertas"})
        self.assertTrue(all(v == 9 for v in conteos.values()))

    def test_no_modifica_nada(self):
        P.vista_previa_cierre_ciclo(self.bd.cursor())
        for sql in self.bd.sentencias():
            self.assertTrue(sql.startswith("SELECT"), sql)


class PruebasEjecutarCierre(PruebaConBD):
    def setUp(self):
        super().setUp()
        self.bd.ciclo = "2025-2026"
        self.bd.rowcounts = {"UPDATE alumnos SET grupo": 2, "DELETE FROM alumnos": 3}

    def _indice(self, prefijo):
        return next(i for i, s in enumerate(self.bd.sentencias()) if s.startswith(prefijo))

    def test_resultado_con_promocion(self):
        r = P.ejecutar_cierre_ciclo("2026-2027", promover=True)
        self.assertEqual((r["ciclo_cerrado"], r["nuevo_ciclo"]), ("2025-2026", "2026-2027"))
        self.assertEqual(r["promovidos"], 4)  # 2 grupos x 2
        self.assertEqual(r["egresados"], 3)
        self.assertEqual(set(r["archivados"]), {"alumnos", "asistencias", "incidencias", "seguimientos", "justificantes"})

    def test_una_sola_transaccion(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        self.assertEqual((self.bd.commits, self.bd.rollbacks), (1, 0))

    def test_archiva_antes_de_borrar_y_de_reiniciar(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        self.assertLess(self._indice("INSERT INTO historial_alumnos"), self._indice("UPDATE alumnos SET retardos"))
        for tabla in ("asistencias", "incidencias", "seguimientos", "justificantes"):
            self.assertLess(
                self._indice(f"INSERT INTO historial_{tabla}"), self._indice(f"DELETE FROM `{tabla}`"), tabla
            )

    def test_limpia_las_tablas_del_ciclo_y_las_alertas(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        borradas = {s for s in self.bd.sentencias() if s.startswith("DELETE FROM `")}
        for tabla in ("asistencias", "incidencias", "seguimientos", "justificantes", "alertas_asistencia"):
            self.assertIn(f"DELETE FROM `{tabla}`", borradas)

    def test_no_borra_tablas_que_deben_conservarse(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        todo = " ".join(self.bd.sentencias())
        for tabla in ("eventos", "comunicados", "bitacora", "docentes", "grupos"):
            self.assertNotIn(f"DELETE FROM `{tabla}`", todo)
            self.assertNotIn(f"DELETE FROM {tabla}", todo)

    def test_egresados_se_marcan_y_se_borran_antes_de_promover(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        sentencias = self.bd.sentencias()
        marca = self._indice("UPDATE historial_alumnos SET egresado = 1")
        borrado = self._indice("DELETE FROM alumnos")
        primera_promocion = self._indice("UPDATE alumnos SET grupo")
        self.assertLess(marca, borrado)
        self.assertLess(borrado, primera_promocion)
        self.assertEqual(self.bd.buscar("DELETE FROM alumnos")[0][1], ("6° A",))
        self.assertIn("ciclo_id", sentencias[marca].lower())

    def test_promueve_5_antes_que_1_para_no_mezclar_grupos(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        self.assertEqual([p for _s, p in self.bd.buscar("UPDATE alumnos SET grupo")], [("6° A", "5° A"), ("2° A", "1° A")])

    def test_reinicia_contadores_y_actualiza_conteo_de_grupos(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        self.assertTrue(self.bd.buscar("UPDATE alumnos SET retardos = 0, faltas = 0"))
        self.assertTrue(self.bd.buscar("UPDATE grupos g SET g.alumnos"))

    def test_guarda_el_nuevo_ciclo(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        self.assertEqual(self.bd.buscar("REPLACE INTO config_sistema")[0][1], ("2026-2027",))

    def test_guarda_el_resumen_en_json(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        parametros = self.bd.buscar("UPDATE ciclos_escolares SET resumen")[0][1]
        resumen = json.loads(parametros[0])
        self.assertEqual((resumen["promovidos"], resumen["egresados"], resumen["promocion_aplicada"]), (4, 3, True))
        self.assertEqual(parametros[1], 7)  # lastrowid del ciclo recién creado

    def test_deja_una_entrada_en_la_bitacora(self):
        P.ejecutar_cierre_ciclo("2026-2027")
        fecha, texto = self.bd.buscar("INSERT INTO bitacora")[0][1]
        self.assertEqual(fecha, date.today().isoformat())
        self.assertIn("2025-2026", texto)
        self.assertIn("2026-2027", texto)

    def test_sin_promover_solo_reinicia(self):
        r = P.ejecutar_cierre_ciclo("2026-2027", promover=False)
        self.assertEqual((r["promovidos"], r["egresados"]), (0, 0))
        self.assertEqual(self.bd.buscar("DELETE FROM alumnos"), [])
        self.assertEqual(self.bd.buscar("UPDATE alumnos SET grupo"), [])
        self.assertEqual(self.bd.buscar("UPDATE historial_alumnos SET egresado"), [])
        self.assertTrue(self.bd.buscar("UPDATE alumnos SET retardos = 0"))
        self.assertEqual(self.bd.commits, 1)

    def test_sin_promover_funciona_aunque_falten_grupos_destino(self):
        self.bd.grupos = ["1° A", "5° A", "6° A"]
        r = P.ejecutar_cierre_ciclo("2026-2027", promover=False)
        self.assertEqual(r["promovidos"], 0)

    def test_si_faltan_grupos_destino_no_cambia_nada(self):
        self.bd.grupos = ["1° A", "5° A", "6° A"]
        with self.assertRaises(ValueError) as ctx:
            P.ejecutar_cierre_ciclo("2026-2027", promover=True)
        self.assertIn("2° A", str(ctx.exception))
        self.assertEqual((self.bd.commits, self.bd.rollbacks), (0, 1))
        self.assertEqual(self.bd.buscar("INSERT INTO"), [])
        self.assertEqual(self.bd.buscar("DELETE"), [])

    def test_un_error_a_la_mitad_deshace_todo(self):
        self.bd.fallas = [("UPDATE alumnos SET grupo", P.IntegrityError("nombre duplicado"))]
        with self.assertRaises(P.IntegrityError):
            P.ejecutar_cierre_ciclo("2026-2027")
        self.assertEqual((self.bd.commits, self.bd.rollbacks), (0, 1))

    def test_un_error_al_archivar_impide_borrar(self):
        self.bd.fallas = [("INSERT INTO historial_asistencias", P.MySQLError("tabla llena"))]
        with self.assertRaises(P.MySQLError):
            P.ejecutar_cierre_ciclo("2026-2027")
        self.assertEqual(self.bd.buscar("DELETE FROM `asistencias`"), [])
        self.assertEqual(self.bd.commits, 0)

    def test_no_usa_un_ciclo_mal_formado_como_nuevo_ciclo_por_si_solo(self):
        # La validación del texto del ciclo vive en la pantalla (ciclo_valido); aquí se comprueba que
        # el valor recibido es exactamente el que se guarda.
        P.ejecutar_cierre_ciclo("2030-2031")
        self.assertEqual(self.bd.buscar("REPLACE INTO config_sistema")[0][1], ("2030-2031",))


# ======================================================================
# 7. Revisión estática del código fuente (pruebas de regresión)
# ======================================================================
# ======================================================================
# 9. Asistencia y contadores (la lógica más importante del sistema)
#    Usa una mini base de datos CON ESTADO para comprobar los resultados reales
#    (no solo que se haya llamado a execute).
# ======================================================================
class CursorAsistencia:
    def __init__(self, bd):
        self.bd = bd
        self._filas = []

    def execute(self, sql, params=None):
        limpio = " ".join(sql.split())
        n_params = len(params) if params is not None else 0
        assert limpio.count("%s") == n_params, f"{limpio.count('%s')} %s vs {n_params} parámetros en: {limpio[:120]}"
        if self.bd.falla is not None:
            raise self.bd.falla
        self.bd.registro.append((limpio, params))
        self._filas = []
        bd = self.bd
        if limpio == "UPDATE alumnos SET retardos = retardos + 1 WHERE id=%s":
            bd.alumnos[params[0]]["retardos"] += 1
        elif limpio == "UPDATE alumnos SET faltas = faltas + 1 WHERE id=%s":
            bd.alumnos[params[0]]["faltas"] += 1
        elif limpio == "UPDATE alumnos SET faltas = IF(faltas > 0, faltas - 1, 0) WHERE id=%s":
            a = bd.alumnos[params[0]]
            a["faltas"] = max(a["faltas"] - 1, 0)
        elif limpio == "UPDATE alumnos SET retardos = IF(retardos > 0, retardos - 1, 0) WHERE id=%s":
            a = bd.alumnos[params[0]]
            a["retardos"] = max(a["retardos"] - 1, 0)
        elif limpio == "SELECT retardos FROM alumnos WHERE id=%s":
            self._filas = [(bd.alumnos[params[0]]["retardos"],)]
        elif limpio == "SELECT nombre, grupo, retardos, faltas FROM alumnos WHERE id=%s":
            a = bd.alumnos.get(params[0])
            self._filas = [(a["nombre"], a["grupo"], a["retardos"], a["faltas"])] if a else []
        elif limpio == "SELECT id, estado FROM asistencias WHERE alumno_id=%s AND fecha=%s":
            self._filas = [(r["id"], r["estado"]) for r in bd.asistencias if r["alumno_id"] == params[0] and r["fecha"] == params[1]]
        elif limpio == "UPDATE asistencias SET estado=%s WHERE id=%s":
            next(r for r in bd.asistencias if r["id"] == params[1])["estado"] = params[0]
        elif limpio == "INSERT INTO asistencias (alumno_id, fecha, estado) VALUES (%s, %s, %s)":
            bd.asistencias.append({"id": len(bd.asistencias) + 1, "alumno_id": params[0], "fecha": params[1], "estado": params[2]})
        elif limpio.startswith("INSERT INTO justificantes (alumno_id, alumno, grupo, fecha, motivo, evidencia_ruta, estado)"):
            bd.justificantes.append({"alumno_id": params[0], "alumno": params[1], "grupo": params[2], "fecha": params[3], "motivo": params[4], "estado": "Pendiente"})
        elif limpio == "SELECT retardos, faltas FROM alertas_asistencia WHERE alumno_id=%s ORDER BY id DESC LIMIT 1":
            previas = [a for a in bd.alertas if a["alumno_id"] == params[0]]
            self._filas = [(previas[-1]["retardos"], previas[-1]["faltas"])] if previas else []
        elif limpio.startswith("INSERT INTO alertas_asistencia"):
            bd.alertas.append({"fecha_hora": params[0], "docente": params[1], "alumno_id": params[2], "alumno": params[3],
                               "grupo": params[4], "tipo": params[5], "retardos": params[6], "faltas": params[7]})
        else:
            raise AssertionError(f"Consulta no simulada (¿cambió el código?): {limpio[:140]}")

    def fetchone(self):
        return self._filas.pop(0) if self._filas else None

    def fetchall(self):
        filas, self._filas = self._filas, []
        return filas

    def close(self):
        pass


class BDAsistencia:
    def __init__(self):
        self.alumnos = {}
        self.asistencias = []
        self.justificantes = []
        self.alertas = []
        self.registro = []
        self.commits = 0
        self.falla = None

    def alumno(self, aid=1, nombre="Alejandro Torres Silva", grupo="2° A", retardos=0, faltas=0):
        self.alumnos[aid] = {"nombre": nombre, "grupo": grupo, "retardos": retardos, "faltas": faltas}
        return aid

    def cursor(self):
        return CursorAsistencia(self)

    def commit(self):
        self.commits += 1

    def close(self):
        pass

    def contadores(self, aid=1):
        a = self.alumnos[aid]
        return a["retardos"], a["faltas"]


class PruebasAsistenciaYContadores(unittest.TestCase):
    HOY = date.today().isoformat()
    NOMBRE = "Alejandro Torres Silva"

    def setUp(self):
        self.bd = BDAsistencia()
        self.bd.alumno()
        self.msg = mock.patch.object(P, "messagebox")
        self.messagebox = self.msg.start()
        self.addCleanup(self.msg.stop)
        self.docente = P.PanelDocente.__new__(P.PanelDocente)
        self.docente.docente_nombre = "María López Gómez"
        self.docente.conectar = lambda incluir_bd=True: self.bd
        self.docente.mostrar = mock.Mock()
        self.docente.formulario_modal = mock.Mock(return_value={f"Motivo de justificante · {self.NOMBRE}": "Cita médica"})

    def marcar(self, codigo, aid=1):
        a = self.bd.alumnos[aid]
        self.docente._marcar_asistencia_rapida(aid, a["nombre"], a["grupo"], codigo)

    def corregir(self, fecha, codigo, aid=1):
        self.docente._corregir_asistencia_fecha(aid, fecha, codigo)

    def estados_de_hoy(self):
        return [r["estado"] for r in self.bd.asistencias if r["fecha"] == self.HOY]

    # ---------- contadores ----------
    def test_un_retardo_suma_un_retardo_y_ninguna_falta(self):
        self.marcar("R")
        self.assertEqual(self.bd.contadores(), (1, 0))

    def test_tres_retardos_equivalen_a_una_falta(self):
        for dia in ("2020-03-02", "2020-03-03", "2020-03-04"):
            self.corregir(dia, "R")
        self.assertEqual(self.bd.contadores(), (3, 1))

    def test_dos_retardos_todavia_no_suman_falta(self):
        for dia in ("2020-03-02", "2020-03-03"):
            self.corregir(dia, "R")
        self.assertEqual(self.bd.contadores(), (2, 0))

    def test_revertir_el_tercer_retardo_quita_tambien_la_falta(self):
        for dia in ("2020-03-02", "2020-03-03", "2020-03-04"):
            self.corregir(dia, "R")
        self.corregir("2020-03-04", "A")
        self.assertEqual(self.bd.contadores(), (2, 0))

    def test_una_falta_suma_y_al_corregirla_resta(self):
        self.marcar("F")
        self.assertEqual(self.bd.contadores(), (0, 1))
        self.marcar("A")
        self.assertEqual(self.bd.contadores(), (0, 0))

    def test_los_contadores_nunca_quedan_negativos(self):
        self.docente._aplicar_delta_contador_alumno(self.bd.cursor(), 1, "Falta", -1)
        self.docente._aplicar_delta_contador_alumno(self.bd.cursor(), 1, "Retardo", -1)
        self.assertEqual(self.bd.contadores(), (0, 0))

    def test_asistencia_presente_no_cambia_contadores(self):
        self.marcar("A")
        self.assertEqual(self.bd.contadores(), (0, 0))
        self.assertEqual(self.estados_de_hoy(), ["Presente"])

    def test_cambiar_de_retardo_a_falta_ajusta_ambos_contadores(self):
        self.marcar("R")
        self.marcar("F")
        self.assertEqual(self.bd.contadores(), (0, 1))

    # ---------- un solo registro por día ----------
    def test_marcar_el_mismo_estado_dos_veces_no_duplica(self):
        self.marcar("F")
        self.marcar("F")
        self.assertEqual(self.bd.contadores(), (0, 1))
        self.assertEqual(self.estados_de_hoy(), ["Falta"])
        self.assertEqual(self.bd.commits, 1)  # la segunda pulsación no escribe nada en la base de datos

    def test_cambiar_el_estado_actualiza_el_mismo_registro(self):
        self.marcar("F")
        self.marcar("A")
        self.assertEqual(len(self.bd.asistencias), 1)
        self.assertEqual(self.estados_de_hoy(), ["Presente"])

    # ---------- justificante rápido (J) ----------
    def test_j_pide_el_motivo_y_crea_un_justificante_pendiente(self):
        self.marcar("J")
        self.docente.formulario_modal.assert_called_once()
        self.assertEqual(self.estados_de_hoy(), ["Justificante"])
        self.assertEqual(self.bd.contadores(), (0, 0))
        self.assertEqual(len(self.bd.justificantes), 1)
        j = self.bd.justificantes[0]
        self.assertEqual((j["alumno_id"], j["motivo"], j["estado"]), (1, "Cita médica", "Pendiente"))

    def test_j_cancelado_no_registra_nada(self):
        self.docente.formulario_modal.return_value = None
        self.marcar("J")
        self.assertEqual((self.bd.asistencias, self.bd.justificantes, self.bd.commits), ([], [], 0))

    def test_de_falta_a_j_resta_la_falta(self):
        self.marcar("F")
        self.marcar("J")
        self.assertEqual(self.bd.contadores(), (0, 0))

    def test_j_repetido_crea_otro_justificante_comportamiento_actual(self):
        # Documenta el comportamiento actual: pulsar J dos veces el mismo día crea DOS justificantes
        # pendientes. Si decides evitarlo, cambia este test para esperar 1.
        self.marcar("J")
        self.marcar("J")
        self.assertEqual(len(self.bd.justificantes), 2)

    # ---------- alertas hacia la Dirección ----------
    def test_la_tercera_falta_genera_alerta_y_avisa_al_docente(self):
        self.bd.alumno(faltas=2)
        self.marcar("F")
        self.assertEqual(len(self.bd.alertas), 1)
        alerta = self.bd.alertas[0]
        self.assertEqual((alerta["tipo"], alerta["faltas"], alerta["docente"]), ("Faltas", 3, "María López Gómez"))
        self.messagebox.showwarning.assert_called_once()

    def test_con_dos_faltas_no_hay_alerta(self):
        self.bd.alumno(faltas=1)
        self.marcar("F")
        self.assertEqual(self.bd.alertas, [])
        self.messagebox.showwarning.assert_not_called()

    def test_el_tercer_retardo_genera_alerta_de_retardos(self):
        self.bd.alumno(retardos=2)
        self.marcar("R")
        self.assertEqual(self.bd.contadores(), (3, 1))
        self.assertEqual([a["tipo"] for a in self.bd.alertas], ["Retardos"])

    def test_no_repite_la_alerta_si_los_conteos_no_cambian(self):
        self.bd.alumno(faltas=3)
        self.bd.alertas.append({"alumno_id": 1, "retardos": 0, "faltas": 3})
        self.marcar("A")
        self.assertEqual(len(self.bd.alertas), 1)
        self.messagebox.showwarning.assert_not_called()

    def test_vuelve_a_alertar_si_los_conteos_cambian(self):
        self.bd.alumno(faltas=3)
        self.bd.alertas.append({"alumno_id": 1, "retardos": 0, "faltas": 3})
        self.marcar("F")
        self.assertEqual([a["faltas"] for a in self.bd.alertas], [3, 4])

    def test_alerta_de_alumno_inexistente_devuelve_none(self):
        self.assertIsNone(self.docente._registrar_alerta_acumulada(self.bd.cursor(), 999))

    # ---------- corrección en el historial ----------
    def test_corregir_una_fecha_futura_se_rechaza(self):
        self.corregir("2999-01-01", "F")
        self.messagebox.showwarning.assert_called_once()
        self.assertEqual((self.bd.asistencias, self.bd.commits), ([], 0))

    def test_corregir_sin_registro_previo_inserta_y_ajusta_contadores(self):
        self.corregir("2020-05-04", "F")
        self.assertEqual(self.bd.contadores(), (0, 1))
        self.assertEqual([r["fecha"] for r in self.bd.asistencias], ["2020-05-04"])
        self.docente.mostrar.assert_called_once_with("Historial de Asistencia")

    def test_corregir_al_mismo_estado_no_hace_nada(self):
        self.corregir("2020-05-04", "F")
        commits = self.bd.commits
        self.corregir("2020-05-04", "F")
        self.assertEqual(self.bd.contadores(), (0, 1))
        self.assertEqual(self.bd.commits, commits)

    def test_corregir_de_falta_a_retardo_ajusta_los_contadores(self):
        self.corregir("2020-05-04", "F")
        self.corregir("2020-05-04", "R")
        self.assertEqual(self.bd.contadores(), (1, 0))

    # ---------- errores ----------
    def test_un_error_de_mysql_se_muestra_y_no_se_propaga(self):
        self.bd.falla = P.MySQLError("sin conexión")
        self.marcar("F")
        self.messagebox.showerror.assert_called_once()
        self.assertEqual(self.bd.commits, 0)

    def test_un_error_al_corregir_se_muestra_y_no_se_propaga(self):
        self.bd.falla = P.MySQLError("sin conexión")
        self.corregir("2020-05-04", "F")
        self.messagebox.showerror.assert_called_once()


class PruebasCodigoFuente(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fuente = RUTA_PROYECTO.read_text(encoding="utf-8")

    def test_ya_no_se_usa_like_sobre_fechas(self):
        self.assertNotIn("fecha LIKE", self.fuente)

    def test_todos_los_insert_de_justificantes_guardan_alumno_id(self):
        inserciones = re.findall(r"INSERT INTO justificantes \(([^)]*)\)", self.fuente)
        self.assertGreaterEqual(len(inserciones), 3)
        for columnas in inserciones:
            self.assertIn("alumno_id", columnas)

    def test_consultas_de_justificantes_muestran_el_nombre_actual(self):
        self.assertGreaterEqual(self.fuente.count("COALESCE(a.nombre, j.alumno)"), 2)

    def test_las_consultas_con_parametros_usan_marcadores_y_no_formato_de_texto(self):
        # Ninguna consulta debe armarse con f-strings que incluyan variables de usuario directamente
        # (solo se permite el patrón de lista de marcadores `IN ({ph})`).
        riesgosas = []
        for numero, linea in enumerate(self.fuente.splitlines(), start=1):
            if re.search(r'execute\(\s*f["\']', linea) and not re.search(r"\{(ph|placeholders|ph_ids)\}", linea):
                riesgosas.append(numero)
        self.assertEqual(riesgosas, [], f"Consultas armadas con f-string en las líneas {riesgosas}")

    def test_el_archivo_compila(self):
        compile(self.fuente, str(RUTA_PROYECTO), "exec")


if __name__ == "__main__":
    unittest.main(verbosity=2)