"""Recolector semanal de publicaciones de Yamaha en YouTube, X e Instagram.

Spec: specs/001-recoleccion-yamaha/spec.md
Plan: specs/001-recoleccion-yamaha/plan.md

Uso:
    python app.py                   corrida completa (una vez por semana)
    python app.py --iniciar-sesion  abre el perfil dedicado para iniciar sesion una vez

Todas las fechas que maneja el programa son datetime "naive" en UTC.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

import pyodbc
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

# --- Configuracion (plan 001) -----------------------------------------------------

SERVIDOR_SQL = "localhost"
BASE_SQL = "TEST"
DRIVER_SQL = "ODBC Driver 18 for SQL Server"
TABLA = "dbo.social_menciones_yamaha"
TERMINO = "yamaha"

VENTANA_DIAS = 7
MARGEN_HORAS = 24
DIAS_CUENTAS_OFICIALES = 30
DIAS_CUENTAS_OFICIALES_X = 90
PAUSA_MINIMA_SEG = 2
TIMEOUT_NAVEGACION_MS = 45_000

CUENTAS_OFICIALES = {
    "youtube": {"yamahamotorcolombia"},
    "x": {"yamahacolombia"},
    "instagram": {"yamahacolombia"},
}

PERFIL_NAVEGADOR = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "TestYamaha" / "perfil-navegador"
)


# --- Utilidades de tiempo (T1) ----------------------------------------------------


def ahora_utc():
    """Instante actual como datetime naive en UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _a_utc_naive(fecha):
    """Convierte un datetime con zona a UTC naive; si ya es naive lo deja igual."""
    if fecha.tzinfo is not None:
        fecha = fecha.astimezone(timezone.utc).replace(tzinfo=None)
    return fecha


def calcular_ventana(hoy):
    """Ventana vigente (RF-6): desde hoy - 7 dias - 24 h de margen hasta hoy."""
    return hoy - timedelta(days=VENTANA_DIAS, hours=MARGEN_HORAS), hoy


def en_ventana(fecha, ventana):
    """True si la fecha cae dentro de la ventana vigente (limites inclusivos)."""
    if fecha is None:
        return False
    inicio, fin = ventana
    return inicio <= _a_utc_naive(fecha) <= fin


def en_ventana_oficial(fecha, hoy, dias=DIAS_CUENTAS_OFICIALES):
    """True si la fecha cae en los ultimos `dias` (RF-22, cuentas oficiales)."""
    if fecha is None:
        return False
    fecha = _a_utc_naive(fecha)
    return hoy - timedelta(days=dias) <= fecha <= hoy


def parsear_fecha_iso(texto):
    """ISO 8601 -> datetime UTC naive. Sin zona se asume UTC. Invalida -> None."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    try:
        fecha = datetime.fromisoformat(texto.strip())
    except ValueError:
        return None
    return _a_utc_naive(fecha)


_UNIDADES_SEGUNDOS = {
    # espanol
    "segundo": 1,
    "segundos": 1,
    "minuto": 60,
    "minutos": 60,
    "hora": 3600,
    "horas": 3600,
    "dia": 86400,
    "dias": 86400,
    "semana": 7 * 86400,
    "semanas": 7 * 86400,
    "mes": 30 * 86400,
    "meses": 30 * 86400,
    "ano": 365 * 86400,
    "anos": 365 * 86400,
    # ingles
    "second": 1,
    "seconds": 1,
    "minute": 60,
    "minutes": 60,
    "hour": 3600,
    "hours": 3600,
    "day": 86400,
    "days": 86400,
    "week": 7 * 86400,
    "weeks": 7 * 86400,
    "month": 30 * 86400,
    "months": 30 * 86400,
    "year": 365 * 86400,
    "years": 365 * 86400,
}

_INSTANTANEO = {"hace un momento", "hace instantes", "hace unos instantes", "just now"}
_RE_ES = re.compile(r"^hace\s+(?P<cantidad>\d+|un|una)\s+(?P<unidad>[a-z]+)$")
_RE_EN = re.compile(r"^(?P<cantidad>\d+|a|an|one)\s+(?P<unidad>[a-z]+)\s+ago$")


def _sin_acentos(texto):
    normalizado = unicodedata.normalize("NFD", texto)
    return "".join(c for c in normalizado if unicodedata.category(c) != "Mn")


def parsear_fecha_relativa(texto, hoy):
    """'hace 2 dias', '2 days ago', etc. -> hoy - delta. No reconocible -> None.

    Equivalencias del plan: semana = 7 dias, mes = 30 dias, ano = 365 dias.
    """
    if not isinstance(texto, str):
        return None
    limpio = " ".join(_sin_acentos(texto).lower().split())
    if not limpio:
        return None
    if limpio in _INSTANTANEO:
        return hoy
    coincidencia = _RE_ES.match(limpio) or _RE_EN.match(limpio)
    if not coincidencia:
        return None
    unidad = coincidencia.group("unidad")
    segundos = _UNIDADES_SEGUNDOS.get(unidad)
    if segundos is None:
        return None
    cantidad_txt = coincidencia.group("cantidad")
    cantidad = 1 if cantidad_txt in ("un", "una", "a", "an", "one") else int(cantidad_txt)
    return hoy - timedelta(seconds=cantidad * segundos)


# --- Utilidades de texto, cuentas, cifras e idioma (T2) ---------------------------


def normalizar_texto(texto):
    """Minusculas, sin acentos, espacios colapsados; None -> ''."""
    if not texto:
        return ""
    return " ".join(_sin_acentos(str(texto)).lower().split())


def menciona_yamaha(texto):
    """True si el texto normalizado contiene 'yamaha' (RF-2)."""
    return "yamaha" in normalizar_texto(texto)


_RUTAS_NO_USUARIO = {
    "c",
    "channel",
    "user",
    "users",
    "profile.php",
    "p",
    "reel",
    "reels",
    "explore",
    "status",
}


def normalizar_usuario(usuario):
    """'@Usuario', 'usuario' o URL de perfil -> 'usuario' en minusculas."""
    if not isinstance(usuario, str):
        return ""
    u = usuario.strip().rstrip("/")
    if not u:
        return ""
    if "://" in u or "/" in u:
        if "://" not in u:
            u = "https://" + u
        segmentos = [s for s in urlparse(u).path.split("/") if s]
        for segmento in segmentos:
            if segmento.startswith("@"):
                return segmento[1:].lower()
            if segmento.lower() in _RUTAS_NO_USUARIO:
                continue
            return segmento.lower()
        return ""
    return u.lstrip("@").lower()


def es_cuenta_oficial(red, usuario):
    """True si el usuario normalizado esta en la lista oficial de esa red (RF-3)."""
    return normalizar_usuario(usuario) in CUENTAS_OFICIALES.get(red, set())


_RE_NUMERO = re.compile(r"(\d[\d.,]*)\s*(millones|millon|mil|m|k)?\b", re.IGNORECASE)
_MULTIPLICADORES = {
    "mil": 1_000,
    "k": 1_000,
    "m": 1_000_000,
    "millon": 1_000_000,
    "millones": 1_000_000,
}


def _parsear_cifra(token):
    """'1,2' -> 1.2 ; '1.234' -> 1234 ; '1.234,5' -> 1234.5 ; '1,234.5' -> 1234.5."""
    tiene_punto = "." in token
    tiene_coma = "," in token
    if tiene_punto and tiene_coma:
        if token.rfind(",") > token.rfind("."):
            limpio = token.replace(".", "").replace(",", ".")
        else:
            limpio = token.replace(",", "")
    elif tiene_coma:
        partes = token.split(",")
        if len(partes) > 2 or (len(partes) == 2 and len(partes[1]) == 3 and partes[0] != "0"):
            limpio = "".join(partes)
        else:
            limpio = token.replace(",", ".")
    elif tiene_punto:
        partes = token.split(".")
        if len(partes) > 2 or len(partes[1]) == 3:
            limpio = "".join(partes)
        else:
            limpio = token
    else:
        limpio = token
    try:
        return float(limpio)
    except ValueError:
        return None


def parsear_numero(texto):
    """'1,2 mil' -> 1200 ; '1.5K' -> 1500 ; '1,5 M' -> 1500000 ; sin cifras -> None (RF-5)."""
    if isinstance(texto, bool):
        return None
    if isinstance(texto, (int, float)):
        return int(round(texto))
    if not isinstance(texto, str) or not texto.strip():
        return None
    limpio = _sin_acentos(texto).lower()
    coincidencia = _RE_NUMERO.search(limpio)
    if not coincidencia:
        return None
    cifra = coincidencia.group(1).rstrip(".,")
    if not cifra:
        return None
    valor = _parsear_cifra(cifra)
    if valor is None:
        return None
    multiplicador = _MULTIPLICADORES.get(coincidencia.group(2) or "", 1)
    return int(round(valor * multiplicador))


_PALABRAS_FRECUENTES = {
    "es": {
        "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "a", "en",
        "y", "e", "o", "u", "que", "qué", "se", "su", "sus", "por", "para", "con", "sin",
        "sobre", "entre", "hasta", "desde", "lo", "le", "les", "me", "te", "nos", "mi", "mis",
        "tu", "tus", "muy", "más", "mas", "pero", "sino", "porque", "cuando", "cuándo",
        "donde", "dónde", "quien", "quién", "cómo", "como", "está", "están", "estoy",
        "estamos", "es", "son", "era", "fue", "ser", "estar", "hay", "tiene", "tienen",
        "tengo", "hace", "todo", "toda", "todos", "todas", "nada", "nadie", "algo", "alguien",
        "bien", "mal", "sí", "no", "ya", "también", "tampoco", "este", "esta", "estos", "estas",
        "ese", "esa", "esos", "esas", "eso", "esto", "aquí", "allí", "ahora", "siempre",
        "nunca", "jamás", "mucho", "mucha", "muchos", "muchas", "poco", "poca", "tan",
        "tanto", "solo", "sólo", "aunque", "mientras", "además", "pues", "entonces", "yo",
        "tú", "él", "ella", "nosotros", "ustedes", "ellos", "ellas", "contigo", "conmigo",
        "otro", "otra", "otros", "otras", "hacer", "tener", "decir", "venir", "saber",
        "gusta", "gustan", "encanta", "encantan", "felicidades", "gracias", "hola", "saludos",
        "bueno", "buena", "mejor", "peor", "gran", "cada", "ojalá",
    },
    "en": {
        "the", "a", "an", "and", "or", "but", "if", "of", "to", "in", "on", "at", "for",
        "with", "from", "about", "as", "by", "is", "are", "was", "were", "am", "be", "been",
        "being", "have", "has", "had", "do", "does", "did", "not", "no", "yes", "this",
        "that", "these", "those", "it", "its", "i", "me", "my", "mine", "you", "your",
        "yours", "he", "him", "his", "she", "her", "hers", "we", "us", "our", "they", "them",
        "their", "what", "when", "where", "who", "which", "why", "how", "all", "any", "both",
        "each", "few", "more", "most", "some", "such", "very", "just", "too", "so", "can",
        "will", "would", "should", "could", "may", "might", "must", "there", "here", "now",
        "then", "than", "also", "only", "same", "up", "down", "out", "off", "over", "under",
        "again", "once", "because", "while", "before", "after", "between", "through", "into",
        "love", "like", "best", "good", "great", "thanks", "thank", "please", "hello", "hi",
        "wow", "nice", "cool",
    },
    "pt": {
        "o", "a", "os", "as", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das",
        "em", "no", "na", "nos", "nas", "por", "pelo", "pela", "para", "com", "sem", "sobre",
        "entre", "até", "desde", "que", "quem", "qual", "quais", "quando", "onde", "como",
        "porque", "pois", "mas", "e", "ou", "se", "não", "nao", "sim", "já", "ja", "também",
        "tambem", "só", "so", "muito", "muita", "muitos", "muitas", "pouco", "pouca", "mais",
        "menos", "bem", "mal", "valeu", "obrigado", "obrigada", "olá", "ola", "oi", "legal",
        "top", "show", "melhor", "pior", "bom", "boa", "meu", "minha", "meus", "minhas",
        "teu", "tua", "seu", "sua", "seus", "suas", "nosso", "nossa", "este", "esta", "estes",
        "estas", "esse", "essa", "esses", "essas", "isso", "isto", "aquele", "aquela", "eu",
        "tu", "ele", "ela", "nós", "eles", "elas", "você", "voce", "vocês", "estou", "está",
        "estão", "estao", "sou", "somos", "são", "sao", "era", "foi", "ser", "estar", "ter",
        "tenho", "tem", "têm", "faz", "fazem", "fazer", "ir", "vai", "vou", "aqui", "ali",
        "agora", "sempre", "nunca", "jamais", "tudo", "nada", "todo", "toda", "todos",
        "todas", "algo", "alguém", "alguem", "cada", "ainda", "depois", "antes", "então",
        "entao", "assim", "apenas", "acho", "gosto", "amei", "adorei", "parabéns", "parabens",
        "abraço", "abraco",
    },
}

_RE_PALABRA = re.compile(r"[^\W\d_]+", re.UNICODE)


def detectar_idioma(texto):
    """Heuristica es/en/pt por palabras frecuentes y caracteres propios; si no, 'desconocido'."""
    if not isinstance(texto, str) or not any(c.isalpha() for c in texto):
        return "desconocido"
    bajo = texto.lower()
    puntajes = {idioma: 0.0 for idioma in ("es", "en", "pt")}
    for palabra in _RE_PALABRA.findall(bajo):
        for idioma, frecuentes in _PALABRAS_FRECUENTES.items():
            if palabra in frecuentes:
                puntajes[idioma] += 1
    puntajes["es"] += 2 * bajo.count("ñ") + 2 * (bajo.count("¿") + bajo.count("¡"))
    puntajes["pt"] += 2 * (bajo.count("ã") + bajo.count("õ")) + bajo.count("ç")
    maximo = max(puntajes.values())
    if maximo == 0:
        return "desconocido"
    ganadores = [idioma for idioma, valor in puntajes.items() if valor == maximo]
    return ganadores[0] if len(ganadores) == 1 else "desconocido"


def id_comentario_sintetico(red, id_publicacion, autor, fecha_iso, texto):
    """Identificador estable para comentarios sin id propio (Instagram), RF-5 y RF-7."""
    partes = [red or "", id_publicacion or "", autor or "", fecha_iso or "", texto or ""]
    base = "\x1f".join(str(p) for p in partes).encode("utf-8")
    return "sint-" + hashlib.sha1(base).hexdigest()[:36]


# --- Resultado por red, resumen y codigo de salida (T3) ---------------------------

NOMBRES_RED = {"youtube": "YouTube", "x": "X", "instagram": "Instagram"}


@dataclass
class ResultadoRed:
    """Contadores de una red durante la corrida (RF-17)."""

    red: str
    nuevas: int = 0
    actualizados: int = 0
    descartados: int = 0
    fallo: str | None = None


def formatear_resumen(resultados, ventana=None):
    """Resumen en espanol con contadores por red, totales y motivo de fallo (RF-17)."""
    lineas = ["=== Resumen ==="]
    for resultado in resultados:
        nombre = NOMBRES_RED.get(resultado.red, resultado.red)
        estado = f"FALLO: {resultado.fallo}" if resultado.fallo else "OK"
        lineas.append(
            f"{nombre:<10} nuevos: {resultado.nuevas:<4} actualizados: {resultado.actualizados:<4} "
            f"descartados: {resultado.descartados:<4} {estado}"
        )
    total_nuevas = sum(r.nuevas for r in resultados)
    total_actualizados = sum(r.actualizados for r in resultados)
    total_descartados = sum(r.descartados for r in resultados)
    lineas.append(
        f"{'TOTAL':<10} nuevos: {total_nuevas:<4} actualizados: {total_actualizados:<4} "
        f"descartados: {total_descartados}"
    )
    ok = sum(1 for r in resultados if not r.fallo)
    con_fallo = sum(1 for r in resultados if r.fallo)
    codigo = codigo_salida(resultados)
    lineas.append(f"Resultado: {ok} redes OK, {con_fallo} con fallo. Código de salida: {codigo}")
    return "\n".join(lineas)


def codigo_salida(resultados, error_base=False):
    """1 si alguna red fallo o hubo error de base; 0 solo si todo fue bien (RF-18)."""
    if error_base:
        return 1
    return 1 if any(r.fallo for r in resultados) else 0


# --- Capa SQL Server (T4) ---------------------------------------------------------

CADENA_CONEXION = (
    f"DRIVER={{{DRIVER_SQL}}};SERVER={SERVIDOR_SQL};DATABASE={BASE_SQL};"
    "Trusted_Connection=yes;TrustServerCertificate=yes;"
)

# Columnas de un registro, en el orden en que se pasan a SQL.
COLUMNAS_REGISTRO = (
    "red",
    "tipo",
    "id_contenido",
    "id_publicacion",
    "url_publicacion",
    "cuenta_oficial",
    "texto",
    "autor",
    "fecha_publicacion",
    "url",
    "idioma",
    "me_gusta",
    "comentarios",
    "compartidos",
    "vistas",
    "fecha_captura",
)
_COLUMNAS_ACTUALIZAR = tuple(c for c in COLUMNAS_REGISTRO if c not in ("red", "id_contenido"))

_SQL_ACTUALIZAR = (
    f"UPDATE {TABLA} SET "
    + ", ".join(f"{c} = ?" for c in _COLUMNAS_ACTUALIZAR)
    + " WHERE red = ? AND id_contenido = ?"
)
_SQL_INSERTAR = (
    f"INSERT INTO {TABLA} (" + ", ".join(COLUMNAS_REGISTRO) + ") VALUES ("
    + ", ".join("?" for _ in COLUMNAS_REGISTRO)
    + ")"
)

_DDL_TABLA = f"""
IF OBJECT_ID('{TABLA}', 'U') IS NULL
BEGIN
    CREATE TABLE {TABLA} (
        id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_social_menciones_yamaha PRIMARY KEY,
        red NVARCHAR(20) NOT NULL,
        tipo NVARCHAR(15) NOT NULL,
        id_contenido NVARCHAR(200) NOT NULL,
        id_publicacion NVARCHAR(200) NULL,
        url_publicacion NVARCHAR(1000) NULL,
        cuenta_oficial BIT NOT NULL CONSTRAINT DF_social_menciones_yamaha_oficial DEFAULT (0),
        texto NVARCHAR(MAX) NOT NULL,
        autor NVARCHAR(300) NULL,
        fecha_publicacion DATETIME2(0) NOT NULL,
        url NVARCHAR(1000) NOT NULL,
        idioma NVARCHAR(20) NOT NULL,
        me_gusta INT NULL,
        comentarios INT NULL,
        compartidos INT NULL,
        vistas BIGINT NULL,
        fecha_captura DATETIME2(0) NOT NULL
    );
    CREATE UNIQUE INDEX UX_social_menciones_yamaha_red_id
        ON {TABLA} (red, id_contenido);
    CREATE INDEX IX_social_menciones_yamaha_red_fecha
        ON {TABLA} (red, fecha_publicacion);
