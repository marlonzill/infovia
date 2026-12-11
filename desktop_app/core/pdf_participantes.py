from dataclasses import asdict, dataclass, field
import re
from typing import Optional
import pdfplumber

from core.formatters import normalizar_texto

REGEX_DATA_SITUACAO_TIPO = re.compile(
    r"^(?P<codigo>\d+)\s+"
    r"(?P<nomes>.+?)\s+"
    r"(?P<data>\d{2}/\d{2}/\d{4})\s+"
    r"(?P<situacao>Ativo|Inativo)\s+"
    r"(?P<tipo>Jur[íi]dica|F[íi]sica)\s+"
    r"(?P<doc>[\d./-]+)\s*$",
    re.IGNORECASE,
)

REGEX_ENDERECO_LINHA = re.compile(r"^\s*Endere[çc]o\s*:\s*(.+)$", re.IGNORECASE)
REGEX_UF_CEP = re.compile(
    r"^(?P<esq>.+?)\s*-\s*(?P<uf>[A-Za-z]{2})\s*-\s*(?P<cep>\d{5}-?\d{3}|\d{8}|0{5}-?0{3})?\s*$"
)


@dataclass
class EnderecoInfo:
    logradouro: str = ""
    numero: str = ""
    complemento: str = ""
    bairro: str = ""
    municipio: str = ""
    uf: str = ""
    cep: str = ""
    codigo_ibge: str = ""
    bruto: str = ""


@dataclass
class ParticipantePDF:
    codigo: str
    nome: str
    nome_fantasia: str = ""
    data_cadastro: str = ""
    situacao: str = ""
    tipo: str = ""
    documento: str = ""
    documento_limpo: str = ""
    inscricao_estadual: str = ""
    telefone: str = ""
    email: str = ""
    endereco_pdf: EnderecoInfo = field(default_factory=EnderecoInfo)
    endereco_receita: Optional[EnderecoInfo] = None
    status: str = "Pendente"
    detalhes: str = ""
    divergencias: list[str] = field(default_factory=list)
    selecionado: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


def limpar_documento(doc: str) -> str:
    return re.sub(r"\D", "", str(doc or ""))


def formatar_cep(cep: str) -> str:
    dig = re.sub(r"\D", "", str(cep or ""))
    if len(dig) == 8:
        return f"{dig[:5]}-{dig[5:]}"
    return str(cep or "").strip()


def validar_cnpj(cnpj: str) -> bool:
    dig = limpar_documento(cnpj)
    if len(dig) != 14 or len(set(dig)) == 1:
        return False

    def calc_digito(base: str, pesos: list[int]) -> str:
        soma = sum(int(d) * p for d, p in zip(base, pesos))
        resto = soma % 11
        return "0" if resto < 2 else str(11 - resto)

    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    p2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = calc_digito(dig[:12], p1)
    d2 = calc_digito(dig[:12] + d1, p2)
    return dig[-2:] == d1 + d2


def eh_pessoa_fisica_ou_cpf(tipo: str, documento: str) -> bool:
    tipo_norm = normalizar_texto(tipo)
    if "fisica" in tipo_norm:
        return True
    dig = limpar_documento(documento)
    if len(dig) == 11:
        return True
    if documento.strip() in ("000.000.000-00", "00000000000"):
        return True
    return False


def _separar_numero_complemento(texto: str) -> tuple[str, str]:
    bruto = " ".join(str(texto or "").split()).strip()
    if not bruto:
        return "", ""

    m_sn = re.match(r"^(S/?N|SEM\s+N[ÚU]MERO)\b(.*)$", bruto, re.IGNORECASE)
    if m_sn:
        return "S/N", m_sn.group(2).strip(" -/,")

    m_num = re.match(r"^(\d+[A-Za-z]?)\b(.*)$", bruto)
    if m_num:
        return m_num.group(1).strip(), m_num.group(2).strip(" -/,")

    return bruto, ""


