"""Whether a commit or a merge is worth a lesson (#9355, D-037). The parser decides, never a model.

`classify(root, start, end)` reads every file that changed between two commits, at both commits, and gives each
thing it finds a weight:

- "big": a new part (a new code file or page, a new command), a new route, code that newly reads a secret (the
  environment) or user input, a new login or payments import, or a changed function that handles any of those;
- "behaviour": a new function (nested ones and methods too), a changed call into another part of the project (the
  import it reaches, not its spelling), a new outside package or a new web address a call is made with, a new call
  out (network, a program, a model), a new failure path (raise/throw, except/catch) in a function;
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
MODULE = "<module>"  # the owner of code outside any function
TOP = "code outside any function"  # how a reason names that code

_DOCS = {".md", ".markdown", ".txt", ".rst", ".adoc"}
_STYLES = {".css", ".scss", ".sass", ".less"}
_PAGES = {".html", ".htm"}
_LOCKS = {"uv.lock", "poetry.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Pipfile.lock"}
_TEST_DIRS = {"tests", "test", "__tests__", "spec"}
_ROUTE_VERBS = {"route", "get", "post", "put", "patch", "delete", "all", "api_route", "websocket", "add_url_rule", "add_api_route", "add_route"}
# An import of one of these is login or payments code: a new one, or a change to a function using it, is big.
_SENSITIVE = (
    "stripe", "paypal", "braintree", "square", "jwt", "jose", "jsonwebtoken", "passlib", "bcrypt", "argon2",
    "authlib", "oauthlib", "flask_login", "flask_jwt_extended", "django.contrib.auth", "passport", "next-auth",
    "@auth", "@clerk", "firebase/auth", "@supabase/auth", "lucia", "express-session", "itsdangerous",
)
# Calls that show text rather than use it: an address passed to one is prose, not a service.
_DISPLAY = re.compile(r"^(print|echo|secho|log|info|debug|warning|warn|error|exception|critical|flash|write|writeln|"
                      r"add_argument|ArgumentParser|render_template|alert)$")
_GUARD = re.compile(r"login|auth|permission|admin", re.IGNORECASE)  # a decorator or middleware name that guards a route
# Reads of user input and of the environment, by the dotted name the code writes.
_INPUT = re.compile(r"^(request\.(json|form|args|files|values|get_json|cookies|headers|data|body|POST|GET|query_params)"
                    r"|req\.(body|query|params|cookies|headers|files))\b")
_ENV = re.compile(r"^(os\.environ|os\.getenv|environ|getenv|process\.env)\b")
# Marks the chart proves on a function (marks.py): reaching out weighs behaviour.
_MARK_WEIGHT = {"calls out": "calls out (network or another program)", "model": "calls an AI model"}
_MARK_PLAIN = {"calls out": "reaches outside the program, over the network or by running another program",
               "model": "calls an AI model"}
_NODE_BUILTINS = {
    "assert", "buffer", "child_process", "crypto", "dns", "events", "fs", "http", "https", "net", "os", "path",
    "process", "querystring", "readline", "stream", "timers", "url", "util", "worker_threads", "zlib",
}
_URL = re.compile(r"https?://([A-Za-z0-9.-]+)")


def _address(text):
    """The scheme and host of a string that is one web address and nothing else ("" for prose), for fullmatch."""
    match = re.fullmatch(r"\s*(https?://[A-Za-z0-9.-]+)(?::\d+)?(?:[/?#]\S*)?\s*", text)
    return match.group(1) if match else ""
# Addresses that are not a service the code talks to: this computer, examples, XML namespaces.
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "example.com", "example.org", "www.w3.org"}


def kind(path):
    """What a changed path is: "python", "javascript", "test", "manifest", "page", "docs", "style", "lock" or "other"."""
    path = PurePosixPath(path)
    folders = path.parts[:-1]
    if any(part in _TEST_DIRS for part in folders):  # a test fixture's manifest is a test too
        return "test"
    if path.name in _LOCKS:
        return "lock"
    if path.name in ("pyproject.toml", "package.json") or path.name.startswith("requirements") and path.suffix == ".txt":
        return "manifest"
    if path.suffix == ".py":
        if built._is_test_file(path):
            return "test"
        return "other" if any(p in built._SKIP_DIRS or p.startswith(".") for p in folders) else "python"
    if path.suffix in javascript.PARSERS:
        if any(s in path.name for s in (".test.", ".spec.")) or path.name.startswith("test_") or path.stem.endswith(("_test", "-test")):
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


def _empty():
    """The facts of a file that is not there. defs: {qualified name: (shape with strings, shape without)};
    calls: {(owner, resolved callee)}; names: {bound name: (module, name in it)}; access: {(owner, kind, what)};
    sensitive: owners that handle login, secrets or user input; fails: Counter per owner; lines: {qualified name:
    the line its definition starts on}; uses: {qualified name: the names worth teaching its Python code uses}; kinds:
    {qualified name: "class" or "function"}."""
    return {"exact": "", "shape": "", "defs": {}, "lines": {}, "uses": {}, "kinds": {}, "calls": set(), "imports": set(), "names": {}, "routes": set(),
            "fails": Counter(), "hosts": set(), "marks": Counter(), "access": set(), "sensitive": set(), "toplevel": ""}


def _resolve(names, callee):
    """`module:name.rest` for a callee whose first name an import binds, else the callee as written."""
    head, _, rest = callee.partition(".")
    if head not in names:
        return callee
    module, original = names[head]
    return f"{module}:{original}" + (f".{rest}" if original and rest else rest if rest else "")


def _dotted(node):
    """`a.b.c` for a call's callee or an attribute read, or None for anything that is not a plain name chain."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return base and f"{base}.{node.attr}"
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    if isinstance(node, ast.Subscript):
        return _dotted(node.value)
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


