"""O que ainda pede um olhar na UI: controles importados que ninguém ajustou e achados do Verificar UI.

Os controles importados são descobertos comparando o arquivo com o original do projeto, então
valem também para quem corrigiu com uma versão antiga do editor. Um controle sai da lista quando
muda de lugar, tamanho ou recorte; a pessoa também pode marcar o arquivo como revisado.
"""

from __future__ import annotations

from . import family_base, game_updates, storage, ui_health
from .project import Project
from .xml_document import UIDocument

_KEY = "pending"


def _load(project: Project) -> dict:
    saved = storage.ProjectStore(project.root).settings().get(_KEY)
    saved = saved if isinstance(saved, dict) else {}
    return {"reviewed": dict(saved.get("reviewed") or {}), "issues": dict(saved.get("issues") or {}), "missing": int(saved.get("missing") or 0)}


def _save(project: Project, data: dict) -> None:
    storage.ProjectStore(project.root).save_settings_values({_KEY: data})


def _drawn(control) -> bool:
    """Controle que aparece no jogo: imagem, botão com arte ou texto."""
    if not control.visible or control.is_root:
        return False
    if control.style == "33554432":  # o jogo escreve nele mesmo com tamanho 0
        return True
    texture = control.texture.lower()
    return min(control.rect[2:]) > 0 and bool(control.states) and texture.endswith(".dds") and not texture.startswith("slot")


def _look(control) -> tuple:
    return control.rect, control.texture.lower(), tuple(control.states)


def _imported(project: Project) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    # Os importados podem ter vindo da Violet/Black mesmo sem a UI ser da família (placement_text).
    family = family_base.family_folder(project) or family_base.base_folder()
    for relative in project.modified_files():
        path = project.resolve(relative)
        if not relative.lower().endswith(".xml") or not path.is_file():
            continue
        original = project.base_bytes(relative)
        if original is None:
            continue
        now = path.read_bytes()
        if now == original:
            continue
        before = {control.window_id for control in ui_health._controls(original.decode(UIDocument.encoding, "replace"))}
        if not before:
            continue
        new = [
            control for control in ui_health._controls(now.decode(UIDocument.encoding, "replace"))
            if control.window_id not in before and _drawn(control)
        ]
        if not new:
            continue
        sources = [game_updates.reference_text(family, relative), game_updates.official_text_for(project.game_dir, relative)]
        looks: dict[str, set[tuple]] = {}
        for text in filter(None, sources):
            for control in ui_health._controls(text):
                looks.setdefault(control.window_id, set()).add(_look(control))
        ids = [control.window_id for control in new if _look(control) in looks.get(control.window_id, ())]
        if ids:
            found[relative.replace("\\", "/")] = ids
    return found


def record_check(project: Project, issues: list[ui_health.Issue]) -> None:
    """Guarda o que a verificação deixou para ajuste à mão."""
    data = _load(project)
    data["missing"] = sum(issue.kind == "missing_window" for issue in issues)
    kept: dict[str, list[list]] = {}
    for issue in issues:
        if not issue.inherited and issue.kind != "missing_window" and issue.file.lower().endswith(".xml"):
            kept.setdefault(issue.file, []).append([issue.kind, issue.ids])
    data["issues"] = kept
    _save(project, data)


def record_missing(project: Project, count: int) -> None:
    """Quantas janelas do jogo a UI ainda não tem."""
    data = _load(project)
    if data["missing"] != count:
        data["missing"] = count
        _save(project, data)


def _marks(controls: list[str], issues: list[list]) -> set[str]:
    return set(controls) | {f"{kind}:{','.join(ids)}" for kind, ids in issues}


def pending(project: Project) -> dict:
    data = _load(project)
    imported = _imported(project) if project.game_dir is not None else {}
    files = []
    for name in sorted({*imported, *data["issues"]}, key=str.lower):
        done = set(data["reviewed"].get(name.lower(), ()))
        controls = [item for item in imported.get(name, []) if item not in done]
        issues = [item for item in data["issues"].get(name, []) if f"{item[0]}:{','.join(item[1])}" not in done]
        if (controls or issues) and project.resolve(name).is_file():
            files.append({"file": name, "controls": controls, "issues": [{"kind": kind, "ids": ids} for kind, ids in issues]})
    return {"files": files, "missing": data["missing"]}


def mark_reviewed(project: Project, name: str) -> None:
    data = _load(project)
    entry = next((item for item in pending(project)["files"] if item["file"].lower() == name.replace("\\", "/").lower()), None)
    if entry is None:
        return
    issues = [[item["kind"], item["ids"]] for item in entry["issues"]]
    key = entry["file"].lower()
    data["reviewed"][key] = sorted({*data["reviewed"].get(key, ()), *_marks(entry["controls"], issues)})
    _save(project, data)
