import { useRef, useState } from 'react';
import { Download, FileText, Pause, Play, Square, Upload } from 'lucide-react';
import * as XLSX from 'xlsx';
import type { EnderecoInfo, ParticipantePDF } from '../types/app';

function normCampo(val: string): string {
  return String(val || '')
    .trim()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-zA-Z0-9\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .toLowerCase()
    .trim();
}

const LOGRADOURO_ABBR: Record<string, string> = {
  r: 'rua',
  av: 'avenida',
  avn: 'avenida',
  avd: 'avenida',
  rod: 'rodovia',
  est: 'estrada',
  trav: 'travessa',
  tv: 'travessa',
  al: 'alameda',
  pc: 'praca',
  pco: 'praca',
  pca: 'praca',
  lrg: 'largo',
  vl: 'vila',
  lot: 'loteamento',
  cond: 'condominio',
  dr: 'doutor',
  dra: 'doutora',
  prof: 'professor',
  profa: 'professora',
  eng: 'engenheiro',
  pres: 'presidente',
  pref: 'prefeito',
  gov: 'governador',
  gen: 'general',
  cel: 'coronel',
  cap: 'capitao',
  ten: 'tenente',
  maj: 'major',
  sgt: 'sargento',
  dep: 'deputado',
  sen: 'senador',
  ver: 'vereador',
  pe: 'padre',
  fr: 'frei',
  sto: 'santo',
  sta: 'santa',
  sr: 'senhor',
  sra: 'senhora',
  ns: 'nossa senhora',
  n: 'nossa',
  mal: 'marechal',
  brig: 'brigadeiro',
  alm: 'almirante',
  dom: 'dom',
  visc: 'visconde',
  br: 'barao',
  marq: 'marques',
  esq: 'esquina',
  qd: 'quadra',
  lt: 'lote',
  jd: 'jardim',
};

const BAIRRO_PREFIXOS = new Set(['vila', 'loteamento', 'jardim', 'parque', 'conjunto', 'residencial']);

function normLogradouro(val: string): string {
  const tokens = normCampo(val).split(' ').filter(Boolean);
  return tokens.map((t) => LOGRADOURO_ABBR[t] ?? t).join(' ');
}

function normBairro(val: string): string {
  const tokens = normCampo(val)
    .split(' ')
    .filter(Boolean)
    .map((t) => LOGRADOURO_ABBR[t] ?? t);
  if (tokens.length > 1 && BAIRRO_PREFIXOS.has(tokens[0])) {
    return tokens.slice(1).join(' ');
  }
  return tokens.join(' ');
}

function normCep(val: string): string {
  return String(val || '').replace(/\D/g, '');
}

function normNumero(val: string): string {
  const n = normCampo(val);
  if (n === 's n' || n === 'sn' || n === 's nr' || n === 'sem numero' || n === '' || n === '0') {
    return 'sn';
  }
  return n.replace(/^0+/, '') || 'sn';
}

function compararEnderecos(pdfEnd: EnderecoInfo, recEnd: EnderecoInfo): string[] {
  const divs: string[] = [];

  const cepRec = normCep(recEnd.cep);
  const cepPdf = normCep(pdfEnd.cep);
  if (cepRec && cepRec !== '00000000' && cepPdf !== cepRec) {
    divs.push(`CEP (${pdfEnd.cep || 'vazio'} -> ${recEnd.cep})`);
  }

  const ufRec = normCampo(recEnd.uf);
  if (ufRec && normCampo(pdfEnd.uf) !== ufRec) {
    divs.push(`UF (${pdfEnd.uf || 'vazio'} -> ${recEnd.uf})`);
  }

  const munRec = normCampo(recEnd.municipio);
  if (munRec && normCampo(pdfEnd.municipio) !== munRec) {
    divs.push(`Município (${pdfEnd.municipio || 'vazio'} -> ${recEnd.municipio})`);
  }

  const baiRec = normBairro(recEnd.bairro);
  const baiPdf = normBairro(pdfEnd.bairro);
  if (baiRec && baiPdf !== baiRec) {
    divs.push(`Bairro (${pdfEnd.bairro || 'vazio'} -> ${recEnd.bairro})`);
  }

  const logRec = normLogradouro(recEnd.logradouro);
  const logPdf = normLogradouro(pdfEnd.logradouro);
  if (logRec && logPdf !== logRec) {
    divs.push(`Logradouro (${pdfEnd.logradouro || 'vazio'} -> ${recEnd.logradouro})`);
  }

  const numRec = normNumero(recEnd.numero);
  const numPdf = normNumero(pdfEnd.numero);
  if (recEnd.numero.trim() && numRec !== 'sn' && numPdf !== numRec) {
    divs.push(`Número (${pdfEnd.numero || 'vazio'} -> ${recEnd.numero})`);
  }

  return divs;
}

