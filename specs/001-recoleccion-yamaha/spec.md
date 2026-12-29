# Spec 001 — Recolección semanal de publicaciones de Yamaha en YouTube, X e Instagram

Estado: aprobada

## Contexto y objetivo

La herramienta alimenta un análisis de sentimiento sobre la marca Yamaha. Antes de analizar hace falta un conjunto de datos fiable y semanal con lo que se publica en redes sociales sobre la marca.

Esta primera versión cubre la recolección: cada semana se obtienen las publicaciones y comentarios recientes sobre Yamaha en YouTube, X e Instagram y se guardan en la base de datos SQL Server `TEST` de la instancia local `MONCHS` (autenticación de Windows). El análisis de sentimiento en sí no forma parte de esta versión.

## Usuarios

- **Analista de sentimiento:** consume los registros guardados en la base para clasificar y analizar la percepción de la marca.
- **Responsable de la herramienta:** lanza la corrida semanal en su equipo y revisa el resumen de qué se guardó y qué falló.

## Historias de usuario

- **HU-1.** Como analista de sentimiento, quiero que cada corrida semanal deje en la base las publicaciones y comentarios recientes sobre Yamaha en YouTube, X e Instagram, para analizarlos después.
- **HU-2.** Como analista de sentimiento, quiero que cada registro traiga red, tipo, texto, autor, fecha, URL, idioma y métricas de interacción, para contextualizar el sentimiento de cada registro.
- **HU-3.** Como responsable de la herramienta, quiero que un bloqueo o fallo en una red no impida guardar lo obtenido de las demás y que la corrida me diga qué falló, para no perder la semana de datos.
- **HU-4.** Como responsable de la herramienta, quiero poder repetir la corrida sin duplicar registros y con las métricas actualizadas, para corregir o relanzar sin ensuciar la base.

## Definiciones

- **Corrida:** una ejecución completa de la herramienta que recorre las tres redes.
- **Ventana vigente:** periodo que va desde 8 días antes del inicio de la corrida hasta el instante de inicio. Son los últimos 7 días más 24 horas de margen por zonas horarias.
- **Publicación:** contenido principal (vídeo de YouTube, publicación de X, publicación de Instagram).
- **Comentario:** respuesta o comentario asociado a una publicación.
- **Cuentas oficiales (lista aprobada):**
  - YouTube: `@YamahaMotorColombia` — https://www.youtube.com/@YamahaMotorColombia
  - X: `@yamahacolombia` — https://x.com/yamahacolombia
  - Instagram: `@yamahacolombia` — https://www.instagram.com/yamahacolombia/
- **Registro:** cada publicación o comentario que se guarda.

## Requisitos funcionales

- **RF-1.** CUANDO se inicia una corrida, EL SISTEMA busca en YouTube, X e Instagram, una red después de otra, las publicaciones que mencionan "Yamaha" y las publicaciones de las cuentas oficiales de Yamaha.
- **RF-2.** EL SISTEMA incluye como registros las publicaciones y comentarios de cualquier cuenta cuyo texto mencione "Yamaha", sin distinguir mayúsculas ni acentos en la búsqueda del término.
- **RF-3.** EL SISTEMA marca como cuenta oficial toda publicación hecha por una cuenta de la lista oficial de Yamaha y todo comentario hecho en una publicación de cuenta oficial o por una cuenta oficial, aunque su texto no mencione "Yamaha".
- **RF-4.** CUANDO un comentario tiene fecha dentro de la ventana vigente y pertenece a una publicación de una cuenta oficial de Yamaha o a una publicación que menciona "Yamaha", EL SISTEMA lo registra como comentario asociado a esa publicación, aunque la fecha de publicación de la publicación sea anterior a la ventana vigente.
- **RF-5.** EL SISTEMA guarda en cada registro: red, tipo (publicación o comentario), identificador del contenido en la red, identificador y URL de la publicación asociada (solo en comentarios, aunque la publicación asociada no esté guardada como registro), marca de cuenta oficial, texto, autor, fecha de publicación del propio registro, URL, idioma, métricas que la red exponga (me gusta, comentarios, compartidos y vistas) y fecha de captura.
- **RF-6.** CUANDO se inicia una corrida, EL SISTEMA admite únicamente registros cuya fecha de publicación esté dentro de la ventana vigente; los demás no se guardan ni se actualizan. La publicación matriz de un comentario no se guarda como registro si su fecha está fuera de la ventana, pero sus comentarios dentro de la ventana sí (RF-4).
- **RF-7.** CUANDO un registro extraído ya existe en la base (mismo identificador en la misma red), EL SISTEMA actualiza su texto, marca de cuenta oficial, métricas y fecha de captura sin crear un registro nuevo.
- **RF-8.** CUANDO un registro extraído no existe en la base, EL SISTEMA lo inserta.
- **RF-9.** EL SISTEMA persiste los registros en la base de datos `TEST` de la instancia local `MONCHS` de SQL Server con autenticación de Windows; nunca pide credenciales propias de la base.
- **RF-10.** SI una red pide captcha, rechaza el acceso, no tiene sesión iniciada o deja de responder, ENTONCES EL SISTEMA detiene la extracción de esa red, conserva los registros de esa red ya extraídos y continúa con las redes restantes.
- **RF-11.** EL SISTEMA usa la sesión ya iniciada por el usuario en el navegador local visible; SI una red no tiene sesión iniciada, ENTONCES la trata como fallo de esa red según RF-10, sin solicitar usuario ni contraseña.
- **RF-12.** MIENTRAS extrae de una red, EL SISTEMA espera al menos 2 segundos entre peticiones consecutivas a esa misma red.
- **RF-13.** CUANDO una misma publicación o comentario aparece más de una vez durante una corrida (por ejemplo, por varias búsquedas), EL SISTEMA produce un solo registro.
- **RF-14.** SI un contenido no tiene una fecha de publicación determinable, ENTONCES EL SISTEMA lo descarta y lo cuenta como descartado en el resumen.
- **RF-15.** SI la base de datos no es accesible al inicio de la corrida, ENTONCES EL SISTEMA no inicia la extracción y termina con error.
- **RF-16.** SI falla el guardado en la base durante la corrida, ENTONCES EL SISTEMA informa el error y termina con error.
- **RF-17.** CUANDO termina la corrida, EL SISTEMA muestra en español un resumen por red con registros nuevos, actualizados, descartados y, si aplica, el motivo del fallo, además de los totales de la corrida.
- **RF-18.** SI al menos una red falló o hubo un error de base de datos, ENTONCES EL SISTEMA termina con código de salida distinto de cero; en caso contrario termina con código cero.
- **RF-19.** CUANDO una red responde sin resultados dentro de la ventana vigente, EL SISTEMA la considera completada con cero registros y no como fallo.
- **RF-20.** SI una publicación o comentario ya guardado deja de estar disponible en una corrida posterior, ENTONCES EL SISTEMA conserva el registro existente sin borrarlo ni modificarlo.
- **RF-21.** SI el idioma del texto no se puede determinar, ENTONCES EL SISTEMA registra el idioma como "desconocido" y no descarta el registro.
- **RF-22.** Para localizar comentarios recientes en publicaciones antiguas, EL SISTEMA revisa los comentarios de las publicaciones de las cuentas oficiales de Yamaha publicadas en los últimos 30 días y los de las publicaciones que devuelve la búsqueda de menciones, aunque su fecha de publicación sea anterior a la ventana vigente.

