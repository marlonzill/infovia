import io
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image

from core.formatters import formatar_valor, limpar_codigo, obter_coluna_flex, tem_valor
from ui.theme import COLORS, FONTS


class MetricCard(ctk.CTkFrame):
    def __init__(self, master, titulo: str, valor: str = "0", **kwargs):
        super().__init__(
            master,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            **kwargs,
        )
        ctk.CTkLabel(
            self,
            text=titulo,
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 2))

        self.lbl_valor = ctk.CTkLabel(
            self,
            text=valor,
            font=FONTS["metric"],
            text_color=COLORS["text_primary"],
            anchor="w",
        )
        self.lbl_valor.pack(fill="x", padx=14, pady=(0, 10))

    def set_value(self, valor: str, color=None):
        self.lbl_valor.configure(text=str(valor))
        if color is not None:
            self.lbl_valor.configure(text_color=color)


class QueuePreviewPanel(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=16, pady=(12, 8), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        self.lbl_titulo = ctk.CTkLabel(
            header,
            text="Pré-visualização da Fila de Contratos",
            font=FONTS["heading"],
            text_color=COLORS["text_primary"],
            anchor="w",
        )
        self.lbl_titulo.grid(row=0, column=0, sticky="w")

        self.lbl_sub = ctk.CTkLabel(
            header,
            text="Carregue uma planilha .xlsx para visualizar os contratos agrupados.",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_sub.grid(row=1, column=0, sticky="w")

        self.scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["bg_subtle"],
            corner_radius=8,
            height=180,
        )
        self.scroll.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="nsew")
        self.scroll.grid_columnconfigure(1, weight=1)

    def atualizar_fila(self, grupos: list[dict], modo: str):
        for w in self.scroll.winfo_children():
            w.destroy()

        if not grupos:
            self.lbl_sub.configure(text="Nenhum contrato carregado.")
            ctk.CTkLabel(
                self.scroll,
                text="Selecione um arquivo Excel (.xlsx) acima para iniciar.",
                font=FONTS["body"],
                text_color=COLORS["text_muted"],
            ).pack(pady=36)
            return

        total_itens = sum(len(g["itens"]) for g in grupos)
        self.lbl_sub.configure(
            text=f"{len(grupos)} contratos únicos · {total_itens} itens lançados na fila"
        )

        # Cabeçalho da tabela
        colunas = ["Linha", "Contrato", "Cliente", "Itens", "Valor / Soma"]
        for col_i, titulo in enumerate(colunas):
            ctk.CTkLabel(
                self.scroll,
                text=titulo,
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
                anchor="w" if col_i < 3 else "e",
            ).grid(row=0, column=col_i, padx=10, pady=(4, 6), sticky="ew")

        for idx, g in enumerate(grupos[:120], start=1):
            row = g["cabecalho"]
            linha = str(g["linha"])
            num = limpar_codigo(obter_coluna_flex(row, ["Número Contrato", "Numero Contrato", "Contrato"])) or "—"
            cli = str(obter_coluna_flex(row, ["Cliente", "Nome Cliente", "Razão Social", "Razao Social"]) or "—")
            qtd_itens = str(len(g["itens"]))

            if modo == "cadastro":
                val_raw = obter_coluna_flex(row, ["Valor Mensalidade"])
            else:
                val_raw = obter_coluna_flex(row, ["somar na mensalidade", "Somar na Mensalidade", "Novo Valor Mensalidade"])
            val_fmt = f"R$ {formatar_valor(val_raw)}" if tem_valor(val_raw) else "—"

            valores = [linha, num, cli[:48], qtd_itens, val_fmt]
            for col_i, texto in enumerate(valores):
                ctk.CTkLabel(
                    self.scroll,
                    text=texto,
                    font=FONTS["mono"] if col_i in (0, 1, 3, 4) else FONTS["body"],
                    text_color=COLORS["text_primary"] if col_i == 2 else COLORS["text_secondary"],
                    anchor="w" if col_i < 3 else "e",
                ).grid(row=idx, column=col_i, padx=10, pady=3, sticky="ew")

        if len(grupos) > 120:
            ctk.CTkLabel(
                self.scroll,
                text=f"... e mais {len(grupos) - 120} contratos na fila.",
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
            ).grid(row=121, column=0, columnspan=5, pady=8)


