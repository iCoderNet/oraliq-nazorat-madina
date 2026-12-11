"""Xodimlar katalogi: YAML moslik jadvalini yuklash va xabardagi ijrochini aniq xodimga bog'lash."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .db import Database
from .models import Employee
from .text_utils import normalize

# O'zbek tilidagi qo'shimchalar va murojaat so'zlari: "Alisherga", "Dilnoza opaga", "Boburning"
_SUFFIXES = ("larga", "lariga", "ning", "niki", "ga", "ka", "qa", "ni", "da", "dan", "lar", "u", "y")
_HONORIFICS = {"aka", "opa", "domla", "ustoz", "xonim", "janob", "akaga", "opaga", "domlaga", "ustozga", "dotsent", "professor"}


def load_employees_yaml(path: str) -> tuple[list[Employee], dict[str, list[str]]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    emps = [Employee(
        key=e["key"], full_name=e["full_name"], aliases=e.get("aliases", []),
        telegram_username=e.get("telegram_username"), google_email=e.get("google_email"),
        groups=e.get("groups", []),
    ) for e in data.get("employees", [])]
    return emps, data.get("groups", {}) or {}


def _stem(word: str) -> str:
    for suf in _SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            return word[: -len(suf)]
    return word


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z'@_0-9]+", normalize(text)) if t not in _HONORIFICS]


@dataclass
class Resolution:
    employees: list[Employee] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    ambiguous: dict[str, list[Employee]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return bool(self.employees) and not self.unknown and not self.ambiguous


class Directory:
    def __init__(self, db: Database, groups: dict[str, list[str]] | None = None):
        self.db = db
        self.groups = groups or {}

    @classmethod
    def from_yaml(cls, db: Database, path: str) -> "Directory":
        emps, groups = load_employees_yaml(path)
        for e in emps:
            db.upsert_employee(e)
        return cls(db, groups)

    def resolve_one(self, mention: str) -> list[Employee]:
        emps = self.db.employees()
        raw = mention.strip()
        # 1) @username - eng ishonchli
        if raw.startswith("@"):
            u = raw[1:].lower()
            return [e for e in emps if (e.telegram_username or "").lower() == u]
        norm = normalize(raw)
        # 2) guruh / bo'lim nomi
        for gkey, names in self.groups.items():
            if norm == normalize(gkey) or any(norm == normalize(n) or normalize(n) in norm for n in names):
                return [e for e in emps if gkey in e.groups]
        # 3) to'liq ism yoki taxallus
        exact = [e for e in emps if norm in {normalize(e.full_name), *(normalize(a) for a in e.aliases)}]
        if exact:
            return exact
        # 4) tokenlar bo'yicha (qo'shimchalarni olib tashlab)
        toks = {_stem(t) for t in _tokens(raw)}
        scored: list[tuple[int, Employee]] = []
        for e in emps:
            name_toks = {_stem(t) for n in [e.full_name, *e.aliases] for t in _tokens(n)}
            score = len(toks & name_toks)
            if score:
                scored.append((score, e))
        if not scored:
            return []
        best = max(s for s, _ in scored)
        return [e for s, e in scored if s == best]

    def resolve(self, mentions: list[str]) -> Resolution:
        res = Resolution()
        seen: set[int] = set()
        for m in mentions:
            found = self.resolve_one(m)
            is_group = any(normalize(m) == normalize(g) or any(normalize(n) in normalize(m) for n in ns)
                           for g, ns in self.groups.items())
            if not found:
                res.unknown.append(m)
            elif len(found) > 1 and not is_group:
                res.ambiguous[m] = found
            else:
                for e in found:
                    if e.id not in seen:
                        seen.add(e.id)
                        res.employees.append(e)
        return res
