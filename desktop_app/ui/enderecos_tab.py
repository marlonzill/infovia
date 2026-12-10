import queue
import threading
import time
from tkinter import filedialog, messagebox
import customtkinter as ctk
import pandas as pd

from core.excel_handler import exportar_relatorio_excel
from core.execution_control import ExecutionController
from core.participante_robot import executar_atualizacao_enderecos_erp
from core.pdf_participantes import (
    ParticipantePDF,
    carregar_sessao_enderecos,
    extrair_participantes_pdf,
    salvar_sessao_enderecos,
)
from core.receita_api import consultar_lote_receita
from ui.components import LiveErpViewer, LiveLogPanel, MetricCard
from ui.theme import COLORS, FONTS


class EnderecosWorkspace(ctk.CTkFrame):
    def __init__(self, master, sidebar, on_lock_change=None, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.sidebar = sidebar
        self.on_lock_change = on_lock_change

        self._ui_queue: queue.Queue = queue.Queue()
        self._controller: ExecutionController | None = None
        self._executando = False
        self._inicio_ts: float | None = None
        self._caminho_pdf: str = ""
        self._participantes: list[ParticipantePDF] = []

        self._construir_ui()
        self.after(70, self._processar_fila)
        self.after(500, self._atualizar_cronometro)

    def _construir_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Barra de controle superior
        card_top = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        card_top.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        card_top.grid_columnconfigure(0, weight=1)

        row_arq = ctk.CTkFrame(card_top, fg_color="transparent")
        row_arq.grid(row=0, column=0, padx=16, pady=(14, 8), sticky="ew")
        row_arq.grid_columnconfigure(1, weight=1)

        self.btn_pdf = ctk.CTkButton(
            row_arq,
            text="Selecionar PDF (Participantes)",
            height=38,
            width=215,
            fg_color=COLORS["bg_subtle"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["body_bold"],
            command=self._selecionar_pdf,
        )
        self.btn_pdf.grid(row=0, column=0, padx=(0, 12))

        self.lbl_pdf = ctk.CTkLabel(
            row_arq,
            text="Nenhum PDF carregado (Relatório de Participantes)",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_pdf.grid(row=0, column=1, sticky="ew")

        controles_exec = ctk.CTkFrame(row_arq, fg_color="transparent")
        controles_exec.grid(row=0, column=2, sticky="e")

        self.btn_pausar = ctk.CTkButton(
            controles_exec,
            text="Pausar",
            height=38,
            width=92,
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._alternar_pausa,
        )
        self.btn_pausar.pack(side="left", padx=(0, 8))

        self.btn_cancelar = ctk.CTkButton(
            controles_exec,
            text="Cancelar",
            height=38,
            width=96,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._cancelar,
        )
        self.btn_cancelar.pack(side="left")

        # Linha 2: Fluxo em etapas claras
        row_etapas = ctk.CTkFrame(card_top, fg_color="transparent")
        row_etapas.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="ew")

        self.btn_consultar = ctk.CTkButton(
            row_etapas,
            text="1. Consultar Receita Federal",
            height=36,
            width=205,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._iniciar_consulta_receita,
        )
        self.btn_consultar.pack(side="left", padx=(0, 8))

        self.btn_atualizar_erp = ctk.CTkButton(
            row_etapas,
            text="2. Atualizar Divergentes no InfoVia",
            height=36,
            width=265,
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=self._acao_botao_atualizar_ou_continuar,
        )
        self.btn_atualizar_erp.pack(side="left", padx=(0, 8))

        self.btn_reprocessar_erros = ctk.CTkButton(
            row_etapas,
            text="Reprocessar Só Erros (0)",
            height=36,
            width=190,
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            font=FONTS["body_bold"],
            state="disabled",
            command=lambda: self._iniciar_atualizacao_erp(modo_fila="erros"),
        )
        self.btn_reprocessar_erros.pack(side="left")

        # Barra de Progresso
        row_prog = ctk.CTkFrame(card_top, fg_color="transparent")
        row_prog.grid(row=2, column=0, padx=16, pady=(0, 14), sticky="ew")
        row_prog.grid_columnconfigure(0, weight=1)

        info = ctk.CTkFrame(row_prog, fg_color="transparent")
        info.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        info.grid_columnconfigure(0, weight=1)

        self.lbl_prog = ctk.CTkLabel(
            info,
            text="Selecione o PDF 'Relatório de Participantes' gerado pelo InfoVia.",
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        )
        self.lbl_prog.grid(row=0, column=0, sticky="w")

        self.lbl_tempo = ctk.CTkLabel(
            info,
            text="0%  ·  00:00",
            font=FONTS["mono"],
            text_color=COLORS["text_secondary"],
            anchor="e",
        )
        self.lbl_tempo.grid(row=0, column=1, sticky="e")

        self.progress = ctk.CTkProgressBar(row_prog, height=10, corner_radius=5, progress_color=COLORS["accent"])
        self.progress.grid(row=1, column=0, sticky="ew")
        self.progress.set(0.0)

        # Métricas
        grid_m = ctk.CTkFrame(self, fg_color="transparent")
        grid_m.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        for i in range(4):
            grid_m.grid_columnconfigure(i, weight=1, uniform="me")

        self.m_total = MetricCard(grid_m, "Participantes no PDF", "0")
        self.m_total.grid(row=0, column=0, sticky="ew", padx=(0, 10))

        self.m_pf = MetricCard(grid_m, "Ignorados (Pessoa Física)", "0")
        self.m_pf.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        self.m_pj = MetricCard(grid_m, "Jurídicas Válidas", "0")
        self.m_pj.grid(row=0, column=2, sticky="ew", padx=(0, 10))

        self.m_div = MetricCard(grid_m, "Divergentes (Atualizar)", "0")
        self.m_div.grid(row=0, column=3, sticky="ew")

        # Sub-abas de trabalho
        self.tabs = ctk.CTkTabview(
            self,
            fg_color="transparent",
            segmented_button_fg_color=COLORS["bg_card"],
            segmented_button_selected_color=COLORS["accent"],
            segmented_button_unselected_color=COLORS["bg_card"],
        )
        self.tabs.grid(row=2, column=0, sticky="nsew")

        tab_lista = self.tabs.add("Participantes Extraídos")
        tab_exec = self.tabs.add("Execução & Logs")

        tab_lista.grid_columnconfigure(0, weight=1)
        tab_lista.grid_rowconfigure(1, weight=1)

        barra_lista = ctk.CTkFrame(tab_lista, fg_color="transparent")
        barra_lista.grid(row=0, column=0, sticky="ew", pady=(6, 8))
        barra_lista.grid_columnconfigure(0, weight=1)

        self.var_filtro_status = ctk.StringVar(value="Todos")
        self.seg_filtro = ctk.CTkSegmentedButton(
            barra_lista,
            values=["Todos", "Divergentes", "Com Erro", "Jurídicas", "Ignorados (PF)"],
            variable=self.var_filtro_status,
            command=lambda _: self._renderizar_tabela(),
            height=30,
            font=FONTS["caption"],
        )
        self.seg_filtro.grid(row=0, column=0, sticky="w")

        self.btn_exportar = ctk.CTkButton(
            barra_lista,
            text="Exportar Conferência (.xlsx)",
            height=32,
            fg_color=COLORS["bg_card"],
            hover_color=COLORS["border"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["caption"],
            state="disabled",
            command=self._exportar_excel,
        )
        self.btn_exportar.grid(row=0, column=1, sticky="e")

        self.scroll_lista = ctk.CTkScrollableFrame(
            tab_lista,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            corner_radius=10,
        )
        self.scroll_lista.grid(row=1, column=0, sticky="nsew")
        self.scroll_lista.grid_columnconfigure(1, weight=1)
        self.scroll_lista.grid_columnconfigure(4, weight=2)

        tab_exec.grid_columnconfigure(0, weight=11)
        tab_exec.grid_columnconfigure(1, weight=10)
        tab_exec.grid_rowconfigure(0, weight=1)

        self.erp_viewer = LiveErpViewer(tab_exec)
        self.erp_viewer.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(6, 0))

        self.log_panel = LiveLogPanel(tab_exec)
        self.log_panel.grid(row=0, column=1, sticky="nsew", pady=(6, 0))

    def esta_executando(self) -> bool:
        return self._executando

    def _selecionar_pdf(self):
        caminho = filedialog.askopenfilename(
            title="Selecionar Relatório de Participantes (.pdf)",
            filetypes=[("Arquivos PDF", "*.pdf")],
        )
        if not caminho:
            return
        try:
            participantes = extrair_participantes_pdf(caminho)
        except Exception as e:
            messagebox.showerror("Erro ao ler PDF", f"Não foi possível extrair os participantes:\n{e}")
            return

        if not participantes:
            messagebox.showwarning(
                "PDF sem registros",
                "Nenhum bloco de participante reconhecido no PDF.\nVerifique se o arquivo é o 'Relatório de Participantes' do InfoVia.",
            )
            return

        self._caminho_pdf = caminho
        self._participantes = participantes
        nome = caminho.replace("\\", "/").split("/")[-1]
        self.lbl_pdf.configure(text=nome, text_color=COLORS["text_primary"])

        resumo_cache = carregar_sessao_enderecos(caminho, self._participantes)
        if resumo_cache is not None:
            restaurar = messagebox.askyesno(
                "Continuar Sessão Anterior",
                f"Encontramos uma conferência salva para este PDF:\n"
                f"• {resumo_cache['consultados']} consultados na Receita Federal\n"
                f"• {resumo_cache['atualizados']} já atualizados/conferidos\n"
                f"• {resumo_cache['pendentes']} divergentes/erros pendentes\n\n"
                "Deseja restaurar o progresso anterior para continuar de onde parou?",
            )
            if not restaurar:
                self._participantes = extrair_participantes_pdf(caminho)

        self._atualizar_metricas()
        self._renderizar_tabela()

        pj_pendentes = sum(
            1 for p in self._participantes if p.status in ("Aguardando Consulta", "Erro Consulta CNPJ")
        )
        divs = self._contar_divergentes()
        erros = self._contar_erros_erp()
        self._atualizar_botoes_acao()
        self.btn_exportar.configure(state="normal")
        if divs > 0 or erros > 0:
            self.lbl_prog.configure(
                text=f"Sessão restaurada: {divs} divergente(s) e {erros} erro(s) prontos para continuar no InfoVia."
            )
        else:
            self.lbl_prog.configure(
                text=f"PDF lido: {len(self._participantes)} participantes ({pj_pendentes} Jurídicas aptas para consulta)."
            )
        self.progress.set(0.0)
        self.tabs.set("Participantes Extraídos")

    def _contar_divergentes(self) -> int:
        return sum(
            1
            for p in self._participantes
            if p.selecionado and p.endereco_receita is not None and p.status == "Divergente (Atualizar)"
        )

    def _contar_erros_erp(self) -> int:
        return sum(
            1
            for p in self._participantes
            if p.selecionado and p.endereco_receita is not None and p.status == "Erro ERP"
        )

    def _atualizar_botoes_acao(self):
        pj_pendentes = sum(
            1 for p in self._participantes if p.status in ("Aguardando Consulta", "Erro Consulta CNPJ")
        )
        divs = self._contar_divergentes()
        erros = self._contar_erros_erp()

        if erros > 0 and divs > 0:
            self.btn_atualizar_erp.configure(text=f"2. Continuar Faltantes + Erros ({divs + erros})")
        elif divs > 0:
            self.btn_atualizar_erp.configure(text=f"2. Atualizar Divergentes ({divs})")
        else:
            self.btn_atualizar_erp.configure(text="2. Atualizar Divergentes no InfoVia")

        self.btn_reprocessar_erros.configure(text=f"Reprocessar Só Erros ({erros})")
        if self._executando:
            self.btn_consultar.configure(state="disabled")
            self.btn_atualizar_erp.configure(state="disabled")
            self.btn_reprocessar_erros.configure(state="disabled")
        else:
            self.btn_consultar.configure(state="normal" if pj_pendentes > 0 else "disabled")
            self.btn_atualizar_erp.configure(state="normal" if (divs > 0 or erros > 0) else "disabled")
            self.btn_reprocessar_erros.configure(state="normal" if erros > 0 else "disabled")

    def _atualizar_metricas(self):
        total = len(self._participantes)
        pf = sum(1 for p in self._participantes if p.status == "Ignorado - Pessoa Física")
        pj = sum(1 for p in self._participantes if p.tipo == "Jurídica" and p.status != "CNPJ Inválido")
        div = sum(1 for p in self._participantes if p.status in ("Divergente (Atualizar)", "Erro ERP"))
        self.m_total.set_value(str(total))
        self.m_pf.set_value(str(pf), COLORS["text_muted"])
        self.m_pj.set_value(str(pj), COLORS["accent"])
        self.m_div.set_value(str(div), COLORS["warning"] if div > 0 else COLORS["text_primary"])

    def _renderizar_tabela(self):
        for w in self.scroll_lista.winfo_children():
            w.destroy()

        filtro = self.var_filtro_status.get()
        lista = self._participantes
        if filtro == "Divergentes":
            lista = [p for p in lista if p.status == "Divergente (Atualizar)"]
        elif filtro == "Com Erro":
            lista = [p for p in lista if "Erro" in p.status]
        elif filtro == "Jurídicas":
            lista = [p for p in lista if p.tipo == "Jurídica"]
        elif filtro == "Ignorados (PF)":
            lista = [p for p in lista if p.status == "Ignorado - Pessoa Física"]

        if not lista:
            ctk.CTkLabel(
                self.scroll_lista,
                text="Nenhum participante encontrado para este filtro.",
                font=FONTS["body"],
                text_color=COLORS["text_muted"],
            ).pack(pady=30)
            return

        cab = ["Código", "Nome", "Tipo", "CNPJ / CPF", "Endereço Extraído (PDF)", "Status"]
        for c_i, col in enumerate(cab):
            ctk.CTkLabel(
                self.scroll_lista,
                text=col,
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
                anchor="w",
            ).grid(row=0, column=c_i, padx=10, pady=(8, 6), sticky="ew")

        for r_i, p in enumerate(lista[:180], start=1):
            cor_st = COLORS["text_secondary"]
            if p.status == "Ignorado - Pessoa Física":
                cor_st = COLORS["text_muted"]
            elif p.status == "Divergente (Atualizar)":
                cor_st = COLORS["warning"]
            elif p.status in ("Atualizado (Igual)", "Atualizado no ERP"):
                cor_st = COLORS["success"]
            elif "Erro" in p.status or "Inválido" in p.status:
                cor_st = COLORS["danger"]

            end = p.endereco_pdf
            resumo_end = (
                f"{end.logradouro}, {end.numero} · {end.bairro} · {end.municipio}-{end.uf} ({end.cep})"
                if end.bruto
                else "Sem endereço"
            )

            valores = [
                p.codigo,
                p.nome[:34],
                p.tipo,
                p.documento,
                resumo_end[:54],
                p.status,
            ]
            for c_i, txt in enumerate(valores):
                ctk.CTkLabel(
                    self.scroll_lista,
                    text=txt,
                    font=FONTS["mono"] if c_i in (0, 3) else FONTS["body"],
                    text_color=cor_st if c_i == 5 else COLORS["text_primary"],
                    anchor="w",
                ).grid(row=r_i, column=c_i, padx=10, pady=3, sticky="ew")

    def _travar_controles(self, travar: bool):
        self._executando = travar
        estado_idle = "disabled" if travar else "normal"
        self.btn_pdf.configure(state=estado_idle)
        self.btn_pausar.configure(state="normal" if travar else "disabled", text="Pausar", fg_color=COLORS["warning"])
        self.btn_cancelar.configure(state="normal" if travar else "disabled")
        self._atualizar_botoes_acao()
        self.sidebar.definir_bloqueio_execucao(travar)
        if self.on_lock_change:
            self.on_lock_change(travar)

    def _salvar_checkpoint_sessao(self):
        if self._caminho_pdf and self._participantes:
            salvar_sessao_enderecos(self._caminho_pdf, self._participantes)

    def _iniciar_consulta_receita(self):
        if self._executando or not self._participantes:
            return
        self._inicio_ts = time.time()
        self.log_panel.limpar()
        self.erp_viewer.resetar()
        self._travar_controles(True)
        self.tabs.set("Execução & Logs")

        self._controller = ExecutionController(
            on_log=lambda m, l: self._ui_queue.put(("log", m, l)),
            on_progress=lambda pct, txt: self._ui_queue.put(("progress", pct, txt)),
            on_result_row=lambda _: self._ui_queue.put(("refresh_metrics",)),
        )

        def worker():
            consultar_lote_receita(
                self._participantes,
                self._controller,
                on_checkpoint=self._salvar_checkpoint_sessao,
            )
            self._ui_queue.put(("done_receita",))

        threading.Thread(target=worker, daemon=True).start()

    def _acao_botao_atualizar_ou_continuar(self):
        erros = self._contar_erros_erp()
        divs = self._contar_divergentes()
        if erros > 0 and divs > 0:
            self._iniciar_atualizacao_erp(modo_fila="pendentes_e_erros")
        elif erros > 0 and divs == 0:
            self._iniciar_atualizacao_erp(modo_fila="erros")
        else:
            self._iniciar_atualizacao_erp(modo_fila="divergentes")

    def _iniciar_atualizacao_erp(self, apenas_erros: bool = False, modo_fila: str | None = None):
        if self._executando or not self._participantes:
            return
        _, usuario, senha = self.sidebar.obter_credenciais()
        if not usuario or not senha:
            messagebox.showwarning("Credenciais", "Informe Usuário e Senha na barra lateral antes de atualizar o ERP.")
            return

        if modo_fila is None:
            modo_fila = "erros" if apenas_erros else "divergentes"

        if modo_fila == "erros":
            status_validos = {"Erro ERP"}
        elif modo_fila == "pendentes_e_erros":
            status_validos = {"Erro ERP", "Divergente (Atualizar)"}
        else:
            status_validos = {"Divergente (Atualizar)"}

        fila_alvo = [
            p
            for p in self._participantes
            if p.selecionado and p.endereco_receita is not None and p.status in status_validos
        ]
        if not fila_alvo:
            msg = (
                "Não há participantes com erro para reprocessar."
                if modo_fila == "erros"
                else "Não há participantes divergentes ou com erro pendente para atualizar no InfoVia."
            )
            messagebox.showinfo("Endereços", msg)
            return

        self._inicio_ts = time.time()
        self.log_panel.limpar()
        self.erp_viewer.resetar()
        self._travar_controles(True)
        self.tabs.set("Execução & Logs")

        self._controller = ExecutionController(
            on_log=lambda m, l: self._ui_queue.put(("log", m, l)),
            on_progress=lambda pct, txt: self._ui_queue.put(("progress", pct, txt)),
            on_frame=lambda img: self._ui_queue.put(("frame", img)),
            on_result_row=lambda _: self._ui_queue.put(("refresh_metrics",)),
        )

        def worker():
            df_res = executar_atualizacao_enderecos_erp(
                usuario=usuario,
                senha=senha,
                participantes=self._participantes,
                controller=self._controller,
                headless=True,
                apenas_erros=(modo_fila == "erros"),
                modo_fila=modo_fila,
                on_checkpoint=self._salvar_checkpoint_sessao,
            )
            self._ui_queue.put(("done_erp", df_res, self._controller.is_cancelled))

        threading.Thread(target=worker, daemon=True).start()

    def _perguntar_continuar_ou_reprocessar(self, qtd_erros: int, qtd_divs: int):
        if self._executando:
            return
        if qtd_erros > 0 and qtd_divs > 0:
            if messagebox.askyesno(
                "Continuar Atualização",
                f"A execução foi interrompida antes do fim.\n\n"
                f"• {qtd_erros} participante(s) com erro no ERP\n"
                f"• {qtd_divs} divergente(s) ainda aguardando atualização\n\n"
                f"Deseja retomar agora processando todos os {qtd_erros + qtd_divs} restante(s)?",
            ):
                self._iniciar_atualizacao_erp(modo_fila="pendentes_e_erros")
        elif qtd_erros > 0:
            if messagebox.askyesno(
                "Reprocessar Erros",
                f"{qtd_erros} participante(s) falharam durante a atualização.\n"
                "Deseja tentar reprocessar apenas os que deram erro?",
            ):
                self._iniciar_atualizacao_erp(modo_fila="erros")

    def _alternar_pausa(self):
        if not self._controller or not self._executando:
            return
        if self._controller.is_paused:
            self._controller.resume()
            self.btn_pausar.configure(text="Pausar", fg_color=COLORS["warning"])
        else:
            self._controller.pause()
            self.btn_pausar.configure(text="Retomar", fg_color=COLORS["success"])

    def _cancelar(self):
        if not self._controller or not self._executando:
            return
        if messagebox.askyesno("Cancelar", "Deseja cancelar a operação de endereços atual?"):
            self.btn_pausar.configure(state="disabled")
            self.btn_cancelar.configure(state="disabled")
            self._controller.cancel()

    def _processar_fila(self):
        try:
            while True:
                ev = self._ui_queue.get_nowait()
                tipo = ev[0]
                if tipo == "log":
                    self.log_panel.adicionar_log(ev[1], ev[2])
                elif tipo == "progress":
                    self.progress.set(ev[1])
                    self.lbl_prog.configure(text=ev[2])
                    self._atualizar_label_tempo(ev[1])
                elif tipo == "frame":
                    self.erp_viewer.atualizar_imagem(ev[1])
                elif tipo == "refresh_metrics":
                    self._atualizar_metricas()
                    self._atualizar_botoes_acao()
                elif tipo == "done_receita":
                    self._travar_controles(False)
                    self._atualizar_metricas()
                    self._renderizar_tabela()
                    self._atualizar_botoes_acao()
                    self.btn_exportar.configure(state="normal")
                    self.tabs.set("Participantes Extraídos")
                elif tipo == "done_erp":
                    cancelado = bool(ev[2]) if len(ev) > 2 else False
                    self._travar_controles(False)
                    self._atualizar_metricas()
                    self._renderizar_tabela()
                    self._atualizar_botoes_acao()
                    self.btn_exportar.configure(state="normal")
                    self._salvar_checkpoint_sessao()
                    qtd_erros = self._contar_erros_erp()
                    qtd_divs = self._contar_divergentes()
                    if (qtd_erros > 0 or qtd_divs > 0) and not cancelado:
                        self.lbl_prog.configure(
                            text=f"Interrompido: {qtd_erros} erro(s) e {qtd_divs} divergente(s) restante(s). Clique em 'Continuar Faltantes + Erros'."
                        )
                        self.after(
                            120,
                            lambda e=qtd_erros, d=qtd_divs: self._perguntar_continuar_ou_reprocessar(e, d),
                        )
        except queue.Empty:
            pass
        finally:
            self.after(70, self._processar_fila)

    def _atualizar_cronometro(self):
        if self._executando and self._inicio_ts is not None:
            self._atualizar_label_tempo(self.progress.get())
        self.after(500, self._atualizar_cronometro)

    def _atualizar_label_tempo(self, pct: float):
        decorrido = int(time.time() - self._inicio_ts) if self._inicio_ts else 0
        m, s = divmod(decorrido, 60)
        self.lbl_tempo.configure(text=f"{int(pct * 100)}%  ·  {m:02d}:{s:02d}")

    def _exportar_excel(self):
        if not self._participantes:
            return
        caminho = filedialog.asksaveasfilename(
            title="Exportar Conferência de Endereços",
            defaultextension=".xlsx",
            initialfile=f"conferencia_enderecos_{time.strftime('%Y%m%d_%H%M%S')}.xlsx",
            filetypes=[("Planilha Excel", "*.xlsx")],
        )
        if not caminho:
            return

        linhas = []
        for p in self._participantes:
            rec = p.endereco_receita
            linhas.append({
                "Código": p.codigo,
                "Nome": p.nome,
                "Tipo": p.tipo,
                "CNPJ/CPF": p.documento,
                "Situação": p.situacao,
                "Logradouro (PDF)": p.endereco_pdf.logradouro,
                "Número (PDF)": p.endereco_pdf.numero,
                "Bairro (PDF)": p.endereco_pdf.bairro,
                "Município (PDF)": p.endereco_pdf.municipio,
                "UF (PDF)": p.endereco_pdf.uf,
                "CEP (PDF)": p.endereco_pdf.cep,
                "Logradouro (Receita)": rec.logradouro if rec else "",
                "Número (Receita)": rec.numero if rec else "",
                "Bairro (Receita)": rec.bairro if rec else "",
                "Município (Receita)": rec.municipio if rec else "",
                "UF (Receita)": rec.uf if rec else "",
                "CEP (Receita)": rec.cep if rec else "",
                "Status": p.status,
                "Detalhes": p.detalhes,
            })

        try:
            exportar_relatorio_excel(pd.DataFrame(linhas), caminho)
            messagebox.showinfo("Exportado", f"Planilha salva em:\n{caminho}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar Excel: {e}")

    def solicitar_cancelamento(self):
        if self._controller and self._executando:
            self._controller.cancel()