class LiveLogPanel(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._logs: list[tuple[str, str]] = []

        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.grid(row=0, column=0, padx=14, pady=(10, 6), sticky="ew")
        topo.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            topo,
            text="Logs em Tempo Real",
            font=FONTS["subheading"],
            text_color=COLORS["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self.var_filtro = ctk.StringVar(value="Todos")
        self.filtro_menu = ctk.CTkSegmentedButton(
            topo,
            values=["Todos", "Erros", "Sucesso"],
            variable=self.var_filtro,
            command=lambda _: self._recarregar_visao(),
            height=26,
            font=FONTS["caption"],
        )
        self.filtro_menu.grid(row=0, column=1, padx=(8, 6))

        ctk.CTkButton(
            topo,
            text="Salvar .txt",
            width=74,
            height=26,
            fg_color=COLORS["bg_subtle"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["caption"],
            command=self.exportar_txt,
        ).grid(row=0, column=2)

        self.textbox = ctk.CTkTextbox(
            self,
            fg_color=COLORS["log_bg"],
            text_color=COLORS["log_text"],
            font=FONTS["mono"],
            corner_radius=8,
            wrap="word",
            state="disabled",
        )
        self.textbox.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")

        self.textbox.tag_config("info", foreground="#CBD5E1")
        self.textbox.tag_config("success", foreground="#4ADE80")
        self.textbox.tag_config("warning", foreground="#FBBF24")
        self.textbox.tag_config("error", foreground="#F87171")

    def limpar(self):
        self._logs.clear()
        self.textbox.configure(state="normal")
        self.textbox.delete("1.0", "end")
        self.textbox.configure(state="disabled")

    def adicionar_log(self, texto: str, level: str = "info"):
        self._logs.append((texto, level))
        filtro = self.var_filtro.get()
        if filtro == "Erros" and level not in ("error", "warning"):
            return
        if filtro == "Sucesso" and level != "success":
            return

        self.textbox.configure(state="normal")
        self.textbox.insert("end", texto + "\n", level)
        self.textbox.see("end")
        self.textbox.configure(state="disabled")

    def _recarregar_visao(self):
        filtro = self.var_filtro.get()
        self.textbox.configure(state="normal")
        self.textbox.delete("1.0", "end")
        for texto, level in self._logs:
            if filtro == "Erros" and level not in ("error", "warning"):
                continue
            if filtro == "Sucesso" and level != "success":
                continue
            self.textbox.insert("end", texto + "\n", level)
        self.textbox.see("end")
        self.textbox.configure(state="disabled")

    def exportar_txt(self):
        if not self._logs:
            messagebox.showinfo("Logs", "Nenhum log registrado ainda.")
            return
        caminho = filedialog.asksaveasfilename(
            title="Salvar Log de Execução",
            defaultextension=".txt",
            initialfile="log_infovia.txt",
            filetypes=[("Arquivo de Texto", "*.txt")],
        )
        if not caminho:
            return
        with open(caminho, "w", encoding="utf-8") as f:
            for linha, _ in self._logs:
                f.write(linha + "\n")
        messagebox.showinfo("Salvo", f"Log exportado em:\n{caminho}")


class LiveErpViewer(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            corner_radius=10,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._img_ref = None

        ctk.CTkLabel(
            self,
            text="Tela do ERP InfoVia (Ao Vivo)",
            font=FONTS["subheading"],
            text_color=COLORS["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, padx=14, pady=(10, 6), sticky="w")

        self.visor = ctk.CTkLabel(
            self,
            text="A visualização em tempo real do navegador\naparecerá aqui durante a execução.",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            fg_color=COLORS["bg_subtle"],
            corner_radius=8,
        )
        self.visor.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")

    def atualizar_imagem(self, img_bytes: bytes):
        try:
            pil_img = Image.open(io.BytesIO(img_bytes))
            largura = max(self.visor.winfo_width() - 12, 420)
            altura = int(largura * (pil_img.height / max(pil_img.width, 1)))
            altura = min(max(altura, 220), 380)
            largura = int(altura * (pil_img.width / max(pil_img.height, 1)))

            ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(largura, altura))
            self._img_ref = ctk_img
            self.visor.configure(image=ctk_img, text="")
        except Exception:
            pass

    def resetar(self):
        self._img_ref = None
        self.visor.configure(
            image=None,
            text="A visualização em tempo real do navegador\naparecerá aqui durante a execução.",
        )
