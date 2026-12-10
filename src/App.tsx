import { useEffect, useState } from 'react';
import { FolderArchive } from 'lucide-react';
import { ArchitectureExplorer } from './components/ArchitectureExplorer';
import { EnderecosWorkspace } from './components/EnderecosWorkspace';
import { Sidebar } from './components/Sidebar';
import { SpreadsheetWorkspace } from './components/SpreadsheetWorkspace';
import type { AppSection, CompanyPreset, ThemeMode } from './types/app';

const COMPANY_PRESETS: CompanyPreset[] = [
  {
    name: 'Segala Comércio',
    usuario: 'infovia45@infovia.com.br',
    senha: 'qazwsx22',
  },
  {
    name: 'Segala Contabilidade',
    usuario: 'suporteinfoviasegala',
    senha: 'qazwsx22',
  },
  {
    name: 'Outra Empresa (Digitar manualmente)',
    usuario: '',
    senha: '',
  },
];

const SECTION_META: Record<
  AppSection,
  { breadcrumb: string; title: string; subtitle: string }
> = {
  cadastro: {
    breadcrumb: 'InfoVia Automações / Contratos / Cadastrar',
    title: 'Cadastrar Contratos',
    subtitle:
      'Envie a planilha de novos contratos em aba única para validar o agrupamento antes de lançar no ERP.',
  },
  alteracao: {
    breadcrumb: 'InfoVia Automações / Contratos / Alterar Existentes',
    title: 'Alterar Contratos Existentes',
    subtitle:
      'Atualize contratos ativos em lote com adição de itens, soma na mensalidade e observações.',
  },
  enderecos: {
    breadcrumb: 'InfoVia Automações / Participantes / Endereços',
    title: 'Conferência de Endereços',
    subtitle:
      'Extraia o Relatório de Participantes (.pdf), consulte CNPJs na Receita Federal e compare divergências.',
  },
  codigo: {
    breadcrumb: 'InfoVia Automações / Sistema / Código Desktop & .EXE',
    title: 'Código Desktop & Executável (.exe)',
    subtitle:
      'Inspecione os módulos Python/Playwright do aplicativo desktop e baixe o pacote pronto para gerar o .exe.',
  },
};

export default function App() {
  const [selectedCompany, setSelectedCompany] = useState(COMPANY_PRESETS[0].name);
  const [usuario, setUsuario] = useState(COMPANY_PRESETS[0].usuario);
  const [senha, setSenha] = useState(COMPANY_PRESETS[0].senha);
  const [theme, setTheme] = useState<ThemeMode>('dark');
  const [activeSection, setActiveSection] = useState<AppSection>('cadastro');

  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'dark') {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [theme]);

  const handleSelectCompany = (name: string) => {
    setSelectedCompany(name);
    const preset = COMPANY_PRESETS.find((c) => c.name === name);
    if (preset) {
      setUsuario(preset.usuario);
      setSenha(preset.senha);
    }
  };

  const meta = SECTION_META[activeSection];

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <Sidebar
        activeSection={activeSection}
        onSelectSection={setActiveSection}
        companies={COMPANY_PRESETS}
        selectedCompany={selectedCompany}
        usuario={usuario}
        senha={senha}
        theme={theme}
        onSelectCompany={handleSelectCompany}
        onChangeUsuario={setUsuario}
        onChangeSenha={setSenha}
        onToggleTheme={setTheme}
      />

      <main className="flex-1 min-w-0 flex flex-col">
        <header className="bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="min-w-0">
            <p className="text-[11px] font-medium text-slate-400 dark:text-slate-500 truncate">
              {meta.breadcrumb}
            </p>
            <h2 className="text-lg font-bold tracking-tight text-slate-900 dark:text-slate-50 mt-0.5">
              {meta.title}
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 truncate">
              {meta.subtitle}
            </p>
          </div>

          <div className="flex items-center gap-4 shrink-0">
            <span className="hidden xl:inline text-xs text-slate-500 dark:text-slate-400 whitespace-nowrap">
              {selectedCompany} · {usuario || 'usuário não informado'}
            </span>
            <a
              href="/api/download-project"
              download="InfoViaAutomacoes_Desktop.zip"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-blue-600 text-white hover:bg-slate-800 dark:hover:bg-blue-700 transition-colors whitespace-nowrap shrink-0"
            >
              <FolderArchive className="w-3.5 h-3.5" />
              Baixar Projeto (.zip)
            </a>
          </div>
        </header>

        <div className="flex-1 p-6 max-w-[1320px] w-full mx-auto">
          {activeSection === 'codigo' ? (
            <ArchitectureExplorer />
          ) : activeSection === 'enderecos' ? (
            <EnderecosWorkspace />
          ) : (
            <SpreadsheetWorkspace
              key={activeSection}
              mode={activeSection}
              usuario={usuario}
            />
          )}
        </div>
      </main>
    </div>
  );
}
