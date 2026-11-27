"""
Avalia as predições do MOA com o protocolo do artigo IECON 2026
("Fraud Detection in Blockchain Networks with Data Stream Learning Algorithms")
e compara com os valores publicados.

Protocolo do artigo (Seções IV-B e IV-D):
- Os learners rodam no Prequential sobre a base inteira (feito pelo
  rodar_testes_MOA_completo.ps1 -SomentePrequential -Normalizar).
- As métricas são calculadas só no conjunto de teste (time steps 35 a 49):
  precisão, recall e F1 em média macro, e AUC-ROC.
- O F1 da classe ilícita é calculado em 10 chunks do teste, isolados e
  cumulativos (Tabela II, Fig. 2).

Classe "1" = ilícita (índice 0 no ARFF), classe "2" = lícita (índice 1).

Uso:
    python avaliar_artigo.py [--resultados ../resultados] [--bases ../bases]

Requer numpy e scikit-learn (pip install numpy scikit-learn).
"""
import argparse
import csv
import os
import sys

try:
    import numpy as np
    from sklearn.metrics import f1_score, precision_recall_fscore_support, roc_auc_score
except ImportError:
    sys.exit("Instale as dependências: pip install numpy scikit-learn")

AQUI = os.path.dirname(os.path.abspath(__file__))
LEARNERS = ["AdaptiveRandomForest", "AdaptiveRegularizedEnsemble", "ARTE", "ROSE"]
SIGLA = {"AdaptiveRandomForest": "ARF", "AdaptiveRegularizedEnsemble": "ARE", "ARTE": "ARTE", "ROSE": "ROSE"}
ILICITO = 0
TIME_STEP_TESTE = 35
N_CHUNKS = 10

# Valores publicados no artigo: Tabelas I, IV e V, e chunks citados na Seção V-B
ARTIGO = {
    "Transactions": {
        "titulo": "Transactions (Tabela IV)",
        "csv": "Transaction_classif_MOA.csv",
        "n_teste": 16346, "ilicitos_teste": 1083,
        "macro": {  # Prec, Rec, F1, AUC
            "ARF": (0.984, 0.829, 0.889, 0.976),
            "ARE": (0.986, 0.848, 0.904, 0.970),
            "ARTE": (0.987, 0.845, 0.902, 0.975),
            "ROSE": (0.977, 0.874, 0.918, 0.961),
        },
        "chunks_isolados": {  # chunk -> {learner: F1 ilícito}
            7: {"ARF": 0.0, "ARE": 0.0, "ARTE": 0.0, "ROSE": 0.0},
            10: {"ARF": 0.428, "ARE": 0.455, "ARTE": 0.397, "ROSE": 0.632},
        },
        "cumulativo_minimo": 0.79,
    },
    "Actors": {
        "titulo": "Authors = Actors_dupli (Tabela V)",
        "csv": "Actors_dupli.csv",
        "n_teste": 97756, "ilicitos_teste": 5023,
        "macro": {
            "ARF": (0.958, 0.799, 0.860, 0.977),
            "ARE": (0.937, 0.777, 0.837, 0.966),
            "ARTE": (0.964, 0.791, 0.856, 0.976),
            "ROSE": (0.832, 0.843, 0.837, 0.964),
        },
        "chunks_isolados": {
            8: {"ARF": 0.947, "ARE": 0.941, "ARTE": 0.950, "ROSE": 0.928},
        },
        "cumulativo_minimo": 0.69,
    },
}


def ler_time_steps(caminho_csv):
    with open(caminho_csv, newline="", encoding="utf-8") as f:
        leitor = csv.reader(f)
        cab = [c.strip().lower() for c in next(leitor)]
        idx = cab.index("time step")
        return np.array([int(float(linha[idx])) for linha in leitor])


def ler_predicoes(caminho):
    dados = np.loadtxt(caminho, delimiter=",", ndmin=2)
    if dados.shape[1] < 4:
        sys.exit(f"{caminho} não tem probabilidades. Rode o script com a versão que usa '-o ... -r'.")
    pred, y, p_ilicito = dados[:, 0].astype(int), dados[:, 1].astype(int), dados[:, 2 + ILICITO]
    # Versões antigas do -r gravavam NaN quando um voto era infinito (folha
    # naive Bayes com overflow). Nesse caso a classe com voto infinito é a
    # prevista, e a probabilidade correta é 1 para ela.
    invalidas = ~np.isfinite(p_ilicito)
    p_ilicito[invalidas] = (pred[invalidas] == ILICITO).astype(float)
    return pred, y, p_ilicito


