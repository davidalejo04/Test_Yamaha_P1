---
description: SDD · Valida la spec RF por RF (tests + navegador)
argument-hint: <NNN-nombre>
---
Delega esta tarea al subagente `reviewer`, pasándole el texto completo de abajo. Enséñame su respuesta.

Recorre specs/$0/spec.md requisito por requisito. Para cada RF indica qué test
lo cubre y el resultado de ejecutarlo con `node --check app.js`.

Los RF de interfaz que no se puedan testear con `node --check app.js`, verifícalos en
el navegador con las herramientas de Chrome disponibles (incluida la vista móvil de 375 px).

Si algún RF no está cubierto o falla, dilo claramente. NO arregles nada todavía.
Después comprueba los criterios de finalización y dame un veredicto:
¿la spec está cumplida?
