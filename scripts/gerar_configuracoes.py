"""
Gera todas as configurações de parâmetros de cada algoritmo a partir da
"Planilha Atributos.xlsx".

Regras:
- Só entram os parâmetros com "Sim" na coluna G (Será utilizado).
- Os valores vêm da coluna H (Variações). "ver ARF" usa as variações da linha
  equivalente do ARF.
- "Ativado e Desativado" vira duas variações (com e sem a flag que desativa).
- Paralelização não é variação (não altera o resultado): entra fixa como -j -1.
- O resultado é o produto cartesiano das variações de cada algoritmo.

Saídas (pasta configuracoes/):
- configuracoes_parametros.csv: uma linha por configuração, com a string de
  parâmetros pronta para o MOA (-l (<classe> <parametros>)).
- configuracoes_parametros.xlsx: as mesmas configurações, uma aba por
  algoritmo, mais um resumo dos parâmetros usados.

Uso:
    python gerar_configuracoes.py [--planilha "../Planilha Atributos.xlsx"] [--saida ../configuracoes]

Requer openpyxl (pip install openpyxl).
"""
import argparse
import csv
import itertools
import os
import re
import sys
import unicodedata

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo
except ImportError:
    sys.exit("Instale a dependência: pip install openpyxl")

AQUI = os.path.dirname(os.path.abspath(__file__))

# Classe do MOA (relativa a moa.classifiers) de cada algoritmo da planilha
CLASSES = {
    "ARF": "meta.AdaptiveRandomForest",
    "ARE": "meta.AdaptiveRegularizedEnsemble",
    "ARTE": "meta.ARTE",
    "SRP": "meta.StreamingRandomPatches",
    "ROSE": "meta.imbalanced.ROSE",
}

# Árvore base padrão de cada algoritmo; o grace period (-g) é inserido nela.
# Os demais parâmetros são os padrões do código, para não mudar nada além do -g.
ARVORE_BASE = {
    "ARF": "ARFHoeffdingTree -e 2000000 -g {g} -c 0.01",
    "ARE": "ARFHoeffdingTree -e 2000000 -g {g} -c 0.01",
    "ARTE": ("ARTEHoeffdingTree -e 2000000 -g {g} -c 0.01 -n ARTEAttributeClassObserver "
             "-d ARTENominalAttributeClassObserver -b"),
    "SRP": "trees.HoeffdingTree -g {g} -c 0.01",
}

# Algoritmos com opção de paralelização (-j). -1 = todos os núcleos.
PARALELO = {"ARF", "ARE", "ARTE"}

# Subespaço (-m): no ARF e no SRP o modo padrão (-o) já é "Percentage", então
# -m é a porcentagem de atributos. (Passar "-o Percentage" quebra o parser do MOA.)
# Como cada parâmetro da planilha vira opção do MOA. A chave é
# (algoritmo, início do texto da coluna B, normalizado).
#   tipo "valor":  -<letra> <valor>
#   tipo "grace":  grace period dentro da árvore base (-l)
#   tipo "flag":   Ativado = sem flag; Desativado = com a flag
MAPA = {
    ("ARF", "n (tamanho"): ("ensemble", "valor", "-s"),
    ("ARF", "m (tamanho"): ("subespaco_pct", "valor", "-m"),
    ("ARF", "lambda"): ("lambda", "valor", "-a"),
    ("ARF", "gp (grace"): ("grace_period", "grace", None),
    ("ARF", "arvores em segundo plano"): ("background", "flag", "-q"),
    ("ARE", "n (tamanho"): ("ensemble", "valor", "-s"),
    ("ARE", "r (limite"): ("rejeicoes", "valor", "-r"),
    ("ARE", "w (janela"): ("janela", "valor", "-w"),
    ("ARE", "lambda"): ("lambda", "valor", "-a"),
    ("ARE", "g (grace"): ("grace_period", "grace", None),
    ("ARTE", "n (tamanho"): ("ensemble", "valor", "-s"),
    ("ARTE", "w (janela"): ("janela", "valor", "-w"),
    ("ARTE", "lambda"): ("lambda", "valor", "-a"),
    ("ARTE", "g (grace"): ("grace_period", "grace", None),
    ("SRP", "n (tamanho"): ("ensemble", "valor", "-s"),
    ("SRP", "m (tamanho"): ("subespaco_pct", "valor", "-m"),
    ("SRP", "lambda"): ("lambda", "valor", "-a"),
    ("SRP", "gp (grace"): ("grace_period", "grace", None),
    ("SRP", "modelos em segundo plano"): ("background", "flag", "-q"),
    ("ROSE", "k (tamanho"): ("ensemble", "valor", "-s"),
    ("ROSE", "lambda"): ("lambda", "valor", "-a"),
    ("ROSE", "tamanho da janela"): ("janela", "valor", "-w"),
    # O ROSE do MOA não tem opção para desativar o ensemble em segundo plano
    ("ROSE", "ensemble em segundo plano"): ("background", "flag", None),
}

