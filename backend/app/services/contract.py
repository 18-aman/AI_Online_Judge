"""Function contracts. JSON is parsed once in the worker, never by splitting on commas."""
import json
import keyword
import re

TYPES = {"integer", "string", "boolean", "list<integer>", "list<string>"}
RESERVED = set(("class public private static void int char bool return long double byte short "
                "float string new if for while else true false null switch case default break "
                "try catch throw protected import package extends this super final var auto "
                "namespace template using const enum interface implements native operator").split())


def validate_signature(schema):
    if not schema:
        return schema
    params = schema.get("parameters", [])
    if not isinstance(params, list) or len(params) > 32:
        raise ValueError("Expected up to 32 parameters")
    names = set()
    for part in [dict(name=schema.get("function_name"), type=schema.get("return_type")), *params]:
        name = part.get("name") if isinstance(part, dict) else None
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", name)
                or keyword.iskeyword(name) or name in RESERVED or name in names or name == "self"):
            raise ValueError("Use unique function and argument identifiers without reserved words")
        if not isinstance(part.get("type"), str) or part["type"] not in TYPES:
            raise ValueError("Unsupported signature type")
        names.add(name)
    if schema.get("io_version", 1) not in (1, 2):
        raise ValueError("Unsupported input version")
    return schema


def check_value(kind, value):
    if kind.startswith("list<"):
        if type(value) is not list:
            raise ValueError("Expected an array")
        for item in value:
            check_value(kind[5:-1], item)
    elif kind == "integer":
        if type(value) is not int or not -(2**31) <= value < 2**31:
            raise ValueError("Expected a signed 32-bit integer")
    elif kind == "boolean":
        if type(value) is not bool:
            raise ValueError("Expected true or false")
    elif kind == "string":
        if type(value) is not str:
            raise ValueError("Expected a string")
        value.encode("utf-8")
    else:
        raise ValueError("Unsupported type")
    return value


def canonical(kind, value):
    return json.dumps(check_value(kind, value), ensure_ascii=False, separators=(",", ":"))


def arguments(schema, data):
    params = schema.get("parameters", [])
    if schema.get("io_version") == 2:
        args = json.loads(data)
    else:
        # Existing problems have one argument per line, including unquoted string lines.
        lines = data.replace("\r\n", "\n").split("\n")
        if len(lines) > len(params) and lines[-1] == "":
            lines.pop()
        if len(lines) != len(params):
            raise ValueError("Expected one line per argument")
        args = [line if p["type"] == "string" else json.loads(line) for p, line in zip(params, lines)]
    if type(args) is not list or len(args) != len(params):
        raise ValueError("Expected a JSON array with one entry per parameter")
    return [check_value(p["type"], v) for p, v in zip(params, args)]


def wire_input(schema, data, language):
    if not schema:
        return data
    args = arguments(schema, data)
    if language in ("python", "javascript", "typescript", "go", "php", "ruby", "csharp", "swift"):
        return json.dumps(args, ensure_ascii=False, separators=(",", ":"))
    # C, C++, Rust, Kotlin and Java adapters consume counted arrays and UTF-8 hex tokens.
    # The 's' prefix represents even the empty string as one nonempty token.
    def tokens(v):
        if type(v) is list:
            yield str(len(v))
            for item in v:
                yield from tokens(item)
        elif type(v) is str:
            yield "s" + v.encode("utf-8").hex()
        else:
            yield str(int(v))
    return "".join(token + "\n" for arg in args for token in tokens(arg))


def normalize_output(schema, text, legacy_expected=False):
    kind = schema["return_type"]
    if legacy_expected and schema.get("io_version", 1) == 1 and kind == "string":
        if not text.startswith('"'):
            return canonical(kind, text)
    return canonical(kind, json.loads(text))
