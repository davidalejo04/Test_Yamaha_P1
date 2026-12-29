# Plan 001 — Recolección semanal de publicaciones de Yamaha

Estado: aprobado

Spec de referencia: `specs/001-recoleccion-yamaha/spec.md` (aprobada)

## Resumen de la solución

Un único archivo ejecutable `app.py` en la raíz, en Python 3.14, usando solo paquetes ya instalados y comprobados en la máquina (`playwright` 1.64.1 con Chromium descargado, `pyodbc` 5.3.0 con ODBC Driver 18, `pytest` 9.2.0). No se instala nada nuevo.

`python app.py` abre un navegador Chromium visible con un perfil persistente dedicado, recorre YouTube, X e Instagram con la sesión que el usuario haya iniciado en ese perfil, hace upsert de cada registro en `TEST` (SQL Server local `localhost`, autenticación de Windows, usuario `MONCHS\david`, conexión ya verificada), imprime un resumen en español y termina con código 0 o distinto de cero.

```
Constitución → Spec (aprobada) → [este Plan] → Tareas → Implementación → Validación
```

## Archivos y responsabilidades

| Archivo | Acción | Responsabilidad |
|---|---|---|
| `app.py` | crear en la raíz | Único ejecutable. Constantes de configuración, utilidades puras, conexión y esquema SQL, `upsert`, `Pausador`, `BloqueoRed`, extractores por red, orquestación `main`, resumen y código de salida. |
| `tests/test_app.py` | crear | Pruebas `pytest` de las funciones puras y del formateo del resumen / código de salida. Importa `app` sin ejecutar `main` (guarda `if __name__ == "__main__":`). |
| `AGENTS.md` | actualizar | Registrar la funcionalidad, el archivo ejecutable y el comando de ejecución (Constitución, punto 2: cada función nueva se registra en `AGENTS.md`). |
| `MEMORY.md` | actualizar | Estado, decisiones de implementación y próximos pasos al cerrar cada fase. |
| `specs/001-recoleccion-yamaha/plan.md`, `tasks.md` | este plan; `tasks.md` tras aprobar | Documentación SDD. |

No se crean otros archivos en la raíz. El perfil del navegador vive fuera del proyecto: `%LOCALAPPDATA%\TestYamaha\perfil-navegador`.

## Configuración (constantes en `app.py`)

```python
SERVIDOR_SQL = "localhost"
BASE_SQL = "TEST"
DRIVER_SQL = "ODBC Driver 18 for SQL Server"
TABLA = "dbo.social_menciones_yamaha"
TERMINO = "yamaha"
VENTANA_DIAS = 7
MARGEN_HORAS = 24
DIAS_CUENTAS_OFICIALES = 30          # RF-22: publicaciones de cuentas oficiales a revisar
PAUSA_MINIMA_SEG = 2                 # RF-12
TIMEOUT_NAVEGACION_MS = 45_000
CUENTAS_OFICIALES = {
    "youtube":   {"yamahamotorcolombia"},
    "x":         {"yamahacolombia"},
    "instagram": {"yamahacolombia"},
}
PERFIL_NAVEGADOR = Path(os.environ["LOCALAPPDATA"]) / "TestYamaha" / "perfil-navegador"
```

Los handles oficiales se comparan normalizados (minúsculas, sin `@`, sin URL). Las URLs de los perfiles oficiales por red son constantes derivadas de `CUENTAS_OFICIALES` y la spec.

## Modelo de datos

Tabla única `dbo.social_menciones_yamaha` (creada por `app.py` con `IF OBJECT_ID(...,'U') IS NULL` si no existe; no se toca ninguna de las tablas existentes `clean_*`, `dim_*`, `stg_*`, `fact_*` de `TEST`).

