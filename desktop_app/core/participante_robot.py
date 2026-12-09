import difflib
import re
import time
import pandas as pd
from playwright.sync_api import sync_playwright

from config import MAX_ERROS_SEGUIDOS, get_screenshots_dir
from core.erp_selectors import (
    aguardar_rede,
    verificar_alertas_erro_erp,
)
from core.execution_control import ExecutionCancelledError, ExecutionController
from core.formatters import limpar_codigo, normalizar_texto, tem_valor
from core.infovia_robot import _criar_contexto_e_pagina, _iniciar_navegador, login
from core.pdf_participantes import ParticipantePDF, formatar_cep


def formatar_cnpj_pontuado(cnpj: str) -> str:
    dig = re.sub(r"\D", "", str(cnpj or ""))
    if len(dig) == 14:
        return f"{dig[:2]}.{dig[2:5]}.{dig[5:8]}/{dig[8:12]}-{dig[12:]}"
    return str(cnpj or "").strip()


def _emitir_tela(page, controller: ExecutionController):
    controller.emit_frame(page)


def ir_para_consulta_participantes(page, controller: ExecutionController):
    """
    Etapa 1: Navega pelo menu lateral esquerdo (Cadastros -> Participante -> Consultar)
    ou clica no card 'Consulta Participante' da tela inicial.
    """
    controller.checkpoint()
    controller.log("→ Navegando até Consulta de Participantes...", "info")
    _emitir_tela(page, controller)

    # Verifica se já está na tela de Participantes com filtro CNPJ
    try:
        if page.locator("label:visible").filter(has_text=re.compile(r"^\s*CNPJ\s*$", re.IGNORECASE)).count():
            if page.get_by_role("button", name=re.compile(r"^\s*Consultar\s*$", re.IGNORECASE)).first.is_visible(timeout=600):
                _emitir_tela(page, controller)
                return
    except Exception:
        pass

    # Tentativa 1: Card "Consulta Participante" na tela inicial
    try:
        card = page.locator("a:visible, button:visible, div:visible, span:visible").filter(
            has_text=re.compile(r"^\s*Consulta\s+Participante\s*$", re.IGNORECASE)
        ).first
        if card.count() and card.is_visible(timeout=1200):
            controller.log("  → Clicando no card 'Consulta Participante'...", "info")
            card.click(timeout=5000)
            aguardar_rede(page, 6000)
            time.sleep(0.5)
            _emitir_tela(page, controller)
            if page.get_by_role("button", name=re.compile(r"^\s*Consultar\s*$", re.IGNORECASE)).first.is_visible(timeout=3000):
                return
    except Exception:
        pass

    # Tentativa 2: Menu lateral esquerdo -> Cadastros -> Participante -> Consultar
    controller.log("  → Navegando pelo menu: Cadastros → Participante → Consultar...", "info")
    passos_menu = [
        re.compile(r"^\s*Cadastros?\s*$", re.IGNORECASE),
        re.compile(r"^\s*Participantes?\s*$", re.IGNORECASE),
        re.compile(r"^\s*Consultar\s*$", re.IGNORECASE),
    ]

    for padrao in passos_menu:
        controller.checkpoint()
        item = page.locator(
            ".layout-menu a:visible, .ui-menu a:visible, aside a:visible, nav a:visible, a:visible"
        ).filter(has_text=padrao).first
        item.wait_for(state="visible", timeout=8000)
        item.scroll_into_view_if_needed()
        item.click(timeout=5000)
        aguardar_rede(page, 4000)
        time.sleep(0.4)
        _emitir_tela(page, controller)

    page.get_by_role("button", name=re.compile(r"^\s*Consultar\s*$", re.IGNORECASE)).first.wait_for(
        state="visible", timeout=10000
    )
    _emitir_tela(page, controller)


