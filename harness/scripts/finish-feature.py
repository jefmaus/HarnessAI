#!/usr/bin/env python3
"""
Cierra la spec activa y la archiva en done/, con la aprobación del usuario en la terminal.

Antes de cerrar exige:
- todas las tareas en [x] y la línea 'Tareas aprobadas: <fecha>' (la escribe activate-spec.py);
- cada criterio CA-n con su línea en '### Verificación de criterios';
- ningún cambio sin commitear fuera de harness/specs/;
- la verificación completa en verde (verify.py).

Luego genera '### Registro git' desde el historial (no lo escribe la IA): commits de la
spec, archivos tocados, tests añadidos, modificados o borrados, y el resultado del check.

Uso:
    python harness/scripts/finish-feature.py
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "FINISH-FEATURE"
MAX_ARCHIVOS = 20


def _commits(nombre: str) -> list:
    """Commits de la spec: los que llevan 'Spec: <nombre>' y los que tocaron el archivo de la spec."""
    formato = "--format=%H%x1f%h%x1f%ad%x1f%s"
    encontrados = {}
    literal = re.sub(r"([.^$*+?()\[\]{}|\\])", r"\\\1", nombre)
    consultas = (
        ["-E", f"--grep=^Spec: {literal}$"],
        ["--", f"harness/specs/*/{nombre}.md"],
    )
    for consulta in consultas:
        resultado = c.git("log", "--no-merges", formato, "--date=short", *consulta)
        if resultado.returncode != 0:
            continue
        for linea in resultado.stdout.splitlines():
            partes = linea.split("\x1f")
            if len(partes) == 4:
                completo, corto, fecha, asunto = partes
                encontrados[completo] = (corto, fecha, asunto)
    # Orden del historial (padres antes que hijos): la hora sola empata si hay varios commits en un segundo.
    orden = {h: i for i, h in enumerate(c.git("rev-list", "--reverse", "--topo-order", "HEAD").stdout.split())}
    return [(h,) + encontrados[h] for h in sorted(encontrados, key=lambda h: orden.get(h, -1))]


def _archivos(commits: list) -> dict:
    """Ruta → estado agregado ('A' añadido, 'M' modificado, 'D' borrado), sin las specs."""
    estados = {}
    for completo, *_ in commits:
        resultado = c.git("show", "--no-renames", "--name-status", "--format=", completo)
        for linea in resultado.stdout.splitlines():
            partes = linea.split("\t")
            if len(partes) != 2:
                continue
            estado, ruta = partes[0][:1], partes[1]
            if ruta.startswith("harness/specs/"):
                continue
            previo = estados.get(ruta)
            if previo is None or estado == "D" or (previo == "D" and estado == "A"):
                estados[ruta] = estado
    return estados


def _lista_corta(rutas: list) -> str:
    visibles = ", ".join(f"`{r}`" for r in rutas[:MAX_ARCHIVOS])
    resto = len(rutas) - MAX_ARCHIVOS
    return visibles + (f" y {resto} más" if resto > 0 else "")


def construir_registro(nombre: str, modulos: list) -> tuple:
    """Devuelve (texto del registro, cantidad de commits)."""
    commits = _commits(nombre)
    estados = _archivos(commits)
    tocados = sorted(estados)
    tests = {"A": [], "M": [], "D": []}
    for ruta in tocados:
        if c.es_test(ruta, modulos):
            tests[estados[ruta]].append(ruta)

    lineas = [f"Generado por finish-feature.py el {c.ahora().strftime('%Y-%m-%d %H:%M')}.", ""]
    if commits:
        lineas.append(f"- Commits ({len(commits)}):")
        for _, corto, fecha, asunto in commits:
            lineas.append(f"    - {corto} · {fecha} · {asunto}")
    else:
        lineas.append("- Commits: ninguno encontrado con la línea `Spec: " + nombre + "` ni sobre el archivo de la spec.")
    lineas.append(f"- Archivos tocados ({len(tocados)}): " + (_lista_corta(tocados) if tocados else "ninguno"))
    for clave, texto in (("A", "Tests añadidos"), ("M", "Tests modificados"), ("D", "Tests borrados")):
        if tests[clave]:
            lineas.append(f"- {texto} ({len(tests[clave])}): {_lista_corta(tests[clave])}")
    lineas.append("- Verificación final: verify.py en verde.")
    return "\n".join(lineas), len(commits)


def _problemas(texto: str) -> list:
    problemas = []
    lista = c.tareas(texto)
    if not lista:
        problemas.append("la spec no tiene tareas en '## Tareas'.")
    pendientes = [t for t in lista if t["estado"] != "x"]
    if pendientes:
        detalle = "\n".join(f"        [{t['estado']}] {t['texto']}" for t in pendientes)
        problemas.append(f"hay {len(pendientes)} tareas sin completar:\n{detalle}")
    if lista and not c.fecha_tareas_aprobadas(texto):
        problemas.append("las tareas no tienen 'Tareas aprobadas: <fecha>': la spec no se activó con activate-spec.py.")
    if not c.criterios(texto):
        problemas.append("la spec no tiene criterios de aceptación (CA-1, CA-2...).")
    faltan = c.criterios_sin_verificar(texto)
    if faltan:
        problemas.append("criterios sin su línea en '### Verificación de criterios': " + ", ".join(faltan) + ".")
    sucios = [r for r in c.archivos_cambiados() if not r.startswith("harness/specs/")]
    if sucios:
        problemas.append(
            "hay cambios sin commitear fuera de las specs: " + _lista_corta(sucios)
            + ". Commitéalos o descártalos antes de cerrar."
        )
    return problemas


def main(argv=None) -> int:
    c.configurar_consola()
    try:
        activa = c.spec_activa()
    except c.ErrorIntegridad as e:
        c.fallar(ETIQUETA, str(e))
    if activa is None:
        print(f"ℹ️ [{ETIQUETA}] No hay ninguna spec activa. Nada que cerrar.")
        return 0

    nombre = activa.stem
    destino = c.DONE_DIR / activa.name
    if destino.exists():
        c.fallar(ETIQUETA, f"ya existe {c.rel(destino)}; una spec cerrada no se sobrescribe.")
    texto, salto = c.leer_texto(activa)
    problemas = _problemas(texto)
    if problemas:
        print(f"❌ [{ETIQUETA}] Todavía no se puede cerrar {nombre}:")
        for problema in problemas:
            print(f"   - {problema}")
        return 1

    c.exigir_terminal(ETIQUETA, "python harness/scripts/finish-feature.py")

    print("🧪 Verificación final:")
    verificacion = subprocess.run([sys.executable, str(c.SCRIPTS_DIR / "verify.py")], cwd=str(c.ROOT_DIR))
    if verificacion.returncode != 0:
        print(f"❌ [{ETIQUETA}] La verificación falló. Corrígela y vuelve a intentarlo.")
        return 1

    try:
        modulos = c.modulos(c.cargar_config())
    except c.ErrorConfig:
        modulos = []
    registro, cantidad = construir_registro(nombre, modulos)
    lista = c.tareas(texto)
    print(f"📦 Spec: {c.titulo_spec(texto) or nombre} ({nombre})")
    print(f"   Tareas {len(lista)}/{len(lista)} · criterios verificados: {len(c.criterios(texto))} · commits: {cantidad}")
    if not c.confirmar("¿Cerrar la spec y archivarla en done/?"):
        print(f"Cancelado: la spec sigue en {c.rel(activa)}.")
        return 1

    c.escribir_texto(activa, c.reemplazar_subseccion(texto, "Cierre", "Registro git", registro), salto)
    c.DONE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.move(str(activa), str(destino))
    print(f"✅ [{ETIQUETA}] Spec cerrada y archivada: {c.rel(destino)}")
    print("   Haz tú el commit del cierre para que quede en el historial.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