| Columna | Tipo SQL | Nulo | Origen / regla |
|---|---|---|---|
| `id` | `BIGINT IDENTITY(1,1) PRIMARY KEY` | no | interno |
| `red` | `NVARCHAR(20)` | no | `youtube` \| `x` \| `instagram` |
| `tipo` | `NVARCHAR(15)` | no | `publicacion` \| `comentario` |
| `id_contenido` | `NVARCHAR(200)` | no | identificador en la red (o sintético, ver Decisión 7) |
| `id_publicacion` | `NVARCHAR(200)` | sí | solo comentarios: id de la publicación asociada |
| `url_publicacion` | `NVARCHAR(1000)` | sí | solo comentarios: URL de la publicación asociada |
| `cuenta_oficial` | `BIT` | no | 1 si el autor es cuenta oficial de la lista aprobada |
| `texto` | `NVARCHAR(MAX)` | no | texto visible del registro |
| `autor` | `NVARCHAR(300)` | sí | `@usuario` o nombre mostrado |
| `fecha_publicacion` | `DATETIME2(0)` | no | UTC; en YouTube comentarios es estimada (Decisión 6) |
| `url` | `NVARCHAR(1000)` | no | enlace permanente al registro |
| `idioma` | `NVARCHAR(20)` | no | `es` \| `en` \| `pt` \| `desconocido` |
| `me_gusta` | `INT` | sí | nulo si la red no lo expone |
| `comentarios` | `INT` | sí | nulo si no se expone |
| `compartidos` | `INT` | sí | retweets en X; nulo si no se expone |
| `vistas` | `BIGINT` | sí | nulo si no se expone |
| `fecha_captura` | `DATETIME2(0)` | no | UTC, instante del upsert |

- `UX_social_menciones_yamaha_red_id UNIQUE (red, id_contenido)` → identidad del registro (RF-7, RF-13, RNF-6).
- `IX_social_menciones_yamaha_red_fecha (red, fecha_publicacion)` → consultas del analista.
- `upsert(cnx, registro)` con SQL parametrizado, en este orden:
  1. `UPDATE ... SET tipo, id_publicacion, url_publicacion, cuenta_oficial, texto, autor, fecha_publicacion, url, idioma, me_gusta, comentarios, compartidos, vistas, fecha_captura WHERE red=? AND id_contenido=?`
  2. Si `cursor.rowcount == 0`: `INSERT INTO ...`
  3. `cnx.commit()` por registro. Devuelve `True` si actualizó, `False` si insertó.
- Lo ya guardado que no aparece en la corrida no se toca (RF-20: no hay ningún `DELETE`).
- Un registro repetido dentro de la misma corrida pasa por el mismo `upsert` y no crea otra fila (RF-13).

## Funciones puras (sin E/S, con `hoy` como parámetro)

| Función | Entrada → salida | Regla | RF |
|---|---|---|---|
| `calcular_ventana(hoy)` | `datetime` → `(inicio, fin)` | `inicio = hoy - 8 días` (7 días + 24 h), `fin = hoy`, ambos UTC | RF-6 |
| `en_ventana(fecha, ventana)` | `datetime, (ini, fin)` → `bool` | `ini <= fecha <= fin`; fechas futuras quedan fuera | RF-6 |
| `en_ventana_oficial(fecha, hoy)` | → `bool` | `hoy - 30 días <= fecha <= hoy` | RF-22 |
| `normalizar_texto(texto)` | `str` → `str` | minúsculas, sin acentos, espacios colapsados, `None → ""` | RF-2 |
| `menciona_yamaha(texto)` | `str` → `bool` | `"yamaha"` contenido en el texto normalizado (cubre `#yamaha`, `@yamaha…`) | RF-2 |
| `normalizar_usuario(usuario)` | `str` → `str` | quita URL, `@`, barra final; minúsculas | RF-3 |
| `es_cuenta_oficial(red, usuario)` | → `bool` | usuario normalizado ∈ `CUENTAS_OFICIALES[red]` | RF-3 |
| `parsear_fecha_iso(texto)` | `str` → `datetime \| None` | ISO 8601 con o sin zona; sin zona se asume UTC; a UTC | RF-5 |
| `parsear_fecha_relativa(texto, hoy)` | `(str, datetime)` → `datetime \| None` | `hoy - delta`; reconoce español e inglés: segundos/minutos/horas/días/semanas (7 d)/meses (30 d)/años (365 d), singular/plural y "un/una"; "hace un momento" = `hoy`; no reconocible → `None` | RF-5, RF-14 |
| `parsear_numero(texto)` | `str` → `int \| None` | `"1,2 mil"→1200`, `"1.234"→1234`, `"12 mil"→12000`, `"1,5 M"→1500000`, `"2 K"→2000`, `""`/sin cifras → `None` | RF-5 |
| `detectar_idioma(texto)` | `str` → `str` | puntúa listas de palabras frecuentes de es/en/pt y caracteres propios (ñ, ç, ã); sin evidencia suficiente → `"desconocido"` | RF-5, RF-21 |
| `id_comentario_sintetico(red, id_publicacion, autor, fecha_iso, texto)` | → `str` | `"sint-" + sha1(...).hexdigest()[:36]`, determinista; solo cuando la red no expone id de comentario | RF-5, RF-7 |
| `ResultadoRed` (dataclass) | `red, nuevas, actualizados, descartados, fallo` | contadores por red | RF-17 |
| `formatear_resumen(resultados, ventana)` | → `str` | resumen en español con totales y motivos de fallo | RF-17 |
| `codigo_salida(resultados, error_base)` | → `int` | `1` si alguna red tiene fallo o hubo error de base; si no `0` | RF-18 |

