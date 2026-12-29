---
description: Planifica una nueva funcionalidad antes de tocar código
argument-hint: <descripción de la funcionalidad>
---
Delega esta petición al subagente `planner`, pasándole el texto completo de abajo y el contenido de MEMORY.md. Después enséñame su respuesta tal cual y espera mi decisión.

Quiero añadir esta funcionalidad: $ARGUMENTS
Antes de escribir código, prepárame un plan con:
1. Cómo la vas a implementar, respetando las reglas de AGENTS.md.
2. Qué archivos vas a modificar y qué cambia en cada uno.
3. Los casos límite y las dudas que debo decidir yo antes de empezar.
4. Qué actualizarías en AGENTS.md y en MEMORY.md.
5. Por último me haces la pregunta de si quiero que confirmemos paso a paso o si vamos con todo: sí o no.
Ten en cuenta el estado actual del proyecto: @MEMORY.md
No modifiques ningún archivo hasta que apruebe el plan.
