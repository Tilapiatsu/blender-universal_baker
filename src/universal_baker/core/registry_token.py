from __future__ import annotations

from collections.abc import Callable
from typing import Any


class TokenRegistry:
    _tokens: dict[str, Callable] = {}
    _description: dict[str, str | None] = {}

    @classmethod
    def register(cls, name: str, callback: Callable, description: str | None = None):
        cls._tokens[name] = callback
        cls._description[name] = description

    @classmethod
    def unregister(cls, name: str):
        cls._tokens.pop(name, None)
        cls._description.pop(name, None)

    @classmethod
    def resolve(cls, token: str, variables: dict[str, Any]):
        callback = cls._tokens.get(token)

        if callback is None:
            return ""

        return str(callback(variables))

    @classmethod
    def description(cls, name: str) -> str | None:
        return cls._description.get(name)

    def __getitem__(self, baker_id: str) -> Callable:
        return self._tokens[baker_id]

    def exists(self, token: str) -> bool:
        return token in self._tokens

    def items(self):
        return self._tokens.items()

    def values(self):
        return self._tokens.values()

    def keys(self):
        return self._tokens.keys()


registry_token = TokenRegistry()