## Algoritmo

### Flujo general (`main`)

```
main():
    hoy = ahora_utc()
    ventana = calcular_ventana(hoy)
    if "--iniciar-sesion" en argv: abrir_perfil_para_login(); return 0      # Decisión 3
    imprimir cabecera con fecha y ventana
    try:
        cnx = conectar_sql()            # pyodbc, Trusted_Connection=yes, TrustServerCertificate=yes
        asegurar_tabla(cnx)             # IF OBJECT_ID IS NULL → CREATE TABLE + índices
    except pyodbc.Error:
        imprimir error en español; return 1                               # RF-15, RF-9
    resultados = []
    with sync_playwright() as p:
        contexto = p.chromium.launch_persistent_context(PERFIL_NAVEGADOR, headless=False, locale="es-CO")
        try:
            for red in ("youtube", "x", "instagram"):                     # RF-1: una después de otra
                res = ResultadoRed(red)
                pausador = Pausador(PAUSA_MINIMA_SEG)                     # RF-12
                try:
                    EXTRACTORES[red](contexto, ventana, hoy, pausador, lambda reg: registrar(cnx, reg, res))
                except BloqueoRed as e:                                   # RF-10, RF-11
                    res.fallo = str(e)
                except ErrorBase:
                    cerrar; imprimir error de base; return 1              # RF-16
                resultados.append(res)
        finally:
            contexto.close(); cnx.close()
    imprimir formatear_resumen(resultados, ventana)                       # RF-17
    return codigo_salida(resultados)                                      # RF-18

registrar(cnx, registro, res):
    if registro is None: res.descartados += 1; return                    # RF-14
    try:
        actualizado = upsert(cnx, registro)                               # RF-7, RF-8
    except pyodbc.Error as e:
        raise ErrorBase(...)                                              # RF-16
    res.actualizados += 1 if actualizado else res.nuevas += 1
```

- `BloqueoRed` es una excepción propia con motivo en español: `"captcha"`, `"sesión no iniciada"`, `"sin respuesta (tiempo agotado)"`, `"bloqueo de la red"`. Los registros ya pasados a `registrar` están confirmados con `commit`, así que un fallo a mitad de red conserva lo extraído de esa red (RF-10).
- `Pausador`: antes de cada petición a la misma red espera hasta que hayan pasado al menos `PAUSA_MINIMA_SEG` desde la petición anterior (reloj monótono). RF-12.
- `detectar_bloqueo(pagina, red)`: comprueba en cada paso redirecciones a login, captcha/checkpoint/「unusual traffic」 y ausencia de contenido esperado tras el timeout → `BloqueoRed`.
- Una red sin resultados ni bloqueo termina con contadores a 0 y `fallo=None` (RF-19).

### YouTube (`extraer_youtube`)

