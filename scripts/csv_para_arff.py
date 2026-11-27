"""
Converte as bases CSV (pasta bases/) para ARFF, formato lido pelo ArffFileStream do MOA.

- Remove a coluna identificadora (address / txId), que é string única por linha
  e não serve como atributo.
- Todos os demais atributos viram numeric, exceto a última coluna (class),
  que vira nominal com os valores encontrados (ex.: {1,2}).
- Opcionalmente remove a coluna "Time step" (--remover-time-step).
- Opcionalmente normaliza os atributos para [0,1] com MinMax calculado sobre a
  base inteira (--minmax), como no protocolo do Elliptic++.
- Mantém a ordem original das linhas (ordem temporal por Time step).

Uso:
    python csv_para_arff.py ENTRADA.csv SAIDA.arff [--remover-time-step] [--minmax] [--max-linhas N]
"""
import argparse
import csv
import os
import re
import sys

COLUNAS_ID = {"address", "txid"}


def nome_attr(nome):
    nome = nome.strip()
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.\-]*", nome):
        return nome
    return "'" + nome.replace("\\", "\\\\").replace("'", "\\'") + "'"


def valor_float(texto):
    """Converte para float; None para vazio, NaN ou infinito."""
    try:
        v = float(texto)
    except ValueError:
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("entrada")
    ap.add_argument("saida")
    ap.add_argument("--remover-time-step", action="store_true")
    ap.add_argument("--minmax", action="store_true",
                    help="normaliza cada atributo para [0,1] (MinMax sobre a base inteira)")
    ap.add_argument("--max-linhas", type=int, default=-1,
                    help="limita o número de instâncias (útil para testes rápidos)")
    args = ap.parse_args()

    with open(args.entrada, newline="", encoding="utf-8") as f:
        leitor = csv.reader(f)
        cabecalho = next(leitor)
        idx_classe = len(cabecalho) - 1
        manter = []
        for i, col in enumerate(cabecalho[:-1]):
            c = col.strip().lower()
            if c in COLUNAS_ID:
                continue
            if args.remover_time_step and c == "time step":
                continue
            manter.append(i)

        # 1a passada: valores da classe (e mínimo/máximo, se --minmax)
        classes = set()
        minimos = {i: float("inf") for i in manter}
        maximos = {i: float("-inf") for i in manter}
        for n, linha in enumerate(leitor):
            if 0 <= args.max_linhas <= n:
                break
            classes.add(linha[idx_classe].strip())
            if args.minmax:
                for i in manter:
                    v = valor_float(linha[i])
                    if v is not None:
                        if v < minimos[i]:
                            minimos[i] = v
                        if v > maximos[i]:
                            maximos[i] = v

    def chave(v):
        try:
            return (0, float(v))
        except ValueError:
            return (1, v)

    classes = sorted(classes, key=chave)
    relacao = os.path.splitext(os.path.basename(args.entrada))[0]
    tmp = args.saida + ".tmp"
    os.makedirs(os.path.dirname(os.path.abspath(args.saida)), exist_ok=True)

    n_inst = 0
    with open(args.entrada, newline="", encoding="utf-8") as f, \
            open(tmp, "w", encoding="utf-8", newline="\n") as out:
        leitor = csv.reader(f)
        next(leitor)
        out.write(f"@relation {nome_attr(relacao)}\n\n")
        for i in manter:
            out.write(f"@attribute {nome_attr(cabecalho[i])} numeric\n")
        out.write(f"@attribute class {{{','.join(classes)}}}\n\n@data\n")
        for linha in leitor:
            if 0 <= args.max_linhas <= n_inst:
                break
            valores = []
            for i in manter:
                v = linha[i].strip()
                if valor_float(v) is None:
                    v = "?"
                elif args.minmax:
                    faixa = maximos[i] - minimos[i]
                    v = repr((float(v) - minimos[i]) / faixa) if faixa > 0 else "0.0"
                valores.append(v)
            valores.append(linha[idx_classe].strip())
            out.write(",".join(valores) + "\n")
            n_inst += 1

    os.replace(tmp, args.saida)
    norm = ", MinMax [0,1]" if args.minmax else ""
    print(f"{args.saida}: {n_inst} instâncias{norm}, {len(manter)} atributos + class {{{','.join(classes)}}}")


if __name__ == "__main__":
    sys.exit(main())
