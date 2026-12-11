"""Session history for locations visited in the learning workbench."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Location:
    module: str
    selection: tuple
    view: int
    directory: int


class Navigation:
    def __init__(self):
        self.locations = []
        self.index = -1

    def record(self, location):
        if self.index >= 0 and self.locations[self.index] == location:
            return
        del self.locations[self.index + 1:]
        self.locations.append(location)
        self.index = len(self.locations) - 1

    def can_move(self, delta):
        return 0 <= self.index + delta < len(self.locations)

    def move(self, delta):
        if self.can_move(delta):
            self.index += delta
            return self.locations[self.index]
        return None
