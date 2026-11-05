# PIBIC — Mineração de fluxos de dados em blockchain (MOA)

Este repositório é uma cópia do [MOA](https://github.com/Waikato/moa) com os
algoritmos e scripts usados no projeto de PIBIC.

## O que foi adicionado ao MOA

- Classificadores:
  - `moa.classifiers.meta.ARTE` e `moa.classifiers.trees.ARTEHoeffdingTree`
  - `moa.classifiers.meta.AdaptiveRegularizedEnsemble`
  - `moa.classifiers.meta.imbalanced.ROSE` e `moa.classifiers.trees.RandomSubspaceHT`
- Componentes auxiliares: observadores de atributos do ARTE e
  `NominalAttributeRandomBinaryTest`.
- Avaliadores: `WindowImbalancedClassificationPerformanceEvaluator` e
  `WindowAUCMultiClassImbalancedPerformanceEvaluator`.
- Fluxos de dados: geradores desbalanceados (`moa.streams.generators.imbalanced`) e
  o filtro `AddNoiseFilterFeatures`.
- `scripts/`: experimentos Prequential e Prequential Delayed, e conversão CSV → ARFF.

## Bases de dados

As bases **não são versionadas**: cada arquivo tem mais de 100 MB, acima do limite
do GitHub. Coloque os CSVs na pasta `bases/`, na raiz do repositório:

- `Transaction_classif_MOA.csv`
- `Actors_dupli.csv`
- `Autores_Clean_last.csv`
- `df_wallets_MOA.csv`

## Como rodar os experimentos

Pré-requisitos:

- Java;
- Python 3;
- o projeto `moa` compilado em `moa/target/classes` (Eclipse ou `mvn compile`), com
  as dependências no repositório Maven local (`~/.m2`).

Para rodar tudo:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/rodar_testes_MOA_completo.ps1
```

Para um teste rápido, com só uma base e o começo de cada fluxo:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/rodar_testes_MOA_completo.ps1 -Bases Transactions -MaxInstancias 5000
```

Os resultados são gravados em `resultados/<base>/`:

- `metricas_*.csv`: métricas por janela;
- `pred_*.csv`: predição e classe real de cada instância.

As opções do script estão descritas no cabeçalho de
[`scripts/rodar_testes_MOA_completo.ps1`](scripts/rodar_testes_MOA_completo.ps1).
