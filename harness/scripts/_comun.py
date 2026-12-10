#!/usr/bin/env python3
"""
Utilidades compartidas por los scripts del arnés (HarnessAI v2).

No es un script ejecutable: lo importan los demás scripts de esta carpeta.
Solo usa la biblioteca estándar de Python 3.8+.

Contiene:
- Rutas del arnés y del repositorio.
- Consola UTF-8 (Windows) y mensajes de error.
- Lectura y escritura de texto conservando los saltos de línea originales.
- Validación de harness/config.json.
- Lectura de specs: secciones, tareas, criterios y aprobación.
- Comandos de git y archivos cambiados.
- Detección de agentes de IA (variables de entorno y procesos padre).
- Preguntas en la terminal del usuario (aprobaciones que un agente no puede responder).
"""
from __future__ import annotations

import datetime as _dt
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# Rutas
# ---------------------------------------------------------------------------

HARNESS_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = HARNESS_DIR.parent
SCRIPTS_DIR = HARNESS_DIR / "scripts"
SPECS_DIR = HARNESS_DIR / "specs"
BACKLOG_DIR = SPECS_DIR / "backlog"
ACTIVE_DIR = SPECS_DIR / "active"
DONE_DIR = SPECS_DIR / "done"
PLANTILLA = SPECS_DIR / "_plantilla.md"
CONFIG_FILE = HARNESS_DIR / "config.json"
ADR_FILE = HARNESS_DIR / "adr.md"
HOOKS_PATH = "harness/.githooks"

# Archivos que se pueden commitear aunque el arnés no esté configurado
# (instalar o actualizar el propio arnés antes del setup).
PREFIJOS_ARNES = ("harness/", ".claude/", ".codex/", ".gemini/")
ARCHIVOS_ARNES = ("AGENTS.md", "README.md", ".gitignore", ".gitattributes", ".ignore", "opencode.json")


def configurar_consola() -> None:
    """Fuerza UTF-8 en la salida para que las consolas de Windows no fallen con tildes o símbolos."""
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            try:
                flujo.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def fallar(etiqueta: str, mensaje: str, codigo: int = 1) -> None:
    """Imprime un error con formato uniforme y termina el script."""
    print(f"❌ [{etiqueta}] {mensaje}")
    sys.exit(codigo)


def rel(ruta: Path) -> str:
    """Ruta relativa a la raíz del repositorio, con '/' en cualquier sistema."""
    try:
        return Path(ruta).resolve().relative_to(ROOT_DIR).as_posix()
    except ValueError:
        return Path(ruta).as_posix()


def hoy() -> str:
    return _dt.date.today().isoformat()


def ahora() -> _dt.datetime:
    return _dt.datetime.now().replace(microsecond=0)


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar títulos y respuestas."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).strip().lower()


# ---------------------------------------------------------------------------
# Texto conservando saltos de línea (CRLF en Windows)
# ---------------------------------------------------------------------------

def leer_texto(ruta: Path):
    """Devuelve (texto con '\\n', salto original). Tolera BOM."""
    crudo = Path(ruta).read_bytes().decode("utf-8-sig", errors="replace")
    salto = "\r\n" if "\r\n" in crudo else "\n"
    return crudo.replace("\r\n", "\n"), salto


def escribir_texto(ruta: Path, texto: str, salto: str = "\n") -> None:
    datos = texto.replace("\r\n", "\n")
    if salto != "\n":
        datos = datos.replace("\n", salto)
    Path(ruta).write_bytes(datos.encode("utf-8"))


# ---------------------------------------------------------------------------
# Configuración (harness/config.json)
# ---------------------------------------------------------------------------

ESTRATEGIAS = {
    "none": "none", "ninguna": "none", "omitida": "none",
    "dedicated": "dedicated", "dedicada": "dedicated",
    "co-located": "co-located", "colocated": "co-located", "colocalizada": "co-located",
}
CON_TESTS = ("dedicated", "co-located")


class ErrorConfig(Exception):
    """config.json no existe, no es válido o tiene un módulo mal declarado."""


def cargar_config() -> dict:
    if not CONFIG_FILE.exists():
        raise ErrorConfig("'harness/config.json' no existe.")
    try:
        datos = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as e:
        raise ErrorConfig(f"'harness/config.json' no está en UTF-8: {e}")
    except json.JSONDecodeError as e:
        raise ErrorConfig(f"'harness/config.json' no es JSON válido: {e}")
    if not isinstance(datos, dict):
        raise ErrorConfig("'harness/config.json' debe ser un objeto JSON.")
    return datos


def esta_configurado(config: dict) -> bool:
    return bool(config.get("configured", False))