```
pag = nueva_pagina(contexto)
candidatos = {}                                   # clave: id de vídeo → {url, origen}
# 1) Menciones: búsqueda ordenada por fecha de subida
abrir(pag, "https://www.youtube.com/results?search_query=yamaha&sp=CAI%3D", pausador)
scroll_y_leer(ytd-video-renderer / ytInitialData):
    añadir id, título, canal y texto de fecha relativa a candidatos
    parar cuando: no aparezcan más resultados, o la fecha relativa más antigua visible sea
                  claramente anterior al inicio de la ventana (p. ej. "hace 2 semanas" o más)
# 2) Cuenta oficial: pestañas de vídeos, Shorts y publicaciones de comunidad
para ruta en ("/videos", "/shorts", "/posts") de https://www.youtube.com/@YamahaMotorColombia:
    abrir(pag, url, pausador); scroll_y_leer(...)
    parar cuando la fecha relativa más antigua visible supere 30 días (RF-22) o no haya más
# 3) Revisión de cada candidato
para cada candidato (en orden de más reciente a más antiguo):
    abrir(pag, url_del_video, pausador)
    meta = leer_metadatos(pag)                    # fecha exacta (uploadDate/premiere), canal, vistas, me gusta
    oficial = es_cuenta_oficial("youtube", meta.canal)
    if en_ventana(meta.fecha, ventana):
        registrar(publicacion(red="youtube", id=meta.id, cuenta_oficial=oficial, ...))   # RF-5..RF-8
    if en_ventana_oficial(meta.fecha, hoy):       # RF-4, RF-22 (en ventana o hasta 30 días atrás)
        leer_comentarios(pag, pausador)           # scroll + "cargar más" hasta que no aparezcan más
        para c en comentarios:                    # id real del comentario si está en el DOM/datos; si no, sintético
            fecha = parsear_fecha_relativa(c.tiempo_relativo, hoy)      # Decisión 6
            if fecha is None: registrar(None); continue                 # RF-14
            if not en_ventana(fecha, ventana): continue                 # RF-6
            if not (oficial or menciona_yamaha(c.texto) or es_cuenta_oficial("youtube", c.autor)): continue  # RF-2, RF-3
            registrar(comentario(id_publicacion=meta.id, url_publicacion=url_del_video,
                                 cuenta_oficial=oficial or es_cuenta_oficial("youtube", c.autor), ...))
```

- Métricas: vistas y me gusta del vídeo desde la página; en comentarios solo me gusta si aparece. Números abreviados Spanish ("1,2 mil") vía `parsear_numero`.
- `idioma` de cada registro: `detectar_idioma(texto)` (RF-21).
- No hay presupuesto de tiempo por red en v1: cada red se detiene cuando agota los candidatos dentro de su límite de fechas. El cumplimiento de RNF-1 (≤ 2 h) se mide en la validación.

### X (`extraer_x`)

```
pag = nueva_pagina(contexto)
# Sesión (RF-11): abrir https://x.com/home ; si redirige a /i/flow/login o muestra muro de inicio de sesión → BloqueoRed("sesión no iniciada")
# 1) Menciones en la ventana:
#    q = "yamaha since:AAAA-MM-DD" con (fecha de inicio de ventana - 1 día) en UTC
url = https://x.com/search?q=<q>&src=typed_query&f=live           # pestaña "Más recientes"
scroll_y_leer(article[data-testid="tweet"]):
    por tweet: id (del enlace /status/<id>), autor, datetime del <time datetime>, texto, métricas (responder, repostear, me gusta)
    añadir a candidatos aunque su fecha sea anterior a la ventana (RF-22: se revisarán solo sus comentarios)
    parar cuando: no carguen más tweets, o todos los visibles sean anteriores a (inicio de ventana - 2 días)
# 2) Cuenta oficial: https://x.com/yamahacolombia
scroll_y_leer igual; parar cuando el tweet más antiguo visible supere 30 días (RF-22)
# 3) Revisión de candidatos (deduplicados por id):
para cada tweet:
    fecha = parsear_fecha_iso(tweet.datetime); si None → descartado (RF-14)
    oficial = es_cuenta_oficial("x", tweet.autor)
    if en_ventana(fecha, ventana):
        registrar(publicacion(...))                                   # RF-5..RF-8
    if en_ventana(fecha, ventana) or (oficial and en_ventana_oficial(fecha, hoy)):   # RF-4, RF-22
        abrir(pag, https://x.com/<autor>/status/<id>, pausador)
        scroll_y_leer respuestas (tweets siguientes al raíz)
        para cada respuesta con datetime en ventana:
            if not (oficial or menciona_yamaha(texto) or es_cuenta_oficial("x", autor_resp)): continue
            registrar(comentario(id_publicacion=id, url_publicacion=url_tweet, ...))
```

- Tweet sin texto propio (repost) no es registro; las citas con texto sí (son tweets con id propio).
- Métricas X: respuestas (`comentarios`), reposts (`compartidos`), me gusta; vistas solo si el DOM las expone, si no `NULL`.

### Instagram (`extraer_instagram`)

