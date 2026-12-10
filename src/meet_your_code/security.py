"""Plain and Expert sentences for facts the parser proved on a box. Working, the middle
level, is not written here. The sentences are these ones: a model does not rephrase them.

A timeout is mentioned only when this call shows one, or when its absence is proved. Its
seconds are known only from a number written in the call, or from a module or class constant
assigned that number once and never rebound in this file, read by Python's scoping rule. This
is a per-file proof: another module that patches the constant at run time is not seen.
A network call is a request. It sends data only when a body, files, or data argument is there,
and it is outside only when a literal host is public. Argument values other than an
environment name, a prompt, or a URL host are not shown.
"""

import ast
import ipaddress
from urllib.parse import urlparse

from meet_your_code.built import COND, _scoped, imported, one_name, pattern
from meet_your_code.marks import call_arguments, layer, reaches_out, reads_env, resolve

_HTTP = ("request", "get", "post", "put", "patch", "delete", "head", "options", "send")
_ENV_KEY_OP = ("get", "pop", "setdefault", "getenv")
_ENV_OP = (*_ENV_KEY_OP, "update", "items", "values", "keys", "copy", "environ")
_RUN_TIMEOUT = ("run", "call", "check_call", "check_output")  # Popen has no timeout argument
_DATA = ("post", "put", "patch")  # the second positional argument is the body
# Modules whose calls can wait on the network or a command. A call into one that is neither
# known to take a timeout nor known not to wait counts as a wait of unknown length.
_WAIT_ROOTS = (
    ("requests",), ("httpx",), ("urllib", "request"), ("http", "client"), ("socket",),
    ("subprocess",), ("os", "system"), ("os", "popen"), ("smtplib",), ("imaplib",),
    ("ssl", "get_server_certificate"),
)
_NO_WAIT = {
    ("urllib", "request", "Request"), ("urllib", "request", "build_opener"),
    ("requests", "Session"), ("httpx", "Timeout"), ("socket", "socket"),
}
# A connection whose timeout every later method on it keeps, unless settimeout changes it.
_CARRIES = {
    ("smtplib", "SMTP"), ("smtplib", "SMTP_SSL"), ("imaplib", "IMAP4"), ("imaplib", "IMAP4_SSL"),
    ("socket", "create_connection"),
}
_RESET = ("settimeout", "setblocking")
# A method of one of these names, on an object this file cannot trace, may wait with no limit.
_BLOCKING = (
    *_HTTP, "stream", "urlopen", "open", "wait", "communicate", "recv", "recv_into", "recvfrom",
    "accept", "connect", "connect_ex", "sendall", "sendto", "sendmail", "send_message", *_RESET,
    "login", "starttls", "getresponse",
)
_SCOPES = ("lambda", "list_comprehension", "set_comprehension", "dictionary_comprehension", "generator_expression")


def string_literal(node):
    """The string this node writes, or None when it is not one plain string."""
    if node is None or node.type != "string":
        return None
    value = None
    try:
        value = ast.literal_eval(node.text.decode())
    except (SyntaxError, ValueError):
        value = None
    return value if isinstance(value, str) and value else None


def _number(node):
    """The int or float this literal writes, or None. 10j and True are not numbers here."""
    if node is None or node.type not in ("integer", "float"):
        return None
    num = None
    try:
        num = int(node.text.decode(), 0) if node.type == "integer" else float(node.text.decode())
    except ValueError:  # governance: allow-silent SF002: text that is not a plain number literal is not a proven value
        num = None
    return num


def _assigned_value(node):
    """One string, one number, or a tuple of strings. None for anything mixed or repeated."""
    lit = string_literal(node)
    if lit:
        return lit
    num = _number(node)
    if num is not None:
        return num
    if node is None or node.type not in ("tuple", "list"):
        return None
    texts = []
    for child in node.named_children:
        text = string_literal(child)
        if not text:
            return None
        texts.append(text)
    return tuple(texts) if texts else None


def _bindings(nodes, read_value, initial=()):
    """Map every name bound in `nodes` to its single unconditional value, or None when banned."""
    found = {name: None for name in initial}

    def ban(names):
        for name in names:
            found[name] = None

    def walk(node, conditional):
        kind = node.type
        if kind in ("function_definition", "class_definition"):
            name = node.child_by_field_name("name")
            if name is not None:
                ban([name.text.decode()])
            # `global X` or `nonlocal X` in a def rebinds X out here.
            ban([*_found(node, "global_statement"), *_found(node, "nonlocal_statement")])
            return
        if kind in ("delete_statement", "case_pattern", "global_statement", "nonlocal_statement", "type_alias_statement"):
            ban(_found(node, "identifier"))
            return
        if kind == "decorated_definition":
            inner = node.child_by_field_name("definition")
            if inner is not None:
                walk(inner, conditional)
            return
        if kind in ("import_statement", "import_from_statement"):
            star = any(child.type == "wildcard_import" for child in node.named_children)
            ban(list(found) if star else imported(node))  # `import *` may rebind any name before it
            return
        targets = _targets(node)
        if kind == "assignment":
            value = node
            while value is not None and value.type == "assignment":
                value = value.child_by_field_name("right")
            single = len(targets) == 1 and targets[0].type == "identifier"
            lit = read_value(value) if single and not conditional else None
            if lit is None or targets[0].text.decode() in found:
                ban(name for target in targets for name in _found(target, "identifier"))
            else:
                found[targets[0].text.decode()] = lit
            if value is not None:
                ban(_found(value, "named_expression"))  # a walrus on the right binds too
            return
        ban(name for target in targets for name in _found(target, "identifier"))
        if kind == "for_statement":
            conditional = True
        nested = conditional or kind in COND
        for child in node.named_children:
            walk(child, nested)

    for node in nodes:
        walk(node, False)
    return found


