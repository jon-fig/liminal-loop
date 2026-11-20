"""Validate participant selections and keep the configured turn order."""
def participants(names, roster):
    selected = tuple(names)
    if not selected or any(not name for name in selected):
        raise ValueError("ACTIVE_AGENTS requires a nonempty list of names.")
    if len(set(selected)) != len(selected):
        raise ValueError("ACTIVE_AGENTS contains duplicate names.")
    if any(name not in roster for name in selected):
        raise ValueError("ACTIVE_AGENTS accepts " + ", ".join(roster) + ".")
    return selected
