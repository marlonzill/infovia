import queue
import threading
import time
from tkinter import filedialog, messagebox
import customtkinter as ctk
import pandas as pd

from config import APP_TITLE, carregar_preferencias, salvar_preferencias
from core.excel_handler import (
    carregar_e_validar_planilha,
    exportar_relatorio_excel,
    salvar_modelo_excel,
)
from core.execution_control import ExecutionController
from core.infovia_robot import executar_lote
from ui.components import LiveErpViewer, LiveLogPanel, MetricCard, QueuePreviewPanel
from ui.enderecos_tab import EnderecosWorkspace
from ui.sidebar import SidebarFrame
from ui.theme import COLORS, FONTS, aplicar_tema


MODO_METADADOS = {
    "cadastro": {
        "breadcrumb": "InfoVia Automações  /  Contratos  /  Novo Cadastro",
        "titulo": "Cadastrar Contratos",
        "subtitulo": "Importe a planilha de novos contratos (.xlsx) em aba única para criar lançamentos no ERP.",
        "btn_iniciar": "Iniciar Cadastro",
        "btn_modelo": "Modelo — Cadastro (.xlsx)",
        "modelo_arquivo": "modelo_contratos_aba_unica.xlsx",
    },
    "alteracao": {
        "breadcrumb": "InfoVia Automações  /  Contratos  /  Alteração",
        "titulo": "Alterar Contratos Existentes",
        "subtitulo": "Importe a planilha de ajustes (.xlsx) para reajustar mensalidades e incluir itens em contratos.",
        "btn_iniciar": "Iniciar Alteração",
        "btn_modelo": "Modelo — Alteração (.xlsx)",
        "modelo_arquivo": "modelo_alteracoes_aba_unica.xlsx",
    },
    "enderecos": {
        "breadcrumb": "InfoVia Automações  /  Participantes  /  Endereços",
        "titulo": "Conferência de Endereços",
        "subtitulo": "Carregue o PDF 'Relatório de Participantes', valide CNPJs na Receita Federal e atualize divergências.",
    },
}


class InfoViaDesktopApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.prefs = carregar_preferencias()
        tema_pref = self.prefs.get("tema", "Escuro")
        aplicar_tema("Dark" if tema_pref == "Escuro" else "Light")

        self.title(APP_TITLE)
        self.geometry("1360x840")
        self.minsize(1120, 720)
        self.configure(fg_color=COLORS["bg_canvas"])

        self._ui_queue: queue.Queue = queue.Queue()
        self._controller: ExecutionController | None = None
        self._worker_thread: threading.Thread | None = None
        self._executando = False
        self._inicio_ts: float | None = None

        self._modo_atual = "cadastro"
        self._estados_modo: dict[str, dict] = {
            "cadastro": self._novo_estado_contrato(),
            "alteracao": self._novo_estado_contrato(),
        }
        self._resultados: list[dict] = []

        self._construir_layout()
        self._aplicar_cabecalho_modo()
        self.after(60, self._processar_fila_ui)
        self.after(500, self._atualizar_cronometro)
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)

    @staticmethod
    def _novo_estado_contrato() -> dict:
        return {
            "caminho": None,
            "df": None,
            "grupos": [],
            "resultados": [],
            "df_resultado": None,
        }

    def _estado_atual(self) -> dict:
        if self._modo_atual not in self._estados_modo:
            self._estados_modo[self._modo_atual] = self._novo_estado_contrato()
        return self._estados_modo[self._modo_atual]

    def _construir_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Barra Lateral com navegação dedicada
        self.sidebar = SidebarFrame(
            self,
            empresas=self.prefs["empresas_salvas"],
            empresa_inicial=self.prefs.get("empresa_selecionada", "Segala Comércio"),
            tema_inicial=self.prefs.get("tema", "Escuro"),
            modo_inicial=self._modo_atual,
            on_change_modo=self._ao_trocar_modo,
            on_change_tema=self._ao_trocar_tema,
            on_change_empresa=self._ao_trocar_empresa,
            on_save_empresa=self._ao_salvar_empresa,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        # Área Principal
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, padx=24, pady=20, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        # 1. Cabeçalho contextual limpo (Breadcrumb + Título + Sessão ativa)
        topo = ctk.CTkFrame(main, fg_color="transparent")
        topo.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        topo.grid_columnconfigure(0, weight=1)

        self.lbl_breadcrumb = ctk.CTkLabel(
            topo,
            text="",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_breadcrumb.grid(row=0, column=0, sticky="w")

        self.lbl_titulo_principal = ctk.CTkLabel(
            topo,
            text="",
            font=FONTS["title"],
            text_color=COLORS["text_primary"],
            anchor="w",
        )
        self.lbl_titulo_principal.grid(row=1, column=0, sticky="w", pady=(2, 0))

        self.lbl_subtitulo = ctk.CTkLabel(
            topo,
            text="",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        )
        self.lbl_subtitulo.grid(row=2, column=0, sticky="w", pady=(2, 0))

        self.lbl_sessao_topo = ctk.CTkLabel(
            topo,
            text="",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="e",
        )
        self.lbl_sessao_topo.grid(row=0, column=1, rowspan=2, sticky="ne")
        self._atualizar_label_sessao()

        # Container Contratos (Cadastro / Alteração)
        self.frame_contratos = ctk.CTkFrame(main, fg_color="transparent")
        self.frame_contratos.grid(row=1, column=0, sticky="nsew")
        self.frame_contratos.grid_columnconfigure(0, weight=1)
        self.frame_contratos.grid_rowconfigure(2, weight=1)

        # Container Endereços (PDF Participantes)
        self.frame_enderecos = EnderecosWorkspace(
            main,
            sidebar=self.sidebar,
            on_lock_change=lambda travar: self.sidebar.definir_bloqueio_execucao(travar),
        )

        # 2. Barra de Arquivo + Modelo Contextual + Controles de Execução
        card_controle = ctk.CTkFrame(
            self.frame_contratos,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        card_controle.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        card_controle.grid_columnconfigure(0, weight=1)

        linha_arquivo = ctk.CTkFrame(card_controle, fg_color="transparent")
        linha_arquivo.grid(row=0, column=0, padx=16, pady=(14, 10), sticky="ew")
        linha_arquivo.grid_columnconfigure(2, weight=1)

        self.btn_escolher_arquivo = ctk.CTkButton(
            linha_arquivo,
            text="Selecionar Planilha (.xlsx)",
            height=38,
            width=195,
            fg_color=COLORS["bg_subtle"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["body_bold"],
            command=self._selecionar_planilha,
        )
        self.btn_escolher_arquivo.grid(row=0, column=0, padx=(0, 8))

        self.btn_baixar_modelo = ctk.CTkButton(
            linha_arquivo,
            text="Modelo — Cadastro (.xlsx)",
            height=38,
            width=185,
            fg_color="transparent",
            hover_color=COLORS["bg_subtle"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text_secondary"],
            font=FONTS["caption"],
            command=self._baixar_modelo_atual,
        )
        self.btn_baixar_modelo.grid(row=0, column=1, padx=(0, 12))

        self.lbl_arquivo = ctk.CTkLabel(
            linha_arquivo,
            text="Nenhum arquivo selecionado",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_arquivo.grid(row=0, column=2, sticky="ew")

        botoes_acao = ctk.CTkFrame(linha_arquivo, fg_color="transparent")
        botoes_acao.grid(row=0, column=3, sticky="e")

        self.btn_iniciar = ctk.CTkButton(
            botoes_acao,
            text="Iniciar Cadastro",
            height=38,
            width=160,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            font=FONTS["body_bold"],
            command=self._iniciar_execucao,
        )
        self.btn_iniciar.pack(side="left", padx=(0, 8))

        self.btn_pausar = ctk.CTkButton(
            botoes_acao,
            text="Pausar",
            height=38,
            width=96,
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._alternar_pausa,
        )
        self.btn_pausar.pack(side="left", padx=(0, 8))

        self.btn_cancelar = ctk.CTkButton(
            botoes_acao,
            text="Cancelar",
            height=38,
            width=96,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._cancelar_execucao,
        )
        self.btn_cancelar.pack(side="left")

        # Barra de Progresso
        linha_prog = ctk.CTkFrame(card_controle, fg_color="transparent")
        linha_prog.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")
        linha_prog.grid_columnconfigure(0, weight=1)

        info_prog = ctk.CTkFrame(linha_prog, fg_color="transparent")
        info_prog.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        info_prog.grid_columnconfigure(0, weight=1)

        self.lbl_status_prog = ctk.CTkLabel(
            info_prog,
            text="Aguardando planilha para iniciar.",
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        )
        self.lbl_status_prog.grid(row=0, column=0, sticky="w")

        self.lbl_tempo_pct = ctk.CTkLabel(
            info_prog,
            text="0%  ·  00:00",
            font=FONTS["mono"],
            text_color=COLORS["text_secondary"],
            anchor="e",
        )
        self.lbl_tempo_pct.grid(row=0, column=1, sticky="e")

        self.progress_bar = ctk.CTkProgressBar(
            linha_prog,
            height=10,
            corner_radius=5,
            progress_color=COLORS["accent"],
        )
        self.progress_bar.grid(row=1, column=0, sticky="ew")
        self.progress_bar.set(0.0)

        # 3. Indicadores Numéricos
        grid_metricas = ctk.CTkFrame(self.frame_contratos, fg_color="transparent")
        grid_metricas.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        for c in range(4):
            grid_metricas.grid_columnconfigure(c, weight=1, uniform="m")

        self.card_total = MetricCard(grid_metricas, "Contratos na Fila", "0")
        self.card_total.grid(row=0, column=0, sticky="ew", padx=(0, 10))

        self.card_itens = MetricCard(grid_metricas, "Total de Itens", "0")
        self.card_itens.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        self.card_sucesso = MetricCard(grid_metricas, "Concluídos com Sucesso", "0")
        self.card_sucesso.grid(row=0, column=2, sticky="ew", padx=(0, 10))

        self.card_erros = MetricCard(grid_metricas, "Falhas / Atenção", "0")
        self.card_erros.grid(row=0, column=3, sticky="ew")

        # 4. Abas de Trabalho (Fila / Execução Ao Vivo / Relatório)
        self.tabview = ctk.CTkTabview(
            self.frame_contratos,
            fg_color="transparent",
            segmented_button_fg_color=COLORS["bg_card"],
            segmented_button_selected_color=COLORS["accent"],
            segmented_button_unselected_color=COLORS["bg_card"],
        )
        self.tabview.grid(row=2, column=0, sticky="nsew")

        tab_fila = self.tabview.add("Fila da Planilha")
        tab_exec = self.tabview.add("Execução & Logs")
        tab_rel = self.tabview.add("Relatório Final")

        # Tab Fila
        tab_fila.grid_columnconfigure(0, weight=1)
        tab_fila.grid_rowconfigure(0, weight=1)
        self.preview_panel = QueuePreviewPanel(tab_fila)
        self.preview_panel.grid(row=0, column=0, sticky="nsew", pady=(6, 0))

        # Tab Execução & Logs
        tab_exec.grid_columnconfigure(0, weight=11)
        tab_exec.grid_columnconfigure(1, weight=10)
        tab_exec.grid_rowconfigure(0, weight=1)

        self.erp_viewer = LiveErpViewer(tab_exec)
        self.erp_viewer.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(6, 0))

        self.log_panel = LiveLogPanel(tab_exec)
        self.log_panel.grid(row=0, column=1, sticky="nsew", pady=(6, 0))

        # Tab Relatório Final
        tab_rel.grid_columnconfigure(0, weight=1)
        tab_rel.grid_rowconfigure(1, weight=1)

        rel_topo = ctk.CTkFrame(tab_rel, fg_color="transparent")
        rel_topo.grid(row=0, column=0, sticky="ew", pady=(8, 8))
        rel_topo.grid_columnconfigure(0, weight=1)

        self.lbl_rel_resumo = ctk.CTkLabel(
            rel_topo,
            text="O relatório será exibido aqui após a conclusão da execução.",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        )
        self.lbl_rel_resumo.grid(row=0, column=0, sticky="w")

        self.btn_exportar_rel = ctk.CTkButton(
            rel_topo,
            text="Exportar Relatório (.xlsx)",
            height=34,
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._exportar_relatorio,
        )
        self.btn_exportar_rel.grid(row=0, column=1, sticky="e")

        self.scroll_relatorio = ctk.CTkScrollableFrame(
            tab_rel,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            corner_radius=10,
        )
        self.scroll_relatorio.grid(row=1, column=0, sticky="nsew")
        self.scroll_relatorio.grid_columnconfigure(2, weight=1)
        self.scroll_relatorio.grid_columnconfigure(5, weight=2)

    # ==================== CABEÇALHO & TROCA DE MÓDULOS ====================

    def _atualizar_label_sessao(self):
        empresa, usuario, _ = self.sidebar.obter_credenciais()
        self.lbl_sessao_topo.configure(
            text=f"{empresa}  ·  {usuario or 'usuário não informado'}"
        )

    def _aplicar_cabecalho_modo(self):
        meta = MODO_METADADOS[self._modo_atual]
        self.lbl_breadcrumb.configure(text=meta["breadcrumb"])
        self.lbl_titulo_principal.configure(text=meta["titulo"])
        self.lbl_subtitulo.configure(text=meta["subtitulo"])
        self.sidebar.definir_modo_ativo(self._modo_atual)

        if self._modo_atual in ("cadastro", "alteracao"):
            self.btn_iniciar.configure(text=meta["btn_iniciar"])
            self.btn_baixar_modelo.configure(text=meta["btn_modelo"])
            self._restaurar_visao_contrato()

    def _restaurar_visao_contrato(self):
        est = self._estado_atual()
        caminho = est["caminho"]
        grupos = est["grupos"]
        df_res = est["df_resultado"]

        if caminho and grupos:
            nome_arq = caminho.replace("\\", "/").split("/")[-1]
            self.lbl_arquivo.configure(text=nome_arq, text_color=COLORS["text_primary"])
            total_itens = sum(len(g["itens"]) for g in grupos)
            self.card_total.set_value(str(len(grupos)))
            self.card_itens.set_value(str(total_itens))
            self.lbl_status_prog.configure(text=f"Planilha pronta ({len(grupos)} contratos na fila).")
            self.preview_panel.atualizar_fila(grupos, self._modo_atual)
        else:
            self.lbl_arquivo.configure(text="Nenhum arquivo selecionado", text_color=COLORS["text_muted"])
            self.card_total.set_value("0")
            self.card_itens.set_value("0")
            self.lbl_status_prog.configure(text="Aguardando planilha para iniciar.")
            self.preview_panel.atualizar_fila([], self._modo_atual)

        self.progress_bar.set(0.0)
        self.lbl_tempo_pct.configure(text="0%  ·  00:00")

        if df_res is not None and not df_res.empty:
            sucessos = len(df_res[df_res["Status"] == "Sucesso"])
            erros = len(df_res[df_res["Status"] != "Sucesso"])
            self.card_sucesso.set_value(str(sucessos), COLORS["success"])
            self.card_erros.set_value(
                str(erros), COLORS["danger"] if erros > 0 else COLORS["text_primary"]
            )
            self._renderizar_relatorio(df_res)
            self.btn_exportar_rel.configure(state="normal")
        else:
            self.card_sucesso.set_value("0", COLORS["success"])
            self.card_erros.set_value("0", COLORS["text_primary"])
            self._limpar_tabela_relatorio()
            self.lbl_rel_resumo.configure(
                text="O relatório será exibido aqui após a conclusão da execução."
            )
            self.btn_exportar_rel.configure(state="disabled")

        self.tabview.set("Fila da Planilha")

    def _ao_trocar_tema(self, valor: str):
        aplicar_tema("Dark" if valor == "Escuro" else "Light")
        self.prefs["tema"] = valor
        salvar_preferencias(self.prefs)

    def _ao_trocar_empresa(self, empresa: str):
        self.prefs["empresa_selecionada"] = empresa
        salvar_preferencias(self.prefs)
        self._atualizar_label_sessao()

    def _ao_salvar_empresa(self, empresa: str, usuario: str, senha: str):
        self.prefs["empresas_salvas"][empresa] = {"usuario": usuario, "senha": senha}
        self.prefs["empresa_selecionada"] = empresa
        salvar_preferencias(self.prefs)
        self._atualizar_label_sessao()

    def _ao_trocar_modo(self, novo_modo: str):
        if self._executando or self.frame_enderecos.esta_executando():
            messagebox.showwarning("Em execução", "Não é possível trocar de módulo durante uma execução ativa.")
            return

        if novo_modo == self._modo_atual:
            return

        self._modo_atual = novo_modo

        if novo_modo == "enderecos":
            self.frame_contratos.grid_forget()
            self.frame_enderecos.grid(row=1, column=0, sticky="nsew")
        else:
            self.frame_enderecos.grid_forget()
            self.frame_contratos.grid(row=1, column=0, sticky="nsew")

        self._aplicar_cabecalho_modo()

    # ==================== PLANILHAS & MODELOS ====================

    def _baixar_modelo_atual(self):
        modo = self._modo_atual if self._modo_atual in ("cadastro", "alteracao") else "cadastro"
        meta = MODO_METADADOS[modo]
        caminho = filedialog.asksaveasfilename(
            title=f"Salvar {meta['btn_modelo']}",
            defaultextension=".xlsx",
            initialfile=meta["modelo_arquivo"],
            filetypes=[("Planilha Excel", "*.xlsx")],
        )
        if not caminho:
            return
        try:
            salvar_modelo_excel(caminho, modo)
            messagebox.showinfo("Modelo Salvo", f"Planilha modelo salva em:\n{caminho}")
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível salvar o modelo: {e}")

    def _selecionar_planilha(self):
        caminho = filedialog.askopenfilename(
            title="Selecionar Planilha Excel (.xlsx)",
            filetypes=[("Planilhas Excel", "*.xlsx *.xls")],
        )
        if not caminho:
            return
        self._carregar_planilha(caminho)

    def _carregar_planilha(self, caminho: str):
        try:
            df, grupos = carregar_e_validar_planilha(caminho, self._modo_atual)
        except Exception as e:
            messagebox.showerror("Erro na Planilha", str(e))
            return

        est = self._estado_atual()
        est["caminho"] = caminho
        est["df"] = df
        est["grupos"] = grupos
        est["resultados"] = []
        est["df_resultado"] = None

        self._restaurar_visao_contrato()

    # ==================== CONTROLE DE EXECUÇÃO ====================

    def _iniciar_execucao(self):
        if self._executando:
            return

        est = self._estado_atual()
        if est["df"] is None or not est["grupos"]:
            messagebox.showwarning("Planilha", "Selecione uma planilha Excel válida antes de iniciar.")
            return

        empresa, usuario, senha = self.sidebar.obter_credenciais()
        if not usuario or not senha:
            messagebox.showwarning("Credenciais", "Preencha Usuário e Senha na barra lateral antes de iniciar.")
            return

        self.prefs["empresa_selecionada"] = empresa
        self.prefs["modo_navegador"] = "Oculto" if self.sidebar.navegador_oculto() else "Visível"
        salvar_preferencias(self.prefs)
        self._atualizar_label_sessao()

        self._executando = True
        self._inicio_ts = time.time()
        self._resultados = []
        est["resultados"] = []
        est["df_resultado"] = None

        self.card_sucesso.set_value("0", COLORS["success"])
        self.card_erros.set_value("0", COLORS["text_primary"])
        self.log_panel.limpar()
        self.erp_viewer.resetar()
        self._limpar_tabela_relatorio()
        self.btn_exportar_rel.configure(state="disabled")

        self.btn_iniciar.configure(state="disabled")
        self.btn_escolher_arquivo.configure(state="disabled")
        self.btn_baixar_modelo.configure(state="disabled")
        self.sidebar.definir_bloqueio_execucao(True)
        self.btn_pausar.configure(state="normal", text="Pausar")
        self.btn_cancelar.configure(state="normal")

        self.tabview.set("Execução & Logs")

        self._controller = ExecutionController(
            on_log=lambda msg, lvl: self._ui_queue.put(("log", msg, lvl)),
            on_progress=lambda pct, txt: self._ui_queue.put(("progress", pct, txt)),
            on_frame=lambda img: self._ui_queue.put(("frame", img)),
            on_status=lambda st: self._ui_queue.put(("status", st)),
            on_result_row=lambda row: self._ui_queue.put(("result_row", row)),
        )

        ocultar = self.sidebar.navegador_oculto()
        modo_exec = self._modo_atual
        df_copia = est["df"].copy()

        def worker():
            try:
                df_res = executar_lote(
                    modo=modo_exec,
                    usuario=usuario,
                    senha=senha,
                    df_planilha=df_copia,
                    controller=self._controller,
                    headless=ocultar,
                )
                self._ui_queue.put(("done", df_res, None))
            except Exception as err:
                self._ui_queue.put(("done", pd.DataFrame(self._resultados), str(err)))

        self._worker_thread = threading.Thread(target=worker, daemon=True)
        self._worker_thread.start()

    def _alternar_pausa(self):
        if not self._controller or not self._executando:
            return
        if self._controller.is_paused:
            self._controller.resume()
            self.btn_pausar.configure(text="Pausar", fg_color=COLORS["warning"])
        else:
            self._controller.pause()
            self.btn_pausar.configure(text="Retomar", fg_color=COLORS["success"])

    def _cancelar_execucao(self):
        if not self._controller or not self._executando:
            return
        if messagebox.askyesno("Cancelar Execução", "Deseja realmente cancelar o processamento atual?"):
            self.btn_pausar.configure(state="disabled")
            self.btn_cancelar.configure(state="disabled")
            self._controller.cancel()

    def _processar_fila_ui(self):
        try:
            while True:
                evento = self._ui_queue.get_nowait()
                tipo = evento[0]

                if tipo == "log":
                    _, msg, lvl = evento
                    self.log_panel.adicionar_log(msg, lvl)

                elif tipo == "progress":
                    _, pct, txt = evento
                    self.progress_bar.set(pct)
                    self.lbl_status_prog.configure(text=txt)
                    self._atualizar_label_tempo(pct)

                elif tipo == "frame":
                    _, img_bytes = evento
                    self.erp_viewer.atualizar_imagem(img_bytes)

                elif tipo == "result_row":
                    _, row = evento
                    self._resultados.append(row)
                    self._estado_atual()["resultados"].append(row)
                    sucessos = sum(1 for r in self._resultados if r["Status"] == "Sucesso")
                    erros = sum(1 for r in self._resultados if r["Status"] != "Sucesso")
                    self.card_sucesso.set_value(str(sucessos), COLORS["success"])
                    self.card_erros.set_value(
                        str(erros), COLORS["danger"] if erros > 0 else COLORS["text_primary"]
                    )

                elif tipo == "done":
                    _, df_res, erro_fatal = evento
                    self._finalizar_execucao(df_res, erro_fatal)

        except queue.Empty:
            pass
        finally:
            self.after(60, self._processar_fila_ui)

    def _atualizar_cronometro(self):
        if self._executando and self._inicio_ts is not None:
            pct = self.progress_bar.get()
            self._atualizar_label_tempo(pct)
        self.after(500, self._atualizar_cronometro)

    def _atualizar_label_tempo(self, pct: float):
        decorrido = int(time.time() - self._inicio_ts) if self._inicio_ts else 0
        mins, segs = divmod(decorrido, 60)
        self.lbl_tempo_pct.configure(text=f"{int(pct * 100)}%  ·  {mins:02d}:{segs:02d}")

    def _finalizar_execucao(self, df_res: pd.DataFrame, erro_fatal: str | None):
        self._executando = False
        self._estado_atual()["df_resultado"] = df_res

        self.btn_iniciar.configure(state="normal")
        self.btn_escolher_arquivo.configure(state="normal")
        self.btn_baixar_modelo.configure(state="normal")
        self.sidebar.definir_bloqueio_execucao(False)
        self.btn_pausar.configure(state="disabled", text="Pausar", fg_color=COLORS["warning"])
        self.btn_cancelar.configure(state="disabled")

        if erro_fatal:
            self.log_panel.adicionar_log(f"❌ Erro fatal na execução: {erro_fatal}", "error")
            self.lbl_status_prog.configure(text=f"Interrompido: {erro_fatal}")
            messagebox.showerror("Erro na Execução", erro_fatal)
        else:
            sucessos = len(df_res[df_res["Status"] == "Sucesso"]) if not df_res.empty else 0
            falhas = len(df_res[df_res["Status"] != "Sucesso"]) if not df_res.empty else 0
            self.lbl_rel_resumo.configure(
                text=f"Resumo: {sucessos} concluídos com sucesso · {falhas} com erro/atenção."
            )

        if not df_res.empty:
            self._renderizar_relatorio(df_res)
            self.btn_exportar_rel.configure(state="normal")
            if not erro_fatal:
                self.tabview.set("Relatório Final")

    def _limpar_tabela_relatorio(self):
        for w in self.scroll_relatorio.winfo_children():
            w.destroy()

    def _renderizar_relatorio(self, df_res: pd.DataFrame):
        self._limpar_tabela_relatorio()
        colunas = ["Linha", "Contrato", "Cliente", "Itens", "Status", "Detalhes"]
        for c_i, col in enumerate(colunas):
            ctk.CTkLabel(
                self.scroll_relatorio,
                text=col,
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
                anchor="w",
            ).grid(row=0, column=c_i, padx=10, pady=(8, 6), sticky="ew")

        for r_i, (_, row) in enumerate(df_res.iterrows(), start=1):
            status = str(row.get("Status", ""))
            cor_status = (
                COLORS["success"]
                if status == "Sucesso"
                else COLORS["warning"] if status == "Cancelado" else COLORS["danger"]
            )
            vals = [
                str(row.get("Linha", "")),
                str(row.get("Contrato", "")),
                str(row.get("Cliente", ""))[:38],
                str(row.get("Qtd Itens", "")),
                status,
                str(row.get("Detalhes", ""))[:70],
            ]
            for c_i, texto in enumerate(vals):
                ctk.CTkLabel(
                    self.scroll_relatorio,
                    text=texto,
                    font=FONTS["mono"] if c_i in (0, 1, 3) else FONTS["body"],
                    text_color=cor_status if c_i == 4 else COLORS["text_primary"],
                    anchor="w",
                ).grid(row=r_i, column=c_i, padx=10, pady=4, sticky="ew")

    def _exportar_relatorio(self):
        df_res = self._estado_atual().get("df_resultado")
        if df_res is None or df_res.empty:
            return
        nome_padrao = f"relatorio_{self._modo_atual}_{time.strftime('%Y%m%d_%H%M%S')}.xlsx"
        caminho = filedialog.asksaveasfilename(
            title="Salvar Relatório Final",
            defaultextension=".xlsx",
            initialfile=nome_padrao,
            filetypes=[("Planilha Excel", "*.xlsx")],
        )
        if not caminho:
            return
        try:
            exportar_relatorio_excel(df_res, caminho)
            messagebox.showinfo("Relatório Salvo", f"Relatório exportado em:\n{caminho}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar relatório: {e}")

    def _ao_fechar(self):
        if self._executando or self.frame_enderecos.esta_executando():
            if not messagebox.askyesno(
                "Execução em Andamento",
                "A automação ainda está rodando. Deseja cancelar e fechar o aplicativo?",
            ):
                return
            if self._controller:
                self._controller.cancel()
            self.frame_enderecos.solicitar_cancelamento()
        self.destroy()
