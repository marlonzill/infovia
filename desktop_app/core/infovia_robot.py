import difflib
import re
import time
import pandas as pd
from playwright.sync_api import sync_playwright

from config import (
    MAX_ERROS_SEGUIDOS,
    TIMEOUT_MS,
    URL_CONTRATO,
    URL_LISTA_CONTRATOS,
    URL_LOGIN,
    get_screenshots_dir,
)
from core.erp_selectors import (
    aguardar_rede,
    campo_item_por_rotulo,
    esta_na_tela_login,
    fechar_modais,
    localizar_campo_valor_mensalidade,
    marcar_checkbox_itens,
    obter_inputs_visiveis,
    preencher_campo_monetario_seguro,
    preencher_cliente,
    preencher_input_por_indice,
    preencher_select_por_rotulo,
    verificar_alertas_erro_erp,
)
from core.excel_handler import agrupar_planilha_aba_unica
from core.execution_control import ExecutionCancelledError, ExecutionController
from core.formatters import (
    formatar_data,
    formatar_decimal,
    formatar_plano_contas,
    formatar_valor,
    limpar_codigo,
    normalizar_texto,
    obter_coluna_flex,
    parse_moeda,
    tem_valor,
)


def _iniciar_navegador(playwright_ctx, headless: bool = True, log=None):
    # Sempre oculto para não sobrepor janela externa; exibição ocorre no painel Ao Vivo embutido
    args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    for channel in ("chrome", "msedge", None):
        try:
            kwargs = {"headless": True, "slow_mo": 30, "args": args}
            if channel:
                kwargs["channel"] = channel
            browser = playwright_ctx.chromium.launch(**kwargs)
            nome = channel or "chromium"
            if log:
                log(f"🌐 Navegador iniciado em segundo plano ({nome} oculto · Ao Vivo ativo).", "info")
            return browser
        except Exception:
            continue
    raise RuntimeError(
        "Nenhum navegador compatível encontrado (Chrome, Edge ou Chromium do Playwright)."
    )


def _criar_contexto_e_pagina(browser):
    context = browser.new_context(
        viewport={"width": 1366, "height": 860},
        locale="pt-BR",
        timezone_id="America/Sao_Paulo",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
    )
    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
    )
    page = context.new_page()
    page.set_default_timeout(TIMEOUT_MS)
    return context, page


