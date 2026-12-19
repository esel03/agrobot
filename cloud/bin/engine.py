"""Plan the local unittest subset before importing any project modules.

The unit of admission is a whole source module and its dependency closure.
Unrecognised harnesses are withheld, never counted as executed tests. This is
a source policy for the isolated runner, not a sandbox for arbitrary Python.
"""

import ast
import importlib
import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import traceback
import unittest
from pathlib import Path


_LIBRARIES = frozenset("""
    __future__ array base64 binascii bisect calendar collections collections.abc
    concurrent.futures contextlib copy csv dataclasses datetime decimal enum fractions
    functools hashlib heapq hmac io ipaddress itertools json math operator pathlib
    pprint random re sqlite3 statistics string struct tempfile threading time typing
    unicodedata unittest uuid warnings zoneinfo
""".split())
_DOUBLE = re.compile(
    r"fake|mock|stub|dummy|simulat|emulat|monkeypatch|\bpatch\b|testdouble|"
    r"placeholder|loopback|replayserver|canned|toy(?:_|[A-Z]|$)|simpleNamespace|"
    r"заглуш|имитац|имитир|фиктив|эмуля|муляж|игрушеч|подставн|виртуальн",
    re.I,
)
_INJECTION = frozenset("""
    clock clock_ms clock_ns fake_time backend transport responder synthesize transcribe
    server client wire stand fixture bench rig mock_open handler httpserver
    stubbed response_factory virtual_time simulator side_effect return_value
    connector recognizer synthesizer llm asr tts callback adapter monkeypatch
""".split())
_DYNAMIC = frozenset("""
    __import__ import_module importlib reload exec eval compile execfile run_module
    run_path load_tests globals locals vars setattr delattr __dict__ __builtins__
    __getattribute__ __getattr__ __setattr__ __subclasses__ __globals__ __class__
    __loader__ __spec__ __code__ __closure__ __bases__ __mro__ __new__ __init__
    __reduce__ __reduce_ex__ breakpoint metaclass
""".split())
# These interfaces depend on clocks, audio streams, external hosts or supplied
# adapters. Direct tests require a separately reviewed real integration run.
_INTEGRATION = frozenset("""
    attempts audio_buffers audio_pipeline deepseek dialog_check dispatch interruption
    local_dialogue media read_deadlines read_http read_tools silence_timers
    sip_stand speech telephony
""".split())


def _methods(tree, name):
    seen = set()
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        if cls.name in seen:
            raise ValueError(f"{name}: повторное имя класса {cls.name}")
        seen.add(cls.name)
        for node in cls.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                yield f"{name}.{cls.name}.{node.name}"


def _imports(node):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.level > 1:
        return [".."]
    mod = ("agrobot" if node.level else "") + ("." if node.level and node.module else "") + (node.module or "")
    if mod == "agrobot":
        return [mod + "." + alias.name for alias in node.names]
    return [mod]


def _late_imports(tree):
    """Only bodies run by unittest can assert a not-yet-present local API."""
    return {node for cls in tree.body if isinstance(cls, ast.ClassDef)
            for fn in cls.body if isinstance(fn, ast.FunctionDef)
            and (fn.name == "setUp" or fn.name.startswith("test"))
            for stmt in fn.body for node in ast.walk(stmt)
            if isinstance(node, (ast.Import, ast.ImportFrom))}