def _targets(node):
    """The subtrees this statement binds or deletes: every target of an assignment chain, an
    augmented assignment, a walrus, a for or comprehension target, a with/except `as`, a del."""
    kind = node.type
    if kind == "assignment":
        found, cur = [], node
        while cur is not None and cur.type == "assignment":
            left = cur.child_by_field_name("left")
            found += [left] if left is not None else []
            cur = cur.child_by_field_name("right")
        return found
    field = {"augmented_assignment": "left", "for_statement": "left", "for_in_clause": "left", "named_expression": "name"}.get(kind)
    if field is not None:
        target = node.child_by_field_name(field)
        return [target] if target is not None else []
    return [node] if kind in ("as_pattern_target", "delete_statement") else []


def _found(node, kind):
    """Names under `node`: each identifier, or each name a `global` or `nonlocal` statement declares."""
    stack, names = [node], []
    while stack:
        cur = stack.pop()
        if cur.type == kind:
            items = [cur] if kind == "identifier" else cur.named_children
            names.extend(c.text.decode() for c in items if c.type == "identifier")
        stack.extend(cur.named_children)
    return names


def assigned(nodes):
    """name -> one top-level string, number, or tuple of strings. A second binding, `+=`,
    unpacking, `as`, `del`, a match capture, or `global` in any def drops it."""
    return {name: value for name, value in _bindings(nodes, _assigned_value).items() if value is not None}


def constants(nodes):
    """name -> string for one top-level assignment of a string. A second binding drops it."""
    return {name: value for name, value in assigned(nodes).items() if isinstance(value, str)}


# What a function binds depends only on its own source, so it is worked out once per text: a
# big project visits the same nested function once for every box that holds it.
_LOCAL_BINDINGS: dict = {}


def _fn_local(fn):
    """Map every name bound inside function `fn` to its single unconditional string literal, or
    None. A local number is not read: a call above its assignment would see no value at all."""
    key = fn.text
    local = _LOCAL_BINDINGS.get(key)
    if local is None:
        if len(_LOCAL_BINDINGS) > 20_000:
            _LOCAL_BINDINGS.clear()
        head = fn.child_by_field_name("parameters")
        params = [name for child in (head.named_children if head is not None else ()) if (name := one_name(child))]
        body = fn.child_by_field_name("body")
        local = _bindings(body.named_children if body is not None else (), string_literal, initial=params)
        _LOCAL_BINDINGS[key] = local
    return local


def _fn_constants(fn, outer):
    """outer, minus every name this function binds, plus one direct assignment of a string."""
    local = _fn_local(fn)
    kept = {name: text for name, text in outer.items() if name not in local}
    kept.update({name: text for name, text in local.items() if text is not None})
    return kept


def _extended(fun, scope):
    """resolve, and also obj().attr when obj() itself resolves. build_opener().open is that open."""
    path = resolve(fun, scope)
    if path is not None or fun is None or fun.type != "attribute":
        return path
    obj, attr = fun.child_by_field_name("object"), fun.child_by_field_name("attribute")
    if obj is None or obj.type != "call" or attr is None:
        return None
    base = _extended(next(iter(obj.named_children), None), scope)
    return None if base is None else base + (attr.text.decode(),)


def _chain(call, scope):
    """This call, then the call it is a method of. os.getenv("X").strip() yields strip, then getenv."""
    current = call
    while current is not None:
        fun = next(iter(current.named_children), None)
        yield current, fun, _extended(fun, scope)
        if fun is None or fun.type != "attribute":
            return
        obj = fun.child_by_field_name("object")
        current = obj if obj is not None and obj.type == "call" else None


def _label(fun):
    """The callee's names, without its argument values. urllib.request.urlopen, not the URL."""
    if fun is None:
        return ""
    if fun.type == "identifier":
        return fun.text.decode()
    if fun.type == "attribute":
        obj, attr = fun.child_by_field_name("object"), fun.child_by_field_name("attribute")
        attr_name = attr.text.decode() if attr is not None else ""
        if obj is not None and obj.type == "call":
            return f"{_label(next(iter(obj.named_children), None))}.{attr_name}"
        if obj is not None and obj.type in ("attribute", "identifier"):
            return f"{_label(obj)}.{attr_name}"
    return ""


def _shown(fun, bits):
    """Format callee `fun` with visible argument `bits`, or `(...)` when no argument is shown."""
    name = _label(fun) or "call"
    return f"{name}({', '.join(bits)})" if bits else f"{name}(...)"


def _bound_name(node, local):
    """A string literal, or one assignment of one. None when the node is not a name."""
    if node is None:
        return None
    if node.type == "string":
        return string_literal(node)
    value = local.get(one_name(node) or "")
    return value if isinstance(value, str) else None


def _name_bit(node, found):
    """An environment name or the identifier that holds it. Not a later argument's value."""
    if node is None:
        return None
    if node.type == "string":
        return repr(found) if found else None
    if node.type == "identifier":
        return node.text.decode()
    return None