def _dump(tree, blank, name=None):
    """A tree's shape as text, on a copy; `name` replaces the name of the definition the tree holds."""
    copy = ast.parse(ast.unparse(tree))
    if name is not None:
        copy.body[0].name = name
    return ast.dump(_Shape(blank).visit(copy))


def _strings(node):
    """The plain strings in an expression (an f-string's text parts too)."""
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _py_route(call, file_name, decorator):
    """"VERB /path" for a route registration: a decorator (@app.get("/x"), @app.route(rule="/x", methods=[...]),
    @router.post(path="/x")), app.add_url_rule("/x", ...), or path("x/", view) in urls.py; else None. Any other
    call with a path-like string (a dictionary's get("/key"), say) is not a route."""
    callee = _dotted(call.func) or ""
    verb = callee.rsplit(".", 1)[-1]
    first = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg in ("rule", "path")), None)
    path = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
    if path is None:
        return None
    if verb in ("path", "re_path") and PurePosixPath(file_name).name == "urls.py":
        return f"PATH /{path.lstrip('^/')}"
    if not (decorator or verb.startswith("add_")) or verb not in _ROUTE_VERBS or "." not in callee or not path.startswith("/"):
        return None
    methods = next((kw.value for kw in call.keywords if kw.arg == "methods"), None)
    listed = sorted(_strings(methods)) if methods is not None else []
    shown = ",".join(m.upper() for m in listed) or verb.upper().replace("ADD_URL_RULE", "ROUTE")
    return f"{shown} {path}"


def _blank(node):
    """An expression's shape with its strings emptied, so a changed message is not a changed condition."""
    return ast.dump(_Shape(True).visit(ast.parse(ast.unparse(node), mode="eval"))) if node is not None else ""


def _module_names(tree):
    """The names a module binds at its top level: its imports, functions, classes and assigned names."""
    found = set()
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(stmt.name)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            found.update((a.asname or a.name).split(".")[0] for a in stmt.names)
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            found.update(n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name))
    return found


