"""
Monta a planilha de comparação com o artigo IECON 2026 a partir das predições
salvas em resultados/IECON_minmax (e, opcionalmente, resultados/IECON_sem_normalizacao).

Abas: Resumo (métricas macro x artigo), Chunks (F1 da classe ilícita por chunk)
e Notas (como os números foram obtidos e pontos para discussão).

Uso:
    python gerar_planilha_artigo.py                         # só MinMax (protocolo do artigo)
    python gerar_planilha_artigo.py --cenarios minmax,sem   # os dois cenários lado a lado

Requer numpy, scikit-learn e openpyxl.
"""
import argparse
import os
import sys

import numpy as np
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from sklearn.metrics import precision_recall_fscore_support, roc_auc_score

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import avaliar_artigo as aa  # noqa: E402

# chave na linha de comando -> (rótulo na planilha, pasta em resultados/)
CENARIOS_DISPONIVEIS = {
    "minmax": ("MinMax", "IECON_minmax"),
    "sem": ("sem normalização", "IECON_sem_normalizacao"),
}
BASES = {"Transactions": "Transactions", "Actors": "Authors (Actors_dupli)"}
METRICAS = ["Precisão", "Recall", "F1", "AUC-ROC"]

FONTE = "Arial"
f_normal = Font(name=FONTE, size=10)
f_negrito = Font(name=FONTE, size=10, bold=True)
f_cab = Font(name=FONTE, size=10, bold=True, color="FFFFFF")
f_titulo = Font(name=FONTE, size=14, bold=True)
f_sub = Font(name=FONTE, size=10, italic=True, color="595959")
f_input = Font(name=FONTE, size=10, color="0000FF")  # valores fixos (artigo / reproduzidos)
fill_cab = PatternFill("solid", fgColor="1F4E78")
fill_bom = PatternFill("solid", fgColor="C6EFCE")
fill_medio = PatternFill("solid", fgColor="FFEB9C")
fill_ruim = PatternFill("solid", fgColor="FFC7CE")
borda = Border(bottom=Side(style="thin", color="BFBFBF"))
FMT_DIF = "+0.000;-0.000;0.000"


def calcular(cenarios):
    """cenarios: lista de (rótulo, pasta). Devolve linhas do resumo e dos chunks."""
    resumo, chunks = [], []
    for base, cfg in aa.ARTIGO.items():
        ts = aa.ler_time_steps(os.path.join(REPO, "bases", cfg["csv"]))
        teste = ts >= aa.TIME_STEP_TESTE
        dados = {}
        for rotulo, pasta in cenarios:
            for learner in aa.LEARNERS:
                arq = os.path.join(REPO, "resultados", pasta, base, f"pred_{learner}.csv")
                pred, y, p_il = aa.ler_predicoes(arq)
                dados[(rotulo, aa.SIGLA[learner])] = (pred[teste], y[teste], p_il[teste])
        y_ref = next(iter(dados.values()))[1]
        partes = np.array_split(np.arange(len(y_ref)), aa.N_CHUNKS)

        for learner in aa.LEARNERS:
            s = aa.SIGLA[learner]
            met = {}
            for rotulo, _ in cenarios:
                pred, y, p_il = dados[(rotulo, s)]
                p, r, f1, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
                met[rotulo] = (p, r, f1, roc_auc_score(y == aa.ILICITO, p_il))
            for i, m in enumerate(METRICAS):
                resumo.append([BASES[base], s, m, cfg["macro"][s][i]] + [met[r][i] for r, _ in cenarios])
            for k, c in enumerate(partes):
                fim = c[-1] + 1
                linha = [BASES[base], k + 1, s, len(c), int((y_ref[c] == aa.ILICITO).sum()),
                         cfg["chunks_isolados"].get(k + 1, {}).get(s)]
                for rotulo, _ in cenarios:
                    pred, y, _ = dados[(rotulo, s)]
                    linha.append(aa.f1_ilicito(y[c], pred[c]))
                for rotulo, _ in cenarios:
                    pred, y, _ = dados[(rotulo, s)]
                    linha.append(aa.f1_ilicito(y[:fim], pred[:fim]))
                chunks.append(linha)
    return resumo, chunks


