import json
import os
import sys
from pathlib import Path

APP_TITLE = "InfoVia Contratos — Automação ERP"
APP_VERSION = "2.0.0"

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
        base = os.environ.get("APPDATA") or str(Path.home())
        pasta = Path(base) / "InfoViaContratos"
    else:
        pasta = Path.home() / ".infovia_contratos"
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
