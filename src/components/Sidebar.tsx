import { useState } from 'react';
import {
  Code2,
  Eye,
  EyeOff,
  FilePenLine,
  FilePlus2,
  MapPin,
  Moon,
  Sun,
} from 'lucide-react';
import type { AppSection, CompanyPreset, ThemeMode } from '../types/app';

interface SidebarProps {
  activeSection: AppSection;
  onSelectSection: (section: AppSection) => void;
  companies: CompanyPreset[];
  selectedCompany: string;
  usuario: string;
  senha: string;
  theme: ThemeMode;
  onSelectCompany: (name: string) => void;
  onChangeUsuario: (val: string) => void;
  onChangeSenha: (val: string) => void;
  onToggleTheme: (mode: ThemeMode) => void;
}

const MODULE_ITEMS: Array<{
  id: AppSection;
  label: string;
  icon: typeof FilePlus2;
}> = [
  { id: 'cadastro', label: 'Cadastrar Contratos', icon: FilePlus2 },
  { id: 'alteracao', label: 'Alterar Existentes', icon: FilePenLine },
  { id: 'enderecos', label: 'Conferência de Endereços', icon: MapPin },
];

export function Sidebar({
  activeSection,
  onSelectSection,
  companies,
  selectedCompany,
  usuario,
  senha,
  theme,
  onSelectCompany,
  onChangeUsuario,
  onChangeSenha,
  onToggleTheme,
}: SidebarProps) {
  const [showPassword, setShowPassword] = useState(false);

  return (
    <aside className="w-full lg:w-[276px] shrink-0 bg-white dark:bg-slate-900 border-b lg:border-b-0 lg:border-r border-slate-200 dark:border-slate-800 flex flex-col justify-between">
      <div className="p-5 space-y-5">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-slate-900 dark:text-slate-50 whitespace-nowrap">
            InfoVia Automações
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Automação Desktop · ERP InfoVia
          </p>
        </div>

        <div className="h-px bg-slate-200 dark:bg-slate-800" />

        <nav className="space-y-1.5" aria-label="Módulos de Automação">
          <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500 mb-2">
            Módulos de Automação
          </p>
          {MODULE_ITEMS.map(({ id, label, icon: Icon }) => {
            const active = activeSection === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => onSelectSection(id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm transition-colors text-left whitespace-nowrap ${
                  active
                    ? 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200/80 dark:border-blue-800/80 font-semibold'
                    : 'text-slate-600 dark:text-slate-300 border border-transparent hover:bg-slate-100 dark:hover:bg-slate-800/70 hover:text-slate-900 dark:hover:text-slate-100 font-medium'
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    active ? 'text-blue-600 dark:text-blue-400' : 'text-slate-400 dark:text-slate-500'
                  }`}
                />
                <span className="truncate">{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="h-px bg-slate-200 dark:bg-slate-800" />

        <nav className="space-y-1.5" aria-label="Sistema">
          <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500 mb-2">
            Sistema
          </p>
          <button
            type="button"
            onClick={() => onSelectSection('codigo')}
            className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm transition-colors text-left whitespace-nowrap ${
              activeSection === 'codigo'
                ? 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200/80 dark:border-blue-800/80 font-semibold'
                : 'text-slate-600 dark:text-slate-300 border border-transparent hover:bg-slate-100 dark:hover:bg-slate-800/70 hover:text-slate-900 dark:hover:text-slate-100 font-medium'
            }`}
          >
            <Code2
              className={`w-4 h-4 shrink-0 ${
                activeSection === 'codigo'
                  ? 'text-blue-600 dark:text-blue-400'
                  : 'text-slate-400 dark:text-slate-500'
              }`}
            />
            <span className="truncate">Código Desktop & .EXE</span>
          </button>
        </nav>

        <div className="h-px bg-slate-200 dark:bg-slate-800" />

        <section className="space-y-3">
          <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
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

        <section className="space-y-2.5">
          <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
            Tema da Interface
          </h2>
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
        </section>
      </div>

      <div className="px-5 py-3.5 border-t border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
        Navegador oculto · Painel Ao Vivo ativo
      </div>
    </aside>
  );
}
