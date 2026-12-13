"""Canonical framework ids.

Every framework profile uses one of these ids, and the database stores the
same uppercase value, so detection, lookup and persistence cannot drift apart.
"""
from __future__ import annotations

from enum import Enum


class Framework(str, Enum):
    FASTAPI = "FASTAPI"
    DJANGO = "DJANGO"
    EXPRESS = "EXPRESS"
    FLASK = "FLASK"
    GO = "GO"
    NESTJS = "NESTJS"
    NEXTJS = "NEXTJS"
    RAILS = "RAILS"
    REACT = "REACT"
    SPRING = "SPRING"
