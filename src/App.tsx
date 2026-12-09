import { useEffect, useState } from 'react';
import { FolderArchive } from 'lucide-react';
import { ArchitectureExplorer } from './components/ArchitectureExplorer';
import { EnderecosWorkspace } from './components/EnderecosWorkspace';
import { Sidebar } from './components/Sidebar';
import { SpreadsheetWorkspace } from './components/SpreadsheetWorkspace';
import type { BrowserMode, CompanyPreset, OperationMode, ThemeMode } from './types/app';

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

export default function App() {
  const [selectedCompany, setSelectedCompany] = useState(COMPANY_PRESETS[0].name);
  const [usuario, setUsuario] = useState(COMPANY_PRESETS[0].usuario);
  const [senha, setSenha] = useState(COMPANY_PRESETS[0].senha);
  const [browserMode, setBrowserMode] = useState<BrowserMode>('oculto');
  const [theme, setTheme] = useState<ThemeMode>('dark');
  const [operationMode, setOperationMode] = useState<OperationMode>('cadastro');
  const [activeView, setActiveView] = useState<'validador' | 'codigo'>('validador');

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

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <Sidebar
        companies={COMPANY_PRESETS}
        selectedCompany={selectedCompany}
        usuario={usuario}
        senha={senha}
        browserMode={browserMode}
        theme={theme}
        onSelectCompany={handleSelectCompany}
        onChangeUsuario={setUsuario}
        onChangeSenha={setSenha}
        onChangeBrowserMode={setBrowserMode}
        onToggleTheme={setTheme}
      />

      <main className="flex-1 min-w-0 flex flex-col">
        <header className="bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-slate-50 whitespace-nowrap">
                {operationMode === 'enderecos' && activeView === 'validador'
                  ? 'Atualização de Endereços'
                  : 'Automação de Contratos'}
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {selectedCompany} · {usuario || 'usuário não informado'}
              </p>
            </div>

            <nav className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
              <button
                type="button"
                onClick={() => setActiveView('validador')}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 ${
                  activeView === 'validador'
                    ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                Validador de Arquivos
              </button>
              <button
                type="button"
                onClick={() => setActiveView('codigo')}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 ${
                  activeView === 'codigo'
                    ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                Código Desktop & .EXE
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-3">
            {activeView === 'validador' && (
              <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
                <button
                  type="button"
                  onClick={() => setOperationMode('cadastro')}
                  className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 ${
                    operationMode === 'cadastro'
                      ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  Cadastrar Contratos
                </button>
                <button
                  type="button"
                  onClick={() => setOperationMode('alteracao')}
                  className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 ${
                    operationMode === 'alteracao'
                      ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  Alterar Existentes
                </button>
                <button
                  type="button"
                  onClick={() => setOperationMode('enderecos')}
                  className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap shrink-0 ${
                    operationMode === 'enderecos'
                      ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  Endereços (PDF)
                </button>
              </div>
            )}

            <a
              href="/api/download-project"
              download="InfoViaContratos_Desktop.zip"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-blue-600 text-white hover:bg-slate-800 dark:hover:bg-blue-700 transition-colors whitespace-nowrap shrink-0"
            >
              <FolderArchive className="w-3.5 h-3.5" />
              Baixar Projeto (.zip)
            </a>
          </div>
        </header>

        <div className="flex-1 p-6 max-w-[1320px] w-full mx-auto">
          {activeView === 'codigo' ? (
            <ArchitectureExplorer />
          ) : operationMode === 'enderecos' ? (
            <EnderecosWorkspace />
          ) : (
            <SpreadsheetWorkspace mode={operationMode} usuario={usuario} />
          )}
        </div>
      </main>
    </div>
  );
}
