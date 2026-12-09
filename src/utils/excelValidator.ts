import * as XLSX from 'xlsx';
import type {
  ContractItemPreview,
  ExcelRow,
  GroupedContract,
  OperationMode,
  ValidationResult,
} from '../types/app';

export function normalizarTexto(valor: unknown): string {
  const texto = String(valor ?? '').trim();
  return texto
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ')
    .toLowerCase();
}

export function temValor(valor: unknown): boolean {
  if (valor === null || valor === undefined) return false;
  if (typeof valor === 'number' && Number.isNaN(valor)) return false;
  const texto = String(valor).trim();
  return texto !== '' && texto.toLowerCase() !== 'nan';
}

export function limparCodigo(valor: unknown): string {
  if (!temValor(valor)) return '';
  let texto = String(valor).trim();
  if (texto.endsWith('.0')) {
    texto = texto.slice(0, -2);
  }
  return texto;
}

export function parseMoeda(valor: unknown): number {
  if (!temValor(valor)) return 0;
  if (typeof valor === 'number') return valor;
  let texto = String(valor).replace('R$', '').trim();
  if (texto.includes(',')) {
    texto = texto.replace(/\./g, '').replace(',', '.');
  }
  const num = Number.parseFloat(texto);
  return Number.isNaN(num) ? 0 : num;
}

export function formatarValor(valor: unknown): string {
  if (!temValor(valor)) return '0,00';
  return parseMoeda(valor).toFixed(2).replace('.', ',');
}

export function formatarDecimal(valor: unknown): string {
  const raw = String(valor ?? '').trim().replace(',', '.');
  const num = Number.parseFloat(raw);
  if (Number.isNaN(num)) {
    return String(valor ?? '').trim().replace('.', ',');
  }
  return num.toFixed(2).replace('.', ',');
}

export function formatarData(valor: unknown): string {
  if (!temValor(valor)) return '';
  if (valor instanceof Date) {
    const d = String(valor.getUTCDate()).padStart(2, '0');
    const m = String(valor.getUTCMonth() + 1).padStart(2, '0');
    const y = valor.getUTCFullYear();
    return `${d}/${m}/${y}`;
  }
  if (typeof valor === 'number') {
    const parsed = XLSX.SSF.parse_date_code(valor);
    if (parsed) {
      const d = String(parsed.d).padStart(2, '0');
      const m = String(parsed.m).padStart(2, '0');
      return `${d}/${m}/${parsed.y}`;
    }
  }
  return String(valor).trim();
}

export function obterColunaFlex(row: ExcelRow, candidatos: string[]): unknown {
  const mapa = new Map<string, string>();
  for (const col of Object.keys(row)) {
    mapa.set(normalizarTexto(col), col);
  }
  for (const cand of candidatos) {
    const orig = mapa.get(normalizarTexto(cand));
    if (orig !== undefined && temValor(row[orig])) {
      return row[orig];
    }
  }
  return null;
}

