class Player:
    def __init__(self, name: str, hp: int = 30, start_room: str = "entrance"):
        self.name = name
        self.hp = hp
        self.max_hp = hp
        self.room = start_room
        self.inventory: list[str] = []

    def add_item(self, item: str) -> None:
        if item not in self.inventory:
            self.inventory.append(item)

    def is_alive(self) -> bool:
        return self.hp > 0

    def __repr__(self) -> str:
        return f"Player({self.name!r}, hp={self.hp}/{self.max_hp}, room={self.room!r}, items={self.inventory})"
