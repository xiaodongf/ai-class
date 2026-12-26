import json
from pathlib import Path
from typing import Optional


class World:
    def __init__(self, rooms: dict):
        self.rooms = rooms

    @classmethod
    def from_json(cls, path: str) -> "World":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data)

    def describe(self, room_id: str) -> str:
        room = self.rooms[room_id]
        exits = ", ".join(sorted(room.get("exits", {}).keys())) or "none"
        return f"{room['title']}: {room['desc']} (Exits: {exits})"

    def move(self, room_id: str, direction: str) -> Optional[str]:
        return self.rooms[room_id].get("exits", {}).get(direction.lower())
