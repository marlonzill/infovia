import re
import unicodedata

TIPOS_LOGRADOURO = {
    "rua",
    "avenida",
    "rodovia",
    "estrada",
    "alameda",
    "travessa",
    "praca",
    "largo",
    "calcada",
    "acesso",
    "comunidade",
    "localidade",
    "distrito",
    "quadra",
    "viela",
    "vila",
    "linha",
    "loteamento",
}

PREFIXOS_BAIRRO = {
    "vila",
    "loteamento",
    "jardim",
    "parque",
    "residencial",
    "conjunto",
}

CONECTORES = {"de", "da", "do", "dos", "das"}

ABREV_LOGRADOURO = {
    "r": "rua",
    "av": "avenida",
    "avd": "avenida",
    "avda": "avenida",
    "aven": "avenida",
    "rod": "rodovia",
    "est": "estrada",
    "estr": "estrada",
    "al": "alameda",
    "tv": "travessa",
    "tr": "travessa",
    "trav": "travessa",
    "pc": "praca",
    "pca": "praca",
    "lgo": "largo",
    "lg": "largo",
    "calc": "calcada",
    "ac": "acesso",
    "com": "comunidade",
    "loc": "localidade",
    "dt": "distrito",
    "dist": "distrito",
    "distr": "distrito",
    "q": "quadra",
    "qd": "quadra",
    "qda": "quadra",
    "vla": "viela",
    "vl": "vila",
    "lot": "loteamento",
    "cond": "condominio",
    "res": "residencial",
    "resid": "residencial",
    "residenc": "residencial",
    "lin": "linha",
    "gal": "general",
    "cel": "coronel",
    "mal": "marechal",
    "brig": "brigadeiro",
    "cap": "capitao",
    "ten": "tenente",
    "maj": "major",
    "sgt": "sargento",
    "sgto": "sargento",
    "pres": "presidente",
    "gov": "governador",
    "pref": "prefeito",
    "sen": "senador",
    "dep": "deputado",
    "ver": "vereador",
    "dr": "doutor",
    "dra": "doutora",
    "prof": "professor",
    "profa": "professora",
    "eng": "engenheiro",
    "enga": "engenheira",
    "pe": "padre",
    "sta": "santa",
    "sto": "santo",
    "comen": "comendador",
    "comend": "comendador",
    "alm": "almirante",
    "mons": "monsenhor",
    "visc": "visconde",
    "des": "desembargador",
    "min": "ministro",
    "ind": "industrial",
    "ns": "nossa senhora",
    "esq": "esquina",
}

ABREV_BAIRRO = {
    "sta": "santa",
    "sto": "santo",
    "vl": "vila",
    "lot": "loteamento",
    "jd": "jardim",
    "jdim": "jardim",
    "jardin": "jardim",
    "pq": "parque",
    "ind": "industrial",
    "dt": "distrito",
    "dist": "distrito",
    "distr": "distrito",
    "res": "residencial",
    "resid": "residencial",
    "residenc": "residencial",
    "cj": "conjunto",
    "conj": "conjunto",
}

ABREV_COMPLEMENTO = {
    "ap": "apartamento",
    "apt": "apartamento",
    "apto": "apartamento",
    "sl": "sala",
    "sal": "sala",
    "slj": "sobreloja",
    "sbl": "sobreloja",
    "ed": "edificio",
    "edif": "edificio",
    "cj": "conjunto",
    "conj": "conjunto",
    "bl": "bloco",
    "lj": "loja",
    "and": "andar",
    "res": "residencial",
    "resid": "residencial",
    "residenc": "residencial",
    "cx": "caixa",
    "cxp": "caixa postal",
    "cxpst": "caixa postal",
    "terr": "terreo",
    "pav": "pavimento",
    "pavlh": "pavilhao",
    "galp": "galpao",
    "mod": "modulo",
    "fd": "fundos",
    "fds": "fundos",
    "esq": "esquina",
}

ROMANOS_BAIRRO = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
}


