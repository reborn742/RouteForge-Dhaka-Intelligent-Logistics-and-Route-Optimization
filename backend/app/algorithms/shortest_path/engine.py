
from __future__ import annotations

import heapq
import itertools
import math
import time
from typing import Any, Callable

import networkx as nx

from app.geospatial.graph import (
    get_astar_heuristic_scale,
    haversine_distance,
)


def edge_length(
    graph: nx.MultiDiGraph,
    source: Any,
    target: Any,
) -> float:
    """Return the minimum valid length among parallel directed edges."""
    parallel_edges = graph.get_edge_data(source, target)

    if not parallel_edges:
        raise ValueError(
            f"No directed edge exists from {source!r} to {target!r}."
        )

    lengths: list[float] = []

    for key, attributes in parallel_edges.items():
        try:
            length = float(attributes["length"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Directed edge {source!r}->{target!r} "
                f"(key={key!r}) has no valid length."
            ) from exc

        if not math.isfinite(length) or length <= 0:
            raise ValueError(
                f"Directed edge {source!r}->{target!r} "
                f"(key={key!r}) must have a finite positive length."
            )

        lengths.append(length)

    return min(lengths)


def _validated_heuristic_value(
    heuristic: Callable[[Any], float],
    node: Any,
) -> float:
    """Evaluate a heuristic and reject invalid values."""
    try:
        estimate = float(heuristic(node))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"The routing heuristic returned an invalid value for node {node!r}."
        ) from exc

    if not math.isfinite(estimate) or estimate < 0:
        raise ValueError(
            "The routing heuristic must be finite and non-negative."
        )

    return estimate


def _search(
    graph: nx.MultiDiGraph,
    start: Any,
    goal: Any,
    heuristic: Callable[[Any], float],
    algorithm: str,
) -> dict[str, Any]:
    """Run Dijkstra or A* on a directed NetworkX graph."""
    if not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Routing requires a NetworkX MultiDiGraph.")

    if not graph.is_directed():
        raise ValueError("Routing requires a directed road graph.")

    if start not in graph:
        raise ValueError(f"Start node {start!r} is not in the graph.")

    if goal not in graph:
        raise ValueError(f"Goal node {goal!r} is not in the graph.")

    started_at = time.perf_counter()

    distances: dict[Any, float] = {start: 0.0}
    previous: dict[Any, Any] = {}

    sequence = itertools.count()

    initial_estimate = _validated_heuristic_value(
        heuristic,
        start,
    )

    queue = [
        (
            initial_estimate,
            0.0,
            next(sequence),
            start,
        )
    ]

    explored_nodes = 0

    while queue:
        _, current_distance, _, current = heapq.heappop(queue)

        if current_distance != distances.get(current):
            continue

        explored_nodes += 1

        if current == goal:
            break

        for neighbor in graph.successors(current):
            weight = edge_length(graph, current, neighbor)
            candidate_distance = current_distance + weight

            if candidate_distance < distances.get(neighbor, math.inf):
                distances[neighbor] = candidate_distance
                previous[neighbor] = current

                estimate = _validated_heuristic_value(
                    heuristic,
                    neighbor,
                )

                heapq.heappush(
                    queue,
                    (
                        candidate_distance + estimate,
                        candidate_distance,
                        next(sequence),
                        neighbor,
                    ),
                )

    elapsed_ms = (time.perf_counter() - started_at) * 1000

    if goal not in distances:
        raise nx.NetworkXNoPath(
            f"No directed route exists from {start!r} to {goal!r}."
        )

    path = [goal]
    current = goal

    while current != start:
        if current not in previous:
            raise RuntimeError(
                "Could not reconstruct the calculated shortest path."
            )

        current = previous[current]
        path.append(current)

    path.reverse()

    return {
        "algorithm": algorithm,
        "path": path,
        "distance_m": distances[goal],
        "explored_nodes": explored_nodes,
        "execution_time_ms": elapsed_ms,
    }


def dijkstra(
    graph: nx.MultiDiGraph,
    start: Any,
    goal: Any,
) -> dict[str, Any]:
    """Find a shortest directed path using Dijkstra's algorithm."""
    return _search(
        graph=graph,
        start=start,
        goal=goal,
        heuristic=lambda _: 0.0,
        algorithm="Dijkstra",
    )


def astar(
    graph: nx.MultiDiGraph,
    start: Any,
    goal: Any,
) -> dict[str, Any]:
    """
    Find a shortest directed path using A*.

    The Haversine heuristic is multiplied by a graph-wide conservative
    scale. This keeps it admissible even when stored edge lengths are
    marginally shorter than the calculated endpoint distances.

    The graph must remain unchanged after the scale is calculated.
    """
    if not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("Routing requires a NetworkX MultiDiGraph.")

    if start not in graph:
        raise ValueError(f"Start node {start!r} is not in the graph.")

    if goal not in graph:
        raise ValueError(f"Goal node {goal!r} is not in the graph.")

    try:
        goal_latitude = float(graph.nodes[goal]["y"])
        goal_longitude = float(graph.nodes[goal]["x"])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"Goal node {goal!r} has invalid coordinates."
        ) from exc

    if (
        not math.isfinite(goal_latitude)
        or not math.isfinite(goal_longitude)
        or not -90 <= goal_latitude <= 90
        or not -180 <= goal_longitude <= 180
    ):
        raise ValueError(
            f"Goal node {goal!r} has invalid coordinates."
        )

    heuristic_scale = get_astar_heuristic_scale(graph)

    def heuristic(node: Any) -> float:
        try:
            latitude = float(graph.nodes[node]["y"])
            longitude = float(graph.nodes[node]["x"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Road graph node {node!r} has invalid coordinates."
            ) from exc

        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            raise ValueError(
                f"Road graph node {node!r} has invalid coordinates."
            )

        return heuristic_scale * haversine_distance(
            latitude,
            longitude,
            goal_latitude,
            goal_longitude,
        )

    return _search(
        graph=graph,
        start=start,
        goal=goal,
        heuristic=heuristic,
        algorithm="A*",
    )