def login(page, usuario: str, senha: str, controller: ExecutionController):
    controller.checkpoint()
    controller.log(f"→ Fazendo login com usuário: {usuario}...", "info")
    page.goto(URL_LOGIN, wait_until="domcontentloaded")
    aguardar_rede(page, 10000)

    campo_user = page.locator('[id="formLogin:username"]')
    campo_pass = page.locator('[id="formLogin:password"]')
    campo_user.wait_for(state="visible", timeout=20000)
    time.sleep(0.8)

    controller.checkpoint()
    box_u = campo_user.bounding_box()
    if box_u:
        page.mouse.move(box_u["x"] + box_u["width"] / 2, box_u["y"] + box_u["height"] / 2, steps=8)
        page.mouse.click(box_u["x"] + box_u["width"] / 2, box_u["y"] + box_u["height"] / 2)
    else:
        campo_user.click()

    time.sleep(0.2)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    time.sleep(0.2)
    campo_user.press_sequentially(usuario, delay=45)
    time.sleep(0.3)

    controller.checkpoint()
    box_p = campo_pass.bounding_box()
    if box_p:
        page.mouse.move(box_p["x"] + box_p["width"] / 2, box_p["y"] + box_p["height"] / 2, steps=8)
        page.mouse.click(box_p["x"] + box_p["width"] / 2, box_p["y"] + box_p["height"] / 2)
    else:
        campo_pass.click()

    time.sleep(0.2)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    time.sleep(0.2)
    campo_pass.press_sequentially(senha, delay=45)
    time.sleep(0.8)
    controller.emit_frame(page)

    for tentativa in range(1, 4):
        controller.checkpoint()
        controller.log(f"  → Enviando login (tentativa {tentativa})...", "info")

        btn_entrar = page.locator(
            '[id="formLogin"] button:visible, '
            '[id="formLogin"] input[type="submit"]:visible, '
            'button:has-text("Entrar"):visible'
        ).first

        if btn_entrar.count():
            box_b = btn_entrar.bounding_box()
            if box_b:
                page.mouse.move(box_b["x"] + box_b["width"] / 2, box_b["y"] + box_b["height"] / 2, steps=10)
                time.sleep(0.2)
                page.mouse.click(box_b["x"] + box_b["width"] / 2, box_b["y"] + box_b["height"] / 2)
            else:
                btn_entrar.click()
        else:
            campo_pass.press("Enter")

        for _ in range(20):
            controller.checkpoint()
            time.sleep(0.5)
            controller.emit_frame(page)

            if not esta_na_tela_login(page):
                controller.log("  ✓ Login realizado com sucesso.", "success")
                time.sleep(0.8)
                controller.emit_frame(page)
                return

            try:
                if page.get_by_text("Autenticação Dois Fatores", exact=False).is_visible(timeout=200):
                    controller.log(
                        "  ⚠ O ERP pediu Autenticação em Dois Fatores (2FA). Aguardando código por 60s...",
                        "warning",
                    )
                    for _ in range(60):
                        controller.checkpoint()
                        time.sleep(1.0)
                        controller.emit_frame(page)
                        if not esta_na_tela_login(page):
                            controller.log("  ✓ 2FA validado! Login realizado com sucesso.", "success")
                            return
            except ExecutionCancelledError:
                raise
            except Exception:
                pass

            erros_login = page.locator(
                ".ui-growl-item-container.ui-state-error:visible, "
                ".ui-messages-error:visible, .ui-message-error:visible"
            )
            if erros_login.count():
                msg_err = " | ".join(t.strip() for t in erros_login.all_inner_texts() if t.strip())
                if msg_err:
                    raise RuntimeError(f"ERP recusou o login: {msg_err}")

    fechar_modais(page)
    time.sleep(0.4)
    if not esta_na_tela_login(page):
        controller.log("  ✓ Login realizado após fechar aviso.", "success")
        controller.emit_frame(page)
        return

    page.screenshot(path=str(get_screenshots_dir() / "login_falhou.png"))
    raise RuntimeError(
        "Falha no login automático (verifique usuário/senha ou autenticação em 2 fatores)."
    )


def ir_para_cadastro_contrato(page, controller: ExecutionController):
    controller.checkpoint()
    controller.log("→ Abrindo Cadastro de Contrato...", "info")
    page.goto(URL_CONTRATO, wait_until="domcontentloaded")
    try:
        page.get_by_text("Número Contrato", exact=False).first.wait_for(state="visible", timeout=15000)
        time.sleep(0.4)
        controller.emit_frame(page)
        return
    except Exception:
        controller.log("  URL direta não abriu. Navegando pelo menu...", "warning")

    for nome in ("Faturamento", "Geração/Reajuste Contrato", "Cadastrar"):
        controller.checkpoint()
        item = page.locator("a:visible").filter(has_text=nome).first
        try:
            item.click(timeout=6000)
            time.sleep(0.4)
            controller.emit_frame(page)
        except Exception:
            pass

    page.get_by_text("Número Contrato", exact=False).first.wait_for(state="visible", timeout=15000)
    time.sleep(0.4)
    controller.emit_frame(page)


