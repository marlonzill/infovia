import { useEffect, useState } from 'react';
import { Check, Copy, FileCode2, FolderArchive, Terminal } from 'lucide-react';
import type { DesktopFile } from '../types/app';

export function ArchitectureExplorer() {
  const [files, setFiles] = useState<DesktopFile[]>([]);
  const [selectedPath, setSelectedPath] = useState<string>('Empacotar_EXE.bat');
  const [loading, setLoading] = useState(true);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    fetch('/api/desktop-files')
      .then((res) => res.json())
      .then((data) => {
        const list: DesktopFile[] = data.files ?? [];
        setFiles(list);
        if (list.length > 0) {
          const preferred = list.find((f) => f.path === 'Empacotar_EXE.bat') ?? list[0];
          setSelectedPath(preferred.path);
        }
      })
      .finally(() => setLoading(false));
  }, []);

  const currentFile = files.find((f) => f.path === selectedPath);

  const handleCopy = async () => {
    if (!currentFile) return;
    await navigator.clipboard.writeText(currentFile.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-5">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Empacotamento para Executável Único Windows (.exe)
            </h3>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Extraia o ZIP no Windows e dê um duplo clique em <span className="font-mono text-slate-800 dark:text-slate-200">Empacotar_EXE.bat</span> para gerar <span className="font-mono text-slate-800 dark:text-slate-200">dist\InfoViaAutomacoes.exe</span> sem janela de terminal.
            </p>
          </div>
          <a
            href="/api/download-project"
            download="InfoViaAutomacoes_Desktop.zip"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm font-semibold bg-blue-600 text-white hover:bg-blue-700 transition-colors whitespace-nowrap shrink-0"
          >
            <FolderArchive className="w-4 h-4" />
            Baixar Projeto (.zip)
          </a>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-5 pt-5 border-t border-slate-200 dark:border-slate-800">
          <div className="space-y-1">
            <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">
              1. Ambiente Isolado
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
              O script cria <span className="font-mono">.venv</span> automaticamente e instala CustomTkinter, Pandas, OpenPyXL, Pillow, Playwright e PyInstaller.
            </p>
          </div>
          <div className="space-y-1">
            <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">
              2. Sem Terminal & Sem Navegador
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
              Compilado com <span className="font-mono">--onefile --noconsole</span> e detecção automática de Chrome, Edge ou Chromium em segundo plano.
            </p>
          </div>
          <div className="space-y-1">
            <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">
              3. Manutenção Modular
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
              Regras de negócio, seletores PrimeFaces, controle de pausa/cancelamento e componentes CustomTkinter separados por módulo.
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-4 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
              Arquivos do Aplicativo Desktop
            </span>
            <span className="text-xs font-mono text-slate-400 tabular-nums">
              {files.length}
            </span>
          </div>

          <div className="max-h-[460px] overflow-auto divide-y divide-slate-100 dark:divide-slate-800/70">
            {loading ? (
              <p className="p-4 text-xs text-slate-500">Carregando módulos...</p>
            ) : (
              files.map((file) => {
                const active = file.path === selectedPath;
                const isBat = file.path.endsWith('.bat');
                return (
                  <button
                    key={file.path}
                    type="button"
                    onClick={() => setSelectedPath(file.path)}
                    className={`w-full flex items-center justify-between px-4 py-2.5 text-left text-xs transition-colors ${
                      active
                        ? 'bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 font-semibold'
                        : 'text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800/50'
                    }`}
                  >
                    <span className="flex items-center gap-2 truncate">
                      {isBat ? (
                        <Terminal className="w-3.5 h-3.5 shrink-0" />
                      ) : (
                        <FileCode2 className="w-3.5 h-3.5 shrink-0" />
                      )}
                      <span className="font-mono truncate">{file.path}</span>
                    </span>
                    <span className="font-mono text-[11px] text-slate-400 tabular-nums ml-2 shrink-0">
                      {(file.size / 1024).toFixed(1)} KB
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        <div className="lg:col-span-8 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <span className="font-mono text-xs text-slate-700 dark:text-slate-200 truncate">
              desktop_app/{selectedPath}
            </span>
            <button
              type="button"
              onClick={() => void handleCopy()}
              disabled={!currentFile}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors shrink-0"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? 'Copiado' : 'Copiar'}
            </button>
          </div>
          <pre className="flex-1 max-h-[460px] overflow-auto p-4 bg-slate-950 text-slate-200 font-mono text-xs leading-relaxed">
            <code>{currentFile?.content ?? ''}</code>
          </pre>
        </div>
      </div>
    </div>
  );
}
