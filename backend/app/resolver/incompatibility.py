from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Union

from .term import Term


@dataclass
class RootCause:
    pass


@dataclass
class DependencyCause:
    package: str
    version: str


@dataclass
class ConflictCause:
    left: Incompatibility
    right: Incompatibility


IncompatibilityCause = Union[RootCause, DependencyCause, ConflictCause]


@dataclass
class Incompatibility:
    terms: list[Term]
    cause: IncompatibilityCause
    id: int = field(default=0)

    _id_counter: int = field(default=0, init=False, repr=False)

    def __post_init__(self):
        Incompatibility._id_counter += 1
        self.id = Incompatibility._id_counter

    @property
    def is_failure(self) -> bool:
        return len(self.terms) == 0

    def __str__(self):
        if not self.terms:
            return "FAILURE"
        return " AND ".join(str(t) for t in self.terms)

    def __hash__(self):
        return self.id

    def __eq__(self, other):
        if not isinstance(other, Incompatibility):
            return NotImplemented
        return self.id == other.id