def cabecalho(ws, linha, titulos, larguras):
    for j, (t, w) in enumerate(zip(titulos, larguras), start=1):
        c = ws.cell(row=linha, column=j, value=t)
        c.font, c.fill = f_cab, fill_cab
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.row_dimensions[linha].height = 32


def tabela(ws, nome, ref):
    t = Table(displayName=nome, ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
    ws.add_table(t)


def colorir_diferencas(ws, colunas, ultima, pode_vazio=False):
    for col in colunas:
        rng = f"{col}5:{col}{ultima}"
        nao_vazio = f'{col}5<>"",' if pode_vazio else ""
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=[f"AND({nao_vazio}ABS({col}5)<=0.01)"], fill=fill_bom))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=[f"AND({nao_vazio}ABS({col}5)>0.01,ABS({col}5)<=0.03)"], fill=fill_medio))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=[f"AND({nao_vazio}ABS({col}5)>0.03)"], fill=fill_ruim))


def aba_resumo(wb, resumo, rotulos):
    n = len(rotulos)
    ws = wb.active
    ws.title = "Resumo"
    ws["A1"] = "Reprodução do artigo IECON 2026: classificadores de fluxo (Prequential)"
    ws["A1"].font = f_titulo
    ws["A2"] = ("Métricas macro no conjunto de teste (time steps 35–49), calculadas com scikit-learn. "
                "Azul = valores fixos (artigo ou reproduzidos); preto = fórmulas.")
    ws["A2"].font = f_sub

    sufixo = (lambda r: f" ({r})") if n > 1 else (lambda r: "")
    titulos = ["Base", "Modelo", "Métrica", "Artigo"] + \
              [f"Reproduzido{sufixo(r)}" for r in rotulos] + \
              [f"Diferença{sufixo(r)}" for r in rotulos]
    larguras = [24, 9, 11, 10] + [14] * n + [13] * n
    if n > 1:
        titulos.append("Cenário mais próximo do artigo")
        larguras.append(18)
    cabecalho(ws, 4, titulos, larguras)

    col_rep = [get_column_letter(5 + k) for k in range(n)]
    col_dif = [get_column_letter(5 + n + k) for k in range(n)]
    for i, linha in enumerate(resumo, start=5):
        valores = list(linha) + [f"={c}{i}-D{i}" for c in col_rep]
        if n > 1:
            r0, r1 = (r[0].upper() + r[1:] for r in rotulos)
            valores.append(f'=IF(ABS({col_dif[0]}{i})<=ABS({col_dif[1]}{i}),"{r0}","{r1}")')
        for j, v in enumerate(valores, start=1):
            c = ws.cell(row=i, column=j, value=v)
            c.font = f_input if 4 <= j <= 4 + n else f_normal
            c.border = borda
            if 4 <= j <= 4 + n:
                c.number_format = "0.000"
            elif 4 + n < j <= 4 + 2 * n:
                c.number_format = FMT_DIF
                c.alignment = Alignment(horizontal="right")
    ultima = 4 + len(resumo)
    tabela(ws, "Resumo", f"A4:{get_column_letter(len(titulos))}{ultima}")
    colorir_diferencas(ws, col_dif, ultima)

    ws.cell(row=ultima + 2, column=1, value="Cores das diferenças (reproduzido − artigo):").font = f_negrito
    for k, (txt, fill) in enumerate([("até 0,01", fill_bom), ("de 0,01 a 0,03", fill_medio),
                                     ("acima de 0,03", fill_ruim)]):
        c = ws.cell(row=ultima + 3 + k, column=1, value=txt)
        c.font, c.fill = f_normal, fill
    ws.cell(row=ultima + 7, column=1,
            value="Fonte dos valores do artigo: Tabelas IV (Transactions) e V (Authors) do artigo "
                  "Artigo_IECON26_000382.pdf.").font = f_sub
    ws.freeze_panes = "D5"


