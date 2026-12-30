# MEMORY.md
Memoria del proyecto entre sesiones. Máximo ~50 líneas: resume o elimina lo que ya no aporte.

## Estado actual

- `spec.md`: aprobada (se pasa a implementada al cerrar T9). `plan.md` y `tasks.md`: aprobados.
- **T1–T5 hechas:** tiempo/ventana, texto/oficiales/números/idioma/id sintético, `ResultadoRed`/resumen/código, capa SQL (`dbo.social_menciones_yamaha`, upsert), núcleo (`Pausador`, `BloqueoRed`, `--iniciar-sesion`, `main`). `--iniciar-sesion` lanza el Chrome/Edge instalado directamente (`subprocess.Popen --user-data-dir`, sin automatización) y espera a que cierren la ventana; `_abrir_contexto` usa Chrome instalado (`channel="chrome"`) con el mismo perfil y cae a Chromium de Playwright si no existe.
- **T6 hecha (YouTube):** `extraer_youtube` = búsqueda (`sp=CAISBAgEEAE`, scroll + captura InnerTube) + pestañas de `@YamahaMotorColombia` (videos/shorts/posts); metadatos por HTML watch y comentarios por InnerTube `next` (orden recientes, respuestas); fecha de comentario = captura − delta relativo; `_yt_debe_revisar_comentarios` (en ventana o, si oficial/búsqueda, últimos 30 días). Corrida real 2026-12-29: 197 filas (30 publ + 167 coment), 0 fuera de ventana, 0 duplicados, 49 comentarios en publicaciones fuera de ventana, 26,5 min. Canal oficial sin contenido en 30 días (último video hace 3 meses), así que el caso "comentario en ventana de oficial de 8–30 días" queda cubierto por test + misma lógica aplicada a IG.
- **T7 hecha en código (X), falta corrida real:** `extraer_x` exige cookie `auth_token` (sin ella `BloqueoRed("sesión no iniciada")`, verificado); búsqueda `yamaha since:<inicio−1d>` en `f=live`; perfil; detalle solo si `comentarios != 0`, ignora ancestros y reposts. `_x_registrar_respuesta`, `_x_motivo_bloqueo`, `_x_tweet_de_dom` con tests.
- **T8 hecha (Instagram):** `extraer_instagram` exige cookie `sessionid`; perfil + hashtags `yamaha`/`yamahacolombia`; parsea JSON embebido (`taken_at`, `like_count`, `comment_count`, nodos `XIGComment` con `comment_like_count`); comentarios con id real o `sint-*`; corrida real 2026-12-29 (contexto sin perfil, antes del chequeo de sesión): 13 filas (4 publ + 9 coment oficiales), 3 comentarios en publicaciones fuera de ventana, 6 min. Hashtag sin publicaciones → 0 candidatos sin error. `tests/test_app.py`: 211 tests en verde.
- **Perfil dedicado sin sesiones:** cookies solo de Google/YouTube anónimas; faltan X e Instagram (y login YouTube). El usuario debe ejecutar `python app.py --iniciar-sesion` e iniciar sesión en YouTube, X e Instagram.
- Entorno: Python 3.14, Playwright 1.64.1 (Chromium), pyodbc 5.3, pytest 9.2, `sqlcmd`, ODBC Driver 18; SQL Server `MONCHS`/`TEST` auth Windows. No tocar tablas `clean_*`, `dim_*`, `stg_*`, `fact_*`.

## Aprendizajes y errores a evitar

- El usuario escribe "sqñ" por "SQL": confirmar destino antes de asumir.
- No tocar `.opencode/` ni `.agents/`; cambios de agentes/comandos solo en `.claude/`.
- Plantilla SDD habla de `node --check app.js`, pero aquí: `python -m py_compile app.py` + `python -m pytest tests/test_app.py -q`.
- Timestamps Unix de IG se comparan como UTC naive; `DATEADD(hour,-8,...)` no es restar 8 días (usar `DATEADD(day,-8,...)`).
- El proceso de YouTube con perfil persistente bloquea `Cookies`; no abrir otra instancia del perfil a la vez. Para inspeccionar cookies, copiar el archivo cuando el navegador esté cerrado.

## Decisiones (y por qué)

- Destino: SQL Server local `MONCHS`, base `TEST`, auth Windows. Fuentes: YouTube, X e Instagram; menciones de terceros + cuentas oficiales (`@YamahaMotorColombia`, `@yamahacolombia`, `@yamahacolombia`).
- Ventana: últimos 7 días + 24 h; upsert por `(red, id_contenido)`; fechas `datetime` naive UTC; comentarios recientes en publicaciones antiguas sí (oficiales/búsqueda hasta 30 días).
- Extracción: Playwright sync, perfil `%LOCALAPPDATA%\TestYamaha\perfil-navegador`, una red por vez, pausa ≥ 2 s, fallo/captcha/sin sesión = `BloqueoRed` aislado por red, resumen en español, salida 0/1. Sin dependencias nuevas.
- X e Instagram exigen cookie de sesión (`auth_token` / `sessionid`); sin ella la red falla aislada (RF-11).
- YouTube no exige login para lo que se extrae; el canal oficial no tiene contenido reciente.

- **Ventana de X para cuentas oficiales (aprobada 2026-12-29):** comentarios de publicaciones oficiales de X hasta 90 días (`DIAS_CUENTAS_OFICIALES_X`); el resto sigue en 30 días. Se borraron las 280 filas de X previas al cambio (respaldo en `%LOCALAPPDATA%\Temp\opencode\backup_x_antes_ventana_3m.txt`) y se recargó el modelo. X queda vacío hasta la siguiente corrida.
- **Modelo dimensional (aprobado, opción A):** esquema `social` en `TEST`: `fact_mencion` + `dim_red`, `dim_tipo`, `dim_idioma`, `dim_autor`, `dim_fecha`; procedimiento `social.cargar_modelo`. Carga inicial: 230 filas, cuadra con el origen (likes 89 086 en ambos, todos con autor FK). Sigue sin estar conectado a `app.py`: recargar con `EXEC social.cargar_modelo;` tras cada corrida.
- Corrida completa de `app.py` detenida a propósito (2026-12-29). Datos guardados en el origen: YouTube 208 filas, Instagram 22. X sin datos; cambios de lectura de X (DOM nuevo) en código, no verificados de punta a punta.

- **Dashboard (aprobado, en la raíz):** `dashboard.py` con Streamlit (ya instalado; sin dependencias nuevas). Gráfica de palabras más usadas y barras de sensación por red. Sensación con léxico propio (no es un modelo): revisar listas y palabras excluidas. Verificado en navegador: 2 gráficas, sin errores ni mensajes en consola.

## Próximos pasos

1. Usuario inicia sesión con `python app.py --iniciar-sesion` (X e Instagram obligatorios; YouTube si se quiere cumplir el criterio al pie de la letra).
2. Corrida real de X e Instagram (y completa con `python app.py`), ajustar selectores X si el DOM real difiere; marcar T7.
3. T9: validar los 7 criterios de la spec con `sqlcmd`, cronometrar ≤ 2 h, actualizar `AGENTS.md`, pasar `spec.md` a implementada.
