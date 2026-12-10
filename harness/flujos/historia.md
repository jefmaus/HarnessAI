# Flujo: refinar una historia hasta su spec

Úsalo cuando el usuario quiera planear una historia nueva. El resultado es una spec pequeña, aprobada por el usuario y lista para activar. No escribas código en este flujo.

1. **Entiende el pedido.** Si falta algo esencial, pregunta; como máximo 3 preguntas a la vez.
2. **Explora sin modificar nada.** Busca con `rg` o `grep` el código relacionado y abre solo los rangos que necesites. Revisa `python harness/scripts/adr.py indice` por decisiones previas que apliquen.
3. **Propón en el chat**, sin crear archivos todavía:
   - **Objetivo:** una o dos líneas.
   - **Criterios de aceptación:** `CA-1`, `CA-2`… cada uno verificable, con `Verifica: test` o `Verifica: manual`. En módulos con estrategia `none`, todos son `manual`.
   - **Fuera de alcance:** lo que esta historia no hace.
   - **Contexto encontrado:** de 2 a 5 líneas con archivos o patrones relevantes y por qué.
   - **Tareas:** pasos pequeños, cada uno revisable por separado (un test y su código). Lo habitual son de 2 a 8; si salen más, propón dividir la historia.
   - **Contrato:** solo si aplica (endpoint, payload, firma o comando que debe respetarse).
   Prefiere lo mínimo: es más fácil agregar después que quitar.
4. **Ajusten juntos** hasta que el usuario apruebe de forma explícita.
5. **Crea la spec** con `python harness/scripts/new-spec.py <slug> --titulo "<título>"` y complétala con lo aprobado, sin agregar nada nuevo. En `Aprobada:` anota la fecha, quién aprobó y la fuente (ticket, correo o "chat"). Si continúa una spec cerrada, anota `Relacionada:` con su ruta. Borra las secciones de plantilla que no apliquen, como *Contrato*.
6. **Entrégala:** muéstrale al usuario la ruta y pídele que commitee la spec y que, cuando quiera empezar, ejecute en su terminal `python harness/scripts/activate-spec.py <nombre>`.

Una historia por spec: si el usuario pide varias cosas, crea una spec por cada una.
