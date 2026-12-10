#!/usr/bin/env python3
"""
Pausa la spec activa: la devuelve de active/ a backlog/ con sus tareas y su progreso.

Para retomarla se vuelve a activar con activate-spec.py, que pide aprobar las tareas de nuevo.

Uso:
    python harness/scripts/deactivate-spec.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "DEACTIVATE-SPEC"


def main(argv=None) -> int:
    c.configurar_consola()
    try:
        activa = c.spec_activa()
    except c.ErrorIntegridad as e:
        c.fallar(ETIQUETA, str(e))
    if activa is None:
        print(f"ℹ️ [{ETIQUETA}] No hay ninguna spec activa.")
        return 0

    destino = c.BACKLOG_DIR / activa.name
    if destino.exists():
        c.fallar(ETIQUETA, f"ya existe {c.rel(destino)}; resuelve ese conflicto antes de pausar.")
    c.BACKLOG_DIR.mkdir(parents=True, exist_ok=True)
    shutil.move(str(activa), str(destino))

    lista = c.tareas(c.leer_texto(destino)[0])
    hechas = sum(1 for t in lista if t["estado"] == "x")
    print(f"⏸️ [{ETIQUETA}] Spec pausada: {c.rel(destino)} ({hechas}/{len(lista)} tareas completadas; el progreso queda en la spec).")
    print(f"   Para retomarla: python harness/scripts/activate-spec.py {activa.stem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
