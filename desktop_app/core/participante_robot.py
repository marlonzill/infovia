import difflib
import re
import time
import unicodedata
import pandas as pd
import requests
from playwright.sync_api import sync_playwright

from config import MAX_ERROS_SEGUIDOS, URL_RAIZ, get_screenshots_dir
from core.address_normalizer import (
    bairros_equivalentes,
    ceps_equivalentes,
    complementos_equivalentes,
    logradouros_equivalentes,
    municipios_equivalentes,
    normalizar_numero_comparacao,
    numeros_equivalentes,
)
from core.erp_selectors import (
    aguardar_rede,
    esta_na_tela_login,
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


def normalizar_maiusculo(texto: str) -> str:
    """Remove acentos e converte para maiúsculo para comparação segura com ERP."""
    bruto = str(texto or "").strip()
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", bruto) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acento).upper().strip()


def _emitir_tela(page, controller: ExecutionController):
    controller.emit_frame(page)


def _verificar_pagina_erro_http(page) -> str | None:
    """Detecta imediatamente páginas de erro HTTP (403/502/503/504) ou sessão expirada."""
    if page is None or page.is_closed():
        return "Guia do navegador fechada"
    try:
        titulo = (page.title() or "").strip().lower()
    except Exception:
        titulo = ""

    try:
        texto = (
            page.evaluate(
                "() => (document.body && document.body.innerText ? document.body.innerText.slice(0, 800) : '')"
            )
            or ""
        ).strip()
    except Exception:
        texto = ""

    texto_low = texto.lower()
    if "403 forbidden" in titulo or "403 forbidden" in texto_low or "http error 403" in texto_low:
        return "HTTP 403 Forbidden (bloqueio/sessão InfoVia)"
    if re.match(r"^\s*403\b", texto_low) and len(texto_low) < 250:
        return "HTTP 403 Forbidden (bloqueio/sessão InfoVia)"
    if any(cod in titulo or cod in texto_low for cod in ("502 bad gateway", "503 service", "504 gateway")):
        return "Erro temporário HTTP 502/503/504 no servidor InfoVia"
    if any(exp in texto_low for exp in ("viewexpiredexception", "sessão expirada", "sessao expirada")):
        return "Sessão expirada (ViewExpired) no InfoVia"
    return None


def _garantir_pagina_saudavel(page):
    err = _verificar_pagina_erro_http(page)
    if err:
        raise RuntimeError(err)


def _pagina_com_erro_ou_travada(page) -> bool:
    if page is None or page.is_closed():
        return True
    if _verificar_pagina_erro_http(page) is not None:
        return True
    return esta_na_tela_login(page)


def _aguardar_primefaces_livre(page, timeout_ms: int = 5000):
    """Aguarda a fila AJAX do PrimeFaces e bloqueios visuais terminarem sem travar em networkidle."""
    time.sleep(0.08)
    limite = time.time() + (timeout_ms / 1000.0)
    while time.time() < limite:
        if _verificar_pagina_erro_http(page) is not None:
            return
        try:
            ocupado = page.evaluate(
                """() => {
                    try {
                        if (window.PrimeFaces && window.PrimeFaces.ajax && window.PrimeFaces.ajax.Queue) {
                            if (typeof window.PrimeFaces.ajax.Queue.isEmpty === 'function' && !window.PrimeFaces.ajax.Queue.isEmpty()) {
                                return true;
                            }
                        }
                        if (window.jQuery && window.jQuery.active > 0) {
                            return true;
                        }
                        const loaders = document.querySelectorAll('.ui-blockui, .layout-ajax-loader, [id*="statusDialog"]');
                        for (const el of loaders) {
                            const st = window.getComputedStyle(el);
                            if (st && st.display !== 'none' && st.visibility !== 'hidden' && el.offsetParent !== null) {
                                return true;
                            }
                        }
                    } catch (e) {}
                    return false;
                }"""
            )
            if not ocupado:
                return
        except Exception:
            return
        time.sleep(0.08)


def _tentar_localizar_input_cnpj_imediato(page):
    """Tenta localizar o campo de filtro 'CNPJ' já visível sem aguardar timeout."""
    lbl = page.locator("label:visible, span:visible, td:visible").filter(
        has_text=re.compile(r"^\s*CNPJ\s*:?\s*$", re.IGNORECASE)
    ).first
    if lbl.count():
        campo = lbl.locator(
            "xpath=following::input[not(@type='hidden') and not(@type='submit') and not(@type='button')][1]"
        ).first
        try:
            if campo.count() and campo.is_visible():
                return campo
        except Exception:
            pass

    campo_id = page.locator("input[id*='cnpj' i]:visible, input[name*='cnpj' i]:visible").first
    try:
        if campo_id.count() and campo_id.is_visible():
            return campo_id
    except Exception:
        pass

    return None


def _aguardar_e_localizar_input_cnpj_filtro(page, timeout_ms: int = 12000):
    """Aguarda o campo de filtro 'CNPJ' ficar visível na tela de Participantes e o retorna."""
    limite = time.time() + (timeout_ms / 1000.0)
    while time.time() < limite:
        _garantir_pagina_saudavel(page)
        if esta_na_tela_login(page):
            raise RuntimeError("Sessão redirecionada para a tela de login.")
        campo = _tentar_localizar_input_cnpj_imediato(page)
        if campo is not None:
            return campo
        time.sleep(0.12)

    _garantir_pagina_saudavel(page)
    raise RuntimeError("Campo de filtro 'CNPJ' não ficou visível na tela de Participantes.")


def _localizar_input_cnpj_filtro(page):
    return _aguardar_e_localizar_input_cnpj_filtro(page, timeout_ms=20000)


def _ja_esta_na_tela_consulta(page) -> bool:
    """
    Verifica se o título 'Participantes' e o campo de filtro CNPJ já estão visíveis
    na área principal da tela (fora do menu lateral).
    """
    if _tentar_localizar_input_cnpj_imediato(page) is None:
        return False

    try:
        titulos = page.locator(
            "h1:visible, h2:visible, h3:visible, h4:visible, "
            ".ui-panel-title:visible, .layout-content span:visible, "
            ".layout-main span:visible, span:visible, div:visible"
        ).filter(has_text=re.compile(r"^\s*Participantes?\s*$", re.IGNORECASE))
        for i in range(min(titulos.count(), 12)):
            el = titulos.nth(i)
            try:
                box = el.bounding_box()
            except Exception:
                continue
            if box and box["x"] > 220:
                return True
    except Exception:
        pass

    return False


def _localizar_link_menu_lateral(page, padrao: re.Pattern):
    links = page.locator(
        ".layout-tabmenu-contents a:visible, .layout-tabmenu-contents span:visible, "
        ".layout-tabmenu-content a:visible, .layout-tabmenu-content span:visible, "
        ".layout-sidebar a:visible, .layout-sidebar span:visible, "
        ".layout-menu a:visible, .layout-menu span:visible, "
        ".layout-menu-wrapper a:visible, .layout-menu-wrapper span:visible, "
        ".ui-menu a:visible, aside a:visible, nav a:visible"
    ).filter(has_text=padrao)
    melhor = None
    melhor_x = 999999
    for i in range(links.count()):
        el = links.nth(i)
        try:
            box = el.bounding_box()
        except Exception:
            continue
        if not box:
            continue
        if box["x"] < 380 and box["x"] < melhor_x:
            melhor_x = box["x"]
            melhor = el
    return melhor


def _localizar_consultar_de_participante(page, link_part):
    """Localiza o link/span 'Consultar' pertencente especificamente ao submenu de 'Participante'."""
    padrao_cons = re.compile(r"^\s*Consultar\s*$", re.IGNORECASE)

    if link_part is not None:
        try:
            dentro_li = link_part.locator("xpath=ancestor::li[1]//a | ancestor::li[1]//span").filter(
                has_text=padrao_cons
            )
            for i in range(dentro_li.count()):
                cand = dentro_li.nth(i)
                if cand.is_visible():
                    return cand
        except Exception:
            pass

        try:
            b_part = link_part.bounding_box()
        except Exception:
            b_part = None

        if b_part:
            todos_cons = page.locator(
                ".layout-tabmenu-contents a:visible, .layout-tabmenu-contents span:visible, "
                ".layout-tabmenu-content a:visible, .layout-tabmenu-content span:visible, "
                ".layout-sidebar a:visible, .layout-sidebar span:visible, "
                ".layout-menu a:visible, .layout-menu span:visible, "
                ".layout-menu-wrapper a:visible, .layout-menu-wrapper span:visible, "
                "aside a:visible, nav a:visible"
            ).filter(has_text=padrao_cons)
            melhor = None
            melhor_dy = 999999
            for i in range(todos_cons.count()):
                cand = todos_cons.nth(i)
                try:
                    b_c = cand.bounding_box()
                except Exception:
                    continue
                if not b_c or b_c["x"] >= 380:
                    continue
                dy = b_c["y"] - b_part["y"]
                if 0 < dy < 180 and dy < melhor_dy:
                    melhor_dy = dy
                    melhor = cand
            if melhor is not None:
                return melhor

    return None


def _aguardar_link_menu_lateral(page, padrao: re.Pattern, timeout_s: float = 1.2):
    limite = time.time() + timeout_s
    while time.time() < limite:
        achado = _localizar_link_menu_lateral(page, padrao)
        if achado is not None:
            return achado
        time.sleep(0.1)
    return _localizar_link_menu_lateral(page, padrao)


def _clicar_elemento_icone_lateral(page, item, controller: ExecutionController, descricao: str) -> bool:
    padrao_part = re.compile(r"^\s*Participantes?\s*$", re.IGNORECASE)
    controller.log(f"  → Menu recolhido: clicando no 2º ícone (Cadastros) via {descricao}...", "info")

    try:
        box = item.bounding_box()
    except Exception:
        box = None

    if box:
        cx = box["x"] + box["width"] / 2
        cy = box["y"] + box["height"] / 2
        try:
            page.mouse.move(cx, cy)
            time.sleep(0.08)
            page.mouse.click(cx, cy)
        except Exception:
            pass
        if _aguardar_link_menu_lateral(page, padrao_part, timeout_s=1.2) is not None:
            _emitir_tela(page, controller)
            return True

    try:
        item.click(force=True, timeout=3000)
    except Exception:
        pass
    if _aguardar_link_menu_lateral(page, padrao_part, timeout_s=1.0) is not None:
        _emitir_tela(page, controller)
        return True

    try:
        item.dispatch_event("click")
    except Exception:
        pass
    achado = _aguardar_link_menu_lateral(page, padrao_part, timeout_s=1.0)
    _emitir_tela(page, controller)
    return achado is not None


def _expandir_cadastros_barcelona(page, controller: ExecutionController) -> bool:
    """
    No layout PrimeFaces Barcelona do InfoVia, a barra fina de ícones à esquerda é
    ul.layout-tabmenu-nav (1º = Início/casinha, 2º = Cadastros).
    Clica no 2º ícone e aguarda 1 segundo para a gaveta lateral ('Cadastros') expandir.
    """
    seletores_segundo_icone = [
        "ul.layout-tabmenu-nav > li:nth-child(2) > a",
        ".layout-tabmenu-nav li:nth-child(2) > a",
        ".layout-tabmenu a:has(.layout-tabmenu-tooltip-text:text-matches('Cadastros', 'i'))",
        ".layout-tabmenu-nav a[title*='Cadastro' i]",
    ]

    for sel in seletores_segundo_icone:
        item = page.locator(sel).first
        try:
            if item.count() and item.is_visible():
                if _clicar_elemento_icone_lateral(page, item, controller, f"seletor '{sel}'"):
                    return True
        except Exception:
            continue

    # Fallback geométrico imune a classes CSS: 2º ícone visível na faixa fina esquerda (abaixo do logo azul)
    candidatos = page.locator("a:visible, button:visible")
    icones_barra = []
    for i in range(candidatos.count()):
        el = candidatos.nth(i)
        try:
            cls = (el.get_attribute("class") or "").lower()
            if "logo" in cls:
                continue
            box = el.bounding_box()
        except Exception:
            continue
        if not box:
            continue
        if box["x"] < 65 and box["y"] >= 45 and 14 <= box["width"] <= 70 and 14 <= box["height"] <= 60:
            icones_barra.append((round(box["y"]), round(box["x"]), i))

    icones_barra.sort()
    unicos = []
    for y, x, idx in icones_barra:
        if not unicos or abs(y - unicos[-1][0]) > 12:
            unicos.append((y, x, idx))

    if len(unicos) >= 2:
        item = candidatos.nth(unicos[1][2])
        if _clicar_elemento_icone_lateral(page, item, controller, "barra lateral esquerda (2º ícone)"):
            return True

    return False


def _plano_b_busca_global(page, controller: ExecutionController):
    """
    Plano B: se estiver na tela inicial, tenta clicar no card 'Consulta Participante';
    senão, utiliza a barra de busca global no topo (input[placeholder*='Busque']),
    digita 'Consulta Participante' e clica no resultado correspondente.
    """
    padrao_res = re.compile(r"Consulta\s+Participante", re.IGNORECASE)

    # Verifica primeiro se há um card 'Consulta Participante' visível no painel central (ex: tela inicial)
    cards = page.locator("a:visible, button:visible, div:visible, span:visible").filter(has_text=padrao_res)
    for i in range(min(cards.count(), 8)):
        c = cards.nth(i)
        try:
            box = c.bounding_box()
        except Exception:
            continue
        if box and box["x"] > 80 and box["y"] > 60 and box["width"] >= 80:
            controller.log("  → Plano B: clicando no card 'Consulta Participante' na tela...", "info")
            c.scroll_into_view_if_needed()
            try:
                c.click(force=True, timeout=4000)
            except Exception:
                c.dispatch_event("click")
            _aguardar_primefaces_livre(page, 4000)
            time.sleep(0.25)
            _emitir_tela(page, controller)
            if _tentar_localizar_input_cnpj_imediato(page) is not None:
                return
            break

    _garantir_pagina_saudavel(page)
    controller.log("  → Plano B: pesquisando 'Consulta Participante' na busca global do topo...", "info")
    campo_busca = page.locator(
        "input[placeholder*='Busque' i]:visible, "
        "input[placeholder*='Pesquis' i]:visible, "
        "input[placeholder*='Procur' i]:visible"
    ).first
    campo_busca.wait_for(state="visible", timeout=2000)
    campo_busca.scroll_into_view_if_needed()
    campo_busca.click(force=True)
    campo_busca.press("Control+A")
    campo_busca.press("Backspace")
    campo_busca.fill("")
    campo_busca.press_sequentially("Consulta Participante", delay=20)
    _aguardar_primefaces_livre(page, 3000)
    time.sleep(0.35)
    _emitir_tela(page, controller)

    resultado = page.locator(
        ".ui-autocomplete-panel:visible .ui-autocomplete-item, "
        "ul.ui-autocomplete-items:visible li, "
        ".topbar-search-results a:visible, .search-results a:visible, "
        "ul:visible li a:visible, div[role='option']:visible, a:visible, span:visible"
    ).filter(has_text=padrao_res).first

    if resultado.count() and resultado.is_visible(timeout=2500):
        resultado.scroll_into_view_if_needed()
        try:
            resultado.click(force=True, timeout=4000)
        except Exception:
            resultado.dispatch_event("click")
    else:
        campo_busca.press("Enter")

    _aguardar_primefaces_livre(page, 5000)
    time.sleep(0.25)
    _emitir_tela(page, controller)
    _aguardar_e_localizar_input_cnpj_filtro(page, timeout_ms=10000)
    _emitir_tela(page, controller)


def retornar_para_consulta_participantes(page, controller: ExecutionController):
    """
    Retorna para a tela de Consulta de Participantes seguindo as regras do PrimeFaces Barcelona:
      1. Se o título 'Participantes' e o campo CNPJ já estiverem visíveis, não toca no menu
         (apenas limpa o campo CNPJ e segue direto).
      2. Se 'Participante' não estiver visível, clica em ul.layout-menu > li:nth-child(2) > a
         (force=True / dispatch_event) e aguarda 1s, depois clica em 'Participante' e 'Consultar'.
      3. Plano B: caso o campo CNPJ ainda não apareça, usa a barra de busca global no topo.
    """
    controller.checkpoint()
    _garantir_pagina_saudavel(page)

    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    time.sleep(0.15)

    # 1. Verifica primeiro se já está na tela de consulta de Participantes
    if _ja_esta_na_tela_consulta(page):
        controller.log("→ Tela de Consulta de Participantes já visível. Limpando filtro CNPJ...", "info")
        campo_cnpj = _tentar_localizar_input_cnpj_imediato(page)
        if campo_cnpj is not None:
            campo_cnpj.scroll_into_view_if_needed()
            campo_cnpj.click()
            campo_cnpj.press("Control+A")
            campo_cnpj.press("Backspace")
            campo_cnpj.fill("")
        _emitir_tela(page, controller)
        return

    controller.log("→ Navegando para Consulta de Participantes pelo menu lateral...", "info")
    _emitir_tela(page, controller)

    padrao_part = re.compile(r"^\s*Participantes?\s*$", re.IGNORECASE)

    try:
        link_part = _localizar_link_menu_lateral(page, padrao_part)
        link_cons = _localizar_consultar_de_participante(page, link_part)

        # Se 'Consultar' dentro de Participante já está visível, clica direto nele
        if link_cons is not None:
            controller.log("  → Item 'Consultar' (Participante) já visível. Clicando...", "info")
            link_cons.scroll_into_view_if_needed()
            link_cons.click(force=True, timeout=4000)
            _aguardar_primefaces_livre(page, 4000)
            _emitir_tela(page, controller)
            _aguardar_e_localizar_input_cnpj_filtro(page, timeout_ms=10000)
            _emitir_tela(page, controller)
            return

        # 2. Se 'Participante' não está visível, abre o 2º item (Cadastros) do layout Barcelona
        if link_part is None:
            _expandir_cadastros_barcelona(page, controller)
            link_part = _localizar_link_menu_lateral(page, padrao_part)

        if link_part is None:
            raise RuntimeError("Item 'Participante' não ficou visível após clicar no 2º item do menu.")

        # 3. Clica em 'Participante' para abrir o submenu (com retentativa rápida se fechou/falhou)
        link_cons = _localizar_consultar_de_participante(page, link_part)
        if link_cons is None:
            controller.log("  → Clicando em 'Participante' no menu lateral...", "info")
            for tentativa_sub in (1, 2):
                link_part.scroll_into_view_if_needed()
                try:
                    link_part.click(force=True, timeout=4000)
                except Exception:
                    link_part.dispatch_event("click")
                limite_sub = time.time() + 1.4
                while time.time() < limite_sub:
                    link_cons = _localizar_consultar_de_participante(page, link_part)
                    if link_cons is not None:
                        break
                    time.sleep(0.1)
                if link_cons is not None:
                    break
                if tentativa_sub == 1:
                    time.sleep(0.15)
            _emitir_tela(page, controller)

        if link_cons is None:
            raise RuntimeError("Submenu 'Consultar' não apareceu abaixo de 'Participante'.")

        # 4. Clica em 'Consultar' e aguarda o campo CNPJ aparecer
        controller.log("  → Clicando em 'Consultar'...", "info")
        link_cons.scroll_into_view_if_needed()
        try:
            link_cons.click(force=True, timeout=4000)
        except Exception:
            link_cons.dispatch_event("click")
        _aguardar_primefaces_livre(page, 4000)
        _emitir_tela(page, controller)
        _aguardar_e_localizar_input_cnpj_filtro(page, timeout_ms=10000)
        _emitir_tela(page, controller)

    except ExecutionCancelledError:
        raise
    except Exception as menu_err:
        _garantir_pagina_saudavel(page)
        controller.log(f"  ⚠ Menu lateral não abriu a consulta ({menu_err}). Tentando Plano B...", "warning")
        _plano_b_busca_global(page, controller)


def ir_para_consulta_participantes(page, controller: ExecutionController):
    retornar_para_consulta_participantes(page, controller)


def _clicar_lapis_editar_linha(linha, tabela_container=None):
    """Localiza e clica no ícone de lápis azul da coluna Editar dentro de uma linha."""
    seletores_clicaveis = (
        "a:visible, button:visible, span[role='button']:visible, "
        "i[class*='pencil']:visible, span[class*='pencil']:visible, "
        "i[class*='edit']:visible, svg:visible, img:visible"
    )
    if tabela_container is not None:
        try:
            ths = tabela_container.locator("thead th:visible")
            for idx in range(ths.count()):
                if re.search(r"\bEditar\b", ths.nth(idx).inner_text() or "", re.IGNORECASE):
                    celula = linha.locator("td").nth(idx)
                    btn = celula.locator(seletores_clicaveis).first
                    if btn.count():
                        btn.scroll_into_view_if_needed()
                        btn.wait_for(state="visible", timeout=4000)
                        btn.click(timeout=5000)
                        return
        except Exception:
            pass

    seletores_lapis = (
        "a[title*='Editar' i]:visible, button[title*='Editar' i]:visible, "
        "a:visible:has(.pi-pencil), button:visible:has(.pi-pencil), "
        "a:visible:has(.fa-pencil), button:visible:has(.fa-pencil), "
        "a:visible:has(.fa-edit), button:visible:has(.fa-edit), "
        "a:visible:has(.ui-icon-pencil), button:visible:has(.ui-icon-pencil), "
        "a:visible:has(i[class*='pencil']), button:visible:has(i[class*='pencil']), "
        "a:visible:has(span[class*='pencil']), button:visible:has(span[class*='pencil']), "
        "i[class*='pencil']:visible, span[class*='pencil']:visible"
    )
    btn_lapis = linha.locator(seletores_lapis).first
    if btn_lapis.count():
        btn_lapis.scroll_into_view_if_needed()
        btn_lapis.wait_for(state="visible", timeout=4000)
        btn_lapis.click(timeout=5000)
        return

    botoes = linha.locator("td a:visible, td button:visible, td span[role='button']:visible")
    total = botoes.count()
    for i in range(total):
        b = botoes.nth(i)
        classes = (b.get_attribute("class") or "") + " " + (b.get_attribute("title") or "")
        if "trash" not in classes.lower() and "excluir" not in classes.lower():
            b.scroll_into_view_if_needed()
            b.wait_for(state="visible", timeout=4000)
            b.click(timeout=5000)
            return

    # Fallback para penúltima célula (padrão Editar | Excluir)
    try:
        tds = linha.locator("td")
        if tds.count() >= 2:
            penultima = tds.nth(tds.count() - 2)
            cand = penultima.locator("a, button, i, span, svg, img").first
            if cand.count():
                cand.scroll_into_view_if_needed()
                cand.click(force=True, timeout=4000)
                return
    except Exception:
        pass

    raise RuntimeError("Ícone de lápis azul (Editar) não encontrado na linha.")


def _localizar_linha_participante_por_codigo(page, cod_alvo: str):
    tabela = page.locator(".ui-datatable:visible, table:has(tbody.ui-datatable-data):visible").first
    linhas = tabela.locator("tbody.ui-datatable-data tr:visible")
    linhas.first.wait_for(state="visible", timeout=12000)

    total = linhas.count()
    for i in range(total):
        linha = linhas.nth(i)
        texto_linha = normalizar_texto(linha.inner_text())
        if "nenhum registro" in texto_linha:
            continue
        primeira_col = limpar_codigo(linha.locator("td").first.inner_text().strip())
        if primeira_col == cod_alvo:
            return tabela, linha, total
    return tabela, None, total


def _edicao_participante_aberta(page) -> bool:
    indicador = page.locator(
        "h1:visible, h2:visible, h3:visible, span:visible, div:visible, a:visible, "
        ".ui-panel-title:visible, .ui-accordion-header:visible, .ui-tabs-nav a:visible, [role='tab']:visible"
    ).filter(
        has_text=re.compile(r"Altera[çc][ãa]o\s+de\s+Participante|^\s*Endere[çc]os?\s*$", re.IGNORECASE)
    ).first
    try:
        return bool(indicador.count() and indicador.is_visible())
    except Exception:
        return False


def pesquisar_por_cnpj_e_abrir_codigo(page, participante: ParticipantePDF, controller: ExecutionController):
    controller.checkpoint()
    _garantir_pagina_saudavel(page)

    cnpj_fmt = formatar_cnpj_pontuado(participante.documento_limpo or participante.documento)
    cod_alvo = limpar_codigo(participante.codigo)
    controller.log(f"  → Pesquisando CNPJ {cnpj_fmt} (código alvo: {cod_alvo})...", "info")

    campo_cnpj = _localizar_input_cnpj_filtro(page)
    campo_cnpj.scroll_into_view_if_needed()
    campo_cnpj.click()
    campo_cnpj.press("Control+A")
    campo_cnpj.press("Backspace")
    campo_cnpj.fill("")
    campo_cnpj.press_sequentially(cnpj_fmt, delay=15)
    campo_cnpj.press("Tab")
    time.sleep(0.1)
    _emitir_tela(page, controller)

    btn_consultar = page.get_by_role("button", name=re.compile(r"^\s*Consultar\s*$", re.IGNORECASE)).first
    btn_consultar.wait_for(state="visible", timeout=8000)
    btn_consultar.click()
    _aguardar_primefaces_livre(page, 6000)
    _garantir_pagina_saudavel(page)
    time.sleep(0.15)
    _emitir_tela(page, controller)

    tabela, linha_alvo, total = _localizar_linha_participante_por_codigo(page, cod_alvo)
    if linha_alvo is None:
        _garantir_pagina_saudavel(page)
        raise RuntimeError(
            f"Participante código '{cod_alvo}' não encontrado para o CNPJ {cnpj_fmt} ({total} linha(s) retornada(s))."
        )

    controller.log(f"  → Código {cod_alvo} localizado na tabela. Abrindo edição...", "info")
    _clicar_lapis_editar_linha(linha_alvo, tabela)

    reclicou = False
    limite = time.time() + 12.0
    inicio = time.time()
    while time.time() < limite:
        controller.checkpoint()
        _garantir_pagina_saudavel(page)
        if esta_na_tela_login(page):
            raise RuntimeError("Sessão expirada ao abrir edição do participante.")
        if _edicao_participante_aberta(page):
            _aguardar_primefaces_livre(page, 2500)
            _emitir_tela(page, controller)
            return

        # Se após ~3.0s ainda estiver na tela de consulta, o clique no lápis foi engolido pelo AJAX
        if not reclicou and (time.time() - inicio) >= 3.0 and _ja_esta_na_tela_consulta(page):
            reclicou = True
            _aguardar_primefaces_livre(page, 2500)
            if _edicao_participante_aberta(page):
                break
            controller.log("  ↻ Clique no lápis não abriu a edição ainda; clicando novamente...", "info")
            tabela2, linha2, _ = _localizar_linha_participante_por_codigo(page, cod_alvo)
            if linha2 is not None:
                _clicar_lapis_editar_linha(linha2, tabela2)
        time.sleep(0.2)

    _garantir_pagina_saudavel(page)
    if not _edicao_participante_aberta(page):
        raise RuntimeError(f"Tela de edição do participante {cod_alvo} não abriu após clicar no lápis.")
    _emitir_tela(page, controller)


def _botao_acao_endereco_visivel(page, texto_btn: str) -> bool:
    escopo = _container_enderecos(page)
    lbl_ref = escopo.locator("label:visible, span:visible").filter(
        has_text=re.compile(r"^\s*Refer[êe]ncia\s*:?\s*$", re.IGNORECASE)
    ).first
    try:
        if lbl_ref.count() and lbl_ref.is_visible():
            bb_ref = lbl_ref.bounding_box()
            candidato = lbl_ref.locator(
                f"xpath=following::button[contains(normalize-space(.), '{texto_btn}')][1]"
            ).first
            if candidato.count() and candidato.is_visible():
                bb_btn = candidato.bounding_box()
                if bb_ref and bb_btn and bb_btn["y"] >= bb_ref["y"] - 25:
                    return True
    except Exception:
        pass

    if escopo is not page:
        try:
            btns = escopo.locator("button:visible").filter(
                has_text=re.compile(rf"^\s*{re.escape(texto_btn)}\s*$", re.IGNORECASE)
            )
            if btns.count() and btns.last.is_visible():
                return True
        except Exception:
            pass
    return False


def _botao_alterar_endereco_visivel(page) -> bool:
    """
    Confirma se o formulário da seção Endereços já saiu de 'Inserir' e carregou
    os dados da linha selecionada com o botão 'Alterar' abaixo de 'Referência'.
    """
    return _botao_acao_endereco_visivel(page, "Alterar")


def _aguardar_modo_alterar_endereco(page, timeout_s: float = 5.0) -> bool:
    limite = time.time() + timeout_s
    while time.time() < limite:
        _garantir_pagina_saudavel(page)
        if _botao_alterar_endereco_visivel(page):
            return True
        time.sleep(0.15)
    return _botao_alterar_endereco_visivel(page)


def _selecionar_linha_principal_enderecos(page):
    tabela_end = page.locator(
        ".ui-accordion-content:visible .ui-datatable:visible, "
        ".ui-tabs-panel:visible .ui-datatable:visible, "
        ".ui-datatable:visible:has-text('Tipo Endere'), "
        "table:visible:has-text('Tipo Endere')"
    ).first
    tabela_end.wait_for(state="visible", timeout=12000)
    tabela_end.scroll_into_view_if_needed()

    linhas_end = tabela_end.locator("tbody.ui-datatable-data tr:visible, tbody tr:visible")
    linhas_end.first.wait_for(state="visible", timeout=12000)

    linha_principal = None
    primeira_valida = None
    for i in range(linhas_end.count()):
        cand = linhas_end.nth(i)
        cls = (cand.get_attribute("class") or "").lower()
        txt = normalizar_texto(cand.inner_text())
        if "ui-datatable-empty-message" in cls or "nenhum registro" in txt:
            continue
        if primeira_valida is None:
            primeira_valida = cand
        if "principal" in txt:
            linha_principal = cand
            break

    if linha_principal is None:
        linha_principal = primeira_valida
    return tabela_end, linha_principal, (linha_principal is None)


def abrir_aba_enderecos_e_editar_principal(page, controller: ExecutionController) -> str:
    controller.checkpoint()
    _garantir_pagina_saudavel(page)
    controller.log("  → Expandindo seção 'Endereços'...", "info")

    cabecalho = page.locator(
        ".ui-accordion-header:visible, .ui-tabs-nav a:visible, [role='tab']:visible, h3:visible"
    ).filter(has_text=re.compile(r"^\s*Endere[çc]os?\s*$", re.IGNORECASE)).first
    cabecalho.wait_for(state="visible", timeout=12000)
    cabecalho.scroll_into_view_if_needed()

    aria_exp = (cabecalho.get_attribute("aria-expanded") or "").lower()
    classes = (cabecalho.get_attribute("class") or "").lower()
    precisa_clicar = (
        aria_exp == "false"
        or ("ui-accordion-header" in classes and "ui-state-active" not in classes)
        or "ui-tabs" in classes
        or cabecalho.evaluate("el => el.tagName === 'A'")
    )
    if precisa_clicar:
        cabecalho.click()
        _aguardar_primefaces_livre(page, 4000)
        time.sleep(0.2)

    # Verifica se a tabela interna realmente apareceu; se não, tenta clicar mais uma vez
    tabela_probe = page.locator(
        ".ui-accordion-content:visible .ui-datatable:visible, "
        ".ui-tabs-panel:visible .ui-datatable:visible, "
        ".ui-datatable:visible:has-text('Tipo Endere'), "
        "table:visible:has-text('Tipo Endere')"
    ).first
    try:
        tabela_probe.wait_for(state="visible", timeout=3500)
    except Exception:
        _garantir_pagina_saudavel(page)
        try:
            cabecalho.click(force=True)
            _aguardar_primefaces_livre(page, 4000)
            time.sleep(0.25)
        except Exception:
            pass

    _emitir_tela(page, controller)
    tabela_end, linha_principal, tabela_vazia = _selecionar_linha_principal_enderecos(page)

    if tabela_vazia:
        time.sleep(0.35)
        tabela_end, linha_principal, tabela_vazia = _selecionar_linha_principal_enderecos(page)

    if tabela_vazia:
        if _botao_acao_endereco_visivel(page, "Inserir"):
            controller.log(
                "  ℹ Participante sem endereço na tabela interna — cadastrando como 'Principal' (Inserir)...",
                "info",
            )
            _emitir_tela(page, controller)
            return "inserir"
        raise RuntimeError("Participante sem endereço editável na tabela interna.")

    controller.log("  → Clicando no lápis Editar do endereço na tabela interna...", "info")
    _clicar_lapis_editar_linha(linha_principal, tabela_end)
    _aguardar_primefaces_livre(page, 5000)

    # Garante que o formulário de Endereço saiu do modo 'Inserir' para o modo 'Alterar' (dados carregados)
    if not _aguardar_modo_alterar_endereco(page, timeout_s=4.0):
        controller.log(
            "  ↻ Formulário de Endereços ainda em 'Inserir'; clicando novamente no lápis Editar...",
            "info",
        )
        tabela_end2, linha_principal2, tabela_vazia2 = _selecionar_linha_principal_enderecos(page)
        if not tabela_vazia2 and linha_principal2 is not None:
            _clicar_lapis_editar_linha(linha_principal2, tabela_end2)
            _aguardar_primefaces_livre(page, 5000)
        if not _aguardar_modo_alterar_endereco(page, timeout_s=7.0):
            _garantir_pagina_saudavel(page)
            raise RuntimeError(
                "Formulário da seção Endereços não carregou os dados da linha (permaneceu em 'Inserir')."
            )

    _aguardar_primefaces_livre(page, 2000)
    time.sleep(0.15)
    _emitir_tela(page, controller)
    return "alterar"


def _container_enderecos(page):
    painel = page.locator(
        ".ui-accordion-content:visible:has-text('Referência'), "
        ".ui-tabs-panel:visible:has-text('Referência')"
    ).first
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
            try:
                if campo.count() and campo.is_visible():
                    return campo
            except Exception:
                continue
    return None


def _preencher_texto_campo(escopo, rotulos: list[str], valor: str, delay: int = 0, tab_apos: bool = False):
    campo = _campo_por_rotulo_no_escopo(escopo, rotulos)
    if campo is None:
        raise RuntimeError(f"Campo {rotulos[0]} não encontrado na seção Endereços.")
    campo.scroll_into_view_if_needed()
    campo.click()
    campo.press("Control+A")
    campo.press("Backspace")
    campo.fill("")
    if tem_valor(valor):
        texto = str(valor).strip()
        if delay > 0:
            campo.press_sequentially(texto, delay=delay)
        else:
            campo.fill(texto)
            try:
                campo.dispatch_event("change")
            except Exception:
                pass
    if tab_apos:
        campo.press("Tab")
    time.sleep(0.05)
    return campo


_CACHE_MUNICIPIOS_IBGE: dict[str, str] = {}

_ACENTOS_PALAVRAS_MUNICIPIO: dict[str, str] = {
    "SAO": "São",
    "JOAO": "João",
    "BARAO": "Barão",
    "CONCEICAO": "Conceição",
    "RIBEIRAO": "Ribeirão",
    "CAPITAO": "Capitão",
    "TUBARAO": "Tubarão",
    "MARANHAO": "Maranhão",
    "SERTAO": "Sertão",
    "ESTACAO": "Estação",
    "UNIAO": "União",
    "SEBASTIAO": "Sebastião",
    "CRISTOVAO": "Cristóvão",
    "SIMAO": "Simão",
    "JOSE": "José",
    "ANTONIO": "Antônio",
    "ANDRE": "André",
    "INES": "Inês",
    "GUAPORE": "Guaporé",
    "CHAPECO": "Chapecó",
    "FLORIANOPOLIS": "Florianópolis",
    "BRASILIA": "Brasília",
    "GOIANIA": "Goiânia",
    "BELEM": "Belém",
    "NITEROI": "Niterói",
    "VITORIA": "Vitória",
    "GLORIA": "Glória",
    "PARAISO": "Paraíso",
    "IGUACU": "Iguaçu",
    "CACAPAVA": "Caçapava",
    "JULIO": "Júlio",
    "GETULIO": "Getúlio",
    "MARIO": "Mário",
    "AGUAS": "Águas",
    "AGUA": "Água",
    "NAZARE": "Nazaré",
    "NEROPOLIS": "Nerópolis",
    "IBIRUBA": "Ibirubá",
    "CUIABA": "Cuiabá",
    "MACAPA": "Macapá",
    "MACEIO": "Maceió",
    "GRAVATAI": "Gravataí",
    "GUAIBA": "Guaíba",
    "BAGE": "Bagé",
    "ITAJAI": "Itajaí",
    "JARAGUA": "Jaraguá",
    "TAUBATE": "Taubaté",
    "RONDONOPOLIS": "Rondonópolis",
    "VARZEA": "Várzea",
    "UBERLANDIA": "Uberlândia",
    "MARINGA": "Maringá",
    "CAMACARI": "Camaçari",
    "JUNDIAI": "Jundiaí",
    "MARILIA": "Marília",
    "TUPA": "Tupã",
    "ARACATUBA": "Araçatuba",
    "SUMARE": "Sumaré",
    "VIAMAO": "Viamão",
    "TRAMANDAI": "Tramandaí",
    "CAPAO": "Capão",
    "OSORIO": "Osório",
    "VERANOPOLIS": "Veranópolis",
    "GONCALVES": "Gonçalves",
    "CORREA": "Corrêa",
    "IJUI": "Ijuí",
    "ANGELO": "Ângelo",
}


def _restaurar_acentos_municipio(municipio: str) -> str:
    palavras = re.split(r"\s+", normalizar_maiusculo(municipio))
    preps = {"DE", "DA", "DO", "DOS", "DAS", "E"}
    saida = []
    for idx, p in enumerate(palavras):
        if not p:
            continue
        if p in _ACENTOS_PALAVRAS_MUNICIPIO:
            saida.append(_ACENTOS_PALAVRAS_MUNICIPIO[p])
        elif idx > 0 and p in preps:
            saida.append(p.lower())
        else:
            saida.append(p.capitalize())
    return " ".join(saida)


def _obter_nome_municipio_ibge(codigo_ibge: str, municipio_fallback: str) -> str:
    ibge = re.sub(r"\D", "", str(codigo_ibge or ""))
    if len(ibge) == 7:
        if ibge in _CACHE_MUNICIPIOS_IBGE:
            return _CACHE_MUNICIPIOS_IBGE[ibge]
        try:
            resp = requests.get(
                f"https://servicodados.ibge.gov.br/api/v1/localidades/municipios/{ibge}",
                timeout=5,
            )
            if resp.status_code == 200:
                dados = resp.json()
                nome = str(dados.get("nome") or "").strip()
                if nome:
                    _CACHE_MUNICIPIOS_IBGE[ibge] = nome
                    return nome
        except Exception:
            pass
    return _restaurar_acentos_municipio(municipio_fallback)


def _termos_busca_cidade(municipio: str, codigo_ibge: str = "") -> list[str]:
    """
    Monta termos de busca para o autocomplete de Cidade* no InfoVia (priorizando o nome
    oficial acentuado via IBGE, pois o ERP diferencia 'São' de 'SAO' e faz busca por prefixo):
      1. Nome oficial IBGE com acentuação (ex: 'São Paulo', 'São Leopoldo')
      2. Restauração local de acentos (ex: 'São Paulo')
      3. Nome sem acento (ex: 'PASSO FUNDO')
      4. Código IBGE (ex: '3550308')
      5. Maior palavra não-genérica (ex: 'COTEGIPE', 'LEOPOLDO')
      6. Prefixo com e sem acento
    """
    termos: list[str] = []

    def add(t: str):
        t = str(t or "").strip()
        if len(t) >= 3 and t not in termos:
            termos.append(t)

    nome_ibge = _obter_nome_municipio_ibge(codigo_ibge, municipio)
    add(nome_ibge)
    add(_restaurar_acentos_municipio(municipio))

    mun_upper = normalizar_maiusculo(municipio)
    add(mun_upper)

    ibge = re.sub(r"\D", "", str(codigo_ibge or ""))
    if len(ibge) >= 6:
        add(ibge)

    stopwords = {"DE", "DA", "DO", "DOS", "DAS", "E", "SAO", "SANTA", "SANTO"}
    palavras = [p for p in re.split(r"\s+", mun_upper) if len(p) >= 4 and p not in stopwords]
    if not palavras:
        palavras = [p for p in re.split(r"\s+", mun_upper) if len(p) >= 4]
    if palavras:
        add(max(palavras, key=len))

    if nome_ibge:
        palavras_ac = [p for p in nome_ibge.split() if len(p) >= 3]
        if len(palavras_ac) >= 2:
            add(f"{palavras_ac[0]} {palavras_ac[1][:3]}")

    return termos


def _digitar_termo_autocomplete(campo, termo: str):
    campo.scroll_into_view_if_needed()
    campo.click()
    campo.press("Control+A")
    campo.press("Backspace")
    time.sleep(0.15)
    campo.fill("")
    campo.press_sequentially(termo, delay=35)
    try:
        atual = (campo.input_value() or "").strip()
    except Exception:
        atual = ""
    if atual != termo:
        campo.fill(termo)
        try:
            campo.dispatch_event("input")
        except Exception:
            pass
    try:
        campo.dispatch_event("keyup")
    except Exception:
        pass


def _preencher_cidade_autocomplete(
    page,
    escopo,
    municipio: str,
    uf: str,
    codigo_ibge: str,
    controller: ExecutionController,
):
    """
    Preenche o campo Cidade* que usa PrimeFaces Autocomplete com código IBGE
    (ex: 'São Paulo - SP - 3550308'), normalizando acentos e maiúsculas
    para comparar contra os dados da Receita Federal.
    """
    campo = _campo_por_rotulo_no_escopo(escopo, ["Cidade", "Município", "Municipio"])
    if campo is None:
        raise RuntimeError("Campo 'Cidade*' não encontrado na seção Endereços.")

    mun_norm = normalizar_maiusculo(municipio)
    uf_norm = normalizar_maiusculo(uf)
    ibge_limpo = re.sub(r"\D", "", str(codigo_ibge or ""))
    alvo_completo = f"{mun_norm} - {uf_norm}" if uf_norm else mun_norm

    painel = page.locator(
        ".ui-autocomplete-panel:visible .ui-autocomplete-item, "
        "ul.ui-autocomplete-items:visible li"
    )

    for termo in _termos_busca_cidade(municipio, codigo_ibge):
        controller.checkpoint()
        _garantir_pagina_saudavel(page)
        controller.log(f"  → Buscando Cidade* no autocomplete: '{termo}'", "info")
        _digitar_termo_autocomplete(campo, termo)
        _aguardar_primefaces_livre(page, 4500)
        _garantir_pagina_saudavel(page)
        time.sleep(0.55)
        _emitir_tela(page, controller)

        painel_visivel = False
        try:
            painel.first.wait_for(state="visible", timeout=3500)
            painel_visivel = True
        except Exception:
            _garantir_pagina_saudavel(page)
            if len(termo) >= 4:
                try:
                    campo.click()
                    campo.press("Backspace")
                    time.sleep(0.12)
                    campo.press_sequentially(termo[-1], delay=60)
                    _aguardar_primefaces_livre(page, 3500)
                    painel.first.wait_for(state="visible", timeout=2500)
                    painel_visivel = True
                except Exception:
                    painel_visivel = False

        if not painel_visivel:
            continue

        textos = painel.all_inner_texts()
        escolhido = None
        melhor_score = -1.0

        for i, txt in enumerate(textos):
            t_norm = normalizar_maiusculo(txt)

            # 1. Correspondência exata pelo código IBGE
            if ibge_limpo and re.search(rf"(?<!\d){re.escape(ibge_limpo)}(?!\d)", t_norm):
                escolhido = i
                melhor_score = 1.0
                break

            # Se a opção traz um código IBGE de 7 dígitos diferente do oficial, descarta na hora
            m_ibge_op = re.search(r"-\s*(\d{7})\b", t_norm)
            if ibge_limpo and len(ibge_limpo) == 7 and m_ibge_op and m_ibge_op.group(1) != ibge_limpo:
                continue

            # 2. Correspondência exata de 'MUNICIPIO - UF' normalizado (sem acento, maiúsculo)
            tem_mun_uf = bool(
                alvo_completo
                and re.search(rf"(?<![A-Z0-9]){re.escape(alvo_completo)}(?![A-Z0-9])", t_norm)
            )
            if tem_mun_uf:
                escolhido = i
                melhor_score = 1.0
                break

            # 3. Compara apenas o nome do município (com verificação de UF para não trocar de cidade)
            partes_op = [p.strip() for p in t_norm.split(" - ") if p.strip()]
            mun_op = partes_op[0] if partes_op else t_norm
            uf_op = partes_op[1] if len(partes_op) >= 2 and len(partes_op[1]) == 2 else ""
            if uf_norm and uf_op and uf_op != uf_norm:
                continue

            score = difflib.SequenceMatcher(None, mun_norm, mun_op).ratio()
            if score > melhor_score:
                melhor_score = score
                escolhido = i

        if escolhido is not None and melhor_score >= 0.85:
            selecionada = textos[escolhido].strip()
            controller.log(f"    Cidade selecionada: {selecionada}", "info")
            painel.nth(escolhido).click()
            _aguardar_primefaces_livre(page, 3000)
            time.sleep(0.4)
            _emitir_tela(page, controller)
            return

    _garantir_pagina_saudavel(page)
    raise RuntimeError(f"Cidade '{municipio} - {uf}' (IBGE {ibge_limpo or 'N/A'}) não encontrada no autocomplete.")


def _ler_valor_campo(escopo, rotulos: list[str]) -> str:
    campo = _campo_por_rotulo_no_escopo(escopo, rotulos)
    if campo is None:
        return ""
    try:
        return (campo.input_value() or "").strip()
    except Exception:
        return ""


def _norm_texto_campo(valor: str) -> str:
    sem_acento = normalizar_maiusculo(valor)
    limpo = re.sub(r"[^A-Z0-9\s]", " ", sem_acento)
    return re.sub(r"\s+", " ", limpo).strip()


def _norm_numero_campo(valor: str) -> str:
    return normalizar_numero_comparacao(valor).upper()


def _norm_cep_campo(valor: str) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _cidade_tela_confere(
    cidade_tela: str,
    municipio_rec: str,
    uf_rec: str,
    codigo_ibge: str = "",
) -> bool:
    tela_norm = normalizar_maiusculo(cidade_tela)
    if not tela_norm:
        return False

    uf_norm = normalizar_maiusculo(uf_rec)
    ibge_limpo = re.sub(r"\D", "", str(codigo_ibge or ""))
    if ibge_limpo and len(ibge_limpo) >= 6:
        if re.search(rf"(?<!\d){re.escape(ibge_limpo)}(?!\d)", tela_norm):
            if not uf_norm or re.search(rf"(?:^|\s|-)({re.escape(uf_norm)})(?:\s|-|$)", tela_norm):
                return True

    partes = [p.strip() for p in tela_norm.split(" - ") if p.strip()]
    mun_tela = partes[0] if partes else tela_norm
    uf_tela = partes[1] if len(partes) >= 2 and len(partes[1]) == 2 else ""

    if municipios_equivalentes(mun_tela, municipio_rec):
        if not uf_norm or not uf_tela or uf_tela == uf_norm:
            return True

    return False


def preencher_endereco_e_salvar_duas_etapas(
    page, participante: ParticipantePDF, controller: ExecutionController, modo_acao: str = "alterar"
) -> str:
    controller.checkpoint()
    rec = participante.endereco_receita
    if rec is None:
        raise ValueError("Participante sem endereço consultado da Receita.")

    escopo = _container_enderecos(page)
    houve_alteracao = modo_acao == "inserir"

    # 1. Lê o estado atual de todos os campos na tela
    cep_tela = _ler_valor_campo(escopo, ["CEP"])
    cep_fmt = formatar_cep(rec.cep)

    # 2. Altera CEP* primeiro apenas se divergir ou estiver vazio
    if tem_valor(cep_fmt) and not ceps_equivalentes(cep_tela, cep_fmt):
        controller.log(f"  → Alterando CEP*: '{cep_tela or 'vazio'}' → '{cep_fmt}'", "info")
        _preencher_texto_campo(escopo, ["CEP"], cep_fmt, delay=18, tab_apos=True)
        _aguardar_primefaces_livre(page, 4500)
        _garantir_pagina_saudavel(page)
        time.sleep(0.45)
        _emitir_tela(page, controller)
        houve_alteracao = True
    else:
        controller.log(f"  ✓ CEP* já confere na tela ({cep_tela or 'vazio'}) — mantido.", "info")

    # 3. Re-lê os demais campos após eventual busca automática do CEP e altera SOMENTE o que diverge
    end_tela = _ler_valor_campo(escopo, ["Endereço", "Endereco", "Logradouro"])
    num_tela = _ler_valor_campo(escopo, ["Número", "Numero", "N°", "Nº"])
    campo_comp_existe = _campo_por_rotulo_no_escopo(escopo, ["Complemento"]) is not None
    comp_tela = _ler_valor_campo(escopo, ["Complemento"]) if campo_comp_existe else ""
    bairro_tela = _ler_valor_campo(escopo, ["Bairro"])
    cid_tela = _ler_valor_campo(escopo, ["Cidade", "Município", "Municipio"])

    if tem_valor(rec.logradouro) and not logradouros_equivalentes(end_tela, rec.logradouro):
        controller.log(f"  → Alterando Endereço*: '{end_tela or 'vazio'}' → '{rec.logradouro}'", "info")
        _preencher_texto_campo(escopo, ["Endereço", "Endereco", "Logradouro"], rec.logradouro)
        houve_alteracao = True
    else:
        controller.log(f"  ✓ Endereço* já confere na tela ({end_tela or 'vazio'}) — mantido.", "info")

    if tem_valor(rec.numero) and not numeros_equivalentes(num_tela, rec.numero):
        controller.log(f"  → Alterando Número*: '{num_tela or 'vazio'}' → '{rec.numero}'", "info")
        _preencher_texto_campo(escopo, ["Número", "Numero", "N°", "Nº"], rec.numero)
        houve_alteracao = True
    else:
        controller.log(f"  ✓ Número* já confere na tela ({num_tela or 'vazio'}) — mantido.", "info")

    if campo_comp_existe:
        if not complementos_equivalentes(comp_tela, rec.complemento):
            controller.log(
                f"  → Alterando Complemento: '{comp_tela or 'vazio'}' → '{rec.complemento or '(vazio)'}'",
                "info",
            )
            _preencher_texto_campo(escopo, ["Complemento"], rec.complemento or "")
            houve_alteracao = True
        else:
            controller.log("  ✓ Complemento já confere na tela — mantido.", "info")

    if tem_valor(rec.bairro) and not bairros_equivalentes(bairro_tela, rec.bairro):
        controller.log(f"  → Alterando Bairro*: '{bairro_tela or 'vazio'}' → '{rec.bairro}'", "info")
        _preencher_texto_campo(escopo, ["Bairro"], rec.bairro)
        houve_alteracao = True
    else:
        controller.log(f"  ✓ Bairro* já confere na tela ({bairro_tela or 'vazio'}) — mantido.", "info")

    if tem_valor(rec.municipio):
        if _cidade_tela_confere(cid_tela, rec.municipio, rec.uf, getattr(rec, "codigo_ibge", "")):
            controller.log(f"  ✓ Cidade* já confere na tela ('{cid_tela}') — mantida.", "info")
        else:
            controller.log(
                f"  → Cidade* divergente na tela ('{cid_tela or 'vazio'}' → '{rec.municipio} - {rec.uf}')",
                "info",
            )
            _preencher_cidade_autocomplete(
                page,
                escopo,
                rec.municipio,
                rec.uf,
                getattr(rec, "codigo_ibge", ""),
                controller,
            )
            houve_alteracao = True

    _emitir_tela(page, controller)

    # 4. Se nada precisou ser alterado na tela, pula as duas etapas de salvamento
    if not houve_alteracao:
        controller.log("  ✓ Endereço já estava idêntico na tela do ERP", "success")
        return "identico"

    # 5. Salvar Etapa 1: Botão azul 'Alterar' (ou 'Inserir' se não havia linha) abaixo de 'Referência'
    controller.checkpoint()
    rotulo_btn1 = "Inserir" if modo_acao == "inserir" else "Alterar"
    controller.log(f"  → Salvando Etapa 1 ({rotulo_btn1} Endereço abaixo de Referência)...", "info")
    btn_alterar_end = None

    lbl_ref = escopo.locator("label:visible, span:visible").filter(
        has_text=re.compile(r"^\s*Refer[êe]ncia\s*:?\s*$", re.IGNORECASE)
    ).first
    try:
        lbl_ref.wait_for(state="visible", timeout=6000)
    except Exception:
        pass

    if lbl_ref.count():
        candidato = lbl_ref.locator(
            f"xpath=following::button[contains(normalize-space(.), '{rotulo_btn1}')][1]"
        ).first
        try:
            candidato.wait_for(state="visible", timeout=5000)
            btn_alterar_end = candidato
        except Exception:
            pass

    if btn_alterar_end is None:
        botoes_end = escopo.locator("button:visible").filter(
            has_text=re.compile(rf"^\s*{re.escape(rotulo_btn1)}\s*$", re.IGNORECASE)
        )
        if botoes_end.count():
            btn_alterar_end = botoes_end.last

    if btn_alterar_end is None:
        raise RuntimeError(f"Botão '{rotulo_btn1}' da seção Endereços (abaixo de Referência) não encontrado.")

    btn_alterar_end.scroll_into_view_if_needed()
    btn_alterar_end.wait_for(state="visible", timeout=5000)
    btn_alterar_end.click(timeout=8000)
    _aguardar_primefaces_livre(page, 6000)
    _garantir_pagina_saudavel(page)
    time.sleep(0.25)
    _emitir_tela(page, controller)

    erro_etapa1 = verificar_alertas_erro_erp(page)
    if erro_etapa1:
        raise RuntimeError(f"Erro ao confirmar Endereço (Etapa 1): {erro_etapa1}")

    # 6. Salvar Etapa 2: Botão azul 'Alterar' no topo direito (ao lado de 'Excluir')
    controller.checkpoint()
    controller.log("  → Salvando Etapa 2 (Alterar Participante no topo direito)...", "info")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.15)

    # Ajusta Inscrição Estadual com barra/ponto/traço antes de salvar (ex: 075/0047321 -> 0750047321)
    ie_corrigida = _sanitizar_inscricao_estadual_se_necessario(page, controller, expandir_se_oculta=False)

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
    btn_alterar_topo.wait_for(state="visible", timeout=5000)
    btn_alterar_topo.click(timeout=8000)
    _aguardar_primefaces_livre(page, 7000)
    _garantir_pagina_saudavel(page)
    time.sleep(0.35)
    _emitir_tela(page, controller)

    erro_etapa2 = verificar_alertas_erro_erp(page)
    if (
        erro_etapa2
        and not ie_corrigida
        and re.search(r"inscri[çc][ãa]o\s+estadual", erro_etapa2, re.IGNORECASE)
    ):
        if _sanitizar_inscricao_estadual_se_necessario(page, controller, expandir_se_oculta=True):
            try:
                page.evaluate(
                    "() => document.querySelectorAll('.ui-growl-item-container, .ui-messages-error').forEach(e => e.remove())"
                )
            except Exception:
                pass
            page.evaluate("window.scrollTo(0, 0)")
            time.sleep(0.1)
            btn_alterar_topo.scroll_into_view_if_needed()
            btn_alterar_topo.click(timeout=8000)
            _aguardar_primefaces_livre(page, 7000)
            _garantir_pagina_saudavel(page)
            time.sleep(0.35)
            _emitir_tela(page, controller)
            erro_etapa2 = verificar_alertas_erro_erp(page)

    if erro_etapa2:
        raise RuntimeError(f"Erro ao salvar Participante (Etapa 2): {erro_etapa2}")

    controller.log(f"  ✓ Participante {participante.codigo} atualizado definitivamente!", "success")
    return "atualizado"


