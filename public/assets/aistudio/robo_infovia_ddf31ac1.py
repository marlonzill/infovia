import difflib
import re
import time
import unicodedata
import pandas as pd
from playwright.sync_api import sync_playwright

URL_LOGIN = "https://web.infoviasistemas.com.br/sistema/"
URL_CONTRATO = "https://web.infoviasistemas.com.br/sistema/pages/privado/faturamento/contrato/new"
URL_LISTA_CONTRATOS = "https://web.infoviasistemas.com.br/sistema/pages/privado/faturamento/contrato/list"

TIMEOUT = 15000
MAX_ERROS_SEGUIDOS = 5


def normalizar_texto(valor):
    texto = str(valor or "").strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).casefold()


def tem_valor(valor):
    if valor is None or pd.isna(valor):
        return False
    texto = str(valor).strip()
    return texto != "" and texto.lower() != "nan"


def limpar_codigo(valor):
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


def parse_moeda(valor):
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


def formatar_data(valor):
    if not tem_valor(valor):
        return ""
    if isinstance(valor, str):
        return valor.strip()
    try:
        return valor.strftime("%d/%m/%Y")
    except Exception:
        return str(valor)


def formatar_valor(valor):
    if not tem_valor(valor):
        return "0,00"
    num = parse_moeda(valor)
    return f"{num:.2f}".replace(".", ",")


def formatar_decimal(valor):
    try:
        num = float(str(valor).strip().replace(",", "."))
        return f"{num:.2f}".replace(".", ",")
    except Exception:
        return str(valor).strip().replace(".", ",")


def agrupar_planilha_aba_unica(df: pd.DataFrame, modo: str):
    """
    Agrupa linhas de uma planilha em aba única por Número Contrato (ou Cliente).
    Retorna lista de dicts: [{"cabecalho": Series, "itens": [Series, ...], "linha": int}]
    """
    df = df.copy()
    df.columns = df.columns.str.strip()

    grupos = []
    indice_grupos = {}

    for idx, row in df.iterrows():
        num = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"]))
        cli = str(obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social", "Razao Social"]) or "").strip()

        if not num and not cli:
            continue

        if modo == "cadastro":
            chave = f"num:{num}" if num else f"cli:{normalizar_texto(cli)}"
        else:
            chave = f"num:{num}|cli:{normalizar_texto(cli)}" if num else f"cli:{normalizar_texto(cli)}"

        tem_item = any(
            tem_valor(obter_coluna_flex(row, [c]))
            for c in [
                "Código Produto/Serviço",
                "Codigo Produto/Servico",
                "Nome Produto/Serviço",
                "Produto/Serviço",
                "Código",
                "Codigo",
                "Produto",
            ]
        )

        if chave not in indice_grupos:
            grupo = {
                "cabecalho": row,
                "itens": [row] if tem_item else [],
                "linha": idx + 2,
            }
            indice_grupos[chave] = grupo
            grupos.append(grupo)
        else:
            if tem_item:
                indice_grupos[chave]["itens"].append(row)

    return grupos


def obter_inputs_visiveis(page):
    return page.locator(
        "input:not([type='hidden']):not([type='checkbox']):not([type='radio']):not([type='submit']):not([type='button']):visible"
    )


def preencher_input_por_indice(page, indice, valor):
    if not tem_valor(valor):
        return
    campo = obter_inputs_visiveis(page).nth(indice)
    campo.click()
    campo.fill("")
    campo.fill(str(valor).strip())
    time.sleep(0.1)


def preencher_campo_monetario_seguro(page, campo, valor_fmt, log=print):
    """
    Limpa completamente a máscara monetária do PrimeFaces, digita com segurança,
    dispara Tab/blur e confere se o valor ficou gravado corretamente no input.
    """
    alvo_num = round(parse_moeda(valor_fmt), 2)

    for tentativa in range(1, 4):
        campo.scroll_into_view_if_needed()
        campo.click()
        time.sleep(0.08)
        campo.press("Control+A")
        campo.press("Backspace")
        time.sleep(0.08)
        campo.fill("")
        time.sleep(0.08)
        campo.press_sequentially(valor_fmt, delay=45)
        time.sleep(0.12)
        campo.press("Tab")
        time.sleep(0.18)

        lido_str = campo.input_value() or ""
        lido_num = round(parse_moeda(lido_str), 2)
        if abs(lido_num - alvo_num) < 0.005:
            return lido_str

        log(f"    (tentativa {tentativa}: campo ficou '{lido_str}', esperado '{valor_fmt}', redigitando...)")
        time.sleep(0.2)

    return campo.input_value() or valor_fmt


def _aguardar_rede(page, timeout=3000):
    try:
        page.wait_for_load_state("networkidle", timeout=timeout)
    except Exception:
        pass


def _termos_busca_cliente(nome):
    original = str(nome).strip()

    def sem_acentos(t):
        return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))

    limpo = " ".join(original.split())
    base = re.split(r"\s{2,}", original)[0]

    candidatos = [base[:n] for n in (5, 10, 18)]
    candidatos += [sem_acentos(base[:n]) for n in (5, 10, 18)]
    candidatos += [limpo, sem_acentos(limpo)]
    palavras = [p for p in limpo.split() if p.isascii() and len(p) >= 4]
    if palavras:
        candidatos.append(max(palavras, key=len))

    termos = []
    for termo in (c.strip() for c in candidatos):
        if len(termo) >= 3 and termo not in termos:
            termos.append(termo)
    return termos or [limpo]


