# Claude Code en TestYamaha

Las reglas del proyecto están en AGENTS.md (compartido con OpenCode):

@../AGENTS.md

Al empezar, lee también `MEMORY.md` y `docs/constitution.md`.

## Convivencia con OpenCode

- OpenCode usa `.opencode/` (agentes y comandos) y `.agents/skills/`. Claude Code usa `.claude/`.
- No modifiques `.opencode/` ni `.agents/`. Si cambia un agente o un comando, el cambio se repite a mano en el otro lado.

## Skills (se leen por ruta, una sola copia)

- `.agents/skills/sdd/SDD.md`: flujo Spec-Driven Development. Úsala con `docs/constitution.md` o con cualquier archivo de `specs/`.
- `.agents/skills/frontend-design/SKILL.md`: al crear o cambiar la interfaz o `styles.css`.
- `.agents/skills/web-design-guidelines/SKILL.md`: al revisar la interfaz, la accesibilidad o la experiencia de uso.

## Agentes y comandos

- Subagentes en `.claude/agents/`: `planner`, `implementer`, `reviewer`. `coordinator` dirige el flujo SDD completo: se arranca con `claude --agent coordinator`.
- Comandos en `.claude/commands/`: `/feature`, `/sdd-constitution`, `/sdd-spec`, `/sdd-clarify`, `/sdd-plan`, `/sdd-tasks`, `/sdd-implement`, `/sdd-validate`, `/sdd-change`, `/sdd-status`.