def preencher_contrato(page, row, itens_lista: list, salvou: dict, controller: ExecutionController):
    controller.checkpoint()
    numero = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"]))
    controller.log(f"=== Preenchendo Contrato: {numero} ===", "info")

    preencher_input_por_indice(page, 0, numero)
    preencher_input_por_indice(page, 1, formatar_data(obter_coluna_flex(row, ["Vigência Inicial", "Vigencia Inicial"])))
    preencher_input_por_indice(page, 2, formatar_data(obter_coluna_flex(row, ["Vigência Final", "Vigencia Final"])))
    preencher_input_por_indice(page, 3, limpar_codigo(obter_coluna_flex(row, ["Dia Faturamento"])))
    preencher_input_por_indice(page, 4, limpar_codigo(obter_coluna_flex(row, ["Dia Vencimento"])))
    preencher_campo_monetario_seguro(
        page,
        obter_inputs_visiveis(page).nth(5),
        formatar_valor(obter_coluna_flex(row, ["Valor Mensalidade"])),
        log=lambda m: controller.log(m, "info"),
    )
    controller.emit_frame(page)

    nome_cliente = obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social", "Razao Social"])
    if tem_valor(nome_cliente):
        codigo_cliente = limpar_codigo(obter_coluna_flex(row, ["Código Cliente", "Codigo Cliente"]))
        preencher_cliente(
            page,
            nome_cliente,
            codigo_cliente,
            log=lambda m: controller.log(m, "info"),
            on_frame=controller.emit_frame,
            controller=controller,
        )
    else:
        raise ValueError(f"Contrato {numero}: nome do cliente não informado.")

    plano_contas = formatar_plano_contas(obter_coluna_flex(row, ["Plano de Contas"]))
    if tem_valor(plano_contas):
        preencher_select_por_rotulo(
            page,
            "Plano de Contas",
            plano_contas,
            log=lambda m: controller.log(m, "info"),
            on_frame=controller.emit_frame,
            controller=controller,
        )

    forma_pagamento = obter_coluna_flex(row, ["Forma de Pagamento"])
    if tem_valor(forma_pagamento):
        preencher_select_por_rotulo(
            page,
            "Forma de Pagamento",
            forma_pagamento,
            log=lambda m: controller.log(m, "info"),
            on_frame=controller.emit_frame,
            controller=controller,
        )

    gerar_nfse = obter_coluna_flex(row, ["Gerar NFSe"])
    preencher_select_por_rotulo(
        page,
        "Gerar NFSe",
        gerar_nfse if tem_valor(gerar_nfse) else "Não",
        log=lambda m: controller.log(m, "info"),
        on_frame=controller.emit_frame,
        controller=controller,
    )

    hab_fat = obter_coluna_flex(row, ["Habilitar Faturamento Automático", "Habilitar Faturamento Automatico"])
    preencher_select_por_rotulo(
        page,
        "Habilitar Faturamento Automático",
        hab_fat if tem_valor(hab_fat) else "Não",
        log=lambda m: controller.log(m, "info"),
        on_frame=controller.emit_frame,
        controller=controller,
    )

    obs = obter_coluna_flex(row, ["Observações", "Observacoes"])
    if tem_valor(obs):
        textarea = page.locator("textarea:visible").first
        textarea.click()
        textarea.fill("")
        textarea.fill(str(obs).strip())
        time.sleep(0.1)

    if not itens_lista:
        controller.log(f"  ⚠ Nenhum item na planilha para o contrato {numero}.", "warning")
    else:
        controller.checkpoint()
        marcar_checkbox_itens(
            page,
            log=lambda m: controller.log(m, "info"),
            on_frame=controller.emit_frame,
        )

        for item in itens_lista:
            controller.checkpoint()
            cod_item = limpar_codigo(
                obter_coluna_flex(item, ["Código Produto/Serviço", "Codigo Produto/Servico", "Código", "Codigo"])
            )
            tem_valor_unit = tem_valor(obter_coluna_flex(item, ["Valor Unitário", "Valor Unitario"]))
            valor_unit = formatar_valor(obter_coluna_flex(item, ["Valor Unitário", "Valor Unitario"]))
            qtd = obter_coluna_flex(item, ["Quantidade", "Qtd"])

            controller.log(f"    + Adicionando item código: {cod_item}", "info")

            if cod_item:
                campo_cod = campo_item_por_rotulo(page, "Código")
                campo_cod.click()
                campo_cod.fill("")
                campo_cod.fill(cod_item)
                campo_cod.press("Tab")
                aguardar_rede(page, 2500)
                time.sleep(0.5)

            if tem_valor_unit:
                campo_valor = campo_item_por_rotulo(page, "Valor Unitário")
                preencher_campo_monetario_seguro(
                    page, campo_valor, valor_unit, log=lambda m: controller.log(m, "info")
                )

            if tem_valor(qtd):
                qtd_formatada = formatar_decimal(qtd)
                campo_qtd = campo_item_por_rotulo(page, "Quantidade")
                preencher_campo_monetario_seguro(
                    page, campo_qtd, qtd_formatada, log=lambda m: controller.log(m, "info")
                )

            page.get_by_role("button", name="Confirmar").click()
            aguardar_rede(page, 2500)
            time.sleep(0.5)
            controller.emit_frame(page)

    controller.checkpoint()
    controller.log("  → Salvando contrato...", "info")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.15)
    botao_salvar = page.get_by_role("button", name="Salvar").first
    botao_salvar.wait_for(state="visible")
    salvou["clicado"] = True
    botao_salvar.click()
    aguardar_rede(page, 8000)
    time.sleep(1.0)
    controller.emit_frame(page)

    erro_erp = verificar_alertas_erro_erp(page)
    if erro_erp:
        raise RuntimeError(f"Erro do sistema ao salvar: {erro_erp}")

    controller.log(f"  ✓ Contrato {numero} cadastrado com sucesso!", "success")