def _mesmo_cliente(sugestao, nome):
    def simplificar(t):
        return " ".join(re.sub(r"[^a-z0-9]+", " ", normalizar_texto(t)).split())

    partes = [simplificar(p) for p in re.split(r"\s{2,}", str(nome).strip())]
    partes = [p.replace(" ", "") for p in partes if p]
    if not partes:
        return False
    padrao = r"[a-z ]{0,5}?".join(" ?".join(map(re.escape, p)) for p in partes)

    texto = simplificar(sugestao)
    for achado in re.finditer(rf"(?<![a-z0-9]){padrao}(?![a-z0-9])", texto):
        sobra = texto[:achado.start()] + " " + texto[achado.end():]
        sobra = re.sub(r"\b(cpf|cnpj|cod|codigo)\b", "", sobra)
        if not re.search(r"[a-z]", sobra):
            return True
    return False


def _avaliar_sugestao(sugestao, nome, codigo):
    texto = " ".join(str(sugestao).split())
    achado = re.search(r"\s*-?\s*C[óo]digo\s*:\s*(\d+)\s*$", texto, re.IGNORECASE)
    codigo_sugestao = achado.group(1) if achado else ""
    if achado:
        texto = texto[:achado.start()]

    partes = re.split(r"\s+-\s+", texto)
    trechos = [
        " - ".join(partes[i:j])
        for i in range(len(partes))
        for j in range(i + 1, len(partes) + 1)
    ]
    nome_confere = any(_mesmo_cliente(t, nome) for t in trechos)

    palavras = normalizar_texto(nome).split()[:2]
    codigo_confere = bool(
        codigo
        and codigo_sugestao == codigo
        and all(
            re.search(rf"(?<!\w){re.escape(p)}(?!\w)", normalizar_texto(texto))
            for p in palavras
        )
    )
    return nome_confere, codigo_confere


def preencher_cliente(page, nome_cliente, codigo_cliente="", log=print, on_frame=None):
    if not tem_valor(nome_cliente):
        raise ValueError("Nome do cliente não informado.")

    nome = str(nome_cliente).strip()
    campo = obter_inputs_visiveis(page).nth(6)
    painel_itens = page.locator(
        ".ui-autocomplete-panel:visible .ui-autocomplete-item, "
        "ul.ui-autocomplete-items:visible li"
    )
    vistas = []

    for termo in _termos_busca_cliente(nome):
        log(f"  → Buscando cliente: {termo}")
        campo.click()
        campo.press("Control+A")
        campo.press("Backspace")
        time.sleep(0.35)
        campo.press_sequentially(termo, delay=30)
        _aguardar_rede(page, 6000)
        time.sleep(0.5)
        if on_frame:
            on_frame(page)

        try:
            painel_itens.first.wait_for(state="visible", timeout=5000)
        except Exception:
            continue

        textos = painel_itens.all_inner_texts()
        vistas += [t.strip() for t in textos if t.strip() and t.strip() not in vistas]
        avaliacoes = [_avaliar_sugestao(t, nome, codigo_cliente) for t in textos]
        por_codigo = [i for i, (_, c) in enumerate(avaliacoes) if c]
        por_nome = [i for i, (n, _) in enumerate(avaliacoes) if n]

        escolhido = None
        if por_codigo:
            escolhido = por_codigo[0]
        elif len(por_nome) == 1:
            escolhido = por_nome[0]
            if codigo_cliente:
                log(f"    ⚠ Selecionado pelo nome; código {codigo_cliente} não confere.")

        if escolhido is not None:
            log(f"    Selecionado: {textos[escolhido].strip()}")
            painel_itens.nth(escolhido).click()
            time.sleep(0.4)
            if on_frame:
                on_frame(page)
            return

    vistas.sort(
        key=lambda t: difflib.SequenceMatcher(None, normalizar_texto(nome), normalizar_texto(t)).ratio(),
        reverse=True,
    )
    raise RuntimeError(
        f"Cliente '{nome}' não encontrado. Sugestões: {vistas[:5] or 'nenhuma'}"
    )