## Requisitos no funcionales

- **RNF-1.** Una corrida completa con las tres redes disponibles termina en 2 horas o menos.
- **RNF-2.** La herramienta se entrega como un único archivo ejecutable de Python y se lanza manualmente en local una vez por semana.
- **RNF-3.** La herramienta no solicita, muestra ni almacena credenciales de las redes sociales ni de la base de datos.
- **RNF-4.** Todos los mensajes de consola y el resumen final están en español.
- **RNF-5.** La herramienta no instala dependencias nuevas sin avisar y obtener aprobación previa (Constitución, punto 1).
- **RNF-6.** Dos corridas seguidas sobre la misma ventana dejan el mismo número de registros en la base (idempotencia).

## Casos límite

- **Menciones fuera de contexto:** "Yamaha" en instrumentos musicales, otros países u otros idiomas se incluye igual; no se filtra por tema, país ni idioma.
- **Publicación antigua con comentario reciente:** la publicación no se guarda como registro por estar fuera de la ventana, pero sus comentarios con fecha dentro de la ventana sí se guardan, asociados a su identificador y URL (RF-4, RF-22).
- **Mismo identificador en dos redes:** son dos registros distintos porque la identidad del registro es red + identificador.
- **Fallo a mitad de una red:** lo ya extraído de esa red se conserva y se guarda; no se reintenta automáticamente dentro de la misma corrida.
- **Métrica no expuesta por la red:** queda vacía (nula) y no se considera error.
- **Publicación de cuenta oficial encontrada también por búsqueda de mención:** un solo registro (RF-13), marcado como cuenta oficial.
- **Contenido futuro por reloj desfasado:** un registro con fecha posterior al inicio de la corrida no entra en la ventana vigente.

## Fuera de alcance

- Calcular, clasificar o almacenar la puntuación de sentimiento.
- Cualquier interfaz gráfica, panel o informe visual.
- Redes distintas de YouTube, X e Instagram (Facebook, TikTok, foros, prensa, etc.).
- Gestionar el inicio de sesión en las redes o resolver captchas.
- Reintentos automáticos programados, ejecución desatendida o programación de tareas.
- Borrar de la base registros cuya publicación original fue eliminada.
- Filtrar por país, idioma o temática (motos frente a instrumentos).
- Descargar imágenes, vídeos u otros archivos adjuntos.

## Criterios de finalización

- [ ] Con sesión iniciada en las tres redes, una corrida guarda registros nuevos de cada red en la base `TEST` y el resumen coincide con lo consultado en la base.
- [ ] Ejecutar dos veces la misma corrida no aumenta el número de registros y sí actualiza métricas y fecha de captura.
- [ ] Ningún registro con fecha fuera de la ventana vigente queda guardado.
- [ ] Un comentario reciente en una publicación con más de 7 días queda guardado y asociado al identificador y la URL de esa publicación.
- [ ] Forzando un fallo en una red, las otras dos se guardan, el resumen lo explica y el código de salida es distinto de cero.
- [ ] Sin acceso a la base al inicio, la corrida no extrae y termina con error.
- [ ] Una corrida completa con las tres redes disponibles tarda 2 horas o menos.
- [ ] Todo el texto mostrado al usuario está en español.

## Dudas abiertas

Ninguna. Las dos dudas del borrador quedaron resueltas: lista de cuentas oficiales aprobada por el usuario (ver Definiciones) y comentarios recientes en publicaciones antiguas incluidos (RF-4 y RF-22).