def _forced_failures(tree, name):
    """Keep normal SQL checks separate from methods which install fault triggers."""
    forced = {n for n in ast.walk(tree) if isinstance(n, ast.Constant)
              and isinstance(n.value, str) and re.search(
                  r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TRIGGER\b|\bRAISE\s*\(\s*(?:ABORT|FAIL|ROLLBACK)\b",
                  n.value, re.I)}
    if not forced:
        return []
    blocked = []
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        for fn in cls.body:
            if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
                continue
            body = {n for stmt in fn.body for n in ast.walk(stmt)}
            if forced.intersection(body):
                forced.difference_update(body)
                blocked.append(f"{name}.{cls.name}.{fn.name}")
    # A shared hook or a method called by another test affects the entire module.
    methods = {i.rsplit(".", 1)[-1] for i in blocked}
    if forced or any(isinstance(n, ast.Attribute) and n.attr in methods for n in ast.walk(tree)):
        return list(_methods(tree, name))
    return blocked


def _check_source(tree, source, test):
    if test and _DOUBLE.search(source):
        return "признак подмены или имитации"
    bases = {"unittest.TestCase", "TestCase"}
    cleanups = set()
    helpers = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    methods = {m.name for cls in tree.body if isinstance(cls, ast.ClassDef)
               for m in cls.body if isinstance(m, ast.FunctionDef)}
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            if any(a.name == "*" or _DOUBLE.search(a.name) for a in n.names) or (
                    isinstance(n, ast.ImportFrom) and _DOUBLE.search(n.module or "")):
                return f"строка {n.lineno}, импорт без проверяемой границы"
            if test and isinstance(n, ast.ImportFrom) and (n.level or
                    any(a.name in _DYNAMIC or a.name == "getattr" for a in n.names)):
                return f"строка {n.lineno}, динамический или относительный импорт"
        if isinstance(n, ast.Name) and n.id in ("exec", "eval", "compile", "__import__", "importlib"):
            return f"строка {n.lineno}, динамическая загрузка"
        if not test:
            if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and _DOUBLE.search(n.name):
                return f"строка {n.lineno}, подставной компонент"
            continue
        if isinstance(n, ast.ClassDef):
            if (n not in tree.body or n.decorator_list or n.keywords or len(n.bases) != 1
                    or ast.unparse(n.bases[0]) not in bases):
                return f"строка {n.lineno}, допускается только обычный unittest.TestCase"
            if not any(isinstance(m, ast.FunctionDef) and m.name.startswith("test") for m in n.body):
                bases.add(n.name)
        if isinstance(n, (ast.AsyncFunctionDef, ast.AsyncWith, ast.AsyncFor, ast.Yield, ast.YieldFrom)):
            return f"строка {n.lineno}, нужен отдельный запуск интеграции"
        if isinstance(n, ast.FunctionDef):
            if any(ast.unparse(d) != "property" for d in n.decorator_list):
                return f"строка {n.lineno}, непроверенный декоратор"
            helpers.update(m.name for m in n.body if isinstance(m, ast.FunctionDef))
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)):
            if not isinstance(n.value, ast.Name) or n.value.id != "self":
                return f"строка {n.lineno}, изменение атрибута чужого объекта"
        if isinstance(n, ast.Call):
            func = ast.unparse(n.func)
            if func == "type" and (len(n.args) != 1 or n.keywords):
                return f"строка {n.lineno}, динамическое создание класса"
            if func == "self.addCleanup" and len(n.args) == 1 and isinstance(n.args[0], ast.Lambda):
                if ast.unparse(n.args[0]) == "lambda: self.store.close()":
                    cleanups.add(n.args[0])
            if not func.endswith((".map", ".submit", ".addCleanup")):
                for arg in [*n.args, *(k.value for k in n.keywords)]:
                    if ((isinstance(arg, ast.Name) and arg.id in helpers)
                            or (isinstance(arg, ast.Attribute) and arg.attr in methods
                                and isinstance(arg.value, ast.Name) and arg.value.id == "self")):
                        return f"строка {n.lineno}, передача тестовой функции вместо компонента"
        if isinstance(n, ast.Lambda) and n not in cleanups:
            return f"строка {n.lineno}, непроверенная lambda"
        word = (n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute)
                else n.arg if isinstance(n, (ast.keyword, ast.arg)) else
                n.name if isinstance(n, ast.FunctionDef) else None)
        if word and (word in _DYNAMIC or word.casefold() in _INJECTION or word == "getattr"):
            return f"строка {n.lineno}, непроверенный механизм {word}"
    return ""


def _plan(root):
    root = Path(root).resolve(strict=True)
    tests, product = root / "tests", root / "agrobot"
    if not tests.is_dir() or tests.is_symlink() or product.is_symlink():
        raise ValueError("Нужны локальные каталоги tests и agrobot")
    if any(p.parent != tests for p in tests.rglob("test_*.py")):
        raise ValueError("Поддерживаются только файлы tests/test_*.py без подкаталогов")
    paths = {p.stem: p for p in sorted(tests.glob("test_*.py"))}
    paths.update({"agrobot." + p.stem: p for p in product.glob("*.py") if p.name != "__init__.py"})
    if (product / "__init__.py").exists():
        paths["agrobot"] = product / "__init__.py"
    inventory, problem, imports, sources, faults = {}, {}, {}, {}, {}
    for name, path in paths.items():
        if path.is_symlink() or not path.is_file() or not path.stem.isidentifier():
            raise ValueError(f"Недопустимый путь {path.name}")
        raw = path.read_bytes()
        source = raw.decode("utf-8-sig")
        tree = ast.parse(source, filename=str(path))
        sources[name] = (path, source)
        test = name.startswith("test_")
        if test:
            ids = sorted(_methods(tree, name))
            if len(ids) != len(set(ids)):
                raise ValueError(f"{name}: повторяются методы тестов")
            inventory[name] = ids
            faults[name] = _forced_failures(tree, name)
        reason = _check_source(tree, source, test)
        imports[name] = set()
        late = _late_imports(tree) if test else set()
        if "agrobot" in paths and name.startswith("agrobot."):
            imports[name].add("agrobot")
        for n in ast.walk(tree):
            if not isinstance(n, (ast.Import, ast.ImportFrom)):
                continue
            for mod in _imports(n):
                if test and mod.removeprefix("agrobot.") in _INTEGRATION:
                    reason = reason or f"строка {n.lineno}, отдельная интеграция {mod}"
                if mod in paths and (test or mod.startswith("agrobot")):
                    imports[name].add(mod)
                elif n in late and re.fullmatch(r"agrobot\.[A-Za-z_]\w*", mod):
                    # The finder below raises a real ModuleNotFoundError for
                    # a missing local file. No other importer gets this name.
                    if "agrobot" in paths:
                        imports[name].add("agrobot")
                elif not test and (mod.partition(".")[0] in sys.stdlib_module_names or mod == "phonenumbers"):
                    continue
                elif mod not in _LIBRARIES:
                    reason = reason or f"строка {n.lineno}, непроверенная зависимость {mod}"
        if reason:
            problem[name] = reason
    # Propagate to a fixed point: A -> B -> A cannot mask a blocked import in B.
    while True:
        before = len(problem)
        for name, deps in imports.items():
            if name in problem:
                continue
            for dep in sorted(deps):
                if dep in problem:
                    problem[name] = f"через {dep}, {problem[dep]}"
                    break
        if len(problem) == before:
            break
    allowed, withheld, reasons = {}, {}, {}
    for name, ids in inventory.items():
        denied = ids if name in problem else faults[name]
        if denied or name in problem:
            withheld[name] = sorted(denied)
            reasons[name] = problem.get(name, "принудительный отказ через триггер SQLite")
        passing = sorted(set(ids).difference(denied))
        if passing:
            allowed[name] = passing
    return allowed, withheld, reasons, {n: src for n, src in sources.items() if n not in problem}


