"""Canonical high-level layers used across the product.

One place to add, rename or reorder a layer. Framework profiles map files into
these ids, and PR reviews only ever show these high-level layers.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Layer:
    id: str
    label: str
    description: str


# Order = order shown in the UI. Adding a layer here is the only place needed.
LAYERS: tuple[Layer, ...] = (
    Layer("ui", "UI / Frontend", "User-facing screens and components."),
    Layer("api", "API", "HTTP entry points: routes, controllers and request/response schemas."),
    Layer("auth", "Auth", "Login, signup, tokens, sessions and permissions."),
    Layer("services", "Business Logic", "Core application logic, workflows and agents."),
    Layer("data", "Data & Storage", "Models, database access and persistence."),
    Layer("external", "External Services", "Clients and integrations with third-party systems."),
    Layer(
        "infra",
        "Infrastructure & Tooling",
        "Terraform, Docker, Nginx, scripts and project-level configuration.",
    ),
    Layer("shared", "Shared & Config", "Utilities, configuration and cross-cutting helpers."),
    Layer("tests", "Tests", "Automated tests."),
)

LAYER_BY_ID: dict[str, Layer] = {layer.id: layer for layer in LAYERS}
LAYER_IDS: frozenset[str] = frozenset(LAYER_BY_ID)
LAYER_ORDER: dict[str, int] = {layer.id: index for index, layer in enumerate(LAYERS)}


def layer_label(layer_id: str) -> str:
    layer = LAYER_BY_ID.get(layer_id)
    return layer.label if layer else layer_id


def ordered_layer_ids(layer_ids: set[str] | frozenset[str]) -> list[str]:
    return sorted(layer_ids, key=lambda lid: LAYER_ORDER.get(lid, len(LAYERS)))