END
"""


class ErrorBase(Exception):
    """Fallo de conexion o de escritura en SQL Server (RF-15, RF-16)."""


def conectar_sql():
    """Conexion a SQL Server con autenticacion de Windows (RF-9, RF-15)."""
    try:
        return pyodbc.connect(CADENA_CONEXION, timeout=5, autocommit=False)
    except pyodbc.Error as exc:
        raise ErrorBase(
            f"No se pudo conectar a SQL Server ({SERVIDOR_SQL}, base {BASE_SQL}): {exc}"
        ) from exc


def asegurar_tabla(cnx):
    """Crea la tabla y sus indices si no existen."""
    try:
        cursor = cnx.cursor()
        cursor.execute(_DDL_TABLA)
        cnx.commit()
    except pyodbc.Error as exc:
        raise ErrorBase(f"No se pudo crear o verificar la tabla {TABLA}: {exc}") from exc


def upsert(cnx, registro):
    """Guarda un registro por (red, id_contenido).

    Devuelve True si actualizo uno existente y False si lo inserto (RF-7, RF-8).
    Lanza ErrorBase si SQL Server falla (RF-16).
    """
    valores_actualizar = [registro[c] for c in _COLUMNAS_ACTUALIZAR]
    parametros_actualizar = valores_actualizar + [registro["red"], registro["id_contenido"]]
    valores_insertar = [registro[c] for c in COLUMNAS_REGISTRO]
    try:
        cursor = cnx.cursor()
        cursor.execute(_SQL_ACTUALIZAR, parametros_actualizar)
        actualizado = cursor.rowcount > 0
        if not actualizado:
            cursor.execute(_SQL_INSERTAR, valores_insertar)
        cnx.commit()
        return actualizado
    except pyodbc.Error as exc:
        try:
            cnx.rollback()
        except pyodbc.Error:
            pass
        raise ErrorBase(f"No se pudo guardar el registro en {TABLA}: {exc}") from exc


def registrar(cnx, registro, resultado):
    """Upsert de un registro y actualizacion de contadores de la red.

    registro None cuenta como descartado (RF-14). ErrorBase sube hasta main (RF-16).
    """
    if registro is None:
        resultado.descartados += 1
        return
    if upsert(cnx, registro):
        resultado.actualizados += 1
    else:
        resultado.nuevas += 1


# --- Nucleo de corrida y navegador (T5) -------------------------------------------


class BloqueoRed(Exception):
    """Fallo aislado de una red: captcha, sin sesion, sin respuesta o bloqueo (RF-10, RF-11)."""


class Pausador:
    """Garantiza al menos `minimo` segundos entre peticiones consecutivas (RF-12)."""

    def __init__(self, minimo=PAUSA_MINIMA_SEG, reloj=time.monotonic, dormir=time.sleep):
        self.minimo = minimo
        self._reloj = reloj
        self._dormir = dormir
        self._ultimo = None

    def esperar(self):
        ahora = self._reloj()
        if self._ultimo is not None:
            restante = self.minimo - (ahora - self._ultimo)
            if restante > 0:
                self._dormir(restante)
                ahora = self._reloj()
        self._ultimo = ahora


REDES = ("youtube", "x", "instagram")
EXTRACTORES = {}


def _ruta_navegador_instalado():
    """(canal Playwright, ruta) del Chrome o Edge instalado; (None, None) si no hay."""
    if os.name != "nt":
        return None, None
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", str(Path.home()))
    candidatos = (
        ("chrome", Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe"),
        ("chrome", Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe"),
        ("chrome", Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe"),
        ("msedge", Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
        ("msedge", Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
    )
    for canal, ruta in candidatos:
        if ruta.is_file():
            return canal, str(ruta)
    return None, None


def _abrir_contexto(p):
    """Abre el navegador visible con el perfil persistente dedicado.

    Usa Chrome/Edge instalado si existe (menos bloqueos que el Chromium de Playwright);
    si no, el Chromium de Playwright.
    """
    PERFIL_NAVEGADOR.mkdir(parents=True, exist_ok=True)
    canal, _ = _ruta_navegador_instalado()
    opciones = {"headless": False, "locale": "es-CO"}
    if canal:
        opciones["channel"] = canal
    return p.chromium.launch_persistent_context(str(PERFIL_NAVEGADOR), **opciones)


def abrir_perfil_para_login():
    """Modo --iniciar-sesion: abre el perfil dedicado para iniciar sesion una vez (RF-11).

    Lanza Chrome/Edge instalado directamente (sin automatizacion) para que los sitios
    no rechacen el inicio de sesion; el perfil es el mismo que usa la extraccion.
    """
    print(f"Perfil del navegador: {PERFIL_NAVEGADOR}")
    print(
        "Inicia sesion en YouTube, X e Instagram en la ventana que se abre y cierra "
        "la ventana cuando termines."
    )
    PERFIL_NAVEGADOR.mkdir(parents=True, exist_ok=True)
    _, ruta = _ruta_navegador_instalado()
    if ruta:
        try:
            proceso = subprocess.Popen(
                [
                    ruta,
                    f"--user-data-dir={PERFIL_NAVEGADOR}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--start-maximized",
                    "https://www.youtube.com/",
                    "https://x.com/home",
                    "https://www.instagram.com/",
                ]
            )
        except OSError:
            proceso = None
        if proceso is not None:
            print("Esperando a que cierres la ventana del navegador...")
            try:
                proceso.wait()
            except KeyboardInterrupt:
                return 1
            # Si Chrome delego en otra instancia ya abierta con este perfil, esperar a que cierre.
            limite = time.monotonic() + 6 * 3600
            while (PERFIL_NAVEGADOR / "lockfile").exists() and time.monotonic() < limite:
                time.sleep(1)
            print("Navegador cerrado. La sesion queda guardada en el perfil dedicado.")
            return 0
    # Respaldo: Chromium de Playwright visible con el mismo perfil.
    with sync_playwright() as p:
        contexto = _abrir_contexto(p)
        pagina = contexto.pages[0] if contexto.pages else contexto.new_page()
        try:
            pagina.goto(
                "https://www.youtube.com/",
                wait_until="domcontentloaded",
                timeout=TIMEOUT_NAVEGACION_MS,
            )
        except PlaywrightError:
            pass
        for url in ("https://x.com/home", "https://www.instagram.com/"):
            try:
                nueva = contexto.new_page()
                nueva.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_NAVEGACION_MS)
            except PlaywrightError:
                pass
        print("Esperando a que cierres la ventana del navegador...")
        while contexto.pages:
            try:
                contexto.pages[0].wait_for_timeout(500)
            except PlaywrightError:
                break
        try:
            contexto.close()
        except PlaywrightError:
            pass
    print("Navegador cerrado. La sesion queda guardada en el perfil dedicado.")
    return 0


# --- Extractor YouTube (T6) -------------------------------------------------------

YT_BASE = "https://www.youtube.com"
# sp=CAISBAgEEAE: filtro "este mes" + orden por fecha de subida (cubre la ventana y RF-22).
YT_BUSQUEDA = YT_BASE + "/results?search_query=" + TERMINO + "&sp=CAISBAgEEAE"
YT_CUENTA = YT_BASE + "/@YamahaMotorColombia"
YT_ORIGEN_BUSQUEDA = "busqueda"
YT_ORIGEN_OFICIAL = "oficial"
_YT_MAX_SCROLLS_BUSQUEDA = 8
_YT_MAX_SCROLLS_CANAL = 6
_YT_MAX_PAGINAS_COMENTARIOS = 30
_RE_ID_VIDEO = re.compile(r"^[A-Za-z0-9_-]{11}$")

_UNIDADES_YT = {
    "s": 1, "seg": 1, "segs": 1, "segundo": 1, "segundos": 1, "second": 1, "seconds": 1,
    "min": 60, "mins": 60, "minuto": 60, "minutos": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hora": 3600, "horas": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "dia": 86400, "dias": 86400, "day": 86400, "days": 86400,
    "sem": 7 * 86400, "semana": 7 * 86400, "semanas": 7 * 86400,
    "week": 7 * 86400, "weeks": 7 * 86400,
    # En la interfaz de YouTube "m" es "meses" (visto: "hace 3 m" = 3 meses).
    "m": 30 * 86400, "mes": 30 * 86400, "meses": 30 * 86400,
    "month": 30 * 86400, "months": 30 * 86400,
    "a": 365 * 86400, "ano": 365 * 86400, "anos": 365 * 86400,
    "year": 365 * 86400, "years": 365 * 86400,
}
_RE_YT_REL = re.compile(r"^(?P<cantidad>\d+|un|una|a|an|one)\s+(?P<unidad>[a-z]+)$")


def parsear_fecha_relativa_youtube(texto, hoy):
    """Tiempo relativo de YouTube ('hace 3 m', 'hace 2 sem.', 'hace 1 día (editado)') -> fecha UTC."""
    if not isinstance(texto, str):
        return None
    limpio = _sin_acentos(texto).lower()
    limpio = re.sub(r"\((?:editado|edited)\)", " ", limpio)
    limpio = " ".join(limpio.replace(".", " ").split())
    if not limpio:
        return None
    if limpio in _INSTANTANEO:
        return hoy
    if limpio.startswith("hace "):
        limpio = limpio[5:].strip()
    elif limpio.endswith(" ago"):
        limpio = limpio[:-4].strip()
    coincidencia = _RE_YT_REL.match(limpio)
    if not coincidencia:
        return None
    segundos = _UNIDADES_YT.get(coincidencia.group("unidad"))
    if segundos is None:
        return None
    cantidad_txt = coincidencia.group("cantidad")
    cantidad = 1 if cantidad_txt in ("un", "una", "a", "an", "one") else int(cantidad_txt)
    return hoy - timedelta(seconds=cantidad * segundos)


def _yt_extraer_json(html, marca):
    """Objeto JSON que sigue a `marca` en el HTML (p. ej. 'var ytInitialData = ')."""
    if not isinstance(html, str):
        return None
    pos = html.find(marca)
    if pos < 0:
        return None
    inicio = html.find("{", pos + len(marca))
    if inicio < 0:
        return None
    try:
        objeto, _ = json.JSONDecoder().raw_decode(html, inicio)
    except ValueError:
        return None
    return objeto


def _yt_recorrer(datos, clave):
    """Genera los valores de todas las claves `clave` dentro de `datos`, en orden."""
    if isinstance(datos, dict):
        for k, v in datos.items():
            if k == clave:
                yield v
            if isinstance(v, (dict, list)):
                yield from _yt_recorrer(v, clave)
    elif isinstance(datos, list):
        for x in datos:
            yield from _yt_recorrer(x, clave)


def _yt_texto_runs(objeto):
    """Texto de {'simpleText': ...}, {'runs': [{'text': ...}]}, {'content': ...} o str."""
    if isinstance(objeto, str):
        return objeto
    if not isinstance(objeto, dict):
        return ""
    if isinstance(objeto.get("simpleText"), str):
        return objeto["simpleText"]
    runs = objeto.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text", "")) for r in runs if isinstance(r, dict))
    if isinstance(objeto.get("content"), str):
        return objeto["content"]
    return ""


def _yt_lockup_info(lv):
    """Video de un lockupViewModel (pestana Videos del canal) o None si no es un video."""
    if not isinstance(lv, dict):
        return None
    vid = lv.get("contentId")
    if not isinstance(vid, str) or not _RE_ID_VIDEO.match(vid):
        return None
    md = (lv.get("metadata") or {}).get("lockupMetadataViewModel") or {}
    titulo = _yt_texto_runs(md.get("title"))
    if not titulo:
        return None
    partes = []
    filas = ((md.get("metadata") or {}).get("contentMetadataViewModel") or {}).get(
        "metadataRows"
    ) or []
    for fila in filas:
        if not isinstance(fila, dict):
            continue
        for parte in fila.get("metadataParts") or []:
            if isinstance(parte, dict):
                texto = _yt_texto_runs(parte.get("text"))
                if texto:
                    partes.append(texto)
    fecha_rel = None
    vistas = None
    for parte in partes:
        bajo = parte.lower()
        if "hace" in bajo or bajo.endswith("ago"):
            fecha_rel = parte
        elif vistas is None and ("vista" in bajo or "view" in bajo):
            vistas = parsear_numero(parte)
    if vistas is None and partes and partes[0] != fecha_rel:
        vistas = parsear_numero(partes[0])
    return {"id": vid, "titulo": titulo, "canal": None, "fecha_rel": fecha_rel, "vistas": vistas}


def _yt_videos_de_respuesta(datos):
    """Videos (videoRenderer o lockupViewModel) presentes en una respuesta de YouTube."""
    videos = []
    for v in _yt_recorrer(datos, "videoRenderer"):
        if not isinstance(v, dict):
            continue
        vid = v.get("videoId")
        if not isinstance(vid, str) or not _RE_ID_VIDEO.match(vid):
            continue
        canal = _yt_texto_runs(v.get("ownerText")) or _yt_texto_runs(v.get("longBylineText"))
        videos.append(
            {
                "id": vid,
                "titulo": _yt_texto_runs(v.get("title")),
                "canal": canal or None,
                "fecha_rel": _yt_texto_runs(v.get("publishedTimeText")) or None,
                "vistas": parsear_numero(_yt_texto_runs(v.get("viewCountText")))
                if v.get("viewCountText")
                else None,
            }
        )
    for lv in _yt_recorrer(datos, "lockupViewModel"):
        info = _yt_lockup_info(lv)
        if info:
            videos.append(info)
    return videos


def _yt_shorts_de_respuesta(datos):
    """Shorts (shortsLockupViewModel) presentes en una respuesta de YouTube."""
    shorts = []
    for s in _yt_recorrer(datos, "shortsLockupViewModel"):
        if not isinstance(s, dict):
            continue
        entidad = s.get("entityId")
        if not isinstance(entidad, str) or "shorts-shelf-item-" not in entidad:
            continue
        vid = entidad.split("shorts-shelf-item-", 1)[1]
        if not _RE_ID_VIDEO.match(vid):
            continue
        overlay = s.get("overlayMetadata") or {}
        vistas = None
        for parte in (overlay.get("secondRow") or {}).get("metadataParts") or []:
            if isinstance(parte, dict):
                texto = _yt_texto_runs(parte.get("text"))
                if texto:
                    vistas = parsear_numero(texto)
                    break
        shorts.append(
            {
                "id": vid,
                "titulo": _yt_texto_runs(overlay.get("primaryText")),
                "vistas": vistas,
            }
        )
    return shorts


def _yt_posts_de_respuesta(datos):
    """Publicaciones de comunidad (backstagePostRenderer) de una respuesta de YouTube."""
    posts = []
    for p in _yt_recorrer(datos, "backstagePostRenderer"):
        if not isinstance(p, dict):
            continue
        pid = p.get("postId")
        if not isinstance(pid, str) or not pid:
            continue
        posts.append(
            {
                "id": pid,
                "texto": _yt_texto_runs(p.get("contentText")),
                "autor": _yt_texto_runs(p.get("authorText")) or None,
                "fecha_rel": _yt_texto_runs(p.get("publishedTimeText")) or None,
                "me_gusta": parsear_numero(_yt_texto_runs(p.get("voteCount")))
                if p.get("voteCount")
                else None,
            }
        )
    return posts


def _yt_metadatos_video(html):
    """Metadatos del video a partir del HTML de la pagina watch; None si no hay datos."""
    pr = _yt_extraer_json(html, "var ytInitialPlayerResponse = ")
    if not isinstance(pr, dict):
        return None
    datos = _yt_extraer_json(html, "var ytInitialData = ")
    vd = pr.get("videoDetails") or {}
    mf = (pr.get("microformat") or {}).get("playerMicroformatRenderer") or {}
    vid = vd.get("videoId")
    if not isinstance(vid, str) or not _RE_ID_VIDEO.match(vid):
        coincidencia = re.search(r"watch\?v=([A-Za-z0-9_-]{11})", html)
        if not coincidencia:
            return None
        vid = coincidencia.group(1)
    fecha_txt = mf.get("uploadDate") or mf.get("publishDate")
    if not fecha_txt:
        fecha_txt = (mf.get("liveBroadcastDetails") or {}).get("startTimestamp")
    fecha = parsear_fecha_iso(fecha_txt)
    handle = ""
    for patron in (r'"ownerProfileUrl":"([^"]+)"', r'"canonicalBaseUrl":"([^"]+)"'):
        coincidencia = re.search(patron, html)
        if coincidencia:
            handle = normalizar_usuario(coincidencia.group(1).replace("\\/", "/"))
            if handle:
                break
    autor = ("@" + handle) if handle else (vd.get("author") or None)
    me_gusta = None
    coincidencia = re.search(r'"likeCount":"(\d+)"', html)
    if coincidencia:
        me_gusta = parsear_numero(coincidencia.group(1))
    elif isinstance(datos, dict):
        for boton in _yt_recorrer(datos, "likeButtonViewModel"):
            for titulo in _yt_recorrer(boton, "title"):
                if isinstance(titulo, str) and titulo.strip():
                    me_gusta = parsear_numero(titulo)
                    break
            if me_gusta is not None:
                break
    comentarios = None
    if isinstance(datos, dict):
        for info in _yt_recorrer(datos, "contextualInfo"):
            valor = parsear_numero(_yt_texto_runs(info))
            if valor is not None:
                comentarios = valor
                break
    return {
        "id": vid,
        "titulo": vd.get("title") or "",
        "autor": autor,
        "handle": handle,
        "fecha": fecha,
        "vistas": parsear_numero(vd.get("viewCount")) if vd.get("viewCount") is not None else None,
        "me_gusta": me_gusta,
        "comentarios": comentarios,
        "url": f"{YT_BASE}/watch?v={vid}",
    }


def _yt_token_comentarios(datos):
    """Token de continuacion de la seccion de comentarios (ytInitialData)."""
    for seccion in _yt_recorrer(datos, "itemSectionRenderer"):
        if (
            not isinstance(seccion, dict)
            or seccion.get("sectionIdentifier") != "comment-item-section"
        ):
            continue
        for cont in _yt_recorrer(seccion, "continuationCommand"):
            if isinstance(cont, dict) and isinstance(cont.get("token"), str):
                return cont["token"]
    return None


def _yt_token_orden_recientes(datos):
    """Token del orden 'Mas recientes' en el menu de orden de comentarios, si aparece."""
    for menu in _yt_recorrer(datos, "sortFilterSubMenuRenderer"):
        if not isinstance(menu, dict):
            continue
        for item in menu.get("subMenuItems") or []:
            if not isinstance(item, dict) or item.get("selected"):
                continue
            titulo = normalizar_texto(_yt_texto_runs(item.get("title")))
            if "reciente" in titulo or "newest" in titulo:
                token = (
                    ((item.get("serviceEndpoint") or {}).get("continuationCommand") or {}).get(
                        "token"
                    )
                )
                if isinstance(token, str):
                    return token
    return None


def _yt_continuaciones_lista(datos, excluir=("commentRepliesRenderer",)):
    """continuationItemRenderer de la lista principal (ignora los de respuestas)."""
    if isinstance(datos, dict):
        for k, v in datos.items():
            if k in excluir:
                continue
            if k == "continuationItemRenderer":
                yield v
            if isinstance(v, (dict, list)):
                yield from _yt_continuaciones_lista(v, excluir)
    elif isinstance(datos, list):
        for x in datos:
            yield from _yt_continuaciones_lista(x, excluir)


def _yt_leer_pagina_comentarios(datos):
    """Comentarios, token siguiente y tokens de respuestas de una respuesta 'next'."""
    comentarios = []
    vistos = set()
    for payload in _yt_recorrer(datos, "commentEntityPayload"):
        if not isinstance(payload, dict):
            continue
        props = payload.get("properties") or {}
        cid = props.get("commentId")
        if not isinstance(cid, str) or not cid or cid in vistos:
            continue
        vistos.add(cid)
        contenido = props.get("content")
        if isinstance(contenido, dict):
            texto = str(contenido.get("content") or "")
        else:
            texto = str(contenido or "")
        autor = (payload.get("author") or {}).get("displayName") or None
        toolbar = payload.get("toolbar") or {}
        me_gusta = None
        if isinstance(toolbar, dict):
            for clave in ("likeCountA11y", "likeCountNotliked", "likeCountLiked"):
                valor = toolbar.get(clave)
                if isinstance(valor, str) and valor.strip():
                    me_gusta = parsear_numero(valor)
                    if me_gusta is not None:
                        break
        comentarios.append(
            {
                "id": cid,
                "texto": texto,
                "autor": autor,
                "fecha_rel": props.get("publishedTime") or "",
                "me_gusta": me_gusta,
                "reply_level": props.get("replyLevel") or 0,
            }
        )
    respuestas = []
    for hilo in _yt_recorrer(datos, "commentThreadRenderer"):
        if not isinstance(hilo, dict):
            continue
        replies = hilo.get("replies")
        if not isinstance(replies, dict):
            continue
        cid = (
            ((hilo.get("commentViewModel") or {}).get("commentViewModel") or {}).get("commentId")
        )
        for cont in _yt_recorrer(replies, "continuationCommand"):
            token = cont.get("token") if isinstance(cont, dict) else None
            if isinstance(token, str) and cid:
                respuestas.append({"comentario_id": cid, "token": token})
                break
    siguiente = None
    for cont in _yt_continuaciones_lista(datos):
        if not isinstance(cont, dict):
            continue
        token = (
            ((cont.get("continuationEndpoint") or {}).get("continuationCommand") or {}).get(
                "token"
            )
        )
        if isinstance(token, str):
            siguiente = token
    return {"comentarios": comentarios, "siguiente": siguiente, "respuestas": respuestas}


def _motivo_bloqueo_youtube(url, texto):
    """Motivo en espanol si la pagina es captcha/consentimiento; None si es normal."""
    bajo_url = (url or "").lower()
    bajo_texto = (texto or "").lower()
    if (
        "/sorry/" in bajo_url
        or "unusual traffic" in bajo_texto
        or "no es un robot" in bajo_texto
        or "not a robot" in bajo_texto
    ):
        return "captcha"
    if "consent.youtube.com" in bajo_url:
        return "bloqueo de la red"
    return None


def _yt_cabeceras(cfg):
    cliente = cfg.get("ctx", {}).get("client", {}) if isinstance(cfg, dict) else {}
    return {
        "Content-Type": "application/json",
        "X-YouTube-Client-Name": str(cfg.get("name", "")),
        "X-YouTube-Client-Version": str(cfg.get("ver", "")),
        "X-Goog-Visitor-Id": cliente.get("visitorData", "") or "",
        "Origin": YT_BASE,
        "Referer": YT_BASE + "/",
    }


def _yt_config_pagina(pagina):
    """Configuracion InnerTube (clave de API y contexto) de la pagina cargada."""
    try:
        cfg = pagina.evaluate(
            "() => { const c = (window.ytcfg && window.ytcfg.data_) ? window.ytcfg.data_ : null;"
            " if (!c) return null;"
            " return {key: c.INNERTUBE_API_KEY, ctx: c.INNERTUBE_CONTEXT,"
            " ver: c.INNERTUBE_CLIENT_VERSION, name: c.INNERTUBE_CONTEXT_CLIENT_NAME}; }"
        )
    except PlaywrightError:
        return None
    if not isinstance(cfg, dict) or not cfg.get("key") or not isinstance(cfg.get("ctx"), dict):
        return None
    return cfg


def _yt_post(contexto, cfg, endpoint, payload, pausador):
    """POST a la API interna de YouTube (InnerTube) con la sesion del navegador."""
    pausador.esperar()
    url = f"{YT_BASE}/youtubei/v1/{endpoint}?key={cfg.get('key', '')}&prettyPrint=false"
    try:
        respuesta = contexto.request.post(
            url,
            data=json.dumps(payload),
            headers=_yt_cabeceras(cfg),
            timeout=TIMEOUT_NAVEGACION_MS,
        )
    except PlaywrightError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    if respuesta.status in (429, 403):
        raise BloqueoRed("bloqueo de la red")
    if not respuesta.ok:
        raise BloqueoRed(f"sin respuesta (HTTP {respuesta.status})")
    try:
        return respuesta.json()
    except Exception as exc:
        raise BloqueoRed("sin respuesta (respuesta inválida)") from exc


def _yt_get_html(contexto, url, pausador):
    """HTML de una pagina de YouTube usando la sesion del navegador; None si no existe."""
    pausador.esperar()
    try:
        respuesta = contexto.request.get(
            url,
            headers={"Accept-Language": "es-CO,es;q=0.9"},
            timeout=TIMEOUT_NAVEGACION_MS,
        )
    except PlaywrightError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    if respuesta.status in (429, 403):
        raise BloqueoRed("bloqueo de la red")
    if respuesta.status in (404, 410):
        return None
    if not respuesta.ok:
        raise BloqueoRed(f"sin respuesta (HTTP {respuesta.status})")
    html = respuesta.text()
    motivo = _motivo_bloqueo_youtube(respuesta.url, html)
    if motivo:
        raise BloqueoRed(motivo)
    return html


def _yt_navegar(pagina, url, pausador):
    pausador.esperar()
    try:
        pagina.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_NAVEGACION_MS)
    except PlaywrightTimeoutError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    except PlaywrightError as exc:
        raise BloqueoRed("bloqueo de la red") from exc
    try:
        pagina.wait_for_timeout(1500)
    except PlaywrightError:
        pass


def _detectar_bloqueo_pagina(pagina):
    """Lanza BloqueoRed si la pagina visible es captcha o consentimiento."""
    try:
        url = pagina.url
        texto = pagina.evaluate(
            "() => (document.body ? document.body.innerText : '').slice(0, 20000)"
        )
    except PlaywrightError:
        return
    motivo = _motivo_bloqueo_youtube(url, texto)
    if motivo:
        raise BloqueoRed(motivo)


def _yt_agregar_de_datos(datos, tipo, origen, candidatos):
    """Agrega los elementos de una respuesta a `candidatos` (dict id -> candidato)."""
    if tipo == "videos":
        elementos = _yt_videos_de_respuesta(datos)
    elif tipo == "shorts":
        elementos = _yt_shorts_de_respuesta(datos)
    elif tipo == "posts":
        elementos = _yt_posts_de_respuesta(datos)
    else:
        elementos = []
    for item in elementos:
        ident = item.get("id")
        if not ident:
            continue
        actual = candidatos.get(ident)
        if actual is None:
            nuevo = dict(item)
            nuevo["origenes"] = {origen}
            nuevo["tipo"] = "post" if tipo == "posts" else ("short" if tipo == "shorts" else "video")
            nuevo["url"] = (
                f"{YT_BASE}/post/{ident}" if tipo == "posts" else f"{YT_BASE}/watch?v={ident}"
            )
            candidatos[ident] = nuevo
        else:
            actual["origenes"].add(origen)
            for clave, valor in item.items():
                if actual.get(clave) in (None, "") and valor not in (None, ""):
                    actual[clave] = valor


def _yt_listar(
    pagina, url, tipo, origen, candidatos, pausador, capturados, max_scrolls,
    navegar=True, hoy=None, corte_oficial=None,
):
    """Navega (si aplica) y hace scroll leyendo los elementos que carga YouTube.

    Con `corte_oficial` (cuenta oficial) deja de hacer scroll cuando lo nuevo ya es
    anterior a esa fecha (RF-22: solo interesan los ultimos 30 dias).
    """
    inicio_capturas = len(capturados)
    if navegar:
        _yt_navegar(pagina, url, pausador)
        _detectar_bloqueo_pagina(pagina)
    try:
        inicial = pagina.evaluate("() => window.ytInitialData || null")
    except PlaywrightError:
        inicial = None
    if inicial:
        _yt_agregar_de_datos(inicial, tipo, origen, candidatos)
    procesados = 0
    sin_nuevos = 0
    for _ in range(max_scrolls):
        antes = set(candidatos)
        pausador.esperar()
        try:
            pagina.mouse.wheel(0, 4000)
            pagina.wait_for_timeout(2000)
        except PlaywrightError as exc:
            raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
        while procesados < len(capturados) - inicio_capturas:
            datos = capturados[inicio_capturas + procesados]
            procesados += 1
            _yt_agregar_de_datos(datos, tipo, origen, candidatos)
        _detectar_bloqueo_pagina(pagina)
        nuevos = [candidatos[k] for k in candidatos if k not in antes]
        if not nuevos:
            sin_nuevos += 1
        else:
            sin_nuevos = 0
        if sin_nuevos >= 2:
            break
        if corte_oficial is not None and nuevos:
            fechas = [
                parsear_fecha_relativa_youtube(c.get("fecha_rel"), hoy)
                for c in nuevos
                if c.get("fecha_rel")
            ]
            fechas = [f for f in fechas if f is not None]
            if not fechas or max(fechas) < corte_oficial:
                break


def _registro_youtube_publicacion(meta, oficial):
    titulo = meta.get("titulo") or ""
    return {
        "red": "youtube",
        "tipo": "publicacion",
        "id_contenido": meta["id"],
        "id_publicacion": None,
        "url_publicacion": None,
        "cuenta_oficial": bool(oficial),
        "texto": titulo,
        "autor": meta.get("autor"),
        "fecha_publicacion": meta["fecha"],
        "url": meta["url"],
        "idioma": detectar_idioma(titulo),
        "me_gusta": meta.get("me_gusta"),
        "comentarios": meta.get("comentarios"),
        "compartidos": None,
        "vistas": meta.get("vistas"),
        "fecha_captura": ahora_utc(),
    }


def _yt_registrar_comentario(comentario, fecha, meta, oficial_pub, ventana, registrar):
    """Filtra (RF-2, RF-3, RF-6, RF-14) y registra un comentario ya parseado."""
    if fecha is None:
        registrar(None)
        return
    if not en_ventana(fecha, ventana):
        return
    texto = comentario.get("texto") or ""
    autor = comentario.get("autor")
    autor_oficial = es_cuenta_oficial("youtube", autor)
    if not (oficial_pub or menciona_yamaha(texto) or autor_oficial):
        return
    registrar(
        {
            "red": "youtube",
            "tipo": "comentario",
            "id_contenido": comentario["id"],
            "id_publicacion": meta["id"],
            "url_publicacion": meta["url"],
            "cuenta_oficial": bool(oficial_pub or autor_oficial),
            "texto": texto,
            "autor": autor,
            "fecha_publicacion": fecha,
            "url": f"{meta['url']}&lc={comentario['id']}",
            "idioma": detectar_idioma(texto),
            "me_gusta": comentario.get("me_gusta"),
            "comentarios": None,
            "compartidos": None,
            "vistas": None,
            "fecha_captura": ahora_utc(),
        }
    )


def _yt_leer_comentarios(contexto, cfg, token_inicial, meta, oficial_pub, ventana, hoy, pausador, registrar):
    """Lee comentarios del video/post (orden mas recientes) y registra los de la ventana."""
    datos = _yt_post(contexto, cfg, "next", {"context": cfg["ctx"], "continuation": token_inicial}, pausador)
    token_recientes = _yt_token_orden_recientes(datos) if isinstance(datos, dict) else None
    if token_recientes:
        datos = _yt_post(
            contexto, cfg, "next", {"context": cfg["ctx"], "continuation": token_recientes}, pausador
        )
    inicio_ventana = ventana[0]
    for _ in range(_YT_MAX_PAGINAS_COMENTARIOS):
        if not isinstance(datos, dict):
            break
        pagina = _yt_leer_pagina_comentarios(datos)
        fechas = []
        for comentario in pagina["comentarios"]:
            fecha = parsear_fecha_relativa_youtube(comentario["fecha_rel"], hoy)
            if fecha is not None:
                fechas.append(fecha)
            _yt_registrar_comentario(comentario, fecha, meta, oficial_pub, ventana, registrar)
        for respuesta in pagina["respuestas"]:
            datos_resp = _yt_post(
                contexto, cfg, "next",
                {"context": cfg["ctx"], "continuation": respuesta["token"]},
                pausador,
            )
            if not isinstance(datos_resp, dict):
                continue
            for comentario in _yt_leer_pagina_comentarios(datos_resp)["comentarios"]:
                fecha = parsear_fecha_relativa_youtube(comentario["fecha_rel"], hoy)
                _yt_registrar_comentario(comentario, fecha, meta, oficial_pub, ventana, registrar)
        siguiente = pagina["siguiente"]
        if not siguiente:
            break
        if token_recientes and fechas and min(fechas) < inicio_ventana:
            break
        datos = _yt_post(contexto, cfg, "next", {"context": cfg["ctx"], "continuation": siguiente}, pausador)


def _yt_debe_revisar_comentarios(fecha, ventana, hoy, oficial, de_busqueda):
    """True si la publicacion aporta comentarios: en ventana, o en los ultimos 30 dias
    siendo de cuenta oficial o resultado de la busqueda (RF-4, RF-22)."""
    if fecha is None:
        return False
    if en_ventana(fecha, ventana):
        return True
    return bool(oficial or de_busqueda) and en_ventana_oficial(fecha, hoy)


def _yt_procesar_video(contexto, cfg, cand, ventana, hoy, pausador, registrar):
    """Lee un video/short: registra la publicacion en ventana y sus comentarios (RF-4, RF-22)."""
    html = _yt_get_html(contexto, cand["url"], pausador)
    if html is None:
        return None
    meta = _yt_metadatos_video(html)
    if meta is None or meta.get("fecha") is None:
        registrar(None)
        return None
    fecha = meta["fecha"]
    oficial = es_cuenta_oficial("youtube", meta.get("handle")) or es_cuenta_oficial(
        "youtube", meta.get("autor")
    )
    en_rango = en_ventana(fecha, ventana)
    if en_rango:
        registrar(_registro_youtube_publicacion(meta, oficial))
    de_busqueda = YT_ORIGEN_BUSQUEDA in cand.get("origenes", set())
    if _yt_debe_revisar_comentarios(fecha, ventana, hoy, oficial, de_busqueda):
        datos = _yt_extraer_json(html, "var ytInitialData = ")
        token = _yt_token_comentarios(datos) if isinstance(datos, dict) else None
        if token:
            _yt_leer_comentarios(
                contexto, cfg, token, meta, oficial, ventana, hoy, pausador, registrar
            )
    return fecha


def _yt_procesar_post(contexto, cfg, cand, ventana, hoy, pausador, registrar):
    """Lee una publicacion de comunidad de la cuenta oficial y sus comentarios."""
    html = _yt_get_html(contexto, cand["url"], pausador)
    if html is None:
        return None
    datos = _yt_extraer_json(html, "var ytInitialData = ")
    if not isinstance(datos, dict):
        registrar(None)
        return None
    info = None
    for post in _yt_recorrer(datos, "backstagePostRenderer"):
        if isinstance(post, dict) and post.get("postId") == cand["id"]:
            info = post
            break
    if info is None:
        registrar(None)
        return None
    texto = _yt_texto_runs(info.get("contentText")) or cand.get("texto") or ""
    fecha_rel = _yt_texto_runs(info.get("publishedTimeText")) or cand.get("fecha_rel")
    fecha = parsear_fecha_relativa_youtube(fecha_rel, hoy)
    if fecha is None:
        registrar(None)
        return None
    me_gusta = cand.get("me_gusta")
    if info.get("voteCount") is not None:
        me_gusta = parsear_numero(_yt_texto_runs(info.get("voteCount")))
    meta = {
        "id": cand["id"],
        "url": cand["url"],
        "titulo": texto,
        "me_gusta": me_gusta,
        "comentarios": None,
    }
    en_rango = en_ventana(fecha, ventana)
    if en_rango:
        registrar(
            {
                "red": "youtube",
                "tipo": "publicacion",
                "id_contenido": meta["id"],
                "id_publicacion": None,
                "url_publicacion": None,
                "cuenta_oficial": True,
                "texto": texto,
                "autor": _yt_texto_runs(info.get("authorText")) or cand.get("autor") or "@YamahaMotorColombia",
                "fecha_publicacion": fecha,
                "url": meta["url"],
                "idioma": detectar_idioma(texto),
                "me_gusta": me_gusta,
                "comentarios": None,
                "compartidos": None,
                "vistas": None,
                "fecha_captura": ahora_utc(),
            }
        )
    if _yt_debe_revisar_comentarios(fecha, ventana, hoy, True, False):
        token = _yt_token_comentarios(datos)
        if token:
            _yt_leer_comentarios(contexto, cfg, token, meta, True, ventana, hoy, pausador, registrar)
    return fecha


def _yt_clave_orden(cand, hoy):
    """Mas recientes primero; sin fecha relativa conocida, al final."""
    fecha = parsear_fecha_relativa_youtube(cand.get("fecha_rel"), hoy) if cand.get("fecha_rel") else None
    if fecha is None:
        return (1, 0.0)
    return (0, -fecha.timestamp())


def extraer_youtube(contexto, ventana, hoy, pausador, registrar):
    """Extrae publicaciones y comentarios de YouTube hacia la ventana vigente."""
    pagina = contexto.new_page()
    capturados = []

    def _al_recibir(respuesta):
        try:
            if "/youtubei/v1/" in respuesta.url and respuesta.ok:
                capturados.append(respuesta.json())
        except Exception:
            pass

    try:
        pagina.on("response", _al_recibir)
        candidatos = {}
        _yt_navegar(pagina, YT_BUSQUEDA, pausador)
        _detectar_bloqueo_pagina(pagina)
        cfg = _yt_config_pagina(pagina)
        if not cfg:
            raise BloqueoRed("bloqueo de la red")
        _yt_listar(
            pagina, YT_BUSQUEDA, "videos", YT_ORIGEN_BUSQUEDA, candidatos, pausador,
            capturados, _YT_MAX_SCROLLS_BUSQUEDA, navegar=False, hoy=hoy,
        )
        corto_plazo = hoy - timedelta(days=DIAS_CUENTAS_OFICIALES)
        for ruta, tipo, scrolls in (
            ("videos", "videos", _YT_MAX_SCROLLS_CANAL),
            ("shorts", "shorts", 2),
            ("posts", "posts", 4),
        ):
            _yt_listar(
                pagina, f"{YT_CUENTA}/{ruta}", tipo, YT_ORIGEN_OFICIAL, candidatos, pausador,
                capturados, scrolls, hoy=hoy, corte_oficial=corto_plazo,
            )
        # Solo interesan videos/posts con fecha relativa dentro de los ultimos 30 dias;
        # los de fecha relativa mas antigua no pueden aportar publicacion ni comentarios.
        vigentes = []
        for cand in candidatos.values():
            if cand.get("tipo") != "short" and cand.get("fecha_rel"):
                fecha_rel = parsear_fecha_relativa_youtube(cand["fecha_rel"], hoy)
                if fecha_rel is not None and not en_ventana_oficial(fecha_rel, hoy):
                    continue
            vigentes.append(cand)
        shorts = [c for c in vigentes if c.get("tipo") == "short"]
        resto = [c for c in vigentes if c.get("tipo") != "short"]
        resto.sort(key=lambda c: _yt_clave_orden(c, hoy))
        for cand in resto:
            if cand.get("tipo") == "post":
                _yt_procesar_post(contexto, cfg, cand, ventana, hoy, pausador, registrar)
            else:
                _yt_procesar_video(contexto, cfg, cand, ventana, hoy, pausador, registrar)
        # Shorts: la pestana no muestra fecha; se leen en orden hasta encontrar 2 seguidos con mas de 30 dias.
        seguidos_viejos = 0
        for cand in shorts:
            fecha = _yt_procesar_video(contexto, cfg, cand, ventana, hoy, pausador, registrar)
            if fecha is None:
                continue
            if fecha < corto_plazo:
                seguidos_viejos += 1
                if seguidos_viejos >= 2:
                    break
            else:
                seguidos_viejos = 0
    finally:
        try:
            pagina.close()
        except PlaywrightError:
            pass


EXTRACTORES["youtube"] = extraer_youtube


# --- Extractor X (T7) --------------------------------------------------------------

X_BASE = "https://x.com"
X_CUENTA = X_BASE + "/yamahacolombia"
X_ORIGEN_BUSQUEDA = "busqueda"
X_ORIGEN_OFICIAL = "oficial"
_X_MAX_SCROLLS_BUSQUEDA = 25
_X_MAX_SCROLLS_CUENTA = 10
_X_MAX_SCROLLS_DETALLE = 8
_RE_X_STATUS = re.compile(r"/([A-Za-z0-9_]{1,15})/status/(\d+)")
_X_RUTAS_NO_USUARIO = {
    "i", "home", "search", "explore", "notifications", "messages", "settings",
    "intent", "share", "hashtag", "compose", "login", "signup", "tos", "privacy",
}


def _cookie_sesion(cookies, nombre):
    """True si la lista de cookies del contexto trae `nombre` con valor no vacio."""
    if not isinstance(cookies, list):
        return False
    for cookie in cookies:
        if isinstance(cookie, dict) and cookie.get("name") == nombre and cookie.get("value"):
            return True
    return False


def _x_url_busqueda(fecha):
    """URL de busqueda de X en 'Mas recientes' con since: a nivel de dia."""
    consulta = f"{TERMINO} since:{fecha.strftime('%Y-%m-%d')}"
    return f"{X_BASE}/search?q={quote(consulta, safe='')}&src=typed_query&f=live"


def _x_partir_href(href):
    """'/usuario/status/123' o URL completa -> (usuario, id) ; invalido -> None."""
    if not isinstance(href, str) or not href.strip():
        return None
    ruta = href.strip()
    if "://" in ruta:
        ruta = urlparse(ruta).path
    coincidencia = _RE_X_STATUS.search(ruta)
    if not coincidencia:
        return None
    handle = coincidencia.group(1).lower()
    if handle in _X_RUTAS_NO_USUARIO:
        return None
    return handle, coincidencia.group(2)


def _x_metricas(metricas):
    """Etiquetas de metricas de X (aria-label/texto) -> enteros o None."""
    resultado = {"me_gusta": None, "comentarios": None, "compartidos": None, "vistas": None}
    if not isinstance(metricas, dict):
        return resultado
    mapa = {
        "me_gusta": "me_gusta",
        "respuestas": "comentarios",
        "republicaciones": "compartidos",
        "vistas": "vistas",
    }
    for clave_origen, clave_destino in mapa.items():
        valor = metricas.get(clave_origen)
        if isinstance(valor, str) and any(c.isdigit() for c in valor):
            numero = parsear_numero(valor)
            if numero is not None:
                resultado[clave_destino] = numero
    return resultado


_RE_X_TIEMPO_RELATIVO = re.compile(r"^(\d+)\s*([smhd])$")
_RE_X_TIEMPO_FECHA = re.compile(r"^([a-z]{3,4})\.?\s+(\d{1,2})(?:,?\s+(\d{4}))?$")
_RE_X_TIEMPO_FECHA_ES = re.compile(r"^(\d{1,2})\s+([a-z]{3,4})\.?(?:,?\s+(\d{4}))?$")
_X_MESES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "ene": 1, "abr": 4, "ago": 8, "dic": 12,
}
_X_UNIDADES = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def _x_fecha_de_texto(texto, ahora):
    """Fecha de X en texto ('25s', '8m', 'Dec 28', 'Dec 28, 2025') -> datetime UTC naive."""
    if not isinstance(texto, str):
        return None
    limpio = texto.strip().lower()
    relativo = _RE_X_TIEMPO_RELATIVO.match(limpio)
    if relativo:
        unidad = _X_UNIDADES[relativo.group(2)]
        return (ahora - timedelta(**{unidad: int(relativo.group(1))})).replace(microsecond=0)
    absoluta = _RE_X_TIEMPO_FECHA.match(limpio)
    if absoluta:
        mes, dia, anio_texto = absoluta.group(1), absoluta.group(2), absoluta.group(3)
    else:
        absoluta = _RE_X_TIEMPO_FECHA_ES.match(limpio)
        if not absoluta:
            return None
        dia, mes, anio_texto = absoluta.group(1), absoluta.group(2), absoluta.group(3)
    if mes[:3] not in _X_MESES:
        return None
    anio = int(anio_texto) if anio_texto else ahora.year
    try:
        fecha = datetime(anio, _X_MESES[mes[:3]], int(dia), 12, 0, 0)
    except ValueError:
        return None
    if anio_texto is None and fecha > ahora:
        fecha = fecha.replace(year=anio - 1)
    return fecha


def _x_tweet_de_dom(item):
    """Normaliza un tweet extraido del DOM; None si no tiene enlace de estado valido."""
    if not isinstance(item, dict):
        return None
    partes = _x_partir_href(item.get("href"))
    if partes is None:
        return None
    handle, ident = partes
    texto = " ".join(str(item.get("texto") or "").split())
    metricas = _x_metricas(item.get("metricas"))
    contexto = normalizar_texto(item.get("contexto"))
    es_repost = any(p in contexto for p in ("repost", "reenviad", "retweet"))
    return {
        "id": ident,
        "handle": handle,
        "autor": "@" + handle,
        "texto": texto,
        "fecha": parsear_fecha_iso(item.get("datetime"))
        or _x_fecha_de_texto(item.get("tiempo"), ahora_utc()),
        "url": f"{X_BASE}/{handle}/status/{ident}",
        "me_gusta": metricas["me_gusta"],
        "comentarios": metricas["comentarios"],
        "compartidos": metricas["compartidos"],
        "vistas": metricas["vistas"],
        "es_repost": es_repost,
    }


def _x_registro_publicacion(tweet, oficial):
    """Registro de publicacion (tweet) con el esquema de la tabla."""
    return {
        "red": "x",
        "tipo": "publicacion",
        "id_contenido": tweet["id"],
        "id_publicacion": None,
        "url_publicacion": None,
        "cuenta_oficial": bool(oficial),
        "texto": tweet.get("texto") or "",
        "autor": tweet.get("autor"),
        "fecha_publicacion": tweet["fecha"],
        "url": tweet["url"],
        "idioma": detectar_idioma(tweet.get("texto") or ""),
        "me_gusta": tweet.get("me_gusta"),
        "comentarios": tweet.get("comentarios"),
        "compartidos": tweet.get("compartidos"),
        "vistas": tweet.get("vistas"),
        "fecha_captura": ahora_utc(),
    }


def _x_registrar_respuesta(respuesta, raiz, oficial_pub, ventana, registrar):
    """Filtra (RF-2, RF-3, RF-6, RF-14) y registra una respuesta a `raiz`."""
    if respuesta.get("es_repost"):
        return
    fecha = respuesta.get("fecha")
    if fecha is None:
        registrar(None)
        return
    if not en_ventana(fecha, ventana):
        return
    texto = respuesta.get("texto") or ""
    autor = respuesta.get("autor")
    autor_oficial = es_cuenta_oficial("x", respuesta.get("handle") or autor)
    if not (oficial_pub or menciona_yamaha(texto) or autor_oficial):
        return
    registrar(
        {
            "red": "x",
            "tipo": "comentario",
            "id_contenido": respuesta["id"],
            "id_publicacion": raiz["id"],
            "url_publicacion": raiz["url"],
            "cuenta_oficial": bool(oficial_pub or autor_oficial),
            "texto": texto,
            "autor": autor,
            "fecha_publicacion": fecha,
            "url": respuesta["url"],
            "idioma": detectar_idioma(texto),
            "me_gusta": respuesta.get("me_gusta"),
            "comentarios": respuesta.get("comentarios"),
            "compartidos": respuesta.get("compartidos"),
            "vistas": respuesta.get("vistas"),
            "fecha_captura": ahora_utc(),
        }
    )


def _x_motivo_bloqueo(url, texto, estado=None):
    """Motivo en espanol si X muestra login, captcha o limite; None si es normal."""
    bajo_url = (url or "").lower()
    bajo_texto = (texto or "").lower()
    if any(
        p in bajo_url
        for p in ("/i/flow/login", "/login", "/i/flow/signup", "/account/login")
    ):
        return "sesión no iniciada"
    if "/account/access" in bajo_url or any(
        p in bajo_texto
        for p in (
            "verify you are human",
            "confirma que eres humano",
            "verifica que eres humano",
            "captcha",
            "arkose",
        )
    ):
        return "captcha"
    if estado in (401, 403, 429) or any(
        p in bajo_texto
        for p in ("rate limit exceeded", "límite de velocidad", "limite de velocidad", "too many requests")
    ):
        return "bloqueo de la red"
    return None


_JS_X_LEER_TWEETS = r"""
() => {
  const textoConEmojis = (el) => {
    if (!el) return "";
    let salida = "";
    const recorrer = (n) => {
      if (n.nodeType === Node.TEXT_NODE) { salida += n.textContent; return; }
      if (n.nodeType !== Node.ELEMENT_NODE) return;
      if (n.tagName === "IMG") { salida += n.getAttribute("alt") || ""; return; }
      if (n.tagName === "BR") { salida += "\n"; return; }
      for (const hijo of n.childNodes) recorrer(hijo);
    };
    recorrer(el);
    return salida;
  };
  const articulos = [];
  for (const art of document.querySelectorAll("article")) {
    if (art.parentElement && art.parentElement.closest("article")) continue;
    articulos.push(art);
  }
  return articulos.map((art) => {
    const enlaces = [...art.querySelectorAll('a[href*="/status/"]')];
    const enlace = enlaces.find((a) => /\d/.test(a.innerText || "") && (a.innerText || "").length < 20) || enlaces[0] || null;
    const href = enlace ? enlace.getAttribute("href") : null;
    const tiempoEl = (enlace && enlace.querySelector("time")) || art.querySelector("time[datetime]");
    const metricas = {};
    const leerMetrica = (clave, selectores) => {
      for (const sel of selectores) {
        const el = art.querySelector(sel);
        if (!el) continue;
        const etiqueta = (el.getAttribute("aria-label") || "").trim();
        const texto = (el.innerText || "").trim();
        if (/\d/.test(etiqueta)) { metricas[clave] = etiqueta; return; }
        if (/\d/.test(texto)) { metricas[clave] = texto; return; }
      }
    };
    leerMetrica("respuestas", ['button[data-testid="reply"]']);
    leerMetrica("republicaciones", ['button[data-testid="retweet"]', 'button[data-testid="unretweet"]']);
    leerMetrica("me_gusta", ['button[data-testid="like"]', 'button[data-testid="unlike"]']);
    for (const boton of art.querySelectorAll("button[aria-label]")) {
      const etiqueta = (boton.getAttribute("aria-label") || "").trim();
      if (!/\d/.test(etiqueta)) continue;
      if (/repl/i.test(etiqueta)) { if (!metricas.respuestas) metricas.respuestas = etiqueta; }
      else if (/repost|retweet/i.test(etiqueta)) { if (!metricas.republicaciones) metricas.republicaciones = etiqueta; }
      else if (/like/i.test(etiqueta)) { if (!metricas.me_gusta) metricas.me_gusta = etiqueta; }
    }
    const vistas = art.querySelector('a[href*="/analytics"]');
    if (vistas) {
      const etiqueta = (vistas.getAttribute("aria-label") || "").trim();
      const texto = (vistas.innerText || "").trim();
      if (/\d/.test(etiqueta)) metricas.vistas = etiqueta;
      else if (/\d/.test(texto)) metricas.vistas = texto;
    }
    const contextoEl = art.querySelector('[data-testid="socialContext"]');
    return {
      href: href,
      datetime: tiempoEl ? tiempoEl.getAttribute("datetime") : null,
      tiempo: enlace ? (enlace.innerText || "").trim() : "",
      texto: textoConEmojis(art.querySelector('[data-testid="tweetText"]') || art.querySelector("div[lang]")),
      contexto: contextoEl ? contextoEl.innerText : "",
      metricas: metricas,
    };
  });
}
"""


def _x_texto_pagina(pagina):
    try:
        return pagina.evaluate(
            "() => (document.body ? document.body.innerText : '').slice(0, 20000)"
        )
    except PlaywrightError:
        return ""


def _x_detectar_bloqueo(pagina, estado=None):
    """Lanza BloqueoRed si la pagina de X es login, captcha o limite."""
    try:
        url = pagina.url
    except PlaywrightError:
        url = ""
    motivo = _x_motivo_bloqueo(url, _x_texto_pagina(pagina), estado)
    if motivo:
        raise BloqueoRed(motivo)
    try:
        if pagina.query_selector('[data-testid="loginForm"]'):
            raise BloqueoRed("sesión no iniciada")
    except PlaywrightError:
        pass


def _x_navegar(pagina, url, pausador):
    pausador.esperar()
    estado = None
    try:
        respuesta = pagina.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_NAVEGACION_MS)
        estado = respuesta.status if respuesta is not None else None
    except PlaywrightTimeoutError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    except PlaywrightError as exc:
        raise BloqueoRed("bloqueo de la red") from exc
    try:
        pagina.wait_for_timeout(2500)
    except PlaywrightError:
        pass
    _x_detectar_bloqueo(pagina, estado)
    return estado


def _x_leer_tweets(pagina):
    try:
        brutos = pagina.evaluate(_JS_X_LEER_TWEETS)
    except PlaywrightError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    tweets = []
    for bruto in brutos or []:
        tweet = _x_tweet_de_dom(bruto)
        if tweet is not None:
            tweets.append(tweet)
    return tweets


def _x_agregar_candidatos(tweets, origen, candidatos):
    """Agrega tweets (sin reposts) a `candidatos` (dict id -> tweet); devuelve los nuevos."""
    nuevos = []
    for tweet in tweets:
        if tweet.get("es_repost"):
            continue
        ident = tweet["id"]
        actual = candidatos.get(ident)
        if actual is None:
            nuevo = dict(tweet)
            nuevo["origenes"] = {origen}
            candidatos[ident] = nuevo
            nuevos.append(nuevo)
        else:
            actual["origenes"].add(origen)
            for clave in ("texto", "fecha", "me_gusta", "comentarios", "compartidos", "vistas"):
                if actual.get(clave) in (None, "") and tweet.get(clave) not in (None, ""):
                    actual[clave] = tweet[clave]
    return nuevos


def _x_listar(pagina, url, origen, candidatos, pausador, corte, max_scrolls):
    """Abre la pagina, hace scroll y agrega tweets; para si no hay nuevos o pasa `corte`."""
    _x_navegar(pagina, url, pausador)
    try:
        pagina.wait_for_selector("article", timeout=6000)
    except PlaywrightTimeoutError:
        pass
    except PlaywrightError:
        pass
    sin_nuevos = 0
    for intento in range(max_scrolls + 1):
        if intento > 0:
            pausador.esperar()
            try:
                pagina.mouse.wheel(0, 4000)
                pagina.wait_for_timeout(2000)
            except PlaywrightError as exc:
                raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
            _x_detectar_bloqueo(pagina)
        nuevos = _x_agregar_candidatos(_x_leer_tweets(pagina), origen, candidatos)
        if not nuevos:
            sin_nuevos += 1
            if sin_nuevos >= 2:
                break
            continue
        sin_nuevos = 0
        if corte is not None:
            fechas = [t["fecha"] for t in nuevos if t.get("fecha") is not None]
            if fechas and len(fechas) == len(nuevos) and max(fechas) < corte:
                break


def _x_leer_respuestas(pagina, cand, oficial, ventana, pausador, registrar):
    """Abre el detalle del tweet y registra las respuestas (tweets posteriores al foco)."""
    _x_navegar(pagina, cand["url"], pausador)
    vistos = set()
    sin_nuevos = 0
    for intento in range(_X_MAX_SCROLLS_DETALLE + 1):
        if intento > 0:
            pausador.esperar()
            try:
                pagina.mouse.wheel(0, 4000)
                pagina.wait_for_timeout(2000)
            except PlaywrightError as exc:
                raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
            _x_detectar_bloqueo(pagina)
        tweets = _x_leer_tweets(pagina)
        indice_raiz = None
        for i, tweet in enumerate(tweets):
            if tweet["id"] == cand["id"]:
                indice_raiz = i
                break
        if indice_raiz is None:
            # Sin el tweet foco en pantalla: solo los posteriores por fecha (no ancestros).
            fecha_raiz = cand.get("fecha")
            posteriores = [
                t
                for t in tweets
                if t["id"] != cand["id"]
                and fecha_raiz is not None
                and (t.get("fecha") is None or t["fecha"] >= fecha_raiz)
            ]
        else:
            posteriores = tweets[indice_raiz + 1:]
        nuevos = 0
        for tweet in posteriores:
            if tweet["id"] in vistos:
                continue
            vistos.add(tweet["id"])
            nuevos += 1
            _x_registrar_respuesta(tweet, cand, oficial, ventana, registrar)
        if nuevos == 0:
            sin_nuevos += 1
            if sin_nuevos >= 2:
                break
        else:
            sin_nuevos = 0


def _x_clave_orden(cand):
    """Mas recientes primero; sin fecha conocida, al final."""
    fecha = cand.get("fecha")
    if fecha is None:
        return (1, 0.0)
    return (0, -fecha.timestamp())


def extraer_x(contexto, ventana, hoy, pausador, registrar):
    """Extrae tweets y respuestas de X hacia la ventana vigente (RF-1..RF-4, RF-22)."""
    try:
        cookies = contexto.cookies(["https://x.com"])
    except PlaywrightError as exc:
        raise BloqueoRed("bloqueo de la red") from exc
    if not _cookie_sesion(cookies, "auth_token"):
        raise BloqueoRed("sesión no iniciada")
    pagina = contexto.new_page()
    try:
        candidatos = {}
        corte_busqueda = ventana[0] - timedelta(days=2)
        _x_listar(
            pagina,
            _x_url_busqueda(ventana[0] - timedelta(days=1)),
            X_ORIGEN_BUSQUEDA,
            candidatos,
            pausador,
            corte_busqueda,
            _X_MAX_SCROLLS_BUSQUEDA,
        )
        corte_oficial = hoy - timedelta(days=DIAS_CUENTAS_OFICIALES_X)
        _x_listar(
            pagina,
            X_CUENTA,
            X_ORIGEN_OFICIAL,
            candidatos,
            pausador,
            corte_oficial,
            _X_MAX_SCROLLS_CUENTA,
        )
        for cand in sorted(candidatos.values(), key=_x_clave_orden):
            fecha = cand.get("fecha")
            if fecha is None:
                registrar(None)
                continue
            oficial = es_cuenta_oficial("x", cand.get("handle"))
            dias = DIAS_CUENTAS_OFICIALES_X if oficial else DIAS_CUENTAS_OFICIALES
            if not en_ventana_oficial(fecha, hoy, dias):
                continue
            ventana_comentarios = (hoy - timedelta(days=dias), ventana[1]) if oficial else ventana
            if en_ventana(fecha, ventana):
                registrar(_x_registro_publicacion(cand, oficial))
            # Optimizacion: con 0 respuestas visibles en el listado no hay comentarios que leer.
            if cand.get("comentarios") != 0:
                _x_leer_respuestas(pagina, cand, oficial, ventana_comentarios, pausador, registrar)
    finally:
        try:
            pagina.close()
        except PlaywrightError:
            pass


EXTRACTORES["x"] = extraer_x


# --- Extractor Instagram (T8) -----------------------------------------------------

IG_BASE = "https://www.instagram.com"
IG_CUENTA = IG_BASE + "/yamahacolombia/"
IG_HASHTAGS = (
    IG_BASE + "/explore/tags/yamaha/",
    IG_BASE + "/explore/tags/yamahacolombia/",
)
IG_ORIGEN_CUENTA = "cuenta_oficial"
IG_ORIGEN_HASHTAG = "hashtag"
_IG_MAX_SCROLLS_CUENTA = 6
_IG_MAX_SCROLLS_HASHTAG = 2
_IG_MAX_CANDIDATOS_HASHTAG = 24
_IG_ESPERA_MS = 4000
_IG_ESPERA_SCROLL_MS = 2500
_IG_PRIMEROS_SIN_CORTE = 3
_RE_IG_PUBLICACION = re.compile(r"/(?:p|reel|tv)/([A-Za-z0-9_-]+)")


def _ig_shortcode_de_href(href):
    """Shortcode de un enlace /p/<code>/ o /reel/<code>/; invalido -> None."""
    if not isinstance(href, str) or not href.strip():
        return None
    ruta = href.strip()
    if "://" in ruta:
        ruta = urlparse(ruta).path
    coincidencia = _RE_IG_PUBLICACION.search(ruta)
    return coincidencia.group(1) if coincidencia else None


def _ig_fecha_epoch(valor):
    """Timestamp Unix (int o str) -> datetime UTC naive; invalido -> None."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, str) and valor.strip().isdigit():
        valor = int(valor.strip())
    if not isinstance(valor, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(valor, tz=timezone.utc).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None


def _ig_agregar_enlaces(hrefs, origen, candidatos):
    """Agrega shortcodes de una pagina a `candidatos`; devuelve los candidatos nuevos."""
    nuevos = []
    for href in hrefs or []:
        shortcode = _ig_shortcode_de_href(href)
        if shortcode is None:
            continue
        actual = candidatos.get(shortcode)
        if actual is None:
            nuevo = {
                "shortcode": shortcode,
                "url": f"{IG_BASE}/p/{shortcode}/",
                "origenes": {origen},
            }
            candidatos[shortcode] = nuevo
            nuevos.append(nuevo)
        else:
            actual["origenes"].add(origen)
    return nuevos


def _ig_extraer_media(scripts):
    """Busca en los JSON incrustados el dict de la publicacion (taken_at + code)."""
    if not isinstance(scripts, list):
        return None
    for texto in scripts:
        if not isinstance(texto, str) or "taken_at" not in texto:
            continue
        try:
            objeto = json.loads(texto)
        except (ValueError, TypeError):
            continue
        pila = [objeto]
        while pila:
            actual = pila.pop()
            if isinstance(actual, dict):
                if (
                    isinstance(actual.get("code"), str)
                    and isinstance(actual.get("taken_at"), (int, float))
                    and not isinstance(actual.get("taken_at"), bool)
                    and ("like_count" in actual or "comment_count" in actual)
                ):
                    return actual
                pila.extend(actual.values())
            elif isinstance(actual, list):
                pila.extend(actual)
    return None


def _ig_extraer_comentarios(scripts):
    """Comentarios (nodos con pk, created_at, text) incrustados en los JSON de la pagina."""
    comentarios = []
    vistos = set()
    if not isinstance(scripts, list):
        return comentarios
    for texto in scripts:
        if not isinstance(texto, str) or "comment_like_count" not in texto:
            continue
        try:
            objeto = json.loads(texto)
        except (ValueError, TypeError):
            continue
        pila = [objeto]
        while pila:
            actual = pila.pop()
            if isinstance(actual, dict):
                if (
                    "comment_like_count" in actual
                    and "created_at" in actual
                    and "text" in actual
                ):
                    cid = actual.get("pk") or actual.get("id")
                    clave = (str(cid) if cid else None, actual.get("created_at"), actual.get("text"))
                    if clave not in vistos:
                        vistos.add(clave)
                        usuario = actual.get("user")
                        handle = (
                            usuario.get("username")
                            if isinstance(usuario, dict) and isinstance(usuario.get("username"), str)
                            else None
                        )
                        comentarios.append(
                            {
                                "id": str(cid) if cid else None,
                                "handle": handle.lower() if handle else None,
                                "autor": ("@" + handle) if handle else None,
                                "texto": actual.get("text") or "",
                                "fecha": _ig_fecha_epoch(actual.get("created_at")),
                                "me_gusta": actual.get("comment_like_count"),
                            }
                        )
                    continue
                pila.extend(actual.values())
            elif isinstance(actual, list):
                pila.extend(actual)
    comentarios.sort(key=lambda c: (c.get("fecha") or datetime.min, c.get("id") or ""))
    return comentarios


def _ig_publicacion_de_media(media):
    """Normaliza el dict de media de Instagram a publicacion con los campos de la app."""
    code = media.get("code") or ""
    usuario = media.get("user")
    handle = (
        usuario.get("username")
        if isinstance(usuario, dict) and isinstance(usuario.get("username"), str)
        else None
    )
    caption = media.get("caption")
    if isinstance(caption, dict):
        texto = caption.get("text") or ""
    elif isinstance(caption, str):
        texto = caption
    else:
        texto = ""
    return {
        "shortcode": code,
        "handle": handle.lower() if handle else None,
        "autor": ("@" + handle) if handle else None,
        "texto": texto,
        "fecha": _ig_fecha_epoch(media.get("taken_at")),
        "me_gusta": media.get("like_count"),
        "comentarios": media.get("comment_count"),
        "vistas": None,
        "url": f"{IG_BASE}/p/{code}/",
    }


def _ig_registro_publicacion(pub, oficial):
    """Registro de publicacion de Instagram con el esquema de la tabla."""
    return {
        "red": "instagram",
        "tipo": "publicacion",
        "id_contenido": pub["shortcode"],
        "id_publicacion": None,
        "url_publicacion": None,
        "cuenta_oficial": bool(oficial),
        "texto": pub.get("texto") or "",
        "autor": pub.get("autor"),
        "fecha_publicacion": pub["fecha"],
        "url": pub["url"],
        "idioma": detectar_idioma(pub.get("texto") or ""),
        "me_gusta": pub.get("me_gusta"),
        "comentarios": pub.get("comentarios"),
        "compartidos": None,
        "vistas": None,
        "fecha_captura": ahora_utc(),
    }


def _ig_registrar_comentario(comentario, pub, oficial_pub, ventana, registrar):
    """Filtra (RF-2, RF-3, RF-6, RF-14) y registra un comentario de Instagram."""
    fecha = comentario.get("fecha")
    if fecha is None:
        registrar(None)
        return
    if not en_ventana(fecha, ventana):
        return
    texto = comentario.get("texto") or ""
    autor = comentario.get("autor")
    autor_oficial = es_cuenta_oficial("instagram", comentario.get("handle") or autor)
    if not (oficial_pub or menciona_yamaha(texto) or autor_oficial):
        return
    id_contenido = comentario.get("id")
    if not id_contenido:
        id_contenido = id_comentario_sintetico(
            "instagram", pub["shortcode"], autor, fecha.isoformat(), texto
        )
    if comentario.get("id"):
        url = f"{pub['url']}c/{id_contenido}/"
    else:
        url = pub["url"]
    registrar(
        {
            "red": "instagram",
            "tipo": "comentario",
            "id_contenido": id_contenido,
            "id_publicacion": pub["shortcode"],
            "url_publicacion": pub["url"],
            "cuenta_oficial": bool(oficial_pub or autor_oficial),
            "texto": texto,
            "autor": autor,
            "fecha_publicacion": fecha,
            "url": url,
            "idioma": detectar_idioma(texto),
            "me_gusta": comentario.get("me_gusta"),
            "comentarios": None,
            "compartidos": None,
            "vistas": None,
            "fecha_captura": ahora_utc(),
        }
    )


def _ig_motivo_bloqueo(url, texto, estado=None):
    """Motivo en espanol si Instagram pide login/checkpoint, captcha o limite."""
    bajo_url = (url or "").lower()
    bajo_texto = (texto or "").lower()
    if any(
        p in bajo_url
        for p in (
            "/accounts/login",
            "/accounts/signup",
            "/accounts/emailsignup",
            "/challenge",
            "/checkpoint",
        )
    ):
        return "sesión no iniciada"
    if any(
        p in bajo_texto
        for p in (
            "confirma que eres humano",
            "verify you are human",
            "actividad sospechosa",
            "suspicious activity",
            "captcha",
            "arkose",
        )
    ):
        return "captcha"
    if estado in (401, 403, 429) or any(
        p in bajo_texto
        for p in (
            "rate limit",
            "too many requests",
            "inténtalo de nuevo más tarde",
            "intentalo de nuevo mas tarde",
            "please wait a few minutes",
        )
    ):
        return "bloqueo de la red"
    return None


_JS_IG_LEER_ENLACES = r"""
() => Array.from(document.querySelectorAll('a[href*="/p/"], a[href*="/reel/"], a[href*="/tv/"]'))
  .map((a) => a.getAttribute("href"))
"""


def _ig_texto_pagina(pagina):
    try:
        return pagina.evaluate(
            "() => (document.body ? document.body.innerText : '').slice(0, 20000)"
        )
    except PlaywrightError:
        return ""


def _ig_detectar_bloqueo(pagina, estado=None):
    """Lanza BloqueoRed si Instagram redirige a login/checkpoint o muestra captcha/limite."""
    try:
        url = pagina.url
    except PlaywrightError:
        url = ""
    motivo = _ig_motivo_bloqueo(url, _ig_texto_pagina(pagina), estado)
    if motivo:
        raise BloqueoRed(motivo)


def _ig_navegar(pagina, url, pausador):
    pausador.esperar()
    estado = None
    try:
        respuesta = pagina.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_NAVEGACION_MS)
        estado = respuesta.status if respuesta is not None else None
    except PlaywrightTimeoutError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    except PlaywrightError as exc:
        raise BloqueoRed("bloqueo de la red") from exc
    try:
        pagina.wait_for_timeout(_IG_ESPERA_MS)
    except PlaywrightError:
        pass
    _ig_detectar_bloqueo(pagina, estado)
    return estado