def _url_text(node, local):
    """A URL string, and whether the call writes it in place. A constant name is not in place."""
    if node is None:
        return None, False
    if node.type == "string":
        return string_literal(node), True
    if node.type == "identifier":
        value = local.get(node.text.decode())
        return (value, False) if isinstance(value, str) else (None, False)
    return None, False


def host_name(text):
    """The host of an http(s) URL string, port removed. None when it is not one."""
    if not isinstance(text, str) or not text:
        return None
    host = None
    try:
        parsed = urlparse(text)
        if parsed.scheme in ("http", "https"):
            host = parsed.hostname
    except ValueError:  # governance: allow-silent SF002: a malformed URL has no host to name, so no fact
        host = None
    return host or None


def local_host(host):
    """True for localhost, a loopback address, 0.0.0.0, or a private address."""
    if not host:
        return False
    if host.lower().rstrip(".") == "localhost":
        return True
    addr = None
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is None:
        return False
    return addr.is_loopback or addr.is_unspecified or addr.is_private


def _module_call(fun, scope):
    """True when the callee is the module or a function imported from it, not a method on a client."""
    if fun is None:
        return False
    if fun.type == "identifier":
        return True
    obj = fun
    while obj is not None and obj.type == "attribute":
        obj = obj.child_by_field_name("object")
    if obj is None or obj.type != "identifier":
        return False
    spec = scope.get(obj.text.decode(), False)
    return isinstance(spec, tuple) and spec[0] in ("mod", "from")


def _timeout_index(path):
    """The 0-based positional index of the `timeout` parameter for `path`, or None if keyword-only."""
    last = path[-1]
    if path[:1] == ("socket",) and last == "create_connection":
        return 1
    if path[:2] == ("urllib", "request") and last in ("urlopen", "open"):
        return 2
    if path == ("http", "client", "HTTPConnection"):
        return 2  # HTTPSConnection takes timeout by keyword only
    if path == ("smtplib", "SMTP"):
        return 3
    if path == ("imaplib", "IMAP4"):
        return 2
    return None  # SMTP_SSL and IMAP4_SSL moved timeout between Python versions: keyword only


def _has_timeout(path):
    """True when this function takes a timeout. Popen and urlretrieve do not."""
    last = path[-1]
    if path[:1] == ("subprocess",) and last in _RUN_TIMEOUT:
        return True
    if path[:1] in {("requests",), ("httpx",)} and last in _HTTP:
        return True
    if path[:2] == ("urllib", "request") and last in ("urlopen", "open"):
        return True
    if path[:1] == ("socket",) and last == "create_connection":
        return True
    if path[:2] == ("http", "client") and last in ("HTTPConnection", "HTTPSConnection"):
        return True
    return path in _CARRIES


def _absence_proves_none(path):
    """True when omitting timeout means there is none. urlopen's default is a timeout, so it is not."""
    last = path[-1]
    if path[:1] == ("requests",) and last in _HTTP:
        return True
    return path[:1] == ("subprocess",) and last in _RUN_TIMEOUT


def _timeout(call, fun, path, scope):
    """passed, none, absent, or None when this call does not prove it."""
    if not _has_timeout(path):
        return None
    node = _timeout_arg(call, path)
    if node is not None:
        return "none" if node.type == "none" else "passed"
    _positional, _named, splat = call_arguments(call)
    if splat or not _module_call(fun, scope) or not _absence_proves_none(path):
        return None
    return "absent"


def _timeout_arg(call, path):
    """The node this call passes as its timeout, by keyword or by position, or None."""
    positional, named, splat = call_arguments(call)
    if "timeout" in named:
        return named["timeout"]
    index = _timeout_index(path)
    if index is not None and not splat and len(positional) > index:
        return positional[index]
    return None


def _seconds(node, local):
    """The positive seconds a timeout argument provably is: a number literal, a constant name
    as `local` reads it, or Class.NAME for a class constant. None for anything else."""
    value = _number(node)
    if node is not None and node.type == "identifier":
        value = local.get(node.text.decode())
    elif node is not None and node.type == "attribute":
        obj, attr = node.child_by_field_name("object"), node.child_by_field_name("attribute")
        holder = local.get(obj.text.decode()) if obj is not None and obj.type == "identifier" else None
        value = holder.get(attr.text.decode()) if isinstance(holder, dict) and attr is not None else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if 0 < value <= 86_400 else None  # more than a day is not a wait worth a sentence


_MODULE_NUMBERS: dict = {}


def _module_numbers(root):
    """name -> number for each module constant, and class name -> {name: number} for a class
    bound once whose body constants nothing in the file sets through an attribute."""
    key = root.text
    known = _MODULE_NUMBERS.get(key)
    if known is not None:
        return known
    if len(_MODULE_NUMBERS) > 2_000:
        _MODULE_NUMBERS.clear()
    nodes = list(root.named_children)
    known = {name: value for name, value in assigned(nodes).items() if isinstance(value, (int, float))}
    classes = [node for node in nodes if node.type == "class_definition"]
    elsewhere = set(_bindings([node for node in nodes if node.type != "class_definition"], _assigned_value))
    elsewhere.update(name for node in classes for name in _found(node, "global_statement"))
    names = [node.child_by_field_name("name").text.decode() for node in classes]
    stored, stack = set(), [root]
    while stack:
        cur = stack.pop()
        inner = _targets(cur)
        while inner:
            part = inner.pop()
            if part.type == "attribute":
                stored.add(part.child_by_field_name("attribute").text.decode())
            inner.extend(part.named_children)
        stack.extend(cur.named_children)
    if _rebinds_freely(root):
        return _MODULE_NUMBERS.setdefault(key, {})  # a name can change in a way no assignment shows
    for node, name in zip(classes, names):
        heads = node.child_by_field_name("superclasses")
        if names.count(name) > 1 or name in elsewhere or (heads is not None and {c.text for c in heads.named_children} - {b"object"}):
            continue  # rebound, or a base (Enum, NamedTuple, a metaclass) that may turn T = 9 into something else
        body = node.child_by_field_name("body")
        found = assigned(body.named_children if body is not None else [])
        known[name] = {attr: value for attr, value in found.items() if isinstance(value, (int, float)) and attr not in stored}
    _MODULE_NUMBERS[key] = known
    return known


