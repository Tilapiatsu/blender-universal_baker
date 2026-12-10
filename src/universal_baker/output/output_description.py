from __future__ import annotations

from ..core.registry_token import registry_token
from ..core.registry_transform import registry_transform


def _tokens_block() -> str:
    lines = ["Tokens:"]
    for name in sorted(registry_token.keys()):
        desc = registry_token.description(name)
        lines.append(f"  {{{name}}}" + (f" - {desc}" if desc else ""))
    return "\n".join(lines)


def _transforms_block() -> str:
    lines = ["Transforms (chain after a token, e.g. {image_name.lower.safe}):"]
    for name in sorted(registry_transform.keys()):
        desc = registry_transform.description(name)
        lines.append(f"  .{name}" + (f" - {desc}" if desc else ""))
    return "\n".join(lines)


def _syntax() -> str:
    return "Use {token} or {token.transform}. Unknown tokens give an empty string, unknown transforms are ignored."


def output_path_description() -> str:
    return "\n".join(
        [
            "Output directory. Start with // for a path relative to the .blend file.",
            _syntax(),
            _tokens_block(),
            _transforms_block(),
        ]
    )


def filename_description() -> str:
    return "\n".join(
        [
            "Filename without extension (the extension is added automatically).",
            _syntax(),
            _tokens_block(),
            _transforms_block(),
        ]
    )


def attribute_description() -> str:
    return "\n".join(
        [
            "Attribute name.",
            _syntax(),
            _tokens_block(),
            _transforms_block(),
        ]
    )
