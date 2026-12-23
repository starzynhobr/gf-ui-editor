"""Extras do jogo: texturas editadas que ficam fora da pasta UI (números de dano, balões dos sprites).

O launcher só copia `UICustom/<nome>` para `UI/`, e estes arquivos moram em `effect/texture` e `elf/texture`.
O projeto guarda os seus em `extras/<caminho no jogo>`, fora de `ui/`; o F5 os copia para o jogo
e guarda o original antes, uma vez, em `<projetos>/.game-originals`. Enviar um projeto sem extras
devolve os originais, para os números de uma UI não ficarem na seguinte. Um arquivo que mudou no
jogo por fora (atualização do launcher, outra ferramenta) nunca é desfeito: vira o novo original.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shutil
from typing import TYPE_CHECKING
import zlib

import numpy as np
from PIL import Image

from . import gamedata, project as project_module, theme_engine
from .project import replace_file

if TYPE_CHECKING:
    from .project import Project

FOLDER = "extras"
# Balõezinhos que o jogo põe sobre as medalhas dos sprites (OK, picareta, sol...).
_BALLOONS = (5, *range(13, 20), *range(21, 25), 26, *range(31, 37), 40, *range(46, 50), *range(51, 57), 58, 59)
TEXTURES = tuple(f"effect/texture/{name}.dds" for name in ("algorism", "critical01", "critical02", "miss")) + tuple(
    f"elf/texture/F950{number:02d}.dds" for number in _BALLOONS
)
_SENT = "sent.json"


@dataclass(frozen=True)
class Extra:
    key: str
    path: Path | None  # o que vale hoje: o do projeto, senão o original do jogo
    edited: bool
    in_game: bool  # o jogo já está com o do projeto


def _store(game_dir: Path) -> Path:
    # Uma pasta por instalação do jogo: o original de uma não serve na outra.
    name = f"{game_dir.name}-{zlib.crc32(str(game_dir.resolve()).lower().encode('utf-8')):08x}"
    return project_module.PROJECTS_ROOT / ".game-originals" / name


def _copy(source: Path, target: Path) -> None:
    """Cópia sem estado intermediário: o jogo pode estar aberto lendo o arquivo."""
    staged = target.with_name(target.name + ".gf-ui-editor.tmp")
    try:
        shutil.copyfile(source, staged)
        replace_file(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def _load_sent(game_dir: Path) -> dict[str, str]:
    try:
        data = json.loads((_store(game_dir) / _SENT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(key): str(crc) for key, crc in data.items()} if isinstance(data, dict) else {}


def _save_sent(game_dir: Path, sent: dict[str, str]) -> None:
    store = _store(game_dir)
    store.mkdir(parents=True, exist_ok=True)
    (store / _SENT).write_text(json.dumps(sent, indent=1), encoding="utf-8")


def _checked(key: str) -> str:
    if key not in TEXTURES:
        raise ValueError(f"Arquivo fora da lista de extras: {key}")
    return key


def original(game_dir: Path, key: str) -> Path | None:
    """O arquivo do jogo sem edição nossa: o que está lá, ou a cópia guardada se o de lá é nosso."""
    target = game_dir / _checked(key)
    saved = _store(game_dir) / key
    if target.is_file() and _load_sent(game_dir).get(key) != gamedata.file_crc(target):
        return target
    return saved if saved.is_file() else None


def listing(project: Project) -> list[Extra]:
    found = []
    for key in TEXTURES:
        mine = project.root / FOLDER / key
        edited = mine.is_file()
        target = project.game_dir / key if project.game_dir is not None else None
        path = mine if edited else original(project.game_dir, key) if project.game_dir is not None else None
        in_game = edited and target is not None and target.is_file() and gamedata.file_crc(mine) == gamedata.file_crc(target)
        found.append(Extra(key, path, edited, in_game))
    return found


def add(project: Project, key: str, source: Path) -> Path:
    """Guarda um .dds ou .png no projeto. O tamanho tem de ser o do jogo, que recorta por posição."""
    if project.game_dir is None:
        raise ValueError("Projeto sem pasta do jogo.")
    reference = original(project.game_dir, key)
    with Image.open(source) as image:
        size = image.size
        pixels = np.asarray(image.convert("RGBA")) if source.suffix.lower() != ".dds" else None
    if reference is not None:
        with Image.open(reference) as image:
            if image.size != size:
                raise ValueError(f"size:{image.size[0]}x{image.size[1]}")
    target = project.root / FOLDER / key
    target.parent.mkdir(parents=True, exist_ok=True)
    if pixels is None:
        if source.resolve() != target.resolve():
            _copy(source, target)
    else:
        target.unlink(missing_ok=True)
        theme_engine.write_dds_bgra(target, theme_engine.make_bgra32_dds_header(*size), pixels, compress_large=False)
    return target


def files(project: Project) -> dict[str, Path]:
    """Os extras do projeto como vão no .zip: `extras/<caminho no jogo>` -> arquivo.

    O launcher não os instala (copia para `UI/extras`, que o jogo não lê); o editor sim, ao importar.
    """
    found = {f"{FOLDER}/{key}": project.root / FOLDER / key for key in TEXTURES}
    return {name: path for name, path in found.items() if path.is_file()}


def adopt(project: Project, source_dir: Path) -> int:
    """Traz os extras que vieram numa UI importada. Imagem inválida ou de outro tamanho fica de fora."""
    count = 0
    for key in TEXTURES:
        source = source_dir / FOLDER / key
        if not source.is_file():
            continue
        try:
            if project.game_dir is not None:
                add(project, key, source)
            else:
                with Image.open(source) as image:
                    image.load()
                target = project.root / FOLDER / key
                target.parent.mkdir(parents=True, exist_ok=True)
                _copy(source, target)
        except (ValueError, OSError):
            continue
        count += 1
    return count


def remove(project: Project, key: str) -> None:
    (project.root / FOLDER / _checked(key)).unlink(missing_ok=True)


def send(project: Project) -> int:
    """Põe os extras do projeto no jogo e devolve os originais dos que ele não tem."""
    game_dir = project.game_dir
    if game_dir is None:
        return 0
    sent = _load_sent(game_dir)
    changed = 0
    for key in TEXTURES:
        mine, target, saved = project.root / FOLDER / key, game_dir / key, _store(game_dir) / key
        current = gamedata.file_crc(target) if target.is_file() else None
        ours = current is not None and sent.get(key) == current
        if mine.is_file():
            crc = gamedata.file_crc(mine)
            if crc == current:
                continue
            if current is not None and not ours:
                saved.parent.mkdir(parents=True, exist_ok=True)
                _copy(target, saved)
            # Anotado antes de copiar: se a cópia falhar no meio, o CRC não bate e nada é desfeito.
            sent[key] = crc
            _save_sent(game_dir, sent)
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy(mine, target)
            changed += 1
        elif key in sent:
            if ours and saved.is_file():
                _copy(saved, target)
                changed += 1
            if not ours or saved.is_file():
                del sent[key]
                _save_sent(game_dir, sent)
    return changed