def sent_body(call, path):
    """The node passed as this call's body, or None when the call does not send one."""
    if not path:
        return None
    positional, named, _splat = call_arguments(call)
    for key in ("data", "json", "body", "content", "files", "payload"):
        node = named.get(key)
        if node is not None and node.type != "none":
            return node
    last = path[-1]
    if last in _DATA or last in ("urlopen", "Request"):
        if len(positional) > 1 and positional[1].type != "none":
            return positional[1]
    return None


def call_way(path):
    """send, connect, command, or None. The same answer a calls-out fact stores."""
    if not path:
        return None
    last = path[-1]
    if path[:1] == ("subprocess",) or path[:2] == ("os", "system"):
        return "command"
    if path[:1] == ("socket",) and last != "socket":
        return "connect"
    if path[:2] == ("http", "client") and last in ("HTTPConnection", "HTTPSConnection"):
        return "connect"
    if path[:2] == ("http", "client") and last == "request":
        return "send"
    if path[:1] in {("requests",), ("httpx",)} and last in _HTTP:
        return "send"
    if path[:2] == ("urllib", "request") and last in ("urlopen", "urlretrieve", "open", "Request"):
        return "send"
    return None


def _env_how(path):
    """How an `os.environ` method touches the environment: `remove`, `default`, `write`, or `read`."""
    last = path[-1]
    if last == "pop":
        return "remove"
    if last == "setdefault":
        return "default"
    if last == "update":
        return "write"
    return "read"


def _within(node, *kinds):
    """True when `node` sits in the body of one of `kinds`, not in its header or handler."""
    cur = node.parent
    while cur is not None:
        if cur.type in kinds:
            body = cur.child_by_field_name("body")
            if body is not None and body.start_byte <= node.start_byte and node.end_byte <= body.end_byte:
                return True
        cur = cur.parent
    return False


def _is_target(node):
    """True when `node` sits on the left-hand side of an assignment or augmented assignment."""
    parent = node.parent
    if parent is None:
        return False
    kids = list(parent.named_children)
    if parent.type == "augmented_assignment":
        return bool(kids) and node == kids[0]
    return parent.type == "assignment" and len(kids) >= 2 and node in kids[:-1]


def _waits_alone(path):
    """True when this module call is a wait of its own; Request() or an error class is not."""
    if path[0] == "builtin" or path in _NO_WAIT or not any(path[: len(root)] == root for root in _WAIT_ROOTS):
        return False
    return not (path[-1].endswith(("Error", "Exception", "Warning")) or "exceptions" in path)


def _bound_to(call):
    """The name `x = call(...)` or `with call(...) as x` binds, or None."""
    parent = call.parent
    target = None
    if parent.type == "assignment" and len(parent.named_children) == 2 and parent.named_children[1] == call:
        target = parent.named_children[0]
    elif parent.type == "as_pattern":
        held = next((c for c in parent.named_children if c.type == "as_pattern_target"), None)
        target = next(iter(held.named_children), None) if held is not None else None
    return target.text.decode() if target is not None and target.type == "identifier" else None


def _on_wait(cur, scope, local, box):
    """Record in `box` whether this call can wait, and on what timeout. box holds waits, a list of
    {"way", "seconds", "at"}; pending, untraced methods that may wait; and carried, the timeout
    a connection bound once to a name keeps."""
    fun = next(iter(cur.named_children), None)
    path = _extended(fun, scope)
    attr = fun.child_by_field_name("attribute") if fun is not None and fun.type == "attribute" else None
    obj = fun.child_by_field_name("object") if attr is not None else None
    if path is None:
        if attr is not None and attr.text.decode() in _BLOCKING:
            box["pending"].append((obj.text.decode() if obj.type == "identifier" else None, attr.text.decode()))
        return
    if not _waits_alone(path):
        return
    way = "command" if path[0] in ("subprocess", "os") else "network"
    seconds = None
    if _has_timeout(path):
        passed = _timeout(cur, fun, path, scope) == "passed"
        seconds = _seconds(_timeout_arg(cur, path), local) if passed else None
        seconds = None if _root_name(fun) in box["unsafe"] else seconds  # the import may not be the module
        name = _bound_to(cur) if path in _CARRIES else None
        if name is not None:
            box["carried"][name] = None if name in box["carried"] else seconds
    else:
        # requests.get(...).json() and urlopen(...).read() read what the timed call fetched.
        base = _extended(next(iter(obj.named_children), None), scope) if obj is not None and obj.type == "call" else None
        if base is not None and _has_timeout(base) and attr.text.decode() not in _RESET:
            return
    # A bare name may be an alias (`from urllib.request import urlopen as u`): name the real one.
    shown = ".".join(path) if fun.type == "identifier" else _label(fun) or "call"
    box["waits"].append({"way": way, "seconds": seconds, "at": shown})