def _uses(node, module):
    """The names worth teaching that a definition's code uses (#9492), whole chains only (`a.b.c`, not also `a.b` or
    `a`): the module's own names and imports (`module`) and attributes and calls on them, or on self or cls. Never the
    definition's own parameters and locals, nor a builtin such as len: "path" or "a" is not something to learn."""
    own = {a.arg for n in ast.walk(node) if isinstance(n, ast.arguments)
           for a in (*n.posonlyargs, *n.args, *n.kwonlyargs, *(x for x in (n.vararg, n.kwarg) if x))}
    own |= {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    own |= {n.name for n in ast.walk(node) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not node}
    own -= {name for n in ast.walk(node) if isinstance(n, ast.Global) for name in n.names}
    inner = {id(n.value) for n in ast.walk(node) if isinstance(n, ast.Attribute)}
    chains = {name for n in ast.walk(node) if isinstance(n, (ast.Name, ast.Attribute)) and id(n) not in inner
              and (name := _dotted(n))}
    kept = set()
    for chain in chains:
        root = chain.split(".")[0]
        if root in module and root not in own or "." in chain and root in ("self", "cls"):
            kept.add(chain)
    return kept


class _PythonFacts(ast.NodeVisitor):
    def __init__(self, name, facts, sensitive_names, module=frozenset()):
        self.name, self.facts, self.sensitive_names, self.stack, self.guards = name, facts, sensitive_names, [], []
        self.module = module  # the names the file binds at its top level (#9492)

    def owner(self):
        return ".".join(self.stack) or MODULE

    def _define(self, node):
        qual = ".".join([*self.stack, node.name])
        holder = ast.Module(body=[node], type_ignores=[])
        self.facts["defs"][qual] = (_dump(holder, False, ""), _dump(holder, True, ""))
        self.facts["lines"][qual] = node.lineno
        self.facts["uses"][qual] = _uses(node, self.module)
        self.facts["kinds"][qual] = "class" if isinstance(node, ast.ClassDef) else "function"
        for deco in node.decorator_list:
            if _GUARD.search(_dotted(deco) or ""):
                self.facts["sensitive"].add(qual)
            route = _py_route(deco, self.name, True) if isinstance(deco, ast.Call) else None
            if route:
                self.facts["routes"].add(route)
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _define

    def visit_If(self, node):
        self.visit(node.test)
        self.guards.append(_blank(node.test))
        for child in node.body:
            self.visit(child)
        self.guards[-1] = "not " + self.guards[-1]
        for child in node.orelse:
            self.visit(child)
        self.guards.pop()

    def visit_Subscript(self, node):
        key = node.slice.value if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str) else None
        if key is not None and self._read(node.value, f"[{key}]"):
            self.visit(node.slice)
            return
        self.generic_visit(node)

    def visit_Call(self, node):
        callee = _dotted(node.func)
        if callee:
            self.facts["calls"].add((self.owner(), _resolve(self.facts["names"], callee)))
            first = node.args[0] if node.args else None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                self._read(node.func, f"[{first.value}]")  # os.getenv("KEY"), request.args.get("q"): the key read
            if callee == "input" and "input" not in self.facts["names"]:  # the builtin, as marks.py proves it
                self.facts["access"].add((self.owner(), "input", "input()"))
                self.facts["sensitive"].add(self.owner())
        route = _py_route(node, self.name, False)
        if route:
            self.facts["routes"].add(route)
        if not _DISPLAY.search((callee or "").rsplit(".", 1)[-1]):  # an address the code uses, not one it shows
            for arg in [*node.args, *(kw.value for kw in node.keywords)]:
                for text in _strings(arg):
                    self.facts["hosts"].update(_URL.findall(text))
        self.generic_visit(node)

    def visit_Assign(self, node):  # API_URL = "https://...": a constant a call may use (a whole address, not prose)
        for text in _strings(node.value):  # each string of a dict, list, f-string or sum, as in JavaScript
            if _address(text):
                self.facts["hosts"].update(_URL.findall(text))
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit_Assign(node)
        else:
            self.generic_visit(node)

    def _fail(self, node, how):
        guard = self.guards[-1] if self.guards else ""
        self.facts["fails"][(self.owner(), how, guard)] += 1

    def visit_Raise(self, node):
        self._fail(node, "raise " + _blank(node.exc.func if isinstance(node.exc, ast.Call) else node.exc))
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        self._fail(node, "except " + _blank(node.type))
        self.generic_visit(node)

    def visit_Assert(self, node):
        self._fail(node, "assert " + _blank(node.test))
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if not self._read(node):
            self.generic_visit(node)

    def visit_Name(self, node):
        self._read(node)

    def _read(self, node, key=""):
        """Note a read of user input or the environment (with the key read, when known) or a use of a login or
        payments name; whether `node` was such a read."""
        dotted = _dotted(node) or ""
        head, _, rest = dotted.partition(".")
        if self.facts["names"].get(head, ("",))[0] == "os":  # `import os as system`, `from os import getenv as get`
            original = self.facts["names"][head][1]
            dotted = ".".join(p for p in ("os", original, rest) if p)
        what = "input" if _INPUT.match(dotted) else "env" if _ENV.match(dotted) else None
        if what:
            self.facts["access"].add((self.owner(), what, dotted + key))
            self.facts["sensitive"].add(self.owner())
        elif dotted.split(".")[0] in self.sensitive_names:
            self.facts["sensitive"].add(self.owner())
        return what is not None