def ir_para_lista_contratos(page, controller: ExecutionController):
    controller.checkpoint()
    controller.log("→ Abrindo lista de Contratos...", "info")
    page.goto(URL_LISTA_CONTRATOS, wait_until="domcontentloaded")
    try:
        page.get_by_role("button", name="Consultar").first.wait_for(state="visible", timeout=12000)
        time.sleep(0.4)
        controller.emit_frame(page)
        return
    except Exception:
        controller.log("  URL direta não abriu. Navegando pelo menu...", "warning")

    for nome in ("Faturamento", "Geração/Reajuste Contrato", "Consultar"):
        controller.checkpoint()
        item = page.locator("a:visible").filter(has_text=nome).first
        try:
            item.click(timeout=6000)
            time.sleep(0.4)
            controller.emit_frame(page)
        except Exception:
            pass

    page.get_by_role("button", name="Consultar").first.wait_for(state="visible", timeout=12000)
    time.sleep(0.4)
    controller.emit_frame(page)


def filtrar_contrato_por_cliente(page, nome_cliente: str, numero_contrato=None, controller: ExecutionController = None):
    if controller:
        controller.checkpoint()
        controller.log(
            f"  → Filtrando contrato: {nome_cliente}" + (f" (nº {numero_contrato})" if numero_contrato else ""),
            "info",
        )

    filtro_cliente = page.locator(
        "table thead input, .ui-datatable thead input, .ui-datatable-header input, th input"
    ).filter(has=page.locator("xpath=ancestor::th[contains(.,'Cliente') or contains(.,'cliente')]")).first

    if not filtro_cliente.count():
        inputs_filtro = page.locator("table thead input:visible, .ui-datatable thead input:visible")
        filtro_cliente = inputs_filtro.nth(1) if inputs_filtro.count() >= 2 else inputs_filtro.first

    filtro_cliente.wait_for(state="visible", timeout=6000)
    filtro_cliente.click()
    filtro_cliente.fill("")
    time.sleep(0.15)

    termo = str(nome_cliente).strip()[:25]
    filtro_cliente.press_sequentially(termo, delay=25)
    time.sleep(0.6)
    aguardar_rede(page, 4000)

    if tem_valor(numero_contrato):
        try:
            filtro_numero = page.locator("table thead input:visible, .ui-datatable thead input:visible").first
            if filtro_numero.count():
                filtro_numero.click()
                filtro_numero.fill("")
                filtro_numero.press_sequentially(str(limpar_codigo(numero_contrato)), delay=25)
                time.sleep(0.4)
                aguardar_rede(page, 3000)
        except Exception:
            pass

    time.sleep(0.4)
    if controller:
        controller.emit_frame(page)


