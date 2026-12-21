"""The check that no two places hold resources in opposite order.

A step reserves everything it takes together, so it never waits holding part of its own take. A
class, a sequence's ``reserve:`` and a call keep a resource while the steps inside take others:
that is holding one while taking another. Two places that do it the other way round (``A`` then
``B`` here, ``B`` then ``A`` there, or a longer loop ``A``, ``B``, ``C``, ``A``) can wait for each
other for ever when they run at the same time, so the run is refused before anything connects.

The graph is over resources (what the station's roles name), not role names. A whole switch
counts as holding every one of its channels.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field


class Level(BaseModel):
    """One level of a path: a place that keeps *resources* while the levels inside it run."""

    model_config = ConfigDict(frozen=True)

    place: str
    resources: frozenset[str] = frozenset()
    # A switch resource this level takes whole, so it holds every channel of it.
    whole_switches: frozenset[str] = frozenset()


class Path(BaseModel):
    """The levels one test runs inside, outermost first; the last is the test's own step."""

    model_config = ConfigDict(frozen=True)

    levels: tuple[Level, ...]


class Edge(BaseModel):
    """*holder* keeps ``source`` while *taker* takes ``target``."""

    model_config = ConfigDict(frozen=True)

    source: str
    target: str
    holder: str
    taker: str


class Nesting(BaseModel):
    """Every "holds R while taking S" of a run, built from its paths."""

    edges: dict[tuple[str, str], Edge] = Field(default_factory=dict)

    @classmethod
    def of(cls, paths: Iterable[Path], channels: Mapping[str, frozenset[str]]) -> Nesting:
        """The graph of *paths*; *channels* lists the channel nodes of each switch the run uses,
        so a whole switch holds all of them."""
        nesting = cls()
        for path in paths:
            expanded = [_nodes(level, channels) for level in path.levels]
            kept: set[str] = set()  # held by an outer level: taking it again never waits
            for j, inner in enumerate(path.levels):
                for i in range(j):
                    outer = path.levels[i]
                    for source in expanded[i]:
                        for target in expanded[j] - kept:
                            if (source, target) not in nesting.edges:
                                nesting.edges[(source, target)] = Edge(
                                    source=source,
                                    target=target,
                                    holder=outer.place,
                                    taker=inner.place,
                                )
                kept |= expanded[j]
        return nesting

    def cycle(self) -> list[Edge] | None:
        """The edges of one loop of the graph, in order, or ``None`` when there is none."""
        successors: dict[str, list[str]] = {}
        for source, target in self.edges:
            successors.setdefault(source, []).append(target)
        done: set[str] = set()
        for start in sorted(successors):
            found = self._walk(start, successors, done, [], set())
            if found is not None:
                return found
        return None

    def _walk(
        self,
        node: str,
        successors: dict[str, list[str]],
        done: set[str],
        trail: list[str],
        on_trail: set[str],
    ) -> list[Edge] | None:
        if node in on_trail:
            loop = trail[trail.index(node) :] + [node]
            return [self.edges[(a, b)] for a, b in zip(loop, loop[1:], strict=False)]
        if node in done:
            return None
        trail.append(node)
        on_trail.add(node)
        for target in sorted(successors.get(node, ())):
            found = self._walk(target, successors, done, trail, on_trail)
            if found is not None:
                return found
        trail.pop()
        on_trail.discard(node)
        done.add(node)
        return None


def _nodes(level: Level, channels: Mapping[str, frozenset[str]]) -> frozenset[str]:
    """The nodes a level holds: its resources, and for a whole switch every channel of it."""
    nodes = set(level.resources)
    for switch in level.whole_switches:
        nodes.add(switch)
        nodes |= channels.get(switch, frozenset())
    return frozenset(nodes)


def channel_node(switch: str, channel: str) -> str:
    """The node of one channel of a switch."""
    return f"{switch}/{channel}"


def message(loop: list[Edge]) -> str:
    """The refusal naming every place of the loop, and the fix."""
    steps = "\n".join(
        f"  {edge.holder} keeps `{edge.source}` while {edge.taker} takes `{edge.target}`"
        for edge in loop
    )
    names = " -> ".join([loop[0].source, *(edge.target for edge in loop)])
    return (
        "Cannot start the run: these places keep and take instruments in opposite orders "
        f"({names}), so two of them running at the same time could wait for each other "
        "for ever:\n"
        f"{steps}\n"
        "Fix: make every place keep and take them in the same order, or reserve all of them "
        "at the outer place (a class's `usefixtures` or a sequence's `reserve:`) so the steps "
        "inside take nothing the outer place does not already keep."
    )
