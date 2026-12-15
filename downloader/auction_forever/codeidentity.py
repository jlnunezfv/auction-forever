"""Engine execution identity apart from report aggregation identity (PR 10E,
review P0-71b), offline.

A PR 7B scenario file (correctionimpact.run_scenario) records the hash of
the whole auction_forever package that computed it (`code_sha256`). That is
the provenance of the run and is never rewritten. A later report may be
made by newer code; it may read the old runs only when the newer code is
shown to compute the same scenarios. This module shows that, or refuses:

- every module is split into its top-level definitions (functions, classes,
  assignments, imports and any other statement), each hashed from its
  syntax tree (comments and layout do not count; docstrings do);
- the *execution closure* is every definition reachable from the scenario
  roots (`EXECUTION_ROOTS`): names and module attributes resolved through
  each module's imports, including imports inside functions, and, for every
  module reached, all of its module-level statements other than function
  and class definitions (they run on import);
- two trees are *execution-compatible* when every definition of the closure
  (computed on both trees, joined) is identical in both, and every non-Python
  file of the package (migrations, data) is identical.

Definitions outside the closure may differ (report aggregation, CLI,
documentation, new definitions). One addition inside a reached module is
also allowed, and listed apart: a module-level assignment of a new name that
no definition of the engine's closure names, whose value makes no call
(`added_inert_constants`): binding it on import changes nothing the old
code computes. They are listed by name, so a report says
exactly which source changes it rests on.

Limits, stated: resolution is static. A call through an object (`x.f()`)
whose class is defined in the package is covered because the whole class is
one definition reached by its name; dynamic lookups (`getattr(module,
name)`, `globals()`) are not followed. The roots must name every entry point
of scenario generation.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

CODEIDENTITY_VERSION = 1
# Entry points of a PR 7B / 10E scenario computation and of its verification:
# a change reachable from these invalidates runs made by another tree.
EXECUTION_ROOTS = (("correctionimpact", "run_scenario"),
                   ("correctionimpact", "load_scenario"),
                   ("correctionimpact", "content_sha256"))
# The retention-safe runs (labelintegrity.run_retention_scenario, review P0-74).
RETENTION_ROOTS = EXECUTION_ROOTS + (("labelintegrity", "run_retention_scenario"),)
MODULE_LEVEL = "<module>"      # pseudo-name of a module's import-time statements


class CodeIdentityError(Exception):
    pass


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _key(node: ast.stmt, h: str) -> list[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if names:
            return names
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return [f"{MODULE_LEVEL}{h[:16]}"]


def parse(path: Path) -> dict[str, tuple[str, ast.stmt]]:
    """name -> (hash of its syntax tree, node), for one module. Statements
    that bind no single name (imports, expressions, tuple targets, the
    docstring) are keyed `<module>` plus their own hash, so an added or
    removed one shows as such and never shifts the others."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    out: dict[str, tuple[str, ast.stmt]] = {}
    for node in tree.body:
        h = _sha(ast.dump(node, include_attributes=False))
        for k in _key(node, h):
            out[k] = (h, node)
    return out


def modules(root: Path) -> dict[str, dict[str, tuple[str, ast.stmt]]]:
    """Every Python module of a package tree (dotted path relative to the
    package, `gui.main` for gui/main.py) -> its definitions."""
    root = Path(root).resolve()
    out = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if "__pycache__" in rel.parts:
            continue
        name = ".".join(rel.with_suffix("").parts)
        out[name] = parse(path)
    return out