_ALIAS = object()  # in a box's names: a module name bound to a wait function or module, such as get = requests.get


def _wait_ref(cur, scope):
    """True when `cur` names a function or module that can wait without calling it here:
    map(requests.get, us), g = requests.get, getattr(requests, "get"). It may then be called
    with any timeout. A class or constant (PIPE, TimeoutExpired, Session) is not one."""
    parent = cur.parent
    if cur.type not in ("identifier", "attribute") or parent is None or parent.type == "attribute":
        return False  # part of a longer name, which is checked as a whole
    if parent.type == "call" and parent.named_children[0] == cur:
        return False  # the callee: _on_wait reads the call
    if parent.type == "keyword_argument" and parent.child_by_field_name("name") == cur:
        return False
    path = resolve(cur, scope)
    if path is None or not _waits_alone(path) or path[-1] in ("timeout", "error", "gaierror", "herror"):
        return False
    return not path[-1][:1].isupper() or _has_timeout(path) or path[-1] == "Popen"


def _on_ref(cur, scope, local, box):
    """Record a wait of unknown length for a wait function named here but not called, or for a
    call or mention of a module name bound to one (`get = requests.get`, then `get(u)`)."""
    parent = cur.parent
    field = parent is not None and parent.type == "attribute" and parent.child_by_field_name("attribute") == cur
    if cur.type == "identifier" and not field and local.get(cur.text.decode()) is _ALIAS or _wait_ref(cur, scope):
        box["waits"].append({"way": "network", "seconds": None, "at": cur.text.decode()})


def _module_aliases(root, scope):
    """{name: _ALIAS} for each module name an assignment binds to an expression that names a wait
    function or module without calling it."""
    found, stack = {}, list(root.named_children)
    while stack:
        cur = stack.pop()
        if cur.type in ("function_definition", "class_definition", "decorated_definition"):
            continue
        for target in _targets(cur) if cur.type == "assignment" else ():
            value = cur.child_by_field_name("right")
            refs, inner = False, [value] if value is not None else []
            while inner and not refs:
                part = inner.pop()
                refs = _wait_ref(part, scope)
                inner.extend(part.named_children)
            found.update(dict.fromkeys(_found(target, "identifier"), _ALIAS) if refs else {})
        stack.extend(cur.named_children)
    return found


