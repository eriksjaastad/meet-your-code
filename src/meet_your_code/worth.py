"""Whether a commit or a merge is worth a lesson (#9355, D-037). The parser decides, never a model.

`classify(root, start, end)` reads every file that changed between two commits, at both commits, and gives each
thing it finds a weight:

- "big": a new part (a new code file or page, a new command), a new route, or code that newly reads a secret
  (the environment), takes user input, or brings in a login or payments package;
- "behaviour": a new function, a changed call into another file or package, a new outside package or web
  address, a new call out (network, a program, a model), a new failure path (raise/throw, except/catch);
- "code": any other change to code the chart draws: a changed value, wording, a comment, formatting, a rename,
  a removed function or file.

Tests, docs, styles, lock files and config with no new package or command weigh nothing. `teaches(verdict,
threshold)` then says yes for `big` only on a big reason, for `behaviour` (the default) on a big or behaviour
one, and for `everything` on any change to charted code. A change that does not teach is noted in
`quiet.jsonl` beside the learning log, for the day's review (#9351).
"""

import ast
import fcntl
import json
import os
import re
import sys
import tomllib
from collections import Counter
from datetime import datetime
from pathlib import Path, PurePosixPath

from meet_your_code import built, changes, javascript, learning, packages
from meet_your_code.plan import KEY
from meet_your_code.state import PlanError

THRESHOLDS = ("big", "behaviour", "everything")
DEFAULT = "behaviour"
_TEACHES = {"big": {"big"}, "behaviour": {"big", "behaviour"}, "everything": {"big", "behaviour", "code"}}
QUIET = "quiet.jsonl"

_DOCS = {".md", ".markdown", ".txt", ".rst", ".adoc"}
_STYLES = {".css", ".scss", ".sass", ".less"}
_PAGES = {".html", ".htm"}
_LOCKS = {"uv.lock", "poetry.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Pipfile.lock"}
_TEST_DIRS = {"tests", "test", "__tests__", "spec"}
_ROUTE_VERBS = {"route", "get", "post", "put", "patch", "delete", "all", "api_route", "websocket"}
# A new import of one of these is login or payments code, which a lesson always shows.
_SENSITIVE = (
    "stripe", "paypal", "braintree", "square", "jwt", "jose", "jsonwebtoken", "passlib", "bcrypt", "argon2",
    "authlib", "oauthlib", "flask_login", "flask_jwt_extended", "django.contrib.auth", "passport", "next-auth",
    "@auth", "@clerk", "firebase/auth", "@supabase/auth", "lucia", "express-session", "itsdangerous",
)
# Marks the chart proves on a function (marks.py): reading the environment or input() weighs big, reaching out behaviour.
_MARK_WEIGHT = {"env": ("big", "reads a secret or setting from the environment"), "input": ("big", "takes user input"),
                "calls out": ("behaviour", "calls out (network or another program)"), "model": ("behaviour", "calls an AI model")}
_NODE_BUILTINS = {
    "assert", "buffer", "child_process", "crypto", "dns", "events", "fs", "http", "https", "net", "os", "path",
    "process", "querystring", "readline", "stream", "timers", "url", "util", "worker_threads", "zlib",
}
_URL = re.compile(r"https?://([A-Za-z0-9.-]+)")
# Addresses that are not a service the code talks to: this computer, examples, XML namespaces.
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "example.com", "example.org", "www.w3.org"}


def kind(path):
    """What a changed path is: "python", "javascript", "test", "manifest", "page", "docs", "style", "lock" or "other"."""
    path = PurePosixPath(path)
    folders = path.parts[:-1]
    if path.name in _LOCKS:
        return "lock"
    if path.name in ("pyproject.toml", "package.json") or path.name.startswith("requirements") and path.suffix == ".txt":
        return "manifest"
    if any(part in _TEST_DIRS for part in folders):
        return "test"
    if path.suffix == ".py":
        if built._is_test_file(path):
            return "test"
        return "other" if any(p in built._SKIP_DIRS or p.startswith(".") for p in folders) else "python"
    if path.suffix in javascript.PARSERS:
        if any(s in path.name for s in (".test.", ".spec.")) or path.name.startswith("test_"):
            return "test"
        hidden = any(p in javascript.SKIP or p.startswith(".") for p in folders) or ".d." in path.name
        return "other" if hidden else "javascript"
    for name, suffixes in (("page", _PAGES), ("docs", _DOCS), ("style", _STYLES)):
        if path.suffix in suffixes:
            return name
    return "other"


