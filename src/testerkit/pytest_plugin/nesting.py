"""The check that no two places hold resources in opposite order.

A step reserves everything it takes together, so it never waits holding part of its own take. A
class, a sequence's ``reserve:`` and a call keep a resource while the steps inside take others:
that is holding one while taking another. Two places that do it the other way round (``A`` then
``B`` here, ``B`` then ``A`` there, or a longer loop ``A``, ``B``, ``C``, ``A``) can wait for each
other for ever when they run at the same time, so the run is refused before anything connects.

The graph is over what is locked: resources (what the station's roles name, not role names),
channels of a switch, and whole switches. A whole switch and any one of its channels are in each
other's way (:func:`_in_the_way`), two channels are not. That is read from the names, so it holds
for a channel that only another run names. Another instrument at the switch's address is in the
way of the whole switch, not of its channels.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field


class Level(BaseModel):
    """One level of a path: a place that keeps *resources* while the levels inside it run."""

    model_config = ConfigDict(frozen=True)

    place: str
    resources: frozenset[str] = frozenset()
    # The switch resources this level takes whole, so it holds the address and every channel.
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
    def of(cls, paths: Iterable[Path]) -> Nesting:
        """The graph of *paths*."""
        nesting = cls()
        for path in paths:
            nodes = [
                level.resources
                | level.whole_switches
                | {whole_node(s) for s in level.whole_switches}
                for level in path.levels
            ]
            kept: set[str] = set()  # held by an outer level: taking it again never waits
            for j, inner in enumerate(path.levels):
                taken = {n for n in nodes[j] if n not in kept and _whole_of(n) not in kept}
                for i in range(j):
                    outer = path.levels[i]
                    for source in nodes[i]:
                        for target in taken:
                            if (source, target) not in nesting.edges:
                                nesting.edges[(source, target)] = Edge(
                                    source=source,
                                    target=target,
                                    holder=outer.place,
                                    taker=inner.place,
                                )
                kept |= nodes[j]
        return nesting

    def cycle(self) -> list[Edge] | None:
        """The edges of one loop of the graph, in order, or ``None`` when there is none.

        A place that takes a resource waits for every place that keeps one in its way."""
        keepers = sorted({source for source, _ in self.edges})
        waits: dict[str, list[tuple[Edge, str]]] = {}
        in_the_way = {
            target: [k for k in keepers if _in_the_way(target, k)]
            for target in {target for _, target in self.edges}
        }
        for (source, target), edge in sorted(self.edges.items()):
            waits.setdefault(source, []).extend((edge, k) for k in in_the_way[target])
        done: set[str] = set()
        for start in keepers:
            found = self._walk(start, waits, done, [], [])
            if found is not None:
                return found
        return None

    def _walk(
        self,
        node: str,
        waits: dict[str, list[tuple[Edge, str]]],
        done: set[str],
        trail: list[str],
        walked: list[Edge],
    ) -> list[Edge] | None:
        """*walked* are the edges between the nodes of *trail* and on to *node*."""
        if node in trail:
            return walked[trail.index(node) :]
        if node in done:
            return None
        for edge, keeper in waits.get(node, ()):
            found = self._walk(keeper, waits, done, [*trail, node], [*walked, edge])
            if found is not None:
                return found
        done.add(node)
        return None


# Between a switch's resource and the channel; no VISA address or role name has it.
_CHANNEL = "/channel "


def channel_node(switch: str, channel: str) -> str:
    """The node of one channel of a switch."""
    return f"{switch}{_CHANNEL}{channel}"


def whole_node(switch: str) -> str:
    """The node of a switch taken whole."""
    return f"{switch} as a whole"


def _whole_of(node: str) -> str | None:
    """The whole switch that a channel's node belongs to; ``None`` for any other node."""
    switch, channel, _ = node.partition(_CHANNEL)
    return whole_node(switch) if channel else None


def _in_the_way(a: str, b: str) -> bool:
    """True when one place cannot take *a* while another keeps *b*."""
    return a == b or _whole_of(a) == b or _whole_of(b) == a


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