def facts(node, module, consts=None, waits=None):  # noqa: C901  48 on main and still 48; splitting the walker is its own refactor
    """What this box itself proves about env, input, and calls out. [] when nothing here does.
    Given a list as `waits`, it also gets one {"way", "seconds", "at"} for each call written here
    that can wait; seconds is None when the call does not pass a timeout this file proves."""
    outer, box = _outer(node, module, consts), _new_box(waits, node)
    found, claimed = [], []

    def inside(cur):
        return any(start <= cur.start_byte and cur.end_byte <= end for start, end in claimed)

    def add(kind, span, shown, fields):
        if inside(span):
            return
        claimed.append((span.start_byte, span.end_byte))
        fact = {"kind": kind, "at": shown, "start": span.start_byte, "line": span.start_point[0] + 1}
        fact.update(fields)
        found.append(fact)

    def on_call(cur, scope, local):
        if inside(cur):
            return
        chosen = None
        for current, fun, path in reversed(list(_chain(cur, scope))):
            if path is None:
                continue
            if path[0] == "builtin" and path[-1] == "input":
                chosen = (current, fun, path, "input")
                break
            if reads_env(path) and path[-1] in _ENV_OP:
                chosen = (current, fun, path, "env")
                break
            way = call_way(path)
            if reaches_out(path) and way and not (path[-1] == "Request" and sent_body(current, path) is None):
                chosen = (current, fun, path, "calls out")
                break
        if chosen is None:
            return
        current, fun, path, kind = chosen
        # Claim the whole chain so the inner call is not recorded again. Arguments stay outside
        # the callee, so os.environ["K"] passed into another call is still its own fact.
        callee = next(iter(cur.named_children), cur)
        if kind == "input":
            positional, _named, _splat = call_arguments(current)
            prompt = string_literal(positional[0]) if positional else None
            fields = {}
            if prompt:
                fields["prompt"] = prompt
            bit = repr(prompt) if prompt else None
            add("input", callee, _shown(fun, [bit] if bit else []), fields)
            return
        if kind == "env":
            fields = {"how": _env_how(path)}
            bit = None
            if path[-1] in _ENV_KEY_OP:
                positional, named, _splat = call_arguments(current)
                arg = positional[0] if positional else named.get("key")
                found_name = _bound_name(arg, local)
                if found_name:
                    fields["name"] = found_name
                bit = _name_bit(arg, found_name)
            add("env", callee, _shown(fun, [bit] if bit else []), fields)
            return
        # Building a Request cannot fail on the network; the urlopen that sends it is its own fact
        # with its own try. So a Request makes no try claim (None), rather than one about the wrong call.
        caught = None if path[-1] == "Request" else _within(cur, "try_statement")
        fields = {"way": call_way(path), "caught": caught}
        if _within(cur, "for_statement", "while_statement"):
            fields["repeats"] = True
        timeout = _timeout(current, fun, path, scope)
        if timeout:
            fields["timeout"] = timeout
        fields.update(_seconds_field(current, path, local, timeout))
        if sent_body(current, path) is not None:
            fields["sends"] = True
        host, shown = None, False
        positional, named, _splat = call_arguments(current)
        for candidate in (named.get("url"), positional[0] if positional else None):
            text, literal = _url_text(candidate, local)
            found = host_name(text) if text else None
            if found:
                host, shown = found, literal
                break
        if host:
            fields["host"] = host
            if local_host(host):
                fields["local"] = True
        # A constant URL is a host for the plain note. The security line keeps the call as written.
        add("calls out", callee, _shown(fun, [host] if shown else []), fields)

    def on_subscript(cur, scope, local, how):
        if inside(cur):
            return
        value = cur.child_by_field_name("value")
        path = resolve(value, scope)
        if not reads_env(path):
            return
        index = cur.child_by_field_name("subscript")
        found_name = _bound_name(index, local)
        fields = {"how": how}
        if found_name:
            fields["name"] = found_name
        base = " ".join(value.text.decode().split()) if value is not None else "os.environ"
        if index is not None and index.type == "identifier":
            shown = f"{base}[{index.text.decode()}]"
        elif found_name:
            shown = f"{base}[{found_name!r}]"
        else:
            shown = base
        add("env", cur, shown, fields)

    def visit(cur, scope, local):
        if cur.type in ("import_statement", "import_from_statement"):
            return
        if cur.type == "function_definition":
            _defaults_refs(cur, scope, local, box)
            inner = layer(cur, scope)
            body = cur.child_by_field_name("body")
            for child in body.children if body is not None else ():
                visit(child, inner, _fn_constants(cur, local))
            return
        if cur.type == "class_definition":
            # The class body's own statements see its names; a method does not, as in Python.
            for child, seen in _class_children(cur, local):
                visit(child, scope, seen)
            return
        # A lambda's parameters and a comprehension's names hide the outer ones.
        local = _scoped(cur, local) if cur.type in _SCOPES else local
        if cur.type == "delete_statement":
            for target in cur.named_children:
                if target.type == "subscript":
                    on_subscript(target, scope, local, "remove")
            return
        _on_ref(cur, scope, local, box)
        if cur.type == "call":
            on_call(cur, scope, local)
            _on_wait(cur, scope, local, box)
        elif cur.type == "subscript" and not inside(cur):
            on_subscript(cur, scope, local, "set" if _is_target(cur) else "read")
        elif cur.type == "comparison_operator" and not inside(cur):
            kids = list(cur.named_children)
            op = next((c.text.decode() for c in cur.children if c.text.decode() in ("in", "not in")), None)
            if op and len(kids) == 2 and reads_env(resolve(kids[1], scope)):
                path = resolve(kids[1], scope)
                if path is not None and path[-1] == "environ" and len(path) == 2:
                    found_name = _bound_name(kids[0], local)
                    fields = {"how": "check"}
                    if found_name:
                        fields["name"] = found_name
                    add("env", cur, " ".join(cur.text.decode().split()), fields)
        elif cur.type in ("identifier", "attribute") and not inside(cur):
            path = resolve(cur, scope)
            if reads_env(path) and path[-1] in _ENV_OP:
                add("env", cur, _label(cur) or cur.text.decode(), {"how": _env_how(path)})
        for child in cur.children:
            visit(child, scope, local)

    visit(node, dict(module or {}), outer)
    _settle(box, node)
    return found


def _outer(node, module, consts):
    """The names a box sees from its module: number and class constants, names bound to a wait
    function, then `consts`."""
    root = node
    while root.parent is not None:
        root = root.parent
    return {**_module_numbers(root), **_module_aliases(root, module or {}), **(consts or {})}


def _defaults_refs(fn, scope, local, box):
    """A parameter default runs in the scope around the def: `def f(get=requests.get)`."""
    stack = [fn.child_by_field_name("parameters")]
    while stack:
        cur = stack.pop()
        if cur is not None:
            _on_ref(cur, scope, local, box)
            stack.extend(cur.named_children)


def _new_box(waits, node):
    """Where _on_wait records a box's waits: into `waits` when the caller gave a list."""
    root = node
    while root.parent is not None:
        root = root.parent
    return {"waits": [] if waits is None else waits, "pending": [], "carried": {}, "unsafe": _rebound_imports(root)}


_REBOUND: dict = {}


def _rebound_imports(root):
    """Module names an import binds that something else in the file may rebind: a `global` in any
    def, or a later `import *`. A call through one is not read as the imported module's."""
    key = root.text
    found = _REBOUND.get(key)
    if found is None:
        if len(_REBOUND) > 2_000:
            _REBOUND.clear()
        found = set(_found(root, "global_statement"))
        stack, imports, star = list(root.named_children), [], None
        while stack:
            cur = stack.pop()
            if cur.type in ("import_statement", "import_from_statement"):
                imports.append(cur)
                if any(child.type == "wildcard_import" for child in cur.named_children):
                    star = max(star or 0, cur.start_byte)
            elif cur.type not in ("function_definition", "class_definition", "decorated_definition"):
                stack.extend(cur.named_children)
        # globals()['requests'] = ..., exec, setattr or sys.modules[...] can rebind any of them.
        star = max((s.end_byte for s in imports), default=0) + 1 if _rebinds_freely(root) else star
        found.update(name for stmt in imports if star is not None and stmt.start_byte < star for name in imported(stmt))
        found.update(_handed_on(root, {name for stmt in imports for name in imported(stmt)}))
        _REBOUND[key] = found
    return found