def _show(root, commit, path):
    """The text of `path` at `commit`, or None when it is not there."""
    done = changes._run(root, "cat-file", "blob", f"{commit}:{path}")
    return done.stdout if done.returncode == 0 else None


def _diff(root, start, end):
    """[(status letter, old path, new path)] between two commits; a rename is one entry (R, old, new)."""
    out = changes._git(root, "diff", "--name-status", "-z", "-M", "--no-ext-diff", "--no-textconv", "--relative", start, end, "--")
    words, found = out.split("\0"), []
    while len(words) > 1 and words[0]:
        status = words.pop(0)
        old = words.pop(0)
        new = words.pop(0) if status[0] in "RC" else old
        found.append((status, old if status[0] != "A" else None, new if status[0] != "D" else None))
    return found


# ----- what one file holds, as the parser reads it


def _dotted(node):
    """`a.b.c` for a call's callee, or None for anything that is not a plain name chain."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return base and f"{base}.{node.attr}"
    return None


def _no_docstring(body):
    first = body[0] if body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return body[1:]
    return body


class _Shape(ast.NodeTransformer):
    """Drops docstrings, and with `blank` makes every string empty, so only the code's shape is left."""

    def __init__(self, blank):
        self.blank = blank

    def generic_visit(self, node):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            node.body = _no_docstring(node.body) or [ast.Pass()]
        return super().generic_visit(node)

    def visit_Constant(self, node):
        return ast.Constant("") if self.blank and isinstance(node.value, str) else node


def _dump(tree, blank):
    return ast.dump(_Shape(blank).visit(ast.parse(ast.unparse(tree))))


def _python(name, text):
    """What a Python file holds, or None when Python does not accept it."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):  # governance: allow-silent SF002: unreadable code is said by the caller, which teaches it
        return None
    facts = {"exact": _dump(tree, False), "shape": _dump(tree, True), "defs": {}, "calls": set(), "imports": set(),
             "names": {}, "routes": set(), "fails": 0, "hosts": set(), "marks": Counter()}

    def walk(nodes, prefix):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qual = f"{prefix}{node.name}"
                body = ast.Module(body=[node], type_ignores=[])
                renamed = ast.parse(ast.unparse(body))
                renamed.body[0].name = ""
                facts["defs"][qual] = ast.dump(_Shape(False).visit(renamed))
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Call) and _dotted(inner.func):
                        facts["calls"].add((qual, _dotted(inner.func)))
                for deco in node.decorator_list:
                    route = _py_route(deco)
                    if route:
                        facts["routes"].add(route)
                if isinstance(node, ast.ClassDef):
                    walk(node.body, f"{qual}.")

    walk(tree.body, "")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            facts["imports"].update(alias.name for alias in node.names)
            facts["names"].update({alias.asname or alias.name.split(".")[0]: alias.name for alias in node.names})
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            facts["imports"].add(module)
            facts["names"].update({alias.asname or alias.name: module for alias in node.names})
        elif isinstance(node, (ast.Raise, ast.ExceptHandler)):
            facts["fails"] += 1
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            facts["hosts"].update(_URL.findall(node.value))
    box = built.python_file(name, text.encode("utf-8", "replace"))
    for child in box.get("children", []):
        facts["marks"].update(child[KEY].get("badges", []))
    return facts


def _py_route(deco):
    """"GET /path" for a route decorator such as @app.get("/path"), else None."""
    if not (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute) and deco.func.attr in _ROUTE_VERBS):
        return None
    first = deco.args[0] if deco.args else None
    if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith("/"):
        return f"{deco.func.attr.upper()} {first.value}"
    return None


def _js_leaves(node, blank):
    """The file's tokens without comments; with `blank`, strings and JSX text are one placeholder each."""
    out, todo = [], [node]
    while todo:
        cur = todo.pop()
        if cur.type == "comment":
            continue
        if blank and cur.type in ("string", "template_string", "jsx_text"):
            out.append('""' if cur.type != "template_string" else "`" + "".join(
                s.text.decode() for s in cur.named_children if s.type == "template_substitution") + "`")
            continue
        if cur.child_count == 0:
            out.append(cur.text.decode("utf-8", "replace"))
        todo.extend(reversed(cur.children))
    return "\x00".join(out)


