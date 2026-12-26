from engine.combat import apply_damage, heal


def test_basic_damage_and_shield():
    assert apply_damage(30, 10, shield=3) == 23


def test_hp_never_negative():
    assert apply_damage(5, 25, shield=0) == 0


def test_heal_clamped_to_max():
    assert heal(25, 20, max_hp=30) == 30