def abrir_edicao_do_contrato(page, nome_cliente: str, numero_contrato=None, controller: ExecutionController = None):
    linhas = page.locator("tbody.ui-datatable-data tr:visible, .ui-datatable-data tr:visible")
    linhas.first.wait_for(state="visible", timeout=8000)
    total = linhas.count()
    if total == 0:
        raise RuntimeError(f"Nenhum contrato encontrado para '{nome_cliente}'.")

    nome_norm = normalizar_texto(nome_cliente)
    num_limpo = limpar_codigo(numero_contrato) if tem_valor(numero_contrato) else None

    linha_alvo = None
    for i in range(total):
        texto_linha = linhas.nth(i).inner_text()
        texto_norm = normalizar_texto(texto_linha)
        if "nenhum registro" in texto_norm:
            continue
        if nome_norm[:12] in texto_norm or any(p in texto_norm for p in nome_norm.split() if len(p) > 3):
            if num_limpo is None or num_limpo in texto_linha:
                linha_alvo = linhas.nth(i)
                break

    if linha_alvo is None:
        if total == 1 and "nenhum registro" not in normalizar_texto(linhas.first.inner_text()):
            linha_alvo = linhas.first
        else:
            raise RuntimeError(
                f"Não consegui identificar a linha do contrato de '{nome_cliente}' ({total} linhas)."
            )

    if controller:
        controller.log("  → Abrindo menu de ações (•••)...", "info")
    linha_alvo.scroll_into_view_if_needed()

    ultima_celula = linha_alvo.locator("td").last
    btn_acoes = ultima_celula.locator("button, a, span[role='button'], .ui-button").first
    if not btn_acoes.count():
        btn_acoes = linha_alvo.locator("button, a, span").filter(
            has_text=re.compile(r"^[•··.]{2,}$|^\.\.\.$")
        ).last

    btn_acoes.wait_for(state="visible", timeout=4000)
    btn_acoes.click()
    time.sleep(0.4)
    if controller:
        controller.emit_frame(page)

    editar = page.locator(
        ".ui-menu:visible a:has-text('Editar'), "
        ".ui-tieredmenu:visible a:has-text('Editar'), "
        ".ui-slidemenu:visible a:has-text('Editar'), "
        "ul.ui-menu-list:visible li:has-text('Editar')"
    ).first

    if not editar.count():
        editar = page.get_by_text("Editar", exact=True).last

    editar.wait_for(state="visible", timeout=4000)
    editar.click()
    time.sleep(0.8)

    page.get_by_text("Alterar Contrato", exact=False).first.wait_for(state="visible", timeout=12000)
    time.sleep(0.4)
    if controller:
        controller.emit_frame(page)


def somar_valor_mensalidade(page, valor_somar, controller: ExecutionController):
    if not tem_valor(valor_somar):
        return

    acrescimo = parse_moeda(valor_somar)
    if acrescimo == 0:
        return

    campo = localizar_campo_valor_mensalidade(page)
    valor_atual_str = campo.input_value() or "0,00"
    valor_atual = parse_moeda(valor_atual_str)
    novo_total = round(valor_atual + acrescimo, 2)
    novo_total_fmt = f"{novo_total:.2f}".replace(".", ",")

    controller.log(
        f"  → Mensalidade atual: R$ {valor_atual_str} + Soma: R$ {formatar_valor(acrescimo)} "
        f"= Novo Total: R$ {novo_total_fmt}",
        "info",
    )

    gravado = preencher_campo_monetario_seguro(
        page, campo, novo_total_fmt, log=lambda m: controller.log(m, "info")
    )
    controller.log(f"    Valor Mensalidade confirmado no campo: {gravado}", "info")
    controller.emit_frame(page)


def adicionar_item_na_edicao(page, nome_produto, valor_unitario, quantidade=1, controller: ExecutionController = None):
    if not tem_valor(nome_produto):
        return

    if controller:
        controller.checkpoint()

    nome = str(nome_produto).strip()
    termo = re.sub(r"\s+", "", nome)[:3].upper()
    if controller:
        controller.log(
            f"  → Adicionando item: {nome} (busca '{termo}') | Valor: {formatar_valor(valor_unitario)}",
            "info",
        )

    page.get_by_text("Itens Contrato", exact=False).first.scroll_into_view_if_needed()
    time.sleep(0.25)

    btn_confirmar = page.get_by_role("button", name="Confirmar").first
    btn_confirmar.wait_for(state="visible", timeout=6000)

    campo_produto = None
    try:
        campo_produto = campo_item_por_rotulo(page, "Produto/Serviço")
    except Exception:
        inputs_linha = page.locator("input:visible").filter(
            has=page.locator("xpath=ancestor::*[.//button[contains(.,'Confirmar')]]")
        )
        if inputs_linha.count() >= 2:
            campo_produto = inputs_linha.nth(1)

    if not campo_produto:
        raise RuntimeError("Campo 'Produto/Serviço' não encontrado.")

    campo_produto.click()
    campo_produto.fill("")
    time.sleep(0.1)
    campo_produto.press_sequentially(termo, delay=40)
    time.sleep(0.7)
    if controller:
        controller.emit_frame(page)

    painel = page.locator(
        ".ui-autocomplete-panel:visible .ui-autocomplete-item, "
        "ul.ui-autocomplete-items:visible li"
    )
    try:
        painel.first.wait_for(state="visible", timeout=4000)
    except Exception:
        raise RuntimeError(f"Nenhuma sugestão de produto apareceu para '{termo}'.")

    textos = painel.all_inner_texts()
    nome_norm = normalizar_texto(nome)
    melhor_i, melhor_score = 0, -1.0
    for i, t in enumerate(textos):
        score = difflib.SequenceMatcher(None, nome_norm, normalizar_texto(t)).ratio()
        if score > melhor_score:
            melhor_score = score
            melhor_i = i

    if controller:
        controller.log(f"    Selecionado: {textos[melhor_i].strip()}", "info")
    painel.nth(melhor_i).click()
    aguardar_rede(page, 2500)
    time.sleep(0.5)

    if tem_valor(valor_unitario):
        campo_valor = campo_item_por_rotulo(page, "Valor Unitário")
        val_fmt = formatar_valor(valor_unitario)
        gravado_v = preencher_campo_monetario_seguro(
            page, campo_valor, val_fmt, log=lambda m: controller.log(m, "info") if controller else None
        )
        if controller:
            controller.log(f"    Valor Unitário confirmado no campo: {gravado_v}", "info")

    qtd = quantidade if tem_valor(quantidade) else 1
    campo_qtd = campo_item_por_rotulo(page, "Quantidade")
    qtd_fmt = formatar_decimal(qtd)
    gravado_q = preencher_campo_monetario_seguro(
        page, campo_qtd, qtd_fmt, log=lambda m: controller.log(m, "info") if controller else None
    )
    if controller:
        controller.log(f"    Quantidade confirmada no campo: {gravado_q}", "info")

    btn_confirmar.click()
    aguardar_rede(page, 3000)
    time.sleep(0.6)
    if controller:
        controller.emit_frame(page)


