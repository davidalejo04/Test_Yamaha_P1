---
description: SDD · Nuevo requisito - primero la spec, luego el código
argument-hint: <NNN-nombre> <nuevo requisito>
---
Delega esta tarea al subagente `planner`, pasándole el texto completo de abajo. Enséñame su respuesta y espera mi aprobación.

Nuevo requisito para la spec specs/$0/ (el texto que va después del nombre de
la carpeta): $ARGUMENTS

NO toques código. Usa la skill sdd (`.agents/skills/sdd/SDD.md`).
1. Actualiza specs/$0/spec.md: nuevo RF (o cambio de uno existente) en EARS,
   sus casos límite y lo que queda fuera de alcance.
2. Indica qué partes de plan.md y tasks.md habría que cambiar después.
3. Muéstrame el diff de la spec y espera mi aprobación.
