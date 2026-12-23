#!/usr/bin/env python3
"""Compare the current checkout's public API against a published alpaca-py release.

Uses AexPy (https://github.com/StardustDL/aexpy) to extract APIs from wheels and
report breaking / alias / additive changes. AexPy tracks alias targets rather than
enum membership or Pydantic field metadata, and it leaves ``returnType`` empty for
annotations it cannot resolve (including ``RawData`` unions). This script
additionally compares:

* every publicly exported enum's ``name -> value`` map and defining target
* every publicly exported Pydantic model's field contract (type, requiredness,
  validation/serialization aliases) and defining target
* public callable ``returnAnnotation`` strings when AexPy did not already report
  a resolved return-type change, and when AexPy ranked that change compatible
  but a ``dict``, ``Mapping``, or ``MutableMapping`` key changed or a ``RawData``
  / ``List[RawData]`` member was dropped. A narrower return (fewer union
  members, or a subclass of the old type), or a ``None`` return that gains a
  value, is listed under ``--verbose`` and does not fail the check, except
  dropping ``RawData`` (``dict[str, Any]``) or ``List[RawData]``
  (``list[dict[str, Any]]``)
* ``@overload`` stubs. They are erased at runtime, so AexPy only sees the
  implementation's return type. The snapshot records them, and a return-type
  change is not reported when the overload that a call valid on the baseline
  would match still returns the baseline type (listed under ``--verbose``)

``Annotated[str, Strict()]`` and the ``StrictStr`` alias compare equal to ``str``.
This is a deliberate trade-off: strict ``str`` stops coercing ``bytes`` and
``bytearray`` (lax ``str`` accepts ``b"x"``, ``StrictStr`` rejects it). Callers
that follow the ``str`` annotation are unaffected, so the check accepts it.
Strict ``int``, ``bool``, ``float``, and ``bytes`` stay distinct: those reject
values the lax type accepts that a typed caller can plausibly pass (numeric
strings, ``1`` for ``bool``, and so on). These AexPy findings are
ranked compatible, when AexPy ranked them breaking, and listed under
``--verbose`` instead of failing the check:

* removal of ``__annotate__`` (the Python 3.14 annotation helper)
* removal of an enum attribute that the baseline already had as an alias and
  the snapshot still has at the same value (aliases are omitted from
  ``dir()``, which is what AexPy lists). A canonical member demoted to an
  alias stays breaking: ``.name``, ``str()`` and iteration change
* a parameter or return type change whose only difference is a class that
  ``_moved_targets`` already recorded as a move to a new defining module

Examples:
  tools/scripts/compare_api_breakage.py
  tools/scripts/compare_api_breakage.py --against 0.43.5
  tools/scripts/compare_api_breakage.py --baseline-ref origin/master \\
      --workdir /tmp/aexpy-alpaca
  tools/scripts/compare_api_breakage.py --workdir /tmp/aexpy-alpaca \\
      --fail-on-breaking --fail-on-unknown
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import venv
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_NAME = "alpaca-py"
TOP_MODULE = "alpaca"
AEXPY_VERSION = "0.4.3"
TOP_BREAKING_LIMIT = 20
# AexPy ranks these as breaking only because a subclass overriding the method
# with the old signature would reject the new argument. Callers are unaffected,
# and SDK clients are used rather than subclassed, so they count as compatible.
CALLER_COMPATIBLE_KINDS = frozenset({"AddOptionalParameter"})

# Runs inside the comparison venv with one alpaca-py wheel installed. Emits, for
# every public import path that exposes an SDK enum or Pydantic model, the target
# class plus membership / field contract. Keying on the public path (rather than
# on the defining module) keeps the comparison stable when a class moves.
_PUBLIC_DUMP_SOURCE = """
import enum
import importlib
import importlib.metadata
import inspect
import json
import pkgutil
import sys
import types
import typing

from pydantic import BaseModel
from pydantic.fields import AliasChoices, AliasPath

TOP_MODULE = {top_module!r}
PACKAGE_NAME = {package_name!r}


def _bases(cls):
    return [f"{{b.__module__}}.{{b.__qualname__}}" for b in cls.__bases__]


def _model_metaclass(cls):
    meta = type(cls)
    return {{
        "target": f"{{meta.__module__}}.{{meta.__qualname__}}",
        "bases": _bases(meta),
        "pydantic_default": meta is type(BaseModel),
    }}


def _is_public(module_name):
    return not any(part.startswith("_") for part in module_name.split(".")[1:])


def _annotation_repr(annotation):
    if annotation is None:
        return "None"
    if isinstance(annotation, str):
        return annotation
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is not None:
        name = getattr(origin, "__name__", None) or getattr(origin, "_name", None)
        if name is None:
            name = repr(origin)
        if args:
            return f"{{name}}[{{', '.join(_annotation_repr(a) for a in args)}}]"
        return str(name)
    if isinstance(annotation, type):
        module = getattr(annotation, "__module__", "")
        qual = getattr(annotation, "__qualname__", annotation.__name__)
        if module and module != "builtins":
            return f"{{module}}.{{qual}}"
        return qual
    return repr(annotation)


def _callable_annotation_repr(annotation):
    # Unions are spelled "A | B" whichever way they were written, so Optional[X]
    # and X | None match on every supported Python version.
    if annotation is None or annotation is type(None):
        return "None"
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is typing.Union or origin is getattr(types, "UnionType", None):
        return " | ".join(_callable_annotation_repr(arg) for arg in args)
    if origin is not None and args:
        name = getattr(origin, "__name__", None) or getattr(origin, "_name", None)
        if name is None:
            name = repr(origin)
        return f"{{name}}[{{', '.join(_callable_annotation_repr(a) for a in args)}}]"
    return _annotation_repr(annotation)


def _signature_snapshot(func):
    # Parameter names, kinds, requiredness and annotations plus the return
    # annotation. Annotations are evaluated when possible so string annotations
    # compare equal.
    try:
        try:
            signature = inspect.signature(func, eval_str=True)
        except Exception:  # noqa: BLE001 - unresolved forward reference
            signature = inspect.signature(func)
    except (TypeError, ValueError):
        return None
    params = {{}}
    for name, parameter in signature.parameters.items():
        if name in ("self", "cls"):
            continue
        variadic = parameter.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        )
        annotation = parameter.annotation
        params[name] = {{
            "kind": parameter.kind.name,
            "required": parameter.default is inspect.Parameter.empty and not variadic,
            "annotation": (
                None
                if annotation is inspect.Parameter.empty
                else _callable_annotation_repr(annotation)
            ),
        }}
    returns = signature.return_annotation
    return {{
        "params": params,
        "return": (
            None
            if returns is inspect.Signature.empty
            else _callable_annotation_repr(returns)
        ),
    }}


def _overload_stubs(func):
    # @overload stubs are discarded when the module runs; typing keeps them in a
    # registry keyed by the implementation, which is all inspect.signature sees.
    get_overloads = getattr(typing, "get_overloads", None)
    if get_overloads is None:
        return []
    candidates = [func]
    try:
        candidates.append(inspect.unwrap(func))
    except ValueError:
        pass
    for candidate in candidates:
        stubs = get_overloads(candidate)
        if stubs:
            snapshots = [_signature_snapshot(stub) for stub in stubs]
            return [snapshot for snapshot in snapshots if snapshot is not None]
    return []


def _collect_callable(callables, api_id, func):
    snapshot = _signature_snapshot(func)
    if snapshot is None:
        return
    stubs = _overload_stubs(func)
    if stubs:
        snapshot["overloads"] = stubs
    callables[api_id] = snapshot


def _collect_callables(callables, obj):
    # Keyed by the defining class, like AexPy function ids, so the same method
    # re-exported from several modules is recorded once.
    for attr_name, value in vars(obj).items():
        if attr_name.startswith("_"):
            continue
        if isinstance(value, (staticmethod, classmethod)):
            value = value.__func__
        if inspect.isfunction(value):
            api_id = f"{{obj.__module__}}.{{obj.__qualname__}}.{{attr_name}}"
            _collect_callable(callables, api_id, value)


def _record_callable_alias(aliases, path, value):
    binding = type(value).__name__
    if isinstance(value, (staticmethod, classmethod)):
        value = value.__func__
    module = getattr(value, "__module__", None)
    if not inspect.isfunction(value) or not module or not module.startswith(TOP_MODULE + "."):
        return
    source = getattr(sys.modules.get(module), "__file__", None)
    signature = _signature_snapshot(value)
    if source and signature is not None:
        aliases[path] = {{
            "module": module,
            "qualname": value.__qualname__,
            "source": source,
            "binding": binding,
            "signature": signature,
        }}


def _alias_strings(alias):
    if alias is None:
        return []
    if isinstance(alias, str):
        return [alias]
    if isinstance(alias, AliasPath):
        return [".".join(str(p) for p in alias.path)]
    if isinstance(alias, AliasChoices):
        out = []
        for choice in alias.choices:
            out.extend(_alias_strings(choice))
        return out
    return [repr(alias)]


def _field_union_mode(field_info):
    # Field(union_mode=...) is stored as metadata on the field rather than a
    # dedicated attribute. "left_to_right" tries members in declaration order
    # and keeps the first that validates, so a reorder changes which type a
    # value ends up as; "smart" (the default) does not make that guarantee.
    for meta in getattr(field_info, "metadata", None) or []:
        mode = getattr(meta, "union_mode", None)
        if mode is not None:
            return mode
    return None


def _field_snapshot(field_info):
    validation = sorted(set(_alias_strings(field_info.validation_alias)))
    serialization = field_info.serialization_alias
    if serialization is not None and not isinstance(serialization, str):
        serialization = repr(serialization)
    return {{
        "type": _annotation_repr(field_info.annotation),
        "required": bool(field_info.is_required()),
        "validation_aliases": validation,
        "serialization_alias": serialization,
        "union_mode": _field_union_mode(field_info),
    }}


def main():
    root = importlib.import_module(TOP_MODULE)
    module_names = [TOP_MODULE]
    for info in pkgutil.walk_packages(root.__path__, prefix=TOP_MODULE + "."):
        if _is_public(info.name):
            module_names.append(info.name)

    enums = {{}}
    models = {{}}
    callables = {{}}
    callable_aliases = {{}}
    errors = {{}}
    for module_name in sorted(module_names):
        try:
            module = importlib.import_module(module_name)
            # Honor lazy public re-exports before recording the runtime namespace.
            dir(module)
        except Exception as exc:  # noqa: BLE001 - report and keep going
            errors[module_name] = f"{{type(exc).__name__}}: {{exc}}"
            continue
        for name, obj in vars(module).items():
            path = f"{{module_name}}.{{name}}"
            if inspect.isfunction(obj):
                _record_callable_alias(callable_aliases, path, obj)
            if name.startswith("_"):
                continue
            if inspect.isfunction(obj) and obj.__module__.startswith(TOP_MODULE):
                _collect_callable(callables, f"{{obj.__module__}}.{{obj.__qualname__}}", obj)
                continue
            if not isinstance(obj, type):
                continue
            module_attr = getattr(obj, "__module__", "")
            if not module_attr.startswith(TOP_MODULE):
                continue
            _collect_callables(callables, obj)
            if issubclass(obj, enum.Enum):
                enums[path] = {{
                    "target": f"{{obj.__module__}}.{{obj.__qualname__}}",
                    "bases": _bases(obj),
                    "members": {{
                        member_name: repr(member.value)
                        for member_name, member in obj.__members__.items()
                    }},
                    # Names that are aliases of another member, mapped to the
                    # canonical name. The snapshot is written with sorted keys,
                    # so definition order cannot tell an alias from a member.
                    "aliases": {{
                        member_name: member.name
                        for member_name, member in obj.__members__.items()
                        if member_name != member.name
                    }},
                }}
            elif issubclass(obj, BaseModel) and obj is not BaseModel:
                if path == f"{{obj.__module__}}.{{obj.__qualname__}}":
                    for member, value in vars(obj).items():
                        _record_callable_alias(callable_aliases, f"{{path}}.{{member}}", value)
                models[path] = {{
                    "target": f"{{obj.__module__}}.{{obj.__qualname__}}",
                    "bases": _bases(obj),
                    "metaclass": _model_metaclass(obj),
                    "fields": {{
                        field_name: _field_snapshot(field_info)
                        for field_name, field_info in obj.model_fields.items()
                    }},
                }}

    print(
        json.dumps(
            {{
                "version": importlib.metadata.version(PACKAGE_NAME),
                "location": root.__file__,
                "callables": callables,
                "callable_aliases": callable_aliases,
                "module_sources": {{
                    name: getattr(module, "__file__", None)
                    for name, module in sys.modules.items()
                    if name == TOP_MODULE or name.startswith(TOP_MODULE + ".")
                }},
                "enums": enums,
                "models": models,
                "errors": errors,
            }},
            sort_keys=True,
        )
    )


