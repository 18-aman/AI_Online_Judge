import json
import os
import unittest
from types import SimpleNamespace

from app.services.contract import arguments, canonical, validate_signature
from app.services.generator import TYPE_TRANSLATOR
from app.services.judge import run_code_in_docker


def signature(kind):
    return dict(function_name="echo", return_type=kind,
                parameters=[{"name":"value","type":kind}], io_version=2)


class ContractTests(unittest.TestCase):
    def test_registry(self):
        from app.languages import LANGUAGES
        from app.api.admin import GenerateTestCasesRequest
        from app.api.problems import SubmitCodeRequest, RunRequest
        from app.services.generator import generate_boilerplate
        for model in (GenerateTestCasesRequest, SubmitCodeRequest, RunRequest):
            self.assertEqual(set(model.model_json_schema()["properties"]["language"]["enum"]), set(LANGUAGES))
        for lang in LANGUAGES:
            self.assertTrue(generate_boilerplate(None, lang))
            for kind in TYPE_TRANSLATOR:
                starter = generate_boilerplate(signature(kind), lang)
                self.assertIn("echo(", starter)
                self.assertIn("value", starter)
                self.assertNotRegex(starter, r"\$(typeName|type|return|name|params|ref)\b")

    def test_php_parameter_names(self):
        from app.services.generator import generate_boilerplate
        schema = signature("integer")
        for name in ("type", "name", "typeName", "reference"):
            schema["parameters"][0]["name"] = name
            self.assertIn(f"int ${name})", generate_boilerplate(schema, "php"))

    def test_validation(self):
        for kind, data in [("boolean","[1]"), ("integer","[true]"), ("integer","[2147483648]"),
                           ("list<string>",'[[1]]'), ("string","[]")]:
            with self.assertRaises(ValueError):
                arguments(signature(kind),data)
        with self.assertRaises(ValueError):
            validate_signature(dict(signature("integer"), function_name="bad name"))

    def test_legacy(self):
        schema=signature("string")
        del schema["io_version"]
        self.assertEqual(arguments(schema,"  a b  \n"),["  a b  "])
        self.assertEqual(canonical("string","hello world"),'"hello world"')


@unittest.skipUnless(os.getenv("JUDGE_DOCKER_TESTS"),"Requires Docker")
class WrapperTests(unittest.TestCase):
    def test_php(self):
        self.check_identity("php")

    def test_ruby(self):
        self.check_identity("ruby")

    def test_csharp(self):
        self.check_identity("csharp")

    def test_swift(self):
        self.check_identity("swift")

    def test_typescript(self):
        self.check_identity("typescript")

    def test_kotlin(self):
        self.check_identity("kotlin")

    def test_go(self):
        self.check_identity("go")

    def test_rust(self):
        self.check_identity("rust")

    def test_identity(self):
        for lang in TYPE_TRANSLATOR["integer"]:
            if not hasattr(self, "test_" + lang):
                self.check_identity(lang)

    def check_identity(self, lang):
        for kind,value in [("string","hello world"), ("list<string>",["a,b","hello world",'x"y',"","a\nb","\\","\u03bb"]),
                           ("integer",-2147483648), ("boolean",False), ("list<integer>",[0,2,-7])]:
            types=TYPE_TRANSLATOR[kind]
            with self.subTest(kind=kind,lang=lang):
                name=types[lang]
                code={"php":f"<?php\nclass Solution {{public function echo({name} $x): {name} {{return $x;}}}}",
                      "ruby":"def echo(x)\n x\nend",
                      "csharp":f"public class Solution {{public {name} echo({name} x){{return x;}}}}",
                      "swift":f"func echo(_ x: {name}) -> {name} {{return x}}",
                      "typescript":f"function echo(x: {name}): {name} {{return x;}}",
                      "kotlin":f"fun echo(x: {name}): {name} = x",
                      "go":f"func echo(x {name}) {name} {{return x}}",
                      "rust":f"fn echo(x: {name}) -> {name} {{x}}",
                      "c":f"{name} echo({name} x){{return x;}}",
                      "javascript":"function echo(x){return x;}",
                      "cpp":f"class Solution {{public: {name} echo({name} x){{return x;}}}};",
                      "java":f"class Solution {{public {name} echo({name} x){{return x;}}}}",
                      "python":"class Solution:\n    def echo(self,x): return x"}[lang]
                tc=SimpleNamespace(id=1,input_data=json.dumps([value]),expected_output=json.dumps(value))
                result=run_code_in_docker(lang,code,[tc],5,signature_schema=signature(kind))
                if result["status"] != "Accepted":
                    print(kind, lang, result, flush=True)
                self.assertEqual(result["status"],"Accepted",result)
                self.assertEqual(json.loads(result["results"][0]["output"]),value)
                print(kind,lang,"passed",flush=True)