def _estrategia(nombre: str, valor) -> str:
    if valor is None:
        raise ErrorConfig(f"el módulo '{nombre}' no declara 'test_strategy' (dedicated, co-located o none).")
    estrategia = ESTRATEGIAS.get(str(valor).strip().lower())
    if estrategia is None:
        raise ErrorConfig(
            f"estrategia de tests desconocida en '{nombre}': '{valor}'. "
            "Valores válidos: dedicated (dedicada), co-located (colocalizada) o none (ninguna)."
        )
    return estrategia


def _ruta_modulo(nombre: str, valor):
    texto = "." if valor is None or str(valor).strip() == "" else str(valor).strip()
    if Path(texto).is_absolute():
        raise ErrorConfig(f"el módulo '{nombre}' tiene una ruta absoluta ({texto}); debe ser relativa a la raíz.")
    raiz = ROOT_DIR.resolve()
    destino = (raiz / texto).resolve()
    if destino != raiz and raiz not in destino.parents:
        raise ErrorConfig(f"el módulo '{nombre}' apunta fuera del repositorio ({texto}).")
    if not destino.is_dir():
        raise ErrorConfig(f"la ruta del módulo '{nombre}' no existe: {texto}")
    relativa = "" if destino == raiz else destino.relative_to(raiz).as_posix()
    return destino, relativa


def _comandos(nombre: str, valor, estrategia: str) -> dict:
    if valor is None:
        valor = {}
    if not isinstance(valor, dict):
        raise ErrorConfig(f"'commands' del módulo '{nombre}' debe ser un objeto.")
    comandos = {}
    for clave in ("lint", "build", "test", "test_file"):
        dato = valor.get(clave)
        if dato is not None and not isinstance(dato, str):
            raise ErrorConfig(f"'commands.{clave}' del módulo '{nombre}' debe ser texto o null.")
        comandos[clave] = dato.strip() if isinstance(dato, str) and dato.strip() else None
    if estrategia in CON_TESTS and not comandos["test"]:
        raise ErrorConfig(
            f"el módulo '{nombre}' declara tests ({estrategia}) pero 'commands.test' está vacío. "
            "Registra el comando real o cambia la estrategia a 'none'."
        )
    if comandos["test_file"] and "{file}" not in comandos["test_file"]:
        raise ErrorConfig(f"'commands.test_file' del módulo '{nombre}' debe incluir {{file}}.")
    return comandos


def _patrones(nombre: str, valor, estrategia: str) -> list:
    if estrategia not in CON_TESTS:
        return []
    if not isinstance(valor, list) or not valor or not all(isinstance(p, str) and p.strip() for p in valor):
        raise ErrorConfig(
            f"el módulo '{nombre}' declara tests ({estrategia}) pero no tiene 'test_patterns' "
            "(por ejemplo [\"tests/**/test_*.py\"] o [\"*.spec.ts\"])."
        )
    return [p.strip() for p in valor]


def modulos(config: dict) -> list:
    """Valida y normaliza los módulos. Cada módulo: name, path (relativa, '' = raíz), dir, strategy, commands, test_patterns."""
    crudos = config.get("modules", [])
    if not isinstance(crudos, list):
        raise ErrorConfig("'modules' debe ser una lista.")
    vistos = set()
    resultado = []
    for i, crudo in enumerate(crudos, start=1):
        if not isinstance(crudo, dict):
            raise ErrorConfig(f"el módulo #{i} no es un objeto.")
        nombre = crudo.get("name")
        if not isinstance(nombre, str) or not nombre.strip():
            raise ErrorConfig(f"el módulo #{i} no tiene 'name'.")
        nombre = nombre.strip()
        if nombre.lower() in vistos:
            raise ErrorConfig(f"el módulo '{nombre}' está repetido.")
        vistos.add(nombre.lower())
        estrategia = _estrategia(nombre, crudo.get("test_strategy"))
        directorio, relativa = _ruta_modulo(nombre, crudo.get("path"))
        resultado.append({
            "name": nombre,
            "path": relativa,
            "dir": directorio,
            "strategy": estrategia,
            "commands": _comandos(nombre, crudo.get("commands"), estrategia),
            "test_patterns": _patrones(nombre, crudo.get("test_patterns"), estrategia),
        })
    return resultado


def modulo_de(ruta: str, lista: list):
    """Módulo al que pertenece una ruta relativa a la raíz (el de ruta más larga que la contenga)."""
    mejor, largo = None, -1
    for modulo in lista:
        base = modulo["path"]
        if base == "" or ruta == base or ruta.startswith(base + "/"):
            if len(base) > largo:
                mejor, largo = modulo, len(base)
    return mejor