```
pag = nueva_pagina(contexto)
# Sesión (RF-11): abrir https://www.instagram.com/ ; redirección a /accounts/login/ o checkpoint → BloqueoRed("sesión no iniciada")
# 1) Cuenta oficial: https://www.instagram.com/yamahacolombia/
scroll de la cuadrícula del perfil hasta que las publicaciones visibles superen 30 días (RF-22) o no carguen más
# 2) Menciones: páginas de hashtag https://www.instagram.com/explore/tags/yamaha/ y /explore/tags/yamahacolombia/
leer publicaciones visibles (shortcode del enlace /p/<shortcode>/ o /reel/<shortcode>/); añadir a candidatos
# 3) Revisión de candidatos (deduplicados por shortcode):
para cada publicación:
    abrir modal o URL de la publicación; leer fecha exacta del <time datetime>, texto, me gusta, autor, comentarios
    fecha = parsear_fecha_iso(...); si None → descartado
    oficial = es_cuenta_oficial("instagram", autor)
    if en_ventana(fecha, ventana): registrar(publicacion(...))
    if en_ventana(fecha, ventana) o (oficial and en_ventana_oficial(fecha, hoy)):
        abrir "ver todos los comentarios" / "cargar más"; leer comentarios (autor, texto, <time datetime>)
        para cada comentario en ventana y que cumpla RF-2/RF-3:
            id = id_comentario_sintetico(...)                          # Decisión 7
            registrar(comentario(...))
    cerrar modal (Escape) y pausar
```

- Si una página de hashtag no muestra publicaciones aun con sesión iniciada (comportamiento habitual de Instagram web), esa parte termina con 0 candidatos sin error; la cuenta oficial se procesa igual. Limitación documentada (Decisión 9).

## Interfaz (línea de comandos)

No hay interfaz gráfica (fuera de alcance en la spec). Salida por consola, todo en español (RNF-4).

```
> python app.py
=== Recolección Yamaha · 2026-12-29 09:00 UTC · ventana 2026-12-21 09:00 → 2026-12-29 09:00 UTC ===
[YouTube]  búsqueda de menciones y cuenta oficial...
[X]        ...
[Instagram] ...
=== Resumen ===
YouTube    nuevos: 35   actualizados: 4   descartados: 2   OK
X          nuevos: 12   actualizados: 0   descartados: 0   FALLO: sesión no iniciada
Instagram  nuevos: 8    actualizados: 1   descartados: 0   OK
TOTAL      nuevos: 55   actualizados: 5   descartados: 2
Resultado: 2 redes OK, 1 con fallo. Código de salida: 1
```

- Código de salida `0` solo si las tres redes terminaron sin fallo y la base funcionó; `1` en cualquier otro caso (RF-18).
- `python app.py --iniciar-sesion`: abre el navegador visible con el perfil dedicado en una página en blanco para que el usuario inicie sesión una vez en YouTube, X e Instagram y lo cierre; no extrae ni guarda nada. (Ver Decisión 3.)

## Decisiones justificadas

1. **Un solo `app.py` con Playwright y pyodbc ya instalados.**
   *Alternativa descartada:* Selenium, requests o APIs oficiales con claves (requieren instalar algo o gestionar credenciales de API). La Constitución pide stack mínimo y avisar antes de instalar; todo lo necesario ya está en la máquina.
2. **Navegador visible de Playwright con perfil persistente dedicado en `%LOCALAPPDATA%\TestYamaha\perfil-navegador`.**
   *Alternativa descartada:* el perfil real de Chrome del usuario (Chrome no puede estar abierto y se arriesga su perfil) o modo headless (la Constitución permite RPA en navegador no headless y reduce bloqueos).
3. **Modo `python app.py --iniciar-sesion` para iniciar sesión una sola vez en el perfil dedicado.**
   *Alternativa descartada:* pedir credenciales (lo prohíbe RNF-3) o dejar al usuario sin forma de crear la sesión en el perfil. **Implica un matiz sobre RF-11:** la herramienta no pide ni usa credenciales, solo abre el navegador para que el usuario inicie sesión; durante la corrida una red sin sesión se trata como fallo. Requiere tu visto bueno.
4. **Tabla única `dbo.social_menciones_yamaha` sin clave foránea publicación→comentario.**
   *Alternativa descartada:* dos tablas con FK: hay comentarios cuya publicación matriz no se guarda (RF-4/RF-6) y el analista consume una sola tabla. Identidad `(red, id_contenido)` única.
