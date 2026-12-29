# Tareas 001 — Recolección semanal de publicaciones de Yamaha

Plan: `specs/001-recoleccion-yamaha/plan.md` (aprobado) · Spec: `specs/001-recoleccion-yamaha/spec.md` (aprobada)

Regla de implementación (skill SDD): una tarea cada vez, tests primero (en rojo), después el código, `python -m py_compile app.py` en verde, marcar la tarea y parar.

- [x] **T1. Esqueleto de `app.py` y funciones puras de tiempo.** RF-5, RF-6, RF-14, RF-22
  - Crear `app.py` (constantes de configuración, guarda `if __name__ == "__main__"`) y `tests/test_app.py`.
  - Implementar `calcular_ventana`, `en_ventana`, `en_ventana_oficial`, `parsear_fecha_iso`, `parsear_fecha_relativa`.
  - Hecho cuando: `python -m py_compile app.py` pasa y `pytest` cubre en verde los casos del plan (8 días exactos, límites inclusivos, fecha futura fuera, "hace 1 semana" = 7 días, "hace un momento" = 0, texto no reconocible → `None`).

- [x] **T2. Funciones puras de texto, oficiales, números, idioma e identificador.** RF-2, RF-3, RF-5, RF-7, RF-21
  - Implementar `normalizar_texto`, `menciona_yamaha`, `normalizar_usuario`, `es_cuenta_oficial`, `parsear_numero`, `detectar_idioma`, `id_comentario_sintetico`.
  - Hecho cuando: `pytest` en verde con "YAMAHA", "#yamaha", "@YamahaColombia", URL de perfil, "1,2 mil"→1200, "12 mil"→12000, "1.234"→1234, "1,5 M"→1500000, "2 K"→2000, idioma `desconocido` para texto vacío o solo números, e id sintético determinista y sensible a cada campo.

- [x] **T3. Resultado por red, resumen y código de salida.** RF-17, RF-18, RNF-4
  - Implementar `ResultadoRed`, `formatear_resumen`, `codigo_salida`.
  - Hecho cuando: `pytest` en verde: tres redes OK → código 0 con totales; una red con fallo → código 1 y motivo visible; `error_base=True` → código 1; todo el texto en español.

- [x] **T4. Capa SQL: conexión, tabla y upsert.** RF-7, RF-8, RF-9, RF-13, RF-15, RF-16, RF-20, RNF-6
  - Implementar `conectar_sql`, `asegurar_tabla`, `upsert`, `ErrorBase` y `registrar`.
  - Hecho cuando: en `TEST` existe `dbo.social_menciones_yamaha` con el esquema e índices del plan; guardar un registro de prueba lo inserta, repetirlo actualiza sin duplicar (comprobado con `sqlcmd`); sin conexión devuelve mensaje en español y código 1; no hay ningún `DELETE` en `app.py`. Borrar el registro de prueba al terminar.

- [x] **T5. Núcleo de corrida y navegador.** RF-1, RF-10, RF-11, RF-12, RF-15, RF-18, RNF-2, RNF-3
  - Implementar `Pausador`, `BloqueoRed`, `abrir_perfil_para_login` (modo `--iniciar-sesion`) y `main` con el bucle secuencial de redes, cierre ordenado y resumen.
  - Hecho cuando: `python app.py --iniciar-sesion` abre Chromium visible con el perfil `%LOCALAPPDATA%\TestYamaha\perfil-navegador` y no extrae nada; sin conexión a SQL `python app.py` no abre navegador y sale con código 1; test muestra que `Pausador` respeta 2 s entre peticiones.

- [x] **T6. Extractor de YouTube.** RF-1, RF-2, RF-3, RF-4, RF-5, RF-6, RF-10, RF-14, RF-22, RNF-1, RNF-4
  - Búsqueda de menciones ordenada por fecha, cuenta oficial (vídeos, Shorts, comunidad), lectura de metadatos y comentarios.
  - Hecho cuando: con sesión iniciada, una corrida real guarda publicaciones y comentarios de YouTube en `TEST` con fechas dentro de la ventana y `cuenta_oficial` correcto; un comentario en ventana de una publicación oficial de 8 a 30 días se guarda sin guardar la publicación; `pytest` y `py_compile` en verde.

- [ ] **T7. Extractor de X.** RF-1, RF-2, RF-3, RF-4, RF-5, RF-6, RF-10, RF-11, RF-14, RF-22, RNF-1, RNF-4
  - Comprobación de sesión, búsqueda `yamaha since:fecha` en "Más recientes", perfil `@yamahacolombia`, respuestas en la página de detalle.
  - Hecho cuando: corrida real guarda tweets y respuestas de X en `TEST` dentro de la ventana; una respuesta a publicación oficial sin mencionar "Yamaha" queda marcada como `cuenta_oficial`/asociada; sin sesión iniciada X termina como fallo aislado; `pytest` y `py_compile` en verde.

- [x] **T8. Extractor de Instagram.** RF-1, RF-2, RF-3, RF-4, RF-5, RF-6, RF-10, RF-11, RF-14, RF-22, RNF-1, RNF-4
  - Comprobación de sesión, perfil `@yamahacolombia`, hashtags `#yamaha` y `#yamahacolombia`, fecha, métricas y comentarios.
  - Hecho cuando: corrida real guarda publicaciones y comentarios de la cuenta oficial en `TEST`; dos corridas seguidas generan el mismo `id_contenido` sintético para los mismos comentarios; si una página de hashtag no muestra publicaciones termina con 0 candidatos sin error; `pytest` y `py_compile` en verde.

- [ ] **T9. Validación integral y documentación.** Todos los RF, RNF-1 a RNF-6
  - Ejecutar los criterios de finalización de la spec con `sqlcmd` como comprobación y cronometrar la corrida.
  - Actualizar `AGENTS.md` (funcionalidad, archivo, comando de ejecución) y `MEMORY.md`; pasar `spec.md` a `Estado: implementada`.
  - Hecho cuando: los 7 criterios de finalización de la spec quedan marcados con evidencia (consulta o resultado), la corrida completa cumple ≤ 2 h y `AGENTS.md` y `MEMORY.md` reflejan lo implementado.
