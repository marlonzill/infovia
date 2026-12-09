import re
import unicodedata
import pandas as pd


def normalizar_texto(valor) -> str:
    texto = str(valor or "").strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).casefold()


def tem_valor(valor) -> bool:
    if valor is None or pd.isna(valor):
        return False
    texto = str(valor).strip()
    return texto != "" and texto.lower() != "nan"


def limpar_codigo(valor) -> str:
    if not tem_valor(valor):
        return ""
    texto = str(valor).strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto


def obter_coluna(row, candidatos):
    for nome in candidatos:
        if nome in row.index and tem_valor(row[nome]):
            return row[nome]
    return None


def obter_coluna_flex(row, candidatos):
    mapa = {normalizar_texto(col): col for col in row.index}
    for cand in candidatos:
        chave = normalizar_texto(cand)
        if chave in mapa and tem_valor(row[mapa[chave]]):
            return row[mapa[chave]]
    return None


def parse_moeda(valor) -> float:
    if not tem_valor(valor):
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).replace("R$", "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except Exception:
        return 0.0


def formatar_plano_contas(valor):
    if not tem_valor(valor):
        return None
    if isinstance(valor, (int, float)):
        return f"{float(valor):.2f}"
    texto = str(valor).strip()
    if re.fullmatch(r"\d+[.,]\d", texto):
        texto += "0"
    if re.fullmatch(r"\d+,\d{2}", texto):
        texto = texto.replace(",", ".")
    return texto


def formatar_data(valor) -> str:
    if not tem_valor(valor):
        return ""
    if isinstance(valor, str):
        return valor.strip()
    try:
        return valor.strftime("%d/%m/%Y")
    except Exception:
        return str(valor)


def formatar_valor(valor) -> str:
    if not tem_valor(valor):
        return "0,00"
    num = parse_moeda(valor)
    return f"{num:.2f}".replace(".", ",")


def formatar_decimal(valor) -> str:
    try:
        num = float(str(valor).strip().replace(",", "."))
        return f"{num:.2f}".replace(".", ",")
    except Exception:
        return str(valor).strip().replace(".", ",")