def _sanitizar_inscricao_estadual_se_necessario(
    page, controller: ExecutionController, expandir_se_oculta: bool = False
) -> bool:
    """
    Remove barras, pontos, traços e espaços da Inscrição Estadual no painel Principal
    (ex: '075/0047321' -> '0750047321') para evitar bloqueio de validação na Etapa 2.
    Retorna True se alterou o campo na tela.
    """
    campo_ie = _campo_por_rotulo_no_escopo(page, ["Inscrição Estadual", "Inscricao Estadual"])
    if campo_ie is None and expandir_se_oculta:
        cab_principal = page.locator(
            ".ui-accordion-header:visible, .ui-tabs-nav a:visible, [role='tab']:visible, h3:visible"
        ).filter(has_text=re.compile(r"^\s*Principal\s*$", re.IGNORECASE)).first
        try:
            if cab_principal.count() and cab_principal.is_visible():
                aria = (cab_principal.get_attribute("aria-expanded") or "").lower()
                cls = (cab_principal.get_attribute("class") or "").lower()
                if aria == "false" or ("ui-accordion-header" in cls and "ui-state-active" not in cls):
                    cab_principal.click()
                    _aguardar_primefaces_livre(page, 3000)
                    campo_ie = _campo_por_rotulo_no_escopo(
                        page, ["Inscrição Estadual", "Inscricao Estadual"]
                    )
        except Exception:
            pass

    if campo_ie is None:
        return False

    try:
        if not campo_ie.is_editable():
            return False
        ie_atual = (campo_ie.input_value() or "").strip()
    except Exception:
        return False

    if not ie_atual:
        return False

    # Remove '/', '.', '-' e espaços preservando dígitos e eventuais letras (ex: 'ISENTO')
    ie_limpa = re.sub(r"[^0-9A-Za-z]+", "", ie_atual).strip()
    if not ie_limpa or ie_limpa == ie_atual:
        return False

    controller.log(
        f"  → Ajustando Inscrição Estadual no cadastro: '{ie_atual}' → '{ie_limpa}'",
        "info",
    )
    campo_ie.scroll_into_view_if_needed()
    campo_ie.click()
    campo_ie.press("Control+A")
    campo_ie.press("Backspace")
    campo_ie.fill(ie_limpa)
    try:
        campo_ie.dispatch_event("change")
    except Exception:
        pass
    campo_ie.press("Tab")
    time.sleep(0.1)

    try:
        if (campo_ie.input_value() or "").strip() != ie_limpa:
            campo_ie.click()
            campo_ie.press("Control+A")
            campo_ie.press("Backspace")
            campo_ie.press_sequentially(ie_limpa, delay=15)
            campo_ie.press("Tab")
            time.sleep(0.1)
    except Exception:
        pass

    return True


