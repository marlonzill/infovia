import io
import time
import pandas as pd
import streamlit as st
from robo_infovia import (
    agrupar_planilha_aba_unica,
    executar_lote,
    normalizar_texto,
)

st.set_page_config(
    page_title="Gestor de Contratos - InfoVia",
    page_icon="📄",
    layout="wide",
)

EMPRESAS = {
    "Segala Comércio": {
        "usuario": "infovia45@infovia.com.br",
        "senha": "qazwsx22",
    },
    "Segala Contabilidade": {
        "usuario": "suporteinfoviasegala",
        "senha": "qazwsx22",
    },
    "Outra Empresa (Digitar manualmente)": {
        "usuario": "",
        "senha": "",
    },
}


def gerar_modelo_excel(modo: str) -> bytes:
    buffer = io.BytesIO()
    if modo == "cadastro":
        df_mod = pd.DataFrame([
            {
                "Número Contrato": 1001,
                "Vigência Inicial": "01/04/2026",
                "Vigência Final": "31/03/2027",
                "Dia Faturamento": 1,
                "Dia Vencimento": 10,
                "Valor Mensalidade": 850.00,
                "Cliente": "EMPRESA EXEMPLO LTDA",
                "Código Cliente": 1234,
                "Plano de Contas": "110.01",
                "Forma de Pagamento": "BOLETO",
                "Gerar NFSe": "Sim",
                "Habilitar Faturamento Automático": "Sim",
                "Observações": "Contrato anual",
                "Código Produto/Serviço": 10,
                "Valor Unitário": 500.00,
                "Quantidade": 1,
            },
            {
                "Número Contrato": 1001,
                "Vigência Inicial": "",
                "Vigência Final": "",
                "Dia Faturamento": "",
                "Dia Vencimento": "",
                "Valor Mensalidade": "",
                "Cliente": "EMPRESA EXEMPLO LTDA",
                "Código Cliente": "",
                "Plano de Contas": "",
                "Forma de Pagamento": "",
                "Gerar NFSe": "",
                "Habilitar Faturamento Automático": "",
                "Observações": "",
                "Código Produto/Serviço": 25,
                "Valor Unitário": 350.00,
                "Quantidade": 1,
            },
        ])
    else:
        df_mod = pd.DataFrame([
            {
                "Cliente": "GRAFICA JOANELO LTDA",
                "Número Contrato": 251,
                "somar na mensalidade": 580.00,
                "Observações": "Reajuste + novo serviço de monitoramento",
                "Nome Produto/Serviço": "MONITORAMENTO",
                "Valor Unitário": 150.00,
                "Quantidade": 1,
            },
            {
                "Cliente": "SANTOS & VALIATTI LTDA",
                "Número Contrato": 258,
                "somar na mensalidade": 1800.00,
                "Observações": "",
                "Nome Produto/Serviço": "SUPORTE TÉCNICO",
                "Valor Unitário": 80.00,
                "Quantidade": 1,
            },
            {
                "Cliente": "SANTOS & VALIATTI LTDA",
                "Número Contrato": 258,
                "somar na mensalidade": 1800.00,
                "Observações": "",
                "Nome Produto/Serviço": "CONSULTORIA",
                "Valor Unitário": 200.00,
                "Quantidade": 1,
            },
        ])

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_mod.to_excel(writer, index=False, sheet_name="Planilha1")
    return buffer.getvalue()


