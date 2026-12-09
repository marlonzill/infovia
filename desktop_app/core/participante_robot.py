import re
import time
import pandas as pd
from playwright.sync_api import sync_playwright

from config import MAX_ERROS_SEGUIDOS, TIMEOUT_MS, URL_LISTA_PARTICIPANTES, get_screenshots_dir
from core.erp_selectors import (
    aguardar_rede,
    preencher_select_por_rotulo,
    verificar_alertas_erro_erp,
)
from core.execution_control import ExecutionCancelledError, ExecutionController
from core.formatters import limpar_codigo, normalizar_texto, tem_valor
from core.infovia_robot import _iniciar_navegador, login
from core.pdf_participantes import ParticipantePDF


def ir_para_lista_participantes(page, controller: ExecutionController):
    controller.checkpoint()
    controller.log("→ Abrindo cadastro/consulta de Participantes no ERP...", "info")
    page.goto(URL_LISTA_PARTICIPANTES, wait_until="domcontentloaded")
    try:
        page.get_by_role("button", name="Consultar").first.wait_for(state="visible", timeout=8000)
        time.sleep(0.4)
        controller.emit_frame(page)
        return
    except Exception:
        controller.log("  URL direta não abriu. Navegando pelo menu do sistema...", "info")

    menus = [
        ("Cadastros", "Participantes", "Consultar"),
        ("Cadastro", "Participante", "Consultar"),
        ("Cadastros", "Pessoas", "Consultar"),
        ("Geral", "Participantes", "Consultar"),
        ("Faturamento", "Clientes", "Consultar"),
    ]
    for trio in menus:
        for nome in trio:
            controller.checkpoint()
            item = page.locator("a:visible, span:visible").filter(has_text=re.compile(rf"^\s*{re.escape(nome)}\s*$", re.IGNORECASE)).first
            try:
                if item.count():
                    item.click(timeout=3500)
                    time.sleep(0.35)
                    controller.emit_frame(page)
            except Exception:
                pass
        try:
            page.get_by_role("button", name="Consultar").first.wait_for(state="visible", timeout=4000)
            controller.emit_frame(page)
            return
        except Exception:
            continue

    raise RuntimeError(
        "Não foi possível abrir a tela de Participantes automaticamente. Verifique URL_LISTA_PARTICIPANTES em config.py."
    )


def filtrar_participante_por_codigo(page, codigo: str, controller: ExecutionController):
    controller.checkpoint()
    cod_limpo = limpar_codigo(codigo)
    controller.log(f"  → Localizando participante código {cod_limpo}...", "info")

    filtro_cod = page.locator(
        "table thead input, .ui-datatable thead input, .ui-datatable-header input, th input"
    ).filter(has=page.locator("xpath=ancestor::th[contains(.,'Código') or contains(.,'Codigo')]")).first

    if not filtro_cod.count():
        filtro_cod = page.locator("table thead input:visible, .ui-datatable thead input:visible").first

    filtro_cod.wait_for(state="visible", timeout=6000)
    filtro_cod.click()
    filtro_cod.fill("")
    time.sleep(0.1)
    filtro_cod.press_sequentially(cod_limpo, delay=25)
    time.sleep(0.5)
    aguardar_rede(page, 4000)

    try:
        btn_consultar = page.get_by_role("button", name="Consultar").first
        if btn_consultar.is_visible(timeout=500):
            btn_consultar.click()
            aguardar_rede(page, 4000)
    except Exception:
        pass

    time.sleep(0.4)
    controller.emit_frame(page)


def abrir_edicao_participante(page, codigo: str, nome: str, controller: ExecutionController):
    linhas = page.locator("tbody.ui-datatable-data tr:visible, .ui-datatable-data tr:visible")
    linhas.first.wait_for(state="visible", timeout=8000)
    total = linhas.count()
    cod_limpo = limpar_codigo(codigo)
    nome_norm = normalizar_texto(nome)

    linha_alvo = None
    for i in range(total):
        txt = linhas.nth(i).inner_text()
        txt_norm = normalizar_texto(txt)
        if "nenhum registro" in txt_norm:
            continue
        if re.search(rf"(?<!\d){re.escape(cod_limpo)}(?!\d)", txt):
            linha_alvo = linhas.nth(i)
            break
        if nome_norm[:12] and nome_norm[:12] in txt_norm:
            linha_alvo = linhas.nth(i)
            break

    if linha_alvo is None:
        if total == 1 and "nenhum registro" not in normalizar_texto(linhas.first.inner_text()):
            linha_alvo = linhas.first
        else:
            raise RuntimeError(f"Participante código '{cod_limpo}' não encontrado na tabela.")

    controller.log("  → Abrindo edição do participante (•••)...", "info")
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
    aguardar_rede(page, 6000)
    time.sleep(0.7)
    controller.emit_frame(page)


