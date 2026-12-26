def apply_damage(hp: int, dmg: int, shield: int = 0) -> int:
    """Return remaining HP after shield mitigation, clamped at 0."""
    net = max(0, dmg - shield)
    return max(0, hp - net)


def heal(hp: int, amount: int, max_hp: int) -> int:
    """Restore HP without exceeding max_hp."""
    return min(max_hp, hp + max(0, amount))