def _localizar_input_cnpj_filtro(page):
    lbl = page.locator("label:visible, span:visible, td:visible").filter(
        has_text=re.compile(r"^\s*CNPJ\s*:?\s*$", re.IGNORECASE)
    ).first
    if lbl.count():
        campo = lbl.locator(
            "xpath=following::input[not(@type='hidden') and not(@type='submit') and not(@type='button')][1]"
        ).first
        if campo.count() and campo.is_visible(timeout=2000):
            return campo

    campo_id = page.locator("input[id*='cnpj' i]:visible, input[name*='cnpj' i]:visible").first
    if campo_id.count():
        return campo_id

    raise RuntimeError("Campo de filtro 'CNPJ' não encontrado na tela de Participantes.")


def _clicar_lapis_editar_linha(linha, tabela_container=None):
    """Localiza e clica no ícone de lápis azul da coluna Editar dentro de uma linha."""
    # 1. Tenta identificar o índice exato da coluna 'Editar' no cabeçalho da tabela
    if tabela_container is not None:
        try:
            ths = tabela_container.locator("thead th:visible")
            for idx in range(ths.count()):
                if re.search(r"\bEditar\b", ths.nth(idx).inner_text() or "", re.IGNORECASE):
                    celula = linha.locator("td").nth(idx)
                    btn = celula.locator("a, button, span[role='button']").first
                    if btn.count():
                        btn.scroll_into_view_if_needed()
                        btn.click(timeout=4000)
                        return
        except Exception:
            pass

    # 2. Tenta por seletor de ícone lápis / título Editar na linha
    seletores_lapis = (
        "a[title*='Editar' i]:visible, button[title*='Editar' i]:visible, "
        "a:visible:has(.pi-pencil), button:visible:has(.pi-pencil), "
        "a:visible:has(.fa-pencil), button:visible:has(.fa-pencil), "
        "a:visible:has(.fa-edit), button:visible:has(.fa-edit), "
        "a:visible:has(.ui-icon-pencil), button:visible:has(.ui-icon-pencil), "
        "a:visible:has(i[class*='pencil']), button:visible:has(i[class*='pencil']), "
        "a:visible:has(span[class*='pencil']), button:visible:has(span[class*='pencil'])"
    )
    btn_lapis = linha.locator(seletores_lapis).first
    if btn_lapis.count():
        btn_lapis.scroll_into_view_if_needed()
        btn_lapis.click(timeout=4000)
        return

    # 3. Fallback: último botão/link de ação não-excluir da linha
    botoes = linha.locator("td a:visible, td button:visible")
    total = botoes.count()
    for i in range(total):
        b = botoes.nth(i)
        classes = (b.get_attribute("class") or "") + " " + (b.get_attribute("title") or "")
        if "trash" not in classes.lower() and "excluir" not in classes.lower():
            b.scroll_into_view_if_needed()
            b.click(timeout=4000)
            return

    raise RuntimeError("Ícone de lápis azul (Editar) não encontrado na linha.")