def _handed_on(root, names):
    """Imported names the file sets an attribute on (`requests.get = fake`), sets as an attribute
    (`__main__.requests = fake`), or hands on whole
    (`mock.patch.object(requests, ...)`, `importlib.reload(requests)`): either can swap a function."""
    found, stack = set(), [root]
    while stack:
        cur = stack.pop()
        for target in _targets(cur):
            # requests.get = x, and any_module.requests = x (__main__, inspect.getmodule(f)).
            found.update(part.text.decode() for part in _all(target) if part.type == "identifier")
        parent = cur.parent
        named = cur.type == "identifier" and cur.text.decode() in names
        called = parent is not None and parent.type == "call" and parent.named_children[0] == cur
        if named and not called and parent.type not in ("dotted_name", "aliased_import", "attribute", "keyword_argument"):
            found.add(cur.text.decode())
        elif named and parent.type == "attribute" and parent.child_by_field_name("attribute") == cur and parent.parent.type == "argument_list":
            found.add(cur.text.decode())  # the module reached through another: patch.object(pt.requests, 'get')
        stack.extend(cur.named_children)
    return found & names


def _all(node):
    """`node` and every node under it."""
    stack, found = [node], []
    while stack:
        cur = stack.pop()
        found.append(cur)
        stack.extend(cur.named_children)
    return found


# Other routes to a module's names, as a bare name or an attribute: a frame's or function's
# globals, an import by string, unittest.mock, and the main module itself.
_REACH = (b"f_globals", b"f_locals", b"__globals__", b"import_module", b"__import__", b"__main__", b"mock")
# A bare `patch` is unittest.mock's (`from unittest.mock import patch`), patching by string target.
_FREE = (b"globals", b"locals", b"vars", b"exec", b"eval", b"setattr", b"delattr", b"__builtins__", b"patch") + _REACH
_BY_STRING = (b"setattr", b"delattr", b"setitem", b"delitem")


def _rebinds_freely(root):
    """True when the file can rebind a name with no assignment showing it: the builtins globals(),
    locals(), vars(), exec, eval, setattr, delattr or __builtins__, a frame's f_globals, a
    function's __globals__, import_module or __import__, anything named mock or patch, any
    `__main__`, any `.__dict__` or `sys.modules`, or `sys` or `modules` under another name.
    A method that shares a name (monkeypatch.setattr(obj, ...)) is not one unless its first
    argument is a string target, and an HTTP method (requests.patch) is not a mock patch."""
    stack = [root]
    while stack:
        cur = stack.pop()
        parent = cur.parent
        field = parent is not None and parent.type == "attribute" and parent.child_by_field_name("attribute") == cur
        if cur.type == "identifier" and (cur.text in _FREE and not field or field and cur.text == b"__dict__"):
            return True
        if field and cur.text in _REACH:
            return True  # sys._getframe().f_globals, importlib.import_module, unittest.mock
        if field and cur.text in _BY_STRING and _string_target(parent):
            return True  # monkeypatch.setattr('mod.requests.get', fake)
        if field and cur.text == b"patch" and parent.child_by_field_name("object").text.endswith(b"mocker"):
            return True  # mocker.patch('mod.requests.get'), but not requests.patch(url)
        if field and cur.text == b"modules" and parent.child_by_field_name("object").text == b"sys":
            return True
        if cur.type == "identifier" and cur.text in (b"sys", b"modules") and _sys_elsewhere(cur):
            return True
        stack.extend(cur.named_children)
    return False


def _string_target(attribute):
    """True when this method is called with a string first argument."""
    call = attribute.parent
    args = call.child_by_field_name("arguments") if call is not None and call.type == "call" else None
    first = args.named_children[0] if args is not None and args.named_children else None
    return first is not None and first.type in ("string", "concatenated_string")


def _sys_elsewhere(cur):
    """True when `sys` is bound or passed under another name (`import sys as s`, `s = sys`,
    `getattr(sys, 'modules')`), or `modules` is taken out of it (`from sys import modules`, or *)."""
    parent = cur.parent
    if cur.text == b"modules":
        stmt = parent.parent if parent is not None and parent.type == "dotted_name" else None
        stmt = stmt.parent if stmt is not None and stmt.type == "aliased_import" else stmt
        if stmt is None or stmt.type != "import_from_statement":
            return False
        module = stmt.child_by_field_name("module_name")
        return module is not None and module.text == b"sys" and parent != module
    if parent is None:
        return False
    if parent.type == "attribute":
        return parent.child_by_field_name("object") != cur
    if parent.type == "dotted_name":
        stmt = parent.parent
        if stmt is not None and stmt.type == "import_statement" and parent.text == b"sys":
            return False  # a plain `import sys`
        if stmt is not None and stmt.type == "import_from_statement" and stmt.child_by_field_name("module_name") == parent:
            # from sys import argv; `from sys import modules` is caught at `modules`, and * brings it too.
            return any(child.type == "wildcard_import" for child in stmt.named_children)
        return True
    return True


def _root_name(fun):
    """The identifier a callee starts from: requests for requests.Session().get."""
    cur = fun
    while cur is not None and cur.type in ("attribute", "call"):
        cur = cur.child_by_field_name("object") if cur.type == "attribute" else cur.child_by_field_name("function")
    return cur.text.decode() if cur is not None and cur.type == "identifier" else None