def aba_chunks(wb, chunks, rotulos):
    n = len(rotulos)
    ws = wb.create_sheet("Chunks")
    ws["A1"] = "F1-score da classe ilícita nos 10 chunks do conjunto de teste"
    ws["A1"].font = f_titulo
    ws["A2"] = ("Isolado = só o chunk; cumulativo = do início do teste até o fim do chunk. "
                "O artigo cita valores isolados apenas nos chunks 7 e 10 (Transactions) e 8 (Authors).")
    ws["A2"].font = f_sub

    sufixo = (lambda r: f" ({r})") if n > 1 else (lambda r: "")
    titulos = ["Base", "Chunk", "Modelo", "Instâncias no chunk", "Ilícitas no chunk", "Isolado: artigo"] + \
              [f"Isolado: reproduzido{sufixo(r)}" for r in rotulos] + \
              [f"Cumulativo: reproduzido{sufixo(r)}" for r in rotulos] + \
              [f"Diferença isolado{sufixo(r)}" for r in rotulos]
    larguras = [24, 7, 9, 12, 11, 10] + [13] * (3 * n)
    cabecalho(ws, 4, titulos, larguras)

    col_iso = [get_column_letter(7 + k) for k in range(n)]
    col_dif = [get_column_letter(7 + 2 * n + k) for k in range(n)]
    for i, linha in enumerate(chunks, start=5):
        valores = list(linha) + [f'=IF(F{i}="","",{c}{i}-F{i})' for c in col_iso]
        for j, v in enumerate(valores, start=1):
            c = ws.cell(row=i, column=j, value=v)
            c.font = f_input if 4 <= j <= 6 + 2 * n else f_normal
            c.border = borda
            if 6 <= j <= 6 + 2 * n:
                c.number_format = "0.000"
            elif j > 6 + 2 * n:
                c.number_format = FMT_DIF
            elif j in (4, 5):
                c.number_format = "#,##0"
    ultima = 4 + len(chunks)
    tabela(ws, "Chunks", f"A4:{get_column_letter(len(titulos))}{ultima}")
    colorir_diferencas(ws, col_dif, ultima, pode_vazio=True)
    ws.freeze_panes = "D5"


NOTAS_COMUNS = [
    ("Como os números foram obtidos", f_titulo),
    ("Artigo: \"Fraud Detection in Blockchain Networks with Data Stream Learning Algorithms\" (IECON 2026).", f_normal),
    ("Bases: Transaction_classif_MOA.csv (Transactions) e Actors_dupli.csv (Authors). A divisão treino/teste "
     "e os 10 chunks conferem exatamente com as Tabelas I e II do artigo (número de instâncias e de ilícitas).", f_normal),
    ("Execução: MOA, EvaluatePrequential sobre a base inteira, parâmetros padrão dos algoritmos "
     "(ARF, ARE, ARTE, ROSE). Coluna de ID removida; Time step mantido como atributo.", f_normal),
    ("Normalização: MinMax para [0,1], como descrito no artigo. O mínimo e o máximo de cada atributo foram "
     "calculados sobre a base inteira (o artigo não especifica se foi a base inteira ou só o treino).", f_normal),
    ("Métricas: scikit-learn sobre as instâncias de teste (time steps 35–49); precisão, recall e F1 em média "
     "macro; AUC-ROC com a probabilidade da classe ilícita (classe 1). As probabilidades foram exportadas do "
     "MOA; quando um algoritmo deu voto infinito a uma classe, ela recebeu probabilidade 1.", f_normal),
]

NOTAS_MINMAX = [
    ("Arquivos de predição: resultados/IECON_minmax (pred_<algoritmo>.csv).", f_normal),
    ("", f_normal),
    ("Resultados", f_titulo),
    ("ARF e ARE ficaram próximos do artigo nas duas bases: F1 macro a no máximo 0,008 de diferença e AUC-ROC "
     "a no máximo 0,003.", f_normal),
    ("ARTE ficou um pouco abaixo no Transactions (F1 0,888 contra 0,902; recall 0,829 contra 0,845) e próximo "
     "no Authors (F1 0,848 contra 0,856).", f_normal),
    ("ROSE no Authors ficou próximo (F1 0,848 contra 0,837), mas no Transactions ficou bem abaixo do artigo: "
     "F1 0,822 contra 0,918 e precisão 0,788 contra 0,977. É a maior divergência da reprodução.", f_normal),
    ("Chunks citados no artigo: no Transactions, ARF, ARE e ARTE vão a F1 zero no chunk 7, como no artigo; "
     "o ROSE fica em 0,136 (artigo: 0). No chunk 10, todos ficam a até 0,005 do artigo. No Authors, a "
     "recuperação no chunk 8 ficou a até 0,008 do artigo para os quatro algoritmos.", f_normal),
    ("O artigo diz que o F1 cumulativo dos algoritmos de fluxo fica acima de 0,79 no Transactions e de 0,69 no "
     "Authors. Na reprodução, o menor valor foi 0,671 no Transactions (ROSE) e 0,686 no Authors (ARTE).", f_normal),
    ("", f_normal),
    ("Pontos para discussão", f_titulo),
    ("1. Por que o ROSE diverge no Transactions, se os outros três algoritmos reproduzem bem?", f_normal),
    ("2. O MinMax do artigo foi ajustado com a base inteira ou só com o treino (time steps 1–34)?", f_normal),
    ("3. Como as probabilidades foram exportadas do MOA no artigo (para o AUC-ROC)?", f_normal),
    ("4. A diferença pequena do ARTE no Transactions (cerca de 0,014 no F1) pode vir de versão do código ou de "
     "semente aleatória.", f_normal),
]