def _escolher_opcao(textos, valor):
    alvo = normalizar_texto(valor)
    normalizados = [normalizar_texto(t) for t in textos]
    regras = (
        lambda t: t == alvo,
        lambda t: re.match(rf"{re.escape(alvo)}(?![\w.])", t),
        lambda t: re.search(rf"(?<![\w.]){re.escape(alvo)}(?![\w.])", t),
    )
    for regra in regras:
        for i, texto in enumerate(normalizados):
            if regra(texto):
                return i
    return None


def preencher_select_por_rotulo(page, rotulo, valor, log=print, on_frame=None):
    if not tem_valor(valor):
        return

    texto_valor = str(valor).strip()
    log(f"  → Selecionando '{rotulo}': {texto_valor}")
    _aguardar_rede(page)

    padrao = re.compile(rf"^\s*{re.escape(rotulo)}\s*\*?\s*$", re.IGNORECASE)
    lbl = page.locator("label:visible").filter(has_text=padrao).first
    try:
        lbl.wait_for(state="visible", timeout=6000)
    except Exception:
        raise RuntimeError(f"Rótulo '{rotulo}' não encontrado no formulário.")

    container = lbl.locator(
        "xpath=following::div[contains(concat(' ', normalize-space(@class), ' '), ' ui-selectonemenu ')][1]"
    )
    container.wait_for(state="visible", timeout=4000)

    def _ja_selecionado():
        try:
            atual = container.locator(".ui-selectonemenu-label").first.inner_text(timeout=1200)
        except Exception:
            return False
        return _escolher_opcao([atual], texto_valor) == 0

    ultimo_erro = ""
    for tentativa in range(1, 4):
        if _ja_selecionado():
            return
        try:
            id_container = container.get_attribute("id")
            if not id_container:
                raise RuntimeError("o select não tem id")
            painel = page.locator(f'[id="{id_container}_panel"]')

            container.scroll_into_view_if_needed()
            if not painel.is_visible():
                container.locator(".ui-selectonemenu-trigger").first.click(timeout=3000)
            painel.wait_for(state="visible", timeout=3000)
            time.sleep(0.2)

            itens = painel.locator("li.ui-selectonemenu-item, li[role='option'], tr.ui-selectonemenu-item")
            itens.first.wait_for(state="attached", timeout=3000)
            textos = [(t or "").strip() for t in itens.all_text_contents()]
            rotulos = itens.evaluate_all("els => els.map(e => e.getAttribute('data-label'))")
            textos = [r.strip() if r else t for r, t in zip(rotulos, textos)]

            posicao = _escolher_opcao(textos, texto_valor)
            if posicao is None:
                raise RuntimeError(f"opção não existe na lista. Opções: {textos[:20]}")

            itens.nth(posicao).click(timeout=3000)
            _aguardar_rede(page, 2500)
            time.sleep(0.25)
            if on_frame:
                on_frame(page)

            if _ja_selecionado():
                try:
                    painel.wait_for(state="hidden", timeout=2000)
                except Exception:
                    page.keyboard.press("Escape")
                return
            ultimo_erro = "o valor não ficou selecionado"
        except Exception as e:
            ultimo_erro = str(e)

        log(f"    (tentativa {tentativa} em '{rotulo}' falhou, tentando novamente)")
        page.keyboard.press("Escape")
        _aguardar_rede(page, 2500)
        time.sleep(0.5)

    nome_arq = re.sub(r"\W+", "_", rotulo)
    page.screenshot(path=f"debug_{nome_arq}.png")
    raise RuntimeError(f"Não consegui selecionar '{texto_valor}' em '{rotulo}': {ultimo_erro}")


def fechar_modais(page):
    page.evaluate(
        """() => {
            document.querySelectorAll('.ui-dialog-titlebar-close, .ui-growl-icon-close, .ui-messages-close').forEach(el => {
                try { el.click(); } catch (e) {}
            });
            document.querySelectorAll('.ui-widget-overlay, .ui-dialog-mask').forEach(el => el.remove());
            document.querySelectorAll('.ui-dialog').forEach(el => {
                el.style.display = 'none';
                el.setAttribute('aria-hidden', 'true');
            });
        }"""
    )