def _settle(box, node):
    """An untraced method that may wait is a wait of unknown length, unless it is a method of a
    connection bound once here with a proved timeout, and does not reset that timeout."""
    for name, attr in box["pending"]:
        if attr in _RESET or box["carried"].get(name) is None or not _only_receiver(node, name):
            box["waits"].append({"way": "network", "seconds": None, "at": attr})


def _seconds_field(call, path, local, timeout):
    """{"seconds": n} when this call passes a timeout of n proved seconds, else {}."""
    seconds = _seconds(_timeout_arg(call, path), local) if timeout == "passed" else None
    return {"seconds": seconds} if seconds else {}


def _class_children(cls, local):
    """Each statement of a class body with the names it sees. The body's own statements see the
    class's names (so a module constant of that name is hidden); a method does not, as in Python."""
    body = cls.child_by_field_name("body")
    kids = body.children if body is not None else ()
    own = _bindings([child for child in kids if child.is_named], _assigned_value)
    in_class = {name: value for name, value in local.items() if name not in own}
    return [(child, local if child.type in ("function_definition", "decorated_definition") else in_class) for child in kids]


def wait(node, module, consts=None):
    """{"seconds", "network", "command"} when every call written in this box that can wait passes
    one timeout this file shows (a per-file proof), else None. network and command list those
    calls' names, so a sentence names the calls it speaks of: a library this file cannot see
    may wait too. A function named but not called here counts as a wait of unknown length."""
    waits = []
    facts(node, module, consts, waits)
    seconds = {item["seconds"] for item in waits}
    if len(seconds) != 1 or None in seconds:
        return None
    found = {"seconds": seconds.pop(), "network": [], "command": []}
    for item in waits:
        if item["at"] not in found[item["way"]]:
            found[item["way"]].append(item["at"])
    return found


def _only_receiver(node, name):
    """True when `name` appears in this box once bare, where it is bound, and otherwise only
    as the object of an attribute: it is never passed on, returned, or rebound."""
    bare, stack = 0, [node]
    while stack:
        cur = stack.pop()
        if cur.type == "identifier" and cur.text.decode() == name:
            parent = cur.parent
            read = parent is not None and parent.type == "attribute" and parent.child_by_field_name("object") == cur
            if not read or _is_target(parent):  # `s.timeout = None` changes the connection
                bare += 1
        stack.extend(cur.named_children)
    return bare == 1


def _plain(fact):
    """One everyday sentence describing what `fact` does."""
    at, kind = fact["at"], fact["kind"]
    if kind == "input":
        return f"This reads what a person types: {at}."
    if kind == "env":
        how, name = fact.get("how"), fact.get("name")
        if how == "check":
            which = f"whether {name} is set" if name else "the environment"
            return f"This checks {which}, and does not read the value: {at}."
        if how == "remove":
            return f"This removes {name} from the environment: {at}." if name else f"This removes a value from the environment: {at}."
        if how == "default":
            return f"This sets a default for {name} in the environment: {at}." if name else f"This sets a default in the environment: {at}."
        if how == "set":
            return f"This sets {name} in the environment: {at}." if name else f"This sets an environment value: {at}."
        if how == "write":
            return f"This changes the environment: {at}."
        if name:
            return f"This reads {name} from the environment: {at}."
        return f"This reads the environment: {at}."
    if fact.get("way") == "command":
        return f"This runs a command outside this program: {at}."
    if fact.get("way") == "connect":
        return f"This opens a network connection: {at}."
    if fact.get("sends") and fact.get("host") and not fact.get("local") and fact["host"] in at:
        return f"This sends your data to an outside service: {at}."
    if fact.get("sends"):
        return f"This sends data in a network request: {at}."
    return f"This makes a network request: {at}."


def _timeout_line(fact):
    """The expert sentence for a call's timeout (`passed`, `none`, or `absent`), or `""` when unknown."""
    state = fact.get("timeout")
    if state == "passed":
        return "A timeout is passed."
    if state == "none":
        return "The timeout is None."
    if state == "absent":
        return "No timeout is passed."
    return ""


def _expert(fact):
    """One code-level sentence describing `fact`, including timeout, `try`, and loop context."""
    at = fact["at"]
    if fact["kind"] == "input":
        return f"{at} reads what a person types."
    if fact["kind"] == "env":
        how, name = fact.get("how"), fact.get("name")
        if how == "check":
            which = f"{name} is set" if name else "a name is set"
            return f"{at} checks whether {which}. It does not read the value."
        if how == "remove":
            return f"{at} removes {name} from the environment." if name else f"{at} removes a value from the environment."
        if how == "default":
            return f"{at} sets a default for {name} in the environment." if name else f"{at} sets a default in the environment."
        if how == "set":
            return f"{at} sets {name} in the environment." if name else f"{at} sets an environment value."
        if how == "write":
            return f"{at} changes the environment."
        if name:
            return f"{at} reads {name} from the environment."
        return f"{at} reads the environment. The name is not a literal in this box."
    parts = [f"{at}."]
    timeout = _timeout_line(fact)
    if timeout:
        parts.append(timeout)
    if fact.get("caught") is not None:
        parts.append("This call is inside try." if fact["caught"] else "This call is not inside try.")
    if fact.get("repeats"):
        parts.append("This call is inside a loop in this box.")
    return " ".join(parts)


def for_box(node, scope, consts):
    """The plain and expert sentences for this box, one pair per fact. [] when there is no fact."""
    return [{"fact": fact, "plain": _plain(fact), "expert": _expert(fact)} for fact in facts(node, scope, consts)]