def parsear_linha_endereco(texto_endereco: str) -> EnderecoInfo:
    bruto = " ".join(str(texto_endereco or "").split()).strip()
    info = EnderecoInfo(bruto=bruto)
    if not bruto:
        return info

    esq = bruto
    m_uf = REGEX_UF_CEP.match(bruto)
    if m_uf:
        esq = m_uf.group("esq").strip()
        info.uf = (m_uf.group("uf") or "").upper().strip()
        info.cep = formatar_cep(m_uf.group("cep") or "")
    else:
        # Fallback caso não venha CEP após UF
        m_sem_cep = re.match(r"^(?P<esq>.+?)\s*-\s*(?P<uf>[A-Za-z]{2})\s*-?\s*$", bruto)
        if m_sem_cep:
            esq = m_sem_cep.group("esq").strip()
            info.uf = m_sem_cep.group("uf").upper().strip()

    partes = [p.strip() for p in esq.split(",") if p.strip()]
    if len(partes) >= 5:
        eh_ext_log = bool(
            re.match(r"^(?:KM|LOTE|LT|QUADRA|QD|BLOCO|BL|GLEBA|SETOR|TRECHO|FAZENDA|SITIO|LINHA)\b", partes[1], re.IGNORECASE)
        )
        prox_eh_num = bool(
            re.match(r"^(?:S/?N\b|SEM\s+N|\d+)", partes[2], re.IGNORECASE)
        )
        if eh_ext_log and prox_eh_num:
            partes = [f"{partes[0]}, {partes[1]}"] + partes[2:]

    if len(partes) >= 4:
        info.logradouro = partes[0]
        info.municipio = partes[-1]
        info.bairro = partes[-2]
        num_comp = ", ".join(partes[1:-2])
        info.numero, info.complemento = _separar_numero_complemento(num_comp)
    elif len(partes) == 3:
        info.logradouro = partes[0]
        num, comp = _separar_numero_complemento(partes[1])
        info.numero = num
        info.complemento = comp
        info.municipio = partes[2]
    elif len(partes) == 2:
        info.logradouro = partes[0]
        info.municipio = partes[1]
    elif len(partes) == 1:
        info.logradouro = partes[0]

    return info


def _extrair_nome_principal(bloco_nomes: str) -> tuple[str, str]:
    """
    Separa Nome / Razão Social e Nome Fantasia opcional quando separados por 2+ espaços
    ou mantém o texto completo como Nome quando não há separação explícita.
    """
    limpo = " ".join(bloco_nomes.split())
    partes = re.split(r"\s{2,}", bloco_nomes.strip())
    if len(partes) >= 2:
        return partes[0].strip(), " ".join(p.strip() for p in partes[1:] if p.strip())
    return limpo, ""


def _parsear_linha_intermediaria(linha: str) -> tuple[str, str, str]:
    texto = " ".join(linha.split()).strip()
    email = ""
    telefone = ""
    ie = ""

    m_email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", texto)
    if m_email:
        email = m_email.group(0)
        texto = (texto[: m_email.start()] + " " + texto[m_email.end() :]).strip()

    m_tel = re.search(r"(\(?\d{2}\)?\s*\d{4,5}-?\d{4})", texto)
    if m_tel:
        telefone = m_tel.group(1).strip()
        texto = (texto[: m_tel.start()] + " " + texto[m_tel.end() :]).strip()

    m_ie = re.match(r"^([\d./-]+|ISENTO)\b", texto, re.IGNORECASE)
    if m_ie:
        ie = m_ie.group(1).strip()

    return ie, telefone, email