def other_files(root: Path) -> dict[str, str]:
    """Every non-Python file of the package (migrations, data): path -> SHA-256."""
    root = Path(root).resolve()
    out = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if (not path.is_file() or "__pycache__" in rel.parts
                or path.suffix in (".py", ".pyc", ".pyo")):
            continue
        out[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def _resolve_from(module: str, level: int, target: str | None) -> str:
    """The module named by `from <dots><target> import ...` inside `module`."""
    parts = module.split(".")
    base = parts[:len(parts) - level] if level else []
    if level and module.endswith("__init__"):
        base = parts[:len(parts) - level]
    return ".".join([p for p in base if p != "__init__"] + ([target] if target else []))


def _imports(module: str, nodes, mods: dict) -> dict[str, tuple[str, str | None]]:
    """alias -> (module, name or None for the module itself) from the import
    statements among `nodes` (relative imports inside the package only)."""
    out: dict[str, tuple[str, str | None]] = {}
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and node.level:
            src = _resolve_from(module, node.level, node.module)
            for a in node.names:
                full = f"{src}.{a.name}" if src else a.name
                if full in mods:
                    out[a.asname or a.name] = (full, None)
                elif src in mods:
                    out[a.asname or a.name] = (src, a.name)
    return out


def _is_main_guard(node: ast.stmt) -> bool:
    """`if __name__ == "__main__":` runs only when the module is the program,
    never on import."""
    t = getattr(node, "test", None)
    return (isinstance(node, ast.If) and isinstance(t, ast.Compare)
            and isinstance(t.left, ast.Name) and t.left.id == "__name__"
            and len(t.comparators) == 1 and isinstance(t.comparators[0], ast.Constant)
            and t.comparators[0].value == "__main__")


def closure(mods: dict, roots=EXECUTION_ROOTS) -> set[tuple[str, str]]:
    """Every (module, name) reachable from the roots (see the module doc)."""
    module_imports = {m: _imports(m, list(defs[k][1] for k in defs), mods)
                      for m, defs in mods.items()}
    seen: set[tuple[str, str]] = set()
    stack = [r for r in roots if r[0] in mods and r[1] in mods[r[0]]]
    missing = [r for r in roots if r[0] in mods and r[1] not in mods[r[0]]]
    if missing:
        raise CodeIdentityError(f"execution roots not defined: {missing}")
    reached_modules: set[str] = set()

    def reach_module(m: str) -> None:
        if m in reached_modules or m not in mods:
            return
        reached_modules.add(m)
        for name, (_h, node) in mods[m].items():
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                    and not _is_main_guard(node):
                stack.append((m, name))
        pkg_init = m.rsplit(".", 1)[0] + ".__init__" if "." in m else "__init__"
        reach_module(pkg_init)

    for m, _n in list(stack):
        reach_module(m)
    while stack:
        m, name = stack.pop()
        if (m, name) in seen or name not in mods.get(m, {}):
            continue
        seen.add((m, name))
        node = mods[m][name][1]
        local = dict(module_imports[m])
        local.update(_imports(m, [n for n in ast.walk(node)
                                  if isinstance(n, ast.ImportFrom)], mods))
        for target in {t[0] for t in local.values()}:
            reach_module(target)
        for n in ast.walk(node):
            if isinstance(n, ast.Name):
                if n.id in local:
                    mod, attr = local[n.id]
                    if attr is not None:
                        stack.append((mod, attr))
                elif n.id in mods[m]:
                    stack.append((m, n.id))
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                ref = local.get(n.value.id)
                if ref is not None and ref[1] is None:
                    stack.append((ref[0], n.attr))
    return seen


def _inert(node: ast.stmt) -> bool:
    """A module-level assignment of a new name whose value makes no call:
    binding it at import has no other effect."""
    if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
        return False
    return not any(isinstance(x, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom, ast.NamedExpr))
                   for x in ast.walk(node.value))


def definitions_hash(mods: dict, keys) -> str:
    return _sha(json.dumps(sorted([m, n, mods[m][n][0]] for m, n in keys
                                  if m in mods and n in mods[m])))


def compare_trees(engine_root: Path, current_root: Path, roots=EXECUTION_ROOTS) -> dict:
    """Execution compatibility of two package trees (see the module doc)."""
    a, b = modules(engine_root), modules(current_root)
    reach = closure(a, roots) | closure(b, roots)
    changed_in, changed_out, added, removed, inert = [], [], [], [], []
    engine_reach = closure(a, roots)
    engine_names = {x.id for mm, nn in engine_reach for x in ast.walk(a[mm][nn][1])
                    if isinstance(x, ast.Name)} | {
        x.attr for mm, nn in engine_reach for x in ast.walk(a[mm][nn][1])
        if isinstance(x, ast.Attribute)}
    for m in sorted(set(a) | set(b)):
        da, db = a.get(m, {}), b.get(m, {})
        for n in sorted(set(da) | set(db)):
            ha, hb = da.get(n, (None,))[0], db.get(n, (None,))[0]
            if ha == hb:
                continue
            ref = f"{m}.{n}"
            if ha is None and m in a and n not in engine_names and _inert(db[n][1]):
                inert.append(ref)      # a new constant the engine never names
            elif (m, n) in reach:
                changed_in.append(ref)
            elif ha is None:
                added.append(ref)
            elif hb is None:
                removed.append(ref)
            else:
                changed_out.append(ref)
    fa, fb = other_files(engine_root), other_files(current_root)
    files_changed = sorted(k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
    return {"version": CODEIDENTITY_VERSION,
            "roots": [list(r) for r in roots],
            "closure_definitions": len(reach),
            "closure_sha256_engine": definitions_hash(a, reach),
            "closure_sha256_current": definitions_hash(b, reach),
            "changed_in_closure": changed_in,
            "non_python_files_changed": files_changed,
            "changed_outside_closure": changed_out,
            "added_outside_closure": added,
            "added_inert_constants": inert,
            "removed_outside_closure": removed,
            "compatible": not changed_in and not files_changed}


def require_compatible(engine_root: Path, current_root: Path, roots=EXECUTION_ROOTS) -> dict:
    rep = compare_trees(engine_root, current_root, roots)
    if not rep["compatible"]:
        raise CodeIdentityError(
            "the current code changes scenario generation; the runs made by"
            f" {engine_root} cannot be read by it: "
            f"{', '.join(rep['changed_in_closure'] + rep['non_python_files_changed'])}")
    return rep


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m auction_forever.codeidentity")
    ap.add_argument("engine", help="the auction_forever package that made the runs")
    ap.add_argument("current", nargs="?", default=str(Path(__file__).resolve().parent))
    ap.add_argument("--retention", action="store_true", help="the retention-safe run roots")
    a = ap.parse_args(argv)
    rep = compare_trees(Path(a.engine), Path(a.current),
                        RETENTION_ROOTS if a.retention else EXECUTION_ROOTS)
    print(json.dumps(rep, indent=1))
    return 0 if rep["compatible"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