def _esta_na_tela_login(page):
    try:
        if page.locator('[id="formLogin:username"]').is_visible(timeout=500):
            return True
    except Exception:
        pass
    try:
        if "login" in page.url.lower():
            return True
    except Exception:
        pass
    return False


def login(page, usuario, senha, log=print, on_frame=None):
    """
    Interação humana completa (movimento de mouse real + digitação sequencial)
    para validar o reCAPTCHA invisível do InfoWeb e entrar automaticamente.
    """
    log(f"→ Fazendo login com usuário: {usuario}...")
    page.goto(URL_LOGIN, wait_until="domcontentloaded")
    _aguardar_rede(page, 10000)

    campo_user = page.locator('[id="formLogin:username"]')
    campo_pass = page.locator('[id="formLogin:password"]')
    campo_user.wait_for(state="visible", timeout=20000)
    time.sleep(0.8)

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

    if on_frame:
        on_frame(page)

    for tentativa in range(1, 4):
        log(f"  → Enviando login (tentativa {tentativa})...")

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
            time.sleep(0.5)
            if on_frame:
                on_frame(page)

            if not _esta_na_tela_login(page):
                log("  ✓ Login realizado com sucesso.")
                time.sleep(0.8)
                if on_frame:
                    on_frame(page)
                return

            try:
                if page.get_by_text("Autenticação Dois Fatores", exact=False).is_visible(timeout=200):
                    log("  ⚠ O ERP pediu Autenticação em Dois Fatores (2FA). Aguardando código por 60s...")
                    for _ in range(60):
                        time.sleep(1.0)
                        if on_frame:
                            on_frame(page)
                        if not _esta_na_tela_login(page):
                            log("  ✓ 2FA validado! Login realizado com sucesso.")
                            return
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
    if not _esta_na_tela_login(page):
        log("  ✓ Login realizado após fechar aviso.")
        if on_frame:
            on_frame(page)
        return

    page.screenshot(path="login_falhou.png")
    raise RuntimeError(
        "Falha no login automático (verifique usuário/senha ou autenticação em 2 fatores)."
    )


def ir_para_cadastro_contrato(page, log=print, on_frame=None):
    log("→ Abrindo Cadastro de Contrato...")
    page.goto(URL_CONTRATO, wait_until="domcontentloaded")
    try:
        page.get_by_text("Número Contrato", exact=False).first.wait_for(state="visible", timeout=15000)
        time.sleep(0.4)
        if on_frame:
            on_frame(page)
        return
    except Exception:
        log("  URL direta não abriu. Navegando pelo menu...")

    for nome in ("Faturamento", "Geração/Reajuste Contrato", "Cadastrar"):
        item = page.locator("a:visible").filter(has_text=nome).first
        try:
            item.click(timeout=6000)
            time.sleep(0.4)
            if on_frame:
                on_frame(page)
        except Exception:
            pass

    page.get_by_text("Número Contrato", exact=False).first.wait_for(state="visible", timeout=15000)
    time.sleep(0.4)
    if on_frame:
        on_frame(page)


def campo_item_por_rotulo(page, rotulo):
    posicao = {"Código": 0, "Produto/Serviço": 1, "Valor Unitário": 2, "Quantidade": 3}[rotulo]

    btn = page.get_by_role("button", name="Confirmar").first
    btn.wait_for(state="visible", timeout=6000)
    bb = btn.bounding_box()
    cy_btn = bb["y"] + bb["height"] / 2

    inputs = obter_inputs_visiveis(page)
    linha = []
    for i in range(inputs.count()):
        box = inputs.nth(i).bounding_box()
        if not box:
            continue
        cy = box["y"] + box["height"] / 2
        if abs(cy - cy_btn) < 25 and box["x"] < bb["x"]:
            linha.append((box["x"], i))
    linha.sort()

    if len(linha) < 4:
        raise RuntimeError(f"Esperava 4 campos na linha do item e achei {len(linha)}.")
    return inputs.nth(linha[posicao][1])