export function EnderecosWorkspace() {
  const inputRef = useRef<HTMLInputElement>(null);
  const pauseRef = useRef(false);
  const cancelRef = useRef(false);

  const [fileName, setFileName] = useState('');
  const [loadingPdf, setLoadingPdf] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [participantes, setParticipantes] = useState<ParticipantePDF[]>([]);
  const [statusFilter, setStatusFilter] = useState<'todos' | 'divergentes' | 'juridicas' | 'pf'>('todos');

  const [execState, setExecState] = useState<'idle' | 'running' | 'paused' | 'done'>('idle');
  const [progress, setProgress] = useState(0);
  const [progressText, setProgressText] = useState(
    "Carregue o PDF 'Relatório de Participantes' gerado pelo ERP InfoVia."
  );
  const [logs, setLogs] = useState<string[]>([]);

  const handleUploadPdf = async (file: File) => {
    setErrorMsg('');
    setLoadingPdf(true);
    setFileName(file.name);
    setLogs([]);
    setProgress(0);
    setExecState('idle');

    try {
      const arrayBuf = await file.arrayBuffer();
      const bytes = new Uint8Array(arrayBuf);
      let binary = '';
      for (let i = 0; i < bytes.byteLength; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      const base64 = btoa(binary);

      const res = await fetch('/api/parse-participantes-pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base64 }),
      });

      const data = (await res.json()) as { participantes?: ParticipantePDF[]; error?: string };
      if (!res.ok) {
        setErrorMsg(data.error || 'Erro ao ler o PDF.');
        setParticipantes([]);
        return;
      }

      const lista = data.participantes ?? [];
      setParticipantes(lista);
      const pjCount = lista.filter((p) => p.status === 'Aguardando Consulta').length;
      const pfCount = lista.filter((p) => p.status === 'Ignorado - Pessoa Física').length;

      if (lista.length === 0) {
        setErrorMsg("Nenhum bloco de participante reconhecido. Confirme se o PDF é o 'Relatório de Participantes' do InfoVia.");
      } else {
        setProgressText(`PDF extraído: ${lista.length} participantes (${pjCount} Jurídicas · ${pfCount} PF ignoradas).`);
      }
    } catch (err) {
      setErrorMsg(`Falha ao processar o PDF: ${String(err)}`);
    } finally {
      setLoadingPdf(false);
    }
  };

  const iniciarConsultaReceita = async () => {
    const elegiveis = participantes.filter(
      (p) => p.status === 'Aguardando Consulta' || p.status === 'Erro Consulta CNPJ'
    );
    if (elegiveis.length === 0) return;

    pauseRef.current = false;
    cancelRef.current = false;
    setExecState('running');
    setProgress(0);
    setLogs([`Iniciando consulta na BrasilAPI / ReceitaWS para ${elegiveis.length} CNPJs...`]);

    const copia = [...participantes];

    for (let i = 0; i < elegiveis.length; i++) {
      while (pauseRef.current && !cancelRef.current) {
        await new Promise((r) => setTimeout(r, 150));
      }
      if (cancelRef.current) {
        setLogs((prev) => [...prev, 'Consulta cancelada pelo usuário.']);
        setExecState('done');
        return;
      }

      const target = elegiveis[i];
      const idxGlobal = copia.findIndex((p) => p.codigo === target.codigo && p.documento === target.documento);
      setProgress(Math.round((i / elegiveis.length) * 100));
      setProgressText(`Consultando ${i + 1} de ${elegiveis.length}: Cód. ${target.codigo} · ${target.nome}`);
      setLogs((prev) => [...prev, `→ Consultando CNPJ ${target.documento} (${target.codigo} · ${target.nome})...`]);

      try {
        const resp = await fetch(`/api/receita/${target.documentoLimpo}`);
        if (!resp.ok) {
          const errData = (await resp.json()) as { error?: string };
          throw new Error(errData.error || `HTTP ${resp.status}`);
        }
        const rec = (await resp.json()) as EnderecoInfo;
        const divs = compararEnderecos(target.enderecoPdf, rec);

        if (idxGlobal >= 0) {
          copia[idxGlobal] = {
            ...copia[idxGlobal],
            enderecoReceita: rec,
            divergencias: divs,
            status: divs.length > 0 ? 'Divergente (Atualizar)' : 'Atualizado (Igual)',
            detalhes:
              divs.length > 0
                ? divs.join(' | ')
                : 'Endereço do PDF já confere com a Receita Federal',
          };
          setParticipantes([...copia]);
        }
        setLogs((prev) => [
          ...prev,
          divs.length > 0
            ? `  ⚠ Divergente: ${divs.join(' | ')}`
            : '  ✓ Endereço já está idêntico ao da Receita.',
        ]);
      } catch (err) {
        if (idxGlobal >= 0) {
          copia[idxGlobal] = {
            ...copia[idxGlobal],
            status: 'Erro Consulta CNPJ',
            detalhes: String(err),
          };
          setParticipantes([...copia]);
        }
        setLogs((prev) => [...prev, `  ❌ Falha CNPJ ${target.documento}: ${String(err)}`]);
      }

      await new Promise((r) => setTimeout(r, 350));
    }

    setProgress(100);
    setProgressText('Consulta concluída! Use o aplicativo desktop .exe para gravar os divergentes no InfoVia.');
    setLogs((prev) => [...prev, '✓ Validação Receita Federal finalizada.']);
    setExecState('done');
  };

  const togglePause = () => {
    pauseRef.current = !pauseRef.current;
    setExecState(pauseRef.current ? 'paused' : 'running');
    setLogs((prev) => [
      ...prev,
      pauseRef.current ? '⏸ Consulta pausada.' : '▶ Consulta retomada.',
    ]);
  };

  const cancelarConsulta = () => {
    cancelRef.current = true;
    pauseRef.current = false;
  };

  const exportarExcel = () => {
    if (participantes.length === 0) return;
    const rows = participantes.map((p) => ({
      Código: p.codigo,
      Nome: p.nome,
      Tipo: p.tipo,
      'CNPJ/CPF': p.documento,
      Situação: p.situacao,
      'Logradouro (PDF)': p.enderecoPdf.logradouro,
      'Número (PDF)': p.enderecoPdf.numero,
      'Bairro (PDF)': p.enderecoPdf.bairro,
      'Município (PDF)': p.enderecoPdf.municipio,
      'UF (PDF)': p.enderecoPdf.uf,
      'CEP (PDF)': p.enderecoPdf.cep,
      'Logradouro (Receita)': p.enderecoReceita?.logradouro ?? '',
      'Número (Receita)': p.enderecoReceita?.numero ?? '',
      'Bairro (Receita)': p.enderecoReceita?.bairro ?? '',
      'Município (Receita)': p.enderecoReceita?.municipio ?? '',
      'UF (Receita)': p.enderecoReceita?.uf ?? '',
      'CEP (Receita)': p.enderecoReceita?.cep ?? '',
      Status: p.status,
      Detalhes: p.detalhes,
    }));
    const wb = XLSX.utils.book_new();
    const ws = XLSX.utils.json_to_sheet(rows);
    XLSX.utils.book_append_sheet(wb, ws, 'Enderecos');
    XLSX.writeFile(wb, 'conferencia_enderecos_infovia.xlsx');
  };

  const totalPdf = participantes.length;
  const totalPf = participantes.filter((p) => p.status === 'Ignorado - Pessoa Física').length;
  const totalPj = participantes.filter((p) => p.tipo === 'Jurídica' && p.status !== 'CNPJ Inválido').length;
  const totalDiv = participantes.filter((p) => p.status === 'Divergente (Atualizar)').length;

  const filtered = participantes.filter((p) => {
    if (statusFilter === 'divergentes') return p.status === 'Divergente (Atualizar)';
    if (statusFilter === 'juridicas') return p.tipo === 'Jurídica';
    if (statusFilter === 'pf') return p.status === 'Ignorado - Pessoa Física';
    return true;
  });

  return (
    <div className="space-y-5">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3 min-w-0">
            <input
              ref={inputRef}
              type="file"
              accept=".pdf"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleUploadPdf(f);
              }}
            />
            <button
              type="button"
              disabled={execState === 'running' || execState === 'paused'}
              onClick={() => inputRef.current?.click()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-45 transition-colors whitespace-nowrap shrink-0"
            >
              <Upload className="w-4 h-4" />
              {loadingPdf ? 'Extraindo PDF...' : 'Selecionar PDF (Participantes)'}
            </button>
            <span className="text-sm text-slate-500 dark:text-slate-400 truncate max-w-xs">
              {fileName || 'Relatório de Participantes (.pdf)'}
            </span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={execState !== 'running' && execState !== 'paused'}
              onClick={togglePause}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-semibold bg-amber-600 text-white hover:bg-amber-700 disabled:opacity-40 disabled:pointer-events-none transition-colors whitespace-nowrap shrink-0"
            >
              <Pause className="w-4 h-4" />
              {execState === 'paused' ? 'Retomar' : 'Pausar'}
            </button>
            <button
              type="button"
              disabled={execState !== 'running' && execState !== 'paused'}
              onClick={cancelarConsulta}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-semibold bg-red-600 text-white hover:bg-red-700 disabled:opacity-40 disabled:pointer-events-none transition-colors whitespace-nowrap shrink-0"
            >
              <Square className="w-4 h-4" />
              Cancelar
            </button>
          </div>
        </div>

        <div className="h-px bg-slate-100 dark:bg-slate-800" />

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={totalPj === 0 || execState === 'running' || execState === 'paused'}
              onClick={() => void iniciarConsultaReceita()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-45 disabled:pointer-events-none transition-colors whitespace-nowrap shrink-0"
            >
              <Play className="w-4 h-4" />
              1. Consultar Receita Federal
            </button>
            <span className="text-xs text-slate-500 dark:text-slate-400">
              Para gravar os divergentes diretamente no ERP InfoVia, execute o passo 2 no aplicativo desktop (.exe).
            </span>
          </div>
          <span className="font-mono tabular-nums text-xs text-slate-500 dark:text-slate-400 shrink-0">
            {progress}%
          </span>
        </div>

        <div className="space-y-1.5">
          <div className="text-xs text-slate-500 dark:text-slate-400">
            {progressText}
          </div>
          <div className="h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
            <div
              className="h-full bg-blue-600 transition-all duration-200"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 rounded-xl p-4 text-sm text-red-700 dark:text-red-300">
          {errorMsg}
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Participantes no PDF</p>
          <p className="text-2xl font-bold text-slate-900 dark:text-slate-50 mt-1 font-mono tabular-nums">
            {totalPdf}
          </p>
        </div>
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Ignorados (Pessoa Física)</p>
          <p className="text-2xl font-bold text-slate-500 dark:text-slate-400 mt-1 font-mono tabular-nums">
            {totalPf}
          </p>
        </div>
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Jurídicas Válidas</p>
          <p className="text-2xl font-bold text-blue-600 dark:text-blue-400 mt-1 font-mono tabular-nums">
            {totalPj}
          </p>
        </div>
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Divergentes (Atualizar)</p>
          <p className="text-2xl font-bold text-amber-600 dark:text-amber-400 mt-1 font-mono tabular-nums">
            {totalDiv}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-8 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
          <div className="px-5 py-3 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
              {(
                [
                  ['todos', 'Todos'],
                  ['divergentes', 'Divergentes'],
                  ['juridicas', 'Jurídicas'],
                  ['pf', 'Ignorados (PF)'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setStatusFilter(key)}
                  className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors whitespace-nowrap ${
                    statusFilter === key
                      ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-50 shadow-sm'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <button
              type="button"
              disabled={participantes.length === 0}
              onClick={exportarExcel}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-40 transition-colors whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5" />
              Exportar Conferência (.xlsx)
            </button>
          </div>

          {participantes.length === 0 ? (
            <div className="p-10 text-center space-y-2">
              <FileText className="w-8 h-8 text-slate-400 mx-auto" />
              <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
                Nenhum PDF carregado
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                Envie o PDF &ldquo;Relatório de Participantes&rdquo; do InfoVia para extrair Código, Nome, Tipo, CNPJ/CPF e Endereço, filtrando Pessoa Física automaticamente.
              </p>
            </div>
          ) : (
            <div className="max-h-[360px] overflow-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="sticky top-0 bg-slate-50 dark:bg-slate-800/90 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="py-2.5 px-3 font-medium">Código</th>
                    <th className="py-2.5 px-3 font-medium">Nome</th>
                    <th className="py-2.5 px-3 font-medium">Tipo</th>
                    <th className="py-2.5 px-3 font-medium">CNPJ / CPF</th>
                    <th className="py-2.5 px-3 font-medium">Endereço Extraído (PDF)</th>
                    <th className="py-2.5 px-3 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {filtered.map((p) => {
                    const statusColor =
                      p.status === 'Ignorado - Pessoa Física'
                        ? 'text-slate-400'
                        : p.status === 'Divergente (Atualizar)'
                          ? 'text-amber-600 dark:text-amber-400 font-medium'
                          : p.status === 'Atualizado (Igual)'
                            ? 'text-emerald-600 dark:text-emerald-400 font-medium'
                            : 'text-slate-700 dark:text-slate-300';

                    const end = p.enderecoPdf;
                    const endResumo = end.bruto
                      ? `${end.logradouro}, ${end.numero} · ${end.bairro} · ${end.municipio}-${end.uf} (${end.cep})`
                      : 'Sem endereço';

                    return (
                      <tr key={`${p.codigo}-${p.documento}`} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 px-3 font-mono tabular-nums text-slate-700 dark:text-slate-300">
                          {p.codigo}
                        </td>
                        <td className="py-2.5 px-3 text-slate-900 dark:text-slate-100 max-w-[180px] truncate">
                          {p.nome}
                        </td>
                        <td className="py-2.5 px-3 text-slate-600 dark:text-slate-300">
                          {p.tipo}
                        </td>
                        <td className="py-2.5 px-3 font-mono tabular-nums text-slate-600 dark:text-slate-300 whitespace-nowrap">
                          {p.documento}
                        </td>
                        <td className="py-2.5 px-3 text-slate-600 dark:text-slate-300 max-w-[230px] truncate" title={p.detalhes || end.bruto}>
                          {endResumo}
                        </td>
                        <td className={`py-2.5 px-3 whitespace-nowrap ${statusColor}`}>
                          {p.status}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="xl:col-span-4 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl flex flex-col overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Log de Consulta (Receita)
            </h3>
          </div>
          <div className="flex-1 min-h-[260px] max-h-[360px] bg-slate-950 text-slate-200 p-4 font-mono text-xs overflow-auto space-y-1">
            {logs.length === 0 ? (
              <p className="text-slate-500">
                Carregue o PDF e clique em &ldquo;1. Consultar Receita Federal&rdquo; para comparar endereços em tempo real.
              </p>
            ) : (
              logs.map((l, idx) => (
                <div key={idx} className="leading-relaxed">
                  {l}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