def _glob_a_regex(patron: str):
    """Glob con soporte de '**'. Un patrón sin '/' coincide con el nombre en cualquier carpeta."""
    if "/" not in patron:
        patron = "**/" + patron
    partes, i = [], 0
    while i < len(patron):
        c = patron[i]
        if patron.startswith("**/", i):
            partes.append("(?:.*/)?")
            i += 3
            continue
        if patron.startswith("**", i):
            partes.append(".*")
            i += 2
            continue
        if c == "*":
            partes.append("[^/]*")
        elif c == "?":
            partes.append("[^/]")
        elif c == "[":
            fin = patron.find("]", i + 1)
            if fin == -1:
                partes.append(re.escape(c))
            else:
                clase = patron[i + 1:fin]
                if clase.startswith("!"):
                    clase = "^" + clase[1:]
                partes.append("[" + clase.replace("\\", "\\\\") + "]")
                i = fin
        else:
            partes.append(re.escape(c))
        i += 1
    return re.compile("^" + "".join(partes) + "$")


def es_test(ruta: str, lista: list) -> bool:
    """True si la ruta coincide con los test_patterns de su módulo (rutas relativas al módulo)."""
    modulo = modulo_de(ruta, lista)
    if modulo is None or not modulo["test_patterns"]:
        return False
    interna = ruta[len(modulo["path"]) + 1:] if modulo["path"] else ruta
    return any(_glob_a_regex(p).match(interna) for p in modulo["test_patterns"])


# ---------------------------------------------------------------------------
# Specs
# ---------------------------------------------------------------------------

NOMBRE_SPEC = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
_CASILLA = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+\[([ xX-])\]\s*(.*?)\s*$")
_APROBADAS = re.compile(r"^\s*Tareas aprobadas:\s*(\d{4}-\d{2}-\d{2})\b")
_PLACEHOLDER = re.compile(r"<[^<>]+>")


class ErrorIntegridad(Exception):
    """El estado de las carpetas de specs no es válido (por ejemplo, dos specs activas)."""


def specs_en(carpeta: Path) -> list:
    if not carpeta.is_dir():
        return []
    return sorted(p for p in carpeta.glob("*.md") if not p.name.startswith(("_", ".")))


def spec_activa():
    activas = specs_en(ACTIVE_DIR)
    if len(activas) > 1:
        nombres = ", ".join(p.stem for p in activas)
        raise ErrorIntegridad(f"hay {len(activas)} specs en active/ ({nombres}); debe haber una sola.")
    return activas[0] if activas else None


def nombre_limpio(valor: str) -> str:
    """Acepta '2026-10-23-login', '2026-10-23-login.md' o una ruta, y devuelve el nombre sin extensión."""
    nombre = Path(valor.strip()).name
    return nombre[:-3] if nombre.endswith(".md") else nombre


def _es_titulo(linea: str, nivel: int):
    marca = "#" * nivel + " "
    if linea.startswith(marca) and not linea.startswith("#" * (nivel + 1)):
        return linea[len(marca):].strip()
    return None


def seccion(texto: str, nombre: str):
    """Contenido de '## nombre' hasta el siguiente '## ' (None si no existe)."""
    lineas = texto.split("\n")
    buscado = normalizar(nombre)
    for i, linea in enumerate(lineas):
        titulo = _es_titulo(linea, 2)
        if titulo is not None and normalizar(titulo) == buscado:
            fin = len(lineas)
            for j in range(i + 1, len(lineas)):
                if _es_titulo(lineas[j], 2) is not None or _es_titulo(lineas[j], 1) is not None:
                    fin = j
                    break
            return "\n".join(lineas[i + 1:fin])
    return None


def subseccion(texto: str, nombre_seccion: str, nombre_sub: str):
    """Contenido de '### nombre_sub' dentro de '## nombre_seccion'."""
    contenido = seccion(texto, nombre_seccion)
    if contenido is None:
        return None
    lineas = contenido.split("\n")
    buscado = normalizar(nombre_sub)
    for i, linea in enumerate(lineas):
        titulo = _es_titulo(linea, 3)
        if titulo is not None and normalizar(titulo) == buscado:
            fin = len(lineas)
            for j in range(i + 1, len(lineas)):
                if _es_titulo(lineas[j], 3) is not None:
                    fin = j
                    break
            return "\n".join(lineas[i + 1:fin])
    return None


def titulo_spec(texto: str) -> str:
    for linea in texto.split("\n"):
        titulo = _es_titulo(linea, 1)
        if titulo is not None:
            return titulo
    return ""