def marcar_checkbox_itens(page, log=print, on_frame=None):
    log("  → Marcando checkbox Itens...")
    chk = page.locator(
        "xpath=(//*[normalize-space(text())='Itens']"
        "/ancestor-or-self::*[.//div[contains(@class,'ui-chkbox-box')]][1]"
        "//div[contains(@class,'ui-chkbox-box')])[1]"
    )
    texto = page.get_by_text("Itens", exact=True).first

    if chk.count():
        chk.first.scroll_into_view_if_needed()
        classes = chk.first.get_attribute("class") or ""
        if "ui-state-active" not in classes:
            chk.first.click()
    else:
        texto.scroll_into_view_if_needed()
        texto.click()

    try:
        page.locator("text=Produto/Serviço").first.wait_for(state="visible", timeout=3000)
    except Exception:
        texto.click()
        page.locator("text=Produto/Serviço").first.wait_for(state="visible", timeout=6000)

    _aguardar_rede(page, 2500)
    time.sleep(0.25)
    if on_frame:
        on_frame(page)


def verificar_alertas_erro_erp(page):
    erros = page.locator(
        ".ui-growl-item-container.ui-state-error:visible, "
        ".ui-growl-message-error:visible, "
        ".ui-growl-item-container:visible:has(.ui-growl-image-error), "
        ".ui-messages-error:visible, .ui-messages-fatal:visible, "
        ".ui-message-error:visible, .ui-message-fatal:visible"
    )
    if erros.count():
        mensagens = []
        for t in erros.all_inner_texts():
            limpo = " - ".join(linha.strip() for linha in t.splitlines() if linha.strip())
            if limpo and limpo not in mensagens:
                mensagens.append(limpo)
        if mensagens:
            return " | ".join(mensagens)
    return None


def preencher_contrato(page, row, itens_lista, salvou, log=print, on_frame=None):
    numero = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"]))
    log(f"\n=== Preenchendo Contrato: {numero} ===")

    preencher_input_por_indice(page, 0, numero)
    preencher_input_por_indice(page, 1, formatar_data(obter_coluna_flex(row, ["Vigência Inicial", "Vigencia Inicial"])))
    preencher_input_por_indice(page, 2, formatar_data(obter_coluna_flex(row, ["Vigência Final", "Vigencia Final"])))
    preencher_input_por_indice(page, 3, limpar_codigo(obter_coluna_flex(row, ["Dia Faturamento"])))
    preencher_input_por_indice(page, 4, limpar_codigo(obter_coluna_flex(row, ["Dia Vencimento"])))
    preencher_campo_monetario_seguro(
        page,
        obter_inputs_visiveis(page).nth(5),
        formatar_valor(obter_coluna_flex(row, ["Valor Mensalidade"])),
        log=log,
    )
    if on_frame:
        on_frame(page)

    nome_cliente = obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social", "Razao Social"])
    if tem_valor(nome_cliente):
        codigo_cliente = limpar_codigo(obter_coluna_flex(row, ["Código Cliente", "Codigo Cliente"]))
        preencher_cliente(page, nome_cliente, codigo_cliente, log=log, on_frame=on_frame)
    else:
        raise ValueError(f"Contrato {numero}: nome do cliente não informado.")

    plano_contas = formatar_plano_contas(obter_coluna_flex(row, ["Plano de Contas"]))
    if tem_valor(plano_contas):
        preencher_select_por_rotulo(page, "Plano de Contas", plano_contas, log=log, on_frame=on_frame)

    forma_pagamento = obter_coluna_flex(row, ["Forma de Pagamento"])
    if tem_valor(forma_pagamento):
        preencher_select_por_rotulo(page, "Forma de Pagamento", forma_pagamento, log=log, on_frame=on_frame)

    gerar_nfse = obter_coluna_flex(row, ["Gerar NFSe"])
    preencher_select_por_rotulo(
        page, "Gerar NFSe", gerar_nfse if tem_valor(gerar_nfse) else "Não", log=log, on_frame=on_frame
    )

    hab_fat = obter_coluna_flex(row, ["Habilitar Faturamento Automático", "Habilitar Faturamento Automatico"])
    preencher_select_por_rotulo(
        page, "Habilitar Faturamento Automático", hab_fat if tem_valor(hab_fat) else "Não", log=log, on_frame=on_frame
    )

    obs = obter_coluna_flex(row, ["Observações", "Observacoes"])
    if tem_valor(obs):
        textarea = page.locator("textarea:visible").first
        textarea.click()
        textarea.fill("")
        textarea.fill(str(obs).strip())
        time.sleep(0.1)

    if not itens_lista:
        log(f"  ⚠ Nenhum item na planilha para o contrato {numero}.")
    else:
        marcar_checkbox_itens(page, log=log, on_frame=on_frame)

        for item in itens_lista:
            cod_item = limpar_codigo(
                obter_coluna_flex(item, ["Código Produto/Serviço", "Codigo Produto/Servico", "Código", "Codigo"])
            )
            tem_valor_unit = tem_valor(obter_coluna_flex(item, ["Valor Unitário", "Valor Unitario"]))
            valor_unit = formatar_valor(obter_coluna_flex(item, ["Valor Unitário", "Valor Unitario"]))
            qtd = obter_coluna_flex(item, ["Quantidade", "Qtd"])

            log(f"    + Adicionando item código: {cod_item}")

            if cod_item:
                campo_cod = campo_item_por_rotulo(page, "Código")
                campo_cod.click()
                campo_cod.fill("")
                campo_cod.fill(cod_item)
                campo_cod.press("Tab")
                _aguardar_rede(page, 2500)
                time.sleep(0.5)

            if tem_valor_unit:
                campo_valor = campo_item_por_rotulo(page, "Valor Unitário")
                preencher_campo_monetario_seguro(page, campo_valor, valor_unit, log=log)

            if tem_valor(qtd):
                qtd_formatada = formatar_decimal(qtd)
                campo_qtd = campo_item_por_rotulo(page, "Quantidade")
                preencher_campo_monetario_seguro(page, campo_qtd, qtd_formatada, log=log)

            page.get_by_role("button", name="Confirmar").click()
            _aguardar_rede(page, 2500)
            time.sleep(0.5)
            if on_frame:
                on_frame(page)

    log("  → Salvando contrato...")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.15)
    botao_salvar = page.get_by_role("button", name="Salvar").first
    botao_salvar.wait_for(state="visible")
    salvou["clicado"] = True
    botao_salvar.click()
    _aguardar_rede(page, 8000)
    time.sleep(1.0)
    if on_frame:
        on_frame(page)

    erro_erp = verificar_alertas_erro_erp(page)
    if erro_erp:
        raise RuntimeError(f"Erro do sistema ao salvar: {erro_erp}")

    log(f"  ✓ Contrato {numero} cadastrado com sucesso!")


