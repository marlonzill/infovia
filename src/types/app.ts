export type OperationMode = 'cadastro' | 'alteracao' | 'enderecos';
export type AppSection = 'cadastro' | 'alteracao' | 'enderecos' | 'codigo';
export type ThemeMode = 'dark' | 'light';
export type BrowserMode = 'oculto' | 'visivel';

export interface CompanyPreset {
  name: string;
  usuario: string;
  senha: string;
}

export interface ExcelRow {
  [key: string]: string | number | boolean | Date | null | undefined;
}

export interface ContractItemPreview {
  linha: number;
  codigo: string;
  nome: string;
  valorUnitario: string;
  quantidade: string;
}

export interface GroupedContract {
  chave: string;
  linha: number;
  numeroContrato: string;
  cliente: string;
  codigoCliente: string;
  vigenciaInicial: string;
  vigenciaFinal: string;
  valorPrincipal: string;
  planoContas: string;
  formaPagamento: string;
  observacoes: string;
  itens: ContractItemPreview[];
}

export interface ValidationResult {
  valid: boolean;
  error?: string;
  totalRows: number;
  totalContracts: number;
  totalItems: number;
  groups: GroupedContract[];
  columns: string[];
}

export interface DesktopFile {
  path: string;
  size: number;
  content: string;
}

export interface EnderecoInfo {
  logradouro: string;
  numero: string;
  complemento: string;
  bairro: string;
  municipio: string;
  uf: string;
  cep: string;
  bruto: string;
}

export interface ParticipantePDF {
  codigo: string;
  nome: string;
  nomeFantasia: string;
  dataCadastro: string;
  situacao: string;
  tipo: 'Jurídica' | 'Física';
  documento: string;
  documentoLimpo: string;
  inscricaoEstadual: string;
  telefone: string;
  email: string;
  enderecoPdf: EnderecoInfo;
  enderecoReceita?: EnderecoInfo;
  status: string;
  detalhes: string;
  divergencias: string[];
}
