"""Toolchain discovery: find the test, build, lint and type-check commands a repository actually has.

Reads files only; runs nothing. A command is reported only when something in the repository names it,
and every result says where it came from (`source`) and how sure we are (`confidence`):
  high   - a manifest declares it (package.json script, Makefile target, pytest/mypy/ruff config, go.mod, ...)
  medium - strongly implied (test files present but no runner config; a tool whose plugin may be missing)
  low    - mentioned in an instruction file (README, CONTRIBUTING, AGENTS.md, ...)
No ecosystem is assumed. Results are argv lists for workspace/process.py, with `cwd` relative to the repo.
"""
import configparser
import json
import re
import shlex
import shutil
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

KINDS = ("test", "build", "lint", "typecheck")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "dist", "build", "target", "out", "bin", "obj",
             "__pycache__", ".factoryx", ".tox", ".mypy_cache", ".pytest_cache", "vendor"}
INSTRUCTION_FILES = ("README.md", "README.rst", "README.txt", "README", "CONTRIBUTING.md", "AGENTS.md", "CLAUDE.md",
                     "DEVELOPMENT.md", "docs/CONTRIBUTING.md")
# instruction-file commands are repository content (untrusted): only known runners, only plain words
RUNNERS = {"npm", "pnpm", "yarn", "npx", "pytest", "python", "python3", "make", "go", "cargo", "mvn", "gradle",
           "dotnet", "tox", "ruff", "mypy", "flake8", "./gradlew", "./mvnw"}
SAFE_ARG = re.compile(r"^[\w./:=@+,-]+$")
NPM_PLACEHOLDER = "no test specified"


@dataclass(frozen=True)
class Command:
    kind: str                # test | build | lint | typecheck
    argv: tuple[str, ...]
    cwd: str                 # relative to the repository root, "." for the root
    source: str              # file (and key/line) that names it
    confidence: str          # high | medium | low
    available: bool          # argv[0] resolvable on this machine (False => the run would be BLOCKED, not FAILED)

    def to_dict(self) -> dict:
        return {**asdict(self), "argv": list(self.argv)}


def _available(prog: str, cwd: Path) -> bool:
    if prog.startswith("./") or prog.startswith(".venv") or prog.startswith("venv"):
        return (cwd / prog).is_file() or (cwd / (prog + ".bat")).is_file() or (cwd / (prog + ".cmd")).is_file()
    return shutil.which(prog) is not None


def _python(d: Path) -> str:
    """Prefer the repository's own virtualenv; it has the project's dependencies."""
    for v in (".venv", "venv"):
        for exe in ("Scripts/python.exe", "bin/python"):
            if (d / v / exe).is_file():
                return f"{v}/{exe}"
    return "python" if shutil.which("python") else "python3"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _ini(p: Path) -> configparser.ConfigParser | None:
    if not p.is_file():
        return None
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cp.read_string(_read(p))
    except configparser.Error:
        return None
    return cp


# ---------------------------------------------------------------- per-ecosystem detectors
# each yields (kind, argv, source, confidence) for one directory

def _node(d: Path):
    pj = d / "package.json"
    if not pj.is_file():
        return
    try:
        scripts = json.loads(_read(pj)).get("scripts") or {}
    except (json.JSONDecodeError, AttributeError):
        return
    if (d / "pnpm-lock.yaml").is_file():
        pm = "pnpm"
    elif (d / "yarn.lock").is_file():
        pm = "yarn"
    else:
        pm = "npm"
    wanted = {"test": ["test", "test:unit", "unit"], "build": ["build"], "lint": ["lint"],
              "typecheck": ["typecheck", "type-check", "check-types", "tsc"]}
    for kind, names in wanted.items():
        for name in names:
            body = scripts.get(name)
            if not isinstance(body, str) or (name == "test" and NPM_PLACEHOLDER in body):
                continue
            if pm == "yarn":
                argv = ["yarn", name]
            elif name == "test":
                argv = [pm, "test"]
            else:
                argv = [pm, "run", name]
            yield kind, argv, f"package.json scripts.{name}", "high"
            break


def _python_cmds(d: Path, root: bool = True):
    py = _python(d)
    pyproject = {}
    if (d / "pyproject.toml").is_file():
        try:
            pyproject = tomllib.loads(_read(d / "pyproject.toml"))
        except tomllib.TOMLDecodeError:
            pyproject = {}
    tool = pyproject.get("tool", {}) if isinstance(pyproject, dict) else {}
    setup_cfg, tox = _ini(d / "setup.cfg"), _ini(d / "tox.ini")

    pytest_src = ("pyproject.toml [tool.pytest.ini_options]" if "pytest" in tool else
                  "pytest.ini" if (d / "pytest.ini").is_file() else
                  "setup.cfg [tool:pytest]" if setup_cfg and setup_cfg.has_section("tool:pytest") else
                  "tox.ini [pytest]" if tox and tox.has_section("pytest") else
                  "conftest.py" if root and (d / "conftest.py").is_file() else None)
    if pytest_src:
        yield "test", [py, "-m", "pytest", "-q"], pytest_src, "high"
    elif root and (any(d.glob("test_*.py")) or any(d.glob("tests/**/test_*.py")) or any(d.glob("tests/**/*_test.py"))
          or any(d.glob("test/**/test_*.py"))):
        yield "test", [py, "-m", "pytest", "-q"], "test files (test_*.py)", "medium"

    if "ruff" in tool or (d / "ruff.toml").is_file() or (d / ".ruff.toml").is_file():
        yield "lint", [py, "-m", "ruff", "check", "."], "ruff config", "high"
    elif (d / ".flake8").is_file() or any(c and c.has_section("flake8") for c in (setup_cfg, tox)):
        yield "lint", [py, "-m", "flake8"], "flake8 config", "high"
    if "mypy" in tool or (d / "mypy.ini").is_file() or (setup_cfg and setup_cfg.has_section("mypy")):
        yield "typecheck", [py, "-m", "mypy", "."], "mypy config", "high"
    if "pyright" in tool or (d / "pyrightconfig.json").is_file():
        yield "typecheck", ["pyright"], "pyright config", "high"


