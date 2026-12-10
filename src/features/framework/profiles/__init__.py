"""Auto-registration point for framework profiles.

Adding a framework: create a module in this package that exports ``PROFILE``,
then import and register it here. Nothing else in the core needs to change.
"""
from __future__ import annotations

from src.features.framework.profiles import (
    django,
    express,
    fastapi,
    flask,
    go,
    nestjs,
    nextjs,
    rails,
    react,
    spring,
)
from src.features.framework.registry import register

for _module in (django, express, fastapi, flask, go, nestjs, nextjs, rails, react, spring):
    register(_module.PROFILE)

__all__ = ["django", "express", "fastapi", "flask", "go", "nestjs", "nextjs", "rails", "react", "spring"]