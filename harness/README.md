# Manual de HarnessAI

Este manual es para personas: el agente no lo carga. Sus instrucciones están en `AGENTS.md` y en `harness/flujos/`.

## El ciclo

| Paso | Quién | Cómo |
| --- | --- | --- |
| Refinar la historia | Agente y tú, en el chat | El agente sigue `flujos/historia.md`: explora, propone objetivo, criterios, fuera de alcance y tareas, y espera tu aprobación |
| Crear la spec | Agente | `new-spec.py <slug>` y la completa con lo aprobado |
| Commitear la spec | Tú | `git commit`: la fecha prueba que los criterios existían antes del código |
| Activar | Tú, en la terminal | `activate-spec.py <nombre>`: muestra las tareas, pide tu aprobación y escribe `Tareas aprobadas:` |
| Implementar una tarea | Agente | Test en rojo, código mínimo, `verify.py`, resumen; se detiene y espera |
| Revisar y commitear | Tú, en la terminal | `git commit`: el hook verifica y te pide confirmación |
| Verificar criterios | Agente | Sigue `flujos/cierre.md` y anota cómo se verificó cada criterio |
| Cerrar | Tú, en la terminal | `finish-feature.py`: valida, verifica, genera el registro git y archiva en `done/` |

Si cambias de agente a mitad de una historia, el nuevo ejecuta `status.py` y sabe dónde iban.

## Estructura

```
AGENTS.md                 instrucciones para cualquier agente (siempre cargado)
.ignore                   excluye harness/specs/done/ de las búsquedas
harness/
  config.json             módulos: ruta, estrategia de tests, patrones y comandos
  adr.md                  memoria técnica
  specs/                  _plantilla.md, backlog/, active/ (una sola) y done/ (inmutable)
  flujos/                 setup.md, historia.md y cierre.md
  scripts/                scripts del arnés (Python sin dependencias)
  .githooks/              pre-commit y prepare-commit-msg
```

## Specs

Cada historia es un archivo `AAAA-MM-DD-slug.md`. Pasa por `backlog/`, `active/` y `done/` solo mediante scripts. La plantilla (`specs/_plantilla.md`) tiene objetivo, criterios de aceptación (`CA-n`), fuera de alcance, contrato si aplica, contexto encontrado, tareas, cambios en el camino y cierre.

La evidencia queda en la propia spec y en git:

1. El commit de la spec, anterior al código.
2. *Cambios en el camino*: todo cambio de alcance aprobado, con fecha y motivo.
3. *Verificación de criterios*: el test o la verificación manual de cada criterio.
4. *Registro git*, generado por `finish-feature.py` y no por la IA: commits de la historia, archivos tocados y tests añadidos, modificados o borrados.

Las specs cerradas no se modifican. Lo que falte va en una spec nueva con `Relacionada:`.

## Commits

Al ejecutar `git commit` en tu terminal:

1. `pre-commit` comprueba que haya una persona en la terminal. Cancela si no hay terminal o si el commit lo lanzó un agente de IA, aunque el agente tenga una terminal propia donde podría responder. Al agente lo detecta de dos formas: por las variables que los agentes ponen en el entorno de sus comandos (`CLAUDECODE`, `CODEX_THREAD_ID`, `GEMINI_CLI`, `OPENCODE`, `AI_AGENT`…) y por sus procesos padre (`claude`, `codex`, `gemini`, `opencode`…). La lista está en `harness/scripts/_comun.py`.
2. Rechaza el commit si modifica una spec de `done/` o si cierra más de una tarea.
3. Busca secretos y ejecuta `verify.py` sobre los módulos tocados.
4. Si cambia o borra un test existente, o agrega una marca que omite tests (`it.skip`, `@pytest.mark.skip`, `@Disabled`…), te muestra las líneas y pide tu aprobación.
5. Te muestra un resumen y pregunta: `s` (sí), `n` (cancelar) o `m` (cambio menor, sin spec).
6. `prepare-commit-msg` agrega los trailers al mensaje:

```
feat(api): rechazar email duplicado

Spec: 2026-10-23-registro
Tests-modificados: aprobado
```

`git log --grep="Spec: 2026-10-23-registro"` lista todos los commits de una historia.

**Otras operaciones de git:**

