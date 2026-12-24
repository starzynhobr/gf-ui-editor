"""Receita de tema v2: padrões, validação defensiva, capacidades e tradução para `simple`.

Contrato compartilhado entre o Estúdio de Temas (tela) e o pintor de texturas
(`design/CONTRATO-RECEITA.md`). Qualquer módulo ausente ou valor inválido volta
ao padrão; nenhuma entrada malformada gera exceção.
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
from typing import Any

SCHEMA_VERSION = 2

# Todos os módulos previstos no contrato v2.
ALL_MODULES: tuple[str, ...] = (
    "window",
    "title",
    "corners",
    "pattern",
    "buttons",
    "topButtons",
    "slots",
    "character",
    "hud",
    "icons",
    "text",
    "windows",
)

# Módulos que o motor atual (`theme_engine.py` + `theme_family.py`) aplica de fato.
ENGINE_MODULES: tuple[str, ...] = (
    "window",
    "pattern",
    "buttons",
    "hud",
    "text",
)

# Controles por módulo que mudam de verdade a saída do motor atual.
ENGINE_MODULE_CONTROLS: dict[str, list[str]] = {
    "window": ["fill", "color", "color2", "border"],
    "pattern": ["kind", "strength", "size"],
    "buttons": ["color"],
    "hud": ["hp", "mp"],
    "text": ["xml_font_sync"],
}

# Módulos aceitos em `windows.<NomeXML>` (ajuste só de uma janela).
WINDOW_OVERRIDE_MODULES: tuple[str, ...] = (
    "window",
    "title",
    "corners",
    "pattern",
    "buttons",
    "topButtons",
    "slots",
)

_ENUMS: dict[str, dict[str, tuple[str, ...]]] = {
    "window": {
        "fill": ("flat", "gradient"),
    },
    "title": {
        "style": ("band", "plate", "line"),
        "align": ("center", "left"),
    },
    "corners": {
        "shape": ("square", "chamfer", "notch", "cut", "step", "round"),
        "where": ("all", "top", "bottom", "diagonal"),
        "ornament": ("none", "bracket", "rivet", "crystal", "leaf"),
    },
    "pattern": {
        "kind": ("none", "carbon", "grid", "diamond", "lines", "dots", "planks"),
    },
    "buttons": {
        "shape": ("square", "pill", "chamfer", "notch", "point"),
        "fill": ("gradient", "flat", "outline"),
    },
    "topButtons": {
        "shape": ("square", "round", "diamond", "crystal", "symbol"),
    },
    "slots": {
        "shape": ("square", "soft", "circle"),
    },
    "character": {
        "layout": ("columns", "side", "full"),
    },
    "hud": {
        "place": ("top", "bottom"),
        "photo": ("square", "round", "crystal", "helm", "shield", "diamond", "heart"),
        "plate": ("straight", "chamfer", "blade", "ribbon", "wing"),
        "targetPhoto": ("square", "round", "crystal", "helm", "shield", "diamond", "heart"),
        "targetPlate": ("straight", "chamfer", "blade", "ribbon", "wing"),
        "charges": ("diamond", "round", "square", "star", "heart", "crystal"),
    },
    "icons": {
        "mode": ("multi", "single"),
        "medal": ("crystal", "round", "helm", "diamond", "shield", "heart", "square"),
    },
}

_LIMITS: dict[str, dict[str, tuple[int, int]]] = {
    "window": {"borderWidth": (1, 4)},
    "corners": {"size": (4, 22)},
    "pattern": {"strength": (0, 100), "size": (8, 36)},
    "character": {"opacity": (10, 100), "veil": (0, 100)},
}

_COLOR_FIELDS: dict[str, frozenset[str]] = {
    "window": frozenset({"color", "color2", "panel", "border"}),
    "title": frozenset({"top", "bottom", "lineColor"}),
    "corners": frozenset({"ornamentColor"}),
    "pattern": frozenset({"color"}),
    "buttons": frozenset({"color"}),
    "topButtons": frozenset({"color"}),
    "slots": frozenset({"color", "border"}),
    "hud": frozenset({"hp", "mp", "exp"}),
    "icons": frozenset({"color"}),
    "text": frozenset({"color", "titleColor"}),
}

_BOOL_FIELDS: dict[str, frozenset[str]] = {
    "title": frozenset({"line"}),
    "pattern": frozenset({"onTitle"}),
    "topButtons": frozenset({"redClose"}),
}

DEFAULT_RECIPE_V2: dict[str, Any] = {
    "schema": SCHEMA_VERSION,
    "name": "Forja",
    "window": {
        "fill": "gradient",
        "color": "#1a1c22",
        "color2": "#101116",
        "panel": "#0d0e12",
        "border": "#07080a",
        "borderWidth": 2,
    },
    "title": {
        "style": "band",
        "top": "#2b2e37",
        "bottom": "#16181d",
        "line": True,
        "lineColor": "#f07a1f",
        "align": "center",
    },
    "corners": {
        "shape": "chamfer",
        "size": 8,
        "where": "all",
        "ornament": "none",
        "ornamentColor": "#f07a1f",
    },
    "pattern": {
        "kind": "carbon",
        "color": "#ffffff",
        "strength": 14,
        "size": 12,
        "onTitle": False,
    },
    "buttons": {
        "shape": "chamfer",
        "fill": "gradient",
        "color": "#34383f",
    },
    "topButtons": {
        "shape": "square",
        "color": "#f07a1f",
        "redClose": False,
    },
    "slots": {
        "color": "#0b0c0f",
        "border": "#343843",
        "shape": "square",
    },
    "character": {
        "image": None,
        "opacity": 85,
        "veil": 25,
        "layout": "columns",
    },
    "hud": {
        "place": "top",
        "topModel": "padrao",
        "bottomModel": "faixa",
        "targetModel": "padrao",
        "photo": "square",
        "plate": "chamfer",
        "targetPhoto": "square",
        "targetPlate": "chamfer",
        "hp": "#d8401f",
        "mp": "#2f7fd6",
        "exp": "#f07a1f",
        "charges": "diamond",
    },
    "icons": {
        "mode": "multi",
        "color": "#f07a1f",
        "medal": "crystal",
    },
    "text": {
        "color": "#eceef3",
        "titleColor": "#ffb27a",
        "sign": "Forja",
    },
    "windows": {},
}

_HEX_RE = re.compile(r"^[0-9a-fA-F]{6}$")
_V2_TO_ENGINE_PATTERN = {
    "carbon": "carbon",
    "grid": "grid",
    "lines": "diagonal",
    "dots": "dots",
}
_ENGINE_TO_V2_PATTERN = {
    "carbon": "carbon",
    "grid": "grid",
    "diagonal": "lines",
    "dots": "dots",
}
_PATTERN_SIZE_TO_V2 = {1: 12, 2: 20, 3: 30}


def is_studio_all() -> bool:
    """Modo de desenvolvimento: libera todos os módulos da receita v2 na tela."""
    return os.environ.get("GF_UI_STUDIO_ALL", "").strip().lower() in ("1", "true", "yes", "on")


def capabilities(all_modules: bool | None = None) -> list[str]:
    """Lista dos módulos que o motor atual aplica de verdade (ou todos em dev)."""
    show_all = is_studio_all() if all_modules is None else bool(all_modules)
    return list(ALL_MODULES if show_all else ENGINE_MODULES)


def module_controls(all_modules: bool | None = None) -> dict[str, list[str]]:
    """Mapa opcional módulo -> controles ativos no motor atual (vazio = todos os do módulo)."""
    show_all = is_studio_all() if all_modules is None else bool(all_modules)
    if show_all:
        return {}
    return {key: list(values) for key, values in ENGINE_MODULE_CONTROLS.items()}


def _clean_hex(value: object, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    stripped = value.strip()
    if not stripped.startswith("#"):
        return fallback
    cleaned = stripped[1:]
    if len(cleaned) == 3 and all(ch in "0123456789abcdefABCDEF" for ch in cleaned):
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) == 6 and _HEX_RE.match(cleaned):
        return f"#{cleaned.lower()}"
    return fallback


def _is_valid_hex(value: object) -> bool:
    return _clean_hex(value, "") != ""


def _clean_int(value: object, lo: int, hi: int, fallback: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    if isinstance(value, float) and not math.isfinite(value):
        return fallback
    rounded = int(round(value))
    if rounded < lo or rounded > hi:
        return fallback
    return rounded


def _is_valid_int(value: object, lo: int, hi: int) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    rounded = int(round(value))
    return lo <= rounded <= hi


def _validate_field(module: str, key: str, value: object, default_value: Any) -> tuple[bool, Any]:
    if key in _ENUMS.get(module, {}):
        if isinstance(value, str) and value in _ENUMS[module][key]:
            return True, value
        return False, default_value
    if key in _LIMITS.get(module, {}):
        lo, hi = _LIMITS[module][key]
        if _is_valid_int(value, lo, hi):
            return True, _clean_int(value, lo, hi, default_value)
        return False, default_value
    if key in _COLOR_FIELDS.get(module, ()):
        if _is_valid_hex(value):
            return True, _clean_hex(value, default_value)
        return False, default_value
    if key in _BOOL_FIELDS.get(module, ()):
        if isinstance(value, bool):
            return True, value
        return False, default_value
    if module == "character" and key == "image":
        if value is None:
            return True, None
        if isinstance(value, str) and value.strip():
            return True, value.strip()
        return False, None
    if module == "hud" and key in _HUD_MODELS:
        from .painter import modelos

        return (True, value) if modelos.valido(_HUD_MODELS[key], value) else (False, default_value)
    if module == "text" and key == "sign":
        if isinstance(value, str):
            return True, value[:40]
        return False, default_value
    return False, default_value


_HUD_MODELS = {"topModel": "top", "bottomModel": "bottom", "targetModel": "target"}
_IMAGE_LIMITS = {"opacity": (10, 100, 85), "veil": (0, 100, 30), "x": (0, 100, 50), "y": (0, 100, 50), "zoom": (100, 400, 100)}
# Só imagem embutida: a receita pode vir de outra pessoa e não deve apontar para arquivos do PC.
_IMAGE_DATA_RE = re.compile(r"data:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+")
MAX_IMAGE_CHARS = 3_000_000


def validate_images(raw: object) -> dict[str, dict[str, Any]]:
    """Imagens de fundo por janela; descarta o que não for imagem embutida ou janela conhecida."""
    from . import painter

    known = painter.image_windows()
    out: dict[str, dict[str, Any]] = {}
    for window, item in (raw.items() if isinstance(raw, dict) else ()):
        if window not in known or not isinstance(item, dict):
            continue
        image = item.get("image")
        if not isinstance(image, str) or len(image) > MAX_IMAGE_CHARS or not _IMAGE_DATA_RE.fullmatch(image):
            continue
        clean: dict[str, Any] = {"image": image, "area": "panel" if item.get("area") == "panel" else "window"}
        for key, (low, high, default) in _IMAGE_LIMITS.items():
            value = item.get(key, default)
            clean[key] = value if _is_valid_int(value, low, high) else default
        out[window] = clean
    return out


def _validate_module(module: str, raw_section: object) -> dict[str, Any]:
    defaults = DEFAULT_RECIPE_V2[module]
    source = raw_section if isinstance(raw_section, dict) else {}
    out: dict[str, Any] = {}
    for key, default_value in defaults.items():
        if key in source:
            _ok, cleaned = _validate_field(module, key, source[key], default_value)
            out[key] = cleaned
        else:
            out[key] = default_value
    return out


def _validate_windows(raw_windows: object) -> dict[str, dict[str, dict[str, Any]]]:
    if not isinstance(raw_windows, dict):
        return {}
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for raw_name, raw_override in raw_windows.items():
        if not isinstance(raw_name, str) or not isinstance(raw_override, dict):
            continue
        stem = raw_name.strip()
        if stem.lower().endswith(".xml"):
            stem = stem[:-4]
        if not stem or "/" in stem or "\\" in stem:
            continue
        cleaned_window: dict[str, dict[str, Any]] = {}
        for module in WINDOW_OVERRIDE_MODULES:
            raw_mod = raw_override.get(module)
            if not isinstance(raw_mod, dict):
                continue
            defaults = DEFAULT_RECIPE_V2[module]
            cleaned_mod: dict[str, Any] = {}
            for key, raw_val in raw_mod.items():
                if key not in defaults:
                    continue
                ok, cleaned = _validate_field(module, key, raw_val, defaults[key])
                if ok:
                    cleaned_mod[key] = cleaned
            if cleaned_mod:
                cleaned_window[module] = cleaned_mod
        if cleaned_window:
            result[stem] = cleaned_window
    return result


def default_recipe() -> dict[str, Any]:
    """Cópia independente da receita v2 padrão."""
    return copy.deepcopy(DEFAULT_RECIPE_V2)


def validate(raw: object) -> dict[str, Any]:
    """Normaliza qualquer entrada para uma receita v2 válida, sem nunca lançar exceção."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    data = raw if isinstance(raw, dict) else {}

    raw_name = data.get("name")
    name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else DEFAULT_RECIPE_V2["name"]

    result: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "name": name,
    }
    for module in ALL_MODULES:
        if module == "windows":
            result["windows"] = _validate_windows(data.get("windows"))
        else:
            result[module] = _validate_module(module, data.get(module))
    images = validate_images(data.get("images"))
    if images:
        result["images"] = images
    return result