def _python(name, text):
    """What a Python file holds, or None when Python does not accept it."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):  # governance: allow-silent SF002: unreadable code is said by the caller, which teaches it
        return None
    facts = {**_empty(), "exact": _dump(tree, False), "shape": _dump(tree, True)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            facts["imports"].update(alias.name for alias in node.names)
            facts["names"].update({alias.asname or alias.name.split(".")[0]: (alias.asname and alias.name or alias.name.split(".")[0], "") for alias in node.names})
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            facts["imports"].add(module)
            facts["names"].update({alias.asname or alias.name: (module, alias.name) for alias in node.names})
    sensitive = {bound for bound, (module, original) in facts["names"].items()
                 if _sensitive(module) or _sensitive(f"{module}.{original}")}

    def handles(stmt):  # a statement outside any function that uses login or payments code, or reads env or input
        dotted = [_dotted(n) or "" for n in ast.walk(stmt) if isinstance(n, (ast.Name, ast.Attribute))]
        return any(d.split(".")[0] in sensitive or _INPUT.match(d) or _ENV.match(d) for d in dotted)

    facts["toplevel"] = "\n".join(  # those statements, strings emptied
        _dump(ast.Module(body=[s], type_ignores=[]), True) for s in tree.body
        if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)) and handles(s)
    )
    _PythonFacts(name, facts, sensitive, _module_names(tree)).visit(tree)
    box = built.python_file(name, text.encode("utf-8", "replace"))
    for child in box.get("children", []):
        facts["marks"].update(child[KEY].get("badges", []))
    return facts


def _js_leaves(node, blank, skip=None):
    """The tokens under `node` without comments; with `blank`, strings and JSX text are one placeholder each.
    `skip` is a name token left out (a definition's own name)."""
    out, todo = [], [node]
    while todo:
        cur = todo.pop()
        if cur.type == "comment":
            continue
        if blank and cur.type in ("string", "template_string", "jsx_text"):
            out.append('""' if cur.type != "template_string" else "`" + "".join(
                s.text.decode("utf-8", "replace") for s in cur.named_children if s.type == "template_substitution") + "`")
            continue
        if cur.child_count == 0:
            word = cur.text.decode("utf-8", "replace")
            out.append("" if word == skip and cur.type in ("identifier", "property_identifier", "type_identifier") else word)
        todo.extend(reversed(cur.children))
    return "\x00".join(out)


_JS_DEFS = {"function_declaration", "generator_function_declaration", "class_declaration", "method_definition",
            "abstract_class_declaration"}


def _js_def_name(node):
    """The name a definition node gives (a function, class or method, or a variable holding a function), else None."""
    if node.type in _JS_DEFS:
        return javascript._word(node.child_by_field_name("name")) or None
    # const f = () => {}, exports.f = function () {}, module.exports = { f: function () {} }
    fields = {"variable_declarator": ("name", "value"), "assignment_expression": ("left", "right"), "pair": ("key", "value")}
    if node.type in fields:
        left, right = (node.child_by_field_name(f) for f in fields[node.type])
        if right is None or right.type not in javascript.FUNCTIONS | javascript.CLASSES or left is None:
            return None
        if left.type == "member_expression":
            left = left.child_by_field_name("property")
        word = javascript._word(left).strip("'\"")
        return word if word and left.type in ("identifier", "property_identifier", "string") else None
    return None


def _js_function_body(node):
    """The node a definition's code is in: the function itself for a variable, assignment or object property."""
    return node.child_by_field_name({"variable_declarator": "value", "assignment_expression": "right", "pair": "value"}.get(node.type, "")) or node


def _js_guard(node):
    """The condition (strings emptied) of the nearest `if` a node sits under, within its function, else ""."""
    cur = node.parent
    while cur is not None and cur.type not in javascript.FUNCTIONS and cur.type != "method_definition":
        if cur.type == "if_statement":
            condition = _js_leaves(cur.child_by_field_name("condition"), True)
            inside = cur.child_by_field_name("consequence")
            under = node.start_byte >= inside.start_byte and node.end_byte <= inside.end_byte if inside is not None else True
            return condition if under else f"not {condition}"
        cur = cur.parent
    return ""


def _js_receiver_routes(callee):
    """Whether a member call's object is named like a web app or router (app, router, api, server, ...Router)."""
    receiver = "".join(javascript._word(callee.child_by_field_name("object")).split()).rsplit(".", 1)[-1]  # this.router
    return bool(re.fullmatch(r"(app|api|server|router|routes|route|r|fastify|hono|express|\w*(Router|router|App|Routes|routes))", receiver))


def _javascript(name, text):
    """What a JavaScript or TypeScript file holds, or None when it does not parse."""
    try:
        box, _defs, _local, _exports, imports, _counts, _assigned = javascript._file(name, text.encode("utf-8"))
    except PlanError:  # governance: allow-silent SF002: unreadable code is said by the caller, which teaches it
        return None
    root = javascript._tree(PurePosixPath(name).suffix, text.encode("utf-8"))
    facts = {**_empty(), "exact": _js_leaves(root, False), "shape": _js_leaves(root, True)}
    facts["imports"] = {spec for spec, _ in imports}
    facts["names"] = {local: (spec, exported) for spec, bindings in imports for local, exported in bindings.items()}
    sensitive = {local for local, (spec, _) in facts["names"].items() if _sensitive(spec)}

    def handles(stmt):  # a statement outside any function that uses login or payments code, or reads env or input
        words = _js_leaves(stmt, False).split("\x00")
        joined = "".join(words)
        return bool(sensitive & set(words)) or "process.env" in joined or bool(re.search(r"\breq\.(body|query|params|cookies)", joined))

    facts["toplevel"] = "\x01".join(  # those statements, strings emptied
        _js_leaves(c, True) for c in root.named_children
        if c.type not in (*_JS_DEFS, "import_statement") and handles(c)
        and not (c.type == "export_statement" and any(d.type in _JS_DEFS for d in c.named_children))
    )
    for child in box.get("children", []):
        facts["marks"].update(child[KEY].get("badges", []))

    def visit(node, stack):
        own = _js_def_name(node)
        if own:
            stack = [*stack, own]
            body = _js_function_body(node)
            facts["defs"][".".join(stack)] = (_js_leaves(body, False, own), _js_leaves(body, True, own))
            facts["lines"][".".join(stack)] = node.start_point[0] + 1
            facts["kinds"][".".join(stack)] = "class" if "class" in node.type else "function"
        owner = ".".join(stack) or MODULE
        spelled = ""
        if node.type == "call_expression":
            callee = node.child_by_field_name("function")
            if callee is not None and callee.type in ("identifier", "member_expression"):
                spelled = "".join(callee.text.decode("utf-8", "replace").split())  # `lib . run` is `lib.run`
                facts["calls"].add((owner, _resolve(facts["names"], spelled)))
                if _GUARD.search(spelled.split(".")[0]):
                    facts["sensitive"].add(owner)
            route = _js_route(node)
            if route:
                facts["routes"].add(route)
                args = node.child_by_field_name("arguments")
                if any(a.type == "identifier" and _GUARD.search(javascript._word(a)) for a in args.named_children):
                    facts["sensitive"].add(owner)  # a route behind a login middleware
        if node.type in ("call_expression", "new_expression", "variable_declarator"):
            shown = spelled.startswith("console.") or _DISPLAY.search(spelled.rsplit(".", 1)[-1])
            held = node.child_by_field_name("value" if node.type == "variable_declarator" else "arguments")
            for part in javascript._walk(held, True) if held is not None and not shown else ():
                text = part.text.decode("utf-8", "replace") if part.type == "string_fragment" else ""
                if text and (node.type != "variable_declarator" or _address(text)):
                    facts["hosts"].update(_URL.findall(text))
        if node.type == "throw_statement":
            thrown = node.named_children[0] if node.named_children else None
            made = thrown.child_by_field_name("constructor") if thrown is not None and thrown.type == "new_expression" else thrown
            facts["fails"][(owner, "throw " + (_js_leaves(made, True) if made is not None else ""), _js_guard(node))] += 1
        elif node.type == "catch_clause":
            facts["fails"][(owner, "catch", _js_guard(node))] += 1
        elif node.type in ("member_expression", "identifier") and node.parent is not None and node.parent.type != "member_expression":
            spelled = node.text.decode("utf-8", "replace")
            what = "input" if _INPUT.match(spelled) else "env" if _ENV.match(spelled) else None
            if what:
                facts["access"].add((owner, what, spelled))
                facts["sensitive"].add(owner)
            elif spelled.split(".")[0] in sensitive:
                facts["sensitive"].add(owner)
        for child in node.named_children:
            visit(child, stack)

    visit(root, [])
    return facts


def _js_route(call):
    """"GET /path" for app.get("/path", handler) and the like, else None."""
    callee, args = call.child_by_field_name("function"), call.child_by_field_name("arguments")
    if callee is None or callee.type != "member_expression" or args is None or not args.named_children:
        return None
    verb = javascript._word(callee.child_by_field_name("property"))
    first = args.named_children[0]
    path = javascript._word(first)[1:-1] if first.type == "string" else ""
    if verb not in _ROUTE_VERBS or not path.startswith("/") or not _js_receiver_routes(callee):
        return None  # a Map's get("/key") is not a route
    return f"{verb.upper()} {path}"


# ----- comparing the two sides of one file


def _names(names, one, many):
    """`one name` or `many name, name` for the plain form of a reason; code outside any function is named in words."""
    fns = [n for n in names if n not in (MODULE, TOP)]
    said = [f"{one if len(fns) == 1 else many} {', '.join(fns)}"] if fns else []
    return " and in ".join([*said, *(["the file's top-level code"] if {MODULE, TOP} & set(names) else [])])


def _key(dotted):
    """The setting or field name a read names (`os.getenv[K2]`, `process.env.K2`), or None when it names none."""
    found = re.search(r"\[([^\]]+)\]$", dotted) or re.fullmatch(r"(?:process\.env|os\.environ)\.(\w+)", dotted)
    return found.group(1) if found else None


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


def _renames(old, new):
    """{new name: old name} for definitions that went and came back under another name with the same body."""
    gone = {n: body for n, body in old["defs"].items() if n not in new["defs"]}
    came = {n: body for n, body in new["defs"].items() if n not in old["defs"]}
    found = {}
    for name, body in came.items():
        twin = next((g for g, b in gone.items() if b[0] == body[0] and g not in found.values()), None)
        if twin:
            found[name] = twin
    return found


def _stem(module):
    """The last name in an import's path: "a" for "a", ".a", "pkg.a", "./a" or "./a.js"; "foo.service" for
    "./foo.service"; "utils" for "./utils" (whose file may be utils/index.js)."""
    if "/" in module:  # a JavaScript path: its last segment, less a code file's suffix
        last = module.rstrip("/").rsplit("/", 1)[-1]
        suffix = PurePosixPath(last).suffix
        return last[: -len(suffix)] if suffix in javascript.PARSERS else last
    return module.strip(".").rsplit(".", 1)[-1]  # a Python module


def _file_stems(path):
    """The names an import may reach `path` by: its stem, and its folder's name for an index.js or __init__.py."""
    path = PurePosixPath(path)
    return {path.stem, path.parent.name} if path.stem in ("index", "__init__") else {path.stem}


def _between_parts(facts, local, own_renames, renamed):
    """{(owner, target)} of calls whose target an import from the project's own code binds. A definition this commit
    renamed is put back under its old name (in the file it is in, `renamed` keyed by (file stem, new name)), so a
    rename and its callers alone change nothing; `own_renames` does the same for this file's own callers."""
    found = set()
    for owner, callee in facts["calls"]:
        module, colon, rest = callee.partition(":")
        if not colon or not _own_module(module, local):
            continue
        name, dot, tail = rest.partition(".")
        name = renamed.get((_stem(module), name), name)
        found.add((own_renames.get(owner, owner), f"{module}:{name}{dot}{tail}"))
    return found


def _compare(path, old, new, local, known, renamed):
    """[(weight, why)] for one code file changed from `old` facts to `new` facts (None: no file on that side).
    `known(package)` says whether the project imported that package before; `renamed` maps new names to old ones
    for every definition this commit renamed."""
    is_new = old is None
    found = [("big", f"new part: {path}", "It is a new file of code.")] if is_new else []
    old = old or _empty()
    renames = _renames(old, new)
    back = lambda name: renames.get(name, name)
    added = [n for n in new["defs"] if n not in old["defs"] and n not in renames]
    removed = [n for n in old["defs"] if n not in new["defs"] and n not in renames.values()]
    if added and not is_new:  # a new file's functions are its new part
        found.append(("behaviour", f"new function: {', '.join(sorted(added))} in {path}",
                      f"It adds {_names(sorted(added), 'a new function', 'new functions')}."))
    found.extend(("big", f"new route: {route} in {path}", f"It adds a new web address the program answers: {route}.")
                 for route in sorted(new["routes"] - old["routes"]))
    imported = new["imports"] - old["imports"]
    found.extend(  # this file now touches login or payments
        ("big", f"login or payments code: {spec} in {path}", f"It now uses login or payment code ({spec}).")
        for spec in sorted(s for s in imported if _sensitive(s))
    )
    fresh = {_outside(spec, local) for spec in imported if not _sensitive(spec)} - {None}
    found.extend(  # new to the project, not just to this file
        ("behaviour", f"new outside package: {package} in {path}",
         f"It uses an outside package the project did not use before: {package}.")
        for package in sorted(p for p in fresh if not known(p))
    )
    reads = {(what, dotted) for _, what, dotted in new["access"]} - {(what, dotted) for _, what, dotted in old["access"]}
    for what, dotted in sorted(reads):
        words = "takes user input" if what == "input" else "reads a secret or setting from the environment"
        key = _key(dotted)
        if what == "input":
            plain = f"It now reads what a person sends in{f' (the field {key})' if key else ''}."
        else:
            plain = f"It now reads the setting {key}." if key else "It now reads a secret or setting from outside the code."
        found.append(("big", f"{path} now {words}: {dotted}", plain))
    # A function that handles login, secrets or user input, whose code (not its wording) changed or went.
    touched = sorted(
        name for name in new["sensitive"] | old["sensitive"]
        if name != MODULE and (old["defs"].get(back(name), (None, None))[1] != new["defs"].get(name, (None, None))[1])
        and back(name) in old["defs"]
    )
    if MODULE in new["sensitive"] | old["sensitive"] and old["toplevel"] != new["toplevel"] and not is_new:
        touched.append(TOP)
    if touched:
        found.append(("big", f"changed code that handles login, secrets or user input: {', '.join(touched)} in {path}",
                      f"Login, secrets or user input code changed in {_names(touched, 'the function', 'the functions')}."))
    for mark, words in _MARK_WEIGHT.items():
        if new["marks"][mark] > old["marks"][mark]:
            found.append(("behaviour", f"{path} now {words}", f"It now {_MARK_PLAIN[mark]}."))
    hosts = {h for h in new["hosts"] - old["hosts"] if h not in _LOCAL_HOSTS}
    if hosts:
        found.append(("behaviour", f"new outside service: {', '.join(sorted(hosts))} in {path}",
                      f"It now uses a web address it did not use before: {', '.join(sorted(hosts))}."))
    # A failure path is its function, its kind (raise X, except Y, assert ..., throw, catch) and the condition it is
    # under, strings emptied: a new one, or one under a changed condition, is new; a changed message is not.
    pairs = {**{new_name: old_name for (_, new_name), old_name in renamed.items()}, **renames}

    def unrenamed(text):  # a condition that only calls a renamed function by its new name is the same condition
        for new_name, old_name in pairs.items():
            text = text.replace(f"id='{new_name}'", f"id='{old_name}'").replace(f"\x00{new_name}\x00", f"\x00{old_name}\x00")
        return text

    failing = sorted({
        owner for (owner, how, guard), count in new["fails"].items()
        if count > old["fails"][(back(owner), unrenamed(how), unrenamed(guard))]
    })
    if failing:
        found.append(("behaviour", f"new failure path (raise/throw or except/catch) in {', '.join(failing)} ({path})",
                      f"It adds a new way to stop with an error, or to catch one, in {_names(failing, 'the function', 'the functions')}."))
    now, before = _between_parts(new, local, renames, renamed), _between_parts(old, local, {}, {})
    if now != before and not is_new:
        moved = sorted({target for _, target in now ^ before})
        found.append(("behaviour", f"calls between parts changed: {', '.join(moved[:4])} in {path}",
                      f"It changes which code in other files it uses: {', '.join(moved[:4])}."))
    if found:
        return found
    if old["exact"] == new["exact"]:
        return [("code", f"comments or formatting only: {path}", "Only comments or spacing changed.")]
    if renames:
        pairs = ", ".join(f"{old_name} to {new_name}" for new_name, old_name in sorted(renames.items()))
        return [("code", f"renamed {pairs} in {path}", f"It renames {pairs}.")]
    if old["shape"] == new["shape"]:
        return [("code", f"wording only: {path}", "Only wording changed.")]
    if removed:
        return [("code", f"removed {', '.join(sorted(removed))} from {path}", f"It removes {', '.join(sorted(removed))}.")]
    return [("code", f"changed code inside existing functions: {path}", "Code inside functions it already had changed.")]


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
        return [("", f"config: {path}", "")]
    found = [("big", f"new command: {command} ({path})", f"It adds a new command you can run: {command}.")
             for command in sorted(set(new[1]) - set(old[1]))]
    found.extend(
        ("behaviour", f"command {command} now runs {new[1][command]} ({path})", f"The command {command} now runs {new[1][command]}.")
        for command in sorted(c for c in set(new[1]) & set(old[1]) if new[1][c] != old[1][c])
    )
    runtime = sorted(name for name, dev in new[0].items() if name not in old[0] and not dev)
    if runtime:
        found.append(("behaviour", f"new outside package: {', '.join(runtime)} ({path})",
                      f"It adds outside packages the program needs: {', '.join(runtime)}."))
    return found or [("", f"config with no new package or command: {path}", "")]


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


def _difference(these, those):
    """The names in `these` that `those` does not use at all, sorted: not one `those` still reaches into (plan, while
    plan.read_text is still used), and not one whose leading part is listed too (OLD_PLAN covers OLD_PLAN.exists)."""
    left = {n for n in these - those if not any(u.startswith(n + ".") for u in those)}
    return [n for n in sorted(left) if not any(n.startswith(other + ".") for other in left)]


def _functions(old, new):
    """[{"name", "line", "how", "kind"}] for the definitions in `new` that are new ("new") or whose code changed
    ("changed") since `old`, in line order, then those `old` had that `new` does not ("removed", at their old line;
    `new` None for a deleted file); a definition only renamed, or only reworded in its comments, is none of these. A
    changed Python one also lists the names its code no longer uses ("gone") and now uses ("added"), for the merge
    question (#9492). `kind` is "class" or "function"."""
    old, new = old or _empty(), new or _empty()
    renames = _renames(old, new)
    found = []
    for name, (exact, _shape) in new["defs"].items():
        was = renames.get(name, name)
        before = old["defs"].get(was)
        if before is None or before[0] != exact:
            fn = {"name": name, "line": new["lines"].get(name), "how": "new" if before is None else "changed",
                  "kind": new["kinds"].get(name, "function")}
            if before is not None and name in new["uses"]:
                then, now = old["uses"].get(was, set()), new["uses"][name]
                fn.update(gone=_difference(then, now), added=_difference(now, then))
            found.append(fn)
    kept = set(renames.values())
    removed = [{"name": name, "line": old["lines"].get(name), "how": "removed", "kind": old["kinds"].get(name, "function")}
               for name in old["defs"] if name not in new["defs"] and name not in kept
               and not any(name.startswith(other + ".") for other in old["defs"] if other not in new["defs"] and other not in kept)]
    def key(f):
        return f["line"] or 0, f["name"]

    return sorted(found, key=key) + sorted(removed, key=key)


def classify(root, start, end):
    """{"weight": "big"|"behaviour"|"code"|"", "reasons": [(weight, why)], "files": {path: {"reasons": [(weight,
    why, plain)], "functions": [...]}}, "added": [paths new in it]} for the change start..end. Every reason belongs to one changed file, so a
    lesson can show, for a file in no charted part, why it was opened and which functions changed (#9399). `plain`
    says the same for a newcomer, without the file's name the lesson already shows beside it (#9400)."""
    root = Path(root)
    for sha in (start, end):
        if not isinstance(sha, str) or not changes.SHA.fullmatch(sha):
            raise PlanError(f"not a full commit id: {sha!r}")
    files, code, seen, added = {}, [], {}, []

    def note(path, *found):
        files.setdefault(path, {"reasons": [], "functions": []})["reasons"].extend(found)

    for status, old_path, new_path in _diff(root, start, end):
        path = new_path or old_path
        if old_path is None:
            added.append(path)
        what = kind(path)
        if what in ("python", "javascript"):
            if status.startswith("R100") and kind(old_path) == what:
                note(path, ("code", f"moved {old_path} to {new_path}", f"It moved here from {old_path}."))
            elif new_path is None:
                note(path, ("code", f"removed {old_path}", "This file was deleted."))
                gone = (_python if what == "python" else _javascript)(old_path, _show(root, start, old_path) or "")
                files[path]["functions"] = _functions(gone, None)  # every definition it held, removed (#9492)
            else:
                read = _python if what == "python" else _javascript
                new = read(new_path, _show(root, end, new_path))
                # A file that was a test (or other) before and is code now is a new part.
                old_text = _show(root, start, old_path) if old_path and kind(old_path) == what else None
                old = read(old_path, old_text) if old_text is not None else None
                if new is None or old_text is not None and old is None:
                    note(path, ("behaviour", f"the parser could not read {path}, so it is taught",
                                "Meet Your Code could not read this file, so it shows the change in case it matters."))
                else:
                    code.append((path, old, new))
        elif what == "manifest":
            old_text = _show(root, start, old_path) if old_path else None
            new_text = _show(root, end, new_path) if new_path else None
            note(path, *_compare_manifest(path, old_text, new_text))
        elif what == "page" and old_path is None:
            note(path, ("big", f"new page: {path}", "It is a new web page."))
        else:
            words = {"test": "tests only", "docs": "docs or wording", "style": "styles", "lock": "lock file",
                     "page": "page wording or markup"}.get(what, "config or other files")
            note(path, ("", f"{words}: {path}", ""))
    if code:
        local = _local_names(root, end)

        def known(package):
            if package not in seen:
                seen[package] = _imported_at(root, start, package, local)
            return seen[package]

        # Renames in any file of the commit, by last name, so callers updated with them are not a change.
        renamed = {}
        for path, old, new in code:
            for new_name, old_name in _renames(old or _empty(), new).items():
                for stem in _file_stems(path):
                    renamed[(stem, new_name.rsplit(".", 1)[-1])] = old_name.rsplit(".", 1)[-1]
        for path, old, new in code:
            note(path, *_compare(path, old, new, local, known, renamed))
            files[path]["functions"] = _functions(old, new)
    # Files without code first, as they were always listed, then the code files.
    compared = [path for path, _, _ in code]
    order = [p for p in files if p not in compared] + compared
    reasons = [(weight, why) for path in order for weight, why, _ in files[path]["reasons"]]
    weights = {weight for weight, _ in reasons}
    top = next((w for w in ("big", "behaviour", "code") if w in weights), "")
    return {"weight": top, "reasons": reasons, "files": files, "added": added}


def uncharted(verdict, paths):
    """[{"file", "functions", "reasons", "plain"}] for each of `paths` (changed files the overview puts in no part)
    that the parser has something to say about in classify's `verdict`: its new or changed functions with their lines,
    and why the change weighs what it does, in classify's words (`reasons`) and in plain ones (`plain`, #9400). A file
    only tests, docs or styles touched says nothing and is left out."""
    found = []
    for path in paths:
        facts = verdict["files"].get(path) or {"reasons": [], "functions": []}
        weighed = [(why, plain) for weight, why, plain in facts["reasons"] if weight]
        if weighed or facts["functions"]:
            found.append({"file": path, "functions": facts["functions"], "reasons": [why for why, _ in weighed],
                          "plain": [plain for _, plain in weighed]})
    return found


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
