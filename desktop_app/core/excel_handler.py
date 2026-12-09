import io
import pandas as pd
from core.formatters import (
    limpar_codigo,
    normalizar_texto,
    obter_coluna_flex,
    tem_valor,
)


def agrupar_planilha_aba_unica(df: pd.DataFrame, modo: str) -> list[dict]:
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


def carregar_e_validar_planilha(caminho_arquivo: str, modo: str) -> tuple[pd.DataFrame, list[dict]]:
    df = pd.read_excel(caminho_arquivo, sheet_name=0)
    df.columns = df.columns.str.strip()
    cols_norm = [normalizar_texto(c) for c in df.columns]

    if modo == "cadastro":
        if not any(c in cols_norm for c in ["numero contrato", "contrato"]):
            raise ValueError("Coluna 'Número Contrato' não encontrada na planilha.")
    else:
        if not any(c in cols_norm for c in ["cliente", "nome cliente", "razao social"]):
            raise ValueError("Coluna 'Cliente' não encontrada na planilha.")

    grupos = agrupar_planilha_aba_unica(df, modo)
    if not grupos:
        raise ValueError("Nenhum contrato válido encontrado na planilha selecionada.")

    return df, grupos


def gerar_modelo_excel_bytes(modo: str) -> bytes:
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


def salvar_modelo_excel(caminho_destino: str, modo: str) -> None:
    conteudo = gerar_modelo_excel_bytes(modo)
    with open(caminho_destino, "wb") as f:
        f.write(conteudo)


def exportar_relatorio_excel(df_resultado: pd.DataFrame, caminho_destino: str) -> None:
    with pd.ExcelWriter(caminho_destino, engine="openpyxl") as writer:
        df_resultado.to_excel(writer, index=False, sheet_name="Resultado")
