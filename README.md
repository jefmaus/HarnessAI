# HarnessAI

Un arnés para programar con IA en modo **pair programming**: el agente escribe el código, tú diriges y apruebas cada paso, y nada entra al historial de git sin tu confirmación. Funciona con cualquier agente que lea `AGENTS.md` (Claude Code, Codex, OpenCode, Gemini CLI, Antigravity y otros).

## Por qué

Las reglas escritas en Markdown son sugerencias para un modelo; los scripts y los hooks de git no. HarnessAI pone el control donde la IA no puede saltárselo:

- **Los commits los confirmas tú en tu terminal.** El hook te pregunta y rechaza los commits que lanza un agente, aunque tenga una terminal donde podría responder o use `--no-verify`: lo reconoce por las variables de entorno que ponen los agentes y por sus procesos padre.
- **Una tarea a la vez.** El agente se detiene después de cada tarea; un commit puede cerrar una sola.
- **Lo mecánico lo hacen scripts.** Crear, activar, pausar y cerrar specs, verificar, buscar secretos y generar evidencia no queda a la interpretación del modelo.
- **Poco contexto.** En cada sesión se cargan solo `AGENTS.md` y la spec activa, y los scripts devuelven salidas resumidas.
- **Evidencia.** Cada historia cerrada guarda qué se pidió, qué cambió en el camino y qué se hizo, con los commits y tests que lo prueban.

## Requisitos

- Git 2.20 o superior.
- Python 3.8 o superior, sin dependencias externas.

## Instalación en un proyecto

1. Copia `harness/`, `AGENTS.md` y `.ignore` a la raíz de tu proyecto. Si ya tienes un `AGENTS.md`, une su contenido con este.
2. Commitea esos archivos.
3. Pídele a tu agente: *"Configura el arnés siguiendo harness/flujos/setup.md"*. Inspecciona el repo, te propone la configuración (incluida la estrategia de tests de cada módulo) y prueba cada comando antes de guardarlo.
4. En tu terminal: `python harness/scripts/setup-agents.py`. Eliges tus agentes y se activan los hooks. Repite este paso cada vez que clones el repo: la configuración de hooks no viaja con `git clone`.

## Cómo se trabaja

1. **Refinan una historia** en el chat: objetivo, criterios, fuera de alcance y tareas. Con tu aprobación, el agente la guarda como spec y tú la commiteas.
2. **La activas** en tu terminal con `python harness/scripts/activate-spec.py <nombre>`, que te muestra las tareas y te pide aprobarlas.
3. **Una tarea a la vez:** el agente escribe el test y el código mínimo, corre la verificación, te muestra el resultado y espera. Tú revisas y haces el commit, que pide tu confirmación.
4. **Cierras** con `python harness/scripts/finish-feature.py`: valida la spec, corre la verificación, genera el registro git y la archiva en `harness/specs/done/`.

Para un typo o un bug evidente no hace falta spec: al commitear respondes `m` y queda marcado como cambio menor.

El manual completo está en [harness/README.md](harness/README.md).

## Windows

Haz los commits y ejecuta `activate-spec.py` y `finish-feature.py` desde PowerShell, CMD o Windows Terminal, no desde la terminal integrada de un agente (el hook la rechaza porque el agente también puede escribir en ella). En Git Bash con la terminal mintty, Python no puede leer el teclado para la confirmación, salvo que uses `winpty` o tengas activada la pseudo-consola (ConPTY).

## Novedades de la versión 2

- Commits confirmados en la terminal, con trailers `Spec:`, `Cambio-Menor:` y `Tests-modificados:` para la trazabilidad.
- Tareas dentro de la spec, aprobadas en la terminal al activar; una tarea por commit.
- Registro git generado al cerrar; `done/` inmutable y fuera de las búsquedas.
- Guardia de tests: cambiar o desactivar un test existente pide tu aprobación.
- `status.py`, salida resumida de `verify.py` y `AGENTS.md` de menos de 100 líneas.
- Adaptadores opcionales por agente y núcleo agnóstico.
- Se eliminan los IDs numéricos, `rebase-spec.py` y la memoria JSONL, que estaban pensados para equipos.