- `merge`, `rebase`, `cherry-pick` y `stash` funcionan sin preguntar, porque reaplican commits que ya confirmaste.
- `git revert` y `git commit --no-verify` saltan el `pre-commit`, así que `prepare-commit-msg` te pide confirmación en la terminal. Un agente queda bloqueado, aunque escriba a mano la marca de confirmación en `.git/harness/`.

**Terminales integradas:** la terminal que trae la app de un agente (por ejemplo, el panel Terminal de la app de Claude) cuelga del proceso del agente, y el agente puede escribir en ella. El hook la trata como del agente y rechaza el commit: haz los commits desde una terminal que abras tú. Las terminales de los IDE (VS Code, IntelliJ, Cursor) no se marcan por sus procesos, porque son tuyas.

**Límite:** `git -c core.hooksPath=... commit` evita ambos hooks. Un agente con acceso a la shell puede saltarse cualquier hook si se lo propone; la detección frena al agente que responde una pregunta como cualquier otro prompt, no a uno que borre sus variables y se desligue de sus procesos. Por eso los adaptadores bloquean esos comandos donde la herramienta lo permite, y `status.py` avisa si aparecen commits sin `Spec:` ni `Cambio-Menor:`.

## Scripts

| Script | Para qué |
| --- | --- |
| `status.py` | Spec activa y tareas, último check, cambios sin commitear, rama, módulos, hooks y avisos |
| `verify.py` | Lint, build y tests con salida resumida: todos, un módulo, `--changed`, `--staged` o `--file RUTA` |
| `new-spec.py` | Crea una spec en `backlog/` desde la plantilla |
| `activate-spec.py` | Aprueba las tareas en la terminal y activa la spec |
| `deactivate-spec.py` | Devuelve la spec activa al backlog con su progreso |
| `finish-feature.py` | Cierra la spec, genera el registro git y la archiva |
| `adr.py` | Memoria técnica: `agregar`, `indice` y `ver` |
| `secret-scan.py` | Busca credenciales en el staging (lo usa el hook) |
| `commit-guard.py` | Lógica de los hooks |
| `setup-agents.py` | Adaptadores por agente y activación de hooks |

## Agentes y adaptadores

El núcleo es agnóstico: `AGENTS.md`, los scripts y los hooks de git funcionan igual con cualquier agente. `setup-agents.py` agrega una capa extra según la herramienta: preguntar antes de `git commit` y bloquear `git push`, `git -c`, `git config`, `merge`, `rebase`, `revert` y `cherry-pick`.

| Agente | Lee `AGENTS.md` | Qué genera |
| --- | --- | --- |
| Claude Code | Sí (si no hay `CLAUDE.md`; si lo hay, el setup ofrece importarlo) | `.claude/settings.json` |
| Codex | Sí | `.codex/rules/harness.rules` (requiere marcar el proyecto como confiable) |
| OpenCode | Sí | `opencode.json` |
| Gemini CLI | Con `context.fileName` | `.gemini/settings.json`; los permisos solo existen a nivel de usuario: el setup los muestra |
| Antigravity | Sí | Nada en el proyecto; los permisos son de usuario: el setup los muestra |

Si ya tienes esos archivos, el setup agrega sus reglas sin borrar las tuyas.

## Memoria técnica

`adr.md` guarda decisiones de arquitectura, trampas de dependencias y soluciones no triviales. No guarda diffs, tareas ni bitácoras. Cada entrada tiene un formato fijo, así que el agente consulta el índice (`adr.py indice`) y lee solo la entrada que necesita (`adr.py ver <texto>`).

## Windows

Los hooks y los scripts funcionan en Windows con Git for Windows y Python. Las confirmaciones leen el teclado de la consola: haz los commits desde PowerShell, CMD o Windows Terminal, no desde la terminal integrada de un agente. En Git Bash con mintty, usa `winpty` o activa la pseudo-consola (ConPTY).

Los hooks empiezan con `#!/bin/sh` y no con `#!/usr/bin/env bash`: en Git for Windows, `env` se reemplaza por `bash` y Windows pierde el vínculo con el proceso padre que se usa para detectar agentes. Para seguir los procesos de Git Bash, el arnés consulta también el `ps` de MSYS que trae Git.
