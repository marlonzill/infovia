"""
Fachada unificada da automação InfoVia (Contratos + Endereços de Participantes).
Permite importar diretamente via `core.robo_infovia` ou pelos módulos específicos.
"""

from config import URL_LISTA_PARTICIPANTES
from core.address_normalizer import (
    bairros_equivalentes,
    ceps_equivalentes,
    complementos_equivalentes,
    logradouros_equivalentes,
    municipios_equivalentes,
    normalizar_logradouro_comparacao,
    normalizar_numero_comparacao,
    numeros_equivalentes,
    ufs_equivalentes,
)
from core.excel_handler import agrupar_planilha_aba_unica, carregar_e_validar_planilha
from core.execution_control import ExecutionCancelledError, ExecutionController
from core.formatters import (
    formatar_data,
    formatar_decimal,
    formatar_plano_contas,
    formatar_valor,
    limpar_codigo,
    normalizar_texto,
    obter_coluna,
    obter_coluna_flex,
    parse_moeda,
    tem_valor,
)
from core.infovia_robot import (
    alterar_contrato,
    executar_lote,
    ir_para_cadastro_contrato,
    ir_para_lista_contratos,
    login,
    preencher_contrato,
)
from core.participante_robot import (
    abrir_aba_enderecos_e_editar_principal,
    atualizar_endereco_participante,
    executar_atualizacao_enderecos_erp,
    formatar_cnpj_pontuado,
    ir_para_consulta_participantes,
    normalizar_maiusculo,
    pesquisar_por_cnpj_e_abrir_codigo,
    preencher_endereco_e_salvar_duas_etapas,
    recuperar_sessao_infovia,
    retornar_para_consulta_participantes,
)
from core.pdf_participantes import (
    ParticipantePDF,
    carregar_sessao_enderecos,
    extrair_participantes_pdf,
    salvar_sessao_enderecos,
)
from core.receita_api import comparar_enderecos, consultar_cnpj_receita, consultar_lote_receita

__all__ = [
    "ExecutionCancelledError",
    "ExecutionController",
    "ParticipantePDF",
    "URL_LISTA_PARTICIPANTES",
    "abrir_aba_enderecos_e_editar_principal",
    "agrupar_planilha_aba_unica",
    "alterar_contrato",
    "atualizar_endereco_participante",
    "bairros_equivalentes",
    "carregar_e_validar_planilha",
    "carregar_sessao_enderecos",
    "ceps_equivalentes",
    "comparar_enderecos",
    "complementos_equivalentes",
    "consultar_cnpj_receita",
    "consultar_lote_receita",
    "executar_atualizacao_enderecos_erp",
    "executar_lote",
    "extrair_participantes_pdf",
    "formatar_cnpj_pontuado",
    "formatar_data",
    "formatar_decimal",
    "formatar_plano_contas",
    "formatar_valor",
    "ir_para_cadastro_contrato",
    "ir_para_consulta_participantes",
    "ir_para_lista_contratos",
    "limpar_codigo",
    "login",
    "logradouros_equivalentes",
    "municipios_equivalentes",
    "normalizar_logradouro_comparacao",
    "normalizar_maiusculo",
    "normalizar_numero_comparacao",
    "normalizar_texto",
    "numeros_equivalentes",
    "obter_coluna",
    "obter_coluna_flex",
    "parse_moeda",
    "pesquisar_por_cnpj_e_abrir_codigo",
    "preencher_contrato",
    "preencher_endereco_e_salvar_duas_etapas",
    "recuperar_sessao_infovia",
    "retornar_para_consulta_participantes",
    "salvar_sessao_enderecos",
    "tem_valor",
    "ufs_equivalentes",
]
