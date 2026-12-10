import { useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Download,
  FileSpreadsheet,
  Pause,
  Play,
  Square,
  Upload,
} from 'lucide-react';
import type { ValidationResult } from '../types/app';
import { parseAndValidateSpreadsheet } from '../utils/excelValidator';

interface SpreadsheetWorkspaceProps {
  mode: 'cadastro' | 'alteracao';
  usuario: string;
}

export function SpreadsheetWorkspace({ mode, usuario }: SpreadsheetWorkspaceProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState<string>('');
  const [validation, setValidation] = useState<ValidationResult | null>(null);
  const [expandedKeys, setExpandedKeys] = useState<Record<string, boolean>>({});
  const [simState, setSimState] = useState<'idle' | 'running' | 'paused' | 'done'>('idle');
  const [simIndex, setSimIndex] = useState(0);
  const [simLogs, setSimLogs] = useState<string[]>([]);
  const timerRef = useRef<number | null>(null);

  const isCadastro = mode === 'cadastro';
  const templateHref = isCadastro ? '/api/template/cadastro' : '/api/template/alteracao';
  const templateDownload = isCadastro
    ? 'modelo_contratos_aba_unica.xlsx'
    : 'modelo_alteracoes_aba_unica.xlsx';
  const templateLabel = isCadastro ? 'Modelo — Cadastro (.xlsx)' : 'Modelo — Alteração (.xlsx)';

  const handleFile = async (file: File) => {
    setFileName(file.name);
    setSimState('idle');
    setSimIndex(0);
    setSimLogs([]);
    const res = await parseAndValidateSpreadsheet(file, mode);
    setValidation(res);
    setExpandedKeys({});
  };

  const toggleExpand = (chave: string) => {
    setExpandedKeys((prev) => ({ ...prev, [chave]: !prev[chave] }));
  };

  const startDryRun = () => {
    if (!validation?.valid || validation.groups.length === 0) return;
    if (timerRef.current) window.clearInterval(timerRef.current);

    setSimState('running');
    setSimIndex(0);
    setSimLogs([
      `Simulação de fluxo iniciada (${isCadastro ? 'Cadastro de Contratos' : 'Alteração de Contratos'})`,
      `Usuário configurado: ${usuario || 'não informado'}`,
    ]);

    let idx = 0;
    const total = validation.groups.length;
    timerRef.current = window.setInterval(() => {
      setSimState((curr) => {
        if (curr === 'paused') return 'paused';
        if (idx >= total) {
          if (timerRef.current) window.clearInterval(timerRef.current);
          setSimLogs((prev) => [
            ...prev,
            'Simulação concluída. Use o .exe no Windows para executar no ERP InfoVia real.',
          ]);
          return 'done';
        }
        const g = validation.groups[idx];
        setSimIndex(idx + 1);
        setSimLogs((prev) => [
          ...prev,
          `[${idx + 1}/${total}] Contrato ${g.numeroContrato} · ${g.cliente} (${g.itens.length} itens)`,
        ]);
        idx += 1;
        return 'running';
      });
    }, 550);
  };

  const togglePause = () => {
    setSimState((prev) => {
      const next = prev === 'paused' ? 'running' : 'paused';
      setSimLogs((logs) => [
        ...logs,
        next === 'paused' ? 'Execução pausada no ponto seguro.' : 'Execução retomada.',
      ]);
      return next;
    });
  };

  const cancelDryRun = () => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    setSimState('idle');
    setSimLogs((prev) => [...prev, 'Execução cancelada pelo usuário.']);
  };

  const progressPct =
    validation && validation.totalContracts > 0
      ? Math.round((simIndex / validation.totalContracts) * 100)
      : 0;

  return (
    <div className="space-y-5">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3 min-w-0">
            <input
              ref={inputRef}
              type="file"
              accept=".xlsx,.xls"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleFile(f);
              }}
            />
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors whitespace-nowrap shrink-0"
            >
              <Upload className="w-4 h-4" />
              Selecionar Planilha (.xlsx)
            </button>
            <span className="text-sm text-slate-500 dark:text-slate-400 truncate max-w-xs">
              {fileName ||
                (isCadastro
                  ? 'Nenhuma planilha de cadastro carregada'
                  : 'Nenhuma planilha de alteração carregada')}
            </span>
          </div>

          <a
            href={templateHref}
            download={templateDownload}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors whitespace-nowrap shrink-0 self-start md:self-auto"
          >
            <Download className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" />
            {templateLabel}
          </a>
        </div>

        <div className="h-px bg-slate-100 dark:bg-slate-800" />

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!validation?.valid || simState === 'running' || simState === 'paused'}
              onClick={startDryRun}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-45 disabled:pointer-events-none transition-colors whitespace-nowrap shrink-0"
            >
              <Play className="w-4 h-4" />
              {isCadastro ? 'Testar Cadastro na Fila' : 'Testar Alteração na Fila'}
            </button>
            <button
              type="button"
              disabled={simState !== 'running' && simState !== 'paused'}
              onClick={togglePause}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-semibold bg-amber-600 text-white hover:bg-amber-700 disabled:opacity-40 disabled:pointer-events-none transition-colors whitespace-nowrap shrink-0"
            >
              <Pause className="w-4 h-4" />
              {simState === 'paused' ? 'Retomar' : 'Pausar'}
            </button>
            <button
              type="button"
              disabled={simState !== 'running' && simState !== 'paused'}
              onClick={cancelDryRun}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-semibold bg-red-600 text-white hover:bg-red-700 disabled:opacity-40 disabled:pointer-events-none transition-colors whitespace-nowrap shrink-0"
            >
              <Square className="w-4 h-4" />
              Cancelar
            </button>
          </div>

          <span className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
            Progresso: {progressPct}%
          </span>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>
              {simState === 'running'
                ? `Validando contrato ${simIndex} de ${validation?.totalContracts ?? 0}`
                : simState === 'paused'
                  ? 'Execução pausada'
                  : simState === 'done'
                    ? 'Pré-validação da fila finalizada'
                    : isCadastro
                      ? 'Use o botão "Modelo — Cadastro (.xlsx)" se precisar da estrutura de colunas para novos contratos.'
                      : 'Use o botão "Modelo — Alteração (.xlsx)" se precisar da estrutura de colunas para alterações.'}
            </span>
          </div>
          <div className="h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
            <div
              className="h-full bg-blue-600 transition-all duration-200"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>
      </div>

      {validation && !validation.valid && (
        <div className="bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 rounded-xl p-4 text-sm text-red-700 dark:text-red-300">
          Erro na validação da planilha: {validation.error}
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Contratos únicos</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-50 mt-1 font-mono tabular-nums">
            {validation?.totalContracts ?? 0}
          </p>
        </div>
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Total de itens</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-50 mt-1 font-mono tabular-nums">
            {validation?.totalItems ?? 0}
          </p>
        </div>
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Linhas lidas</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-50 mt-1 font-mono tabular-nums">
            {validation?.totalRows ?? 0}
          </p>
        </div>
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Processados no teste</p>
          <p className="text-2xl font-bold text-emerald-600 dark:text-emerald-400 mt-1 font-mono tabular-nums">
            {simIndex}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              {isCadastro ? 'Fila de Novos Contratos' : 'Fila de Alterações de Contratos'}
            </h3>
            <span className="text-xs text-slate-500 dark:text-slate-400">
              {isCadastro ? 'Aba única · Cadastro' : 'Aba única · Alteração'}
            </span>
          </div>

          {!validation?.valid ? (
            <div className="p-10 text-center space-y-2">
              <FileSpreadsheet className="w-8 h-8 text-slate-400 mx-auto" />
              <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
                Nenhuma planilha carregada
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                Envie a planilha .xlsx ou baixe o arquivo modelo acima para conferir o agrupamento por contrato antes de rodar no aplicativo desktop.
              </p>
            </div>
          ) : (
            <div className="max-h-[340px] overflow-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead className="sticky top-0 bg-slate-50 dark:bg-slate-800/90 text-xs text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="py-2.5 px-4 font-medium w-10"></th>
                    <th className="py-2.5 px-3 font-medium">Linha</th>
                    <th className="py-2.5 px-3 font-medium">Contrato</th>
                    <th className="py-2.5 px-3 font-medium">Cliente</th>
                    <th className="py-2.5 px-3 font-medium text-right">Itens</th>
                    <th className="py-2.5 px-4 font-medium text-right">
                      {isCadastro ? 'Mensalidade' : 'Soma'}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {validation.groups.map((g) => {
                    const isOpen = !!expandedKeys[g.chave];
                    return (
                      <tr key={g.chave} className="align-top hover:bg-slate-50 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 px-4">
                          {g.itens.length > 0 && (
                            <button
                              type="button"
                              onClick={() => toggleExpand(g.chave)}
                              className="text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                              aria-label="Expandir itens"
                            >
                              {isOpen ? (
                                <ChevronDown className="w-4 h-4" />
                              ) : (
                                <ChevronRight className="w-4 h-4" />
                              )}
                            </button>
                          )}
                        </td>
                        <td className="py-2.5 px-3 font-mono text-xs text-slate-500 tabular-nums">
                          {g.linha}
                        </td>
                        <td className="py-2.5 px-3 font-mono text-xs text-slate-700 dark:text-slate-300 tabular-nums">
                          {g.numeroContrato}
                        </td>
                        <td className="py-2.5 px-3 text-slate-900 dark:text-slate-100">
                          <div className="truncate max-w-[230px]">{g.cliente}</div>
                          {isOpen && g.itens.length > 0 && (
                            <div className="mt-2 space-y-1 text-xs text-slate-500 dark:text-slate-400 border-t border-slate-100 dark:border-slate-800 pt-1.5">
                              {g.itens.map((it, idx) => (
                                <div key={idx} className="flex items-center justify-between gap-3">
                                  <span className="truncate">
                                    {it.codigo || it.nome}
                                  </span>
                                  <span className="font-mono tabular-nums shrink-0">
                                    R$ {it.valorUnitario} · Qtd {it.quantidade}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-3 font-mono text-xs text-right text-slate-600 dark:text-slate-300 tabular-nums">
                          {g.itens.length}
                        </td>
                        <td className="py-2.5 px-4 font-mono text-xs text-right text-slate-700 dark:text-slate-200 tabular-nums">
                          {g.valorPrincipal === '—' ? '—' : `R$ ${g.valorPrincipal}`}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="xl:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl flex flex-col overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Console de Validação
            </h3>
          </div>
          <div className="flex-1 min-h-[260px] max-h-[340px] bg-slate-950 text-slate-200 p-4 font-mono text-xs overflow-auto space-y-1">
            {simLogs.length === 0 ? (
              <p className="text-slate-500">
                Aguardando planilha e início do teste de fila...
              </p>
            ) : (
              simLogs.map((line, i) => (
                <div key={i} className="leading-relaxed">
                  {line}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