def _v2_pattern_size_to_engine(size: int) -> int:
    if size <= 14:
        return 1
    if size <= 24:
        return 2
    return 3


def to_simple(recipe: object, simple: dict[str, Any] | None = None) -> dict[str, Any]:
    """Traduz a receita v2 para o formato `simple` do motor atual (`theme_engine.py`).

    Preserva configurações de base/modo/acabamento/máscaras já presentes em `simple` e
    sobrescreve tudo que a receita v2 controla no motor atual: fundo/degradê, destaque,
    contorno, trama, HP/MP e nome.
    """
    v2 = validate(recipe)
    base_simple = copy.deepcopy(simple) if isinstance(simple, dict) else {}
    out: dict[str, Any] = {
        "name": v2["name"],
        "base": base_simple.get("base") if base_simple.get("base") in ("modern", "official", "current") else "modern",
        "mode": "light" if base_simple.get("mode") == "light" else "dark",
        "surface": v2["window"]["color"].upper(),
        "accent": v2["buttons"]["color"].upper(),
        "trim": str(base_simple.get("trim") or ""),
        "finish": base_simple.get("finish") if base_simple.get("finish") in ("flat", "neumorphic", "tactile_3d") else "neumorphic",
        "hp_mode": base_simple.get("hp_mode") if base_simple.get("hp_mode") in ("default", "harmonize", "custom") else "default",
        "hp_color": v2["hud"]["hp"].upper(),
        "mp_color": v2["hud"]["mp"].upper(),
        "xml_font_sync": bool(base_simple.get("xml_font_sync", True)),
    }

    for extra_key in (
        "brightness",
        "protected_masks",
        "bevel_highlight_strength",
        "bevel_shadow_strength",
        "tactile_highlight_strength",
        "tactile_lip_strength",
        "surface_variation_strength",
    ):
        if extra_key in base_simple:
            out[extra_key] = base_simple[extra_key]

    # Fundo liso ou degradê (preserva paradas intermediárias e direção quando já existirem).
    if v2["window"]["fill"] == "gradient":
        prev_fill = base_simple.get("fill")
        direction = (
            prev_fill.get("direction")
            if isinstance(prev_fill, dict) and prev_fill.get("direction") in ("diagonal", "horizontal", "vertical")
            else "diagonal"
        )
        prev_stops = prev_fill.get("stops") if isinstance(prev_fill, dict) and isinstance(prev_fill.get("stops"), list) else []
        if 3 <= len(prev_stops) <= 5:
            stops = [v2["window"]["color"].upper(), *[str(c).upper() for c in prev_stops[1:-1]], v2["window"]["color2"].upper()]
        else:
            stops = [v2["window"]["color"].upper(), v2["window"]["color2"].upper()]
        out["fill"] = {"stops": stops, "direction": direction}
    else:
        out["fill"] = None

    # Contorno colorido (outline) / borda personalizada (trim).
    border = v2["window"]["border"].upper()
    if base_simple.get("outline"):
        out["outline"] = border
    elif border != DEFAULT_RECIPE_V2["window"]["border"].upper():
        out["outline"] = border
    else:
        out["outline"] = ""

    # Trama: apenas os desenhos que `pattern.py` implementa.
    pat = v2["pattern"]
    engine_kind = _V2_TO_ENGINE_PATTERN.get(pat["kind"])
    if engine_kind and pat["strength"] > 0:
        out["pattern"] = {
            "kind": engine_kind,
            "strength": max(10, min(100, int(pat["strength"]))),
            "size": _v2_pattern_size_to_engine(int(pat["size"])),
        }
    else:
        out["pattern"] = None

    # HP/MP: se o usuário mudou para cores próprias e o modo estava em padrão, ativa custom.
    default_hp = DEFAULT_RECIPE_V2["hud"]["hp"].upper()
    default_mp = DEFAULT_RECIPE_V2["hud"]["mp"].upper()
    if out["hp_mode"] == "default" and (out["hp_color"] not in (default_hp, "#D92E47") or out["mp_color"] not in (default_mp, "#1B68DB")):
        out["hp_mode"] = "custom"

    return out