def alterar_contrato(page, row, itens_lista: list, controller: ExecutionController):
    controller.checkpoint()
    nome_cliente = obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social", "Razao Social"])
    numero = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"]))
    valor_somar = obter_coluna_flex(row, ["somar na mensalidade", "Somar na Mensalidade", "Novo Valor Mensalidade"])
    obs = obter_coluna_flex(row, ["Observações", "Observacoes"])

    if not tem_valor(nome_cliente):
        raise ValueError("Nome do cliente não informado na planilha de alterações.")

    controller.log(f"=== Alterando Contrato: {numero or '?'} | {nome_cliente} ===", "info")

    ir_para_lista_contratos(page, controller)
    filtrar_contrato_por_cliente(page, nome_cliente, numero, controller)
    abrir_edicao_do_contrato(page, nome_cliente, numero, controller)

    somar_valor_mensalidade(page, valor_somar, controller)

    if tem_valor(obs):
        try:
            textarea = page.locator("textarea:visible").first
            if textarea.count():
                atual_obs = textarea.input_value().strip()
                nova_obs = f"{atual_obs}\n{str(obs).strip()}".strip() if atual_obs else str(obs).strip()
                textarea.click()
                textarea.fill("")
                textarea.fill(nova_obs)
                time.sleep(0.15)
        except Exception:
            pass

    if not itens_lista:
        controller.log("  ⚠ Nenhum item novo na planilha para este contrato.", "warning")
    else:
        for item in itens_lista:
            controller.checkpoint()
            nome_prod = obter_coluna_flex(item, ["Nome Produto/Serviço", "Produto/Serviço", "Nome", "Produto"])
            valor_u = obter_coluna_flex(item, ["Valor Unitário", "Valor Unitario", "Valor"])
            qtd = obter_coluna_flex(item, ["Quantidade", "Qtd"])
            adicionar_item_na_edicao(page, nome_prod, valor_u, qtd, controller)

    controller.checkpoint()
    controller.log("  → Salvando alteração...", "info")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.2)
    btn_alterar = page.get_by_role("button", name="Alterar").first
    btn_alterar.click()
    aguardar_rede(page, 6000)
    time.sleep(1.0)
    controller.emit_frame(page)

    erro_erp = verificar_alertas_erro_erp(page)
    if erro_erp:
        raise RuntimeError(f"Erro ao salvar alteração: {erro_erp}")

    controller.log(f"  ✓ Contrato {numero or nome_cliente} alterado com sucesso!", "success")