def _preencher_input_por_rotulos(page, rotulos: list[str], valor: str, pressionar_tab: bool = False) -> bool:
    if not tem_valor(valor):
        return False

    for rotulo in rotulos:
        padrao = re.compile(rf"^\s*{re.escape(rotulo)}\s*\*?\s*:?\s*$", re.IGNORECASE)
        lbl = page.locator("label:visible, span:visible").filter(has_text=padrao).first
        try:
            if not lbl.count():
                continue
            campo = lbl.locator(
                "xpath=following::input[not(@type='hidden') and not(@type='submit') and not(@type='button')][1]"
            ).first
            if campo.count() and campo.is_visible(timeout=1000):
                campo.scroll_into_view_if_needed()
                campo.click()
                campo.press("Control+A")
                campo.press("Backspace")
                campo.fill(str(valor).strip())
                if pressionar_tab:
                    campo.press("Tab")
                    aguardar_rede(page, 2500)
                time.sleep(0.15)
                return True
        except Exception:
            continue
    return False


def _preencher_select_se_existir(page, rotulos: list[str], valor: str, controller: ExecutionController) -> bool:
    if not tem_valor(valor):
        return False
    for rotulo in rotulos:
        try:
            preencher_select_por_rotulo(
                page,
                rotulo,
                valor,
                log=lambda m: controller.log(m, "info"),
                on_frame=controller.emit_frame,
                controller=controller,
            )
            return True
        except Exception:
            continue
    return False


def atualizar_endereco_participante(page, participante: ParticipantePDF, controller: ExecutionController):
    controller.checkpoint()
    rec = participante.endereco_receita
    if rec is None:
        raise ValueError("Participante sem endereço consultado da Receita.")

    controller.log(
        f"=== Atualizando Endereço: Cód. {participante.codigo} | {participante.nome} ===",
        "info",
    )

    ir_para_lista_participantes(page, controller)
    filtrar_participante_por_codigo(page, participante.codigo, controller)
    abrir_edicao_participante(page, participante.codigo, participante.nome, controller)

    # Caso exista aba específica 'Endereço' / 'Endereços' no formulário PrimeFaces
    try:
        aba_end = page.locator(".ui-tabs-nav a:visible, [role='tab']:visible").filter(
            has_text=re.compile(r"Endere[çc]o", re.IGNORECASE)
        ).first
        if aba_end.count():
            aba_end.click()
            time.sleep(0.4)
            controller.emit_frame(page)
    except Exception:
        pass

    if rec.cep:
        _preencher_input_por_rotulos(page, ["CEP"], rec.cep, pressionar_tab=True)
        time.sleep(0.4)

    _preencher_input_por_rotulos(page, ["Logradouro", "Endereço", "Endereco", "Rua"], rec.logradouro)
    _preencher_input_por_rotulos(page, ["Número", "Numero", "N°", "Nº"], rec.numero)
    if rec.complemento:
        _preencher_input_por_rotulos(page, ["Complemento"], rec.complemento)
    _preencher_input_por_rotulos(page, ["Bairro"], rec.bairro)

    if rec.uf:
        if not _preencher_select_se_existir(page, ["UF", "Estado"], rec.uf, controller):
            _preencher_input_por_rotulos(page, ["UF", "Estado"], rec.uf)

    if rec.municipio:
        if not _preencher_select_se_existir(page, ["Município", "Municipio", "Cidade"], rec.municipio, controller):
            _preencher_input_por_rotulos(page, ["Município", "Municipio", "Cidade"], rec.municipio)

    controller.emit_frame(page)
    controller.checkpoint()
    controller.log("  → Salvando alterações do participante...", "info")
    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.2)

    btn_salvar = page.get_by_role("button", name=re.compile(r"Alterar|Salvar", re.IGNORECASE)).first
    btn_salvar.wait_for(state="visible", timeout=6000)
    btn_salvar.click()
    aguardar_rede(page, 6000)
    time.sleep(0.9)
    controller.emit_frame(page)

    erro_erp = verificar_alertas_erro_erp(page)
    if erro_erp:
        raise RuntimeError(f"Erro do ERP ao salvar participante: {erro_erp}")

    controller.log(f"  ✓ Participante {participante.codigo} atualizado com sucesso!", "success")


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
        browser = _iniciar_navegador(p, headless=headless, log=controller.log)
        context = browser.new_context(viewport={"width": 1366, "height": 860})
        page = context.new_page()
        page.set_default_timeout(TIMEOUT_MS)

        try:
            controller.progress(0.02, "Realizando login no ERP InfoVia...")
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
                        "Detalhes": "Endereço atualizado no ERP InfoVia",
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
                        controller.emit_frame(page)
                        nome_print = f"erro_participante_{re.sub(r'[^0-9A-Za-z]+', '_', part.codigo)}.png"
                        page.screenshot(path=str(get_screenshots_dir() / nome_print))
                    except Exception:
                        pass

                    if seguidas >= MAX_ERROS_SEGUIDOS:
                        controller.log(
                            f"⚠ {seguidas} erros seguidos. Atualização de endereços pausada por segurança.",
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
                browser.close()
            except Exception:
                pass
            controller.finish(cancelled=cancelado)

    return pd.DataFrame(resultados)