def modulos_spec(texto: str) -> list:
    """Nombres de la línea 'Módulos:' de la cabecera."""
    for linea in texto.split("\n"):
        if _es_titulo(linea, 2) is not None:
            break
        if normalizar(linea).startswith("modulos:"):
            valor = linea.split(":", 1)[1]
            return [m.strip() for m in valor.split(",") if m.strip() and not _PLACEHOLDER.fullmatch(m.strip())]
    return []


def tareas(texto: str) -> list:
    """Casillas de la sección '## Tareas': lista de dicts {estado: ' '|'-'|'x', texto}."""
    contenido = seccion(texto, "Tareas")
    if contenido is None:
        return []
    resultado = []
    for linea in contenido.split("\n"):
        m = _CASILLA.match(linea)
        if m:
            estado = "x" if m.group(1) in "xX" else m.group(1)
            resultado.append({"estado": estado, "texto": m.group(2)})
    return resultado


def es_tarea_ejemplo(texto_tarea: str) -> bool:
    """La tarea de ejemplo de la plantilla ('1. <tarea>') no cuenta como tarea real."""
    sin_numero = re.sub(r"^\d+[.)]\s*", "", texto_tarea).strip()
    return sin_numero == "" or bool(_PLACEHOLDER.fullmatch(sin_numero))


def fecha_tareas_aprobadas(texto: str):
    contenido = seccion(texto, "Tareas") or ""
    for linea in contenido.split("\n"):
        m = _APROBADAS.match(linea)
        if m:
            return m.group(1)
    return None


def marcar_tareas_aprobadas(texto: str, fecha: str) -> str:
    """Escribe 'Tareas aprobadas: <fecha>' en la sección Tareas (reemplaza la línea existente o la inserta)."""
    lineas = texto.split("\n")
    inicio = None
    for i, linea in enumerate(lineas):
        titulo = _es_titulo(linea, 2)
        if titulo is not None and normalizar(titulo) == "tareas":
            inicio = i
            break
    if inicio is None:
        raise ValueError("la spec no tiene sección '## Tareas'.")
    nueva = f"Tareas aprobadas: {fecha}"
    for j in range(inicio + 1, len(lineas)):
        if _es_titulo(lineas[j], 2) is not None:
            break
        if normalizar(lineas[j]).startswith("tareas aprobadas:"):
            lineas[j] = nueva
            return "\n".join(lineas)
    lineas.insert(inicio + 1, nueva)
    return "\n".join(lineas)


def criterios(texto: str) -> list:
    """IDs CA-n de la sección '## Criterios de aceptación', en orden y sin repetir."""
    contenido = seccion(texto, "Criterios de aceptación") or ""
    vistos = []
    for m in re.finditer(r"\bCA-(\d+)\b", contenido):
        ident = f"CA-{m.group(1)}"
        if ident not in vistos:
            vistos.append(ident)
    return vistos


def criterios_sin_verificar(texto: str) -> list:
    """CA-n sin una línea propia y completa en '### Verificación de criterios' de '## Cierre'."""
    verificacion = subseccion(texto, "Cierre", "Verificación de criterios") or ""
    faltan = []
    for ident in criterios(texto):
        lineas = [l for l in verificacion.split("\n") if re.search(rf"\b{re.escape(ident)}\b", l)]
        if not lineas or all(_PLACEHOLDER.search(l) for l in lineas):
            faltan.append(ident)
    return faltan


def reemplazar_subseccion(texto: str, nombre_seccion: str, nombre_sub: str, contenido: str) -> str:
    """Reemplaza el cuerpo de '### nombre_sub' dentro de '## nombre_seccion'.

    Si la subsección no existe, la agrega al final de la sección; si la sección
    tampoco existe, agrega ambas al final del texto.
    """
    lineas = texto.split("\n")
    cuerpo = contenido.strip("\n").split("\n")
    buscado_sec, buscado_sub = normalizar(nombre_seccion), normalizar(nombre_sub)

    sec_ini = None
    for i, linea in enumerate(lineas):
        titulo = _es_titulo(linea, 2)
        if titulo is not None and normalizar(titulo) == buscado_sec:
            sec_ini = i
            break
    if sec_ini is None:
        while lineas and lineas[-1].strip() == "":
            lineas.pop()
        return "\n".join(lineas + ["", f"## {nombre_seccion}", "", f"### {nombre_sub}"] + cuerpo) + "\n"

    sec_fin = len(lineas)
    for j in range(sec_ini + 1, len(lineas)):
        if _es_titulo(lineas[j], 2) is not None or _es_titulo(lineas[j], 1) is not None:
            sec_fin = j
            break

    sub_ini = None
    for i in range(sec_ini + 1, sec_fin):
        titulo = _es_titulo(lineas[i], 3)
        if titulo is not None and normalizar(titulo) == buscado_sub:
            sub_ini = i
            break
    if sub_ini is None:
        fin = sec_fin
        while fin > sec_ini + 1 and lineas[fin - 1].strip() == "":
            fin -= 1
        bloque = ["", f"### {nombre_sub}"] + cuerpo
        resto = lineas[fin:]
        if not resto or resto[0].strip() != "":
            bloque.append("")
        return "\n".join(lineas[:fin] + bloque + resto)

    sub_fin = sec_fin
    for j in range(sub_ini + 1, sec_fin):
        if _es_titulo(lineas[j], 3) is not None:
            sub_fin = j
            break
    return "\n".join(lineas[:sub_ini + 1] + cuerpo + [""] + lineas[sub_fin:])


