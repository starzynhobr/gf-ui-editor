"""Gera dezenas de temas na memória e procura defeitos sozinho, janela por janela.

Uso: python harness/theme_sweep.py <pasta de saída> [--workers 8] [--only ember,preto] [--seed 7 --count 27]

Nada é criado em GF UI Projects nem no jogo: as texturas da UI Violet guardada são pintadas na
memória e cada janela é montada como o jogo monta. O que se procura:
- emenda: dois pixels vizinhos que na Violet têm a mesma cor e no tema dão um salto (faixa ou canto
  da janela que ficou fora do degradê);
- sobrou: área lisa que continua com a cor da Violet;
- texto: letra que ficou difícil de ler sobre o fundo novo e na Violet não era.
Sai um relatorio.json e uma imagem por defeito diferente (defeitos iguais em temas diferentes contam juntos).
"""

from __future__ import annotations

import argparse
import colorsys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
import time

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from gf_ui_editor import pattern, theme_engine as te, theme_family as tf  # noqa: E402
from gf_ui_editor.theme_engine import connected_components_4  # noqa: E402
from gf_ui_editor.ui_health import _controls  # noqa: E402

SEAM_STEP, SEAM_RUN, LEFT_AREA = 0.045, 24, 500
FAR = 4
READABLE, WAS_READABLE = 2.2, 3.0


def combos() -> dict[str, dict]:
    found = {preset["id"]: dict(preset["simple"]) for preset in te.PRESETS if preset["base"] == "modern"}
    base = {"base": "modern", "trim": "", "hp_mode": "default", "hp_color": "#D92E47", "mp_color": "#1B68DB", "xml_font_sync": True}

    def add(name: str, mode: str, surface: str, accent: str, finish: str = "flat", **extra: object) -> None:
        found[name] = {**base, "name": name, "mode": mode, "surface": surface, "accent": accent, "finish": finish, **extra}

    add("preto", "dark", "#000000", "#FFFFFF")
    add("branco", "light", "#FFFFFF", "#000000")
    add("cinza-medio", "dark", "#808080", "#C0C0C0")
    add("amarelo", "light", "#FFE100", "#7A5C00", "neumorphic")
    add("verde-vivo", "dark", "#00401A", "#00FF66", "tactile_3d")
    add("vermelho-contorno", "dark", "#3A0008", "#FF2040", outline="#FFD0D0")
    add("igual-violet", "dark", "#542484", "#3A0CA3")
    add("borda", "light", "#F4F4F4", "#4D2F00", trim="#D2B378")
    for direction in te.FILL_DIRECTIONS:
        add(f"degrade-{direction}", "dark", "#202020", "#3070D0", fill={"stops": ["#0A0A0A", "#E0E0E0"], "direction": direction})
    add("degrade-claro", "light", "#FFFFFF", "#D04080", "neumorphic", fill={"stops": ["#FFE0F0", "#E0F0FF", "#F0FFE0"], "direction": "diagonal"})
    add("degrade-contorno", "dark", "#101020", "#40C0FF", outline="#FFFFFF", fill={"stops": ["#200040", "#004060"], "direction": "vertical"})
    for kind in pattern.KINDS:
        add(f"trama-{kind}", "dark", "#1C1D21", "#D9601A", pattern={"kind": kind, "strength": 100, "size": 2})
    add("trama-degrade", "light", "#F0F0F0", "#205080", fill={"stops": ["#FFFFFF", "#90B0D0"], "direction": "diagonal"}, pattern={"kind": "grid", "strength": 60, "size": 1})
    return found


def random_combos(seed: int, count: int) -> dict[str, dict]:
    """Temas sorteados, sempre os mesmos para a mesma seed."""
    draw, found = random.Random(seed), {}

    def color(low: float, high: float) -> str:
        red, green, blue = colorsys.hls_to_rgb(draw.random(), draw.uniform(low, high), draw.uniform(0, 1))
        return f"#{round(red * 255):02X}{round(green * 255):02X}{round(blue * 255):02X}"

    for index in range(count):
        mode = draw.choice(("dark", "light"))
        low, high = (0.03, 0.35) if mode == "dark" else (0.65, 0.98)
        simple = {
            "base": "modern", "name": f"s{seed}-{index}", "mode": mode, "surface": color(low, high), "accent": color(0.2, 0.7),
            "finish": draw.choice(("flat", "neumorphic", "tactile_3d")), "trim": color(0.2, 0.9) if draw.random() < 0.3 else "",
            "hp_mode": "default", "hp_color": "#D92E47", "mp_color": "#1B68DB", "xml_font_sync": True,
        }
        if draw.random() < 0.5:
            simple["fill"] = {"stops": [color(low, high) for _ in range(draw.choice((2, 3)))], "direction": draw.choice(te.FILL_DIRECTIONS)}
        if draw.random() < 0.3:
            simple["outline"] = color(0.3, 0.95)
        if draw.random() < 0.3:
            simple["pattern"] = {"kind": draw.choice(pattern.KINDS), "strength": draw.randint(20, 100), "size": draw.randint(1, 3)}
        found[simple["name"]] = simple
    return found