# ================= MODO ALTERAÇÃO =================

def ir_para_lista_contratos(page, log=print, on_frame=None):
    log("→ Abrindo lista de Contratos...")
    page.goto(URL_LISTA_CONTRATOS, wait_until="domcontentloaded")
    try:
        page.get_by_role("button", name="Consultar").first.wait_for(state="visible", timeout=12000)
        time.sleep(0.4)
        if on_frame:
            on_frame(page)
        return
    except Exception:
        log("  URL direta não abriu. Navegando pelo menu...")

    for nome in ("Faturamento", "Geração/Reajuste Contrato", "Consultar"):
        item = page.locator("a:visible").filter(has_text=nome).first
        try:
            item.click(timeout=6000)
            time.sleep(0.4)
            if on_frame:
                on_frame(page)
        except Exception:
            pass

    page.get_by_role("button", name="Consultar").first.wait_for(state="visible", timeout=12000)
    time.sleep(0.4)
    if on_frame:
        on_frame(page)


def filtrar_contrato_por_cliente(page, nome_cliente, numero_contrato=None, log=print, on_frame=None):
    log(f"  → Filtrando contrato: {nome_cliente}" + (f" (nº {numero_contrato})" if numero_contrato else ""))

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
    _aguardar_rede(page, 4000)

    if tem_valor(numero_contrato):
        try:
            filtro_numero = page.locator("table thead input:visible, .ui-datatable thead input:visible").first
            if filtro_numero.count():
                filtro_numero.click()
                filtro_numero.fill("")
                filtro_numero.press_sequentially(str(limpar_codigo(numero_contrato)), delay=25)
                time.sleep(0.4)
                _aguardar_rede(page, 3000)
        except Exception:
            pass

    time.sleep(0.4)
    if on_frame:
        on_frame(page)


def abrir_edicao_do_contrato(page, nome_cliente, numero_contrato=None, log=print, on_frame=None):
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

    log("  → Abrindo menu de ações (•••)...")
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
    if on_frame:
        on_frame(page)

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
    if on_frame:
        on_frame(page)