def pesquisar_por_cnpj_e_abrir_codigo(page, participante: ParticipantePDF, controller: ExecutionController):
    """
    Etapa 2: Preenche CNPJ com pontuação nos filtros, clica no botão azul Consultar,
    localiza na tabela a linha com primeira coluna (Código) exata e clica no lápis azul Editar.
    """
    controller.checkpoint()
    cnpj_fmt = formatar_cnpj_pontuado(participante.documento_limpo or participante.documento)
    cod_alvo = limpar_codigo(participante.codigo)
    controller.log(f"  → Pesquisando CNPJ {cnpj_fmt} (código alvo: {cod_alvo})...", "info")

    campo_cnpj = _localizar_input_cnpj_filtro(page)
    campo_cnpj.scroll_into_view_if_needed()
    campo_cnpj.click()
    campo_cnpj.press("Control+A")
    campo_cnpj.press("Backspace")
    time.sleep(0.1)
    campo_cnpj.fill("")
    campo_cnpj.press_sequentially(cnpj_fmt, delay=30)
    campo_cnpj.press("Tab")
    time.sleep(0.25)
    _emitir_tela(page, controller)

    btn_consultar = page.get_by_role("button", name=re.compile(r"^\s*Consultar\s*$", re.IGNORECASE)).first
    btn_consultar.wait_for(state="visible", timeout=6000)
    btn_consultar.click()
    aguardar_rede(page, 6000)
    time.sleep(0.6)
    _emitir_tela(page, controller)

    tabela = page.locator(".ui-datatable:visible, table:has(tbody.ui-datatable-data):visible").first
    linhas = tabela.locator("tbody.ui-datatable-data tr:visible")
    linhas.first.wait_for(state="visible", timeout=8000)

    total = linhas.count()
    linha_alvo = None
    for i in range(total):
        linha = linhas.nth(i)
        texto_linha = normalizar_texto(linha.inner_text())
        if "nenhum registro" in texto_linha:
            continue
        primeira_col = limpar_codigo(linha.locator("td").first.inner_text().strip())
        if primeira_col == cod_alvo:
            linha_alvo = linha
            break

    if linha_alvo is None:
        raise RuntimeError(
            f"Participante código '{cod_alvo}' não encontrado para o CNPJ {cnpj_fmt} ({total} linha(s) retornada(s))."
        )

    controller.log(f"  → Código {cod_alvo} localizado na tabela. Abrindo edição...", "info")
    _clicar_lapis_editar_linha(linha_alvo, tabela)
    aguardar_rede(page, 6000)
    time.sleep(0.7)
    _emitir_tela(page, controller)

    page.get_by_text(re.compile(r"Altera[çc][ãa]o\s+de\s+Participante|Endere[çc]os", re.IGNORECASE)).first.wait_for(
        state="visible", timeout=10000
    )


def abrir_aba_enderecos_e_editar_principal(page, controller: ExecutionController):
    """
    Etapa 3: Expande o acordeão/aba 'Endereços' e clica no ícone de lápis azul
    na linha da tabela interna de endereços (Tipo Endereço: Principal).
    """
    controller.checkpoint()
    controller.log("  → Expandindo seção 'Endereços'...", "info")

    cabecalho = page.locator(
        ".ui-accordion-header:visible, .ui-tabs-nav a:visible, [role='tab']:visible, h3:visible"
    ).filter(has_text=re.compile(r"^\s*Endere[çc]os?\s*$", re.IGNORECASE)).first
    cabecalho.wait_for(state="visible", timeout=8000)
    cabecalho.scroll_into_view_if_needed()

    aria_exp = (cabecalho.get_attribute("aria-expanded") or "").lower()
    classes = (cabecalho.get_attribute("class") or "").lower()
    if aria_exp == "false" or ("ui-accordion-header" in classes and "ui-state-active" not in classes):
        cabecalho.click()
        aguardar_rede(page, 3000)
        time.sleep(0.5)
    elif "ui-tabs" in classes or cabecalho.evaluate("el => el.tagName === 'A'"):
        cabecalho.click()
        aguardar_rede(page, 3000)
        time.sleep(0.5)

    _emitir_tela(page, controller)

    # Localiza tabela interna de endereços (onde aparece 'Tipo Endereço' / 'Principal')
    tabela_end = page.locator(
        ".ui-accordion-content:visible .ui-datatable:visible, "
        ".ui-tabs-panel:visible .ui-datatable:visible, "
        ".ui-datatable:visible:has-text('Tipo Endere'), "
        "table:visible:has-text('Tipo Endere')"
    ).first
    tabela_end.wait_for(state="visible", timeout=8000)
    tabela_end.scroll_into_view_if_needed()

    linhas_end = tabela_end.locator("tbody.ui-datatable-data tr:visible, tbody tr:visible")
    linhas_end.first.wait_for(state="visible", timeout=6000)

    linha_principal = None
    for i in range(linhas_end.count()):
        txt = normalizar_texto(linhas_end.nth(i).inner_text())
        if "nenhum registro" in txt:
            continue
        if "principal" in txt:
            linha_principal = linhas_end.nth(i)
            break

    if linha_principal is None:
        linha_principal = linhas_end.first

    controller.log("  → Clicando no lápis Editar do endereço na tabela interna...", "info")
    _clicar_lapis_editar_linha(linha_principal, tabela_end)
    aguardar_rede(page, 4000)
    time.sleep(0.6)
    _emitir_tela(page, controller)


