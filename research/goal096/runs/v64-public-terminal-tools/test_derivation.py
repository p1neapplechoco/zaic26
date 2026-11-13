"""The identity adapter must not alter any terminal/scoring function."""
import ast
import hashlib
import importlib.util
from pathlib import Path

HERE = Path(__file__).parent


def test_exact_held_parent_global_replacements_preserve_all14_functions():
    parent = HERE.parent/'v62-public-terminal-tools/terminal.py'
    spec = importlib.util.spec_from_file_location('terminal_identity_derive', HERE/'derive.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    assert module.derive(parent) == (HERE/'terminal.py').read_text()
    functions = lambda p: {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(p.read_bytes()).body if isinstance(n, ast.FunctionDef)}
    assert len(functions(parent)) == 14 and functions(parent) == functions(HERE/'terminal.py')
    assert (HERE/'test_terminal.py').read_bytes() == (HERE.parent/'v62-public-terminal-tools/test_terminal.py').read_bytes()
