# InfoVia Contratos — Aplicativo Desktop Windows

Aplicação desktop nativa construída em **Python + CustomTkinter + Playwright**, empacotável em um único executável `.exe` sem janela de terminal (`--noconsole`).

## Estrutura Modular

- `main.py` — Ponto de entrada com suporte High-DPI no Windows.
- `config.py` — URLs do ERP InfoVia, limites de segurança e persistência de preferências/credenciais em `%APPDATA%\InfoViaContratos`.
- `core/formatters.py` — Normalização Unicode, parser monetário brasileiro (`R$`), limpeza de códigos e formatação de datas/decimais.
- `core/excel_handler.py` — Leitura, validação, agrupamento em aba única, geração de modelos `.xlsx` e exportação de relatório final.
- `core/execution_control.py` — Controlador thread-safe para **Pausar**, **Retomar** e **Cancelar** em tempo real.
- `core/erp_selectors.py` — Seletores PrimeFaces, autocomplete de clientes, menus `ui-selectonemenu`, verificação dupla de máscara monetária e alertas de erro.
- `core/infovia_robot.py` — Automação completa do fluxo de Login (com suporte a 2FA), Cadastro de Contratos e Alteração de Contratos.
- `core/pdf_participantes.py` — Leitor do PDF **Relatório de Participantes** via `pdfplumber`, separação de campos de endereço e filtro automático de Pessoa Física / CPF.
- `core/receita_api.py` — Consulta de CNPJs válidos na **BrasilAPI / ReceitaWS** e comparação campo a campo com o endereço extraído do PDF.
- `ui/theme.py` — Tokens visuais adaptativos para **Tema Escuro** e **Tema Claro**.
- `ui/sidebar.py` — Painel lateral com empresas, credenciais, modo do navegador, tema e modelos `.xlsx`.
- `ui/components.py` — Tabela de fila, visualizador ao vivo do ERP e console de logs em tempo real.
- `ui/enderecos_tab.py` — Aba **Endereços (PDF)** para extração do PDF, consulta na Receita Federal e atualização no InfoVia pelo `Código` do participante.
- `ui/main_window.py` — Janela principal com fila thread-safe (`queue.Queue`), barra de progresso e cronômetro.

## Como gerar o `.exe` único no Windows

1. Extraia a pasta em qualquer diretório (ex.: `C:\Projetos\InfoViaContratos`).
2. Dê um duplo clique em **`Empacotar_EXE.bat`**.
3. O executável final será gerado em `dist\InfoViaContratos.exe`.