def _container_enderecos(page):
    painel = page.locator(".ui-accordion-content:visible:has-text('Referência'), .ui-tabs-panel:visible:has-text('Referência')").first
    if painel.count():
        return painel
    return page


def _campo_por_rotulo_no_escopo(escopo, rotulos: list[str]):
    for rotulo in rotulos:
        padrao = re.compile(rf"^\s*{re.escape(rotulo)}\s*\*?\s*:?\s*$", re.IGNORECASE)
        lbl = escopo.locator("label:visible, span:visible").filter(has_text=padrao).first
        if lbl.count():
            campo = lbl.locator(
                "xpath=following::input[not(@type='hidden') and not(@type='submit') and not(@type='button')][1]"
            ).first
            if campo.count() and campo.is_visible(timeout=1500):
                return campo
    return None


def _preencher_texto_campo(escopo, rotulos: list[str], valor: str, delay: int = 15, tab_apos: bool = False):
    campo = _campo_por_rotulo_no_escopo(escopo, rotulos)
    if campo is None:
        raise RuntimeError(f"Campo {rotulos[0]} não encontrado na seção Endereços.")
    campo.scroll_into_view_if_needed()
    campo.click()
    campo.press("Control+A")
    campo.press("Backspace")
    time.sleep(0.08)
    campo.fill("")
    if tem_valor(valor):
        if delay > 0:
            campo.press_sequentially(str(valor).strip(), delay=delay)
        else:
            campo.fill(str(valor).strip())
    if tab_apos:
        campo.press("Tab")
    time.sleep(0.15)
    return campo


def _preencher_cidade_autocomplete(page, escopo, municipio: str, uf: str, controller: ExecutionController):
    """
    Preenche o campo Cidade* que usa PrimeFaces Autocomplete com código IBGE
    (ex: 'Erechim - RS - 4307005').
    """
    campo = _campo_por_rotulo_no_escopo(escopo, ["Cidade", "Município", "Municipio"])
    if campo is None:
        raise RuntimeError("Campo 'Cidade*' não encontrado na seção Endereços.")

    mun_norm = normalizar_texto(municipio)
    uf_norm = normalizar_texto(uf)
    painel = page.locator(
        ".ui-autocomplete-panel:visible .ui-autocomplete-item, "
        "ul.ui-autocomplete-items:visible li"
    )

    # Tenta primeiro "Município - UF", depois apenas "Município"
    termos = [f"{municipio.strip()} - {uf.strip().upper()}"] if uf else []
    termos.append(municipio.strip())

    for termo in termos:
        controller.checkpoint()
        controller.log(f"  → Selecionando Cidade* (autocomplete): {termo}", "info")
        campo.scroll_into_view_if_needed()
        campo.click()
        campo.press("Control+A")
        campo.press("Backspace")
        time.sleep(0.15)
        campo.fill("")
        campo.press_sequentially(termo, delay=35)
        aguardar_rede(page, 4000)
        time.sleep(0.6)
        _emitir_tela(page, controller)

        try:
            painel.first.wait_for(state="visible", timeout=4000)
        except Exception:
            continue

        textos = painel.all_inner_texts()
        melhor_i = None
        melhor_score = -1.0

        for i, txt in enumerate(textos):
            t_norm = normalizar_texto(txt)
            # Prioriza correspondência exata de município + UF (ex: "erechim - rs - 4307005")
            tem_mun = mun_norm in t_norm
            tem_uf = bool(uf_norm and re.search(rf"-\s*{re.escape(uf_norm)}\s*(?:-|$)", t_norm))
            if tem_mun and tem_uf:
                melhor_i = i
                break
            score = difflib.SequenceMatcher(None, f"{mun_norm} - {uf_norm}", t_norm).ratio()
            if tem_mun:
                score += 0.35
            if score > melhor_score:
                melhor_score = score
                melhor_i = i

        if melhor_i is not None:
            escolhida = textos[melhor_i].strip()
            controller.log(f"    Cidade selecionada: {escolhida}", "info")
            painel.nth(melhor_i).click()
            aguardar_rede(page, 2500)
            time.sleep(0.4)
            _emitir_tela(page, controller)
            return

    raise RuntimeError(f"Cidade '{municipio} - {uf}' não encontrada no autocomplete do ERP.")


