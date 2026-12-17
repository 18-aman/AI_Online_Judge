from pathlib import Path
from app.services.contract import validate_signature

from app.languages import LANGUAGES

TYPE_TRANSLATOR = {
    kind: {lang: runtime["types"][kind] for lang, runtime in LANGUAGES.items()}
    for kind in LANGUAGES["python"]["types"]
}


def generate_boilerplate(schema, language):
    runtime = LANGUAGES[language]
    if not schema:
        return runtime["standalone"]
    validate_signature(schema)
    params = ["self"] if language == "python" else []
    for param in schema.get("parameters", []):
        kind = param["type"]
        ref = "&" if kind in ("list<integer>", "list<string>", "string") else ""
        # Insert PHP's dollar-prefixed identifiers after expanding type tokens.
        template = runtime["parameter"].replace("$typeName", "{identifier}")
        params.append(template.replace("$type", runtime["types"][kind]).replace("$ref", ref)
                      .replace("{identifier}", param["name"]))
    args = ", ".join(params) or ("void" if language == "c" else "")
    return (runtime["starter"].replace("$name", schema["function_name"])
            .replace("$return", runtime["types"][schema["return_type"]]).replace("$params", args))


ADAPTERS = Path(__file__).parent
READERS = {
    "kotlin": {"integer": "OjReader.number()", "boolean": "OjReader.number() != 0",
               "string": "OjReader.text()", "list<integer>": "IntArray(OjReader.number()) { OjReader.number() }",
               "list<string>": "Array(OjReader.number()) { OjReader.text() }"},
    "rust": {"integer": "input.number()", "boolean": "input.number() != 0", "string": "input.text()",
             "list<integer>": "input.numbers()", "list<string>": "input.strings()"},
    "c": {"integer": "oj_number()", "boolean": "oj_number()!=0", "string": "oj_string()",
          "list<integer>": "oj_ints()", "list<string>": "oj_strings()"},
    "cpp": {"integer": "oj::number()", "boolean": "bool(oj::number())", "string": "oj::text()",
            "list<integer>": "oj::arrayOf(oj::number)", "list<string>": "oj::arrayOf(oj::text)"},
    "java": {"integer": "number()", "boolean": "number()!=0", "string": "text()",
             "list<integer>": "numbers()", "list<string>": "strings()"},
}


