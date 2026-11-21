"""Group a person's reachable frontiers into stable exploration regions.

The engine and the LLM prompt share this module so a region the model names is
exactly one the engine can resolve. Only personal knowledge is passed in; no
room name, fixture identity or hidden map contents are revealed.
"""
from collections import deque

from ..world.grid import neighbors, routes_with_depth

MAX_REGIONS = 6


def compass(origin, target):
    """Cardinal direction of travel, kept short for the prompt."""
    dx, dy = target[0]-origin[0], target[1]-origin[1]
    if abs(dx) >= abs(dy):
        return "E" if dx > 0 else "W" if dx < 0 else ("N" if dy < 0 else "S")
    return "S" if dy > 0 else "N"


def regions(position, walkable, observed, limit=MAX_REGIONS):
    """Reachable frontiers clustered into nearby exploration regions.

    ``walkable`` and ``observed`` are the agent's own remembered sets, so two
    agents can receive different regions. Each region lists its nearest
    frontier as an access point, its path distance, compass direction and the
    number of still unobserved tiles bordering it.
    """
    parents, depth = routes_with_depth(position, set(walkable).__contains__)
    frontiers = [p for p in parents
                 if p != position and any(n not in observed for n in neighbors(p))]
    remaining = set(frontiers)
    found = []
    # Depth order makes the cluster anchor its nearest frontier and the id stable
    # while the agent stays put between decisions.
    for seed in sorted(frontiers, key=lambda p: (depth[p], p)):
        if seed not in remaining:
            continue
        remaining.discard(seed)
        cluster, queue = {seed}, deque([seed])
        while queue:
            for neighbor in neighbors(queue.popleft()):
                if neighbor in remaining:
                    remaining.discard(neighbor)
                    cluster.add(neighbor)
                    queue.append(neighbor)
        anchor = min(cluster, key=lambda p: (depth[p], p))
        unseen = {n for frontier in cluster for n in neighbors(frontier) if n not in observed}
        found.append(dict(id=f"r{anchor[0]}-{anchor[1]}", at=list(anchor), distance=depth[anchor],
                          direction=compass(position, anchor), unexplored=len(unseen)))
    found.sort(key=lambda region: (region["distance"], region["id"]))
    return found[:limit]
