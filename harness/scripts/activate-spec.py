#!/usr/bin/env python3
"""
Activa una spec: la mueve de backlog/ a active/ después de que el usuario aprueba
sus tareas en la terminal.

La aprobación se lee directamente de la terminal, no de la entrada estándar: un agente
que ejecuta el script sin una terminal interactiva no puede aprobar por el usuario.
Al aprobar, el script escribe 'Tareas aprobadas: <fecha>' en la spec.

Uso:
    python harness/scripts/activate-spec.py <nombre>     (ej. 2026-10-23-registro)
    python harness/scripts/activate-spec.py              (lista las specs del backlog)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "ACTIVATE-SPEC"


def _cambios_sin_commit(ruta: Path):
    """True si la spec no está commiteada tal como está ahora; None fuera de un repo git."""
    if not c.es_repo_git():
        return None
    relativa = c.rel(ruta)
    if c.git("ls-files", "--error-unmatch", "--", relativa).returncode != 0:
        return True
    if not c.tiene_head():
        return True
    return c.git("diff", "--quiet", "HEAD", "--", relativa).returncode != 0


def main(argv=None) -> int:
    c.configurar_consola()
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        disponibles = [p.stem for p in c.specs_en(c.BACKLOG_DIR)]
        print("Uso: python harness/scripts/activate-spec.py <nombre>")
        print("Specs en backlog: " + (", ".join(disponibles) if disponibles else "(ninguna)"))
        return 1

    nombre = c.nombre_limpio(argv[0])
    if not c.NOMBRE_SPEC.match(nombre):
        c.fallar(ETIQUETA, f"'{argv[0]}' no tiene el formato AAAA-MM-DD-slug.")
    origen = c.BACKLOG_DIR / f"{nombre}.md"
    if (c.DONE_DIR / f"{nombre}.md").exists():
        c.fallar(ETIQUETA, f"'{nombre}' ya está cerrada en done/. Lo que falte va en una spec nueva con 'Relacionada:'.")
    if (c.ACTIVE_DIR / f"{nombre}.md").exists():
        c.fallar(ETIQUETA, f"'{nombre}' ya está activa.")
    if not origen.is_file():
        c.fallar(ETIQUETA, f"no existe {c.rel(origen)}.")
    try:
        activa = c.spec_activa()
    except c.ErrorIntegridad as e:
        c.fallar(ETIQUETA, str(e))
    if activa is not None:
        c.fallar(
            ETIQUETA,
            f"ya hay una spec activa: {activa.stem}.\n"
            "   Ciérrala con finish-feature.py o páusala con deactivate-spec.py antes de activar otra.",
        )

    texto, salto = c.leer_texto(origen)
    lista = c.tareas(texto)
    if not lista:
        c.fallar(ETIQUETA, "la spec no tiene tareas en '## Tareas'. Desglósalas con el agente antes de activarla.")
    if any(c.es_tarea_ejemplo(t["texto"]) for t in lista):
        c.fallar(ETIQUETA, "la spec todavía tiene la tarea de ejemplo de la plantilla ('<tarea>'). Reemplázala por las tareas reales.")

    c.exigir_terminal(ETIQUETA, f"python harness/scripts/activate-spec.py {nombre}")

    print(f"📋 Spec: {c.titulo_spec(texto) or nombre} ({nombre})")
    print(f"   Tareas ({len(lista)}):")
    for tarea in lista:
        print(f"     [{tarea['estado']}] {tarea['texto']}")
    if _cambios_sin_commit(origen):
        print("⚠️ La spec tiene cambios sin commitear. Lo recomendado es commitearla antes de activarla:")
        print("   así queda la evidencia de que los criterios existían antes del código.")

    if not c.confirmar(f"¿Apruebas estas {len(lista)} tareas y activas la spec?"):
        print(f"Cancelado: la spec sigue en {c.rel(origen)}.")
        return 1

    fecha = c.hoy()
    c.escribir_texto(origen, c.marcar_tareas_aprobadas(texto, fecha), salto)
    c.ACTIVE_DIR.mkdir(parents=True, exist_ok=True)
    destino = c.ACTIVE_DIR / f"{nombre}.md"
    shutil.move(str(origen), str(destino))
    print(f"✅ [{ETIQUETA}] Spec activa: {c.rel(destino)} · {len(lista)} tareas aprobadas el {fecha}.")
    print("   El agente trabaja una tarea a la vez y espera tu revisión después de cada una.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
