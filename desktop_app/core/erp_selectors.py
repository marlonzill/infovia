import difflib
import re
import time
import unicodedata
from config import get_screenshots_dir
from core.formatters import normalizar_texto, parse_moeda, tem_valor


def aguardar_rede(page, timeout: int = 3000):
    try:
        page.wait_for_load_state("networkidle", timeout=timeout)
    except Exception:
        pass


def obter_inputs_visiveis(page):
    return page.locator(
        "input:not([type='hidden']):not([type='checkbox']):not([type='radio']):not([type='submit']):not([type='button']):visible"
    )


def preencher_input_por_indice(page, indice: int, valor):
    if not tem_valor(valor):
        return
    campo = obter_inputs_visiveis(page).nth(indice)
    campo.click()
    campo.fill("")
    campo.fill(str(valor).strip())
    time.sleep(0.1)


def preencher_campo_monetario_seguro(page, campo, valor_fmt: str, log=None) -> str:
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

        if log:
            log(f"    (tentativa {tentativa}: campo ficou '{lido_str}', esperado '{valor_fmt}', redigitando...)")
        time.sleep(0.2)

    return campo.input_value() or valor_fmt


def _termos_busca_cliente(nome: str) -> list[str]:
    original = str(nome).strip()

    def sem_acentos(t: str) -> str:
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


def _mesmo_cliente(sugestao: str, nome: str) -> bool:
    def simplificar(t: str) -> str:
        return " ".join(re.sub(r"[^a-z0-9]+", " ", normalizar_texto(t)).split())

    partes = [simplificar(p) for p in re.split(r"\s{2,}", str(nome).strip())]
    partes = [p.replace(" ", "") for p in partes if p]
    if not partes:
        return False
    padrao = r"[a-z ]{0,5}?".join(" ?".join(map(re.escape, p)) for p in partes)

    texto = simplificar(sugestao)
    for achado in re.finditer(rf"(?<![a-z0-9]){padrao}(?![a-z0-9])", texto):
        sobra = texto[: achado.start()] + " " + texto[achado.end() :]
        sobra = re.sub(r"\b(cpf|cnpj|cod|codigo)\b", "", sobra)
        if not re.search(r"[a-z]", sobra):
            return True
    return False


def _avaliar_sugestao(sugestao: str, nome: str, codigo: str) -> tuple[bool, bool]:
    texto = " ".join(str(sugestao).split())
    achado = re.search(r"\s*-?\s*C[óo]digo\s*:\s*(\d+)\s*$", texto, re.IGNORECASE)
    codigo_sugestao = achado.group(1) if achado else ""
    if achado:
        texto = texto[: achado.start()]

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


def preencher_cliente(page, nome_cliente, codigo_cliente="", log=None, on_frame=None, controller=None):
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
        if controller:
            controller.checkpoint()
        if log:
            log(f"  → Buscando cliente: {termo}")
        campo.click()
        campo.press("Control+A")
        campo.press("Backspace")
        time.sleep(0.35)
        campo.press_sequentially(termo, delay=30)
        aguardar_rede(page, 6000)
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
            if codigo_cliente and log:
                log(f"    ⚠ Selecionado pelo nome; código {codigo_cliente} não confere.")

        if escolhido is not None:
            if log:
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


def _escolher_opcao(textos: list[str], valor: str):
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


def preencher_select_por_rotulo(page, rotulo: str, valor, log=None, on_frame=None, controller=None):
    if not tem_valor(valor):
        return

    texto_valor = str(valor).strip()
    if log:
        log(f"  → Selecionando '{rotulo}': {texto_valor}")
    aguardar_rede(page)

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
        if controller:
            controller.checkpoint()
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
            aguardar_rede(page, 2500)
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

        if log:
            log(f"    (tentativa {tentativa} em '{rotulo}' falhou, tentando novamente)")
        page.keyboard.press("Escape")
        aguardar_rede(page, 2500)
        time.sleep(0.5)

    nome_arq = re.sub(r"\W+", "_", rotulo)
    caminho_print = get_screenshots_dir() / f"debug_{nome_arq}.png"
    page.screenshot(path=str(caminho_print))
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


def esta_na_tela_login(page) -> bool:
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


def campo_item_por_rotulo(page, rotulo: str):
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


def marcar_checkbox_itens(page, log=None, on_frame=None):
    if log:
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

    aguardar_rede(page, 2500)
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