def atualizar_endereco_participante(
    page,
    participante: ParticipantePDF,
    controller: ExecutionController,
    navegar_consulta: bool = True,
) -> str:
    controller.checkpoint()
    controller.log(
        f"=== Atualizando Endereço: Cód. {participante.codigo} | {participante.nome} ===",
        "info",
    )
    if navegar_consulta:
        retornar_para_consulta_participantes(page, controller)
    pesquisar_por_cnpj_e_abrir_codigo(page, participante, controller)
    modo_acao = abrir_aba_enderecos_e_editar_principal(page, controller)
    return preencher_endereco_e_salvar_duas_etapas(page, participante, controller, modo_acao=modo_acao)


def recuperar_sessao_infovia(
    browser,
    context,
    page,
    usuario: str,
    senha: str,
    controller: ExecutionController,
    motivo_erro: str = "",
):
    """
    Recupera o InfoVia ERP de forma rápida quando a tela trava, cai a sessão ou ocorre 403/timeout:
      1. Se for 403 ou guia fechada/travada, recria um contexto limpo imediatamente em vez de perder tempo.
      2. Reabre https://web.infoviasistemas.com.br/, refaz login se necessário e navega para Consulta.
    """
    controller.checkpoint()
    eh_403 = "403" in str(motivo_erro or "") or (
        _verificar_pagina_erro_http(page) or ""
    ).startswith("HTTP 403")
    controller.log(
        f"🔄 Reconectando ao InfoVia ERP ({URL_RAIZ})...",
        "warning",
    )
    if eh_403:
        time.sleep(0.8)

    for tentativa in (1, 2):
        controller.checkpoint()
        precisa_novo_contexto = tentativa == 2 or eh_403 or page is None or page.is_closed()
        if precisa_novo_contexto:
            if tentativa == 2 or page is None or page.is_closed():
                controller.log(
                    f"🔄 Reiniciando guia do navegador em {URL_RAIZ}...",
                    "warning",
                )
            try:
                if context is not None:
                    context.close()
            except Exception:
                pass
            context, page = _criar_contexto_e_pagina(browser)

        try:
            page.goto(URL_RAIZ, wait_until="domcontentloaded", timeout=12000 if tentativa == 1 else 20000)
            _aguardar_primefaces_livre(page, 3000)
            _garantir_pagina_saudavel(page)
            time.sleep(0.25)
            _emitir_tela(page, controller)

            if esta_na_tela_login(page):
                login(page, usuario, senha, controller)

            retornar_para_consulta_participantes(page, controller)
            if _ja_esta_na_tela_consulta(page):
                controller.log("  ✓ Sessão do InfoVia restaurada na tela de Consulta.", "success")
                return context, page, True
        except ExecutionCancelledError:
            raise
        except Exception as rec_err:
            controller.log(
                f"  ⚠ Tentativa {tentativa} de recuperação falhou: {rec_err}",
                "warning",
            )

    return context, page, False