def from_simple(simple: dict[str, Any] | None, recipe_v1: dict[str, Any] | None = None) -> dict[str, Any]:
    """Constrói uma receita v2 coerente a partir de `simple` (e receita v1 opcional)."""
    base = default_recipe()
    s = simple if isinstance(simple, dict) else {}
    pal = recipe_v1.get("palette", {}) if isinstance(recipe_v1, dict) and isinstance(recipe_v1.get("palette"), dict) else {}

    is_light = s.get("mode") == "light" or (isinstance(recipe_v1, dict) and recipe_v1.get("mode") == "light")
    name = str(s.get("name") or (recipe_v1.get("name") if isinstance(recipe_v1, dict) else "") or base["name"]).strip()
    surface = _clean_hex(s.get("surface") or pal.get("main_surface"), "#f5f7fa" if is_light else "#1a1c22")
    accent = _clean_hex(s.get("accent") or pal.get("scrollbar_thumb"), "#1487ce" if is_light else "#7c4ce0")
    border = _clean_hex(s.get("outline") or s.get("trim") or pal.get("outline_tint") or pal.get("outer_trim"), "#c3c9d4" if is_light else "#07080a")
    panel = _clean_hex(pal.get("secondary_surface"), "#e9eef5" if is_light else "#0d0e12")
    slot = _clean_hex(pal.get("recessed_slot"), "#dde5f0" if is_light else "#0b0c0f")
    slot_border = _clean_hex(pal.get("outer_trim") or s.get("trim"), "#b9c6d6" if is_light else "#343843")

    fill_raw = s.get("fill") if isinstance(s.get("fill"), dict) else (recipe_v1.get("fill") if isinstance(recipe_v1, dict) and isinstance(recipe_v1.get("fill"), dict) else None)
    stops = fill_raw.get("stops") if isinstance(fill_raw, dict) and isinstance(fill_raw.get("stops"), list) else []
    if len(stops) >= 2 and _is_valid_hex(stops[0]) and _is_valid_hex(stops[-1]):
        win_fill = "gradient"
        color1 = _clean_hex(stops[0], surface)
        color2 = _clean_hex(stops[-1], surface)
    else:
        win_fill = "flat"
        color1 = surface
        color2 = surface

    pat_raw = s.get("pattern") if isinstance(s.get("pattern"), dict) else (recipe_v1.get("pattern") if isinstance(recipe_v1, dict) and isinstance(recipe_v1.get("pattern"), dict) else None)
    if isinstance(pat_raw, dict) and pat_raw.get("kind") in _ENGINE_TO_V2_PATTERN:
        pat_kind = _ENGINE_TO_V2_PATTERN[pat_raw["kind"]]
        pat_strength = _clean_int(pat_raw.get("strength"), 0, 100, 30)
        pat_size = _PATTERN_SIZE_TO_V2.get(pat_raw.get("size"), 12)
    else:
        pat_kind = "none"
        pat_strength = 14
        pat_size = 12

    hp = _clean_hex(s.get("hp_color"), "#d92e47")
    mp = _clean_hex(s.get("mp_color"), "#1b68db")

    text_color = "#1b2029" if is_light else "#eceef3"
    title_color = "#ffffff" if not is_light else "#ffffff"

    return validate({
        "schema": SCHEMA_VERSION,
        "name": name,
        "window": {
            "fill": win_fill,
            "color": color1,
            "color2": color2,
            "panel": panel,
            "border": border,
            "borderWidth": 1 if is_light else 2,
        },
        "title": {
            "style": "band",
            "top": accent,
            "bottom": _clean_hex(pal.get("down_gradient_stops", [[0, accent]])[0][1] if isinstance(pal.get("down_gradient_stops"), list) and pal.get("down_gradient_stops") else accent, accent),
            "line": True,
            "lineColor": accent,
            "align": "center",
        },
        "corners": {
            "shape": "square",
            "size": 8,
            "where": "all",
            "ornament": "none",
            "ornamentColor": accent,
        },
        "pattern": {
            "kind": pat_kind,
            "color": "#000000" if is_light else "#ffffff",
            "strength": pat_strength,
            "size": pat_size,
            "onTitle": False,
        },
        "buttons": {
            "shape": "square",
            "fill": "gradient",
            "color": accent,
        },
        "topButtons": {
            "shape": "square",
            "color": accent,
            "redClose": False,
        },
        "slots": {
            "color": slot,
            "border": slot_border,
            "shape": "square",
        },
        "character": {
            "image": None,
            "opacity": 85,
            "veil": 25,
            "layout": "columns",
        },
        "hud": {
            "photo": "square",
            "plate": "straight",
            "targetPhoto": "square",
            "targetPlate": "straight",
            "hp": hp,
            "mp": mp,
            "exp": accent,
            "charges": "round",
        },
        "icons": {
            "mode": "multi",
            "color": accent,
            "medal": "round",
        },
        "text": {
            "color": text_color,
            "titleColor": title_color,
            "sign": name,
        },
        "windows": {},
    })
