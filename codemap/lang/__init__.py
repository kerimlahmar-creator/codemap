"""Language plugins. To add one: subclass ``Language`` in a new module and list it here."""

import os

from .base import Language
from .csharp import CSharp
from .go import Go
from .java import Java
from .javascript import JavaScript
from .luau import Luau
from .python import Python
from .rust import Rust

LANGUAGES = [Python, JavaScript, Luau, Go, Rust, Java, CSharp]

EXTENSIONS = {ext: name for cls in LANGUAGES for ext, name in cls.extensions.items()}


def lang_of(path):
    return EXTENSIONS[os.path.splitext(path)[1].lower()]


__all__ = ["Language", "LANGUAGES", "EXTENSIONS", "lang_of"]
