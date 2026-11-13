"""Global-identity-only terminal adaptation; never close, bind, grade or upload."""
from pathlib import Path
import ast
import hashlib

PARENT_PIN = '65a75338688250c49f2b70b96f97675b1ec6f45e856f48ad1f14d7283aa333f0'
CHANGES = [
    ('"""V62 PUBLIC byte closure', '"""V64 PUBLIC byte closure'),
    ("CORE=RUNS/'v62-public-backup-tools/core.py';CORE_PIN='12abf13a17156abc4d8213972179db40039cde8ebec68f9d51399742eb2e15ad'",
     "CORE=RUNS/'v64-public-backup-tools/core.py';CORE_PIN='837304345776a88d82bcd42b0962e53f7ae3f3155269d887bf14bd2a8f8fa53e'"),
    ('ab0fa3d9d4e8ac12b91908dbf6711ff639c5419b8c85afb606b0c823dd863031',
     'b45cf68a7d691664a9d34ef14d63e6f2d7b618fcf43d5a2a36c6a8b7435dd03a'),
    ('3ebdab0af92f642fdd49f137fc0fa921da32ecc7992cfe52a4e90eeeaf7f3e12',
     '9db2f8012ae9133fb39423a0d4a092be35aef98f90c1b88f00d83ec8a85835c5'),
    ('764e124dd64b29014b4b6cb1779e3602afe6cc409ff0eb5bffe339ac4d4dba28',
     'a9e4e7058f84a7966fd220a884fc7e6f11573eec2046754e3abd49cd6ee81ec5'),
    ("EXPERIMENT='V62'", "EXPERIMENT='V64'"),
    ('/marimo/goal096-v62-public-v1', '/marimo/goal096-v64-public-v1'),
]


def derive(parent):
    raw = Path(parent).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PARENT_PIN:
        raise ValueError('reviewed V62 terminal source changed')
    text = raw.decode()
    for old, new in CHANGES:
        if text.count(old) != 1:
            raise ValueError('global identity span differs: ' + old)
        text = text.replace(old, new)
    funcs = lambda tree: {n.name: ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)}
    a, b = funcs(ast.parse(raw)), funcs(ast.parse(text))
    if len(a) != 14 or a != b:
        raise ValueError('terminal function AST changed')
    return text