def preencher_endereco_e_salvar_duas_etapas(
    page, participante: ParticipantePDF, controller: ExecutionController
):
    """
    Etapa 4: Preenche CEP primeiro (cuidando da busca automática), depois Endereço*, Número*,
    Complemento, Bairro* e Cidade* (autocomplete IBGE), e salva em 2 etapas:
      - Etapa 1: Botão azul 'Alterar' abaixo de 'Referência' (seção Endereços)
      - Etapa 2: Botão azul 'Alterar' no topo direito (ao lado de 'Excluir')
    """
    controller.checkpoint()
    rec = participante.endereco_receita
    if rec is None:
        raise ValueError("Participante sem endereço consultado da Receita.")

    escopo = _container_enderecos(page)

    # 1. Preenche CEP* primeiro para evitar que a busca de CEP sobrescreva os campos abaixo
    cep_fmt = formatar_cep(rec.cep)
    if cep_fmt:
        controller.log(f"  → Preenchendo CEP*: {cep_fmt}", "info")
        _preencher_texto_campo(escopo, ["CEP"], cep_fmt, delay=30, tab_apos=True)
        aguardar_rede(page, 4000)
        time.sleep(0.8)
        _emitir_tela(page, controller)

    # 2. Garante todos os campos de endereço conforme a Receita Federal (depois do CEP!)
    if tem_valor(rec.logradouro):
        controller.log(f"  → Preenchendo Endereço*: {rec.logradouro}", "info")
        _preencher_texto_campo(escopo, ["Endereço", "Endereco", "Logradouro"], rec.logradouro)

    if tem_valor(rec.numero):
        controller.log(f"  → Preenchendo Número*: {rec.numero}", "info")
        _preencher_texto_campo(escopo, ["Número", "Numero", "N°", "Nº"], rec.numero)

    if _campo_por_rotulo_no_escopo(escopo, ["Complemento"]) is not None:
        controller.log(f"  → Preenchendo Complemento: {rec.complemento or '(limpar)'}", "info")
        _preencher_texto_campo(escopo, ["Complemento"], rec.complemento or "")

    if tem_valor(rec.bairro):
        controller.log(f"  → Preenchendo Bairro*: {rec.bairro}", "info")
        _preencher_texto_campo(escopo, ["Bairro"], rec.bairro)

    if tem_valor(rec.municipio):
        _preencher_cidade_autocomplete(page, escopo, rec.municipio, rec.uf, controller)

    _emitir_tela(page, controller)

    # 3. Salvar Etapa 1: Botão azul 'Alterar' localizado logo abaixo do campo 'Referência'
    controller.checkpoint()
    controller.log("  → Salvando Etapa 1 (Alterar Endereço abaixo de Referência)...", "info")
    btn_alterar_end = None

    lbl_ref = escopo.locator("label:visible, span:visible").filter(
        has_text=re.compile(r"^\s*Refer[êe]ncia\s*:?\s*$", re.IGNORECASE)
    ).first
    if lbl_ref.count():
        candidato = lbl_ref.locator("xpath=following::button[contains(normalize-space(.), 'Alterar')][1]").first
        if candidato.count() and candidato.is_visible(timeout=2000):
            btn_alterar_end = candidato

    if btn_alterar_end is None:
        # Fallback: botão Alterar dentro do container de Endereços (maior coordenada Y)
        botoes_end = escopo.locator("button:visible").filter(
            has_text=re.compile(r"^\s*Alterar\s*$", re.IGNORECASE)
        )
        if botoes_end.count():
            btn_alterar_end = botoes_end.last

    if btn_alterar_end is None:
        raise RuntimeError("Botão 'Alterar' da seção Endereços (abaixo de Referência) não encontrado.")

    btn_alterar_end.scroll_into_view_if_needed()
    btn_alterar_end.click()
    aguardar_rede(page, 5000)
    time.sleep(0.8)
    _emitir_tela(page, controller)

    erro_etapa1 = verificar_alertas_erro_erp(page)
    if erro_etapa1:
        raise RuntimeError(f"Erro ao confirmar Endereço (Etapa 1): {erro_etapa1}")

    # 4. Salvar Etapa 2: Botão azul 'Alterar' no topo direito da página (ao lado do botão preto 'Excluir')
    controller.checkpoint()
    controller.log("  → Salvando Etapa 2 (Alterar Participante no topo direito)...", "info")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.3)

    btn_alterar_topo = None
    btn_excluir = page.locator("button:visible").filter(
        has_text=re.compile(r"^\s*Excluir\s*$", re.IGNORECASE)
    ).first
    if btn_excluir.count():
        irmao = btn_excluir.locator(
            "xpath=ancestor::*[.//button[contains(normalize-space(.), 'Alterar')]][1]"
            "//button[contains(normalize-space(.), 'Alterar')]"
        ).first
        if irmao.count() and irmao.is_visible(timeout=2000):
            btn_alterar_topo = irmao

    if btn_alterar_topo is None:
        # Fallback: botão Alterar mais alto na página (menor Y)
        todos_alterar = page.locator("button:visible").filter(
            has_text=re.compile(r"^\s*Alterar\s*$", re.IGNORECASE)
        )
        melhor_y = 999999
        for i in range(todos_alterar.count()):
            b = todos_alterar.nth(i)
            bb = b.bounding_box()
            if bb and bb["y"] < melhor_y:
                melhor_y = bb["y"]
                btn_alterar_topo = b

    if btn_alterar_topo is None:
        raise RuntimeError("Botão 'Alterar' do topo direito (ao lado de Excluir) não encontrado.")

    btn_alterar_topo.scroll_into_view_if_needed()
    btn_alterar_topo.click()
    aguardar_rede(page, 6000)
    time.sleep(1.0)
    _emitir_tela(page, controller)

    erro_etapa2 = verificar_alertas_erro_erp(page)
    if erro_etapa2:
        raise RuntimeError(f"Erro ao salvar Participante (Etapa 2): {erro_etapa2}")

    controller.log(f"  ✓ Participante {participante.codigo} atualizado definitivamente!", "success")


