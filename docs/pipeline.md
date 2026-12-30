# Pipeline de datos

Flujo semanal de punta a punta, desde la recolección hasta el dashboard. Todo corre en local sobre Windows.

```
 YouTube ─┐
 X ───────┼─> app.py (Playwright, perfil persistente)
 Instagram┘        |
                   v
        dbo.social_menciones_yamaha  (upsert por red + id_contenido)
                   |
                   v   EXEC social.cargar_modelo;   (manual, pendiente de automatizar)
        social.fact_mencion + dim_red, dim_tipo, dim_idioma, dim_autor, dim_fecha
                   |
                   v
        dashboard.py (Streamlit, léxico para sensación)
```

## 1. Recolección (`app.py`)

Ejecución: `python app.py` (una vez a la semana). Sale con código 0 si las tres redes terminan bien, o 1 si alguna falla o no hay conexión a SQL.

- Redes en orden secuencial: YouTube, X, Instagram. Una pausa mínima de 2 s entre peticiones.
- Ventana: últimos 7 días más 24 h. Cuentas oficiales: comentarios hasta 30 días; en X, hasta 90 días.
- Fallo, captcha o sesión no iniciada en una red: esa red se marca como fallida y las demás siguen.
- Escritura: cada registro entra con `upsert` por `(red, id_contenido)`. No hay `DELETE`.
- Sin `--iniciar-sesion` la recolección usa el perfil dedicado `%LOCALAPPDATA%\TestYamaha\perfil-navegador`.

Login inicial (una vez, o cuando caduque la sesión): `python app.py --iniciar-sesion`. X requiere cookie `auth_token` e Instagram `sessionid`.

## 2. Modelo dimensional (`social.cargar_modelo`)

Reconstruye el modelo completo desde `dbo.social_menciones_yamaha` dentro de una transacción. Si algo falla, hace rollback y no deja el modelo a medias.

```sql
EXEC social.cargar_modelo;
```

Esta carga todavía no está conectada a `app.py`. Hasta que se apruebe la automatización, hay que ejecutarla a mano después de cada recolección.

Comprobación recomendada tras cada carga: el número de filas de `social.fact_mencion` debe coincidir con `dbo.social_menciones_yamaha`.

## 3. Dashboard (`dashboard.py`)

Ejecución: `streamlit run dashboard.py` (puerto 8502 en las pruebas). Lee `social.fact_mencion` con sus dimensiones y guarda el resultado en caché 10 minutos.

- Palabras más usadas: se limpian URLs, menciones y palabras comunes antes de contar.
- Sensación por red: léxico propio en español e inglés. Un texto es positivo si tiene más palabras positivas, negativo si tiene más negativas, y neutro en otro caso.
- Si la conexión falla muestra un mensaje en español; si no hay datos, avisa de que hay que cargar el modelo.

## Frecuencia y responsables

| Paso | Frecuencia | Cómo |
|---|---|---|
| Recolección | Semanal | `python app.py` |
| Carga del modelo | Tras cada recolección | `EXEC social.cargar_modelo;` |
| Dashboard | Cuando se necesite | `streamlit run dashboard.py` |

## Pendiente

- Conectar la carga del modelo al final de `app.py` (funcionalidad nueva, requiere aprobación).
- Unificar el servidor SQL: `app.py` usa `localhost` y el dashboard usa `MONCHS`. Son la misma instancia local, pero conviene un único valor.
- Datos de X: el extractor tiene el DOM actualizado, pero falta una corrida completa para comprobarlo.