def _live_windows(folder: Path) -> list[Path]:
    """Só as janelas que o cliente atual usa; a pasta ainda traz cópias e versões antigas."""
    dead = re.compile(r"(_org|_bac|old|copie|copy|untitled|test|\d{4,})", re.I)
    return [path for path in sorted(folder.glob("*.xml")) if not dead.search(path.stem)]


def assemble(folder: Path, sizes: dict[str, tuple[int, int]], order: dict[str, int], arts: dict[str, np.ndarray]) -> dict[str, dict]:
    """Janela -> de que textura e pixel sai cada ponto dela (o opaco mais de cima)."""
    windows = {}
    for path in _live_windows(folder):
        text = path.read_bytes().decode("cp950", "replace")
        try:
            controls = _controls(text)
        except Exception:  # noqa: BLE001 - XML que o editor também não abre
            continue
        drawn = [c for c in controls if c.visible and c.states and c.texture.lower() in order and min(c.rect[2:]) > 0 and c.states[0][2:] == c.rect[2:]]
        large = [c for c in drawn if c.rect[2] * c.rect[3] >= 9000]
        if not large:
            continue
        x0, y0 = min(c.rect[0] for c in large), min(c.rect[1] for c in large)
        width = min(1300, max(c.rect[0] + c.rect[2] for c in large) - x0)
        height = min(1000, max(c.rect[1] + c.rect[3] for c in large) - y0)
        source, at = np.full((height, width), -1, np.int16), np.zeros((height, width), np.int32)
        for control in drawn:
            name = control.texture.lower()
            left, top, wide, high = control.states[0]
            tall, broad = sizes[name]
            if left < 0 or top < 0 or left + wide > broad or top + high > tall:
                continue
            x, y = control.rect[0] - x0, control.rect[1] - y0
            sx, sy = max(0, -x), max(0, -y)
            ex, ey = min(wide, width - x), min(high, height - y)
            if ex <= sx or ey <= sy:
                continue
            alpha = arts[name][top + sy:top + ey, left + sx:left + ex, 3]
            area = slice(y + sy, y + ey), slice(x + sx, x + ex)
            rows, columns = np.mgrid[top + sy:top + ey, left + sx:left + ex]
            solid, veil = alpha > 200, (alpha > 0) & (alpha <= 200)
            source[area] = np.where(solid, order[name], np.where(veil, -2, source[area]))
            at[area] = np.where(solid, rows * broad + columns, at[area])
        texts = []
        for match in re.finditer(r'<BaseWndProperty WindowID="(\d+)"[^>]*>((?:(?!</?BaseWndProperty).)*)', text, re.S):
            color = re.search(r'FontColor="(\d+)"', match[2])
            control = next((c for c in controls if c.window_id == match[1]), None)
            icon = "<PictureNode" in match[2] or ("<ButtonNode" in match[2] and control is not None and control.rect[2] < 40)
            if color and control and control.visible and not icon and 8 <= control.rect[3] <= 40 and control.rect[2] >= 20:
                texts.append((match[1], control.rect[0] - x0, control.rect[1] - y0, *control.rect[2:]))
        windows[path.name] = {"source": source, "at": at, "texts": texts}
    return windows


def _look(window: dict, flats: list[np.ndarray]) -> np.ndarray:
    result = np.zeros((*window["source"].shape, 3), np.uint8)
    for index in np.unique(window["source"]):
        if index >= 0:
            here = window["source"] == index
            result[here] = flats[index][window["at"][here], :3]
    return result


def _runs(jump: np.ndarray, shortest: int) -> np.ndarray:
    """Só os trechos retos e compridos (na horizontal)."""
    kept = np.zeros_like(jump)
    for row in np.flatnonzero(jump.sum(1) >= shortest):
        edge = np.diff(np.r_[0, jump[row].astype(np.int8), 0])
        for start, end in zip(np.flatnonzero(edge == 1), np.flatnonzero(edge == -1)):
            if end - start >= shortest:
                kept[row, start:end] = True
    return kept