NOTAS_DOIS_CENARIOS = [
    ("Cenário sem normalização: atributos nos valores originais, testado depois de observar a divergência "
     "do ROSE com MinMax.", f_normal),
    ("Arquivos de predição: resultados/IECON_minmax e resultados/IECON_sem_normalizacao (pred_<algoritmo>.csv).", f_normal),
    ("", f_normal),
    ("Principais conclusões", f_titulo),
    ("ARF, ARE e ARTE ficam mais próximos do artigo com MinMax (F1 macro a no máximo 0,014 de diferença).", f_normal),
    ("ROSE só reproduz o artigo sem normalização: no Transactions o F1 macro vai de 0,822 (MinMax) para 0,911 "
     "(artigo: 0,918). Isso sugere que o ROSE do artigo rodou sem normalizar. Vale confirmar com a autora.", f_normal),
    ("ARTE fica entre 0,014 e 0,017 abaixo do artigo em F1 no Transactions nos dois cenários; provável diferença "
     "de versão do código ou de semente aleatória.", f_normal),
    ("Os chunks citados no texto do artigo foram reproduzidos com diferença de até 0,01 no cenário mais próximo "
     "de cada algoritmo (MinMax para ARF, ARE e ARTE; sem normalização para ROSE). As maiores diferenças "
     "aparecem fora desse cenário: ARTE sem normalização no chunk 10 do Transactions (0,347 contra 0,397) e "
     "ROSE com MinMax no chunk 7 do Transactions (0,136 contra 0).", f_normal),
]


def aba_notas(wb, dois_cenarios):
    ws = wb.create_sheet("Notas")
    ws.column_dimensions["A"].width = 110
    linhas = NOTAS_COMUNS + (NOTAS_DOIS_CENARIOS if dois_cenarios else NOTAS_MINMAX)
    for i, (txt, fonte) in enumerate(linhas, start=1):
        c = ws.cell(row=i, column=1, value=txt)
        c.font = fonte
        c.alignment = Alignment(wrap_text=True, vertical="top")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cenarios", default="minmax",
                    help="cenários separados por vírgula: minmax, sem (padrão: minmax)")
    ap.add_argument("--saida", default=None,
                    help="arquivo de saída (padrão: resultados/comparacao_artigo_IECON[_minmax].xlsx)")
    args = ap.parse_args()

    chaves = [c.strip() for c in args.cenarios.split(",") if c.strip()]
    cenarios = [CENARIOS_DISPONIVEIS[c] for c in chaves]
    if not 1 <= len(cenarios) <= 2:
        sys.exit("Use um ou dois cenários.")
    rotulos = [r for r, _ in cenarios]
    nome = "comparacao_artigo_IECON_minmax.xlsx" if chaves == ["minmax"] else "comparacao_artigo_IECON.xlsx"
    saida = args.saida or os.path.join(REPO, "resultados", nome)

    resumo, chunks = calcular(cenarios)
    wb = Workbook()
    aba_resumo(wb, resumo, rotulos)
    aba_chunks(wb, chunks, rotulos)
    aba_notas(wb, dois_cenarios=len(cenarios) > 1)
    wb.save(saida)
    print(saida, len(resumo), "linhas no resumo,", len(chunks), "linhas de chunks")


if __name__ == "__main__":
    main()
