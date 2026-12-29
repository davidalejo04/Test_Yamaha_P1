# AGENTS.md

aplicación para obtener los datos mas adecuados para análisis de sentimientos sobre las publicaciones de la marca Yamaha en redes sociales usando webscrapping.

## Estructura

- Un archivo de recolección (`app.py`) y un dashboard aprobado (`dashboard.py`, en la raíz). `README.md` en la raíz: presentación y guía de uso del repo.
- Dashboard: `streamlit run dashboard.py` lee `social.fact_mencion` (conexión `MONCHS` / `TEST`, auth Windows). Muestra palabras más usadas y sensación (positiva, neutra o negativa) por red, con léxico propio en español e inglés.
- Por ahora esta evaluada en ambiente local.
- Se ejecuta una vez a la semana.


## Reglas que no se deben romper

- No crear archivos nuevos en la raíz salvo que el usuario lo pida. Toda funcionalidad nueva necesita aprobación explícita y queda registrada en `AGENTS.md`.
- Principios del proyecto en `docs/constitution.md`. Si una petición los contradice, avisar antes de implementar.
- La moneda es COP, en pesos enteros (`Intl` con `es-CO`, sin decimales). No volver a euros.


## Modelo de datos 

- Origen: `dbo.social_menciones_yamaha` (base `TEST`, SQL Server `MONCHS`). Una fila por publicación o comentario.
- Modelo dimensional en el esquema `social` (aprobado): `social.fact_mencion` (grano: una fila por publicación o comentario) con dimensiones `social.dim_red`, `social.dim_tipo`, `social.dim_idioma`, `social.dim_autor` y `social.dim_fecha`.
- Carga: `EXEC social.cargar_modelo;` reconstruye el modelo completo desde el origen en una transacción. Creación inicial: `modelo_social.sql` (en la carpeta temporal, no en el proyecto).
- No tocar `dbo.dim_*`, `dbo.fact_*`, `dbo.clean_*`, `dbo.stg_*`: pertenecen a otros datos.


## Verificación

- Antes de dar algo por terminado, revisar la consola del navegador: no debe haber errores.

## Agentes 

- Conviven dos juegos de agentes con el mismo flujo SDD: OpenCode en `.opencode/` (agentes y comandos) y Claude Code en `.claude/` (`CLAUDE.md`, `agents/`, `commands/`). Ninguno lee la carpeta del otro. Puede que en este proyecto te indique solo trabaja un agente.
- Skills compartidas, una sola copia en `.agents/skills/` (`sdd/SDD.md`, `frontend-design`, `web-design-guidelines`). Claude Code las lee por ruta: no crear `.claude/skills/`, porque OpenCode también busca ahí.


## Forma de trabajar 
- Haz solo lo que se pide: no añadas funcionalidades por tu cuenta. 
- Cambios pequeños y enfocados; no reescribas lo que ya funciona. 
- Al terminar, resume qué has cambiado y cualquier decisión que deba revisar. 

## Limites

- ✅Siempre: mantener los textos en español 
- ⚠Pregunta antes: crear archivos nuevos, cambiar el formato.
- Nunca: añadir dependencias, frameworks o un paso de build.