def seams(before: np.ndarray, after: np.ndarray, known: np.ndarray) -> list[tuple[int, int, int, int]]:
    light = te.rgb_to_oklab(after.reshape(-1, 3).astype(np.float32)).reshape(after.shape)
    ground = known & (before.max(2) > 24)
    found = []
    for axis in (0, 1):
        old, new, on = (before, light, ground) if axis == 0 else (before.transpose(1, 0, 2), light.transpose(1, 0, 2), ground.T)
        # relevo de botão também dá um salto, mas a cor volta logo depois; a emenda continua dos dois lados
        size, far = len(old) - 2 * FAR + 1, slice(None)
        if size <= 0:
            continue
        same = np.ones((size, old.shape[1]), bool)
        for step in range(2 * FAR):
            same &= (old[step:step + size] == old[FAR:FAR + size]).all(2) & on[step:step + size]
        near = np.abs(new[FAR:FAR + size] - new[FAR - 1:FAR - 1 + size]).max(2)
        wide = np.abs(new[2 * FAR - 1:2 * FAR - 1 + size, far] - new[:size, far]).max(2)
        lines = np.zeros(on.shape, bool)
        lines[FAR:FAR + size] = _runs(same & (near > SEAM_STEP) & (wide > SEAM_STEP), SEAM_RUN)
        for row in np.flatnonzero(lines.any(1)):
            columns = np.flatnonzero(lines[row])
            box = int(columns[0]), int(row), int(columns[-1] - columns[0] + 1), 2
            found.append(box if axis == 0 else (box[1], box[0], 2, box[2]))
    return found


def leftovers(before: np.ndarray, after: np.ndarray, known: np.ndarray) -> list[tuple[int, int, int, int]]:
    values = before.astype(np.int16)
    colorful = (values.max(2) - values.min(2)) > 40
    same = (before == after).all(2) & known & colorful
    flat = np.zeros_like(same)
    flat[1:, 1:] = same[1:, 1:] & (before[1:, 1:] == before[:-1, 1:]).all(2) & (before[1:, 1:] == before[1:, :-1]).all(2)
    _count, _labels, stats = connected_components_4(flat)
    return [tuple(int(v) for v in item[:4]) for item in stats[1:] if item[4] >= LEFT_AREA and min(item[2:4]) >= 6]