def _ig_leer_enlaces(pagina):
    try:
        hrefs = pagina.evaluate(_JS_IG_LEER_ENLACES)
    except PlaywrightError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    return hrefs or []


def _ig_leer_scripts(pagina):
    try:
        scripts = pagina.evaluate(
            "() => Array.from(document.querySelectorAll('script[type=\"application/json\"]'))"
            ".map((s) => s.textContent || '')"
        )
    except PlaywrightError as exc:
        raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
    return scripts or []


def _ig_listar_enlaces(pagina, url, origen, candidatos, pausador, max_scrolls, max_nuevos=None):
    """Abre una pagina de perfil/hashtag, hace scroll y agrega shortcodes a `candidatos`."""
    _ig_navegar(pagina, url, pausador)
    try:
        pagina.wait_for_selector('a[href*="/p/"], a[href*="/reel/"]', timeout=6000)
    except PlaywrightTimeoutError:
        pass
    except PlaywrightError:
        pass
    nuevos_total = 0
    sin_nuevos = 0
    for intento in range(max_scrolls + 1):
        if intento > 0:
            pausador.esperar()
            try:
                pagina.mouse.wheel(0, 4000)
                pagina.wait_for_timeout(_IG_ESPERA_SCROLL_MS)
            except PlaywrightError as exc:
                raise BloqueoRed("sin respuesta (tiempo agotado)") from exc
            _ig_detectar_bloqueo(pagina)
        hrefs = _ig_leer_enlaces(pagina)
        if intento == 0 and not hrefs:
            try:
                if pagina.query_selector('input[name="username"], input[name="password"]'):
                    raise BloqueoRed("sesión no iniciada")
            except PlaywrightError:
                pass
        nuevos = _ig_agregar_enlaces(hrefs, origen, candidatos)
        nuevos_total += len(nuevos)
        if not nuevos:
            sin_nuevos += 1
            if sin_nuevos >= 2:
                break
        else:
            sin_nuevos = 0
        if max_nuevos is not None and nuevos_total >= max_nuevos:
            break