5. **Upsert con `UPDATE` y, si 0 filas, `INSERT`, con `commit` por registro.**
   *Alternativa descartada:* `MERGE` (problemas conocidos de concurrencia en SQL Server) o borrar e insertar (perdería el histórico, RF-20).
6. **Fechas en UTC `DATETIME2(0)`. Comentarios de YouTube: fecha estimada como captura − delta de la fecha relativa** ("hace 2 días" = 48 h antes, "hace 1 semana" = 7 días antes, "hace 1 mes" = 30 días).
   *Alternativa descartada:* API de YouTube para fecha exacta de comentarios (requiere clave y dependencia nueva). La web de YouTube solo publica tiempo relativo en comentarios, de ahí la estimación; el margen de 24 h de la ventana absorbe el redondeo.
7. **Identificador sintético `sint-<sha1>` para comentarios de Instagram** cuando el DOM no expone id (se usa el id real si aparece).
   *Alternativa descartada:* usar el orden del comentario en la lista (inestable entre corridas → duplicaría). El hash de `(red, id_publicacion, autor, fecha ISO, texto)` es determinista y cumple RF-7/RF-13.
8. **Detección de idioma con heurística propia de palabras frecuentes y caracteres propios para es/en/pt.**
   *Alternativa descartada:* instalar `langdetect` (dependencia nueva, requiere aviso) o no guardar idioma (incumple RF-5); sin evidencia → `desconocido` (RF-21).
9. **Menciones de Instagram vía páginas de hashtag `#yamaha` y `#yamahacolombia`.**
   *Alternativa descartada:* API no oficial o librería externa (dependencia no permitida); la búsqueda web de Instagram no devuelve publicaciones. Limitación conocida: una publicación que mencione la marca solo en texto, sin hashtag, puede no encontrarse.
10. **Búsqueda de X con `since:` a nivel de día (inicio de ventana − 1 día) y filtro exacto por el `datetime` del DOM.**
    *Alternativa descartada:* confiar solo en `since:`/`until:` (granularidad de día e imprecisa en zona horaria).
11. **Bloqueo = `BloqueoRed`; sin reintentos infinitos; se guarda lo ya extraído y se continúa con la siguiente red.**
    *Alternativa descartada:* reintentar indefinidamente (riesgo de captcha, contra la Constitución punto 3) o abortar toda la corrida (contradice RF-10).
12. **Una red cada vez y pausa mínima de 2 s entre peticiones (RF-12).**
    *Alternativa descartada:* hilos o pestañas en paralelo (más rápido pero más riesgo de captcha y de sobrecarga).
13. **Pruebas: `python -m py_compile app.py` + `pytest` sobre funciones puras; integración verificada a mano con los criterios de finalización.**
    *Alternativa descartada:* simular Playwright y pyodbc con mocks (frágiles y costosos de mantener). `python -m py_compile app.py` sustituye a `node --check app.js` que menciona la plantilla SDD, porque este proyecto es Python (AGENTS.md).
14. **La tabla y sus índices se crean solos al arrancar si no existen.**
    *Alternativa descartada:* script `.sql` aparte (rompe "un solo archivo ejecutable") o `CREATE TABLE` manual (más pasos para el usuario).

## Cobertura de requisitos