def _contrast(one: np.ndarray, other: np.ndarray) -> float:
    def tone(color: np.ndarray) -> float:
        value = np.asarray(color, float) / 255
        value = np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)
        return float(value @ (0.2126, 0.7152, 0.0722))

    high, low = sorted((tone(one), tone(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _font_colors(folder: Path, name: str) -> dict[str, np.ndarray]:
    text = (folder / name).read_bytes().decode("cp950", "replace")
    colors = {}
    for match in re.finditer(r'<BaseWndProperty WindowID="(\d+)"[^>]*>((?:(?!</?BaseWndProperty).)*)', text, re.S):
        color = re.search(r'FontColor="(\d+)"', match[2])
        style = re.search(r'FontStyle="(\d+)"', match[2])
        if color and style and style[1] == "0":  # com contorno se lê em qualquer fundo
            value = int(color[1])  # COLORREF: vermelho no byte baixo
            colors.setdefault(match[1], np.array([value & 255, value >> 8 & 255, value >> 16 & 255]))
    return colors


_STATE: dict = {}


def _prepare() -> dict:
    if not _STATE:
        folder = te.modern_base_dir()
        paths = {path.name.lower(): path for path in folder.glob("*.dds")}
        used = {c.texture.lower() for path in _live_windows(folder) for c in _controls(path.read_bytes().decode("cp950", "replace")) if c.visible}
        arts = {name: art for name in sorted(used & set(paths)) if (art := tf._read(paths[name])) is not None}
        order = {name: index for index, name in enumerate(arts)}
        _STATE.update(
            folder=folder, arts=arts, order=order, uv=te.build_xml_uv_map(folder),
            windows=assemble(folder, {name: art.shape[:2] for name, art in arts.items()}, order, arts),
        )
        flats = [art.reshape(-1, 4) for art in arts.values()]
        paintable = []  # fora da arte que nenhum tema pinta
        for name, art in arts.items():
            kept = te._manual_mask(art.shape[:2], {}, name)
            skipped = name in te.SKIP_DDS_DEFAULT or name.startswith("mapworld")
            paintable.append(np.zeros(art.shape[:2], bool).ravel() if skipped else np.ones(art.shape[:2], bool).ravel() if kept is None else ~kept.ravel())
        for window in _STATE["windows"].values():
            window["themed"] = np.zeros(window["source"].shape, bool)
            for index in np.unique(window["source"][window["source"] >= 0]):
                here = window["source"] == index
                window["themed"][here] = paintable[index][window["at"][here]]
        _STATE["before"] = {name: _look(window, flats) for name, window in _STATE["windows"].items()}
    return _STATE


def run(job: tuple[str, dict, str]) -> tuple[str, list[dict], float]:
    label, simple, out = job
    started, state = time.time(), _prepare()
    recipe = te.derive_theme_from_simple(simple)
    styler = None
    if recipe.get("fill") or recipe.get("pattern"):
        styler = tf.FamilyStyler(recipe, lambda name: state["arts"].get(name), state["folder"])
    flats = []
    for name, art in state["arts"].items():
        if name in te.SKIP_DDS_DEFAULT or name.startswith("mapworld"):
            painted = art
        elif styler is not None:
            painted = te.paint_with_family(name, art, recipe, styler, te._manual_mask(art.shape[:2], recipe, name), state["uv"].get(name))
        else:
            painted, _stats = te.apply_theme(art, recipe, state["uv"].get(name), extra_protected=te._manual_mask(art.shape[:2], recipe, name))
            te._apply_light_readability_overlays(name, painted, recipe)
        flats.append(painted.reshape(-1, 4))
    issues = []
    with tempfile.TemporaryDirectory(prefix="gf-sweep-") as temporary:
        xmls = Path(temporary) / "ui"
        xmls.mkdir()
        for name in state["windows"]:
            shutil.copy2(state["folder"] / name, xmls / name)
        te.sync_xml_font_colors(xmls, Path(temporary) / "copia", recipe)
        for name, window in state["windows"].items():
            before, after, known = state["before"][name], _look(window, flats), window["source"] >= 0
            found = [] if recipe.get("pattern") else [("emenda", box, "") for box in seams(before, after, known)]
            found += [("sobrou", box, "") for box in leftovers(before, after, known & window["themed"])]
            old, new = _font_colors(state["folder"], name), _font_colors(xmls, name)
            for window_id, x, y, wide, high in window["texts"]:
                area = slice(max(0, y), max(0, y + high)), slice(max(0, x), max(0, x + wide))
                if window_id not in new or window_id not in old or known[area].size == 0 or known[area].mean() < 0.9:
                    continue
                now = _contrast(new[window_id], np.median(after[area].reshape(-1, 3), 0))
                was = _contrast(old[window_id], np.median(before[area].reshape(-1, 3), 0))
                if now < READABLE and was >= WAS_READABLE:
                    found.append(("texto", (x, y, wide, high), f"{window_id} {was:.1f}->{now:.1f}"))
            for kind, box, detail in found:
                issues.append({"theme": label, "window": name, "kind": kind, "box": list(box), "detail": detail})
            if found:
                Image.fromarray(after).save(Path(out) / f"{label}--{name[:-4]}.png")
    return label, issues, time.time() - started


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--only", default="")
    parser.add_argument("--seed", type=int, help="temas sorteados em vez dos fixos")
    parser.add_argument("--count", type=int, default=27)
    arguments = parser.parse_args()
    arguments.out.mkdir(parents=True, exist_ok=True)
    wanted = set(filter(None, arguments.only.split(",")))
    chosen = combos() if arguments.seed is None else random_combos(arguments.seed, arguments.count)
    (arguments.out / "temas.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=1), encoding="utf-8")
    jobs = [(name, simple, str(arguments.out)) for name, simple in chosen.items() if not wanted or name in wanted]
    started, issues = time.time(), []
    with ProcessPoolExecutor(min(arguments.workers, len(jobs))) as pool:
        for label, found, seconds in pool.map(run, jobs):
            issues += found
            kinds = {kind: sum(item["kind"] == kind for item in found) for kind in ("emenda", "sobrou", "texto")}
            print(f"{label:20} {seconds:5.0f}s", kinds, flush=True)
    groups: dict[tuple, dict] = defaultdict(lambda: {"themes": set(), "count": 0, "detail": ""})
    for item in issues:
        x, y, *_size = item["box"]
        group = groups[(item["kind"], item["window"], x // 20, y // 20)]
        group["themes"].add(item["theme"])
        group["count"] += 1
        group["box"], group["detail"] = item["box"], item["detail"]
    ranked = sorted(groups.items(), key=lambda entry: -len(entry[1]["themes"]))
    report = [{"kind": key[0], "window": key[1], **value, "themes": sorted(value["themes"])} for key, value in ranked]
    (arguments.out / "relatorio.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(jobs)} temas, {len(report)} defeitos diferentes, {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
