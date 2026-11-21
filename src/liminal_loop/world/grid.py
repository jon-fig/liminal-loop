"""Four-neighbor navigation and symmetric center-to-center grid visibility."""
from collections import deque

def neighbors(p):
    x,y = p
    return ((x,y-1),(x+1,y),(x,y+1),(x-1,y))

def distance(a,b):
    return abs(a[0]-b[0])+abs(a[1]-b[1])

def routes_from(start, passable, goal=None):
    """Breadth-first predecessor tree, optionally stopping at a destination."""
    queue = deque([start])
    parents = {start: None}
    while queue:
        pos = queue.popleft()
        if pos == goal:
            break
        for p in neighbors(pos):
            if p not in parents and passable(p):
                parents[p] = pos
                queue.append(p)
    return parents

def routes_with_depth(start, passable):
    """Breadth-first predecessor tree and path lengths from start."""
    queue = deque([start])
    parents = {start: None}
    depth = {start: 0}
    while queue:
        pos = queue.popleft()
        for p in neighbors(pos):
            if p not in parents and passable(p):
                parents[p] = pos
                depth[p] = depth[pos] + 1
                queue.append(p)
    return parents, depth

def shortest_path(start, goal, passable):
    """Return steps after start, or None if goal is unreachable."""
    parents = routes_from(start, passable, goal)
    return path_to(parents, goal)

def path_to(parents, goal):
    """Recover the steps to a reached tile from a routes_from predecessor tree."""
    if goal not in parents:
        return None
    path = []
    while parents[goal] is not None:
        path.append(goal)
        goal = parents[goal]
    return path[::-1]

def next_step(start, goal, passable):
    path = shortest_path(start, goal, passable)
    if path is None:
        return None
    return path[0] if path else start

def line_of_sight(start, end, opaque):
    x,y = start
    dx,dy = end[0]-x,end[1]-y
    sx,sy = (1 if dx>0 else -1),(1 if dy>0 else -1)
    nx,ny = abs(dx),abs(dy)
    ix=iy=0
    while (x,y) != end:
        cross = (1+2*ix)*ny - (1+2*iy)*nx
        if cross == 0 and (opaque((x+sx,y)) or opaque((x,y+sy))):
            return False
        if cross <= 0:
            x += sx
            ix += 1
        if cross >= 0:
            y += sy
            iy += 1
        if (x,y) != end and opaque((x,y)):
            return False
    return True