def atualizar_endereco_participante(page, participante: ParticipantePDF, controller: ExecutionController):
    controller.checkpoint()
    controller.log(
        f"=== Atualizando Endereço: Cód. {participante.codigo} | {participante.nome} ===",
        "info",
    )
    ir_para_consulta_participantes(page, controller)
    pesquisar_por_cnpj_e_abrir_codigo(page, participante, controller)
    abrir_aba_enderecos_e_editar_principal(page, controller)
    preencher_endereco_e_salvar_duas_etapas(page, participante, controller)


def executar_atualizacao_enderecos_erp(
    usuario: str,
    senha: str,
    participantes: list[ParticipantePDF],
    controller: ExecutionController,
    headless: bool = True,
) -> pd.DataFrame:
    controller.start()
    fila = [
        p
        for p in participantes
        if p.selecionado and p.endereco_receita is not None and p.status == "Divergente (Atualizar)"
    ]
    resultados = []
    total = len(fila)
    seguidas = 0
    cancelado = False

    if total == 0:
        controller.log("⚠ Nenhum participante divergente selecionado para atualizar no ERP.", "warning")
        controller.finish(cancelled=False)
        return pd.DataFrame(resultados)

    with sync_playwright() as p:
        # Sempre oculto (headless=True) para exibir apenas no quadro Ao Vivo embutido
        browser = _iniciar_navegador(p, headless=True, log=controller.log)
        context, page = _criar_contexto_e_pagina(browser)

        try:
            controller.progress(0.02, "Realizando login oculto no ERP InfoVia...")
            login(page, usuario, senha, controller)

            for idx, part in enumerate(fila):
                controller.checkpoint()
                controller.progress(
                    idx / total,
                    f"Atualizando {idx + 1} de {total}: Cód. {part.codigo} ({part.nome[:34]})",
                )

                try:
                    atualizar_endereco_participante(page, part, controller)
                    part.status = "Atualizado no ERP"
                    res = {
                        "Código": part.codigo,
                        "Nome": part.nome,
                        "CNPJ": part.documento,
                        "Endereço PDF": part.endereco_pdf.bruto,
                        "Endereço Receita": part.endereco_receita.bruto if part.endereco_receita else "",
                        "Status": "Sucesso",
                        "Detalhes": "Endereço atualizado no ERP InfoVia (Etapas 1 e 2 concluídas)",
                    }
                    resultados.append(res)
                    controller.emit_result_row(res)
                    seguidas = 0

                except ExecutionCancelledError:
                    res = {
                        "Código": part.codigo,
                        "Nome": part.nome,
                        "CNPJ": part.documento,
                        "Endereço PDF": part.endereco_pdf.bruto,
                        "Endereço Receita": part.endereco_receita.bruto if part.endereco_receita else "",
                        "Status": "Cancelado",
                        "Detalhes": "Execução cancelada pelo usuário",
                    }
                    resultados.append(res)
                    controller.emit_result_row(res)
                    raise

                except Exception as e:
                    motivo = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                    controller.log(f"  ❌ Erro no participante {part.codigo}: {motivo}", "error")
                    part.status = "Erro ERP"
                    res = {
                        "Código": part.codigo,
                        "Nome": part.nome,
                        "CNPJ": part.documento,
                        "Endereço PDF": part.endereco_pdf.bruto,
                        "Endereço Receita": part.endereco_receita.bruto if part.endereco_receita else "",
                        "Status": "Erro",
                        "Detalhes": motivo,
                    }
                    resultados.append(res)
                    controller.emit_result_row(res)
                    seguidas += 1

                    try:
                        _emitir_tela(page, controller)
                        nome_print = f"erro_participante_{re.sub(r'[^0-9A-Za-z]+', '_', part.codigo)}.png"
                        page.screenshot(path=str(get_screenshots_dir() / nome_print))
                    except Exception:
                        pass

                    if seguidas >= MAX_ERROS_SEGUIDOS:
                        controller.log(
                            f"⚠ {seguidas} erros seguidos. Atualização de endereços parada por segurança.",
                            "warning",
                        )
                        break

            controller.progress(1.0, "Atualização de endereços concluída!")

        except ExecutionCancelledError:
            cancelado = True
            controller.log("🛑 Atualização no ERP cancelada pelo usuário.", "warning")
        finally:
            try:
                time.sleep(0.5)
                context.close()
                browser.close()
            except Exception:
                pass
            controller.finish(cancelled=cancelado)

    return pd.DataFrame(resultados)