main()
"""


class ToolError(RuntimeError):
    pass


Findings = list[tuple[str, list[str]]]


def _normalize_version(version: str) -> str:
    """Normalize wheel-filename vs metadata local-version encoding (PEP 427).

    Wheel filenames replace ``+`` in the local version with ``_``, and ``.``
    inside the local label with ``_``. Metadata keeps the PEP 440 ``+`` form.
    """
    if "+" in version or "_" not in version:
        return version
    public, local = version.split("_", 1)
    return f"{public}+{local.replace('_', '.')}"


def _versions_equal(left: str, right: str) -> bool:
    return _normalize_version(left) == _normalize_version(right)


def _require_no_dump_errors(payload: dict) -> None:
    errors = payload.get("errors") or {}
    if not errors:
        return
    details = "; ".join(
        f"{name}: {message}" for name, message in sorted(errors.items())
    )
    raise ToolError(f"dump import errors ({len(errors)}): {details}")


def _run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    verbose: bool = True,
    echo_stdout: bool | None = None,
    echo_stderr: bool | None = None,
    echo_cmd: bool | None = None,
) -> subprocess.CompletedProcess[str]:
    if echo_cmd is None:
        echo_cmd = verbose
    if echo_stdout is None:
        echo_stdout = verbose
    if echo_stderr is None:
        echo_stderr = verbose
    if echo_cmd:
        print("+", " ".join(cmd), flush=True)
    result = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
    )
    if result.stdout and echo_stdout:
        sys.stdout.write(result.stdout)
    if result.stderr and (echo_stderr or result.returncode != 0):
        sys.stderr.write(result.stderr)
    if check and result.returncode != 0:
        raise ToolError(f"command failed ({result.returncode}): {' '.join(cmd)}")
    return result


def _latest_pypi_version(package: str) -> str:
    url = f"https://pypi.org/pypi/{package}/json"
    with urllib.request.urlopen(url, timeout=30) as response:
        payload = json.load(response)
    version = payload["info"]["version"]
    if not version:
        raise ToolError(f"could not resolve latest version for {package}")
    return version


def _ensure_venv(venv_dir: Path, *, verbose: bool = True) -> Path:
    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        if verbose:
            print(f"Creating virtualenv at {venv_dir}", flush=True)
        builder = venv.EnvBuilder(with_pip=True)
        builder.create(venv_dir)
    return python


def _pip(python: Path, *args: str, verbose: bool = True) -> None:
    _run([str(python), "-m", "pip", *args], verbose=verbose)


def _download_release_wheel(
    python: Path, version: str, wheels_dir: Path, *, verbose: bool = True
) -> Path:
    wheels_dir.mkdir(parents=True, exist_ok=True)
    _pip(
        python,
        "download",
        f"{PACKAGE_NAME}=={version}",
        "-d",
        str(wheels_dir),
        "--no-deps",
        verbose=verbose,
    )
    matches = sorted(wheels_dir.glob(f"alpaca_py-{version}-*.whl"))
    exact = [path for path in matches if _versions_equal(_wheel_version(path), version)]
    if not exact:
        raise ToolError(f"failed to download wheel for {PACKAGE_NAME}=={version}")
    return exact[0]


def _build_current_wheel(
    wheels_dir: Path, *, exclude: Path | None = None, verbose: bool = True
) -> Path:
    wheels_dir.mkdir(parents=True, exist_ok=True)
    poetry = shutil.which("poetry")
    if not poetry:
        raise ToolError("poetry is required to build the current branch wheel")
    before_mtime = {path: path.stat().st_mtime for path in wheels_dir.glob("*.whl")}
    _run(
        [poetry, "build", "-f", "wheel", "-o", str(wheels_dir)],
        cwd=REPOSITORY_ROOT,
        verbose=verbose,
    )
    candidates = []
    for path in wheels_dir.glob("*.whl"):
        if exclude is not None and path.resolve() == exclude.resolve():
            continue
        mtime = path.stat().st_mtime
        if path not in before_mtime or mtime > before_mtime[path]:
            candidates.append(path)
    if not candidates:
        candidates = [
            path
            for path in wheels_dir.glob("*.whl")
            if exclude is None or path.resolve() != exclude.resolve()
        ]
    if not candidates:
        raise ToolError("poetry build did not produce a wheel")
    return sorted(candidates, key=lambda p: p.stat().st_mtime)[-1]


def _resolve_ref(git: str, ref: str, *, verbose: bool = True) -> str:
    result = _run(
        [git, "rev-parse", "--verify", f"{ref}^{{commit}}"],
        cwd=REPOSITORY_ROOT,
        verbose=verbose,
        echo_stdout=False,
        echo_cmd=False,
    )
    sha = result.stdout.strip()
    if not sha:
        raise ToolError(f"could not resolve git ref: {ref}")
    return sha


def _build_ref_wheel(ref: str, cache_root: Path, *, verbose: bool = True) -> Path:
    """Build (and cache) a wheel from an arbitrary git ref via a throwaway worktree.

    The wheel is cached under ``cache_root/<sha>`` so repeated iterations against a
    stable baseline (for example ``origin/master``) reuse it instead of rebuilding. The
    worktree is detached at the resolved commit so poetry-dynamic-versioning stamps
    the ref's own version, then removed once the wheel is built.
    """
    git = shutil.which("git")
    if not git:
        raise ToolError("git is required to build a baseline wheel from a ref")
    poetry = shutil.which("poetry")
    if not poetry:
        raise ToolError("poetry is required to build a baseline wheel from a ref")

    sha = _resolve_ref(git, ref, verbose=verbose)
    wheel_dir = cache_root / sha
    cached = sorted(wheel_dir.glob("*.whl"))
    if cached:
        print(f"Reusing cached baseline wheel for {ref} ({sha[:12]})", flush=True)
        return cached[0]

    wheel_dir.mkdir(parents=True, exist_ok=True)
    worktree = cache_root / f".worktree-{sha[:12]}"
    print(
        f"Building baseline wheel from {ref} ({sha[:12]}); first run only, "
        "this can take a minute...",
        flush=True,
    )
    # Clear a leftover directory from an interrupted run. `add --force` reclaims
    # a registration whose directory is already gone. Do not `git worktree prune`:
    # with no `--expire` it is repo-wide and drops every unlocked worktree whose
    # directory is missing, including ones this script did not create.
    # `remove --force` is not a substitute for this up-front step: on a first run
    # the path is not a worktree, and `_run` still prints that error.
    shutil.rmtree(worktree, ignore_errors=True)
    _run(
        [git, "worktree", "add", "--force", "--detach", str(worktree), sha],
        cwd=REPOSITORY_ROOT,
        verbose=verbose,
    )
    try:
        _run(
            [poetry, "build", "-f", "wheel", "-o", str(wheel_dir)],
            cwd=worktree,
            verbose=verbose,
        )
    finally:
        _run(
            [git, "worktree", "remove", "--force", str(worktree)],
            cwd=REPOSITORY_ROOT,
            check=False,
            verbose=verbose,
            echo_stderr=False,
        )
    built = sorted(wheel_dir.glob("*.whl"))
    if not built:
        raise ToolError(f"poetry build produced no wheel for ref {ref}")
    return built[0]


def _wheel_version(wheel: Path) -> str:
    parts = wheel.stem.split("-")
    if len(parts) < 2:
        raise ToolError(f"unexpected wheel name: {wheel.name}")
    return parts[1]


def _aexpy(
    python: Path, *args: str, echo_stderr: bool | None = None, verbose: bool = True
) -> None:
    _run(
        [str(python), "-m", "aexpy", *args],
        echo_stderr=echo_stderr,
        verbose=verbose,
    )


def _extract(
    python: Path, wheel: Path, api_json: Path, *, verbose: bool = True
) -> None:
    # Install with dependencies so AexPy's dynamic import sees a working package.
    _pip(python, "install", "--force-reinstall", str(wheel), verbose=verbose)
    _aexpy(
        python, "extract", str(wheel), str(api_json), "-w", "--no-temp", verbose=verbose
    )


def _venv_site_packages(python: Path, *, verbose: bool = True) -> Path:
    result = _run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        verbose=verbose,
        echo_stdout=False,
        echo_cmd=False,
    )
    site_packages = Path(result.stdout.strip())
    if not site_packages.is_dir():
        raise ToolError(f"could not resolve site-packages for {python}")
    return site_packages


def _require_snapshot_location(location: object, site_packages: Path) -> None:
    if not isinstance(location, str) or not location:
        raise ToolError("public API snapshot is missing import location")
    imported = Path(location).resolve()
    try:
        imported.relative_to(site_packages.resolve())
    except ValueError as exc:
        raise ToolError(
            f"public API snapshot imported from {location}, expected installed "
            f"package under {site_packages}"
        ) from exc


def _dump_public_api(
    python: Path,
    snapshot_json: Path,
    run_dir: Path,
    expected_version: str,
    *,
    verbose: bool = True,
) -> dict:
    """Snapshot public enums/models of the currently installed alpaca-py.

    Runs in isolated mode from an empty nested directory so a ``--workdir`` that
    contains the checkout (for example ``WORKDIR=$PWD``) cannot shadow the wheel
    regardless of ``PYTHONSAFEPATH`` support in the interpreter.
    """
    source = _PUBLIC_DUMP_SOURCE.format(
        top_module=TOP_MODULE, package_name=PACKAGE_NAME
    )
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    site_packages = _venv_site_packages(python, verbose=verbose)
    snapshot_run_dir = run_dir / ".snapshot_run"
    snapshot_run_dir.mkdir(parents=True, exist_ok=True)
    if verbose:
        print(f"+ {python} -I -c <public api snapshot>", flush=True)
    result = _run(
        [str(python), "-I", "-c", source],
        cwd=snapshot_run_dir,
        env=env,
        verbose=verbose,
        echo_stdout=False,
        echo_cmd=False,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ToolError(f"could not parse public API snapshot: {exc}") from exc

    _require_snapshot_location(payload.get("location"), site_packages)

    version = payload.get("version")
    if not isinstance(version, str) or not _versions_equal(version, expected_version):
        raise ToolError(
            f"public API snapshot imported {PACKAGE_NAME} {version} from "
            f"{payload.get('location')}, expected {expected_version}"
        )

    snapshot_json.write_text(json.dumps(payload, indent=2, sort_keys=True))
    if verbose:
        for module_name, message in sorted(payload.get("errors", {}).items()):
            print(f"  warning: skipped {module_name} ({message})", flush=True)
        print(
            f"  captured {len(payload.get('enums', {}))} enum paths and "
            f"{len(payload.get('models', {}))} model paths "
            f"from {PACKAGE_NAME} {version}",
            flush=True,
        )
    return payload


def _sorted_findings(findings: dict[str, list[str]]) -> Findings:
    return [(message, sorted(paths)) for message, paths in sorted(findings.items())]


def _moved_targets(old: dict, new: dict) -> dict[str, str]:
    """Map old defining target -> new defining target for classes that merely moved.

    A class moved (rather than replaced) when the old defining path is still
    importable from the new wheel (it is a public path there), resolves to the
    class that now defines the same public name, and that class has the same base
    classes. Members and fields are still compared separately, so a move that
    also drops or retypes something is still reported.
    """
    moved: dict[str, str] = {}
    for kind in ("enums", "models"):
        old_entries = old.get(kind, {})
        new_entries = new.get(kind, {})
        for path, old_entry in old_entries.items():
            new_entry = new_entries.get(path)
            if new_entry is None:
                continue
            old_target = old_entry.get("target")
            new_target = new_entry.get("target")
            if not old_target or old_target == new_target:
                continue
            resolved = new_entries.get(old_target)
            if (
                resolved is not None
                and resolved.get("target") == new_target
                and old_entry.get("bases") == new_entry.get("bases")
            ):
                moved[old_target] = new_target
    return moved


def _rewrite_moved(annotation: str, moved: dict[str, str]) -> str:
    """Rename moved class paths inside an annotation string."""
    for old_target, new_target in moved.items():
        annotation = re.sub(
            rf"(?<![\w.]){re.escape(old_target)}(?![\w.])", new_target, annotation
        )
    return annotation


# Generics whose element type can gain union members and still validate every
# value the old annotation accepted (``list[A]`` -> ``list[A | B]``). Mapping
# keys are excluded: a different key type changes which lookups succeed.
_WIDENABLE_ELEMENT_GENERICS = frozenset(
    {
        "list",
        "set",
        "frozenset",
        "collections.abc.Sequence",
        "collections.abc.Iterable",
    }
)
_WIDENABLE_VALUE_GENERICS = frozenset({"dict", "collections.abc.Mapping"})


def _generic_member_covers(new_member: str, old_member: str) -> bool:
    """True when generic ``new_member`` accepts all of generic ``old_member``."""
    new_generic = _split_generic(new_member)
    old_generic = _split_generic(old_member)
    if new_generic is None or old_generic is None:
        return False
    (new_origin, new_args), (old_origin, old_args) = new_generic, old_generic
    if new_origin != old_origin or len(new_args) != len(old_args):
        return False
    if new_origin in _WIDENABLE_ELEMENT_GENERICS:
        return all(_union_covers(n, o) for n, o in zip(new_args, old_args))
    if new_origin in _WIDENABLE_VALUE_GENERICS:
        return (
            len(new_args) == 2
            and new_args[0] == old_args[0]
            and _union_covers(new_args[1], old_args[1])
        )
    return False


def _union_covers(new: str, old: str) -> bool:
    """True when every member of normalized union ``old`` is accepted by ``new``.

    A member is accepted when ``new`` lists it verbatim or lists a generic of
    the same origin whose element type (recursively) covers it.
    """
    new_members = _split_top_level_union(new)
    return all(
        old_member in new_members
        or any(_generic_member_covers(member, old_member) for member in new_members)
        for old_member in _split_top_level_union(old)
    )


def _is_widening(old_type: str, new_type: str) -> bool:
    """True when ``new_type`` accepts everything ``old_type`` did, and more.

    Covers members added to the top-level union and to the element type of a
    homogeneous container (``list[A]`` -> ``list[A | B]``), at any depth.

    This judges what the annotation accepts. It does not model pydantic's smart
    union routing, so an input that used to validate as ``A`` could in theory
    land on a new member ``B``. Static type checkers may also flag callers that
    pass a widened mutable container where the old element type is expected.
    """
    old_normalized = _normalize_type_annotation(old_type)
    new_normalized = _normalize_type_annotation(new_type)
    return old_normalized != new_normalized and _union_covers(
        new_normalized, old_normalized
    )


def _compare_enums(old: dict, new: dict) -> tuple[Findings, Findings]:
    """Return (breaking, additive) enum findings as ``(message, public paths)`` pairs.

    Removing an exported enum, dropping a member, changing a member's value, or
    swapping the defining target class all break consumers; new members do not.
    """
    old_enums = old.get("enums", {})
    new_enums = new.get("enums", {})
    moved = _moved_targets(old, new)

    breaking: dict[str, list[str]] = {}
    additive: dict[str, list[str]] = {}

    for path in sorted(old_enums):
        short_name = path.rsplit(".", 1)[-1]
        if path not in new_enums:
            message = f"{short_name}: no longer exported as an SDK enum"
            breaking.setdefault(message, []).append(path)
            continue

        old_entry = old_enums[path]
        new_entry = new_enums[path]
        old_target = old_entry.get("target")
        new_target = new_entry.get("target")
        if old_target != new_target and moved.get(old_target) != new_target:
            message = f"{short_name}: target changed: {old_target} -> {new_target}"
            breaking.setdefault(message, []).append(path)

        old_members = old_entry.get("members", {})
        new_members = new_entry.get("members", {})
        for name, value in sorted(old_members.items()):
            if name not in new_members:
                message = f"{short_name}.{name} removed (was {value})"
                breaking.setdefault(message, []).append(path)
            elif new_members[name] != value:
                message = (
                    f"{short_name}.{name} value changed: "
                    f"{value} -> {new_members[name]}"
                )
                breaking.setdefault(message, []).append(path)
        for name, value in sorted(new_members.items()):
            if name not in old_members:
                message = f"{short_name}.{name} added ({value})"
                additive.setdefault(message, []).append(path)

    return _sorted_findings(breaking), _sorted_findings(additive)


_SHARED_MODEL_METACLASS = "alpaca.common._legacy_models._SharedModelMeta"


def _restores_default_model_metaclass(before: dict, after: dict) -> bool:
    """Accept retirement of the SDK's private source-resolution metaclass."""
    old_meta = before.get("metaclass") or {}
    new_meta = after.get("metaclass") or {}
    return (
        old_meta.get("target") == _SHARED_MODEL_METACLASS
        and old_meta.get("pydantic_default") is False
        and new_meta.get("pydantic_default") is True
        and bool(new_meta.get("target"))
        and old_meta.get("bases") == [new_meta["target"]]
        and all(
            key in before and before[key] == after.get(key)
            for key in ("target", "bases", "fields")
        )
    )


