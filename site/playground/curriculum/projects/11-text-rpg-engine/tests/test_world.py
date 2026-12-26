from engine.world import World


def test_world_loads_rooms():
    w = World.from_json("data/rooms.json")
    assert "entrance" in w.rooms
    assert "library" in w.rooms


def test_world_navigation():
    w = World.from_json("data/rooms.json")
    assert w.move("entrance", "north") == "library"
    assert w.move("entrance", "west") is None
