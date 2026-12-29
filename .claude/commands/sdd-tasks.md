---
description: SDD · Divide el plan en tareas pequeñas y verificables
argument-hint: <NNN-nombre>
---
Delega esta tarea al subagente `planner`, pasándole el texto completo de abajo. Enséñame su respuesta.

A partir de specs/$0/spec.md y specs/$0/plan.md, genera specs/$0/tasks.md
siguiendo el formato de la skill sdd (`.agents/skills/sdd/SDD.md`):
- Tareas pequeñas (máx. 20-30 min cada una), en orden de dependencia.
- Cada una con los RF que cubre y una línea "Hecho cuando:" verificable.
- Checkboxes.
- Intenta que no sean más de 10: si salen más, propón dividir la spec.
