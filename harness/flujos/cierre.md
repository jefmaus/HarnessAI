# Flujo: cerrar una historia

Úsalo cuando todas las tareas de la spec activa estén en `[x]` y el usuario haya commiteado la última.

1. Ejecuta `python harness/scripts/verify.py` (todos los módulos).
2. En `### Verificación de criterios`, escribe una línea por criterio:
   - `- CA-1: <nombre del test que lo prueba>`
   - `- CA-2: manual: <cómo se verificó>`
   Si un criterio no se cumple, díselo al usuario y no lo marques como verificado.
3. Revisa que *Cambios en el camino* refleje todo cambio de alcance aprobado durante el trabajo.
4. Muéstrale al usuario la verificación y pídele que ejecute en su terminal `python harness/scripts/finish-feature.py`. El script valida la spec, corre la verificación final, genera el registro git y archiva la spec en `harness/specs/done/`.
5. El usuario hace el commit del cierre.

No escribas `### Registro git`: lo genera el script a partir del historial.
Lo que falte después del cierre va en una spec nueva con `Relacionada: harness/specs/done/<nombre>.md`.
