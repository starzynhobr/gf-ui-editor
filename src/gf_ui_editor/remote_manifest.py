"""Manifesto remoto: avisos e ajustes que mudam sem lançar uma versão nova.

O editor lê ao abrir um JSON pequeno no repositório (`app-manifest.json`, branch main).
Editar esse arquivo e dar push basta para, em todas as instalações a partir da 0.6.0:

- mostrar avisos (uma vez cada), filtrados por versão, canal e data;
- pedir para atualizar quem está abaixo de uma versão mínima;
- desligar uma função que deu problema, até sair a correção;
- ligar uma função que já vem na versão mas fica escondida até o lançamento;
- avisar que o jogo passou a exigir um controle ("ID=39 Child control can not found").

Sem internet, arquivo ausente ou inválido: nada acontece. Campos desconhecidos são
ignorados, então versões antigas convivem com manifestos mais novos.

Formato (versão 1):

    {
      "schema": 1,
      "min_version": "0.5.0",
      "disabled_features": ["export_texts"],
      "enabled_features": ["catalog"],          (a partir da 0.8: liga funções dormentes)
      "contributors_rev": 3,                    (a partir da 0.8: muda → baixa o contributors.json)
      "required_controls": {"option_video.xml": ["39", "42"]},   (a partir da 0.9.6)
      "hidden_controls": {"elfinventory.xml": ["9547"]},          (exigidos, mas entram ocultos)
      "messages": [
        {
          "id": "2026-11-jogo-atualizou",
          "level": "info",
          "text": {"pt_BR": "…", "en_US": "…", "es_ES": "…", "fr_FR": "…"},
          "url": "https://stzlabs.com/…",      (só stzlabs.com, github.com/starzynhobr, Discord)
          "min_version": "0.6.0", "max_version": "0.6.9",
          "channel": "all",
          "until": "2026-12-31"
        }
      ]
    }

``disabled_features``: nomes de funções desligadas até a correção (ver as constantes abaixo).
``enabled_features``: nomes de funções que já vêm na versão mas ficam escondidas até
aparecerem aqui (hoje só ``catalog``). Um nome nas duas listas fica desligado:
``disabled_features`` ganha sempre (botão de emergência).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import json
import re
import urllib.parse
import urllib.request

from . import __version__
from .updater import REPOSITORY, parse_version

MANIFEST_URL = f"https://raw.githubusercontent.com/{REPOSITORY}/main/app-manifest.json"
SCHEMA = 1
SIZE_LIMIT = 64_000
TIMEOUT_SECONDS = 8
LEVELS = ("info", "warning")
CHANNELS = ("all", "stable", "beta")
MAX_CONTROL_FILES = 200
MAX_CONTROL_IDS = 300  # por arquivo
_XML_NAME = re.compile(r"[\w-]{1,60}\.xml")
_CONTROL_ID = re.compile(r"\d{1,7}")

# Links que um aviso pode abrir: só os canais oficiais. Mesmo que alguém altere o
# manifesto indevidamente, o botão não leva para um site qualquer.
ALLOWED_LINKS = (
    ("stzlabs.com", ""),
    ("www.stzlabs.com", ""),
    ("github.com", "/starzynhobr/"),
    ("discord.com", "/invite/"),
    ("discord.gg", "/"),
)


def allowed_link(url: str | None) -> str | None:
    """O próprio link se for https para um dos canais oficiais; senão None."""
    if not url:
        return None
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password or parts.port:
        return None
    host = (parts.hostname or "").lower()
    path = parts.path or "/"
    if any(host == allowed and path.startswith(prefix) for allowed, prefix in ALLOWED_LINKS):
        return url
    return None


# Funções que o manifesto pode desligar (nomes estáveis: o manifesto os cita).
EXPORT_TEXTS = "export_texts"
PUBLISH_TEXTS = "publish_texts"
# Funções dormentes: escondidas até o manifesto listá-las em enabled_features.
CATALOG = "catalog"  # catálogo de UIs (ícone na barra lateral da interface nova)


@dataclass(frozen=True)
class Message:
    id: str
    texts: dict[str, str]
    level: str = "info"
    url: str | None = None
    min_version: str | None = None
    max_version: str | None = None
    channel: str = "all"
    until: date | None = None

    def text(self, language: str) -> str:
        """Texto no idioma da interface; senão português, inglês ou o primeiro que houver."""
        for code in (language, "pt_BR", "en_US"):
            if self.texts.get(code):
                return self.texts[code]
        return next(iter(self.texts.values()), "")


@dataclass(frozen=True)
class Manifest:
    min_version: str | None = None
    messages: tuple[Message, ...] = ()
    disabled_features: frozenset[str] = field(default_factory=frozenset)
    enabled_features: frozenset[str] = field(default_factory=frozenset)
    # Só nomes de arquivo e números: o controle em si sai sempre da UI oficial ou da Violet/Black.
    required_controls: dict[str, frozenset[str]] = field(default_factory=dict)
    hidden_controls: dict[str, frozenset[str]] = field(default_factory=dict)
    contributors_rev: int | None = None  # muda quando o contributors.json do repositório muda

    def needs_update(self, version: str = __version__) -> bool:
        return self.min_version is not None and parse_version(version) < parse_version(self.min_version)

    def is_disabled(self, feature: str) -> bool:
        return feature in self.disabled_features

    def is_enabled(self, feature: str) -> bool:
        """Função dormente ligada pelo manifesto (e não desligada por ele)."""
        return feature in self.enabled_features and feature not in self.disabled_features

    def messages_for(
        self, version: str = __version__, beta: bool = False, today: date | None = None, seen: set[str] | frozenset[str] = frozenset()
    ) -> list[Message]:
        """Avisos que valem para esta instalação e ainda não foram mostrados."""
        today = today or date.today()
        key = parse_version(version)
        result = []
        for message in self.messages:
            if message.id in seen:
                continue
            if message.until is not None and today > message.until:
                continue
            if message.channel == "beta" and not beta or message.channel == "stable" and beta:
                continue
            if message.min_version and key < parse_version(message.min_version):
                continue
            if message.max_version and key > parse_version(message.max_version):
                continue
            result.append(message)
        return result


def catalog_visible(manifest: Manifest | None, preview: bool = False) -> bool:
    """Catálogo visível: ligado no manifesto ou pela prévia local (Configurações), a não ser
    que o manifesto o desligue (``disabled_features`` ganha mesmo com a prévia ligada)."""
    manifest = manifest or Manifest()
    if manifest.is_disabled(CATALOG):
        return False
    return preview or manifest.is_enabled(CATALOG)


MESSAGES_PER_START = 3  # avisos mostrados de uma vez ao abrir; o resto fica para a próxima


def pending_messages(manifest: Manifest, beta: bool, seen: set[str], version: str = __version__) -> list[Message]:
    """Avisos a mostrar agora (no máximo ``MESSAGES_PER_START``), ainda não vistos."""
    return manifest.messages_for(version, beta=beta, seen=seen)[:MESSAGES_PER_START]


def mark_seen(seen: set[str], message: Message) -> set[str]:
    """Conjunto de vistos com ``message`` (guarde-o logo, para não repetir se o app fechar no meio)."""
    seen.add(message.id)
    return seen


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _message(data: object) -> Message | None:
    if not isinstance(data, dict):
        return None
    message_id = _text(data.get("id"))
    raw_texts = data.get("text")
    if isinstance(raw_texts, str):
        raw_texts = {"pt_BR": raw_texts}
    if message_id is None or not isinstance(raw_texts, dict):
        return None
    texts = {str(code): text for code, value in raw_texts.items() if (text := _text(value))}
    if not texts:
        return None
    url = _text(data.get("url"))
    until = None
    if _text(data.get("until")):
        try:
            until = date.fromisoformat(data["until"].strip())
        except ValueError:
            return None  # data errada: melhor não mostrar do que mostrar para sempre
    level = data.get("level") if data.get("level") in LEVELS else "info"
    channel = data.get("channel") if data.get("channel") in CHANNELS else "all"
    return Message(
        id=message_id,
        texts=texts,
        level=level,
        url=allowed_link(url),
        min_version=_text(data.get("min_version")),
        max_version=_text(data.get("max_version")),
        channel=channel,
        until=until,
    )


def clean_controls(data: object) -> dict[str, frozenset[str]]:
    """{arquivo.xml: IDs} só com o que tem a forma esperada; o resto é ignorado."""
    found: dict[str, frozenset[str]] = {}
    for name, ids in list(data.items())[:MAX_CONTROL_FILES] if isinstance(data, dict) else []:
        if not isinstance(name, str) or not _XML_NAME.fullmatch(name) or not isinstance(ids, list):
            continue
        clean = frozenset(str(item) for item in ids[:MAX_CONTROL_IDS] if isinstance(item, (str, int)) and _CONTROL_ID.fullmatch(str(item)))
        if clean:
            found[name.lower()] = clean
    return found


def parse(payload: bytes) -> Manifest | None:
    """Manifesto lido do JSON; None se for inválido ou de um formato mais novo que este."""
    try:
        data = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return None
    messages = data.get("messages")
    disabled = data.get("disabled_features")
    enabled = data.get("enabled_features")
    rev = data.get("contributors_rev")
    return Manifest(
        min_version=_text(data.get("min_version")),
        messages=tuple(
            message for item in (messages if isinstance(messages, list) else []) if (message := _message(item))
        ),
        disabled_features=frozenset(
            item for item in (disabled if isinstance(disabled, list) else []) if isinstance(item, str)
        ),
        enabled_features=frozenset(
            item for item in (enabled if isinstance(enabled, list) else []) if isinstance(item, str)
        ),
        required_controls=clean_controls(data.get("required_controls")),
        hidden_controls=clean_controls(data.get("hidden_controls")),
        contributors_rev=rev if isinstance(rev, int) and not isinstance(rev, bool) and rev >= 0 else None,
    )


def fetch(url: str = MANIFEST_URL) -> Manifest | None:
    """Baixa e lê o manifesto; qualquer falha (rede, 404, JSON ruim) devolve None."""
    request = urllib.request.Request(url, headers={"User-Agent": f"gf-ui-editor/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - URL fixa em https
            payload = response.read(SIZE_LIMIT + 1)
    except (OSError, ValueError):
        return None
    if len(payload) > SIZE_LIMIT:
        return None
    return parse(payload)
