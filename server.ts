import express from "express";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import JSZip from "jszip";
import * as XLSX from "xlsx";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const DESKTOP_DIR = path.resolve(__dirname, "desktop_app");
const PORT = 3000;

interface DesktopFileEntry {
  path: string;
  size: number;
  content: string;
}

interface EnderecoParsed {
  logradouro: string;
  numero: string;
  complemento: string;
  bairro: string;
  municipio: string;
  uf: string;
  cep: string;
  bruto: string;
}

interface ParticipanteParsed {
  codigo: string;
  nome: string;
  nomeFantasia: string;
  dataCadastro: string;
  situacao: string;
  tipo: "Jurídica" | "Física";
  documento: string;
  documentoLimpo: string;
  inscricaoEstadual: string;
  telefone: string;
  email: string;
  enderecoPdf: EnderecoParsed;
  status: string;
  detalhes: string;
  divergencias: string[];
}

function normalizarTexto(valor: string): string {
  return String(valor || "")
    .trim()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .toLowerCase();
}

function limparDoc(doc: string): string {
  return String(doc || "").replace(/\D/g, "");
}

function formatarCep(cep: string): string {
  const dig = String(cep || "").replace(/\D/g, "");
  if (dig.length === 8) return `${dig.slice(0, 5)}-${dig.slice(5)}`;
  return String(cep || "").trim();
}

function validarCnpj(cnpj: string): boolean {
  const dig = limparDoc(cnpj);
  if (dig.length !== 14 || new Set(dig).size === 1) return false;

  const calc = (base: string, pesos: number[]) => {
    const soma = pesos.reduce((acc, p, i) => acc + Number(base[i]) * p, 0);
    const resto = soma % 11;
    return resto < 2 ? "0" : String(11 - resto);
  };

  const d1 = calc(dig.slice(0, 12), [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]);
  const d2 = calc(dig.slice(0, 12) + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]);
  return dig.slice(-2) === d1 + d2;
}

function separarNumeroComplemento(texto: string): [string, string] {
  const bruto = String(texto || "").replace(/\s+/g, " ").trim();
  if (!bruto) return ["", ""];
  const mSn = bruto.match(/^(S\/?N|SEM\s+N[ÚU]MERO)\b(.*)$/i);
  if (mSn) return ["S/N", mSn[2].replace(/^[\s\-/,]+|[\s\-/,]+$/g, "")];
  const mNum = bruto.match(/^(\d+[A-Za-z]?)\b(.*)$/);
  if (mNum) return [mNum[1].trim(), mNum[2].replace(/^[\s\-/,]+|[\s\-/,]+$/g, "")];
  return [bruto, ""];
}

function parsearLinhaEndereco(texto: string): EnderecoParsed {
  const bruto = String(texto || "").replace(/\s+/g, " ").trim();
  const info: EnderecoParsed = {
    logradouro: "",
    numero: "",
    complemento: "",
    bairro: "",
    municipio: "",
    uf: "",
    cep: "",
    bruto,
  };
  if (!bruto) return info;

  let esq = bruto;
  const mUf = bruto.match(/^(.+?)\s*-\s*([A-Za-z]{2})\s*-\s*(\d{5}-?\d{3}|\d{8}|0{5}-?0{3})?\s*$/);
  if (mUf) {
    esq = mUf[1].trim();
    info.uf = (mUf[2] || "").toUpperCase().trim();
    info.cep = formatarCep(mUf[3] || "");
  } else {
    const mSemCep = bruto.match(/^(.+?)\s*-\s*([A-Za-z]{2})\s*-?\s*$/);
    if (mSemCep) {
      esq = mSemCep[1].trim();
      info.uf = mSemCep[2].toUpperCase().trim();
    }
  }

  let partes = esq.split(",").map((p) => p.trim()).filter(Boolean);
  if (partes.length >= 5) {
    const ehExtLog = /^(?:KM|LOTE|LT|QUADRA|QD|BLOCO|BL|GLEBA|SETOR|TRECHO|FAZENDA|SITIO|LINHA)\b/i.test(
      partes[1],
    );
    const proxEhNum = /^(?:S\/?N\b|SEM\s+N|\d+)/i.test(partes[2]);
    if (ehExtLog && proxEhNum) {
      partes = [`${partes[0]}, ${partes[1]}`, ...partes.slice(2)];
    }
  }
  if (partes.length >= 4) {
    info.logradouro = partes[0];
    info.municipio = partes[partes.length - 1];
    info.bairro = partes[partes.length - 2];
    const [num, comp] = separarNumeroComplemento(partes.slice(1, -2).join(", "));
    info.numero = num;
    info.complemento = comp;
  } else if (partes.length === 3) {
    info.logradouro = partes[0];
    const [num, comp] = separarNumeroComplemento(partes[1]);
    info.numero = num;
    info.complemento = comp;
    info.municipio = partes[2];
  } else if (partes.length === 2) {
    info.logradouro = partes[0];
    info.municipio = partes[1];
  } else if (partes.length === 1) {
    info.logradouro = partes[0];
  }

  return info;
}

