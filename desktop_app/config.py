import json
import os
import sys
from pathlib import Path

APP_TITLE = "InfoVia Automações"
APP_VERSION = "2.1.0"

URL_RAIZ = "https://web.infoviasistemas.com.br/"
URL_LOGIN = "https://web.infoviasistemas.com.br/sistema/"
URL_CONTRATO = "https://web.infoviasistemas.com.br/sistema/pages/privado/faturamento/contrato/new"
URL_LISTA_CONTRATOS = "https://web.infoviasistemas.com.br/sistema/pages/privado/faturamento/contrato/list"
URL_LISTA_PARTICIPANTES = "https://web.infoviasistemas.com.br/sistema/pages/privado/cadastro/participante/participante/select"

TIMEOUT_MS = 15000
MAX_ERROS_SEGUIDOS = 5

EMPRESAS_PADRAO = {
    "Segala Comércio": {
        "usuario": "infovia45@infovia.com.br",
        "senha": "qazwsx22",
    },
    "Segala Contabilidade": {
        "usuario": "suporteinfoviasegala",
        "senha": "qazwsx22",
    },
    "Outra Empresa (Digitar manualmente)": {
        "usuario": "",
        "senha": "",
    },
}


def get_app_data_dir() -> Path:
    """Retorna pasta persistente para configurações, logs e capturas de erro."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or str(Path.home()))
        pasta = base / "InfoViaAutomacoes"
        legado = base / "InfoViaContratos"
    else:
        pasta = Path.home() / ".infovia_automacoes"
        legado = Path.home() / ".infovia_contratos"
    if not pasta.exists() and legado.exists():
        pasta.mkdir(parents=True, exist_ok=True)
        cfg_legado = legado / "config_usuario.json"
        cfg_novo = pasta / "config_usuario.json"
        if cfg_legado.exists() and not cfg_novo.exists():
            try:
                cfg_novo.write_text(cfg_legado.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def get_screenshots_dir() -> Path:
    pasta = get_app_data_dir() / "screenshots"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def get_config_file() -> Path:
    return get_app_data_dir() / "config_usuario.json"


def carregar_preferencias() -> dict:
    caminho = get_config_file()
    padrao = {
        "tema": "Dark",
        "empresa_selecionada": "Segala Comércio",
        "modo_navegador": "oculto",
        "empresas_salvas": dict(EMPRESAS_PADRAO),
    }
    if not caminho.exists():
        return padrao
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        empresas = dict(EMPRESAS_PADRAO)
        if isinstance(dados.get("empresas_salvas"), dict):
            empresas.update(dados["empresas_salvas"])
        dados["empresas_salvas"] = empresas
        for k, v in padrao.items():
            dados.setdefault(k, v)
        return dados
    except Exception:
        return padrao


def salvar_preferencias(prefs: dict) -> None:
    try:
        with open(get_config_file(), "w", encoding="utf-8") as f:
            json.dump(prefs, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