def _ig_procesar_publicacion(pagina, cand, ventana, hoy, pausador, registrar):
    """Lee una publicacion: registra si esta en ventana y sus comentarios (RF-4, RF-22)."""
    _ig_navegar(pagina, cand["url"], pausador)
    try:
        pagina.wait_for_function(
            "() => Array.from(document.querySelectorAll('script[type=\"application/json\"]'))"
            ".some((s) => (s.textContent || '').includes('taken_at'))",
            timeout=6000,
        )
    except PlaywrightTimeoutError:
        pass
    except PlaywrightError:
        pass
    scripts = _ig_leer_scripts(pagina)
    media = _ig_extraer_media(scripts)
    if media is None:
        registrar(None)
        return None
    pub = _ig_publicacion_de_media(media)
    if not pub.get("shortcode"):
        pub["shortcode"] = cand["shortcode"]
        pub["url"] = cand["url"]
    fecha = pub.get("fecha")
    if fecha is None:
        registrar(None)
        return None
    oficial = es_cuenta_oficial("instagram", pub.get("handle")) or es_cuenta_oficial(
        "instagram", pub.get("autor")
    )
    if en_ventana(fecha, ventana):
        registrar(_ig_registro_publicacion(pub, oficial))
    if en_ventana_oficial(fecha, hoy):
        for comentario in _ig_extraer_comentarios(scripts):
            _ig_registrar_comentario(comentario, pub, oficial, ventana, registrar)
    return fecha