async function extractPdfLines(buffer: Buffer): Promise<string[]> {
  const pdfjs = await import("pdfjs-dist/legacy/build/pdf.mjs");
  const loadingTask = pdfjs.getDocument({
    data: new Uint8Array(buffer),
    useSystemFonts: true,
    disableWorker: true,
  } as Parameters<typeof pdfjs.getDocument>[0]);
  const doc = await loadingTask.promise;
  const lines: string[] = [];

  for (let p = 1; p <= doc.numPages; p++) {
    const page = await doc.getPage(p);
    const content = await page.getTextContent();
    const rows = new Map<number, { x: number; str: string }[]>();

    for (const rawItem of content.items) {
      if (!("str" in rawItem) || !rawItem.str.trim()) continue;
      const x = rawItem.transform[4];
      const y = Math.round(rawItem.transform[5] / 2) * 2;
      const existing = rows.get(y) ?? [];
      existing.push({ x, str: rawItem.str });
      rows.set(y, existing);
    }

    const sortedYs = Array.from(rows.keys()).sort((a, b) => b - a);
    for (const y of sortedYs) {
      const items = (rows.get(y) ?? []).sort((a, b) => a.x - b.x);
      let line = "";
      let prevEnd = -1;
      for (const it of items) {
        if (prevEnd >= 0) {
          const gap = it.x - prevEnd;
          line += gap > 14 ? "  " : " ";
        }
        line += it.str.trim();
        prevEnd = it.x + it.str.length * 4.5;
      }
      if (line.trim()) lines.push(line.trim());
    }
  }

  return lines;
}

function parseParticipantesFromLines(lines: string[]): ParticipanteParsed[] {
  const regexMain =
    /^(\d+)\s+(.+?)\s+(\d{2}\/\d{2}\/\d{4})\s+(Ativo|Inativo)\s+(Jur[íi]dica|F[íi]sica)\s+([\d./-]+)\s*$/i;
  const regexEnd = /^\s*Endere[çc]o\s*:\s*(.+)$/i;

  const participantes: ParticipanteParsed[] = [];
  let atual: ParticipanteParsed | null = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    const mMain = line.match(regexMain);
    if (mMain) {
      if (atual) participantes.push(atual);

      const codigo = mMain[1].trim();
      const blocoNomes = mMain[2].trim();
      const partesNome = blocoNomes.split(/\s{2,}/).filter(Boolean);
      const nome = partesNome.length >= 2 ? partesNome[0].trim() : blocoNomes.replace(/\s+/g, " ");
      const nomeFantasia = partesNome.length >= 2 ? partesNome.slice(1).join(" ").trim() : "";
      const dataCadastro = mMain[3].trim();
      const situacao = mMain[4].charAt(0).toUpperCase() + mMain[4].slice(1).toLowerCase();
      const tipo: "Jurídica" | "Física" = normalizarTexto(mMain[5]).includes("jur")
        ? "Jurídica"
        : "Física";
      const documento = mMain[6].trim();
      const documentoLimpo = limparDoc(documento);

      const isPf =
        tipo === "Física" ||
        documentoLimpo.length === 11 ||
        documento === "000.000.000-00" ||
        documento === "00000000000";

      let status = "Aguardando Consulta";
      let detalhes = "Pronto para consulta na Receita Federal";
      if (isPf) {
        status = "Ignorado - Pessoa Física";
        detalhes = "CPF / Pessoa Física não consultado na Receita Federal";
      } else if (!validarCnpj(documento)) {
        status = "CNPJ Inválido";
        detalhes = `Documento '${documento}' não é um CNPJ válido`;
      }

      atual = {
        codigo,
        nome,
        nomeFantasia,
        dataCadastro,
        situacao,
        tipo,
        documento,
        documentoLimpo,
        inscricaoEstadual: "",
        telefone: "",
        email: "",
        enderecoPdf: {
          logradouro: "",
          numero: "",
          complemento: "",
          bairro: "",
          municipio: "",
          uf: "",
          cep: "",
          bruto: "",
        },
        status,
        detalhes,
        divergencias: [],
      };
      continue;
    }

    if (!atual) continue;

    const mEnd = line.match(regexEnd);
    if (mEnd) {
      atual.enderecoPdf = parsearLinhaEndereco(mEnd[1]);
      continue;
    }

    const norm = normalizarTexto(line);
    if (
      norm.includes("relatorio de participantes") ||
      norm.includes("pagina ") ||
      norm.includes("codigo nome") ||
      norm.includes("inscricao estadual") ||
      norm.includes("infovia sistemas")
    ) {
      continue;
    }

    if (!atual.enderecoPdf.bruto) {
      let rest = line.replace(/\s+/g, " ").trim();
      const mEmail = rest.match(/[\w.+-]+@[\w-]+\.[\w.-]+/);
      if (mEmail) {
        atual.email = mEmail[0];
        rest = rest.replace(mEmail[0], " ").trim();
      }
      const mTel = rest.match(/(\(?\d{2}\)?\s*\d{4,5}-?\d{4})/);
      if (mTel) {
        atual.telefone = mTel[1].trim();
        rest = rest.replace(mTel[1], " ").trim();
      }
      const mIe = rest.match(/^([\d./-]+|ISENTO)\b/i);
      if (mIe) {
        atual.inscricaoEstadual = mIe[1].trim();
      }
    }
  }

  if (atual) participantes.push(atual);
  return participantes;
}

