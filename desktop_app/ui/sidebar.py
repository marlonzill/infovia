from tkinter import filedialog, messagebox
import customtkinter as ctk

from core.excel_handler import salvar_modelo_excel
from ui.theme import COLORS, FONTS


class SidebarFrame(ctk.CTkFrame):
    def __init__(
        self,
        master,
        empresas: dict,
        empresa_inicial: str,
        tema_inicial: str,
        modo_nav_inicial: str,
        on_change_tema,
        on_change_empresa,
        on_save_empresa,
        **kwargs,
    ):
        super().__init__(
            master,
            width=290,
            corner_radius=0,
            fg_color=COLORS["bg_sidebar"],
            border_width=1,
            border_color=COLORS["border"],
            **kwargs,
        )
        self.grid_propagate(False)
        self.empresas = empresas
        self.on_change_tema = on_change_tema
        self.on_change_empresa = on_change_empresa
        self.on_save_empresa = on_save_empresa
        self._senha_visivel = False

        self._construir_ui(empresa_inicial, tema_inicial, modo_nav_inicial)

    def _construir_ui(self, empresa_inicial: str, tema_inicial: str, modo_nav_inicial: str):
        self.grid_columnconfigure(0, weight=1)

        # Cabeçalho da Marca
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=20, pady=(22, 14), sticky="ew")

        ctk.CTkLabel(
            header,
            text="InfoVia Contratos",
            font=("Segoe UI", 19, "bold"),
            text_color=COLORS["text_primary"],
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            header,
            text="Automação Desktop · ERP InfoVia",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        self._divisor(row=1)

        # Seção Acesso ERP
        sec_acesso = ctk.CTkFrame(self, fg_color="transparent")
        sec_acesso.grid(row=2, column=0, padx=20, pady=12, sticky="ew")
        sec_acesso.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            sec_acesso,
            text="Empresa & Acesso",
            font=FONTS["subheading"],
            text_color=COLORS["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        nomes_empresas = list(self.empresas.keys())
        inicial = empresa_inicial if empresa_inicial in nomes_empresas else nomes_empresas[0]
        self.var_empresa = ctk.StringVar(value=inicial)

        self.combo_empresa = ctk.CTkOptionMenu(
            sec_acesso,
            values=nomes_empresas,
            variable=self.var_empresa,
            command=self._ao_trocar_empresa,
            height=34,
            font=FONTS["body"],
        )
        self.combo_empresa.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkLabel(
            sec_acesso,
            text="Usuário / E-mail",
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=2, column=0, sticky="w")

        self.entry_usuario = ctk.CTkEntry(
            sec_acesso,
            height=34,
            placeholder_text="usuario@empresa.com.br",
            font=FONTS["body"],
        )
        self.entry_usuario.grid(row=3, column=0, sticky="ew", pady=(3, 10))

        ctk.CTkLabel(
            sec_acesso,
            text="Senha",
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=4, column=0, sticky="w")

        senha_row = ctk.CTkFrame(sec_acesso, fg_color="transparent")
        senha_row.grid(row=5, column=0, sticky="ew", pady=(3, 8))
        senha_row.grid_columnconfigure(0, weight=1)

        self.entry_senha = ctk.CTkEntry(
            senha_row,
            height=34,
            show="•",
            placeholder_text="Senha do ERP",
            font=FONTS["body"],
        )
        self.entry_senha.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.btn_olho = ctk.CTkButton(
            senha_row,
            text="Ver",
            width=48,
            height=34,
            fg_color=COLORS["bg_subtle"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["caption"],
            command=self._alternar_visibilidade_senha,
        )
        self.btn_olho.grid(row=0, column=1)

        self.btn_salvar_cred = ctk.CTkButton(
            sec_acesso,
            text="Salvar Credenciais da Empresa",
            height=32,
            fg_color="transparent",
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["bg_subtle"],
            font=FONTS["caption"],
            command=self._salvar_credenciais,
        )
        self.btn_salvar_cred.grid(row=6, column=0, sticky="ew", pady=(2, 0))

        self._preencher_credenciais(inicial)

        self._divisor(row=3)

        # Seção Execução & Aparência
        sec_config = ctk.CTkFrame(self, fg_color="transparent")
        sec_config.grid(row=4, column=0, padx=20, pady=12, sticky="ew")
        sec_config.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            sec_config,
            text="Preferências",
            font=FONTS["subheading"],
            text_color=COLORS["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        ctk.CTkLabel(
            sec_config,
            text="Modo do Navegador",
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w")

        self.var_modo_nav = ctk.StringVar(value=modo_nav_inicial)
        self.seg_nav = ctk.CTkSegmentedButton(
            sec_config,
            values=["Oculto", "Visível"],
            variable=self.var_modo_nav,
            height=32,
            font=FONTS["caption"],
        )
        self.seg_nav.grid(row=2, column=0, sticky="ew", pady=(4, 12))

        ctk.CTkLabel(
            sec_config,
            text="Tema da Interface",
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=3, column=0, sticky="w")

        self.var_tema = ctk.StringVar(value=tema_inicial)
        self.seg_tema = ctk.CTkSegmentedButton(
            sec_config,
            values=["Escuro", "Claro"],
            variable=self.var_tema,
            command=self._ao_trocar_tema,
            height=32,
            font=FONTS["caption"],
        )
        self.seg_tema.grid(row=4, column=0, sticky="ew", pady=(4, 0))

        self._divisor(row=5)

        # Seção Planilhas Modelo
        sec_modelos = ctk.CTkFrame(self, fg_color="transparent")
        sec_modelos.grid(row=6, column=0, padx=20, pady=12, sticky="ew")
        sec_modelos.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            sec_modelos,
            text="Planilhas Modelo (.xlsx)",
            font=FONTS["subheading"],
            text_color=COLORS["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        ctk.CTkButton(
            sec_modelos,
            text="Baixar Modelo — Cadastro",
            height=34,
            fg_color=COLORS["bg_subtle"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            border_width=1,
            border_color=COLORS["border"],
            font=FONTS["caption"],
            command=lambda: self._baixar_modelo("cadastro"),
        ).grid(row=1, column=0, sticky="ew", pady=(0, 6))

        ctk.CTkButton(
            sec_modelos,
            text="Baixar Modelo — Alteração",
            height=34,
            fg_color=COLORS["bg_subtle"],
            hover_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            border_width=1,
            border_color=COLORS["border"],
            font=FONTS["caption"],
            command=lambda: self._baixar_modelo("alteracao"),
        ).grid(row=2, column=0, sticky="ew")

        # Espaçador inferior
        self.grid_rowconfigure(7, weight=1)

        ctk.CTkLabel(
            self,
            text="Compatível com ERP InfoVia (PrimeFaces)",
            font=("Segoe UI", 10),
            text_color=COLORS["text_muted"],
        ).grid(row=8, column=0, padx=20, pady=(0, 14), sticky="w")

    def _divisor(self, row: int):
        ctk.CTkFrame(self, height=1, fg_color=COLORS["border"]).grid(
            row=row, column=0, padx=20, sticky="ew"
        )

    def _preencher_credenciais(self, nome_empresa: str):
        dados = self.empresas.get(nome_empresa, {"usuario": "", "senha": ""})
        self.entry_usuario.delete(0, "end")
        self.entry_usuario.insert(0, dados.get("usuario", ""))
        self.entry_senha.delete(0, "end")
        self.entry_senha.insert(0, dados.get("senha", ""))

    def _ao_trocar_empresa(self, nome_empresa: str):
        self._preencher_credenciais(nome_empresa)
        if self.on_change_empresa:
            self.on_change_empresa(nome_empresa)

    def _ao_trocar_tema(self, valor: str):
        if self.on_change_tema:
            self.on_change_tema(valor)

    def _alternar_visibilidade_senha(self):
        self._senha_visivel = not self._senha_visivel
        self.entry_senha.configure(show="" if self._senha_visivel else "•")
        self.btn_olho.configure(text="Ocultar" if self._senha_visivel else "Ver")

    def _salvar_credenciais(self):
        empresa = self.var_empresa.get()
        usuario = self.entry_usuario.get().strip()
        senha = self.entry_senha.get().strip()
        if not usuario:
            messagebox.showwarning("Atenção", "Informe o usuário antes de salvar.")
            return
        self.empresas[empresa] = {"usuario": usuario, "senha": senha}
        if self.on_save_empresa:
            self.on_save_empresa(empresa, usuario, senha)
        messagebox.showinfo("Salvo", f"Credenciais de '{empresa}' salvas localmente.")

    def _baixar_modelo(self, modo: str):
        nome_padrao = (
            "modelo_contratos_aba_unica.xlsx"
            if modo == "cadastro"
            else "modelo_alteracoes_aba_unica.xlsx"
        )
        caminho = filedialog.asksaveasfilename(
            title="Salvar Planilha Modelo",
            defaultextension=".xlsx",
            initialfile=nome_padrao,
            filetypes=[("Planilha Excel", "*.xlsx")],
        )
        if not caminho:
            return
        try:
            salvar_modelo_excel(caminho, modo)
            messagebox.showinfo("Modelo Salvo", f"Planilha salva em:\n{caminho}")
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível salvar o modelo: {e}")

    def obter_credenciais(self) -> tuple[str, str, str]:
        return (
            self.var_empresa.get(),
            self.entry_usuario.get().strip(),
            self.entry_senha.get().strip(),
        )

    def navegador_oculto(self) -> bool:
        return self.var_modo_nav.get() == "Oculto"

    def definir_bloqueio_execucao(self, bloqueado: bool):
        estado = "disabled" if bloqueado else "normal"
        self.combo_empresa.configure(state=estado)
        self.entry_usuario.configure(state=estado)
        self.entry_senha.configure(state=estado)
        self.seg_nav.configure(state=estado)