def _compare_models(old: dict, new: dict) -> tuple[Findings, Findings]:
    """Return (breaking, additive) Pydantic model findings.

    A class that only moved (its old defining path still resolves to it, with the
    same bases) is not a target change, and field types are compared after
    renaming moved classes. A field type that only gained union members, at the
    top level or in the element type of a list/set/sequence (or a mapping's
    values), is additive: every value the old annotation accepted still
    validates, and the attribute type is a supertype of the old one. A field using
    ``union_mode="left_to_right"`` stays order-sensitive, so a change there is
    still breaking.

    Breaking: removed export/field, required field added, requiredness tightened,
    type or alias changes, defining-target swaps, and metaclass changes that
    can break consumer subclasses.
    Additive: optional field added, requiredness relaxed, union members added.
    """
    old_models = old.get("models", {})
    new_models = new.get("models", {})
    moved = _moved_targets(old, new)

    breaking: dict[str, list[str]] = {}
    additive: dict[str, list[str]] = {}

    for path in sorted(old_models):
        short_name = path.rsplit(".", 1)[-1]
        if path not in new_models:
            message = f"{short_name}: no longer exported as an SDK model"
            breaking.setdefault(message, []).append(path)
            continue

        old_entry = old_models[path]
        new_entry = new_models[path]
        old_target = old_entry.get("target")
        new_target = new_entry.get("target")
        if old_target != new_target and moved.get(old_target) != new_target:
            message = f"{short_name}: target changed: {old_target} -> {new_target}"
            breaking.setdefault(message, []).append(path)

        old_meta = old_entry.get("metaclass")
        new_meta = new_entry.get("metaclass")
        if (
            old_meta
            and new_meta
            and old_meta != new_meta
            and not _restores_default_model_metaclass(old_entry, new_entry)
        ):
            message = (
                f"{short_name}: metaclass changed: "
                f"{old_meta['target']} -> {new_meta['target']}"
            )
            breaking.setdefault(message, []).append(path)

        old_fields = old_entry.get("fields", {})
        new_fields = new_entry.get("fields", {})
        for field_name, old_field in sorted(old_fields.items()):
            if field_name not in new_fields:
                message = f"{short_name}.{field_name} removed"
                breaking.setdefault(message, []).append(path)
                continue
            new_field = new_fields[field_name]
            old_type = old_field.get("type")
            new_type = new_field.get("type")
            old_comparable = _rewrite_moved(str(old_type), moved)
            # Union member order is not part of the type (Union[str, float] ==
            # Union[float, str]); only a real change should be reported. The
            # same normalizer return-annotation comparison uses also collapses
            # typing-alias spelling differences (``typing.List`` vs ``list``),
            # which the public-API dumper does not otherwise produce, but is
            # harmless to apply here too.
            #
            # That normalization is wrong for a field using
            # union_mode="left_to_right": pydantic tries members in
            # declaration order and keeps the first that validates, so
            # reordering them changes which type a value like "entry" ends
            # up as (OrderGroupRole.ENTRY vs the plain str). Preserve order
            # for those fields so a meaningful reorder is still reported.
            preserve_union_order = "left_to_right" in (
                old_field.get("union_mode"),
                new_field.get("union_mode"),
            )
            if _normalize_type_annotation(
                old_comparable, preserve_union_order=preserve_union_order
            ) != _normalize_type_annotation(
                str(new_type), preserve_union_order=preserve_union_order
            ):
                message = (
                    f"{short_name}.{field_name} type changed: "
                    f"{old_type} -> {new_type}"
                )
                if preserve_union_order or not _is_widening(
                    old_comparable, str(new_type)
                ):
                    breaking.setdefault(message, []).append(path)
                else:
                    additive.setdefault(message, []).append(path)
            old_required = bool(old_field.get("required"))
            new_required = bool(new_field.get("required"))
            if not old_required and new_required:
                message = f"{short_name}.{field_name} became required"
                breaking.setdefault(message, []).append(path)
            elif old_required and not new_required:
                message = f"{short_name}.{field_name} became optional"
                additive.setdefault(message, []).append(path)
            if old_field.get("validation_aliases") != new_field.get(
                "validation_aliases"
            ):
                message = (
                    f"{short_name}.{field_name} validation_aliases changed: "
                    f"{old_field.get('validation_aliases')} -> "
                    f"{new_field.get('validation_aliases')}"
                )
                breaking.setdefault(message, []).append(path)
            if old_field.get("serialization_alias") != new_field.get(
                "serialization_alias"
            ):
                message = (
                    f"{short_name}.{field_name} serialization_alias changed: "
                    f"{old_field.get('serialization_alias')} -> "
                    f"{new_field.get('serialization_alias')}"
                )
                breaking.setdefault(message, []).append(path)

        for field_name, new_field in sorted(new_fields.items()):
            if field_name in old_fields:
                continue
            if new_field.get("required"):
                message = f"{short_name}: required field {field_name} added"
                breaking.setdefault(message, []).append(path)
            else:
                message = f"{short_name}.{field_name} added (optional)"
                additive.setdefault(message, []).append(path)

    return _sorted_findings(breaking), _sorted_findings(additive)