export async function parseAndValidateSpreadsheet(
  file: File,
  modo: OperationMode
): Promise<ValidationResult> {
  const buffer = await file.arrayBuffer();
  const workbook = XLSX.read(buffer, { type: 'array', cellDates: true });
  const firstSheetName = workbook.SheetNames[0];
  if (!firstSheetName) {
    return {
      valid: false,
      error: 'A planilha não possui abas válidas.',
      totalRows: 0,
      totalContracts: 0,
      totalItems: 0,
      groups: [],
      columns: [],
    };
  }

  const sheet = workbook.Sheets[firstSheetName];
  const rawRows = XLSX.utils.sheet_to_json<ExcelRow>(sheet, { defval: '' });

  const rows: ExcelRow[] = rawRows.map((row) => {
    const clean: ExcelRow = {};
    for (const [k, v] of Object.entries(row)) {
      clean[k.trim()] = v;
    }
    return clean;
  });

  const columns = rows.length > 0 ? Object.keys(rows[0]) : [];
  const colsNorm = columns.map(normalizarTexto);

  if (modo === 'cadastro') {
    if (!colsNorm.some((c) => c === 'numero contrato' || c === 'contrato')) {
      return {
        valid: false,
        error: "Coluna 'Número Contrato' não encontrada na planilha.",
        totalRows: rows.length,
        totalContracts: 0,
        totalItems: 0,
        groups: [],
        columns,
      };
    }
  } else {
    if (!colsNorm.some((c) => c === 'cliente' || c === 'nome cliente' || c === 'razao social')) {
      return {
        valid: false,
        error: "Coluna 'Cliente' não encontrada na planilha.",
        totalRows: rows.length,
        totalContracts: 0,
        totalItems: 0,
        groups: [],
        columns,
      };
    }
  }

  const groups: GroupedContract[] = [];
  const indexMap = new Map<string, GroupedContract>();

  rows.forEach((row, idx) => {
    const num = limparCodigo(
      obterColunaFlex(row, ['Número Contrato', 'Numero Contrato', 'Contrato'])
    );
    const cli = String(
      obterColunaFlex(row, ['Cliente', 'Nome Cliente', 'Razão Social', 'Razao Social']) ?? ''
    ).trim();

    if (!num && !cli) return;

    const chave =
      modo === 'cadastro'
        ? num
          ? `num:${num}`
          : `cli:${normalizarTexto(cli)}`
        : num
          ? `num:${num}|cli:${normalizarTexto(cli)}`
          : `cli:${normalizarTexto(cli)}`;

    const itemCandidates = [
      'Código Produto/Serviço',
      'Codigo Produto/Servico',
      'Nome Produto/Serviço',
      'Produto/Serviço',
      'Código',
      'Codigo',
      'Produto',
    ];
    const hasItem = itemCandidates.some((c) => temValor(obterColunaFlex(row, [c])));

    const itemObj: ContractItemPreview | null = hasItem
      ? {
          linha: idx + 2,
          codigo: limparCodigo(
            obterColunaFlex(row, ['Código Produto/Serviço', 'Codigo Produto/Servico', 'Código', 'Codigo'])
          ),
          nome: String(
            obterColunaFlex(row, ['Nome Produto/Serviço', 'Produto/Serviço', 'Nome', 'Produto']) ?? ''
          ).trim(),
          valorUnitario: temValor(obterColunaFlex(row, ['Valor Unitário', 'Valor Unitario', 'Valor']))
            ? formatarValor(obterColunaFlex(row, ['Valor Unitário', 'Valor Unitario', 'Valor']))
            : '—',
          quantidade: temValor(obterColunaFlex(row, ['Quantidade', 'Qtd']))
            ? formatarDecimal(obterColunaFlex(row, ['Quantidade', 'Qtd']))
            : '1,00',
        }
      : null;

    const existing = indexMap.get(chave);
    if (!existing) {
      const valRaw =
        modo === 'cadastro'
          ? obterColunaFlex(row, ['Valor Mensalidade'])
          : obterColunaFlex(row, [
              'somar na mensalidade',
              'Somar na Mensalidade',
              'Novo Valor Mensalidade',
            ]);

      const group: GroupedContract = {
        chave,
        linha: idx + 2,
        numeroContrato: num || '—',
        cliente: cli || '—',
        codigoCliente: limparCodigo(obterColunaFlex(row, ['Código Cliente', 'Codigo Cliente'])),
        vigenciaInicial: formatarData(obterColunaFlex(row, ['Vigência Inicial', 'Vigencia Inicial'])),
        vigenciaFinal: formatarData(obterColunaFlex(row, ['Vigência Final', 'Vigencia Final'])),
        valorPrincipal: temValor(valRaw) ? formatarValor(valRaw) : '—',
        planoContas: String(obterColunaFlex(row, ['Plano de Contas']) ?? '').trim(),
        formaPagamento: String(obterColunaFlex(row, ['Forma de Pagamento']) ?? '').trim(),
        observacoes: String(obterColunaFlex(row, ['Observações', 'Observacoes']) ?? '').trim(),
        itens: itemObj ? [itemObj] : [],
      };
      indexMap.set(chave, group);
      groups.push(group);
    } else if (itemObj) {
      existing.itens.push(itemObj);
    }
  });

  if (groups.length === 0) {
    return {
      valid: false,
      error: 'Nenhum contrato válido encontrado na planilha.',
      totalRows: rows.length,
      totalContracts: 0,
      totalItems: 0,
      groups: [],
      columns,
    };
  }

  return {
    valid: true,
    totalRows: rows.length,
    totalContracts: groups.length,
    totalItems: groups.reduce((acc, g) => acc + g.itens.length, 0),
    groups,
    columns,
  };
}
