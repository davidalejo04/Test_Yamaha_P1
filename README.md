# Test Yamaha P1

Recolección semanal de menciones de **Yamaha Motor Colombia** en redes sociales, con modelo de datos y dashboard para análisis de sentimiento.

## Qué hace

- Extrae **publicaciones y comentarios** de YouTube, X e Instagram: menciones de terceros y de las cuentas oficiales.
- Guarda todo en una **base de datos local** (SQL Server `MONCHS`, base `TEST`), sin duplicados.
- Construye un **modelo dimensional** (`social.*`) listo para analizar.
- Muestra un **dashboard** con las palabras más usadas y la sensación (positiva, neutra o negativa) por red.

```mermaid
flowchart LR
    YT[YouTube] --> APP
    X[X] --> APP
    IG[Instagram] --> APP
    APP["app.py<br/>Playwright"] --> ORIG[("BD local<br/>dbo.social_menciones_yamaha")]
    ORIG -- "EXEC social.cargar_modelo" --> MOD[("social.fact_mencion<br/>+ dimensiones")]
    MOD --> DASH["dashboard.py<br/>Streamlit"]
```

## Requisitos

- Windows, con **Python 3.14**.
- **Google Chrome o Microsoft Edge** instalado (la recolección usa el navegador real, no headless).
- **SQL Server** local con **ODBC Driver 18** y autenticación de Windows.
- Paquetes: `playwright` (con Chromium), `pyodbc`, `streamlit`, `pandas`, `plotly`, `pytest`.

## Uso

```bash
# 1. Iniciar sesión una vez en YouTube, X e Instagram (perfil dedicado)
python app.py --iniciar-sesion

# 2. Recolección semanal (sale con código 0 si las tres redes terminan bien)
python app.py

# 3. Crear el modelo dimensional (una vez) y reconstruirlo tras cada recolección
#    Script: sql/modelo_social.sql (sobre la base TEST)
sqlcmd -S MONCHS -d TEST -E -i sql\modelo_social.sql
#    Recarga posterior, en SQL Server:
EXEC social.cargar_modelo;

# 4. Dashboard
streamlit run dashboard.py

# Tests
python -m pytest tests/test_app.py -q
```

## Estructura

| Archivo / carpeta | Contenido |
|---|---|
| `app.py` | Recolección de YouTube, X e Instagram y escritura en SQL Server |
| `dashboard.py` | Dashboard Streamlit: palabras frecuentes y sensación por red |
| `tests/test_app.py` | Pruebas unitarias de `app.py` |
| `specs/001-recoleccion-yamaha/` | Especificación, plan y tareas |
| `sql/modelo_social.sql` | Crea el esquema `social`, sus tablas y el procedimiento `social.cargar_modelo` |
| `docs/` | Esquema de datos, pipeline y diagramas |
| `AGENTS.md`, `MEMORY.md` | Reglas del proyecto y memoria entre sesiones |

## Documentación

- [Esquema de datos](docs/esquema_datos.md) · [diagrama](docs/esquema_datos.svg)
- [Pipeline](docs/pipeline.md) · [diagrama](docs/pipeline.svg)
- [Especificación](specs/001-recoleccion-yamaha/spec.md)

## Estado

- Extractores de YouTube e Instagram: funcionando, con corridas reales.
- Extractor de X: corregido para el DOM actual, **pendiente de una corrida completa**.
- Modelo dimensional y dashboard: funcionando sobre los datos cargados.
- Pendiente: conectar la carga del modelo al flujo semanal y revisar la sensación (es léxico propio, no un modelo).

## Principios

- Respeto a los servidores: pausa de al menos 2 s entre peticiones y sin evadir captchas.
- Calidad de datos antes que velocidad; la corrida completa no debe superar 2 horas.
- Datos y textos en español; moneda COP si aplica.