def localizar_campo_valor_mensalidade(page):
    """
    Localiza o input exato de 'Valor Mensalidade*' pelo rótulo ou por posição geométrica
    à direita de 'Dia Vencimento*'.
    """
    try:
        label = page.locator("label:visible, span:visible, div:visible").filter(
            has_text=re.compile(r"^\s*Valor Mensalidade\s*\*?\s*$", re.IGNORECASE)
        ).first
        if label.count():
            bb_lbl = label.bounding_box()
            if bb_lbl:
                inputs = obter_inputs_visiveis(page)
                melhor_campo = None
                melhor_dist = 999999
                for i in range(inputs.count()):
                    c = inputs.nth(i)
                    box = c.bounding_box()
                    if not box:
                        continue
                    dy = box["y"] - bb_lbl["y"]
                    dx = abs(box["x"] - bb_lbl["x"])
                    if 5 <= dy <= 55 and dx < 80:
                        dist = dy + dx
                        if dist < melhor_dist:
                            melhor_dist = dist
                            melhor_campo = c
                if melhor_campo is not None:
                    return melhor_campo
    except Exception:
        pass

    inputs = obter_inputs_visiveis(page)
    for idx in (5, 4, 6):
        try:
            c = inputs.nth(idx)
            val = c.input_value() or ""
            if re.match(r"^[\d.,]+$", val.strip()) and "," in val:
                return c
        except Exception:
            continue

    raise RuntimeError("Campo 'Valor Mensalidade*' não encontrado.")


def somar_valor_mensalidade(page, valor_somar, log=print, on_frame=None):
    """Lê o valor atual de 'Valor Mensalidade*', soma com valor_somar e preenche o total."""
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

    log(
        f"  → Mensalidade atual: R$ {valor_atual_str} + Soma: R$ {formatar_valor(acrescimo)} "
        f"= Novo Total: R$ {novo_total_fmt}"
    )

    gravado = preencher_campo_monetario_seguro(page, campo, novo_total_fmt, log=log)
    log(f"    Valor Mensalidade confirmado no campo: {gravado}")
    if on_frame:
        on_frame(page)


def adicionar_item_na_edicao(page, nome_produto, valor_unitario, quantidade=1, log=print, on_frame=None):
    if not tem_valor(nome_produto):
        return

    nome = str(nome_produto).strip()
    termo = re.sub(r"\s+", "", nome)[:3].upper()
    log(f"  → Adicionando item: {nome} (busca '{termo}') | Valor: {formatar_valor(valor_unitario)}")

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
    if on_frame:
        on_frame(page)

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
    melhor_i, melhor_score = 0, -1
    for i, t in enumerate(textos):
        score = difflib.SequenceMatcher(None, nome_norm, normalizar_texto(t)).ratio()
        if score > melhor_score:
            melhor_score = score
            melhor_i = i

    log(f"    Selecionado: {textos[melhor_i].strip()}")
    painel.nth(melhor_i).click()
    _aguardar_rede(page, 2500)
    time.sleep(0.5)

    if tem_valor(valor_unitario):
        campo_valor = campo_item_por_rotulo(page, "Valor Unitário")
        val_fmt = formatar_valor(valor_unitario)
        gravado_v = preencher_campo_monetario_seguro(page, campo_valor, val_fmt, log=log)
        log(f"    Valor Unitário confirmado no campo: {gravado_v}")

    qtd = quantidade if tem_valor(quantidade) else 1
    campo_qtd = campo_item_por_rotulo(page, "Quantidade")
    qtd_fmt = formatar_decimal(qtd)
    gravado_q = preencher_campo_monetario_seguro(page, campo_qtd, qtd_fmt, log=log)
    log(f"    Quantidade confirmada no campo: {gravado_q}")

    btn_confirmar.click()
    _aguardar_rede(page, 3000)
    time.sleep(0.6)
    if on_frame:
        on_frame(page)