ORDEM_COLUNAS = ["ensemble", "subespaco_pct", "rejeicoes", "janela", "lambda", "grace_period", "background"]


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(texto.lower().split())


def mapear(alg, parametro):
    p = normalizar(parametro)
    for (a, prefixo), info in MAPA.items():
        if a == alg and p.startswith(prefixo):
            return info
    return None


def ler_variacoes(texto):
    """Interpreta a coluna H. Devolve lista de valores, 'flag', 'ver ARF' ou None."""
    t = normalizar(texto)
    if not t:
        return None
    if t.startswith("ver arf"):
        return "ver ARF"
    if "ativado" in t and "desativado" in t:
        return "flag"
    # Vírgula é sempre separador ("3,6, 9" = 3, 6 e 9); decimais usam ponto
    return re.findall(r"\d+(?:\.\d+)?", t) or None


def ler_planilha(caminho):
    ws = load_workbook(caminho, data_only=True).worksheets[0]
    cab = [normalizar(c.value) for c in ws[1]]
    col = {nome: cab.index(nome) for nome in cab}
    i_alg, i_par = col["algoritmo"], col["hiperparametro / atributo"]
    i_usa, i_var = col["sera utilizado"], col["variacoes"]

    linhas = []
    for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        alg = (row[i_alg] or "").strip()
        if not alg:
            continue
        linhas.append({
            "linha": n, "alg": alg, "parametro": row[i_par],
            "usa": normalizar(row[i_usa]) == "sim", "variacoes": row[i_var],
        })
    return linhas


def montar_grade(linhas):
    """Devolve {alg: [(nome, tipo, opcao, valores, linha_planilha)]} e avisos."""
    avisos, grade = [], {}
    # Variações do ARF por nome de parâmetro, para resolver "ver ARF"
    arf = {}
    for l in linhas:
        if l["alg"] == "ARF" and l["usa"]:
            info = mapear("ARF", l["parametro"])
            if info:
                arf[info[0]] = ler_variacoes(l["variacoes"])

    for l in linhas:
        if not l["usa"]:
            continue
        alg = l["alg"]
        if normalizar(l["parametro"]).startswith("paralelizacao"):
            continue  # fixo (-j -1), não é variação
        info = mapear(alg, l["parametro"])
        if info is None:
            avisos.append(f"Linha {l['linha']} ({alg} / {l['parametro']}): parâmetro sem mapeamento para o MOA; ignorado.")
            continue
        nome, tipo, opcao = info
        valores = ler_variacoes(l["variacoes"])
        if valores == "ver ARF":
            valores = arf.get(nome)
            if not valores:
                avisos.append(f"Linha {l['linha']} ({alg}): 'ver ARF', mas o ARF não tem variações para {nome}.")
                continue
        if valores == "flag":
            valores = ["Ativado", "Desativado"]
        if not valores:
            avisos.append(f"Linha {l['linha']} ({alg} / {l['parametro']}): sem variações na coluna H; ignorado.")
            continue
        grade.setdefault(alg, []).append((nome, tipo, opcao, valores, l["linha"]))
    return grade, avisos


def gerar_configuracoes(grade):
    configs = []
    for alg in CLASSES:
        params = grade.get(alg, [])
        if not params:
            continue
        nomes = [p[0] for p in params]
        g_padrao = None
        for n, combinacao in enumerate(itertools.product(*[p[3] for p in params]), start=1):
            valores = dict(zip(nomes, combinacao))
            partes, executavel, obs = [], True, ""
            for (nome, tipo, opcao, _, _), v in zip(params, combinacao):
                if tipo == "valor":
                    partes.append(f"{opcao} {v}")
                elif tipo == "flag" and v == "Desativado":
                    if opcao:
                        partes.append(opcao)
                    else:
                        executavel = False
                        obs = "O ROSE do MOA não tem opção para desativar o ensemble em segundo plano."
            if "grace_period" in valores:
                partes.insert(0, "-l (" + ARVORE_BASE[alg].format(g=valores["grace_period"]) + ")")
            if alg in PARALELO:
                partes.append("-j -1")
            parametros = " ".join(partes)
            configs.append({
                "id": f"{alg}_{n:03d}",
                "algoritmo": alg,
                "classe_moa": CLASSES[alg],
                **{c: valores.get(c, "") for c in ORDEM_COLUNAS},
                "parametros_moa": parametros,
                "learner_moa": f"({CLASSES[alg]} {parametros})" if parametros else CLASSES[alg],
                "executavel": "Sim" if executavel else "Não",
                "observacao": obs,
            })
    return configs