# inspect.signature stringifies typing aliases differently from builtins
# (``typing.List[int]`` vs ``list[int]``, ``Optional[str]`` vs ``str | None``).
# Both wheels are extracted by one interpreter, but source can mix the forms.
_ANNOTATION_NAMES = {
    "Any": "Any",
    "List": "list",
    "Dict": "dict",
    "Set": "set",
    "FrozenSet": "frozenset",
    "Tuple": "tuple",
    "Type": "type",
    "Optional": "Optional",
    "Union": "Union",
    "typing.Any": "Any",
    "typing.List": "list",
    "typing.Dict": "dict",
    "typing.Set": "set",
    "typing.FrozenSet": "frozenset",
    "typing.Tuple": "tuple",
    "typing.Type": "type",
    "typing.Optional": "Optional",
    "typing.Union": "Union",
    "Annotated": "Annotated",
    "typing.Annotated": "Annotated",
    # Only strict str collapses. This is an accepted trade-off, not a claim
    # that strict str rejects nothing the lax type accepts: StrictStr stops
    # coercing bytes/bytearray (pydantic's lax str takes b"x"), which a caller
    # following the str annotation does not pass. Strict int/bool/float/bytes
    # reject values a typed caller can plausibly pass (numeric strings, 1 for
    # bool, and so on), so those aliases stay distinct. The dumper usually
    # spells the marker out; this name covers a snapshot that stored the alias
    # instead.
    "StrictStr": "str",
    "pydantic.types.StrictStr": "str",
    "NoneType": "None",
    "types.NoneType": "None",
    "builtins.NoneType": "None",
}
# Field dumper spelling of a strict string. Only this form collapses to str,
# accepting that strict str no longer coerces bytes/bytearray.
# Strict(strict=False), and Strict on int/bool/float/bytes, are left in place
# so the comparison still sees them.
_STRICT_STR_ANNOTATED = re.compile(
    r"\b(?:typing\.)?Annotated\[\s*str\s*,\s*Strict\(strict=True\)\s*\]"
)
# Container ABCs. The snapshot writes the origin's bare ``__name__`` for these
# (``Sequence[...]``), source strings may use ``typing.Sequence`` or the bare
# name, and ``collections.abc.Sequence`` is the canonical form, so all three
# spellings map to the canonical one.
_ABC_NAMES = (
    "Iterable",
    "Iterator",
    "Sequence",
    "Mapping",
    "MutableMapping",
    "MutableSequence",
    "Callable",
    "Generator",
    "Awaitable",
    "Coroutine",
    "AsyncIterator",
    "AsyncIterable",
)
for _abc_name in _ABC_NAMES:
    _ANNOTATION_NAMES[_abc_name] = f"collections.abc.{_abc_name}"
    _ANNOTATION_NAMES[f"typing.{_abc_name}"] = f"collections.abc.{_abc_name}"
del _abc_name
_BUILTIN_NAMES = {
    "list",
    "dict",
    "set",
    "frozenset",
    "tuple",
    "type",
    "int",
    "str",
    "bool",
    "float",
    "bytes",
    "object",
    "complex",
}


def _canonicalize_annotation_name(name: str) -> str:
    if name in _ANNOTATION_NAMES:
        return _ANNOTATION_NAMES[name]
    if name.startswith("builtins."):
        bare = name.removeprefix("builtins.")
        if bare in _BUILTIN_NAMES or bare == "None":
            return "None" if bare == "None" else bare
    return name


def _split_top_level(text: str, separator: str) -> list[str]:
    """Split on ``separator`` outside any ``[...]`` nesting."""
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        elif char == separator and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def _split_top_level_union(text: str) -> list[str]:
    return _split_top_level(text, "|")


def _union_of(parts: list[str], *, preserve_order: bool = False) -> str:
    flat: list[str] = []
    for part in parts:
        for item in _split_top_level_union(part):
            if item not in flat:
                flat.append(item)
    if len(flat) == 1:
        return flat[0]
    # Union[str, float] == Union[float, str] for most fields, so sorting
    # lets a harmless reorder normalize away. A field using
    # union_mode="left_to_right" is order-sensitive (see
    # ``_field_union_mode``), so ``preserve_order`` keeps declaration order
    # there instead.
    return " | ".join(flat if preserve_order else sorted(flat))


def _tokenize_annotation(text: str) -> list[str]:
    tokens: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
            continue
        if char in "[]|,":
            tokens.append(char)
            index += 1
            continue
        if text.startswith("...", index):
            tokens.append("...")
            index += 3
            continue
        if char in "'\"":
            end = text.find(char, index + 1)
            if end == -1:
                raise ValueError("unterminated string literal")
            tokens.append(text[index : end + 1])
            index = end
            if index < length:
                index += 1
            continue
        if char.isidentifier() or char in "._":
            start = index
            index += 1
            while index < length and (text[index].isalnum() or text[index] in "._"):
                index += 1
            tokens.append(text[start:index])
            continue
        raise ValueError(f"unsupported annotation character {char!r}")
    return tokens


class _AnnotationParser:
    def __init__(
        self, tokens: list[str], *, preserve_union_order: bool = False
    ) -> None:
        self.tokens = tokens
        self.index = 0
        self.preserve_union_order = preserve_union_order

    def peek(self) -> str | None:
        if self.index >= len(self.tokens):
            return None
        return self.tokens[self.index]

    def eat(self, expected: str | None = None) -> str:
        token = self.peek()
        if token is None or (expected is not None and token != expected):
            raise ValueError(f"expected {expected!r}, found {token!r}")
        self.index += 1
        return token

    def parse(self) -> str:
        parsed = self.parse_union()
        if self.peek() is not None:
            raise ValueError(f"trailing annotation token {self.peek()!r}")
        return parsed

    def parse_union(self) -> str:
        parts = [self.parse_term()]
        while self.peek() == "|":
            self.eat("|")
            parts.append(self.parse_term())
        return _union_of(parts, preserve_order=self.preserve_union_order)

    def parse_term(self) -> str:
        if self.peek() == "[":
            return self.parse_bracket_list()
        if self.peek() == "...":
            self.eat("...")
            return "..."
        name = _canonicalize_annotation_name(self.eat())
        if self.peek() != "[":
            return name
        self.eat("[")
        args = self.parse_arg_list()
        self.eat("]")
        return self.apply_generic(name, args)

    def parse_arg_list(self) -> list[str]:
        if self.peek() == "]":
            return []
        args = [self.parse_arg()]
        while self.peek() == ",":
            self.eat(",")
            if self.peek() == "]":
                break
            args.append(self.parse_arg())
        return args

    def parse_arg(self) -> str:
        if self.peek() == "[":
            return self.parse_bracket_list()
        return self.parse_union()

    def parse_bracket_list(self) -> str:
        self.eat("[")
        args = self.parse_arg_list()
        self.eat("]")
        return "[" + ", ".join(args) + "]"

    def apply_generic(self, name: str, args: list[str]) -> str:
        if name == "Optional":
            if len(args) != 1:
                raise ValueError("Optional expects one argument")
            return _union_of(
                [args[0], "None"], preserve_order=self.preserve_union_order
            )
        if name == "Union":
            return _union_of(args, preserve_order=self.preserve_union_order)
        # Annotated[str] with no metadata is str. Other metadata, and Annotated
        # of any other type, stays so a real constraint still compares unequal.
        if name == "Annotated" and args == ["str"]:
            return "str"
        if not args:
            return name
        return f"{name}[{', '.join(args)}]"


# inspect.signature sometimes stores a live object instead of a type. Its repr
# includes the process address, which changes on every extract.
_OBJECT_ADDRESS = re.compile(r" at 0x[0-9a-fA-F]+")
# A bare class is stored as str(cls), e.g. "<class 'alpaca.trading.models.Clock'>".
# Unions stringify the same class without that wrapper, so members only match
# after the wrapper is removed. The tokenizer rejects "<".
_CLASS_REPR = re.compile(r"<class '([^']+)'>")
# RawData = Dict[str, Any]. List endpoints annotate the raw branch as
# List[RawData], which normalizes to list[dict[str, Any]]. Dropping either
# means raw_data=True stopped being honored.
_RAW_DATA_ANNOTATION = "dict[str, Any]"
_RAW_DATA_LIST_ANNOTATION = f"list[{_RAW_DATA_ANNOTATION}]"


def _strip_strict_metadata(annotation: str) -> str:
    """Rewrite ``Annotated[str, Strict(strict=True)]`` to ``str``.

    The field dumper stores the marker as ``Strict(strict=True)``, which the
    annotation tokenizer cannot parse. Only strict strings are rewritten, and
    that accepts that strict ``str`` stops coercing ``bytes`` and ``bytearray``.
    ``Strict(strict=False)`` and strict ``int``, ``bool``, ``float``, or
    ``bytes`` stay in the text, so a real tightening is still reported.
    """
    return _STRICT_STR_ANNOTATED.sub("str", annotation)


def _normalize_type_annotation(
    annotation: str, *, preserve_union_order: bool = False
) -> str:
    """Canonical form for equivalent typing spellings.

    Unparseable text falls back to collapsed whitespace so a real change is
    still reported. Object addresses are stripped first, then ``<class '...'>``
    wrappers are unwrapped so a bare class matches that class inside a union.
    A strict string annotation is rewritten to ``str`` before parsing.

    ``preserve_union_order`` keeps declaration order instead of sorting union
    members. Pass it for a field whose ``union_mode="left_to_right"`` makes
    member order observable (see ``_field_union_mode``); every other caller
    should leave it off, since ``Union[str, float] == Union[float, str]``
    otherwise.
    """
    text = _CLASS_REPR.sub(r"\1", _OBJECT_ADDRESS.sub("", " ".join(annotation.split())))
    text = _strip_strict_metadata(text)
    if not text:
        return ""
    try:
        return _AnnotationParser(
            _tokenize_annotation(text), preserve_union_order=preserve_union_order
        ).parse()
    except ValueError:
        return text


def _is_public_callable_id(api_id: str) -> bool:
    return bool(api_id) and not any(part.startswith("_") for part in api_id.split("."))


def _function_index(api: dict) -> dict[str, dict]:
    functions = api.get("functions") or {}
    if isinstance(functions, dict):
        return {
            key: value for key, value in functions.items() if isinstance(value, dict)
        }
    indexed = {}
    for entry in functions:
        if isinstance(entry, dict) and entry.get("id"):
            indexed[entry["id"]] = entry
    return indexed


def _change_return_ids(entry: dict) -> list[str]:
    """Function ids named by one AexPy ``ChangeReturnType`` entry."""
    kind = entry.get("kind") or ""
    message = entry.get("message") or ""
    if kind != "ChangeReturnType" and not message.startswith("Change return type ("):
        return []
    ids: list[str] = []
    for side in ("old", "new"):
        payload = entry.get(side)
        if isinstance(payload, dict) and isinstance(payload.get("id"), str):
            ids.append(payload["id"])
    if message.startswith("Change return type (") and "):" in message:
        ids.append(message.split("(", 1)[1].split("):", 1)[0])
    return ids


def _reported_return_type_ids(entries: list[dict]) -> set[str]:
    """Function ids whose return type AexPy already resolved and diffed."""
    reported: set[str] = set()
    for entry in entries:
        reported.update(_change_return_ids(entry))
    return reported


def _aexpy_compatible_return_ids(entries: list[dict]) -> set[str]:
    """ChangeReturnType ids AexPy explicitly ranked compatible (rank 0).

    A missing rank is not compatible: the annotation check then stays out of
    the way, which is what an entry without a rank used to mean. An id that
    also appears in a rank above 0 is already failing the build.
    """
    grouped: dict[str, list[dict]] = {}
    for entry in entries:
        for api_id in _change_return_ids(entry):
            grouped.setdefault(api_id, []).append(entry)
    return {
        api_id
        for api_id, group in grouped.items()
        if group and all("rank" in entry and _rank_value(entry) == 0 for entry in group)
    }


def _drops_raw_data(old_members: set[str], new_members: set[str]) -> bool:
    """True when a removed union member is ``RawData`` or ``List[RawData]``."""
    removed = old_members - new_members
    return bool(removed.intersection({_RAW_DATA_ANNOTATION, _RAW_DATA_LIST_ANNOTATION}))