def executar_lote(
    modo: str,
    usuario: str,
    senha: str,
    df_planilha: pd.DataFrame,
    controller: ExecutionController,
    headless: bool = True,
) -> pd.DataFrame:
    controller.start()
    grupos = agrupar_planilha_aba_unica(df_planilha, modo)
    resultados = []
    total = len(grupos)
    seguidas = 0
    cancelado = False

    if total == 0:
        controller.log("⚠ Nenhum contrato válido para processar.", "warning")
        controller.finish(cancelled=False)
        return pd.DataFrame(resultados)

    with sync_playwright() as p:
        browser = _iniciar_navegador(p, headless=True, log=controller.log)
        context, page = _criar_contexto_e_pagina(browser)

        try:
            controller.progress(0.02, "Realizando login no ERP InfoVia...")
            login(page, usuario, senha, controller)

            for posicao, grupo in enumerate(grupos):
                controller.checkpoint()

                row = grupo["cabecalho"]
                itens_lista = grupo["itens"]
                linha_excel = grupo["linha"]

                numero = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"])) or "?"
                cliente = str(obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social"]) or "?")
                salvou = {"clicado": False}

                controller.progress(
                    posicao / total,
                    f"Processando {posicao + 1} de {total}: Contrato {numero} ({cliente})",
                )

                try:
                    if modo == "cadastro":
                        ir_para_cadastro_contrato(page, controller)
                        preencher_contrato(page, row, itens_lista, salvou, controller)
                    else:
                        alterar_contrato(page, row, itens_lista, controller)

                    item_res = {
                        "Linha": linha_excel,
                        "Contrato": numero,
                        "Cliente": cliente,
                        "Qtd Itens": len(itens_lista),
                        "Status": "Sucesso",
                        "Detalhes": "Concluído sem erros",
                    }
                    resultados.append(item_res)
                    controller.emit_result_row(item_res)
                    seguidas = 0

                except ExecutionCancelledError:
                    item_res = {
                        "Linha": linha_excel,
                        "Contrato": numero,
                        "Cliente": cliente,
                        "Qtd Itens": len(itens_lista),
                        "Status": "Cancelado",
                        "Detalhes": "Execução cancelada pelo usuário",
                    }
                    resultados.append(item_res)
                    controller.emit_result_row(item_res)
                    raise

                except Exception as e:
                    if page.is_closed():
                        controller.log("❌ O navegador foi fechado. Interrompendo.", "error")
                        item_res = {
                            "Linha": linha_excel,
                            "Contrato": numero,
                            "Cliente": cliente,
                            "Qtd Itens": len(itens_lista),
                            "Status": "Interrompido",
                            "Detalhes": "Navegador fechado",
                        }
                        resultados.append(item_res)
                        controller.emit_result_row(item_res)
                        break

                    motivo = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                    if salvou["clicado"]:
                        motivo = "CONFERIR NO SISTEMA (falhou após Salvar): " + motivo

                    controller.log(f"  ❌ Erro no contrato {numero}: {motivo}", "error")
                    item_res = {
                        "Linha": linha_excel,
                        "Contrato": numero,
                        "Cliente": cliente,
                        "Qtd Itens": len(itens_lista),
                        "Status": "Erro",
                        "Detalhes": motivo,
                    }
                    resultados.append(item_res)
                    controller.emit_result_row(item_res)
                    seguidas += 1

                    try:
                        controller.emit_frame(page)
                        nome_print = f"erro_{modo}_{re.sub(r'[^0-9A-Za-z]+', '_', numero)}.png"
                        page.screenshot(path=str(get_screenshots_dir() / nome_print))
                        page.keyboard.press("Escape")
                    except Exception:
                        pass

                    if seguidas >= MAX_ERROS_SEGUIDOS:
                        controller.log(
                            f"⚠ {seguidas} erros seguidos detectados. Execução parada por segurança.",
                            "warning",
                        )
                        break

            controller.progress(1.0, "Execução finalizada!")

        except ExecutionCancelledError:
            cancelado = True
            controller.log("🛑 Lote cancelado com segurança.", "warning")
            controller.progress(
                len(resultados) / max(total, 1),
                f"Cancelado ({len(resultados)} de {total} processados)",
            )
        finally:
            try:
                time.sleep(0.5)
                browser.close()
            except Exception:
                pass
            controller.finish(cancelled=cancelado)

    return pd.DataFrame(resultados)
