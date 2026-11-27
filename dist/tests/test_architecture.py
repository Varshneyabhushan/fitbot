"""The layering rules, checked from the imports in the source.

    errors        nothing
    utils         errors                  pure helpers with no domain knowledge
    domain        utils, errors           the health definitions; no I/O
    config        errors                  the environment and the settings file
    persistence   domain, utils, errors   SQLite
    use_cases     domain, persistence, config, utils, errors; flat peers
    integrations  domain, config, utils, errors   clients for other systems
    adapters      domain, integrations, config, utils, errors   protocols; no rules
    apps          anything: the composition roots

Later layers add their rules here as they arrive.
"""

import ast
import unittest
from pathlib import Path

import support

PACKAGE = support.LIB / "fitbot"
ALLOWED = {
    "errors": set(),
    "utils": {"errors"},
    "domain": {"utils", "errors"},
    "config": {"errors"},
    "persistence": {"domain", "utils", "errors"},
    "use_cases": {"domain", "persistence", "config", "utils", "errors"},
    "integrations": {"domain", "config", "utils", "errors"},
    "adapters": {"domain", "integrations", "config", "utils", "errors"},
}
COMPOSITION_ROOTS = {"apps"}
NO_IO = ("domain", "utils")
IO_MODULES = {"sqlite3", "socket", "os", "subprocess", "pathlib", "tomllib", "urllib", "io",
              "shutil", "http"}


def layer(parts: tuple[str, ...]) -> str | None:
    return None if not parts or parts[0] == "__init__" else parts[0]


def fitbot_imports(path: Path) -> set[tuple[str, ...]]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(tuple(a.name.split(".")) for a in node.names
                         if a.name.split(".")[0] == "fitbot")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise AssertionError(f"{path}: use absolute imports (from fitbot....)")
            target = tuple((node.module or "").split("."))
            if target[0] == "fitbot":
                found.add(target)
                found.update(target + (a.name,) for a in node.names)
    return found


def modules():
    for path in sorted(PACKAGE.rglob("*.py")):
        yield path, path.relative_to(PACKAGE).with_suffix("").parts


class ArchitectureTest(unittest.TestCase):
    def test_every_module_is_in_a_known_layer(self):
        unknown = ({layer(parts) for _, parts in modules()} - set(ALLOWED)
                   - COMPOSITION_ROOTS - {None})
        self.assertEqual(unknown, set())

    def test_layers_import_only_what_they_may(self):
        problems = []
        for path, parts in modules():
            own = layer(parts)
            if own is None or own in COMPOSITION_ROOTS:
                continue
            for target in fitbot_imports(path):
                other = layer(target[1:])
                if other is not None and other != own and other not in ALLOWED[own]:
                    problems.append(f"{'/'.join(parts)} imports fitbot.{'.'.join(target[1:])}")
        self.assertEqual(sorted(set(problems)), [])

    def test_use_cases_are_flat_peers(self):
        problems = []
        for path, parts in modules():
            if parts[0] != "use_cases" or len(parts) < 3 or parts[2] == "__init__":
                continue
            for target in fitbot_imports(path):
                rest = target[1:]
                if len(rest) >= 3 and rest[0] == "use_cases" and rest[2] != "shared" \
                        and rest[1:3] != parts[1:3]:
                    problems.append(f"{'/'.join(parts)} imports {'.'.join(rest)}")
        self.assertEqual(sorted(set(problems)), [])

    def test_domain_and_utils_do_no_io(self):
        problems = []
        for path, parts in modules():
            if layer(parts) not in NO_IO:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                problems += [f"{'/'.join(parts)} imports {n}" for n in names
                             if n.split(".")[0] in IO_MODULES]
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