function collectDesktopFiles(dir: string, baseDir: string = dir): DesktopFileEntry[] {
  if (!fs.existsSync(dir)) return [];
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  const files: DesktopFileEntry[] = [];

  for (const entry of entries) {
    if (
      entry.name === ".venv" ||
      entry.name === "__pycache__" ||
      entry.name === "dist" ||
      entry.name === "build"
    ) {
      continue;
    }
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      files.push(...collectDesktopFiles(fullPath, baseDir));
    } else if (entry.isFile()) {
      const relPath = path.relative(baseDir, fullPath).replace(/\\/g, "/");
      const content = fs.readFileSync(fullPath, "utf-8");
      const stat = fs.statSync(fullPath);
      files.push({ path: relPath, size: stat.size, content });
    }
  }

  return files.sort((a, b) => a.path.localeCompare(b.path));
}

function buildTemplateBuffer(modo: "cadastro" | "alteracao"): Buffer {
  const rows =
    modo === "cadastro"
      ? [
          {
            "Número Contrato": 1001,
            "Vigência Inicial": "01/04/2026",
            "Vigência Final": "31/03/2027",
            "Dia Faturamento": 1,
            "Dia Vencimento": 10,
            "Valor Mensalidade": 850.0,
            Cliente: "EMPRESA EXEMPLO LTDA",
            "Código Cliente": 1234,
            "Plano de Contas": "110.01",
            "Forma de Pagamento": "BOLETO",
            "Gerar NFSe": "Sim",
            "Habilitar Faturamento Automático": "Sim",
            Observações: "Contrato anual",
            "Código Produto/Serviço": 10,
            "Valor Unitário": 500.0,
            Quantidade: 1,
          },
          {
            "Número Contrato": 1001,
            "Vigência Inicial": "",
            "Vigência Final": "",
            "Dia Faturamento": "",
            "Dia Vencimento": "",
            "Valor Mensalidade": "",
            Cliente: "EMPRESA EXEMPLO LTDA",
            "Código Cliente": "",
            "Plano de Contas": "",
            "Forma de Pagamento": "",
            "Gerar NFSe": "",
            "Habilitar Faturamento Automático": "",
            Observações: "",
            "Código Produto/Serviço": 25,
            "Valor Unitário": 350.0,
            Quantidade: 1,
          },
        ]
      : [
          {
            Cliente: "GRAFICA JOANELO LTDA",
            "Número Contrato": 251,
            "somar na mensalidade": 580.0,
            Observações: "Reajuste + novo serviço de monitoramento",
            "Nome Produto/Serviço": "MONITORAMENTO",
            "Valor Unitário": 150.0,
            Quantidade: 1,
          },
          {
            Cliente: "SANTOS & VALIATTI LTDA",
            "Número Contrato": 258,
            "somar na mensalidade": 1800.0,
            Observações: "",
            "Nome Produto/Serviço": "SUPORTE TÉCNICO",
            "Valor Unitário": 80.0,
            Quantidade: 1,
          },
          {
            Cliente: "SANTOS & VALIATTI LTDA",
            "Número Contrato": 258,
            "somar na mensalidade": 1800.0,
            Observações: "",
            "Nome Produto/Serviço": "CONSULTORIA",
            "Valor Unitário": 200.0,
            Quantidade: 1,
          },
        ];

  const wb = XLSX.utils.book_new();
  const ws = XLSX.utils.json_to_sheet(rows);
  XLSX.utils.book_append_sheet(wb, ws, "Planilha1");
  return XLSX.write(wb, { type: "buffer", bookType: "xlsx" }) as Buffer;
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: "25mb" }));

  app.get("/api/desktop-files", (_req, res) => {
    try {
      const files = collectDesktopFiles(DESKTOP_DIR);
      res.json({ files });
    } catch (err) {
      res.status(500).json({ error: String(err) });
    }
  });

  app.get("/api/download-project", async (_req, res) => {
    try {
      const files = collectDesktopFiles(DESKTOP_DIR);
      const zip = new JSZip();
      const rootFolder = zip.folder("InfoViaAutomacoes_Desktop");
      if (rootFolder) {
        for (const file of files) {
          rootFolder.file(file.path, file.content);
        }
      }
      const buffer = await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" });
      res.setHeader("Content-Type", "application/zip");
      res.setHeader("Content-Disposition", 'attachment; filename="InfoViaAutomacoes_Desktop.zip"');
      res.send(buffer);
    } catch (err) {
      res.status(500).json({ error: String(err) });
    }
  });

  app.get("/api/template/:mode", (req, res) => {
    const mode = req.params.mode === "alteracao" ? "alteracao" : "cadastro";
    const fileName =
      mode === "cadastro" ? "modelo_contratos_aba_unica.xlsx" : "modelo_alteracoes_aba_unica.xlsx";
    const buffer = buildTemplateBuffer(mode);
    res.setHeader(
      "Content-Type",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    );
    res.setHeader("Content-Disposition", `attachment; filename="${fileName}"`);
    res.send(buffer);
  });

  app.post("/api/parse-participantes-pdf", async (req, res) => {
    try {
      const { base64 } = req.body as { base64?: string };
      if (!base64) {
        res.status(400).json({ error: "Arquivo PDF não enviado." });
        return;
      }
      const buffer = Buffer.from(base64, "base64");
      const lines = await extractPdfLines(buffer);
      const participantes = parseParticipantesFromLines(lines);
      res.json({ participantes, totalLines: lines.length });
    } catch (err) {
      res.status(500).json({ error: `Falha ao ler PDF: ${String(err)}` });
    }
  });

  app.get("/api/receita/:cnpj", async (req, res) => {
    const cnpj = limparDoc(req.params.cnpj);
    if (!validarCnpj(cnpj)) {
      res.status(400).json({ error: "CNPJ inválido." });
      return;
    }

    try {
      const r1 = await fetch(`https://brasilapi.com.br/api/cnpj/v1/${cnpj}`);
      if (r1.ok) {
        const d = (await r1.json()) as Record<string, string>;
        const tipoLog = (d.descricao_tipo_de_logradouro || "").trim();
        const log = (d.logradouro || "").trim();
        const logFull =
          tipoLog && !log.toUpperCase().startsWith(tipoLog.toUpperCase())
            ? `${tipoLog} ${log}`.trim()
            : log;
        res.json({
          logradouro: logFull,
          numero: String(d.numero || "").trim(),
          complemento: String(d.complemento || "").trim(),
          bairro: String(d.bairro || "").trim(),
          municipio: String(d.municipio || "").trim(),
          uf: String(d.uf || "").toUpperCase().trim(),
          cep: formatarCep(d.cep || ""),
          codigoIbge: String(d.codigo_municipio_ibge || "").trim(),
          bruto: `${logFull}, ${d.numero || ""}, ${d.bairro || ""}, ${d.municipio || ""} - ${d.uf || ""} - ${formatarCep(d.cep || "")}`,
        });
        return;
      }
    } catch {
      // fallback to ReceitaWS
    }

    try {
      const r2 = await fetch(`https://receitaws.com.br/v1/cnpj/${cnpj}`);
      if (r2.ok) {
        const d = (await r2.json()) as Record<string, string>;
        if (d.status !== "ERROR") {
          res.json({
            logradouro: String(d.logradouro || "").trim(),
            numero: String(d.numero || "").trim(),
            complemento: String(d.complemento || "").trim(),
            bairro: String(d.bairro || "").trim(),
            municipio: String(d.municipio || "").trim(),
            uf: String(d.uf || "").toUpperCase().trim(),
            cep: formatarCep(d.cep || ""),
            codigoIbge: String(d.codigo_municipio_ibge || d.ibge || "").trim(),
            bruto: `${d.logradouro || ""}, ${d.numero || ""}, ${d.bairro || ""}, ${d.municipio || ""} - ${d.uf || ""} - ${formatarCep(d.cep || "")}`,
          });
          return;
        }
      }
    } catch {
      // handled below
    }

    res.status(502).json({ error: "Não foi possível consultar o CNPJ na BrasilAPI/ReceitaWS." });
  });

  if (process.env.NODE_ENV !== "production") {
    const { createServer: createViteServer } = await import("vite");
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, "dist");
    app.use(express.static(distDir));
    app.get("*", (_req, res) => {
      res.sendFile(path.join(distDir, "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`Server listening on http://0.0.0.0:${PORT}`);
  });
}

startServer();