def _javascript(name, text):
    """What a JavaScript or TypeScript file holds, or None when it does not parse."""
    try:
        box, defs, _local, _exports, imports, _counts, _assigned = javascript._file(name, text.encode("utf-8"))
    except PlanError:  # governance: allow-silent SF002: unreadable code is said by the caller, which teaches it
        return None
    root = javascript._tree(PurePosixPath(name).suffix, text.encode("utf-8"))
    facts = {"exact": _js_leaves(root, False), "shape": _js_leaves(root, True), "defs": {}, "calls": set(),
             "imports": {spec for spec, _ in imports}, "names": {n: spec for spec, b in imports for n in b},
             "routes": set(), "fails": 0, "hosts": set(), "marks": Counter()}
    for child in box.get("children", []):
        facts["marks"].update(child[KEY].get("badges", []))
    for cid, node in defs:
        ident = cid[len(name) + 1:].split(":")[0]
        facts["defs"][ident] = _js_leaves(node, False).replace(f"\x00{ident}\x00", "\x00\x00")
        for inner in javascript._walk(node, True):
            if inner.type == "call_expression":
                callee = inner.child_by_field_name("function")
                if callee is not None and callee.type in ("identifier", "member_expression"):
                    facts["calls"].add((ident, callee.text.decode("utf-8", "replace")))
    for node in javascript._walk(root, True):
        if node.type in ("throw_statement", "catch_clause"):
            facts["fails"] += 1
        elif node.type == "string_fragment":
            facts["hosts"].update(_URL.findall(node.text.decode("utf-8", "replace")))
        elif node.type == "call_expression":
            route = _js_route(node)
            if route:
                facts["routes"].add(route)
    return facts


def _js_route(call):
    """"GET /path" for app.get("/path", handler) and the like, else None."""
    callee, args = call.child_by_field_name("function"), call.child_by_field_name("arguments")
    if callee is None or callee.type != "member_expression" or args is None or not args.named_children:
        return None
    verb = javascript._word(callee.child_by_field_name("property"))
    first = args.named_children[0]
    path = javascript._word(first)[1:-1] if first.type == "string" else ""
    return f"{verb.upper()} {path}" if verb in _ROUTE_VERBS and path.startswith("/") else None


# ----- comparing the two sides of one file


def _outside(spec, local):
    """The package an import names when it is from outside the project (not the standard library), else None."""
    if spec.startswith((".", "/", "@/", "~/", "#", "node:")):
        return None
    if "/" in spec or spec.startswith("@") or spec in _NODE_BUILTINS:  # a JavaScript specifier
        parts = spec.split("/")
        top = "/".join(parts[:2]) if spec.startswith("@") else parts[0]
        return None if top in _NODE_BUILTINS else top
    top = spec.split(".")[0]
    return None if top in sys.stdlib_module_names or top in local or not top else top


def _own_module(spec, local):
    """Whether an import names the project's own code: a relative import, or a module or folder in the project."""
    if spec.startswith((".", "/", "@/", "~/", "#")):
        return True
    return "/" not in spec and not spec.startswith("@") and spec.split(".")[0] in local


def _sensitive(spec):
    return any(spec == word or spec.startswith((f"{word}.", f"{word}/")) for word in _SENSITIVE)


