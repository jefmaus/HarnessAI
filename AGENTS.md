# AGENTS.md

Instrucciones para cualquier agente de IA que trabaje en este repositorio. Trabajamos en pair programming: el usuario dirige y aprueba; tú escribes el código. Los scripts y los hooks de git hacen cumplir las reglas importantes; no intentes rodearlos.

## Proyecto
<!-- Lo completa el setup (harness/flujos/setup.md). Máximo 3 líneas. -->
- Qué es: <qué problema resuelve>
- Para quién: <usuarios principales>
- Fuera del alcance: <lo que el proyecto no hace>

## Stack y convenciones
<!-- Lo completa el setup a partir del repo. -->
- <lenguajes, frameworks y librerías principales>
- <estructura de carpetas: dónde va cada cosa>
- <convenciones de código: nombres, estilo, manejo de errores>

Módulos, estrategia de tests y comandos de verificación: `harness/config.json` (`status.py` los resume).

## Al empezar cada sesión
1. Ejecuta `python harness/scripts/status.py` (usa `python3` si `python` no existe).
2. Si hay una spec activa, lee solo ese archivo de `harness/specs/active/`.
3. Si no hay spec activa, pregunta qué quiere el usuario: refinar una historia (sigue `harness/flujos/historia.md`), activar una del backlog o hacer un cambio menor.
4. Si el arnés no está configurado, sigue `harness/flujos/setup.md`.

## Ciclo de cada tarea
Una tarea a la vez, en el orden de la spec:
1. Di en una línea qué tarea vas a hacer y márcala `[-]` en la spec.
2. Si el módulo tiene tests: escribe el test, ejecútalo con `verify.py --file <ruta>` y confirma que falla por la razón esperada.
3. Escribe el código mínimo para que pase. Nada que la tarea no pida.
4. Ejecuta `verify.py --changed`.
5. Marca la tarea `[x]` y muestra: un resumen del diff, los nombres de los tests que agregaste o cambiaste y el resultado del check.
6. **Detente y espera.** El usuario revisa y hace el commit. No empieces la siguiente tarea hasta que te lo pida.

En módulos sin tests (estrategia `none`), el paso 2 no aplica: código, check y revisión del usuario.
Refactoriza solo cuando el usuario lo pida.
Cuando todas las tareas estén en `[x]`, sigue `harness/flujos/cierre.md`.

## Reglas
- Nunca hagas commit, push, merge, rebase ni revert, ni cambies la configuración de git. El hook pide la confirmación del usuario en su terminal y tú no puedes responderla.
- Nunca uses `--no-verify` ni edites `harness/.githooks/`, `harness/scripts/` o `harness/specs/done/`.
- `activate-spec.py` y `finish-feature.py` piden aprobación en la terminal: pídele al usuario que los ejecute.
- Si necesitas algo fuera del alcance o de las tareas aprobadas, detente y propónlo. Si el usuario aprueba, escríbelo primero en *Cambios en el camino* de la spec (fecha, qué y por qué) y después hazlo.
- No modifiques ni borres un test existente para que pase: corrige el código. Si crees que el test está mal, dilo y espera.
- Cambio menor (typo, bug evidente, pocas líneas sin comportamiento nuevo): propónlo como cambio menor y, si el usuario acepta, hazlo sin spec. Si crece, propón convertirlo en spec.
- No leas `harness/specs/done/` ni el backlog salvo que el usuario lo pida.
- Antes de proponer un cambio de diseño, revisa `adr.py indice` y lee solo la entrada relevante con `adr.py ver <texto>`. Si tomamos una decisión no obvia, propón registrarla con `adr.py agregar`.

## Contexto y tokens
- Busca con `rg` o `grep` antes de abrir archivos, y abre solo el rango de líneas que necesites.
- *Contexto encontrado* de la spec es un punto de partida, no un límite: si algo no cuadra, explora más y avísale al usuario.
- Los scripts devuelven salidas cortas: no repitas checks que ya pasaron.

## Comandos
Desde la raíz del repo: `python harness/scripts/<script>`.

| Script | Para qué | Quién |
| --- | --- | --- |
| `status.py` | Estado en pocas líneas | Agente |
| `verify.py [módulo · --changed · --file RUTA]` | Lint, build y tests con salida resumida | Agente |
| `new-spec.py <slug> --titulo "..."` | Crear la spec aprobada en el chat | Agente |
| `adr.py agregar · indice · ver` | Memoria técnica | Agente |
| `deactivate-spec.py` | Pausar la spec activa | Agente o usuario |
| `activate-spec.py <nombre>` | Aprobar las tareas y activar la spec | Usuario |
| `finish-feature.py` | Cerrar y archivar la spec | Usuario |
| `setup-agents.py` | Elegir agentes y activar los hooks | Usuario |