def _class_ancestry(api: dict) -> dict[str, set[str]]:
    """Map each extracted class id to its AexPy MRO ids (itself included)."""
    classes = api.get("classes") or {}
    entries = classes.values() if isinstance(classes, dict) else classes
    ancestry: dict[str, set[str]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        mros = entry.get("mros") or []
        ancestry[entry["id"]] = {entry["id"], *(m for m in mros if isinstance(m, str))}
    return ancestry


def _split_generic(member: str) -> tuple[str, list[str]] | None:
    """``list[a.B]`` -> ``("list", ["a.B"])``; ``None`` for a non-generic member."""
    bracket = member.find("[")
    if bracket <= 0 or not member.endswith("]"):
        return None
    return member[:bracket], _split_top_level(member[bracket + 1 : -1], ",")


def _annotation_drops_raw_data(new: str, old: str) -> bool:
    """True when ``new`` removes a ``RawData`` or ``List[RawData]`` ``old`` had.

    Checked at every union, including inside a generic argument, so a resolved
    return AexPy ranked compatible still fails when ``raw_data=True`` stopped
    being honored. Members sharing a generic origin (e.g. two ``list[...]``
    arms) are merged position-wise rather than matched one-to-one, so a group
    with more than one member on either side still catches a dropped
    ``RawData`` branch instead of being skipped outright. This is not the
    full narrowing check, which would also reject callable-parameter changes
    AexPy correctly accepts.
    """
    old_members = _split_top_level_union(old)
    new_members = _split_top_level_union(new)
    if _drops_raw_data(set(old_members), set(new_members)):
        return True
    old_by_origin: dict[str, list[tuple[str, list[str]]]] = {}
    new_by_origin: dict[str, list[tuple[str, list[str]]]] = {}
    for member in old_members:
        generic = _split_generic(member)
        if generic is not None:
            old_by_origin.setdefault(generic[0], []).append(generic)
    for member in new_members:
        generic = _split_generic(member)
        if generic is None:
            continue
        origin, args = generic
        new_by_origin.setdefault(origin, []).append(generic)
        # Compare only yielded values against older Iterator and Iterable arms.
        if origin == "collections.abc.Generator" and len(args) == 3:
            origin, args = "collections.abc.Iterator", args[:1]
            new_by_origin.setdefault(origin, []).append((origin, args))
        if origin == "collections.abc.Iterator" and len(args) == 1:
            iterable = "collections.abc.Iterable"
            new_by_origin.setdefault(iterable, []).append((iterable, args))
    for origin, old_group in old_by_origin.items():
        new_group = new_by_origin.get(origin)
        if new_group and _generic_group_drops_raw_data(new_group, old_group):
            return True
    return False


def _generic_group_drops_raw_data(
    new_group: list[tuple[str, list[str]]], old_group: list[tuple[str, list[str]]]
) -> bool:
    """True when a shared-origin member group loses a ``RawData`` branch.

    ``list[Model | dict[str, Any]] | list[int]`` narrowing to
    ``list[Model] | list[int]`` puts two members in the ``list`` group on
    each side, so no single old/new pair lines up one-to-one. Merging each
    argument position across the whole group -- instead of requiring exactly
    one member per side -- still finds the dropped ``dict[str, Any]`` arm:
    position 0 becomes ``Model | dict[str, Any] | int`` on the old side and
    ``Model | int`` on the new side, and that union lost ``dict[str, Any]``.
    Groups whose members disagree on arity (e.g. mixed-length ``tuple``
    members sharing the ``tuple`` origin) are left alone; merging positions
    there would pair unrelated arguments.
    """
    arity = len(old_group[0][1])
    if any(len(args) != arity for _, args in old_group) or any(
        len(args) != arity for _, args in new_group
    ):
        return False
    for position in range(arity):
        old_arg = _union_of([args[position] for _, args in old_group])
        new_arg = _union_of([args[position] for _, args in new_group])
        if _annotation_drops_raw_data(new_arg, old_arg):
            return True
    return False


# Generics whose arguments only flow out to a caller reading an SDK result,
# so ``list[Sub]`` narrows ``list[Base]``. Mutable containers are invariant to
# a type checker, but callers read these results rather than writing base
# instances back. Callable parameters and Generator/Coroutine send types flow
# in (contravariant), so anything not listed needs an exact match.
# ``dict`` and ``Mapping`` are included for their values only. Their keys are
# invariant: callers look values up with ``result[key]``, and a narrower key
# rejects keys the old return type accepted. See ``_MAPPING_GENERICS``.
_COVARIANT_GENERICS = frozenset(
    {
        "list",
        "tuple",
        "set",
        "frozenset",
        "dict",
        "type",
        "collections.abc.Iterable",
        "collections.abc.Iterator",
        "collections.abc.Sequence",
        "collections.abc.Mapping",
        "collections.abc.AsyncIterable",
        "collections.abc.AsyncIterator",
        "collections.abc.Awaitable",
    }
)
# Key parameter is invariant; the value parameter may narrow.
# ``MutableMapping`` is not in ``_COVARIANT_GENERICS``, so the annotation
# fallback already rejects every change to it. AexPy still compares its
# arguments covariantly when mypy resolves the return, so the veto below
# includes it.
_MAPPING_GENERICS = frozenset({"dict", "collections.abc.Mapping"})
_INVARIANT_KEY_GENERICS = _MAPPING_GENERICS | {"collections.abc.MutableMapping"}
# A top-level ``Any`` or ``object`` return accepts any narrower type. Only the
# top level: inside ``dict[str, Any]`` that would hide a RawData change.
_TOP_TYPES = frozenset({"Any", "object"})


def _mapping_key_differs(new_args: list[str], old_args: list[str]) -> bool:
    """Mapping keys are invariant: ``result[old_key]`` must still type-check."""
    return len(new_args) != 2 or new_args[0] != old_args[0]


def _is_subtype(new: str, old: str, ancestry: dict[str, set[str]]) -> bool:
    """True when every value of normalized type ``new`` is also an ``old``.

    Classes follow the new wheel's MRO. Arguments of ``_COVARIANT_GENERICS``
    are compared covariantly, except mapping keys, which must match exactly.
    Any other generic needs an exact match.
    """
    if new == old:
        return True
    new_generic = _split_generic(new)
    old_generic = _split_generic(old)
    if (
        new_generic is not None
        and new_generic[0] == "collections.abc.Generator"
        and len(new_generic[1]) == 3
    ):
        # Iterating a generator exposes its yield type, independent of send and return.
        if old == "collections.abc.Iterator":
            return True
        if (
            old_generic is not None
            and old_generic[0] == "collections.abc.Iterator"
            and len(old_generic[1]) == 1
        ):
            old_yield = old_generic[1][0]
            return old_yield == "Any" or _union_narrows(
                new_generic[1][0], old_yield, ancestry
            )
    if new_generic is None and old_generic is None:
        return old in ancestry.get(new, ())
    if new_generic is None or old_generic is None:
        return False
    (new_origin, new_args), (old_origin, old_args) = new_generic, old_generic
    if (
        new_origin != old_origin
        or new_origin not in _COVARIANT_GENERICS
        or len(new_args) != len(old_args)
    ):
        return False
    if new_origin in _MAPPING_GENERICS:
        if _mapping_key_differs(new_args, old_args):
            return False
        return _union_narrows(new_args[1], old_args[1], ancestry)
    return all(
        _union_narrows(new_arg, old_arg, ancestry)
        for new_arg, old_arg in zip(new_args, old_args)
    )


def _union_narrows(new: str, old: str, ancestry: dict[str, set[str]]) -> bool:
    """True when ``new`` narrows ``old`` without dropping a RawData branch.

    The RawData guard applies at every union level, so dropping the raw branch
    inside a generic (``Iterator[List[RawData] | List[Model]]`` ->
    ``Iterator[List[Model]]``) is not a narrowing either.
    """
    old_members = _split_top_level_union(old)
    new_members = _split_top_level_union(new)
    if _drops_raw_data(set(old_members), set(new_members)):
        return False
    return all(
        any(_is_subtype(member, old_member, ancestry) for old_member in old_members)
        for member in new_members
    )


def _bracket_items(text: str) -> list[str] | None:
    """``[int, str]`` -> ``["int", "str"]``; None when ``text`` is not a list."""
    if len(text) < 2 or not text.startswith("[") or not text.endswith("]"):
        return None
    inner = text[1:-1].strip()
    if not inner:
        return []
    return _split_top_level(inner, ",")


def _key_relation(new: str, old: str, ancestry: dict[str, set[str]]) -> str:
    """How ``new`` relates to ``old`` for mapping-key invariance.

    ``ok``: same keys along the shared generic spine, including subclass values.
    ``break``: a ``dict`` / ``Mapping`` / ``MutableMapping`` key differs.
    ``unrelated``: no shared spine, so this pair cannot explain a union arm.

    AexPy 0.4.3 compares every generic argument covariantly, including these
    keys. This walk only looks for that disagreement. Callable parameter
    widening and other caller-safe changes stay ``ok`` or ``unrelated``.

    An ``old`` branch of ``Any``/``object`` matches here at any depth, not
    just the top level like ``_TOP_TYPES`` elsewhere: a mapping value typed
    ``object`` already accepted anything, so no key disagreement can hide
    behind it. The RawData veto this skips for the overall annotation is
    checked separately by ``_annotation_drops_raw_data``.
    """
    if new == old or old in ancestry.get(new, ()):
        return "ok"
    if old in _TOP_TYPES:
        return "ok"
    new_params = _bracket_items(new)
    old_params = _bracket_items(old)
    if new_params is not None or old_params is not None:
        if (
            new_params is None
            or old_params is None
            or len(new_params) != len(old_params)
        ):
            return "unrelated"
        relations = [
            _key_relation(item, other, ancestry)
            for item, other in zip(new_params, old_params)
        ]
        if any(relation == "break" for relation in relations):
            return "break"
        if "unrelated" in relations:
            return "unrelated"
        return "ok"
    new_members = _split_top_level_union(new)
    old_members = _split_top_level_union(old)
    if len(new_members) != 1 or len(old_members) != 1:
        saw_break = False
        saw_unrelated = False
        for new_member in new_members:
            relations = [
                _key_relation(new_member, old_member, ancestry)
                for old_member in old_members
            ]
            if "ok" in relations:
                continue
            if "break" in relations:
                saw_break = True
            else:
                saw_unrelated = True
        if saw_break:
            return "break"
        return "unrelated" if saw_unrelated else "ok"
    new_generic = _split_generic(new)
    old_generic = _split_generic(old)
    if (
        new_generic is None
        or old_generic is None
        or new_generic[0] != old_generic[0]
        or len(new_generic[1]) != len(old_generic[1])
    ):
        return "unrelated"
    origin, new_args = new_generic
    old_args = old_generic[1]
    if origin in _INVARIANT_KEY_GENERICS:
        if _mapping_key_differs(new_args, old_args):
            return "break"
        return _key_relation(new_args[1], old_args[1], ancestry)
    relations = [
        _key_relation(arg, other, ancestry) for arg, other in zip(new_args, old_args)
    ]
    if any(relation == "break" for relation in relations):
        return "break"
    # Sharing an outer container does not make unrelated arguments a valid
    # union match: list[int] cannot explain list[Mapping[Sub, str]].
    if "unrelated" in relations:
        return "unrelated"
    return "ok"


def _mapping_key_breaks(new: str, old: str, ancestry: dict[str, set[str]]) -> bool:
    """True when a mapping key changed inside an otherwise compatible return."""
    return _key_relation(new, old, ancestry) == "break"


def _compare_return_annotations(
    old_api: dict,
    new_api: dict,
    already_reported: set[str] | None = None,
    aexpy_compatible: set[str] | None = None,
    moved: dict[str, str] | None = None,
) -> tuple[Findings, Findings]:
    """Return ``(breaking, compatible)`` public return-annotation changes.

    ``moved`` is the verified old -> new defining-path map from
    ``_moved_targets``. Moved class paths in the old annotation are renamed
    before comparing, so a compatible model move is not a return-type change.

    AexPy only emits ``ChangeReturnType`` when mypy filled ``returnType`` on
    both sides. Unions that include ``dict[str, Any]`` stay null, so the
    stored ``returnAnnotation`` is compared here. Adding an annotation where
    the baseline had none is left alone. Spellings that normalize to the same
    type are not changes.

    A resolved change AexPy ranked breaking is left to AexPy. A resolved
    change it ranked compatible is left alone too, except for two vetoes:
    a mapping key changed (AexPy 0.4.3 compares that key covariantly, and
    ``result[old_key]`` then fails to type-check), or a ``RawData`` /
    ``List[RawData]`` member was dropped, including inside a generic. The full
    annotation check is not re-run for those ids. That check rejects
    callable-parameter changes AexPy correctly treats as compatible.

    A narrower return is compatible for callers: AexPy 0.4.3 ranks that
    covariance ``Compatible`` in ``ChangeReturnType``. Those are reported as
    compatible and do not fail the check. Narrower means every new union member
    is an old member or a subclass of one, also inside covariant generic
    arguments (``list[Account]`` -> ``list[AccountExtended]``), or the old
    return was a top-level ``Any``/``object``. ``dict`` and ``Mapping`` keys
    are compared exactly (``Mapping[Base, V]`` -> ``Mapping[Sub, V]`` is
    breaking); only their values may narrow. Dropping ``dict[str, Any]``
    (``RawData``) or ``list[dict[str, Any]]`` (``List[RawData]``) stays
    breaking at any nesting level (``Iterator[List[RawData] | ...]``), because
    in this SDK it means ``raw_data=True`` stopped being honored.

    A ``None`` return that gains a value is also compatible. Type checkers
    reject using the result of a ``None`` return, so callers could only
    discard it.
    """
    reported = already_reported or set()
    compatible_resolved = reported & (aexpy_compatible or set())
    ancestry = _class_ancestry(new_api)
    old_functions = _function_index(old_api)
    new_functions = _function_index(new_api)
    breaking: dict[str, list[str]] = {}
    compatible: dict[str, list[str]] = {}

    for api_id in sorted(set(old_functions) & set(new_functions)):
        if not _is_public_callable_id(api_id):
            continue
        # Rank > 0 is already failing. Rank 0 still needs the vetoes below.
        if api_id in reported and api_id not in compatible_resolved:
            continue
        old_entry = old_functions[api_id]
        new_entry = new_functions[api_id]
        if old_entry.get("private") or new_entry.get("private"):
            continue
        old_annotation = old_entry.get("returnAnnotation") or ""
        if not str(old_annotation).strip():
            continue
        new_annotation = new_entry.get("returnAnnotation") or ""
        if moved:
            old_annotation = _rewrite_moved(str(old_annotation), moved)
        old_normalized = _normalize_type_annotation(str(old_annotation))
        new_normalized = _normalize_type_annotation(str(new_annotation))
        if api_id in compatible_resolved:
            if old_normalized == new_normalized:
                continue
            short_name = api_id.rsplit(".", 1)[-1]
            if _annotation_drops_raw_data(new_normalized, old_normalized):
                message = (
                    f"{short_name} return type dropped RawData: "
                    f"{old_normalized} -> {new_normalized}"
                )
                breaking.setdefault(message, []).append(api_id)
            elif _mapping_key_breaks(new_normalized, old_normalized, ancestry):
                message = (
                    f"{short_name} return type changed a mapping key: "
                    f"{old_normalized} -> {new_normalized}"
                )
                breaking.setdefault(message, []).append(api_id)
            continue
        if old_normalized == new_normalized:
            continue
        old_members = set(_split_top_level_union(old_normalized))
        new_members = set(_split_top_level_union(new_normalized))
        # Same members in an order the parser could not canonicalize.
        if new_members and new_members == old_members:
            continue
        short_name = api_id.rsplit(".", 1)[-1]
        if old_normalized == "None" and new_members:
            message = (
                f"{short_name} return type gained a value: "
                f"{old_normalized} -> {new_normalized}"
            )
            compatible.setdefault(message, []).append(api_id)
            continue
        # An empty new annotation is not a narrowing: the return became untyped.
        if (
            new_members
            and (
                old_members & _TOP_TYPES
                or _union_narrows(new_normalized, old_normalized, ancestry)
            )
            and not _annotation_drops_raw_data(new_normalized, old_normalized)
        ):
            message = (
                f"{short_name} return type narrowed: "
                f"{old_normalized} -> {new_normalized}"
            )
            compatible.setdefault(message, []).append(api_id)
            continue
        shown_new = new_normalized or "<unannotated>"
        message = f"{short_name} return type changed: {old_normalized} -> {shown_new}"
        breaking.setdefault(message, []).append(api_id)

    return _sorted_findings(breaking), _sorted_findings(compatible)


_VARIADIC_KINDS = frozenset({"VAR_POSITIONAL", "VAR_KEYWORD"})
# A parameter may be passed in more ways than before, never fewer.
_WIDENED_KINDS = frozenset(
    {
        ("KEYWORD_ONLY", "POSITIONAL_OR_KEYWORD"),
        ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"),
    }
)


def _stub_accepts_baseline_call(
    stub_params: dict, old_params: dict, *, all_calls: bool = True
) -> bool:
    """True when an overload stub matches a call that was valid on the baseline.

    A baseline call can pass any parameter the old signature had, in the way it
    had them, and nothing else. So the stub must keep accepting each of those
    parameters and must not require one the baseline did not require (neither a
    new parameter nor a formerly optional one, since existing calls may omit
    it). This is the test a type checker applies when it picks the first
    matching overload.

    With ``all_calls=False`` the stub only has to match *some* baseline call:
    a formerly optional parameter that the stub now requires is tolerated,
    because calls supplying it still select this stub. Calls omitting it fall
    through to a later overload.
    """
    takes_any_keyword = any(
        param.get("kind") == "VAR_KEYWORD" for param in stub_params.values()
    )
    for name, old in old_params.items():
        old_kind = old.get("kind")
        if old_kind in _VARIADIC_KINDS:
            continue
        new = stub_params.get(name)
        if new is None:
            if takes_any_keyword and old_kind == "KEYWORD_ONLY":
                continue
            return False
        new_kind = new.get("kind")
        if new_kind != old_kind and (old_kind, new_kind) not in _WIDENED_KINDS:
            return False
        # A call omitting an optional baseline parameter cannot match a stub
        # that now requires it; it falls through to a later overload.
        if all_calls and new.get("required") and not old.get("required"):
            return False
    return not any(
        param.get("required") and name not in old_params
        for name, param in stub_params.items()
    )


def _param_type_covers(stub_annotation: str | None, old_annotation: str | None) -> bool:
    """True when a stub parameter accepts every value the baseline one did.

    An unannotated or ``Any`` stub parameter accepts anything. Otherwise each
    baseline union member must appear in the stub's union. Anything not provably
    covered (``Literal[True]`` for ``bool``, a subclass for its base) is not.
    """
    stub_text = _normalize_type_annotation(stub_annotation or "")
    if not stub_text or stub_text in _TOP_TYPES:
        return True
    old_text = _normalize_type_annotation(old_annotation or "")
    if not old_text:
        return False
    return set(_split_top_level_union(old_text)) <= set(
        _split_top_level_union(stub_text)
    )


# Builtin scalar/container heads that no value can belong to two of, except for
# the pairs in ``_OVERLAPPING_BUILTINS`` (``bool`` is an ``int``; ``int`` is
# accepted where ``float``/``complex`` is annotated).
_DISJOINT_BUILTINS = frozenset(
    {
        "int",
        "str",
        "bytes",
        "float",
        "complex",
        "bool",
        "None",
        "list",
        "dict",
        "set",
        "frozenset",
        "tuple",
    }
)
_OVERLAPPING_BUILTINS = frozenset(
    frozenset(pair)
    for pair in (
        ("bool", "int"),
        ("bool", "float"),
        ("bool", "complex"),
        ("int", "float"),
        ("int", "complex"),
        ("float", "complex"),
    )
)


def _type_head(member: str) -> str:
    return member.split("[", 1)[0].strip().lower() if member else ""


def _members_provably_disjoint(stub_member: str, old_member: str) -> bool:
    stub_head = _type_head(stub_member)
    old_head = _type_head(old_member)
    if stub_head not in _DISJOINT_BUILTINS or old_head not in _DISJOINT_BUILTINS:
        return False
    if stub_head == old_head:
        return False
    return frozenset((stub_head, old_head)) not in _OVERLAPPING_BUILTINS


def _param_types_disjoint(
    stub_annotation: str | None, old_annotation: str | None
) -> bool:
    """True when no baseline value can match the stub parameter's type.

    Conservative: only reports disjointness between builtin scalar/container
    types (``int`` vs ``str``). Unknown, ``Any``, class or ``Literal`` types are
    treated as possibly overlapping.
    """
    stub_text = _normalize_type_annotation(stub_annotation or "")
    old_text = _normalize_type_annotation(old_annotation or "")
    if not stub_text or not old_text:
        return False
    if stub_text in _TOP_TYPES or old_text in _TOP_TYPES:
        return False
    stub_members = _split_top_level_union(stub_text)
    old_members = _split_top_level_union(old_text)
    return all(
        _members_provably_disjoint(stub_member, old_member)
        for stub_member in stub_members
        for old_member in old_members
    )


def _stub_may_match_baseline_inputs(stub_params: dict, old_params: dict) -> bool:
    """False when some argument that must be supplied cannot match the stub.

    Such a stub is never picked for a baseline-shaped call, so its return type
    must not be added to the union existing callers see. A parameter that both
    signatures let callers omit does not count: a call without it still matches
    the stub, so the stub's return stays in play for those calls.
    """
    for name, old in old_params.items():
        if old.get("kind") in _VARIADIC_KINDS:
            continue
        new = stub_params.get(name)
        if new is None:
            continue
        if not old.get("required") and not new.get("required"):
            continue
        if _param_types_disjoint(new.get("annotation"), old.get("annotation")):
            return False
    return True


def _stub_covers_baseline_inputs(stub_params: dict, old_params: dict) -> bool:
    """True when every baseline parameter type is accepted by the stub."""
    for name, old in old_params.items():
        if old.get("kind") in _VARIADIC_KINDS:
            continue
        new = stub_params.get(name)
        if new is None:
            # Absorbed by ``**kwargs``; its type is not tracked per name.
            continue
        if not _param_type_covers(new.get("annotation"), old.get("annotation")):
            return False
    return True


def _baseline_overload_return(old_entry: dict, new_entry: dict) -> str | None:
    """Return annotation baseline-shaped calls get from the new overloads.

    Stubs are walked in order, as a type checker does. A stub whose parameter
    types accept every old input settles the remaining calls and ends the walk.
    A stub that only accepts some old inputs (``Literal[True]`` where the
    baseline took ``bool``) settles just those, and the walk continues. The
    result is the union of the returns met on the way, so a narrower early
    stub cannot hide a wider fallback or the other way round.

    ``None`` when the new callable has no overloads, no stub accepts a baseline
    call, or no stub accepts all of the old inputs (some would match nothing).
    """
    old_params = old_entry.get("params")
    if not isinstance(old_params, dict):
        return None
    returns: list[str] = []
    for stub in new_entry.get("overloads") or []:
        stub_params = stub.get("params") or {}
        # A stub requiring a formerly optional parameter still catches the
        # calls that supply it, so its return counts; it just cannot end the
        # walk because calls omitting that parameter fall through.
        if not _stub_accepts_baseline_call(stub_params, old_params, all_calls=False):
            continue
        # A stub whose parameter types match no baseline input is never
        # selected by an existing call, so its return does not count.
        if not _stub_may_match_baseline_inputs(stub_params, old_params):
            continue
        stub_return = stub.get("return")
        if not stub_return:
            return None
        returns.append(stub_return)
        if _stub_accepts_baseline_call(
            stub_params, old_params
        ) and _stub_covers_baseline_inputs(stub_params, old_params):
            if len(returns) == 1:
                return returns[0]
            return _union_of([_normalize_type_annotation(r) for r in returns])
    return None


def _apply_overload_contracts(
    breaking: Findings, old_snapshot: dict, new_snapshot: dict
) -> tuple[Findings, Findings]:
    """Split return-type breakings into ``(still breaking, kept by @overload)``.

    ``@overload`` stubs exist only for type checkers; at runtime the module keeps
    just the implementation, so AexPy and ``returnAnnotation`` only see its
    (usually wider) return type. The snapshot records the stubs with their
    parameter types, and the stubs a baseline-shaped call would match, up to the
    first one that accepts every old input, decide what existing callers are
    told. When that is the baseline return type, existing call sites type-check
    as before and the wider implementation annotation is not a break for them.

    This is deliberately conservative: only an identical return type (up to
    spelling and union order) is accepted. Anything else stays reported.
    """
    old_callables = old_snapshot.get("callables") or {}
    new_callables = new_snapshot.get("callables") or {}
    still_breaking: dict[str, list[str]] = {}
    kept: dict[str, list[str]] = {}
    for message, api_ids in breaking:
        for api_id in api_ids:
            kept_message = _overload_kept_message(api_id, old_callables, new_callables)
            if kept_message:
                kept.setdefault(kept_message, []).append(api_id)
            else:
                still_breaking.setdefault(message, []).append(api_id)
    return _sorted_findings(still_breaking), _sorted_findings(kept)


def _overload_kept_message(
    api_id: str, old_callables: dict, new_callables: dict
) -> str | None:
    """Message when ``@overload`` keeps the baseline return for existing calls."""
    old_entry = old_callables.get(api_id)
    new_entry = new_callables.get(api_id)
    old_return = (old_entry or {}).get("return")
    effective = (
        _baseline_overload_return(old_entry, new_entry)
        if old_entry and new_entry
        else None
    )
    if not (
        old_return
        and effective
        and _normalize_type_annotation(effective)
        == _normalize_type_annotation(old_return)
    ):
        return None
    short_name = api_id.rsplit(".", 1)[-1]
    return (
        f"{short_name} return type kept for existing calls by "
        f"@overload: {_normalize_type_annotation(old_return)}"
    )


def _apply_overload_contracts_to_entries(
    entries: list[dict], old_snapshot: dict, new_snapshot: dict
) -> tuple[list[dict], Findings]:
    """Drop AexPy breaking ``ChangeReturnType`` entries kept by ``@overload``.

    Same test as ``_apply_overload_contracts``, applied to AexPy's own return
    findings so a compatible widening of the implementation return does not
    fail the build. Returns ``(remaining entries, kept findings)``. An entry is
    only dropped when it names ids and every one of them is kept.
    """
    old_callables = old_snapshot.get("callables") or {}
    new_callables = new_snapshot.get("callables") or {}
    remaining: list[dict] = []
    kept: dict[str, list[str]] = {}
    for entry in entries:
        api_ids = sorted(set(_change_return_ids(entry)))
        messages = [
            _overload_kept_message(api_id, old_callables, new_callables)
            for api_id in api_ids
        ]
        if api_ids and _effective_rank(entry) > 0 and all(messages):
            for api_id, message in zip(api_ids, messages):
                kept.setdefault(message, []).append(api_id)
        else:
            remaining.append(entry)
    return remaining, _sorted_findings(kept)


def _rank_value(entry: dict) -> int:
    rank = entry.get("rank", 0)
    if isinstance(rank, dict):
        rank = rank.get("rank", 0)
    try:
        return int(rank)
    except (TypeError, ValueError):
        return 0


def _entry_api_ids(entry: dict) -> list[str]:
    ids = []
    for side in ("old", "new"):
        payload = entry.get(side)
        if isinstance(payload, dict) and isinstance(payload.get("id"), str):
            ids.append(payload["id"])
    return ids


def _is_private_entry(entry: dict) -> bool:
    """True when AexPy reported a change to a module-private (``_x``) API.

    AexPy extracts underscore-prefixed callables too; they are not public API,
    so a change to one cannot break a caller.
    """
    ids = _entry_api_ids(entry)
    return bool(ids) and all(
        any(
            part.startswith("_") and not (part.startswith("__") and part.endswith("__"))
            for part in api_id.split(".")
        )
        for api_id in ids
    )


def _is_caller_compatible(entry: dict) -> bool:
    return entry.get("kind") in CALLER_COMPATIBLE_KINDS and _rank_value(entry) > 0


# AexPy "Remove attribute/function (parent): name." The name is not qualified.
_REMOVE_MEMBER = re.compile(r"^Remove (?:attribute|function) \(([^)]+)\): ([^.]+)\.$")
_PARAMETER_TYPE_CHANGE = re.compile(
    r"^Change parameter type \([^)]+\): [^:]+: (.*) => (.*)$"
)
_RETURN_TYPE_CHANGE = re.compile(r"^Change return type \([^)]+\): (.*) => (.*)$")


def _removed_member(entry: dict) -> tuple[str, str] | None:
    """``(parent id, member name)`` for an AexPy remove-attribute/function entry."""
    message = entry.get("message") or ""
    match = _REMOVE_MEMBER.match(message)
    if match is None:
        return None
    return match.group(1), match.group(2)


def _is_annotate_entry(entry: dict) -> bool:
    """True for a change to the Python 3.14 ``__annotate__`` helper.

    A class that declares annotations grows this function; a subclass that only
    adds a method does not. Callers do not use it.
    """
    removed = _removed_member(entry)
    if removed is not None and removed[1] == "__annotate__":
        return True
    return any(api_id.endswith(".__annotate__") for api_id in _entry_api_ids(entry))


def _enum_member_value(snapshot: dict, class_id: str, name: str) -> str | None:
    """Value of ``name`` on the enum whose public path or defining target is ``class_id``."""
    for path, entry in (snapshot.get("enums") or {}).items():
        if path != class_id and entry.get("target") != class_id:
            continue
        members = entry.get("members") or {}
        if name in members:
            return members[name]
    return None


def _was_enum_alias(snapshot: dict, class_id: str, name: str) -> bool:
    """True when ``name`` is recorded as an alias on the enum ``class_id``.

    A snapshot taken before aliases were recorded has no ``aliases`` key, so
    nothing counts as an alias there and the removal stays breaking.
    """
    for path, entry in (snapshot.get("enums") or {}).items():
        if path != class_id and entry.get("target") != class_id:
            continue
        if name in (entry.get("aliases") or {}):
            return True
    return False


def _same_enum_member(
    old_snapshot: dict, new_snapshot: dict, class_id: str, name: str
) -> bool:
    """True when the baseline already had ``name`` as an alias, still at the same value.

    A member that was canonical in the baseline and is an alias now is not
    accepted: ``.name``, ``str()`` and iteration return the other member after
    the demotion, so AexPy's removal report is right.
    """
    if not _was_enum_alias(old_snapshot, class_id, name):
        return False
    old_value = _enum_member_value(old_snapshot, class_id, name)
    new_value = _enum_member_value(new_snapshot, class_id, name)
    return old_value is not None and old_value == new_value


def _type_change_is_only_a_move(message: str, moved: dict[str, str]) -> bool:
    """True when an AexPy parameter or return change is only a moved class path."""
    if not moved:
        return False
    match = _PARAMETER_TYPE_CHANGE.match(message) or _RETURN_TYPE_CHANGE.match(message)
    if match is None:
        return False
    old_type, new_type = match.group(1), match.group(2)
    return old_type != new_type and _rewrite_moved(old_type, moved) == new_type


def _alias_change_is_only_a_relocation(entry: dict, old: dict, new: dict) -> bool:
    """Recognize a callable whose public module points at its relocated source."""
    if entry.get("kind") != "ChangeAlias":
        return False
    owner = (entry.get("old") or {}).get("id")
    name = (entry.get("data") or {}).get("name")
    if not owner or not name or owner != (entry.get("new") or {}).get("id"):
        return False
    path = f"{owner}.{name}"
    before = old.get("callable_aliases", {}).get(path)
    after = new.get("callable_aliases", {}).get(path)
    if before is None or after is None or before["module"] == after["module"]:
        return False

    # A stable public module can point to a new implementation source even
    # after the old private module is removed.
    change = entry["data"]
    new_sources = new.get("module_sources", {})
    return (
        change.get("old") == f"{before['module']}.{before['qualname']}"
        and change.get("new") == f"{after['module']}.{after['qualname']}"
        and before["qualname"] == after["qualname"]
        and before["binding"] == after["binding"]
        and before["signature"] == after["signature"]
        and any(
            source == before["source"]
            and new_sources.get(module) == after["source"]
            and all(not part.startswith("_") for part in module.split("."))
            for module, source in old.get("module_sources", {}).items()
        )
    )


def _is_shared_model_metaclass_removal(entry: dict, old: dict, new: dict) -> bool:
    data = entry.get("data") or {}
    if (
        entry.get("kind") != "RemoveAlias"
        or data.get("name") != "__class__"
        or data.get("target") != _SHARED_MODEL_METACLASS
    ):
        return False
    path = (entry.get("old") or {}).get("id")
    if not path or path != (entry.get("new") or {}).get("id"):
        return False
    before = old.get("models", {}).get(path, {})
    after = new.get("models", {}).get(path, {})
    return before.get("target") == path and _restores_default_model_metaclass(
        before, after
    )


def _mark_sdk_compatible_aexpy_entries(
    entries: list[dict], old_snapshot: dict, new_snapshot: dict
) -> list[dict]:
    """Copy entries, flagging AexPy false positives the snapshot already accepts.

    An enum attribute AexPy reports removed is still there when the baseline
    already had it as an alias and ``__members__`` has it at the same value
    (``dir()`` hides aliases). A canonical member demoted to an alias stays
    breaking. A parameter or return type that differs only by a defining
    module ``_moved_targets`` recorded is the same class, re-exported.
    Unknown alias changes stay unknown unless both runtime snapshots verify
    the callable and a stable public module tracks its source relocation.
    The retired shared-model metaclass alias is compatible when the runtime
    model still resolves at the same path with Pydantic's default metaclass.
    """
    moved = _moved_targets(old_snapshot, new_snapshot)
    marked: list[dict] = []
    for entry in entries:
        if _rank_value(entry) <= 0:
            if _rank_value(entry) < 0 and _alias_change_is_only_a_relocation(
                entry, old_snapshot, new_snapshot
            ):
                entry = {**entry, "_sdk_compatible": True}
            marked.append(entry)
            continue
        compatible = False
        removed = _removed_member(entry)
        if removed is not None and _same_enum_member(
            old_snapshot, new_snapshot, removed[0], removed[1]
        ):
            compatible = True
        elif _type_change_is_only_a_move(entry.get("message") or "", moved):
            compatible = True
        elif _is_shared_model_metaclass_removal(entry, old_snapshot, new_snapshot):
            compatible = True
        if compatible:
            entry = {**entry, "_sdk_compatible": True}
        marked.append(entry)
    return marked


def _effective_rank(entry: dict) -> int:
    if _is_private_entry(entry) or entry.get("_sdk_compatible"):
        return 0
    rank = _rank_value(entry)
    if rank > 0 and _is_annotate_entry(entry):
        return 0
    return 0 if _is_caller_compatible(entry) else rank


def _change_entries(changes_json: Path | list[dict]) -> list[dict]:
    """Entries of a changes file, or an already-loaded (filtered) entry list."""
    if isinstance(changes_json, list):
        return changes_json
    payload = json.loads(changes_json.read_text())
    entries = payload.get("entries", {})
    if isinstance(entries, dict):
        return list(entries.values())
    return list(entries)


def _summarize_changes(changes_json: Path | list[dict]) -> tuple[int, int, int]:
    """Return (breaking, compatible, unknown) counts using AexPy ranks."""
    breaking = compatible = unknown = 0
    for entry in _change_entries(changes_json):
        rank = _effective_rank(entry)
        if rank > 0:
            breaking += 1
        elif rank == 0:
            compatible += 1
        else:
            unknown += 1
    return breaking, compatible, unknown


def _entry_message(entry: dict) -> str:
    for key in ("message", "msg", "kind", "id"):
        value = entry.get(key)
        if isinstance(value, str) and value:
            return value
    return json.dumps(entry, sort_keys=True)


def _top_breaking_entries(
    changes_json: Path | list[dict], *, limit: int | None = TOP_BREAKING_LIMIT
) -> list[dict]:
    breaking = [
        {"rank": _rank_value(entry), "message": _entry_message(entry)}
        for entry in _change_entries(changes_json)
        if _effective_rank(entry) > 0
    ]
    breaking.sort(key=lambda item: (-item["rank"], item["message"]))
    if limit is None:
        return breaking
    return breaking[:limit]


def _caller_compatible_entries(changes_json: Path | list[dict]) -> list[dict]:
    """AexPy findings reclassified as compatible, for the verbose report."""
    entries = [
        {"rank": _rank_value(entry), "message": _entry_message(entry)}
        for entry in _change_entries(changes_json)
        if _is_caller_compatible(entry)
        or entry.get("_sdk_compatible")
        or (_is_annotate_entry(entry) and _rank_value(entry) > 0)
    ]
    entries.sort(key=lambda item: item["message"])
    return entries


def _unknown_entries(changes_json: Path | list[dict]) -> list[dict]:
    unknown = [
        {"rank": _rank_value(entry), "message": _entry_message(entry)}
        for entry in _change_entries(changes_json)
        if _rank_value(entry) < 0 and not entry.get("_sdk_compatible")
    ]
    unknown.sort(key=lambda item: (item["rank"], item["message"]))
    return unknown


def _print_findings(title: str, findings: Findings) -> None:
    if not findings:
        return
    print(f"{title} ({len(findings)}):", flush=True)
    for message, paths in findings:
        print(f"  {message}", flush=True)
        print(f"      exposed via: {', '.join(paths)}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Compare the current branch public API against a published alpaca-py "
            "release using AexPy plus enum, model, and return-annotation checks."
        )
    )
    parser.add_argument(
        "--against",
        metavar="VERSION",
        help="Published version to compare against (default: latest on PyPI)",
    )
    parser.add_argument(
        "--baseline-ref",
        metavar="GITREF",
        help=(
            "Compare against a git ref (e.g. origin/master) instead of a PyPI release. "
            "The ref's wheel is built in a throwaway worktree and cached in the "
            "workdir for reuse across iterations. Mutually exclusive with --against."
        ),
    )
    parser.add_argument(
        "--workdir",
        type=Path,
        help="Directory for wheels/JSON output (default: temporary directory)",
    )
    parser.add_argument(
        "--keep-workdir",
        action="store_true",
        help="Keep the work directory even when it was auto-created",
    )
    parser.add_argument(
        "--skip-contracts",
        action="store_true",
        help="Skip the public enum/model contract comparison",
    )
    parser.add_argument(
        "--skip-enums",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--allow-dump-errors",
        action="store_true",
        help="Do not fail when public modules fail to import during the snapshot",
    )
    parser.add_argument(
        "--fail-on-breaking",
        action="store_true",
        help="Exit with status 1 when a breaking change is reported",
    )
    parser.add_argument(
        "--fail-on-unknown",
        action="store_true",
        help="Exit with status 1 when AexPy reports unknown-ranked changes",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print progress, full AexPy view, and additive enum/model changes",
    )
    args = parser.parse_args(argv)
    skip_contracts = args.skip_contracts or args.skip_enums
    verbose = args.verbose

    if args.baseline_ref and args.against:
        parser.error("--baseline-ref and --against are mutually exclusive")

    baseline_ref = args.baseline_ref
    if baseline_ref:
        against_label = f"ref {baseline_ref}"
        print(f"Comparing current tree against git {against_label}", flush=True)
    else:
        against = args.against or _latest_pypi_version(PACKAGE_NAME)
        against_label = f"{PACKAGE_NAME}=={against}"
        print(f"Comparing current tree against {against_label}", flush=True)

    cleanup_workdir = False
    if args.workdir:
        workdir = args.workdir.resolve()
        workdir.mkdir(parents=True, exist_ok=True)
    else:
        workdir = Path(tempfile.mkdtemp(prefix="alpaca-aexpy-"))
        cleanup_workdir = not args.keep_workdir

    keep_after_failure = False
    try:
        wheels_dir = workdir / "wheels"
        venv_dir = workdir / "venv"
        api_old = workdir / "api_old.json"
        api_new = workdir / "api_new.json"
        changes = workdir / "changes.json"
        report = workdir / "report.json"
        snapshot_old = workdir / "public_old.json"
        snapshot_new = workdir / "public_new.json"

        if not verbose:
            print(
                f"Preparing comparison environment (AexPy {AEXPY_VERSION})...",
                flush=True,
            )
        python = _ensure_venv(venv_dir, verbose=verbose)
        _pip(python, "install", "-U", "pip", f"aexpy=={AEXPY_VERSION}", verbose=verbose)

        if baseline_ref:
            old_wheel = _build_ref_wheel(
                baseline_ref, workdir / "baseline", verbose=verbose
            )
        else:
            if not verbose:
                print(f"Downloading {PACKAGE_NAME}=={against} wheel...", flush=True)
            old_wheel = _download_release_wheel(
                python, against, wheels_dir, verbose=verbose
            )
        if not verbose:
            print("Building current-tree wheel...", flush=True)
        new_wheel = _build_current_wheel(wheels_dir, exclude=old_wheel, verbose=verbose)
        if verbose:
            print(f"Old wheel: {old_wheel.name}", flush=True)
            print(f"New wheel: {new_wheel.name}", flush=True)
            print("\n=== Extracting old API ===", flush=True)
        else:
            print("Extracting baseline API...", flush=True)
        _extract(python, old_wheel, api_old, verbose=verbose)
        old_snapshot = (
            None
            if skip_contracts
            else _dump_public_api(
                python,
                snapshot_old,
                workdir,
                _wheel_version(old_wheel),
                verbose=verbose,
            )
        )

        if verbose:
            print("\n=== Extracting new API ===", flush=True)
        else:
            print("Extracting current API...", flush=True)
        _extract(python, new_wheel, api_new, verbose=verbose)
        new_snapshot = (
            None
            if skip_contracts
            else _dump_public_api(
                python,
                snapshot_new,
                workdir,
                _wheel_version(new_wheel),
                verbose=verbose,
            )
        )

        if old_snapshot is not None and new_snapshot is not None:
            if not args.allow_dump_errors:
                _require_no_dump_errors(old_snapshot)
                _require_no_dump_errors(new_snapshot)

        if verbose:
            print("\n=== Diffing ===", flush=True)
        else:
            print("Diffing APIs...", flush=True)
        _aexpy(
            python, "diff", str(api_old), str(api_new), str(changes), verbose=verbose
        )
        # `aexpy report` echoes the whole rendered report to stderr; `aexpy view`
        # below prints the same text on stdout, so keep only the latter copy.
        _aexpy(
            python,
            "report",
            str(changes),
            str(report),
            echo_stderr=False,
            verbose=verbose,
        )

        if verbose:
            print("\n=== Report ===", flush=True)
            _aexpy(python, "view", str(report), verbose=verbose)

        enum_breaking: Findings = []
        model_breaking: Findings = []
        if old_snapshot is not None and new_snapshot is not None:
            enum_breaking, enum_added = _compare_enums(old_snapshot, new_snapshot)
            new_enum_paths = sorted(
                set(new_snapshot.get("enums", {})) - set(old_snapshot.get("enums", {}))
            )
            model_breaking, model_added = _compare_models(old_snapshot, new_snapshot)
            new_model_paths = sorted(
                set(new_snapshot.get("models", {}))
                - set(old_snapshot.get("models", {}))
            )
            if verbose:
                print("\n=== Enum membership ===", flush=True)
                if enum_breaking:
                    _print_findings("Breaking", enum_breaking)
                else:
                    print(
                        "No members/targets removed or changed on existing enums.",
                        flush=True,
                    )
                if enum_added:
                    print(f"Added members ({len(enum_added)}):", flush=True)
                    for message, _ in enum_added:
                        print(f"  {message}", flush=True)
                if new_enum_paths:
                    print(f"Newly exported enums ({len(new_enum_paths)}):", flush=True)
                    for path in new_enum_paths:
                        print(f"  {path}", flush=True)

                print("\n=== Model field contracts ===", flush=True)
                if model_breaking:
                    _print_findings("Breaking", model_breaking)
                else:
                    print(
                        "No field/alias/target breakages on existing models.",
                        flush=True,
                    )
                if model_added:
                    print(
                        f"Compatible field changes ({len(model_added)}):",
                        flush=True,
                    )
                    for message, _ in model_added:
                        print(f"  {message}", flush=True)
                if new_model_paths:
                    print(
                        f"Newly exported models ({len(new_model_paths)}):",
                        flush=True,
                    )
                    for path in new_model_paths:
                        print(f"  {path}", flush=True)
            else:
                _print_findings("Enum breakings", enum_breaking)
                _print_findings("Model breakings", model_breaking)

        change_entries = _change_entries(changes)
        return_breaking, return_compatible = _compare_return_annotations(
            json.loads(api_old.read_text()),
            json.loads(api_new.read_text()),
            already_reported=_reported_return_type_ids(change_entries),
            aexpy_compatible=_aexpy_compatible_return_ids(change_entries),
            moved=(
                _moved_targets(old_snapshot, new_snapshot)
                if old_snapshot is not None and new_snapshot is not None
                else None
            ),
        )
        # AexPy's own return findings get the same @overload check; the
        # adjusted entries drive the report and the exit status.
        report_entries = change_entries
        if old_snapshot is not None and new_snapshot is not None:
            return_breaking, return_overloaded = _apply_overload_contracts(
                return_breaking, old_snapshot, new_snapshot
            )
            report_entries, aexpy_overloaded = _apply_overload_contracts_to_entries(
                change_entries, old_snapshot, new_snapshot
            )
            report_entries = _mark_sdk_compatible_aexpy_entries(
                report_entries, old_snapshot, new_snapshot
            )
            return_compatible = sorted(
                return_compatible + return_overloaded + aexpy_overloaded
            )
        if verbose:
            print("\n=== Return annotations ===", flush=True)
            if return_breaking:
                _print_findings("Breaking", return_breaking)
            if return_compatible:
                _print_findings("Compatible", return_compatible)
            if not return_breaking and not return_compatible:
                print("No public return annotations changed.", flush=True)
        else:
            _print_findings("Return type breakings", return_breaking)

        breaking, compatible, unknown = _summarize_changes(report_entries)

        if verbose:
            top_breaking = _top_breaking_entries(report_entries)
            if top_breaking:
                print(
                    f"\nTop AexPy breakings (up to {TOP_BREAKING_LIMIT}):",
                    flush=True,
                )
                for entry in top_breaking:
                    print(
                        f"  [rank={entry['rank']}] {entry['message']}",
                        flush=True,
                    )
            relaxed = _caller_compatible_entries(report_entries)
            if relaxed:
                print(
                    f"\nAexPy findings treated as compatible ({len(relaxed)}):",
                    flush=True,
                )
                for entry in relaxed:
                    print(
                        f"  [aexpy rank={entry['rank']}] {entry['message']}",
                        flush=True,
                    )
        else:
            all_breaking = _top_breaking_entries(report_entries, limit=None)
            if all_breaking:
                print(f"\nAexPy breakings ({len(all_breaking)}):", flush=True)
                for entry in all_breaking:
                    print(
                        f"  [rank={entry['rank']}] {entry['message']}",
                        flush=True,
                    )

        print(
            f"\nSummary vs {against_label}: "
            f"aexpy_breaking={breaking} aexpy_compatible={compatible} "
            f"aexpy_unknown={unknown} enum_breaking={len(enum_breaking)} "
            f"model_breaking={len(model_breaking)} "
            f"return_breaking={len(return_breaking)} "
            f"return_compatible={len(return_compatible)}",
            flush=True,
        )

        failed = False
        if args.fail_on_breaking and (
            breaking or enum_breaking or model_breaking or return_breaking
        ):
            failed = True
        if args.fail_on_unknown and unknown:
            failed = True
            if not verbose:
                unknowns = _unknown_entries(report_entries)
                if unknowns:
                    print(f"\nAexPy unknown ({len(unknowns)}):", flush=True)
                    for entry in unknowns:
                        print(
                            f"  [rank={entry['rank']}] {entry['message']}",
                            flush=True,
                        )

        show_artifacts = verbose or failed or bool(args.workdir) or args.keep_workdir
        if show_artifacts:
            print(f"Artifacts: {workdir}", flush=True)
            for artifact in (
                api_old,
                api_new,
                changes,
                report,
                snapshot_old,
                snapshot_new,
            ):
                if artifact.exists():
                    print(f"  {artifact}", flush=True)

        if failed:
            keep_after_failure = True
            return 1
        return 0
    except Exception:
        keep_after_failure = True
        raise
    finally:
        if cleanup_workdir and not keep_after_failure:
            shutil.rmtree(workdir, ignore_errors=True)
        elif cleanup_workdir and keep_after_failure:
            print(f"Kept workdir after failure: {workdir}", flush=True)
        elif not args.workdir:
            print(f"Kept workdir: {workdir}", flush=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
