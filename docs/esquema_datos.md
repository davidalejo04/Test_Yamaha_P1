# Esquema de datos

Base `TEST` en SQL Server local (`MONCHS`, autenticación de Windows). Hay dos capas: el origen que escribe la recolección y el modelo dimensional que lee el dashboard.

## Origen: `dbo.social_menciones_yamaha`

Una fila por publicación (`tipo = 'publicacion'`) o comentario (`tipo = 'comentario'`) de YouTube, X o Instagram. Clave de negocio: `(red, id_contenido)`; el `upsert` actualiza en lugar de duplicar.

| Columna | Tipo | Nulo | Descripción |
|---|---|---|---|
| `id` | bigint | no | Clave técnica (identidad) |
| `red` | nvarchar(40) | no | `youtube`, `x`, `instagram` |
| `tipo` | nvarchar(30) | no | `publicacion` o `comentario` |
| `id_contenido` | nvarchar(400) | no | Id de la red; en Instagram, comentarios sin id real usan `sint-*` |
| `id_publicacion` | nvarchar(400) | sí | Publicación padre (solo comentarios) |
| `url_publicacion` | nvarchar(2000) | sí | Enlace a la publicación padre |
| `cuenta_oficial` | bit | no | 1 si el autor es una cuenta oficial de Yamaha |
| `texto` | nvarchar(max) | no | Texto de la publicación o comentario |
| `autor` | nvarchar(600) | sí | Usuario con `@` |
| `fecha_publicacion` | datetime2(6) | no | UTC, sin zona horaria |
| `url` | nvarchar(2000) | no | Enlace directo al contenido |
| `idioma` | nvarchar(40) | no | `es`, `en`, `pt` o `desconocido` (detección sencilla por texto) |
| `me_gusta` | int | sí | Me gusta |
| `comentarios` | int | sí | Número de respuestas o comentarios |
| `compartidos` | int | sí | Republicaciones o compartidos |
| `vistas` | bigint | sí | Vistas |
| `fecha_captura` | datetime2(6) | no | Momento de la recolección (UTC) |

Reglas de ventana: publicaciones de los últimos 7 días más 24 horas de margen. Las cuentas oficiales se revisan hasta 30 días para comentarios nuevos (en X, hasta 90 días).

## Modelo dimensional: esquema `social`

Creado con `sql/modelo_social.sql` y recargado con el procedimiento `social.cargar_modelo`. Lo separamos en su propio esquema para no mezclarlo con las tablas `dim_*`, `fact_*`, `clean_*` y `stg_*` de otros datos.

Grano del hecho: una fila por publicación o comentario, copiado de `dbo.social_menciones_yamaha`.

```
                 dim_fecha
                     |
dim_red ----- fact_mencion ----- dim_autor
                 |   |   |
            dim_tipo | dim_idioma
```

### `social.fact_mencion`

| Columna | Tipo | Clave / nota |
|---|---|---|
| `id_origen` | bigint | PK, igual que `id` del origen |
| `id_contenido` | nvarchar(400) | Dato de negocio (sin dimensión) |
| `id_publicacion` | nvarchar(400) | Publicación padre, si es comentario |
| `fecha` | date | FK a `dim_fecha` |
| `fecha_publicacion` | datetime2(6) | Momento exacto |
| `fecha_captura` | datetime2(6) | Momento de la recolección |
| `red_id` | int | FK a `dim_red` |
| `tipo_id` | int | FK a `dim_tipo` |
| `idioma_id` | int | FK a `dim_idioma` |
| `autor_id` | int | FK a `dim_autor`; nulo si el autor no existe |
| `cuenta_oficial` | bit | Medida de atributo (sin dimensión propia) |
| `texto` | nvarchar(max) | Texto para análisis |
| `url` | nvarchar(2000) | Enlace |
| `me_gusta`, `comentarios`, `compartidos` | int | Métricas (nulas si la red no las da) |
| `vistas` | bigint | Métrica (nula si la red no la da) |

Índice: `IX_social_fact_mencion_red_fecha` sobre `(red_id, fecha)`.

### Dimensiones

| Tabla | Clave | Contenido |
|---|---|---|
| `social.dim_red` | `red_id` | Red social (valor único) |
| `social.dim_tipo` | `tipo_id` | `publicacion` o `comentario` |
| `social.dim_idioma` | `idioma_id` | Idioma detectado |
| `social.dim_autor` | `autor_id` | Autor por red; restricción única `(red_id, autor)` |
| `social.dim_fecha` | `fecha` | Solo días con publicaciones; año, mes, día y semana ISO |

Las dimensiones se reconstruyen en cada carga. Por eso `autor_id` y `red_id` pueden cambiar de valor entre cargas: no los uses como clave externa fuera de este modelo.

## Lo que no existe todavía

- Columna de sentimiento: la clasificación la hace `dashboard.py` con léxico, no se guarda en la base.
- Calendario continuo: `dim_fecha` solo tiene días con datos.
- Historial de cambios: si una publicación se actualiza, la fila se sobrescribe.