def _compare(path, old, new, local, known):
    """[(weight, why)] for one code file changed from `old` facts to `new` facts (None: no file on that side).
    `known(package)` says whether the project imported that package before."""
    is_new = old is None
    found = [("big", f"new part: {path}")] if is_new else []
    old = old or {"exact": "", "shape": "", "defs": {}, "calls": set(), "imports": set(), "names": {},
                  "routes": set(), "fails": 0, "hosts": set(), "marks": Counter()}
    # A function that went and one that came with the same body is a rename.
    gone = {name: body for name, body in old["defs"].items() if name not in new["defs"]}
    came = {name: body for name, body in new["defs"].items() if name not in old["defs"]}
    renames = {}
    for name, body in came.items():
        twin = next((g for g, b in gone.items() if b == body and g not in renames.values()), None)
        if twin:
            renames[name] = twin
    added = [n for n in came if n not in renames]
    removed = [n for n in gone if n not in renames.values()]
    if added and not is_new:  # a new file's functions are its new part
        found.append(("behaviour", f"new function: {', '.join(sorted(added))} in {path}"))
    for route in sorted(new["routes"] - old["routes"]):
        found.append(("big", f"new route: {route} in {path}"))
    imported = new["imports"] - old["imports"]
    for spec in sorted(s for s in imported if _sensitive(s)):  # this file now touches login or payments
        found.append(("big", f"login or payments code: {spec} in {path}"))
    fresh = {_outside(spec, local) for spec in imported if not _sensitive(spec)} - {None}
    for package in sorted(p for p in fresh if not known(p)):  # new to the project, not just to this file
        found.append(("behaviour", f"new outside package: {package} in {path}"))
    for mark, (weight, words) in _MARK_WEIGHT.items():
        if new["marks"][mark] > old["marks"][mark]:
            found.append((weight, f"{path} now {words}"))
    hosts = {h for h in new["hosts"] - old["hosts"] if h not in _LOCAL_HOSTS}
    if hosts:
        found.append(("behaviour", f"new outside service: {', '.join(sorted(hosts))} in {path}"))
    if new["fails"] > old["fails"]:
        found.append(("behaviour", f"new failure path (raise/throw or except/catch) in {path}"))
    # Calls between parts: callees that start with a name this file imports from the project's own code.
    names = {name for name, spec in {**old["names"], **new["names"]}.items() if _own_module(spec, local)}
    now = {(renames.get(fn, fn), callee) for fn, callee in new["calls"] if callee.split(".")[0] in names}
    before = {(fn, callee) for fn, callee in old["calls"] if callee.split(".")[0] in names}
    if now != before and not is_new:
        moved = sorted({callee for _, callee in now ^ before})
        found.append(("behaviour", f"calls between parts changed: {', '.join(moved[:4])} in {path}"))
    if found:
        return found
    if old["exact"] == new["exact"]:
        return [("code", f"comments or formatting only: {path}")]
    if renames:
        pairs = ", ".join(f"{old_name} to {new_name}" for new_name, old_name in sorted(renames.items()))
        return [("code", f"renamed {pairs} in {path}")]
    if old["shape"] == new["shape"]:
        return [("code", f"wording only: {path}")]
    if removed:
        return [("code", f"removed {', '.join(sorted(removed))} from {path}")]
    return [("code", f"changed code inside existing functions: {path}")]


def _manifest(path, text):
    """({package: dev}, {command: target}) a manifest declares, or None when it does not parse."""
    name = PurePosixPath(path).name
    try:
        if name == "pyproject.toml":
            data = tomllib.loads(text)
            _, entries = packages._parse_pyproject(data, [])
            scripts = (data.get("project") or {}).get("scripts") or {}
        elif name == "package.json":
            data = json.loads(text)
            _, entries = packages._parse_package_json(data, [])
            raw = data.get("bin") or {}
            scripts = {data.get("name", "bin"): raw} if isinstance(raw, str) else raw
        else:
            entries, scripts = packages._parse_requirements(text.splitlines(), []), {}
    except (ValueError, AttributeError, TypeError):  # governance: allow-silent SF002: a broken manifest teaches nothing new
        return None
    deps = {entry["name"].lower(): entry["dev"] for entry in entries}
    return deps, {str(k): str(v) for k, v in scripts.items()} if isinstance(scripts, dict) else {}


def _compare_manifest(path, old_text, new_text):
    old = _manifest(path, old_text) if old_text is not None else ({}, {})
    new = _manifest(path, new_text) if new_text is not None else None
    if old is None or new is None:
        return [("", f"config: {path}")]
    found = []
    for command in sorted(set(new[1]) - set(old[1])):
        found.append(("big", f"new command: {command} ({path})"))
    for command in sorted(c for c in set(new[1]) & set(old[1]) if new[1][c] != old[1][c]):
        found.append(("behaviour", f"command {command} now runs {new[1][command]} ({path})"))
    runtime = sorted(name for name, dev in new[0].items() if name not in old[0] and not dev)
    if runtime:
        found.append(("behaviour", f"new outside package: {', '.join(runtime)} ({path})"))
    return found or [("", f"config with no new package or command: {path}")]


# ----- the verdict