# ---------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------

def git(*args: str) -> subprocess.CompletedProcess:
    """Ejecuta git en la raíz del repositorio y captura la salida (nunca lanza excepción)."""
    try:
        return subprocess.run(
            ["git", "-c", "core.quotepath=false", *args], cwd=str(ROOT_DIR), capture_output=True,
            text=True, encoding="utf-8", errors="replace",
        )
    except OSError as e:
        return subprocess.CompletedProcess(["git", *args], 127, "", str(e))


def es_repo_git() -> bool:
    return git("rev-parse", "--is-inside-work-tree").stdout.strip() == "true"


def tiene_head() -> bool:
    return git("rev-parse", "--verify", "-q", "HEAD").returncode == 0


def _rutas_z(resultado: subprocess.CompletedProcess) -> set:
    if resultado.returncode != 0:
        return set()
    return {r for r in resultado.stdout.split("\0") if r}


def archivos_cambiados() -> list:
    """Rutas con cambios respecto a HEAD: en staging, sin staging y nuevas sin seguimiento."""
    rutas = set()
    if tiene_head():
        rutas |= _rutas_z(git("diff", "--name-only", "--no-renames", "-z", "HEAD"))
    else:
        rutas |= _rutas_z(git("diff", "--name-only", "--no-renames", "-z", "--cached"))
        rutas |= _rutas_z(git("diff", "--name-only", "--no-renames", "-z"))
    rutas |= _rutas_z(git("ls-files", "--others", "--exclude-standard", "-z"))
    return sorted(rutas)


def archivos_en_staging() -> list:
    return sorted(_rutas_z(git("diff", "--cached", "--name-only", "--no-renames", "-z")))


def es_archivo_del_arnes(ruta: str) -> bool:
    return ruta.startswith(PREFIJOS_ARNES) or ruta in ARCHIVOS_ARNES


def estado_dir():
    """Carpeta .git/harness/ para estados que no se versionan (None fuera de un repo git)."""
    resultado = git("rev-parse", "--absolute-git-dir")
    ruta = resultado.stdout.strip()
    if resultado.returncode != 0 or not ruta:
        return None
    return Path(ruta) / "harness"


