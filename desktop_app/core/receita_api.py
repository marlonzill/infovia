import re
import time
import requests

from core.address_normalizer import (
    bairros_equivalentes,
    ceps_equivalentes,
    complementos_equivalentes,
    logradouros_equivalentes,
    municipios_equivalentes,
    normalizar_cep_comparacao,
    normalizar_complemento_comparacao,
    normalizar_logradouro_comparacao,
    normalizar_numero_comparacao,
    numeros_equivalentes,
    ufs_equivalentes,
)
from core.execution_control import ExecutionController
from core.formatters import normalizar_texto
from core.pdf_participantes import (
    EnderecoInfo,
    ParticipantePDF,
    formatar_cep,
    limpar_documento,
    validar_cnpj,
)

BRASILAPI_URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
RECEITAWS_URL = "https://receitaws.com.br/v1/cnpj/{cnpj}"


def _norm_campo(valor: str) -> str:
    texto = normalizar_texto(valor)
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _norm_cep(valor: str) -> str:
    return normalizar_cep_comparacao(valor)


def _norm_numero(valor: str) -> str:
    return normalizar_numero_comparacao(valor)


def _consultar_brasilapi(cnpj: str, session: requests.Session) -> EnderecoInfo:
    resp = session.get(BRASILAPI_URL.format(cnpj=cnpj), timeout=12)
    if resp.status_code == 429:
        raise RuntimeError("RATE_LIMIT")
    if resp.status_code != 200:
        raise RuntimeError(f"BrasilAPI HTTP {resp.status_code}")

    dados = resp.json()
    tipo_log = (dados.get("descricao_tipo_de_logradouro") or "").strip()
    log = (dados.get("logradouro") or "").strip()
    logradouro_full = f"{tipo_log} {log}".strip() if tipo_log and not log.upper().startswith(tipo_log.upper()) else log

    return EnderecoInfo(
        logradouro=logradouro_full,
        numero=str(dados.get("numero") or "").strip(),
        complemento=str(dados.get("complemento") or "").strip(),
        bairro=str(dados.get("bairro") or "").strip(),
        municipio=str(dados.get("municipio") or "").strip(),
        uf=str(dados.get("uf") or "").upper().strip(),
        cep=formatar_cep(dados.get("cep") or ""),
        codigo_ibge=str(dados.get("codigo_municipio_ibge") or "").strip(),
        bruto=f"{logradouro_full}, {dados.get('numero') or ''}, {dados.get('bairro') or ''}, {dados.get('municipio') or ''} - {dados.get('uf') or ''} - {formatar_cep(dados.get('cep') or '')}",
    )


def _consultar_receitaws(cnpj: str, session: requests.Session) -> EnderecoInfo:
    resp = session.get(RECEITAWS_URL.format(cnpj=cnpj), timeout=15)
    if resp.status_code == 429:
        raise RuntimeError("RATE_LIMIT")
    if resp.status_code != 200:
        raise RuntimeError(f"ReceitaWS HTTP {resp.status_code}")

    dados = resp.json()
    if dados.get("status") == "ERROR":
        raise RuntimeError(dados.get("message") or "Erro na ReceitaWS")

    return EnderecoInfo(
        logradouro=str(dados.get("logradouro") or "").strip(),
        numero=str(dados.get("numero") or "").strip(),
        complemento=str(dados.get("complemento") or "").strip(),
        bairro=str(dados.get("bairro") or "").strip(),
        municipio=str(dados.get("municipio") or "").strip(),
        uf=str(dados.get("uf") or "").upper().strip(),
        cep=formatar_cep(dados.get("cep") or ""),
        codigo_ibge=str(dados.get("codigo_municipio_ibge") or dados.get("ibge") or "").strip(),
        bruto=f"{dados.get('logradouro') or ''}, {dados.get('numero') or ''}, {dados.get('bairro') or ''}, {dados.get('municipio') or ''} - {dados.get('uf') or ''} - {formatar_cep(dados.get('cep') or '')}",
    )


def consultar_cnpj_receita(cnpj: str, session: requests.Session) -> EnderecoInfo:
    dig = limpar_documento(cnpj)
    if not validar_cnpj(dig):
        raise ValueError(f"CNPJ inválido: {cnpj}")

    erro_brasil = ""
    for tentativa in range(2):
        try:
            return _consultar_brasilapi(dig, session)
        except Exception as e:
            erro_brasil = str(e)
            if "RATE_LIMIT" in erro_brasil and tentativa == 0:
                time.sleep(1.5)
                continue
            break

    try:
        return _consultar_receitaws(dig, session)
    except Exception as e:
        raise RuntimeError(f"Falha ao consultar CNPJ {dig}: BrasilAPI ({erro_brasil}) / ReceitaWS ({e})")