def alterar_contrato(page, row, itens_lista, log=print, on_frame=None):
    nome_cliente = obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social", "Razao Social"])
    numero = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"]))
    valor_somar = obter_coluna_flex(row, ["somar na mensalidade", "Somar na Mensalidade", "Novo Valor Mensalidade"])
    obs = obter_coluna_flex(row, ["Observações", "Observacoes"])

    if not tem_valor(nome_cliente):
        raise ValueError("Nome do cliente não informado na planilha de alterações.")

    log(f"\n=== Alterando Contrato: {numero or '?'} | {nome_cliente} ===")

    ir_para_lista_contratos(page, log=log, on_frame=on_frame)
    filtrar_contrato_por_cliente(page, nome_cliente, numero, log=log, on_frame=on_frame)
    abrir_edicao_do_contrato(page, nome_cliente, numero, log=log, on_frame=on_frame)

    somar_valor_mensalidade(page, valor_somar, log=log, on_frame=on_frame)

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
        log("  ⚠ Nenhum item novo na planilha para este contrato.")
    else:
        for item in itens_lista:
            nome_prod = obter_coluna_flex(item, ["Nome Produto/Serviço", "Produto/Serviço", "Nome", "Produto"])
            valor_u = obter_coluna_flex(item, ["Valor Unitário", "Valor Unitario", "Valor"])
            qtd = obter_coluna_flex(item, ["Quantidade", "Qtd"])
            adicionar_item_na_edicao(page, nome_prod, valor_u, qtd, log=log, on_frame=on_frame)

    log("  → Salvando alteração...")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.2)
    btn_alterar = page.get_by_role("button", name="Alterar").first
    btn_alterar.click()
    _aguardar_rede(page, 6000)
    time.sleep(1.0)
    if on_frame:
        on_frame(page)

    erro_erp = verificar_alertas_erro_erp(page)
    if erro_erp:
        raise RuntimeError(f"Erro ao salvar alteração: {erro_erp}")

    log(f"  ✓ Contrato {numero or nome_cliente} alterado com sucesso!")


# ================= ORQUESTRADOR PARA A INTERFACE =================

def executar_lote(
    modo: str,
    usuario: str,
    senha: str,
    df_planilha: pd.DataFrame,
    on_log=None,
    on_progresso=None,
    on_frame=None,
    headless: bool = False,
):
    def log(msg):
        if on_log:
            on_log(msg)
        else:
            print(msg)

    grupos = agrupar_planilha_aba_unica(df_planilha, modo)
    resultados = []
    total = len(grupos)
    seguidas = 0

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=headless, slow_mo=30)
        except Exception:
            browser = p.chromium.launch(headless=headless, slow_mo=30)

        context = browser.new_context(viewport={"width": 1366, "height": 860})
        page = context.new_page()
        page.set_default_timeout(TIMEOUT)

        try:
            login(page, usuario, senha, log=log, on_frame=on_frame)

            for posicao, grupo in enumerate(grupos):
                row = grupo["cabecalho"]
                itens_lista = grupo["itens"]
                linha_excel = grupo["linha"]

                numero = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"])) or "?"
                cliente = str(obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social"]) or "?")
                salvou = {"clicado": False}

                if on_progresso:
                    on_progresso(posicao / total, f"Processando {posicao + 1} de {total}: Contrato {numero} ({cliente})")

                try:
                    if modo == "cadastro":
                        ir_para_cadastro_contrato(page, log=log, on_frame=on_frame)
                        preencher_contrato(page, row, itens_lista, salvou, log=log, on_frame=on_frame)
                    else:
                        alterar_contrato(page, row, itens_lista, log=log, on_frame=on_frame)

                    resultados.append({
                        "Linha": linha_excel,
                        "Contrato": numero,
                        "Cliente": cliente,
                        "Qtd Itens": len(itens_lista),
                        "Status": "Sucesso",
                        "Detalhes": "Concluído sem erros",
                    })
                    seguidas = 0

                except Exception as e:
                    if page.is_closed():
                        log("❌ O navegador foi fechado. Interrompendo.")
                        resultados.append({
                            "Linha": linha_excel,
                            "Contrato": numero,
                            "Cliente": cliente,
                            "Qtd Itens": len(itens_lista),
                            "Status": "Interrompido",
                            "Detalhes": "Navegador fechado",
                        })
                        break

                    motivo = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                    if salvou["clicado"]:
                        motivo = "CONFERIR NO SISTEMA (falhou após Salvar): " + motivo

                    log(f"  ❌ Erro no contrato {numero}: {motivo}")
                    resultados.append({
                        "Linha": linha_excel,
                        "Contrato": numero,
                        "Cliente": cliente,
                        "Qtd Itens": len(itens_lista),
                        "Status": "Erro",
                        "Detalhes": motivo,
                    })
                    seguidas += 1

                    try:
                        if on_frame:
                            on_frame(page)
                        nome_print = f"erro_{modo}_{re.sub(r'[^0-9A-Za-z]+', '_', numero)}.png"
                        page.screenshot(path=nome_print)
                        page.keyboard.press("Escape")
                    except Exception:
                        pass

                    if seguidas >= MAX_ERROS_SEGUIDOS:
                        log(f"\n⚠ {seguidas} erros seguidos detectados. Execução parada por segurança.")
                        break

            if on_progresso:
                on_progresso(1.0, "Execução finalizada!")

        finally:
            time.sleep(0.8)
            browser.close()

    return pd.DataFrame(resultados)