def extraer_instagram(contexto, ventana, hoy, pausador, registrar):
    """Extrae publicaciones y comentarios de Instagram hacia la ventana vigente."""
    try:
        cookies = contexto.cookies(["https://www.instagram.com"])
    except PlaywrightError as exc:
        raise BloqueoRed("bloqueo de la red") from exc
    if not _cookie_sesion(cookies, "sessionid"):
        raise BloqueoRed("sesión no iniciada")
    pagina = contexto.new_page()
    try:
        candidatos = {}
        _ig_listar_enlaces(
            pagina, IG_CUENTA, IG_ORIGEN_CUENTA, candidatos, pausador, _IG_MAX_SCROLLS_CUENTA
        )
        for url in IG_HASHTAGS:
            _ig_listar_enlaces(
                pagina,
                url,
                IG_ORIGEN_HASHTAG,
                candidatos,
                pausador,
                _IG_MAX_SCROLLS_HASHTAG,
                _IG_MAX_CANDIDATOS_HASHTAG,
            )
        corte = hoy - timedelta(days=DIAS_CUENTAS_OFICIALES)
        cuenta = [c for c in candidatos.values() if IG_ORIGEN_CUENTA in c["origenes"]]
        hashtags = [c for c in candidatos.values() if IG_ORIGEN_CUENTA not in c["origenes"]]
        seguidos_viejos = 0
        for i, cand in enumerate(cuenta):
            fecha = _ig_procesar_publicacion(pagina, cand, ventana, hoy, pausador, registrar)
            # Los primeros de la cuadricula pueden ser publicaciones fijadas.
            if i < _IG_PRIMEROS_SIN_CORTE or fecha is None:
                continue
            if fecha < corte:
                seguidos_viejos += 1
                if seguidos_viejos >= 2:
                    break
            else:
                seguidos_viejos = 0
        for cand in hashtags:
            _ig_procesar_publicacion(pagina, cand, ventana, hoy, pausador, registrar)
    finally:
        try:
            pagina.close()
        except PlaywrightError:
            pass