def _sem_acentos_lower(valor: str) -> str:
    texto = str(valor or "").strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.casefold()


def _base_norm(valor: str, separar_alphanum: bool = True) -> str:
    texto = _sem_acentos_lower(valor)
    # Remove separador de milhar (ex.: 1.155 -> 1155, 1.530 -> 1530) antes de limpar pontuação
    texto = re.sub(r"(?<!\d)(\d{1,3})\.(\d{3})(?!\d)", r"\1\2", texto)
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    if separar_alphanum:
        texto = re.sub(r"([a-z])(\d)", r"\1 \2", texto)
        texto = re.sub(r"(\d)([a-z])", r"\1 \2", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _dedupe_consecutivos(tokens: list[str]) -> list[str]:
    out = []
    for tok in tokens:
        if not out or out[-1] != tok:
            out.append(tok)
    return out


def _expandir_tokens(tokens: list[str], mapa: dict[str, str]) -> list[str]:
    expandidos = []
    for tok in tokens:
        if re.fullmatch(r"0+\d+", tok):
            tok = tok.lstrip("0") or "0"
        if tok in mapa:
            expandidos.extend(mapa[tok].split())
        else:
            expandidos.append(tok)
    return _dedupe_consecutivos(expandidos)


def _separar_prefixo_colado_logradouro(texto: str) -> str:
    # Corrige digitações coladas comuns no ERP como RUAFRANCISCO -> RUA FRANCISCO, RUARIO -> RUA RIO
    texto = re.sub(r"\brua(?=[a-z]{3,}\b)", "rua ", texto)
    texto = re.sub(r"\bavenida(?=[a-z]{3,}\b)", "avenida ", texto)
    texto = re.sub(r"\brodovia(?=[a-z]{3,}\b)", "rodovia ", texto)
    texto = re.sub(r"\bestrada(?=[a-z]{3,}\b)", "estrada ", texto)
    # Corrige caso comum "LINH A 15 DE NOVEMBRO" -> "LINHA 15 DE NOVEMBRO"
    texto = re.sub(r"\blinh\s+a\b", "linha", texto)
    return re.sub(r"\s+", " ", texto).strip()


def normalizar_cep_comparacao(valor: str) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def normalizar_uf_comparacao(valor: str) -> str:
    return _base_norm(valor, separar_alphanum=False)


def normalizar_municipio_comparacao(valor: str) -> str:
    tokens = _base_norm(valor, separar_alphanum=False).split()
    tokens = _expandir_tokens(tokens, {"sta": "santa", "sto": "santo"})
    return " ".join(tokens)


def normalizar_numero_comparacao(valor: str) -> str:
    raw = _base_norm(valor, separar_alphanum=True)
    if raw in ("", "0", "sn", "s n", "snr", "s nr", "sem numero", "s num", "sem num"):
        return "sn"
    if re.fullmatch(r"0+", raw):
        return "sn"
    return re.sub(r"\b0+(\d+)", r"\1", raw)


def normalizar_logradouro_comparacao(valor: str) -> str:
    texto = _base_norm(valor, separar_alphanum=True)
    if not texto:
        return ""
    texto = _separar_prefixo_colado_logradouro(texto)
    tokens = _expandir_tokens(texto.split(), ABREV_LOGRADOURO)
    # Colapsa pares redundantes "distrito localidade" / "localidade distrito"
    if len(tokens) >= 2 and {tokens[0], tokens[1]} == {"distrito", "localidade"}:
        tokens = [tokens[0]] + tokens[2:]
    return " ".join(tokens)


def normalizar_bairro_comparacao(valor: str) -> str:
    texto = _base_norm(valor, separar_alphanum=True)
    if not texto:
        return ""
    tokens = _expandir_tokens(texto.split(), ABREV_BAIRRO)
    tokens = [ROMANOS_BAIRRO.get(tok, tok) for tok in tokens]
    return " ".join(_dedupe_consecutivos(tokens))


def normalizar_complemento_comparacao(valor: str) -> str:
    texto = _base_norm(valor, separar_alphanum=True)
    if not texto:
        return ""
    tokens = _expandir_tokens(texto.split(), ABREV_COMPLEMENTO)
    norm = " ".join(tokens)
    norm = re.sub(r"\b(\d+)\s+(andar|piso)\b", r"\2 \1", norm)
    return " ".join(_dedupe_consecutivos(norm.split()))


def _remover_conectores(tokens: list[str]) -> list[str]:
    filtrados = [t for t in tokens if t not in CONECTORES]
    return filtrados if len(filtrados) >= 2 else tokens


def logradouros_equivalentes(a: str, b: str) -> bool:
    na = normalizar_logradouro_comparacao(a)
    nb = normalizar_logradouro_comparacao(b)
    if na == nb:
        return True
    if not na or not nb:
        return False

    ta = na.split()
    tb = nb.split()

    # Igualdade ignorando conectores opcionais (ex.: LOCALIDADE SAO PAULO DA CRUZ == LOCALIDADE DE SAO PAULO DA CRUZ)
    if _remover_conectores(ta) == _remover_conectores(tb):
        return True

    # Se um lado tem tipo de logradouro no início (RUA, LOCALIDADE...) e o outro NÃO tem tipo algum
    # (ex.: IDALINO POSSA == RUA IDALINO POSSA, IGUACU == RUA IGUACU), compara o núcleo sem o tipo.
    a_tem_tipo = ta[0] in TIPOS_LOGRADOURO
    b_tem_tipo = tb[0] in TIPOS_LOGRADOURO
    if a_tem_tipo != b_tem_tipo:
        ta_sem = ta[1:] if a_tem_tipo else ta
        tb_sem = tb[1:] if b_tem_tipo else tb
        while ta_sem and ta_sem[0] in CONECTORES:
            ta_sem = ta_sem[1:]
        while tb_sem and tb_sem[0] in CONECTORES:
            tb_sem = tb_sem[1:]
        if ta_sem and tb_sem:
            if ta_sem == tb_sem or _remover_conectores(ta_sem) == _remover_conectores(tb_sem):
                return True

    return False


def bairros_equivalentes(a: str, b: str) -> bool:
    na = normalizar_bairro_comparacao(a)
    nb = normalizar_bairro_comparacao(b)
    if na == nb:
        return True
    if not na or not nb:
        return False

    ta = na.split()
    tb = nb.split()
    if _remover_conectores(ta) == _remover_conectores(tb):
        return True

    # Se um lado omite prefixo genérico (VILA RIGO vs RIGO, LOTEAMENTO BOSQUE vs BOSQUE)
    a_tem_pref = ta[0] in PREFIXOS_BAIRRO
    b_tem_pref = tb[0] in PREFIXOS_BAIRRO
    if a_tem_pref != b_tem_pref:
        ta_sem = ta[1:] if a_tem_pref else ta
        tb_sem = tb[1:] if b_tem_pref else tb
        if ta_sem and tb_sem:
            if ta_sem == tb_sem or _remover_conectores(ta_sem) == _remover_conectores(tb_sem):
                return True

    return False


def complementos_equivalentes(a: str, b: str) -> bool:
    return normalizar_complemento_comparacao(a) == normalizar_complemento_comparacao(b)


def municipios_equivalentes(a: str, b: str) -> bool:
    na = normalizar_municipio_comparacao(a)
    nb = normalizar_municipio_comparacao(b)
    if na == nb:
        return True
    if not na or not nb:
        return False
    return _remover_conectores(na.split()) == _remover_conectores(nb.split())


def ufs_equivalentes(a: str, b: str) -> bool:
    return normalizar_uf_comparacao(a) == normalizar_uf_comparacao(b)


def numeros_equivalentes(a: str, b: str) -> bool:
    return normalizar_numero_comparacao(a) == normalizar_numero_comparacao(b)


def ceps_equivalentes(a: str, b: str) -> bool:
    return normalizar_cep_comparacao(a) == normalizar_cep_comparacao(b)