| RF / RNF | Dónde se cubre |
|---|---|
| RF-1 | `main`: bucle secuencial por red y despacho a `EXTRACTORES` |
| RF-2 | `menciona_yamaha` + filtro de comentarios en los tres extractores |
| RF-3 | `es_cuenta_oficial`, `CUENTAS_OFICIALES`, marca `cuenta_oficial` en publicaciones y comentarios |
| RF-4 | Revisión de comentarios de publicaciones en ventana y de cuentas oficiales (extractores) |
| RF-5 | `normalizar_registro` + columnas de `dbo.social_menciones_yamaha` |
| RF-6 | `calcular_ventana`, `en_ventana`; descarte de publicaciones fuera de ventana |
| RF-7, RF-8 | `upsert` sobre `(red, id_contenido)` |
| RF-9 | `conectar_sql` (ODBC Driver 18, `Trusted_Connection=yes`, `DATABASE=TEST`) |
| RF-10, RF-11 | `BloqueoRed`, `detectar_bloqueo`, `error_sesion` por red; `--iniciar-sesion` |
| RF-12 | `Pausador` |
| RF-13 | Índice único `(red, id_contenido)` + `upsert` |
| RF-14 | `parsear_fecha_*` devuelve `None` → `registrar(None)` cuenta descartado |
| RF-15 | Comprobación de conexión y tabla antes de abrir el navegador |
| RF-16 | `ErrorBase` en `registrar` → mensaje y salida 1 |
| RF-17 | `formatear_resumen` |
| RF-18 | `codigo_salida` |
| RF-19 | Extractor sin candidatos = 0 registros y `fallo=None` |
| RF-20 | No existe ningún `DELETE` en el código |
| RF-21 | `detectar_idioma` → `"desconocido"` |
| RF-22 | `en_ventana_oficial` (30 días) en cuentas oficiales y resultados de búsqueda |
| RNF-1 | Pausas, paradas tempranas por fecha y una red cada vez; se cronometra en la validación |
| RNF-2 | Un solo `app.py`, ejecución manual semanal |
| RNF-3 | Sin formularios ni almacenamiento de credenciales |
| RNF-4 | Todos los literales visibles en español |
| RNF-5 | Sin instalaciones: solo paquetes ya presentes |
| RNF-6 | Clave única + `upsert`; dos corridas iguales dejan el mismo número de filas |

## Estrategia de test

1. **Sintaxis (cada tarea):** `python -m py_compile app.py` en verde.
2. **Unitarias (tests primero, en rojo antes del código):** `python -m pytest tests/test_app.py -q`
   - `calcular_ventana` / `en_ventana`: 8 días exactos; límites inclusivos; fecha futura fuera.
   - `parsear_fecha_relativa`: "hace 20 minutos", "hace 2 horas", "hace 1 día", "hace 3 días", "hace 1 semana" (7 d), "hace 2 semanas" (14 d), "hace 1 mes" (30 d), "hace 1 año" (365 d), "hace un momento" (0), "2 days ago", texto no reconocible → `None`.
   - `parsear_numero`: "1,2 mil"→1200, "12 mil"→12000, "1.234"→1234, "1,5 M"→1500000, "2 K"→2000, "Sin datos"/""→`None`.
   - `menciona_yamaha` / `normalizar_texto`: "YAMAHA", "Yamaha!", "#yamaha", "yamahacolombia", texto con emojis, `None`.
   - `es_cuenta_oficial`: `@YamahaColombia`, URL de perfil, mayúsculas, otra cuenta, red desconocida.
   - `detectar_idioma`: frases claras en es/en/pt, texto vacío o solo números → `"desconocido"`.
   - `id_comentario_sintetico`: determinista; cambia si cambia autor, fecha, texto o publicación.
   - `formatear_resumen` / `codigo_salida`: tres redes OK → 0 y texto con totales; una con fallo → 1 y motivo visible; `error_base` → 1.
3. **Integración (manual, contra los criterios de finalización de la spec):**
   - `python app.py --iniciar-sesion` y login en las tres redes; luego `python app.py`.
   - Consultas `sqlcmd` para comprobar registros nuevos por red, fechas dentro de la ventana y asociación de comentarios.
   - Repetir `python app.py` y verificar con `sqlcmd` que el número de filas no cambia y `fecha_captura` avanza.
   - Provocar fallo en una red (cerrar sesión de una red en el perfil) y verificar que las otras dos guardan, el resumen lo explica y el código es 1.
   - Cortar la conexión a SQL (servicio detenido o base inaccesible) y verificar que no se abre el navegador y el código es 1.
   - Cronometrar la corrida completa (RNF-1: ≤ 2 h).

## Riesgos y limitaciones conocidas

- **Cambios de DOM o bloqueos de las redes:** los selectores son la parte frágil; por eso cada red está aislada y sus fallos se informan sin perder lo demás.
- **Instagram:** la búsqueda de menciones depende de hashtags y de lo que la web exponga con sesión iniciada (Decisión 9); es la red con mayor probabilidad de devolver menos de lo esperado o pedir verificación.
- **X:** la búsqueda exige sesión iniciada y tiene límites de tasa; puede pedir captcha. Se trata como fallo de red.
- **Comentarios de YouTube:** fecha estimada a partir del tiempo relativo (Decisión 6).
- **Volumen:** la validación medirá si una corrida completa cabe en 2 horas; si no, se ajustará la estrategia en una revisión del plan (no se implementa nada fuera de la spec).