MAKE_TARGETS = {"test": "test", "tests": "test", "check": "test", "build": "build", "lint": "lint",
                "typecheck": "typecheck", "type-check": "typecheck", "mypy": "typecheck"}


def _make(d: Path):
    mk = next((d / n for n in ("Makefile", "makefile", "GNUmakefile") if (d / n).is_file()), None)
    if not mk:
        return
    seen = set()
    for line in _read(mk).splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
        if m and m.group(1) in MAKE_TARGETS and MAKE_TARGETS[m.group(1)] not in seen:
            kind = MAKE_TARGETS[m.group(1)]
            seen.add(kind)
            yield kind, ["make", m.group(1)], f"{mk.name} target {m.group(1)}", "high"


def _go(d: Path):
    if (d / "go.mod").is_file():
        yield "test", ["go", "test", "./..."], "go.mod", "high"
        yield "build", ["go", "build", "./..."], "go.mod", "high"
        yield "lint", ["go", "vet", "./..."], "go.mod", "high"


def _rust(d: Path):
    if (d / "Cargo.toml").is_file():
        yield "test", ["cargo", "test"], "Cargo.toml", "high"
        yield "build", ["cargo", "build"], "Cargo.toml", "high"
        yield "lint", ["cargo", "clippy", "--", "-D", "warnings"], "Cargo.toml", "medium"   # clippy may be absent


def _jvm(d: Path):
    if (d / "pom.xml").is_file():
        mvn = "./mvnw" if (d / "mvnw").is_file() else "mvn"
        yield "test", [mvn, "-q", "test"], "pom.xml", "high"
        yield "build", [mvn, "-q", "package", "-DskipTests"], "pom.xml", "high"
    if (d / "build.gradle").is_file() or (d / "build.gradle.kts").is_file():
        gradle = "./gradlew" if (d / "gradlew").is_file() else "gradle"
        src = "build.gradle.kts" if (d / "build.gradle.kts").is_file() else "build.gradle"
        yield "test", [gradle, "test"], src, "high"
        yield "build", [gradle, "assemble"], src, "high"


def _dotnet(d: Path):
    proj = next((p for pat in ("*.sln", "*.csproj", "*.fsproj") for p in d.glob(pat)), None)
    if proj:
        yield "test", ["dotnet", "test"], proj.name, "high"
        yield "build", ["dotnet", "build"], proj.name, "high"


KIND_WORDS = (("typecheck", ("mypy", "tsc", "typecheck", "type", "pyright")), ("lint", ("lint", "ruff", "flake8", "vet", "clippy")),
              ("test", ("test", "tests", "pytest", "check")), ("build", ("build", "assemble", "package", "compile")))


def _instructions(d: Path):
    """Commands in fenced code blocks of instruction files. Untrusted text: known runners and plain words only."""
    for name in INSTRUCTION_FILES:
        f = d / name
        if not f.is_file():
            continue
        fenced = False
        for i, raw in enumerate(_read(f).splitlines(), 1):
            line = raw.strip()
            if line.startswith("```"):
                fenced = not fenced
                continue
            if not fenced:
                continue
            line = re.sub(r"^\$\s*", "", line).split("#", 1)[0].strip()
            try:
                argv = shlex.split(line)
            except ValueError:
                continue
            if not argv or argv[0] not in RUNNERS or not all(SAFE_ARG.match(a) for a in argv):
                continue
            words = set(re.split(r"[^a-z0-9]+", " ".join(argv).lower()))     # whole words: "latest" is not "test"
            kind = next((k for k, ws in KIND_WORDS if words & set(ws)), None)
            if kind:
                yield kind, argv, f"{name}:{i}", "low"


DETECTORS = (_node, _python_cmds, _make, _go, _rust, _jvm, _dotnet, _instructions)
_RANK = {"high": 0, "medium": 1, "low": 2}


def _dirs(root: Path) -> list[Path]:
    """The root and its immediate subdirectories (monorepo layouts like backend/ + frontend/)."""
    subs = sorted(p for p in root.iterdir() if p.is_dir() and p.name not in SKIP_DIRS and not p.name.startswith("."))
    return [root, *subs]


def discover(root: Path | str) -> list[Command]:
    root = Path(root).resolve()
    if not root.is_dir():
        return []
    found: dict[tuple, Command] = {}
    for d in _dirs(root):
        rel = "." if d == root else d.relative_to(root).as_posix()
        for det in DETECTORS:
            # the bare "test files exist" heuristic only at the root: a tests/ folder is not its own project
            results = det(d, root=d == root) if det is _python_cmds else det(d)
            for kind, argv, source, conf in results:
                key = (rel, tuple(argv))
                cmd = Command(kind, tuple(argv), rel, source if rel == "." else f"{rel}/{source}", conf, _available(argv[0], d))
                if key not in found or _RANK[conf] < _RANK[found[key].confidence]:
                    found[key] = cmd        # the same command named by a manifest and a README: keep the stronger
    return sorted(found.values(), key=lambda c: (c.cwd != ".", c.cwd, KINDS.index(c.kind), _RANK[c.confidence]))


def by_kind(cmds: list[Command], kind: str, min_confidence: str = "medium") -> list[Command]:
    return [c for c in cmds if c.kind == kind and _RANK[c.confidence] <= _RANK[min_confidence]]