TITULOS = {
    "id": "ID", "algoritmo": "Algoritmo", "classe_moa": "Classe MOA",
    "ensemble": "Tamanho do ensemble", "subespaco_pct": "Subespaço de atributos (%)",
    "rejeicoes": "Limite de rejeições (r)", "janela": "Janela (W)", "lambda": "Lambda",
    "grace_period": "Grace period", "background": "Segundo plano (background)",
    "parametros_moa": "Parâmetros MOA", "learner_moa": "Learner MOA (para -l)",
    "executavel": "Executável no MOA atual", "observacao": "Observação",
}


def salvar_excel(caminho, configs, grade, avisos):
    fonte = Font(name="Arial", size=10)
    negrito = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F4E78")
    wb = Workbook()

    ws = wb.active
    ws.title = "Resumo"
    ws.append(["Algoritmo", "Parâmetro", "Opção MOA", "Variações", "Linha na planilha", "Nº de configurações"])
    for alg, params in grade.items():
        total = sum(1 for c in configs if c["algoritmo"] == alg)
        for i, (nome, tipo, opcao, valores, linha) in enumerate(params):
            op = opcao or ("-g (na árvore base, -l)" if tipo == "grace" else "(sem opção no MOA)")
            ws.append([alg, TITULOS[nome], op, ", ".join(valores), linha, total if i == 0 else None])
        if alg in PARALELO:
            ws.append([alg, "Paralelização (fixo)", "-j -1", "todos os núcleos", None, None])
    ws.append([])
    ws.append(["Total de configurações", None, None, None, None, len(configs)])
    ws.append(["Configurações executáveis", None, None, None, None,
               sum(1 for c in configs if c["executavel"] == "Sim")])
    for aviso in avisos:
        ws.append([aviso])
    for c, w in zip("ABCDEF", (12, 28, 26, 30, 10, 12)):
        ws.column_dimensions[c].width = w
    for row in ws.iter_rows():
        for cell in row:
            cell.font = fonte
    for cell in ws[1]:
        cell.font, cell.fill = negrito, fill

    for alg in grade:
        linhas = [c for c in configs if c["algoritmo"] == alg]
        cols = ["id"] + [c for c in ORDEM_COLUNAS if any(l[c] != "" for l in linhas)] + \
               ["parametros_moa", "learner_moa", "executavel", "observacao"]
        ws = wb.create_sheet(alg)
        ws.append([TITULOS[c] for c in cols])
        for l in linhas:
            ws.append([float(l[c]) if c in ORDEM_COLUNAS and l[c] != "" and l[c] not in ("Ativado", "Desativado")
                       else l[c] for c in cols])
        for row in ws.iter_rows():
            for cell in row:
                cell.font = fonte
        for j, c in enumerate(cols, start=1):
            cell = ws.cell(row=1, column=j)
            cell.font, cell.fill = negrito, fill
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            largura = {"parametros_moa": 60, "learner_moa": 70, "observacao": 40}.get(c, 13)
            ws.column_dimensions[get_column_letter(j)].width = largura
        ref = f"A1:{get_column_letter(len(cols))}{len(linhas) + 1}"
        tabela = Table(displayName=f"Config_{alg}", ref=ref)
        tabela.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
        ws.add_table(tabela)
        ws.freeze_panes = "B2"
    wb.save(caminho)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--planilha", default=os.path.join(AQUI, "..", "Planilha Atributos.xlsx"))
    ap.add_argument("--saida", default=os.path.join(AQUI, "..", "configuracoes"))
    args = ap.parse_args()

    grade, avisos = montar_grade(ler_planilha(args.planilha))
    configs = gerar_configuracoes(grade)
    os.makedirs(args.saida, exist_ok=True)

    caminho_csv = os.path.join(args.saida, "configuracoes_parametros.csv")
    with open(caminho_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(configs[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(configs)
    caminho_xlsx = os.path.join(args.saida, "configuracoes_parametros.xlsx")
    salvar_excel(caminho_xlsx, configs, grade, avisos)

    sys.stdout.reconfigure(encoding="utf-8")
    for alg, params in grade.items():
        n = sum(1 for c in configs if c["algoritmo"] == alg)
        detalhe = " x ".join(f"{p[0]}({len(p[3])})" for p in params)
        print(f"{alg}: {n} configurações = {detalhe}")
    print(f"Total: {len(configs)} ({sum(1 for c in configs if c['executavel'] == 'Sim')} executáveis)")
    for a in avisos:
        print("Aviso:", a)
    print(f"Salvo em {caminho_csv} e {caminho_xlsx}")


if __name__ == "__main__":
    main()