def _eh_erro_validacao_ou_dados_erp(motivo: str, page) -> bool:
    """
    Identifica erros de validação de cadastro do próprio ERP (ex: Inscrição Estadual inválida)
    ou ausência de dados, que NÃO indicam travamento do navegador e não devem disparar reload/retentativa.
    """
    if _pagina_com_erro_ou_travada(page):
        return False
    m = (motivo or "").lower()
    marcadores = (
        "erro ao salvar participante (etapa 2):",
        "erro ao confirmar endereço (etapa 1):",
        "inscrição estadual",
        "inscricao estadual",
        "não encontrada no autocomplete",
        "não encontrado para o cnpj",
        "sem endereço editável na tabela interna",
    )
    return any(x in m for x in marcadores)


def executar_atualizacao_enderecos_erp(
    usuario: str,
    senha: str,
    participantes: list[ParticipantePDF],
    controller: ExecutionController,
    headless: bool = True,
    apenas_erros: bool = False,
    modo_fila: str | None = None,
    on_checkpoint=None,
) -> pd.DataFrame:
    controller.start()

    if modo_fila is None:
        modo_fila = "erros" if apenas_erros else "divergentes"

    if modo_fila == "erros":
        status_validos = {"Erro ERP"}
    elif modo_fila == "pendentes_e_erros":
        status_validos = {"Erro ERP", "Divergente (Atualizar)"}
    else:
        status_validos = {"Divergente (Atualizar)"}

    fila = [
        p
        for p in participantes
        if p.selecionado and p.endereco_receita is not None and p.status in status_validos
    ]
    if modo_fila == "pendentes_e_erros":
        # Prioriza reprocessar os que deram erro antes de continuar o restante dos divergentes
        fila.sort(key=lambda p: 0 if p.status == "Erro ERP" else 1)

    resultados = []
    total = len(fila)
    seguidas = 0
    cancelado = False
    parou_por_erros = False

    if total == 0:
        msg_vazio = (
            "⚠ Nenhum participante com erro selecionado para reprocessar."
            if modo_fila == "erros"
            else "⚠ Nenhum participante divergente ou com erro pendente para atualizar no ERP."
        )
        controller.log(msg_vazio, "warning")
        controller.finish(cancelled=False)
        return pd.DataFrame(resultados)

    with sync_playwright() as p:
        browser = _iniciar_navegador(p, headless=True, log=controller.log)
        context, page = _criar_contexto_e_pagina(browser)

        try:
            controller.progress(0.02, "Realizando login oculto no ERP InfoVia...")
            login(page, usuario, senha, controller)

            # Início da fila: navega pelo menu lateral esquerdo até Consulta de Participantes
            try:
                retornar_para_consulta_participantes(page, controller)
                na_tela_consulta = _ja_esta_na_tela_consulta(page)
            except ExecutionCancelledError:
                raise
            except Exception:
                na_tela_consulta = False

            if not na_tela_consulta:
                context, page, na_tela_consulta = recuperar_sessao_infovia(
                    browser, context, page, usuario, senha, controller
                )
                if not na_tela_consulta:
                    raise RuntimeError(
                        f"Não foi possível acessar a Consulta de Participantes em {URL_RAIZ}."
                    )

            for idx, part in enumerate(fila):
                controller.checkpoint()
                controller.progress(
                    idx / total,
                    f"Atualizando {idx + 1} de {total}: Cód. {part.codigo} ({part.nome[:34]})",
                )

                desfecho = None
                erro_final = None
                erro_validacao_cadastro = False

                for tentativa_item in (1, 2):
                    try:
                        desfecho = atualizar_endereco_participante(
                            page,
                            part,
                            controller,
                            navegar_consulta=not na_tela_consulta,
                        )
                        erro_final = None
                        break
                    except ExecutionCancelledError:
                        raise
                    except Exception as e:
                        erro_final = e
                        motivo_tmp = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                        erro_validacao_cadastro = _eh_erro_validacao_ou_dados_erp(motivo_tmp, page)
                        if tentativa_item == 1 and not erro_validacao_cadastro:
                            controller.log(
                                f"  ⚠ Falha no participante {part.codigo} ({motivo_tmp}). "
                                f"Recuperando {URL_RAIZ} para tentar novamente...",
                                "warning",
                            )
                            context, page, recuperou = recuperar_sessao_infovia(
                                browser,
                                context,
                                page,
                                usuario,
                                senha,
                                controller,
                                motivo_erro=motivo_tmp,
                            )
                            na_tela_consulta = recuperou
                            if not recuperou:
                                break
                            time.sleep(0.2)
                        else:
                            break

                if erro_final is None:
                    if desfecho == "identico":
                        part.status = "Atualizado (Igual)"
                        detalhe_msg = "Endereço já estava idêntico na tela do ERP"
                    else:
                        part.status = "Atualizado no ERP"
                        detalhe_msg = "Endereço atualizado no ERP InfoVia (Etapas 1 e 2 concluídas)"
                    part.detalhes = detalhe_msg

                    res = {
                        "Código": part.codigo,
                        "Nome": part.nome,
                        "CNPJ": part.documento,
                        "Endereço PDF": part.endereco_pdf.bruto,
                        "Endereço Receita": part.endereco_receita.bruto if part.endereco_receita else "",
                        "Status": "Sucesso",
                        "Detalhes": detalhe_msg,
                    }
                    resultados.append(res)
                    controller.emit_result_row(res)
                    seguidas = 0
                else:
                    motivo = (
                        str(erro_final).strip().splitlines()[0]
                        if str(erro_final).strip()
                        else type(erro_final).__name__
                    )
                    controller.log(f"  ❌ Erro no participante {part.codigo}: {motivo}", "error")
                    part.status = "Erro ERP"
                    part.detalhes = motivo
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

                    # Erros de cadastro do próprio ERP (ex: Inscrição Estadual) não param a fila
                    if erro_validacao_cadastro:
                        seguidas = 0
                    else:
                        seguidas += 1

                    try:
                        if not page.is_closed():
                            _emitir_tela(page, controller)
                            nome_print = f"erro_participante_{re.sub(r'[^0-9A-Za-z]+', '_', part.codigo)}.png"
                            page.screenshot(path=str(get_screenshots_dir() / nome_print))
                    except Exception:
                        pass

                    if seguidas >= MAX_ERROS_SEGUIDOS:
                        parou_por_erros = True
                        restantes = total - (idx + 1)
                        controller.log(
                            f"⚠ {seguidas} erros técnicos seguidos após recuperação de sessão. "
                            f"Pausa de segurança ({restantes} pendente(s) na fila).",
                            "warning",
                        )
                        if on_checkpoint:
                            try:
                                on_checkpoint()
                            except Exception:
                                pass
                        break

                if on_checkpoint and (idx + 1) % 5 == 0:
                    try:
                        on_checkpoint()
                    except Exception:
                        pass

                # Garante que o próximo participante comece com a tela de Consulta limpa e ativa
                na_tela_consulta = False
                if not controller.is_cancelled:
                    try:
                        if page is not None and not page.is_closed():
                            retornar_para_consulta_participantes(page, controller)
                            na_tela_consulta = _ja_esta_na_tela_consulta(page)
                    except ExecutionCancelledError:
                        raise
                    except Exception as ret_err:
                        controller.log(
                            f"  ⚠ Tela não retornou para consulta ({ret_err}). Reabrindo {URL_RAIZ}...",
                            "warning",
                        )

                    if not na_tela_consulta:
                        context, page, na_tela_consulta = recuperar_sessao_infovia(
                            browser, context, page, usuario, senha, controller
                        )
                        if not na_tela_consulta:
                            parou_por_erros = True
                            controller.log(
                                "❌ Não foi possível reconectar ao InfoVia ERP. Execução pausada para retomada posterior.",
                                "error",
                            )
                            break

            if parou_por_erros:
                pct_real = len(resultados) / total if total else 0.0
                controller.progress(
                    pct_real,
                    f"Interrompido após {len(resultados)} de {total}. Clique em 'Continuar Faltantes + Erros' para retomar.",
                )
            else:
                controller.progress(1.0, "Atualização de endereços concluída!")

        except ExecutionCancelledError:
            cancelado = True
            controller.log("🛑 Atualização no ERP cancelada pelo usuário.", "warning")
        except Exception as fatal_err:
            parou_por_erros = True
            controller.log(f"❌ Falha de conexão com o InfoVia ERP: {fatal_err}", "error")
        finally:
            if on_checkpoint:
                try:
                    on_checkpoint()
                except Exception:
                    pass
            try:
                time.sleep(0.5)
                if context is not None:
                    context.close()
                browser.close()
            except Exception:
                pass
            controller.finish(cancelled=cancelado)

    return pd.DataFrame(resultados)
