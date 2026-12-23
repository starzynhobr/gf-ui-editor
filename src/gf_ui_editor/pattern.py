"""Tramas do fundo das janelas: fibra de carbono, quadriculado, diagonal e pontos.

Cada desenho é uma variação de claridade de -1 a 1 na posição do pixel dentro da janela: os recortes
da mesma janela encaixam, e a trama combina com cor lisa ou degradê.
"""

from __future__ import annotations

import numpy as np

KINDS = ("carbon", "grid", "diagonal", "dots")
SIZES = (1, 2, 3)
_AMOUNT = 0.055  # claridade OKLab com intensidade 100


def shade(kind: str, x: np.ndarray, y: np.ndarray, size: int) -> np.ndarray:
    """Variação de claridade de cada posição (x, y), já no tamanho pedido."""
    if kind == "carbon":  # fios trançados: blocos alternados, cada um com a luz correndo num sentido
        cell = 2 + 2 * size
        flip = ((x // cell) + (y // cell)) % 2 == 0
        along = np.where(flip, x % cell, y % cell) / (cell - 1)
        return np.where(flip, 0.9 - 0.9 * along, -1.0 + 0.6 * along)
    if kind == "grid":
        cell = 4 + 4 * size
        thin, thick = (x % cell == 0) | (y % cell == 0), (x % (cell * 5) == 0) | (y % (cell * 5) == 0)
        return np.where(thick, 1.0, np.where(thin, 0.45, -0.1))
    if kind == "diagonal":
        cell = 3 + 3 * size
        return np.where((x + y) % cell < max(1, size), 0.8, -0.15)
    cell = 3 + 3 * size  # dots
    row = y // cell
    near = ((x + row % 2 * (cell // 2)) % cell < size) & (y % cell < size)
    return np.where(near, 1.0, -0.08)


def setting(raw: object) -> dict | None:
    """Trama pedida na tela, já conferida; None para fundo sem trama."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    strength, size = raw.get("strength"), raw.get("size")
    return {
        "kind": raw["kind"],
        "strength": min(100, max(10, int(strength))) if isinstance(strength, (int, float)) and strength == strength else 50,
        "size": size if type(size) is int and size in SIZES else 1,
    }


def lightness(chosen: dict, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return shade(chosen["kind"], x, y, chosen["size"]) * _AMOUNT * chosen["strength"] / 100


def tables(art: np.ndarray) -> np.ndarray:
    """Linhas de lista em passo fixo: o fundo delas fica liso, senão parecem dois quadriculados."""
    found = np.zeros(art.shape[:2], bool)
    if art.shape[0] < 40:
        return found
    rgb = art[..., :3].astype(np.int16)
    step = np.abs(np.diff(rgb, axis=0)).max(2) > 5
    line = np.zeros(found.shape, bool)
    line[1:-1] = step[:-1] & step[1:] & (np.abs(rgb[2:] - rgb[:-2]).max(2) <= 5)
    runs: dict[tuple[int, int], list[int]] = {}
    for row in np.flatnonzero(line.sum(1) >= 50):
        edge = np.diff(np.r_[0, line[row].astype(np.int8), 0])
        for start, end in zip(np.flatnonzero(edge == 1), np.flatnonzero(edge == -1)):
            if end - start >= 50:
                runs.setdefault((int(start), int(end)), []).append(int(row))
    for (start, end), rows in runs.items():
        known = set(rows)
        for first in rows:
            for gap in range(10, 25):
                count = 0
                while first + (count + 1) * gap in known:
                    count += 1
                if count >= 3:
                    found[max(0, first - gap):first + (count + 1) * gap, start:end] = True
                    break
    return found
