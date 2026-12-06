from __future__ import annotations

from collections.abc import Callable


class TransformRegistry:
    _transforms: dict[str, Callable] = {}
    _descriptions: dict[str, str] = {}

    @classmethod
    def register(cls, name: str, callback: Callable, description: str | None = None):
        cls._transforms[name] = callback

        if description is None:
            return

        cls._descriptions[name] = description

    @classmethod
    def apply(cls, value: str, transform: str):
        callback = cls._transforms.get(transform)

        if callback is None:
            return value

        return callback(value)

    def __getitem__(self, transform: str) -> Callable:
        return self._transforms[transform]

    @classmethod
    def description(cls, name: str) -> str:
        return cls._descriptions.get(name, "")

    def exists(self, token: str) -> bool:
        return token in self._transforms

    def items(self):
        return self._transforms.items()

    def values(self):
        return self._transforms.values()

    def keys(self):
        return self._transforms.keys()


registry_transform = TransformRegistry()