def _local_names(root, end):
    """Every folder and Python module name in the project at `end`: an import of one of them is the project's own."""
    names = set()
    for path in changes._git(root, "ls-tree", "-r", "--name-only", "-z", end, "--").split("\0"):
        parts = PurePosixPath(path).parts
        names.update(parts[:-1])
        if path.endswith(".py"):
            names.add(PurePosixPath(path).stem)
    return names


def _import_specs(path, text):
    """Every module a code file imports, as written; none for a file that does not parse."""
    if kind(path) == "python":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):  # governance: allow-silent SF002: an unreadable file imports nothing provable
            return set()
        return {alias.name for n in ast.walk(tree) if isinstance(n, ast.Import) for alias in n.names} | {
            "." * n.level + (n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
        }
    root = javascript._tree(PurePosixPath(path).suffix, text.encode("utf-8"))
    return {spec for spec, _ in javascript._imports(root) + javascript._cjs_imports(root)}


def _imported_at(root, commit, package, local):
    """Whether any code file at `commit` already imports `package`. git grep finds the files that name it; the
    parser reads their imports to be sure."""
    globs = ["*.py", *(f"*{suffix}" for suffix in javascript.PARSERS)]
    done = changes._run(root, "grep", "-l", "-w", "-F", "-e", package, commit, "--", *globs)
    for hit in done.stdout.splitlines()[:50]:
        path = hit.split(":", 1)[1]
        if kind(path) not in ("python", "javascript"):
            continue
        text = _show(root, commit, path)
        if text is not None and package in {_outside(spec, local) for spec in _import_specs(path, text)}:
            return True
    return False


def classify(root, start, end):
    """{"weight": "big"|"behaviour"|"code"|"", "reasons": [(weight, why)]} for the change start..end."""
    root = Path(root)
    for sha in (start, end):
        if not isinstance(sha, str) or not changes.SHA.fullmatch(sha):
            raise PlanError(f"not a full commit id: {sha!r}")
    local, reasons, seen = None, [], {}

    def known(package):
        if package not in seen:
            seen[package] = _imported_at(root, start, package, local)
        return seen[package]

    for status, old_path, new_path in _diff(root, start, end):
        path = new_path or old_path
        what = kind(path)
        if what in ("python", "javascript"):
            if status.startswith("R100"):
                reasons.append(("code", f"moved {old_path} to {new_path}"))
                continue
            if new_path is None:
                reasons.append(("code", f"removed {old_path}"))
                continue
            read = _python if what == "python" else _javascript
            new = read(new_path, _show(root, end, new_path))
            old_text = _show(root, start, old_path) if old_path else None
            old = read(old_path, old_text) if old_text is not None else None
            if new is None or old_text is not None and old is None:
                reasons.append(("behaviour", f"the parser could not read {path}, so it is taught"))
                continue
            local = local if local is not None else _local_names(root, end)
            reasons.extend(_compare(path, old, new, local, known))
        elif what == "manifest":
            old_text = _show(root, start, old_path) if old_path else None
            new_text = _show(root, end, new_path) if new_path else None
            reasons.extend(_compare_manifest(path, old_text, new_text))
        elif what == "page" and old_path is None:
            reasons.append(("big", f"new page: {path}"))
        else:
            words = {"test": "tests only", "docs": "docs or wording", "style": "styles", "lock": "lock file",
                     "page": "page wording or markup"}.get(what, "config or other files")
            reasons.append(("", f"{words}: {path}"))
    weights = {weight for weight, _ in reasons}
    top = next((w for w in ("big", "behaviour", "code") if w in weights), "")
    return {"weight": top, "reasons": reasons}


def teaches(verdict, threshold=DEFAULT):
    """Whether a lesson opens for `verdict` at `threshold`."""
    return verdict["weight"] in _TEACHES[threshold]


def note_quiet(root, start, end, verdict, threshold):
    """Add one line to quiet.jsonl for a change that opened no lesson, for the day's review (#9351)."""
    file = learning.home() / QUIET
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    entry = {
        "date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "repo": str(Path(root).resolve()),
        "from": start,
        "to": end,
        "threshold": threshold,
        "weight": verdict["weight"],
        "reasons": [why for _, why in verdict["reasons"]][:20],
    }
    fd = os.open(file, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        learning._append(fd, file, entry)
    finally:
        os.close(fd)
    return file