def f1_ilicito(y, pred):
    return f1_score(y, pred, pos_label=ILICITO, average="binary", zero_division=0)


def avaliar_base(nome, cfg, dir_resultados, dir_bases, saida):
    ts = ler_time_steps(os.path.join(dir_bases, cfg["csv"]))
    teste = ts >= TIME_STEP_TESTE
    saida.append(f"\n## {cfg['titulo']}\n")

    linhas_macro = []
    chunks_iso, chunks_cum = {}, {}
    for learner in LEARNERS:
        sigla = SIGLA[learner]
        arq = os.path.join(dir_resultados, nome, f"pred_{learner}.csv")
        if not os.path.exists(arq):
            saida.append(f"- {sigla}: arquivo {arq} não encontrado")
            continue
        pred, y, p_ilicito = ler_predicoes(arq)
        if len(y) != len(ts):
            saida.append(f"- {sigla}: {len(y)} predições, mas a base tem {len(ts)} linhas (execução incompleta?)")
            continue
        pred, y, p_ilicito = pred[teste], y[teste], p_ilicito[teste]
        if len(y) != cfg["n_teste"] or int((y == ILICITO).sum()) != cfg["ilicitos_teste"]:
            saida.append(f"- Aviso: teste com {len(y)} instâncias / {(y == ILICITO).sum()} ilícitas; "
                         f"o artigo tem {cfg['n_teste']} / {cfg['ilicitos_teste']}")

        p, r, f1, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
        auc = roc_auc_score(y == ILICITO, p_ilicito)
        ref = cfg["macro"][sigla]
        linhas_macro.append((sigla, (p, r, f1, auc), ref))

        partes = np.array_split(np.arange(len(y)), N_CHUNKS)
        chunks_iso[sigla] = [f1_ilicito(y[c], pred[c]) for c in partes]
        chunks_cum[sigla] = [f1_ilicito(y[:c[-1] + 1], pred[:c[-1] + 1]) for c in partes]

    if not linhas_macro:
        return

    saida.append("Métricas macro no teste (time steps 35–49). Formato: reproduzido (artigo) [diferença]\n")
    saida.append("| Modelo | Precisão | Recall | F1 | AUC-ROC |")
    saida.append("|---|---|---|---|---|")
    for sigla, obtido, ref in linhas_macro:
        cel = [f"{o:.3f} ({a:.3f}) [{o - a:+.3f}]" for o, a in zip(obtido, ref)]
        saida.append(f"| {sigla} | " + " | ".join(cel) + " |")

    siglas = list(chunks_iso)
    saida.append("\nF1 da classe ilícita por chunk: isolado / cumulativo\n")
    saida.append("| Chunk | " + " | ".join(siglas) + " |")
    saida.append("|---|" + "---|" * len(siglas))
    for k in range(N_CHUNKS):
        saida.append(f"| {k + 1} | " + " | ".join(
            f"{chunks_iso[s][k]:.3f} / {chunks_cum[s][k]:.3f}" for s in siglas) + " |")

    saida.append("\nChunks isolados citados no texto do artigo: reproduzido (artigo)\n")
    for chunk, refs in cfg["chunks_isolados"].items():
        valores = ", ".join(f"{s} {chunks_iso[s][chunk - 1]:.3f} ({refs[s]:.3f})" for s in siglas if s in refs)
        saida.append(f"- Chunk {chunk}: {valores}")
    minimo = min(min(v) for v in chunks_cum.values())
    saida.append(f"- Menor F1 cumulativo: {minimo:.3f} (o artigo diz que fica acima de {cfg['cumulativo_minimo']})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resultados", default=os.path.join(AQUI, "..", "resultados"))
    ap.add_argument("--bases", default=os.path.join(AQUI, "..", "bases"))
    ap.add_argument("--saida", default=None, help="arquivo markdown do relatório "
                    "(padrão: <resultados>/comparacao_artigo_IECON.md)")
    args = ap.parse_args()

    saida = ["# Reprodução do artigo IECON 2026: learners de fluxo de dados (Prequential)"]
    for nome, cfg in ARTIGO.items():
        avaliar_base(nome, cfg, args.resultados, args.bases, saida)

    texto = "\n".join(saida) + "\n"
    caminho = args.saida or os.path.join(args.resultados, "comparacao_artigo_IECON.md")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(texto)
    sys.stdout.reconfigure(encoding="utf-8")
    print(texto)
    print(f"Relatório salvo em {caminho}")


if __name__ == "__main__":
    main()