EXTRACTORES["instagram"] = extraer_instagram


def _configurar_salida():
    """Evita UnicodeEncodeError cuando la salida se redirige (cp1252/cp850)."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv=None):
    """Corrida semanal: SQL -> navegador -> red por red -> resumen y codigo de salida."""
    _configurar_salida()
    argumentos = list(sys.argv[1:] if argv is None else argv)
    if "--iniciar-sesion" in argumentos:
        try:
            return abrir_perfil_para_login()
        except PlaywrightError as exc:
            print(f"ERROR: no se pudo abrir el navegador para iniciar sesion: {exc}")
            return 1

    hoy = ahora_utc()
    ventana = calcular_ventana(hoy)
    inicio_txt = ventana[0].strftime("%Y-%m-%d %H:%M")
    fin_txt = ventana[1].strftime("%Y-%m-%d %H:%M")
    print(f"=== Recolección Yamaha · {fin_txt} UTC · ventana {inicio_txt} → {fin_txt} UTC ===")

    try:
        cnx = conectar_sql()
        asegurar_tabla(cnx)
    except ErrorBase as exc:
        print(f"ERROR: {exc}")
        print("No se inició la extracción.")
        return 1

    resultados = []
    error_grave = False
    try:
        with sync_playwright() as p:
            contexto = _abrir_contexto(p)
            try:
                for red in REDES:
                    resultado = ResultadoRed(red)
                    pausador = Pausador(PAUSA_MINIMA_SEG)
                    print(f"[{NOMBRES_RED[red]}] extrayendo...")
                    try:
                        EXTRACTORES[red](
                            contexto,
                            ventana,
                            hoy,
                            pausador,
                            lambda registro, _res=resultado: registrar(cnx, registro, _res),
                        )
                    except BloqueoRed as exc:
                        resultado.fallo = str(exc)
                    except ErrorBase as exc:
                        resultado.fallo = "error de base de datos"
                        error_grave = True
                        resultados.append(resultado)
                        print(f"ERROR: {exc}")
                        break
                    resultados.append(resultado)
            finally:
                try:
                    contexto.close()
                except PlaywrightError:
                    pass
    except PlaywrightError as exc:
        print(f"ERROR: no se pudo abrir el navegador: {exc}")
        error_grave = True
    finally:
        try:
            cnx.close()
        except pyodbc.Error:
            pass

    if resultados:
        print(formatear_resumen(resultados))
    return codigo_salida(resultados, error_grave)


if __name__ == "__main__":
    raise SystemExit(main())
