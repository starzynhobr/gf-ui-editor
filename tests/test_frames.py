"""Moldura das janelas novas (frames.py): aprendida nas originais da UI e montada em volta das outras."""

from __future__ import annotations

import numpy as np

from gf_ui_editor import frames

BLACK, BODY, PANEL = (0, 0, 0, 255), (130, 99, 161, 255), (80, 35, 130, 255)
ORANGE, DARK, LIGHT = (255, 113, 1, 255), (26, 28, 43, 255), (41, 42, 63, 255)


def violet(width: int, height: int) -> np.ndarray:
    """A silhueta da Violet: cantos cortados, título em degradê e um painel."""
    art = np.full((height, width, 4), BODY, np.uint8)
    for row in range(1, 21):
        art[row] = (90 - 3 * row, 30, 140 - 4 * row, 255)
    art[[0, 21, 22, -1]] = BLACK
    art[:, [0, -1]] = BLACK
    art[40:height - 20, 12:width - 12] = PANEL
    for y in range(4):
        for x in range(4 - y):
            art[[y, y, -1 - y, -1 - y], [x, -1 - x, x, -1 - x]] = 0
    return art


def hero(width: int, height: int) -> np.ndarray:
    """A mesma janela com contorno laranja de cantos retos e fundo com trama."""
    ys, xs = np.indices((height, width))
    art = np.where(((ys + xs) % 4 < 2)[..., None], np.array(LIGHT, np.uint8), np.array(DARK, np.uint8))
    for row in range(3, 22):
        art[row] = (90 - 3 * row, 90 - 3 * row, 99 - 3 * row, 255)
    art[22] = BLACK
    art[40:height - 20, 12:width - 12] = PANEL
    for inset, color in ((0, BLACK), (1, ORANGE), (2, BLACK)):
        art[[inset, -1 - inset], inset:width - inset] = color
        art[inset:height - inset, [inset, -1 - inset]] = color
    art[[0, 0, -1, -1], [0, -1, 0, -1]] = 0
    return art


SIZES = [(200, 180), (240, 200), (320, 220), (260, 300)]


def library(draw):
    return {f"w{index}.dds": (violet(*size), draw(*size)) for index, size in enumerate(SIZES)}


def learn(pairs, paint=lambda _texture, art: art):
    windows = [(name, (0, 0, art.shape[1], art.shape[0])) for name, (art, _mine) in pairs.items()]
    return frames.learn(windows, pairs.get, paint)


def test_the_frame_of_the_ui_goes_around_a_window_it_never_had() -> None:
    frame = learn(library(hero))
    assert frame is not None and frame.tile is not None and len(frame.tile) == 4
    art = violet(410, 330)
    pixels = art.copy()
    assert frames.apply(frame, art, pixels)
    assert np.array_equal(pixels, hero(410, 330))  # igual à que a UI desenharia
    icon = violet(410, 330)
    icon[6:14, 60:70] = (255, 220, 0, 255)  # desenho dentro do título não some
    pixels = icon.copy()
    frames.apply(frame, icon, pixels)
    assert (pixels[6:14, 60:70] == (255, 220, 0, 255)).all()


def test_no_frame_when_painting_is_enough_or_windows_disagree() -> None:
    assert learn(library(violet)) is None  # só muda a cor: a pintura resolve
    assert learn(library(hero), lambda _texture, art: hero(art.shape[1], art.shape[0])) is None
    assert learn(dict(list(library(hero).items())[:2])) is None  # duas janelas não fazem padrão
    mixed = library(hero) | {f"v{index}.dds": pair for index, pair in enumerate(library(violet).values())}
    assert learn(mixed) is None


def test_other_shapes_are_left_alone() -> None:
    plain = np.full((200, 300, 4), BODY, np.uint8)
    assert frames.silhouette(plain) is None
    before = plain.copy()
    assert not frames.apply(learn(library(hero)), plain, plain)
    assert np.array_equal(plain, before)
