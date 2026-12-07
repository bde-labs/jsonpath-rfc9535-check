from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Tuple


@dataclass(frozen=True)
class NameSelector:
    name: str


@dataclass(frozen=True)
class WildcardSelector:
    pass


@dataclass(frozen=True)
class IndexSelector:
    index: int


@dataclass(frozen=True)
class SliceSelector:
    start: Optional[int]
    end: Optional[int]
    step: Optional[int]


@dataclass(frozen=True)
class FilterSelector:
    expression: Any


@dataclass(frozen=True)
class ChildSegment:
    selectors: Tuple[Any, ...]
    has_inner_bracket_ws: bool = False


@dataclass(frozen=True)
class DescendantSegment:
    selectors: Tuple[Any, ...]
    has_inner_bracket_ws: bool = False


@dataclass(frozen=True)
class QueryAst:
    root: str
    segments: Tuple[Any, ...]

    @property
    def singular(self) -> bool:
        return all(isinstance(s, ChildSegment) and not s.has_inner_bracket_ws
                   and len(s.selectors) == 1 and isinstance(s.selectors[0], (NameSelector, IndexSelector))
                   for s in self.segments)


@dataclass(frozen=True)
class LiteralExpr:
    value: Any


@dataclass(frozen=True)
class FunctionCallExpr:
    name: str
    arguments: Tuple[Any, ...]


@dataclass(frozen=True)
class TestExpr:
    expression: Any


@dataclass(frozen=True)
class ComparisonExpr:
    left: Any
    operator: str
    right: Any


@dataclass(frozen=True)
class LogicalNotExpr:
    expression: Any


@dataclass(frozen=True)
class LogicalAndExpr:
    left: Any
    right: Any


@dataclass(frozen=True)
class LogicalOrExpr:
    left: Any
    right: Any


class _Nothing:
    def __repr__(self) -> str:
        return 'NOTHING'


NOTHING = _Nothing()


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    position: int
    message: str
    hint: Optional[str] = None


@dataclass(frozen=True)
class MatchItem:
    path: str
    value: Any


@dataclass(frozen=True)
class QueryResult:
    query: str
    valid: bool
    passed: bool
    findings: Tuple[Finding, ...]
    matches: Optional[Tuple[MatchItem, ...]] = None
    id: Optional[str] = None
    line: Optional[int] = None
    expect_valid: Optional[bool] = None