def generate_executable_wrapper(schema, language, user_code):
    if not schema:
        return user_code
    validate_signature(schema)
    name = schema["function_name"]
    if language == "javascript":
        return ("const ojArgs = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));\n"
                + "const ojAnswer = (() => {\n" + user_code
                + f"\nreturn {name}(...ojArgs);\n}})();\n"
                + "console.log(JSON.stringify(ojAnswer));\n")
    if language == "python":
        return ("import sys, json, math, collections, itertools, heapq, re, bisect\nfrom typing import *\n"
                + user_code + "\nif __name__ == '__main__':\n"
                + f"    result = Solution().{name}(*json.load(sys.stdin))\n"
                + "    print(json.dumps(result, ensure_ascii=False, separators=(',', ':')))\n")
    params = schema.get("parameters", [])
    args = ", ".join(f"a{i}" for i in range(len(params)))
    if language == "php":
        return (user_code + "\n$ojArgs = json_decode(stream_get_contents(STDIN), true, 512, JSON_THROW_ON_ERROR);\n"
                + f"echo json_encode((new Solution())->{name}(...$ojArgs), JSON_THROW_ON_ERROR);\n")
    if language == "ruby":
        return user_code + f"\nrequire 'json'\nputs JSON.generate({name}(*JSON.parse(STDIN.read)))\n"
    if language == "csharp":
        types = LANGUAGES[language]["types"]
        lines = ["var inputs = JsonSerializer.Deserialize<JsonElement[]>(Console.In.ReadToEnd());"]
        lines += [f"var a{i} = inputs[{i}].Deserialize<{types[p['type']]}>();"
                  for i,p in enumerate(params)]
        lines += [f"{types[schema['return_type']]} result = new Solution().@{name}({args});",
                  "Console.Write(JsonSerializer.Serialize(result));"]
        return (user_code + "\nnamespace JudgeDriver { using System; using System.Text.Json;\n"
                + "class Entry { static void Main() {\n" + "\n".join(lines) + "\n} } }\n")
    if language == "swift":
        types = LANGUAGES[language]["types"]
        lines = ["var inputs = try decoder.unkeyedContainer()"]
        lines += [f"let a{i} = try inputs.decode({types[p['type']]}.self)"
                  for i,p in enumerate(params)]
        lines += [f"let result: {types[schema['return_type']]} = {name}({args})",
                  "FileHandle.standardOutput.write(try JSONEncoder().encode(result))"]
        return ("import Foundation\n" + user_code +
                "\nprivate struct JudgeCall: Decodable {\ninit(from decoder: Decoder) throws {\n" +
                "\n".join(lines) + "\n}\n}\n" +
                "_ = try JSONDecoder().decode(JudgeCall.self, from: FileHandle.standardInput.readDataToEndOfFile())\n")
    if language == "typescript":
        types = LANGUAGES[language]["types"]
        signature = ", ".join(types[p["type"]] for p in params)
        result_type = types[schema["return_type"]]
        return (user_code + "\n" + f"const ojArgs: [{signature}] = "
                "JSON.parse(require('node:fs').readFileSync(0, 'utf8'));\n"
                + f"const ojResult: {result_type} = {name}(...ojArgs);\n"
                + "console.log(JSON.stringify(ojResult));\n")
    if language == "go":
        types = LANGUAGES["go"]["types"]
        lines = ["var inputs []ojJSON.RawMessage",
                 "if err := ojJSON.NewDecoder(ojOS.Stdin).Decode(&inputs); err != nil {panic(err)}"]
        for i, param in enumerate(params):
            lines += [f"var a{i} {types[param['type']]}",
                      f"if err := ojJSON.Unmarshal(inputs[{i}], &a{i}); err != nil {{panic(err)}}"]
        lines += [f"var answer {types[schema['return_type']]} = {name}({args})"]
        if schema["return_type"].startswith("list<"):
            lines.append(f"if answer == nil {{answer = {types[schema['return_type']]}{{}}}}")
        lines.append("if err := ojJSON.NewEncoder(ojOS.Stdout).Encode(answer); err != nil {panic(err)}")
        return ('package main\nimport ojJSON "encoding/json"\nimport ojOS "os"\n' +
                user_code + "\nfunc main(){\n" + "\n".join(lines) + "\n}\n")
    reads = [READERS[language][p["type"]] for p in params]
    adapter = (ADAPTERS / ("function." + language)).read_text(encoding="utf8")
    if language == "kotlin":
        result_type = LANGUAGES[language]["types"][schema["return_type"]]
        lines = [f"val a{i} = {expr}" for i, expr in enumerate(reads)]
        lines += [f"val ojResult: {result_type} = `{name}`({args})", "print(OjReader.json(ojResult))"]
        return user_code + "\n" + adapter.replace("// CALL", "\n".join(lines))
    if language == "rust":
        result_type = LANGUAGES["rust"]["types"][schema["return_type"]]
        lines = [f"let a{i} = {expr};" for i,expr in enumerate(reads)]
        lines += [f"let answer: {result_type} = {name}({args});", "answer.emit();"]
        return user_code + "\n" + adapter.replace("// CALL", "\n".join(lines))
    if language == "c":
        kind = schema["return_type"]
        types = LANGUAGES["c"]["types"]
        emit = {"integer": 'printf("%d", result);', "boolean": 'puts(result ? "true" : "false");',
                "string": "oj_emit_string(result);", "list<integer>": "oj_emit_ints(result);",
                "list<string>": "oj_emit_strings(result);"}
        lines = [f"{types[p['type']]} a{i} = {reads[i]};" for i,p in enumerate(params)]
        lines += [f"_Static_assert(_Generic({name}({args}), {types[kind]}: 1, default: 0), "
                  '"Incorrect return type");',
                  f"{types[kind]} result = {name}({args});", emit[kind]]
        return adapter + "\n" + user_code + "\nint main(void){\n" + "\n".join(lines) + "\n}\n"
    if language == "cpp":
        lines = [f"auto a{i} = {expr};" for i, expr in enumerate(reads)]
        lines += [f"auto result = Solution().{name}({args});",
                  "static_assert(is_same_v<decltype(result), " + TYPE_TRANSLATOR[schema["return_type"]]["cpp"] + ">);",
                  "oj::emit(result);"]
        return adapter + "\n" + user_code + "\nint main(){\n" + "\n".join(lines) + "\n}\n"
    lines = [f"var a{i} = {expr};" for i, expr in enumerate(reads)]
    lines.append(f"System.out.println(json(new Solution().{name}({args})));")
    return ("import java.util.*;\nimport java.io.*;\n" + user_code + "\n"
            + adapter.replace("// CALL", "\n".join(lines)))