def comparar_enderecos(pdf_end: EnderecoInfo, rec_end: EnderecoInfo) -> list[str]:
    """Compara o endereço do PDF com o endereço retornado pela Receita Federal de forma inteligente."""
    divergencias = []

    rec_cep_ok = bool(normalizar_cep_comparacao(rec_end.cep))
    rec_uf_ok = bool(_norm_campo(rec_end.uf))
    rec_mun_ok = bool(_norm_campo(rec_end.municipio))
    rec_bairro_ok = bool(_norm_campo(rec_end.bairro))
    rec_log_ok = bool(normalizar_logradouro_comparacao(rec_end.logradouro))
    rec_num_ok = bool(_norm_campo(rec_end.numero))
    rec_comp_ok = bool(normalizar_complemento_comparacao(rec_end.complemento))

    # Se a Receita omitiu logradouro e número (ex.: dados ocultos de MEI pela LGPD),
    # evita apontar falsas divergências de campo vazio / complemento vazio.
    endereco_oculto_lgpd = not rec_log_ok and not rec_num_ok

    if rec_cep_ok and not ceps_equivalentes(pdf_end.cep, rec_end.cep):
        divergencias.append(f"CEP ({pdf_end.cep or 'vazio'} -> {rec_end.cep})")

    if rec_uf_ok and not ufs_equivalentes(pdf_end.uf, rec_end.uf):
        divergencias.append(f"UF ({pdf_end.uf or 'vazio'} -> {rec_end.uf})")

    if rec_mun_ok and not municipios_equivalentes(pdf_end.municipio, rec_end.municipio):
        divergencias.append(f"Município ({pdf_end.municipio or 'vazio'} -> {rec_end.municipio})")

    if rec_bairro_ok and not bairros_equivalentes(pdf_end.bairro, rec_end.bairro):
        divergencias.append(f"Bairro ({pdf_end.bairro or 'vazio'} -> {rec_end.bairro})")

    if rec_log_ok and not logradouros_equivalentes(pdf_end.logradouro, rec_end.logradouro):
        divergencias.append(f"Logradouro ({pdf_end.logradouro or 'vazio'} -> {rec_end.logradouro})")

    if rec_num_ok and not numeros_equivalentes(pdf_end.numero, rec_end.numero):
        divergencias.append(f"Número ({pdf_end.numero or 'vazio'} -> {rec_end.numero})")

    if not endereco_oculto_lgpd and not complementos_equivalentes(pdf_end.complemento, rec_end.complemento):
        if rec_comp_ok or normalizar_complemento_comparacao(pdf_end.complemento):
            divergencias.append(
                f"Complemento ({pdf_end.complemento or 'vazio'} -> {rec_end.complemento or 'vazio'})"
            )

    return divergencias


def consultar_lote_receita(
    participantes: list[ParticipantePDF],
    controller: ExecutionController,
    on_checkpoint=None,
) -> list[ParticipantePDF]:
    controller.start()
    elegiveis = [
        p
        for p in participantes
        if p.status in ("Aguardando Consulta", "Erro Consulta CNPJ")
    ]
    total = len(elegiveis)

    if total == 0:
        controller.log("⚠ Nenhuma Pessoa Jurídica pendente de consulta na Receita Federal.", "warning")
        controller.finish(cancelled=False)
        return participantes

    session = requests.Session()
    session.headers.update({"User-Agent": "InfoViaAutomacoes/2.1"})
    cancelado = False

    try:
        for idx, p in enumerate(elegiveis):
            controller.checkpoint()
            controller.progress(
                idx / total,
                f"Consultando Receita ({idx + 1}/{total}): {p.codigo} - {p.nome[:36]}",
            )
            controller.log(f"→ Consultando CNPJ {p.documento} ({p.codigo} · {p.nome})...", "info")

            try:
                rec = consultar_cnpj_receita(p.documento_limpo, session)
                p.endereco_receita = rec
                divs = comparar_enderecos(p.endereco_pdf, rec)
                p.divergencias = divs

                if divs:
                    p.status = "Divergente (Atualizar)"
                    p.detalhes = " | ".join(divs)
                    p.selecionado = True
                    controller.log(f"  ⚠ Divergente: {p.detalhes}", "warning")
                else:
                    p.status = "Atualizado (Igual)"
                    p.detalhes = "Endereço do PDF já confere com a Receita Federal"
                    p.selecionado = False
                    controller.log("  ✓ Endereço já está idêntico ao da Receita.", "success")

            except Exception as e:
                p.status = "Erro Consulta CNPJ"
                p.detalhes = str(e)
                p.selecionado = False
                controller.log(f"  ❌ {p.detalhes}", "error")

            controller.emit_result_row({
                "Código": p.codigo,
                "Nome": p.nome,
                "Tipo": p.tipo,
                "CNPJ/CPF": p.documento,
                "Status": p.status,
                "Detalhes": p.detalhes,
            })

            if on_checkpoint and (idx + 1) % 20 == 0:
                try:
                    on_checkpoint()
                except Exception:
                    pass

            # Pausa leve para evitar bloqueio por excesso de requisições
            time.sleep(0.35)

        controller.progress(1.0, "Consulta na Receita Federal concluída!")
    except Exception as e:
        if "cancelada" in str(e).lower():
            cancelado = True
        else:
            controller.log(f"❌ Erro na consulta em lote: {e}", "error")
    finally:
        if on_checkpoint:
            try:
                on_checkpoint()
            except Exception:
                pass
        session.close()
        controller.finish(cancelled=cancelado)

    return participantes
