#!/usr/bin/env python3
"""
Lógica de los hooks de git del arnés. No se ejecuta a mano: lo llaman los hooks.

pre-commit:
  1. Exige una persona en la terminal y rechaza los commits que lanza un agente de IA
     (lo detecta por sus variables de entorno y por sus procesos padre), aunque tenga terminal.
  2. Rechaza modificar, borrar o renombrar specs cerradas (done/ es inmutable).
  3. Rechaza cerrar más de una tarea de la spec en un mismo commit.
  4. Busca secretos (secret-scan.py) y verifica los módulos tocados (verify.py --staged).
  5. Si cambian tests existentes o se agregan marcas para omitir tests, pide aprobación aparte.
  6. Muestra un resumen y pide confirmación: s (sí), n (cancelar) o m (cambio menor, sin spec).
  7. Deja una marca de confirmación ligada al contenido exacto del commit.

prepare-commit-msg:
  - Merge, rebase y cherry-pick pasan: reaplican commits que ya se confirmaron.
  - Rechaza los commits que lanza un agente aunque haya una marca: la marca es un archivo
    en .git/ y un agente podría escribirla y usar --no-verify.
  - Con una marca válida, agrega los trailers (Spec:, Cambio-Menor:, Tests-modificados:).
  - Sin marca (por ejemplo git revert o --no-verify) pregunta en la terminal; sin terminal, cancela.

Uso (desde los hooks):
    python harness/scripts/commit-guard.py pre-commit
    python harness/scripts/commit-guard.py prepare-commit-msg <archivo-del-mensaje> [origen] [sha]
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "COMMIT"
MARCA = "confirmacion.json"
VIGENCIA = 1800  # segundos que vale una confirmación
MAX_VISIBLES = 5
MAX_LINEAS_TEST = 8
_RUTA_SPEC = re.compile(r"^harness/specs/(?:backlog|active|done)/([^/]+)\.md$")
_OMITIR_TESTS = re.compile(
    r"\b(?:it|test|describe|context)\.(?:skip|only|todo)\s*\("
    r"|(?<![\w.])[xf](?:it|describe|test)\s*\("
    r"|@pytest\.mark\.(?:skip|skipif|xfail)\b"
    r"|@unittest\.skip"
    r"|\bself\.skipTest\s*\("
    r"|\bt\.Skip(?:Now|f)?\s*\("
    r"|@Disabled\b|@Ignore\b|\[Ignore\]"
    r"|\bSkip\s*=\s*\""
)


# ---------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------

def _git_dir():
    resultado = c.git("rev-parse", "--absolute-git-dir")
    ruta = resultado.stdout.strip()
    return Path(ruta) if resultado.returncode == 0 and ruta else None


def _en_curso(*nombres: str) -> bool:
    carpeta = _git_dir()
    return bool(carpeta) and any((carpeta / n).exists() for n in nombres)


def _arbol() -> str:
    """Árbol del índice que se va a commitear (respeta GIT_INDEX_FILE de git commit -a)."""
    return c.git("write-tree").stdout.strip()


def cambios_staging() -> list:
    """[(estado, ruta)] del staging, sin detección de renombres (un renombre es D + A)."""
    partes = c.git("diff", "--cached", "--name-status", "--no-renames", "-z").stdout.split("\0")
    cambios = []
    for i in range(0, len(partes) - 1, 2):
        if partes[i]:
            cambios.append((partes[i][:1], partes[i + 1]))
    return cambios


def _contenido(referencia: str):
    resultado = c.git("show", referencia)
    return resultado.stdout if resultado.returncode == 0 else None


# ---------------------------------------------------------------------------
# Reglas
# ---------------------------------------------------------------------------

def spec_del_commit(cambios: list):
    """La spec cuyo archivo está en el commit; si no hay una sola, la spec activa."""
    nombres = set()
    for _, ruta in cambios:
        coincidencia = _RUTA_SPEC.match(ruta)
        if coincidencia and not coincidencia.group(1).startswith(("_", ".")):
            nombres.add(coincidencia.group(1))
    if len(nombres) == 1:
        return nombres.pop()
    activa = c.spec_activa()
    return activa.stem if activa else None


def tareas_cerradas(nombre: str) -> list:
    """Tareas que pasan a [x] en este commit (comparando el staging con HEAD)."""
    actual = None
    for carpeta in ("active", "done", "backlog"):
        actual = _contenido(f":harness/specs/{carpeta}/{nombre}.md")
        if actual is not None:
            break
    if actual is None:
        return []
    previo = None
    if c.tiene_head():
        for carpeta in ("active", "backlog", "done"):
            previo = _contenido(f"HEAD:harness/specs/{carpeta}/{nombre}.md")
            if previo is not None:
                break
    antes = {t["texto"]: t["estado"] for t in c.tareas(previo or "")}
    return [t["texto"] for t in c.tareas(actual) if t["estado"] == "x" and antes.get(t["texto"]) != "x"]


def violaciones_done(cambios: list) -> list:
    return [ruta for estado, ruta in cambios if ruta.startswith("harness/specs/done/") and estado != "A"]


def revision_de_tests(cambios: list, modulos: list) -> list:
    """Líneas para mostrar: tests existentes cambiados o borrados y marcas que omiten tests.

    Agregar tests nuevos, aunque sea en un archivo existente, no pide aprobación: es el ciclo normal.
    Lo que sí la pide es cambiar o quitar líneas que ya existían, o borrar un archivo de tests.
    """
    lineas = []
    for estado, ruta in cambios:
        if not c.es_test(ruta, modulos):
            continue
        diff = []
        if estado in ("A", "M"):
            diff = c.git("diff", "--cached", "-U0", "--no-color", "--", ruta).stdout.splitlines()
        cambiadas = [l for l in diff if l[:1] in "+-" and not l.startswith(("+++", "---"))]
        quitadas = [l for l in cambiadas if l.startswith("-") and l[1:].strip()]
        if estado == "D" or (estado == "M" and quitadas):
            lineas.append(f"   {'modificado' if estado == 'M' else 'borrado'}: {ruta}")
            for linea in cambiadas[:MAX_LINEAS_TEST]:
                lineas.append(f"      {linea}")
            if len(cambiadas) > MAX_LINEAS_TEST:
                lineas.append(f"      … y {len(cambiadas) - MAX_LINEAS_TEST} líneas más")
        for linea in diff:
            if linea.startswith("+") and not linea.startswith("+++") and _OMITIR_TESTS.search(linea):
                lineas.append(f"   omite tests en {ruta}: {linea[1:].strip()[:100]}")
    return lineas


def _modulos_configurados() -> list:
    try:
        config = c.cargar_config()
        return c.modulos(config) if c.esta_configurado(config) else []
    except c.ErrorConfig:
        return []


def _guardar_marca(trailers: list) -> None:
    c.guardar_estado(MARCA, {"arbol": _arbol(), "fecha": time.time(), "trailers": trailers})


def _borrar_marca() -> None:
    carpeta = c.estado_dir()
    if carpeta is not None:
        try:
            (carpeta / MARCA).unlink()
        except OSError:
            pass


def _cancelar(motivo: str = "") -> int:
    print(f"🚫 [{ETIQUETA}] Commit cancelado{': ' + motivo if motivo else '.'}")
    return 1


def _rechazar_sin_persona(motivo: str) -> int:
    print(f"❌ [{ETIQUETA}] Los commits los confirma el usuario en su terminal ({motivo}).")
    print("   Si eres un agente: no hagas commits. Muestra el resumen de la tarea y pídele al usuario que lo haga.")
    if c.agente_detectado():
        print(f"   {c.CONSEJO_PERSONA}")
    return 1


# ---------------------------------------------------------------------------
# Hooks
# ---------------------------------------------------------------------------

def pre_commit() -> int:
    motivo = c.persona_ausente()
    if motivo:
        return _rechazar_sin_persona(motivo)

    if _en_curso("MERGE_HEAD"):
        print("🔀 Commit que cierra un merge.")
        if not c.confirmar("¿Confirmas el commit del merge?"):
            return _cancelar()
        _guardar_marca([])
        return 0

    cambios = cambios_staging()
    errores = []
    cerradas_done = violaciones_done(cambios)
    if cerradas_done:
        errores.append(
            "done/ es inmutable: no se modifican, borran ni renombran specs cerradas ("
            + ", ".join(cerradas_done) + "). Lo que falte va en una spec nueva con 'Relacionada:'."
        )
    nombre, cerradas = None, []
    try:
        nombre = spec_del_commit(cambios)
    except c.ErrorIntegridad as e:
        errores.append(str(e))
    if nombre:
        cerradas = tareas_cerradas(nombre)
        if len(cerradas) > 1:
            errores.append(
                f"un commit cierra una sola tarea y este cierra {len(cerradas)} ("
                + "; ".join(cerradas) + "). Haz un commit por tarea."
            )
    if errores:
        print(f"❌ [{ETIQUETA}] No se puede hacer este commit:")
        for error in errores:
            print(f"   - {error}")
        return 1

    for script, *opciones in (("secret-scan.py",), ("verify.py", "--staged")):
        resultado = subprocess.run([sys.executable, str(c.SCRIPTS_DIR / script), *opciones], cwd=str(c.ROOT_DIR))
        if resultado.returncode != 0:
            return _cancelar("corrige lo anterior y vuelve a intentarlo")

    trailers = []
    revision = revision_de_tests(cambios, _modulos_configurados())
    if revision:
        print("⚠️ Cambios en tests existentes o marcas que omiten tests:")
        for linea in revision:
            print(linea)
        if not c.confirmar("¿Apruebas estos cambios en los tests?"):
            return _cancelar()
        trailers.append("Tests-modificados: aprobado")

    rutas = [ruta for _, ruta in cambios]
    resto = len(rutas) - MAX_VISIBLES
    print("── Confirmación del commit ──")
    if nombre:
        print(f"Spec: {nombre}" + (f" · cierra: {cerradas[0]}" if cerradas else ""))
        pregunta = "¿Confirmas el commit? (s = sí / n = cancelar / m = cambio menor, sin spec) "
    else:
        print("Sin spec: el commit no pertenece a ninguna spec.")
        pregunta = "¿Lo confirmas como cambio menor? (s/n) "
    print(f"Archivos ({len(rutas)}): " + ", ".join(rutas[:MAX_VISIBLES]) + (f" (+{resto} más)" if resto > 0 else ""))
    try:
        respuesta = c.normalizar(c.preguntar_en_terminal(pregunta))
    except c.SinTerminal:
        respuesta = ""
    if nombre and respuesta in c.RESPUESTAS_SI:
        trailers.insert(0, f"Spec: {nombre}")
    elif respuesta == "m" or (not nombre and respuesta in c.RESPUESTAS_SI):
        trailers.insert(0, "Cambio-Menor: sí")
    else:
        return _cancelar()
    _guardar_marca(trailers)
    return 0


def prepare_commit_msg(argumentos: list) -> int:
    if not argumentos:
        return 0
    archivo = Path(argumentos[0]).resolve()
    origen = argumentos[1] if len(argumentos) > 1 else ""
    marca = c.leer_estado(MARCA)
    _borrar_marca()

    if origen == "merge" or _en_curso("rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD"):
        return 0

    agente = c.agente_detectado()
    if agente:
        return _rechazar_sin_persona(f"lo lanzó un agente de IA: {agente}")

    trailers = None
    if marca and marca.get("arbol") == _arbol() and time.time() - float(marca.get("fecha", 0)) <= VIGENCIA:
        trailers = list(marca.get("trailers", []))
    if trailers is None:
        motivo = c.persona_ausente()
        if motivo:
            print(f"❌ [{ETIQUETA}] Commit sin la confirmación del arnés (¿--no-verify o git revert?).")
            return _rechazar_sin_persona(motivo)
        print("⚠️ Este commit no pasó por la confirmación del arnés (por ejemplo, git revert o --no-verify).")
        if not c.confirmar("¿Lo confirmas igual, como cambio menor?"):
            return _cancelar()
        trailers = ["Cambio-Menor: sí"]

    for trailer in trailers:
        resultado = c.git("interpret-trailers", "--in-place", "--if-exists", "addIfDifferent", "--trailer", trailer, str(archivo))
        if resultado.returncode != 0:
            print(f"⚠️ No se pudo agregar '{trailer}' al mensaje: {resultado.stderr.strip()}")
    return 0


def main(argv=None) -> int:
    c.configurar_consola()
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv and argv[0] == "pre-commit":
            return pre_commit()
        if argv and argv[0] == "prepare-commit-msg":
            return prepare_commit_msg(argv[1:])
    except KeyboardInterrupt:
        return _cancelar()
    print("Uso: commit-guard.py pre-commit | prepare-commit-msg <archivo> [origen] [sha]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