def guardar_estado(nombre: str, datos: dict) -> None:
    carpeta = estado_dir()
    if carpeta is None:
        return
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / nombre).write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def leer_estado(nombre: str):
    carpeta = estado_dir()
    if carpeta is None:
        return None
    try:
        return json.loads((carpeta / nombre).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Agentes de IA
# ---------------------------------------------------------------------------
# Tener una terminal no basta para saber que hay una persona: algunos agentes ejecutan
# los comandos en una terminal propia (PTY) y pueden responder las preguntas del arnés.
# Por eso se buscan dos señales independientes de que el proceso lo lanzó un agente.

# 1. Variables que los agentes ponen en el entorno de los comandos que ejecutan:
#    (variable, valor exigido o None si basta con que tenga valor, agente).
#    Solo señales inequívocas: se excluyen a propósito las que también existen en la
#    terminal de una persona, como TERM_PROGRAM o CURSOR_TRACE_ID.
VARIABLES_AGENTE = (
    ("CLAUDECODE", None, "Claude Code"),
    ("CLAUDE_CODE_ENTRYPOINT", None, "Claude Code"),
    ("CODEX_THREAD_ID", None, "Codex"),
    ("CODEX_CI", None, "Codex"),
    ("CODEX_SANDBOX", None, "Codex"),
    ("GEMINI_CLI", None, "Gemini CLI"),
    ("QWEN_CODE", None, "Qwen Code"),
    ("OPENCODE", None, "OpenCode"),
    ("OPENCODE_CLIENT", None, "OpenCode"),
    ("CURSOR_AGENT", None, "Cursor"),
    ("CURSOR_EXTENSION_HOST_ROLE", "agent-exec", "Cursor"),
    ("ANTIGRAVITY_AGENT", None, "Antigravity"),
    ("AUGMENT_AGENT", None, "Augment"),
    ("AMP_CURRENT_THREAD_ID", None, "Amp"),
    ("CRUSH", "1", "Crush"),
    ("AI_AGENT", None, None),  # convención genérica, al final: el valor es el nombre del agente
)
_VALORES_FALSOS = ("", "0", "false", "no")

# 2. Ejecutables de agentes entre los procesos padre. Cubre a los agentes que no ponen
#    variables y las terminales integradas de sus apps, donde el agente también puede
#    escribir. No incluye IDEs (Code, Cursor, Antigravity): sus terminales son de la persona.
EJECUTABLES_AGENTE = {
    "claude": "Claude",
    "codex": "Codex",
    "gemini": "Gemini CLI",
    "qwen": "Qwen Code",
    "opencode": "OpenCode",
    "cursor-agent": "Cursor Agent",
    "crush": "Crush",
    "amp": "Amp",
    "auggie": "Augment",
    "goose": "Goose",
    "copilot": "GitHub Copilot CLI",
}
MAX_ANCESTROS = 40
_INTERPRETES = re.compile(r"^(?:node|nodejs|bun|deno|pythonw?[\d.]*)$")
_EXTENSIONES = (".exe", ".cmd", ".bat", ".ps1", ".js", ".mjs", ".cjs")

CONSEJO_PERSONA = (
    "Si eres tú y no un agente: hazlo desde una terminal que abras tú (PowerShell, CMD, "
    "Windows Terminal, Terminal…), no desde la terminal integrada de la app de un agente."
)


def _agente_por_entorno(entorno) -> str | None:
    for variable, exigido, agente in VARIABLES_AGENTE:
        valor = str(entorno.get(variable) or "").strip()
        if valor.lower() in _VALORES_FALSOS or (exigido is not None and valor != exigido):
            continue
        return f"{agente or valor[:40]} (variable {variable})"
    return None


def _nombre_ejecutable(ruta: str) -> str:
    """'C:\\...\\Claude.exe' → 'claude'; '/usr/bin/gemini.js' → 'gemini'."""
    nombre = re.split(r"[\\/]", ruta.strip().strip('"'))[-1].lower()
    for extension in _EXTENSIONES:
        if nombre.endswith(extension):
            return nombre[:-len(extension)]
    return nombre


def _candidatos(ejecutable: str, args: list) -> list:
    """Nombres con los que se puede reconocer un proceso: ejecutable, argv[0] y el script si es un intérprete."""
    nombres = [n for n in (ejecutable, args[0] if args else "") if n]
    if len(args) > 1 and _INTERPRETES.match(_nombre_ejecutable(args[0])):
        script = next((a for a in args[1:] if a and not a.startswith("-")), "")
        if script:
            nombres.append(script)  # node /ruta/bin/gemini: el agente es el script, no node
    return nombres


def _agente_en_cadena(pid: int, procesos: dict, inicio=None, padre_alterno=None) -> str | None:
    """Busca un agente entre los padres de 'pid'. procesos: pid → (pid del padre, [nombres]).

    'inicio(pid)' da el momento de creación de un proceso (o None). En Windows hace falta:
    el pid de un padre que ya terminó se reutiliza, y un padre creado después que su hijo
    no es su padre real. En POSIX los huérfanos pasan a init, así que no se usa.
    'padre_alterno(pid)' da el padre según una fuente más fiable (MSYS, ver _padres_msys):
    se prefiere si es válido, y si no, se usa el padre que da el sistema.
    """
    def valido(hijo, padre) -> bool:
        if not padre or padre in vistos or padre not in procesos:
            return False
        if inicio is None:
            return True
        creado_hijo, creado_padre = inicio(hijo), inicio(padre)
        return creado_hijo is not None and creado_padre is not None and creado_padre <= creado_hijo

    vistos, actual = {pid}, pid
    for _ in range(MAX_ANCESTROS):
        candidatos = (padre_alterno(actual) if padre_alterno else None, procesos.get(actual, (None, []))[0])
        padre = next((p for p in candidatos if valido(actual, p)), None)
        if padre is None:
            return None
        for nombre in procesos[padre][1]:
            agente = EJECUTABLES_AGENTE.get(_nombre_ejecutable(nombre))
            if agente:
                return f"{agente} (proceso padre {_nombre_ejecutable(nombre)})"
        vistos.add(padre)
        actual = padre
    return None


def _procesos_windows() -> dict:
    """pid → (pid del padre, [ejecutable]) de todos los procesos, con Toolhelp32."""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
    kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    captura = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not captura or captura == wintypes.HANDLE(-1).value:
        return {}
    procesos = {}
    try:
        entrada = PROCESSENTRY32W()
        entrada.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        hay = kernel32.Process32FirstW(captura, ctypes.byref(entrada))
        while hay:
            procesos[entrada.th32ProcessID] = (entrada.th32ParentProcessID, [entrada.szExeFile])
            hay = kernel32.Process32NextW(captura, ctypes.byref(entrada))
    finally:
        kernel32.CloseHandle(captura)
    return procesos


def _inicio_windows(pid: int):
    """Momento de creación del proceso (FILETIME como entero), o None si no se puede leer."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    manejador = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not manejador:
        return None
    try:
        tiempos = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(manejador, *(ctypes.byref(t) for t in tiempos)):
            return None
        return (tiempos[0].dwHighDateTime << 32) | tiempos[0].dwLowDateTime
    finally:
        kernel32.CloseHandle(manejador)


def _ps_de_git():
    """Ruta del ps de MSYS que trae Git for Windows (None si no se encuentra)."""
    candidatos = [shutil.which("ps")]
    ruta_git = git("--exec-path").stdout.strip()  # …/Git/mingw64/libexec/git-core
    if ruta_git:
        candidatos += [str(p / "usr" / "bin" / "ps.exe") for p in Path(ruta_git).parents]
    return next((p for p in candidatos if p and Path(p).is_file()), None)


@functools.lru_cache(maxsize=None)
def _padres_msys() -> dict:
    """pid de Windows → pid de Windows del padre real, según la tabla de procesos de MSYS.

    En Git Bash, cuando un programa de MSYS reemplaza a otro (env, timeout, exec…), Windows
    pierde el vínculo con el padre; MSYS lo conserva y su ps muestra el pid de Windows (WINPID).
    """
    ps = _ps_de_git()
    if not ps:
        return {}
    salida = subprocess.run(
        [ps, "-a"], capture_output=True, text=True, errors="replace", timeout=5,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout.splitlines()
    if not salida or "WINPID" not in salida[0]:
        return {}
    filas = {}
    for linea in salida[1:]:
        campos = linea.split()
        if campos and not campos[0].isdigit():
            campos = campos[1:]  # letra de estado (I, S, O) delante del PID
        if len(campos) >= 4 and all(x.isdigit() for x in campos[:4]):
            filas[int(campos[0])] = (int(campos[1]), int(campos[3]))  # pid → (ppid, winpid)
    return {winpid: filas[ppid][1] for ppid, winpid in filas.values() if ppid in filas}


def _procesos_linux() -> dict:
    """pid → (pid del padre, [nombres]) de este proceso y sus padres, leyendo /proc."""
    procesos, actual = {}, os.getpid()
    for _ in range(MAX_ANCESTROS + 1):
        try:
            stat = Path(f"/proc/{actual}/stat").read_text()
            comm = Path(f"/proc/{actual}/comm").read_text().strip()
            args = Path(f"/proc/{actual}/cmdline").read_bytes().decode("utf-8", "replace").split("\0")
        except OSError:
            break
        padre = int(stat.rsplit(")", 1)[1].split()[1])
        procesos[actual] = (padre, _candidatos(comm, [a for a in args if a]))
        if padre <= 0:
            break
        actual = padre
    return procesos


def _procesos_ps() -> dict:
    """pid → (pid del padre, [nombres]) de todos los procesos, con ps (macOS y otros Unix)."""
    salida = subprocess.run(
        ["ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "args="],
        capture_output=True, text=True, errors="replace", timeout=5,
    ).stdout
    procesos = {}
    for linea in salida.splitlines():
        partes = linea.split(None, 2)
        if len(partes) == 3 and partes[0].isdigit() and partes[1].isdigit():
            procesos[int(partes[0])] = (int(partes[1]), _candidatos("", partes[2].split()))
    return procesos


def _agente_por_procesos() -> str | None:
    try:
        if os.name == "nt":
            return _agente_en_cadena(
                os.getpid(), _procesos_windows(), _inicio_windows, lambda pid: _padres_msys().get(pid),
            )
        if Path("/proc/self/stat").exists():
            return _agente_en_cadena(os.getpid(), _procesos_linux())
        return _agente_en_cadena(os.getpid(), _procesos_ps())
    except Exception:
        return None  # señal secundaria: si no se pueden revisar los procesos, quedan las variables


@functools.lru_cache(maxsize=None)
def agente_detectado() -> str | None:
    """Qué agente de IA lanzó este proceso ('Claude Code (variable CLAUDECODE)'), o None.

    Un agente decidido puede borrar sus variables y desligarse de sus procesos: esto frena
    el caso habitual, el agente que responde a una pregunta como a cualquier otro prompt.
    """
    return _agente_por_entorno(os.environ) or _agente_por_procesos()


# ---------------------------------------------------------------------------
# Preguntas en la terminal del usuario
# ---------------------------------------------------------------------------

class SinTerminal(Exception):
    """No hay una persona que pueda responder: no hay terminal interactiva o la controla un agente."""


LIMITE_RESPUESTA = 180  # segundos; evita que un proceso sin persona delante quede esperando para siempre


def _consola_windows() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except Exception:
        return False


def _terminal_interactiva() -> bool:
    if os.name == "nt":
        return _consola_windows()
    try:
        with open("/dev/tty", "r"):
            return True
    except OSError:
        return False


def persona_ausente() -> str | None:
    """Por qué no se puede pedir la aprobación de una persona, o None si se puede.

    Hacen falta dos cosas: una terminal interactiva y que no la controle un agente de IA.
    """
    agente = agente_detectado()
    if agente:
        return f"lo lanzó un agente de IA: {agente}"
    if not _terminal_interactiva():
        return "no hay una terminal interactiva"
    return None


def _preguntar_posix(pregunta: str, limite: int) -> str:
    import select
    try:
        entrada = open("/dev/tty", "r", encoding="utf-8", errors="replace")
        salida = open("/dev/tty", "w", encoding="utf-8", errors="replace")
    except OSError as e:
        raise SinTerminal(str(e))
    with entrada, salida:
        salida.write(pregunta)
        salida.flush()
        listos, _, _ = select.select([entrada], [], [], limite)
        if not listos:
            salida.write("\n")
            raise SinTerminal(f"sin respuesta en {limite} s")
        return entrada.readline().strip()


def _preguntar_windows(pregunta: str, limite: int) -> str:
    """Lee el teclado de la consola con msvcrt (no depende de stdin, que los hooks no reciben)."""
    import msvcrt
    import time
    if not _consola_windows():
        raise SinTerminal("el proceso no tiene una consola")
    try:
        salida = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except OSError as e:
        raise SinTerminal(str(e))
    with salida:
        salida.write(pregunta)
        salida.flush()
        texto, fin = "", time.monotonic() + limite
        while time.monotonic() < fin:
            if not msvcrt.kbhit():
                time.sleep(0.05)
                continue
            tecla = msvcrt.getwch()
            if tecla in ("\r", "\n"):
                salida.write("\n")
                salida.flush()
                return texto.strip()
            if tecla == "\x03":
                raise KeyboardInterrupt
            if tecla == "\b":
                if texto:
                    texto = texto[:-1]
                    salida.write("\b \b")
            else:
                texto += tecla
                salida.write(tecla)
            salida.flush()
        salida.write("\n")
        raise SinTerminal(f"sin respuesta en {limite} s")


def preguntar_en_terminal(pregunta: str, limite: int = LIMITE_RESPUESTA) -> str:
    """Pregunta directamente en la terminal, no por stdin: un agente sin terminal no puede responder.

    Lanza SinTerminal si lo lanzó un agente, si no hay terminal o si nadie responde dentro del límite.
    """
    agente = agente_detectado()
    if agente:
        raise SinTerminal(f"lo lanzó un agente de IA: {agente}")
    if os.name == "nt":
        return _preguntar_windows(pregunta, limite)
    return _preguntar_posix(pregunta, limite)


RESPUESTAS_SI = ("s", "si", "y", "yes")


def confirmar(pregunta: str) -> bool:
    """True solo si una persona responde que sí; sin terminal o sin respuesta cuenta como no."""
    try:
        respuesta = preguntar_en_terminal(f"{pregunta} (s/n) ")
    except SinTerminal:
        return False
    return normalizar(respuesta) in RESPUESTAS_SI


def exigir_terminal(etiqueta: str, comando: str) -> None:
    """Corta el script si no hay una persona en la terminal para aprobar."""
    motivo = persona_ausente()
    if motivo:
        fallar(
            etiqueta,
            f"Este paso necesita la aprobación de una persona en la terminal ({motivo}).\n"
            f"   Pídele al usuario que ejecute en su terminal: {comando}"
            + (f"\n   {CONSEJO_PERSONA}" if agente_detectado() else ""),
        )
