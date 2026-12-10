# Flujo: configurar el arnés en un proyecto

Úsalo una vez por proyecto, cuando `status.py` diga que el arnés no está configurado. No escribas ningún archivo sin la aprobación del usuario.

1. **Inspecciona sin preguntar:** archivos de proyecto (`package.json`, `pyproject.toml`, `requirements.txt`, `go.mod`, `pom.xml`, `build.gradle`, `*.csproj`, `Cargo.toml`, `composer.json`), estructura de carpetas, scripts de lint, build y test existentes y convenciones visibles en el código.
2. **Propón en el chat un borrador** de:
   - `AGENTS.md`: solo las secciones *Proyecto* (máximo 3 líneas) y *Stack y convenciones*. El resto de `AGENTS.md` no se toca.
   - `harness/config.json`: un módulo por cada parte con su propio stack (por ejemplo, backend y frontend). Para cada módulo:
     - `path`: ruta relativa a la raíz (`.` si es la raíz).
     - `test_strategy`: `dedicated` (tests en una carpeta aparte), `co-located` (tests junto al código) o `none` (sin tests). **Pregunta siempre la estrategia de cada módulo**, proponiendo una por defecto.
     - `test_patterns`: si tiene tests, patrones relativos al módulo; por ejemplo `tests/**/test_*.py`, `*.spec.ts`, `*_test.go` o `src/test/**`. Un patrón sin `/` vale en cualquier carpeta.
     - `commands`: `lint`, `build`, `test` y `test_file` (con `{file}`), o `null` si no aplica. Deben ser no interactivos: nada de modo watch.
   Pregunta solo lo que no puedas inferir.
3. **Prueba en seco:** ejecuta cada comando una vez. Si el módulo tiene tests, el comando debe correr y encontrar al menos un test. Si todavía no hay tests, díselo al usuario y acuerden qué hacer. Nunca registres un comando que no probaste.
4. **Con la aprobación del usuario**, escribe las dos secciones de `AGENTS.md` y `harness/config.json` con `"configured": true`.
5. Pídele al usuario que ejecute en su terminal `python harness/scripts/setup-agents.py` para elegir sus agentes y activar los hooks.
6. Ejecuta `python harness/scripts/verify.py` y `python harness/scripts/status.py`, y confirma que todo queda en verde.

## Ejemplo de `harness/config.json`

```json
{
  "configured": true,
  "modules": [
    {
      "name": "api",
      "path": "api",
      "test_strategy": "dedicated",
      "test_patterns": ["tests/**/test_*.py"],
      "commands": {
        "lint": "ruff check .",
        "build": null,
        "test": "pytest -q",
        "test_file": "pytest -q {file}"
      }
    },
    {
      "name": "web",
      "path": "web",
      "test_strategy": "none",
      "commands": {
        "lint": "npm run lint",
        "build": "npm run build",
        "test": null,
        "test_file": null
      }
    }
  ]
}
```