def extrair_participantes_pdf(caminho_pdf: str) -> list[ParticipantePDF]:
    """
    Lê o PDF 'Relatório de Participantes' do ERP InfoVia com pdfplumber
    e aplica a filtragem automática de Pessoa Física / CPF.
    """
    linhas_totais: list[str] = []
    with pdfplumber.open(caminho_pdf) as pdf:
        for pagina in pdf.pages:
            texto = pagina.extract_text(layout=True) or pagina.extract_text() or ""
            for linha in texto.splitlines():
                if linha.strip():
                    linhas_totais.append(linha.rstrip())

    participantes: list[ParticipantePDF] = []
    atual: Optional[ParticipantePDF] = None

    for linha in linhas_totais:
        linha_limpa = linha.strip()
        m_main = REGEX_DATA_SITUACAO_TIPO.match(linha_limpa)
        if m_main:
            if atual is not None:
                participantes.append(atual)

            codigo = m_main.group("codigo").strip()
            nome, fantasia = _extrair_nome_principal(m_main.group("nomes"))
            data_cad = m_main.group("data").strip()
            situacao = m_main.group("situacao").strip().capitalize()
            tipo_raw = m_main.group("tipo").strip()
            tipo = "Jurídica" if "jur" in normalizar_texto(tipo_raw) else "Física"
            doc = m_main.group("doc").strip()
            doc_limpo = limpar_documento(doc)

            atual = ParticipantePDF(
                codigo=codigo,
                nome=nome,
                nome_fantasia=fantasia,
                data_cadastro=data_cad,
                situacao=situacao,
                tipo=tipo,
                documento=doc,
                documento_limpo=doc_limpo,
            )

            if eh_pessoa_fisica_ou_cpf(tipo, doc):
                atual.status = "Ignorado - Pessoa Física"
                atual.detalhes = "CPF / Pessoa Física não consultado na Receita Federal"
                atual.selecionado = False
            elif not validar_cnpj(doc):
                atual.status = "CNPJ Inválido"
                atual.detalhes = f"Documento '{doc}' não é um CNPJ válido"
                atual.selecionado = False
            else:
                atual.status = "Aguardando Consulta"
                atual.detalhes = "Pronto para consulta na Receita Federal"
                atual.selecionado = True
            continue

        if atual is None:
            continue

        m_end = REGEX_ENDERECO_LINHA.match(linha_limpa)
        if m_end:
            atual.endereco_pdf = parsear_linha_endereco(m_end.group(1))
            continue

        # Ignora cabeçalhos/rodapés repetidos entre páginas
        norm = normalizar_texto(linha_limpa)
        if any(
            cab in norm
            for cab in (
                "relatorio de participantes",
                "pagina ",
                "codigo nome",
                "inscricao estadual",
                "infovia sistemas",
            )
        ):
            continue

        if not atual.endereco_pdf.bruto:
            ie, tel, email = _parsear_linha_intermediaria(linha_limpa)
            if ie and not atual.inscricao_estadual:
                atual.inscricao_estadual = ie
            if tel and not atual.telefone:
                atual.telefone = tel
            if email and not atual.email:
                atual.email = email

    if atual is not None:
        participantes.append(atual)

    return participantes


def _caminho_sessao_enderecos():
    from config import get_app_data_dir

    return get_app_data_dir() / "sessao_enderecos.json"


def _chave_pdf(caminho_pdf: str) -> str:
    import os

    nome = os.path.basename(str(caminho_pdf or "")).strip().lower()
    try:
        tam = os.path.getsize(caminho_pdf)
    except Exception:
        tam = 0
    return f"{nome}:{tam}"


def salvar_sessao_enderecos(caminho_pdf: str, participantes: list[ParticipantePDF]) -> None:
    import json

    if not caminho_pdf or not participantes:
        return
    try:
        payload = {
            "chave_pdf": _chave_pdf(caminho_pdf),
            "caminho_pdf": str(caminho_pdf),
            "itens": [
                {
                    "codigo": p.codigo,
                    "documento": p.documento,
                    "status": p.status,
                    "detalhes": p.detalhes,
                    "divergencias": p.divergencias,
                    "selecionado": p.selecionado,
                    "endereco_receita": asdict(p.endereco_receita) if p.endereco_receita else None,
                }
                for p in participantes
            ],
        }
        _caminho_sessao_enderecos().write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def carregar_sessao_enderecos(caminho_pdf: str, participantes: list[ParticipantePDF]) -> dict | None:
    import json

    arq = _caminho_sessao_enderecos()
    if not arq.exists() or not caminho_pdf or not participantes:
        return None
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if dados.get("chave_pdf") != _chave_pdf(caminho_pdf):
            return None
        itens_salvos = dados.get("itens") or []
        mapa = {(str(it.get("codigo")), str(it.get("documento"))): it for it in itens_salvos}

        consultados = 0
        atualizados = 0
        pendentes = 0
        for p in participantes:
            it = mapa.get((str(p.codigo), str(p.documento)))
            if not it:
                continue
            rec_dict = it.get("endereco_receita")
            if isinstance(rec_dict, dict):
                p.endereco_receita = EnderecoInfo(**rec_dict)
                consultados += 1
            if it.get("status"):
                p.status = str(it["status"])
            if "detalhes" in it:
                p.detalhes = str(it.get("detalhes") or "")
            if isinstance(it.get("divergencias"), list):
                p.divergencias = [str(x) for x in it["divergencias"]]
            if "selecionado" in it:
                p.selecionado = bool(it["selecionado"])

            if p.status in ("Atualizado no ERP", "Atualizado (Igual)"):
                atualizados += 1
            elif p.status in ("Divergente (Atualizar)", "Erro ERP"):
                pendentes += 1

        if consultados == 0 and atualizados == 0:
            return None
        return {
            "consultados": consultados,
            "atualizados": atualizados,
            "pendentes": pendentes,
        }
    except Exception:
        return None