def inventory(root):
    """Return three module-keyed mappings, without importing tests or product."""
    return _plan(root)[:3]


class _Sources:
    """Import only the source already examined, including lazy method imports."""
    def __init__(self, sources):
        self.sources = sources

    def find_spec(self, fullname, path=None, target=None):
        if fullname == "agrobot" and fullname not in self.sources:
            return importlib.machinery.ModuleSpec(fullname, loader=None, is_package=True)
        if fullname in self.sources:
            return importlib.util.spec_from_file_location(fullname, self.sources[fullname][0], loader=self,
                submodule_search_locations=[] if fullname == "agrobot" else None)
        if fullname.startswith("agrobot."):
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        if fullname.startswith(("test_", "tests.")):
            raise ImportError(f"Вне разрешённого набора: {fullname}")
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        path, text = self.sources[module.__name__]
        exec(compile(text, str(path), "exec", dont_inherit=True), module.__dict__)


def suite(root, selected=None):
    allowed, withheld, reasons, sources = _plan(root)
    for name, reason in reasons.items():
        print(f"WITHHELD {name} ({len(withheld[name])}) — {reason}")
    excluded = sorted(i for group in withheld.values() for i in group)
    wanted = {i for group in allowed.values() for i in group}
    if selected is not None:
        if not selected or not set(selected) <= wanted:
            raise ValueError("Запрошенный набор отсутствует или исключён до импорта")
        wanted = set(selected)
    print(f"Допущено {len(wanted)}, исключено до импорта {len(excluded)}.", flush=True)
    if any(n == "agrobot" or n.startswith(("agrobot.", "test_")) for n in sys.modules):
        raise RuntimeError("Нужен новый процесс без заранее загруженных тестов и продукта")
    sys.meta_path.insert(0, _Sources(sources))
    result = unittest.TestSuite()
    for key in sorted(wanted):
        mod, cls, method = key.split(".")
        case = getattr(importlib.import_module(mod), cls)(method)
        if not isinstance(case, unittest.TestCase) or case.id() != key:
            raise ValueError(f"Не совпадает идентификатор теста {key}")
        result.addTest(case)
    return result, excluded


class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = []

    def startTest(self, test):
        self.ids.append(test.id())
        super().startTest(test)

    def report(self):
        # A subTest can fail several times but belongs to one discovered method.
        def ids(entries):
            return sorted({getattr(test, "test_case", test).id() for test, _ in entries})

        excluded = self.skipped + self.expectedFailures + [(t, "") for t in self.unexpectedSuccesses]
        return dict(ids=self.ids, failures=ids(self.failures), errors=ids(self.errors),
                    skipped=ids(excluded))


def main() -> int:
    count, ok = 0, False
    try:
        if len(sys.argv) > 2:
            raise ValueError("check.py [report.json]")
        root = Path.cwd()
        if sys.argv[1:] == ["--inventory"]:
            allowed, withheld, reasons = inventory(root)
            print(json.dumps(dict(allowed=allowed, withheld=withheld, reasons=reasons), ensure_ascii=False))
            return 0
        report = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else None
        tests, withheld = suite(root)
        planned = tests.countTestCases()
        runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2, resultclass=Result)
        result = runner.run(tests)
        count = result.testsRun
        evidence = result.report()
        evidence["withheld_ids"] = withheld
        if report:
            fd = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(evidence, file)
        if not count:
            print("Проверка не пройдена. Не выполнено ни одного теста.")
        elif planned != count or set(result.ids).intersection(withheld):
            print("Проверка не пройдена. Набор выполненных тестов отличается от плана.")
        elif len(set(result.ids)) != count:
            print("Проверка не пройдена. Повторяются идентификаторы тестов.")
        elif evidence["skipped"]:
            print("Проверка не пройдена. Есть пропуски или тесты с ожидаемым падением.")
        else:
            ok = result.wasSuccessful()
    except BaseException:
        # A broken import, interrupt or SystemExit must never signal success.
        ok = False
        traceback.print_exc(file=sys.stdout)
    print("AGRO_CHECK " + json.dumps({"tests": count, "ok": ok}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
