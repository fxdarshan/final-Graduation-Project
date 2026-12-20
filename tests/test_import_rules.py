"""Architecture 3.1: rules about who may import what, checked in every module's source."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src"
PUBLISH = ("supportdesk.publish", "supportdesk.ported.pulse.publish")
GROQ = ("groq", "supportdesk.ported.pulse.llm.groq_client")
NOT_FOR_AGENTS = (
    "supportdesk.gate", *PUBLISH, "supportdesk.store.write", "supportdesk.store.erase",
    "supportdesk.store.db",
)  # fmt: skip


def within(name: str, packages: str | tuple[str, ...]) -> bool:
    packages = (packages,) if isinstance(packages, str) else packages
    return any(name == p or name.startswith(f"{p}.") for p in packages)


def imports(module: str, source: str, is_package: bool = False) -> set[str]:
    """Every module name a file could import, including relative and dynamic imports."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = module.split(".")
                parts = parts[: len(parts) - node.level + is_package]
                base = ".".join([*parts, base] if base else parts)
            found |= {base} | {f"{base}.{alias.name}" for alias in node.names}
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and within(node.value, (*PUBLISH, *GROQ[1:]))  # importlib.import_module("...")
        ):
            found.add(node.value)
    return found


def violations(module: str, source: str, is_package: bool = False) -> list[str]:
    used = imports(module, source, is_package)
    names = {n.id if isinstance(n, ast.Name) else n.attr for n in ast.walk(ast.parse(source))
             if isinstance(n, ast.Name | ast.Attribute)}  # fmt: skip
    in_guard = within(module, "supportdesk.guard")
    broken = []
    if (
        any(within(u, PUBLISH) for u in used)
        and module != "supportdesk.gate.executor"
        and not within(module, PUBLISH)
    ):
        broken.append("only gate.executor may import publish")
    if any(within(u, GROQ) for u in used) and module != "supportdesk.llm.gateway":
        broken.append("only llm.gateway may import the Groq client")
    if not in_guard and (
        "_KEY" in names or any(u.startswith("supportdesk.guard.safetext._") for u in used)
    ):
        broken.append("only guard may create a SafeText")
    if within(module, "supportdesk.response.agents") and any(
        within(u, NOT_FOR_AGENTS) for u in used
    ):
        broken.append("agents may not act")
    if in_guard and any(
        within(u, "supportdesk") and u != "supportdesk" and not within(u, "supportdesk.guard")
        for u in used
    ):
        broken.append("guard may not import the application")
    if "FactText" in {
        n.func.id for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    } and not within(module, "supportdesk.corpus"):  # fmt: skip
        broken.append("only corpus may create a FactText")
    return broken


def modules() -> dict[str, tuple[str, bool]]:
    found = {}
    for path in (SRC / "supportdesk").rglob("*.py"):
        parts = path.relative_to(SRC).with_suffix("").parts
        package = parts[-1] == "__init__"
        found[".".join(parts[:-1] if package else parts)] = (path.read_text("utf-8"), package)
    return found


def test_AG_1_the_import_rules_hold():
    found = modules()
    assert len(found) > 50
    broken = {m: v for m, (text, package) in found.items() if (v := violations(m, text, package))}
    assert broken == {}


@pytest.mark.parametrize(
    ("module", "source", "rule"),
    [
        ("supportdesk.weekly.run", "from supportdesk.publish import docs", "publish"),
        ("supportdesk.web.app", "import supportdesk.ported.pulse.publish.docs", "publish"),
        ("supportdesk.gate.actions", "from ..publish import docs", "publish"),
        ("supportdesk.web.app", "def f():\n  from supportdesk import publish", "publish"),
        ("supportdesk.web.app", "load('supportdesk.publish.docs')", "publish"),
        ("supportdesk.weekly.run", "from groq import Groq", "Groq"),
        ("supportdesk.llm.other", "from supportdesk.ported.pulse.llm import groq_client", "Groq"),
        ("supportdesk.web.app", "from supportdesk.guard.safetext import _KEY", "SafeText"),
        ("supportdesk.web.app", "SafeText('x', key=safetext._KEY)", "SafeText"),
        ("supportdesk.response.agents.fees", "from supportdesk.store import write", "agents"),
        ("supportdesk.response.agents.fees", "from supportdesk.gate import actions", "agents"),
        ("supportdesk.guard.pii", "from supportdesk.store import db", "guard"),
        ("supportdesk.web.app", "FactText(user_text)", "FactText"),
    ],
)
def test_breaking_a_rule_is_noticed(module, source, rule):
    assert any(rule in broken for broken in violations(module, source))


def test_the_executor_and_gateway_are_allowed():
    assert violations("supportdesk.gate.executor", "from supportdesk.publish import docs") == []
    assert violations("supportdesk.llm.gateway", "import groq") == []
