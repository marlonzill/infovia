import { useState } from 'react';
import { Download, Eye, EyeOff, Moon, Sun } from 'lucide-react';
import type { BrowserMode, CompanyPreset, ThemeMode } from '../types/app';

interface SidebarProps {
  companies: CompanyPreset[];
  selectedCompany: string;
  usuario: string;
  senha: string;
  browserMode: BrowserMode;
  theme: ThemeMode;
  onSelectCompany: (name: string) => void;
  onChangeUsuario: (val: string) => void;
  onChangeSenha: (val: string) => void;
  onChangeBrowserMode: (mode: BrowserMode) => void;
  onToggleTheme: (mode: ThemeMode) => void;
}

export function Sidebar({
  companies,
  selectedCompany,
  usuario,
  senha,
  browserMode,
  theme,
  onSelectCompany,
  onChangeUsuario,
  onChangeSenha,
  onChangeBrowserMode,
  onToggleTheme,
}: SidebarProps) {
  const [showPassword, setShowPassword] = useState(false);

  return (
    <aside className="w-full lg:w-[290px] shrink-0 bg-white dark:bg-slate-900 border-b lg:border-b-0 lg:border-r border-slate-200 dark:border-slate-800 flex flex-col justify-between">
      <div className="p-5 space-y-6">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-slate-900 dark:text-slate-50 whitespace-nowrap">
            InfoVia Contratos
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            CustomTkinter Desktop · ERP InfoVia
          </p>
        </div>

        <div className="h-px bg-slate-200 dark:bg-slate-800" />

        <section className="space-y-3">
          <h2 className="text-xs font-semibold text-slate-700 dark:text-slate-300">
            Empresa & Acesso
          </h2>

          <div>
            <label className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
              Empresa cadastrada
            </label>
            <select
              value={selectedCompany}
              onChange={(e) => onSelectCompany(e.target.value)}
              className="w-full h-9 px-3 rounded-lg text-sm bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              {companies.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
              Usuário / E-mail
            </label>
            <input
              type="text"
              value={usuario}
              onChange={(e) => onChangeUsuario(e.target.value)}
              placeholder="usuario@empresa.com.br"
              className="w-full h-9 px-3 rounded-lg text-sm bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
              Senha
            </label>
            <div className="flex items-center gap-1.5">
              <input
                type={showPassword ? 'text' : 'password'}
                value={senha}
                onChange={(e) => onChangeSenha(e.target.value)}
                placeholder="Senha do ERP"
                className="w-full h-9 px-3 rounded-lg text-sm bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}
                className="h-9 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
        </section>

        <div className="h-px bg-slate-200 dark:bg-slate-800" />

        <section className="space-y-3">
          <h2 className="text-xs font-semibold text-slate-700 dark:text-slate-300">
            Preferências do Executável
          </h2>

          <div>
            <span className="block text-xs text-slate-500 dark:text-slate-400 mb-1.5">
              Modo do navegador Playwright
            </span>
            <div className="grid grid-cols-2 gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
              <button
                type="button"
                onClick={() => onChangeBrowserMode('oculto')}
                className={`py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap ${
                  browserMode === 'oculto'
                    ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                Oculto
              </button>
              <button
                type="button"
                onClick={() => onChangeBrowserMode('visivel')}
                className={`py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap ${
                  browserMode === 'visivel'
                    ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                Visível
              </button>
            </div>
          </div>

          <div>
            <span className="block text-xs text-slate-500 dark:text-slate-400 mb-1.5">
              Tema CustomTkinter
            </span>
            <div className="grid grid-cols-2 gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
              <button
                type="button"
                onClick={() => onToggleTheme('dark')}
                className={`flex items-center justify-center gap-1.5 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap ${
                  theme === 'dark'
                    ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                <Moon className="w-3.5 h-3.5" />
                Escuro
              </button>
              <button
                type="button"
                onClick={() => onToggleTheme('light')}
                className={`flex items-center justify-center gap-1.5 py-1.5 text-xs font-medium rounded-md transition-colors whitespace-nowrap ${
                  theme === 'light'
                    ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                <Sun className="w-3.5 h-3.5" />
                Claro
              </button>
            </div>
          </div>
        </section>

        <div className="h-px bg-slate-200 dark:bg-slate-800" />

        <section className="space-y-2">
          <h2 className="text-xs font-semibold text-slate-700 dark:text-slate-300">
            Planilhas Modelo (.xlsx)
          </h2>

          <a
            href="/api/template/cadastro"
            download="modelo_contratos_aba_unica.xlsx"
            className="flex items-center justify-between w-full px-3 py-2 rounded-lg text-xs font-medium bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
          >
            <span>Modelo — Cadastro</span>
            <Download className="w-3.5 h-3.5 text-slate-400" />
          </a>

          <a
            href="/api/template/alteracao"
            download="modelo_alteracoes_aba_unica.xlsx"
            className="flex items-center justify-between w-full px-3 py-2 rounded-lg text-xs font-medium bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
          >
            <span>Modelo — Alteração</span>
            <Download className="w-3.5 h-3.5 text-slate-400" />
          </a>
        </section>
      </div>

      <div className="px-5 py-3.5 border-t border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
        Seletores PrimeFaces · Windows .exe
      </div>
    </aside>
  );
}