# ==================== BARRA LATERAL ====================
with st.sidebar:
    st.title("🏢 Empresa & Acesso")
    st.caption("ERP InfoVia Sistemas")

    empresa_selecionada = st.selectbox(
        "Selecione a Empresa:",
        options=list(EMPRESAS.keys()),
        index=0,
    )

    dados_empresa = EMPRESAS[empresa_selecionada]

    usuario = st.text_input(
        "Usuário / E-mail",
        value=dados_empresa["usuario"],
        placeholder="usuario@empresa.com.br",
    )
    senha = st.text_input(
        "Senha",
        value=dados_empresa["senha"],
        type="password",
    )

    st.divider()
    modo_exibicao = st.radio(
        "Modo do Navegador:",
        options=[
            "Ocultar navegador (Segundo plano)",
            "Navegador visível + Painel ao vivo",
        ],
        index=0,
    )

    st.divider()
    st.subheader("📥 Planilhas Modelo (Aba Única)")
    st.download_button(
        label="Baixar Modelo — Novos Contratos",
        data=gerar_modelo_excel("cadastro"),
        file_name="modelo_contratos_aba_unica.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
    st.download_button(
        label="Baixar Modelo — Alterações",
        data=gerar_modelo_excel("alteracao"),
        file_name="modelo_alteracoes_aba_unica.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

# ==================== CORPO PRINCIPAL ====================
st.title("📄 Automação de Contratos — InfoVia")
st.markdown(f"**Empresa ativa:** `{empresa_selecionada}` (`{usuario or 'não informado'}`)")

aba_cadastro, aba_alteracao = st.tabs([
    "➕ Cadastrar Novos Contratos",
    "✏️ Alterar Contratos Existentes",
])


def validar_e_exibir_planilha(arquivo_upload, modo: str):
    try:
        df = pd.read_excel(arquivo_upload, sheet_name=0)
    except Exception as e:
        st.error(f"Não foi possível ler o arquivo Excel: {e}")
        return None

    df.columns = df.columns.str.strip()
    cols_norm = [normalizar_texto(c) for c in df.columns]

    if modo == "cadastro":
        if not any(c in cols_norm for c in ["numero contrato", "contrato"]):
            st.error("Coluna **'Número Contrato'** não encontrada na planilha.")
            return None
    else:
        if not any(c in cols_norm for c in ["cliente", "nome cliente", "razao social"]):
            st.error("Coluna **'Cliente'** não encontrada na planilha.")
            return None

    grupos = agrupar_planilha_aba_unica(df, modo)
    if not grupos:
        st.warning("Nenhum contrato válido encontrado na planilha.")
        return None

    total_itens = sum(len(g["itens"]) for g in grupos)

    col1, col2, col3 = st.columns(3)
    col1.metric("Contratos únicos na fila", len(grupos))
    col2.metric("Total de itens lançados", total_itens)
    col3.metric("Empresa destino", empresa_selecionada)

    with st.expander("🔍 Pré-visualizar planilha carregada (Aba Única)", expanded=True):
        st.dataframe(df, use_container_width=True, height=240)

    return df


def renderizar_fluxo(modo: str, titulo_botao: str, key_prefix: str):
    arquivo = st.file_uploader(
        "Arraste ou selecione a planilha Excel (.xlsx) em aba única",
        type=["xlsx"],
        key=f"upload_{key_prefix}",
    )

    if not arquivo:
        st.caption("Aguardando envio da planilha Excel (.xlsx).")
        return

    df_planilha = validar_e_exibir_planilha(arquivo, modo)
    if df_planilha is None:
        return

    st.divider()

    if st.button(titulo_botao, type="primary", use_container_width=True, key=f"btn_{key_prefix}"):
        if not usuario.strip() or not senha.strip():
            st.error("Preencha o **Usuário** e a **Senha** na barra lateral antes de iniciar.")
            return

        ocultar_janela = modo_exibicao.startswith("Ocultar")
        barra = st.progress(0.0, text="Iniciando o sistema InfoVia...")

        col_tela, col_log = st.columns([1.45, 1])
        with col_tela:
            st.subheader("🖥️ Tela do ERP InfoVia (Ao Vivo)")
            visor_erp = st.empty()
        with col_log:
            st.subheader("📟 Log de Execução")
            caixa_log = st.empty()

        historico_logs = []

        def registrar_log(msg):
            historico_logs.append(msg)
            caixa_log.code("\n".join(historico_logs[-24:]), language="text")

        def atualizar_progresso(pct, texto):
            barra.progress(min(max(pct, 0.0), 1.0), text=texto)

        def atualizar_tela_erp(page):
            try:
                img_bytes = page.screenshot(type="jpeg", quality=72)
                visor_erp.image(img_bytes, use_container_width=True)
            except Exception:
                pass

        df_resultado = executar_lote(
            modo=modo,
            usuario=usuario.strip(),
            senha=senha.strip(),
            df_planilha=df_planilha,
            on_log=registrar_log,
            on_progresso=atualizar_progresso,
            on_frame=atualizar_tela_erp,
            headless=ocultar_janela,
        )

        st.success("Processamento finalizado!")

        if not df_resultado.empty:
            sucessos = len(df_resultado[df_resultado["Status"] == "Sucesso"])
            erros = len(df_resultado[df_resultado["Status"] != "Sucesso"])

            m1, m2 = st.columns(2)
            m1.metric("✅ Concluídos com Sucesso", sucessos)
            m2.metric("❌ Falhas / Atenção", erros)

            st.subheader("📊 Relatório Final")
            st.dataframe(df_resultado, use_container_width=True)

            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                df_resultado.to_excel(writer, index=False, sheet_name="Resultado")

            st.download_button(
                label="📥 Baixar Relatório em Excel",
                data=buffer.getvalue(),
                file_name=f"relatorio_{modo}_{time.strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"dl_{key_prefix}",
            )


with aba_cadastro:
    st.markdown(
        "Cadastre novos contratos em lote usando uma **planilha de aba única** "
        "(para vários itens no mesmo contrato, repita o `Número Contrato` nas linhas seguintes)."
    )
    renderizar_fluxo("cadastro", "🚀 Iniciar Cadastro de Contratos", "cad")

with aba_alteracao:
    st.markdown(
        "Atualize contratos existentes usando uma **planilha de aba única**. "
        "O valor em **`somar na mensalidade`** será somado automaticamente ao valor atual de **`Valor Mensalidade*`** no InfoVia."
    )
    renderizar_fluxo("alteracao", "🚀 Iniciar Alteração de Contratos", "alt")
