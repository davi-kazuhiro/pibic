# ========================================
# SCRIPT DE TESTES MOA
# Bases: pasta ..\bases (CSV, convertidos automaticamente para ARFF)
# Modo: Prequential + Prequential Delayed
#
# Exemplos:
#   .\rodar_testes_MOA_completo.ps1                                  # tudo
#   .\rodar_testes_MOA_completo.ps1 -Bases Transactions -Learners ARTE,ROSE
#   .\rodar_testes_MOA_completo.ps1 -MaxInstancias 5000              # teste rápido
#   .\rodar_testes_MOA_completo.ps1 -SomentePrequential
#   .\rodar_testes_MOA_completo.ps1 -SomenteConverter                # só gera os .arff
#   .\rodar_testes_MOA_completo.ps1 -Bases Transactions,Actors -SomentePrequential -Normalizar
#                                      # protocolo do artigo IECON; depois rode avaliar_artigo.py
# ========================================

param(
    [Alias("Bases")][string[]]$FiltroBases,       # filtra bases pelo nome (ver $DATASETS)
    [Alias("Learners")][string[]]$FiltroLearners, # filtra learners pelo nome (ver $LEARNERS)
    [int]$MaxInstancias = -1,         # -1 = base inteira
    [int]$FrequenciaAmostra = 1000,   # a cada quantas instâncias grava uma linha de métricas
    [int]$JanelaAvaliacao = 1000,     # largura da janela do WindowClassificationPerformanceEvaluator
    [string]$MemoriaJava = "8g",
    [switch]$SomentePrequential,
    [switch]$SomenteDelayed,
    [switch]$SomenteConverter,
    [switch]$ReconverterArff,         # força regerar os .arff a partir dos .csv
    [switch]$RemoverTimeStep,         # remove a coluna "Time step" dos atributos
    [switch]$Normalizar               # normaliza atributos para [0,1] (MinMax), como no artigo
)

$ErrorActionPreference = "Stop"

# ========================================
# CONFIGURAÇÕES INICIAIS
# ========================================

$REPO_ROOT   = Split-Path -Parent $PSScriptRoot
$BASES_DIR   = Join-Path $REPO_ROOT "bases"
$ARFF_DIR    = Join-Path $BASES_DIR "arff"
$RESULT_DIR  = Join-Path $REPO_ROOT "resultados"
$CONVERSOR   = Join-Path $PSScriptRoot "csv_para_arff.py"

# Classes compiladas do MOA deste repositório (contêm ARTE, ARE e ROSE).
# O Eclipse/Maven compila em moa\target\classes.
$MOA_CLASSES = Join-Path $REPO_ROOT "moa\target\classes"
$M2_REPO     = Join-Path $env:USERPROFILE ".m2\repository"

# Java: usa JAVA_HOME se definido, senão o "java" do PATH
if ($env:JAVA_HOME -and (Test-Path (Join-Path $env:JAVA_HOME "bin\java.exe"))) {
    $JAVA_CMD = Join-Path $env:JAVA_HOME "bin\java.exe"
} else {
    $JAVA_CMD = (Get-Command java -ErrorAction SilentlyContinue).Source
}
$JAVA_OPTS = @("-Xmx$MemoriaJava", "-Xms2g")

# Avaliador: precisão/recall/F1 (média e por classe), log loss e ROC AUC.
# -c 0 => classe positiva do AUC é o índice 0 = rótulo "1" (ilícito).
$EVALUATOR = "(WindowClassificationPerformanceEvaluator -w $JanelaAvaliacao -o -p -r -f -l -a -c 0)"

# Learners a testar
$LEARNERS = @(
    @{name = "AdaptiveRegularizedEnsemble"; class = "meta.AdaptiveRegularizedEnsemble"},
    @{name = "ARTE";                        class = "meta.ARTE"},
    @{name = "AdaptiveRandomForest";        class = "meta.AdaptiveRandomForest"},
    @{name = "ROSE";                        class = "meta.imbalanced.ROSE"}
)

# Bases (CSV na pasta bases). delays = valores de -k do Prequential Delayed.
$DATASETS = @(
    @{ name = "Transactions";   csv = "Transaction_classif_MOA.csv"; delays = @(511, 1022, 1533, 2044) },
    @{ name = "Actors";         csv = "Actors_dupli.csv";            delays = @(3259, 6517, 9776, 13035) },
    @{ name = "AutoresClean";   csv = "Autores_Clean_last.csv";      delays = @(3259, 6517, 9776, 13035) },
    @{ name = "Wallets";        csv = "df_wallets_MOA.csv";          delays = @(3259, 6517, 9776, 13035) }
)

# aceita "A,B" (útil com powershell -File, que não converte para array)
$FiltroBases    = @($FiltroBases    | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$FiltroLearners = @($FiltroLearners | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($FiltroBases.Count)    { $DATASETS = @($DATASETS | Where-Object { $FiltroBases -contains $_.name }) }
if ($FiltroLearners.Count) { $LEARNERS = @($LEARNERS | Where-Object { $FiltroLearners -contains $_.name }) }

# ========================================
# CLASSPATH (classes do repositório + dependências do ~/.m2)
# ========================================

function Find-M2Jar {
    param([string]$GroupPath, [string]$Artifact)
    $dir = Join-Path $M2_REPO (Join-Path $GroupPath $Artifact)
    if (!(Test-Path $dir)) { return $null }
    $jars = Get-ChildItem $dir -Recurse -Filter "$Artifact-*.jar" |
        Where-Object { $_.Name -notmatch "-(sources|javadoc|tests)\.jar$" } |
        Sort-Object {
            $v = ($_.Directory.Name -replace '[^0-9.].*$', '').Trim('.')
            if ($v -notmatch '\.') { $v = "$v.0" }
            try { [version]$v } catch { [version]"0.0" }
        } -Descending
    if ($jars) { return $jars[0].FullName }
    return $null
}

$DEPENDENCIAS = @(
    @("nz\ac\waikato\cms\weka", "weka-dev"),
    @("com\github\fracpete",    "sizeofag"),
    @("com\google\guava",       "guava"),
    @("com\google\guava",       "failureaccess"),
    @("org\apache\commons",     "commons-math3"),
    @("org\apache\commons",     "commons-lang3"),
    @("com\opencsv",            "opencsv"),
    @("com\google\code\gson",   "gson"),
    @("org\jfree",              "jfreechart"),
    @("org\jfree",              "jcommon")
)

$cpEntries = @($MOA_CLASSES)
$SIZEOFAG_JAR = $null
foreach ($dep in $DEPENDENCIAS) {
    $jar = Find-M2Jar -GroupPath $dep[0] -Artifact $dep[1]
    if ($jar) {
        $cpEntries += $jar
        if ($dep[1] -eq "sizeofag") { $SIZEOFAG_JAR = $jar }
    }
}
$CLASSPATH = $cpEntries -join ";"

# ========================================
# FUNÇÕES
# ========================================

function Convert-BaseParaArff {
    param($Dataset)
    $csv  = Join-Path $BASES_DIR $Dataset.csv
    $sufixo = ""
    if ($RemoverTimeStep) { $sufixo += "_semTimeStep" }
    if ($Normalizar)      { $sufixo += "_minmax" }
    $arff = Join-Path $ARFF_DIR ("{0}{1}.arff" -f [IO.Path]::GetFileNameWithoutExtension($Dataset.csv), $sufixo)

    $precisa = $ReconverterArff -or !(Test-Path $arff) -or ((Get-Item $csv).LastWriteTime -gt (Get-Item $arff).LastWriteTime)
    if ($precisa) {
        Write-Host "  Convertendo $($Dataset.csv) -> $(Split-Path -Leaf $arff)..." -ForegroundColor Gray
        $convArgs = @($CONVERSOR, $csv, $arff)
        if ($RemoverTimeStep) { $convArgs += "--remover-time-step" }
        if ($Normalizar)      { $convArgs += "--minmax" }
        & $PYTHON_CMD @convArgs | ForEach-Object { Write-Host "    $_" -ForegroundColor Gray }
        if ($LASTEXITCODE -ne 0) { throw "Falha ao converter $csv" }
    }
    return $arff
}

function Execute-MOATask {
    param(
        [string]$TaskCommand,
        [string[]]$OutputFiles,
        [string]$DatasetName,
        [string]$LearnerName,
        [string]$TestType,
        [string]$LogDir
    )

    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Write-Host "[$timestamp] [$DatasetName] Iniciando $TestType para $LearnerName..." -ForegroundColor Green

    $logFile = Join-Path $LogDir "${DatasetName}_${LearnerName}_${TestType}.log"

    # O MOA ACRESCENTA (append) aos arquivos -d/-o: apaga resultados antigos
    foreach ($f in $OutputFiles + $logFile) {
        if (Test-Path $f) { Remove-Item $f -Force }
    }

    $javaArgs = $JAVA_OPTS + @("-cp", $CLASSPATH)
    if ($SIZEOFAG_JAR) { $javaArgs += "-javaagent:$SIZEOFAG_JAR" }
    $javaArgs += @("moa.DoTask", $TaskCommand)

    Set-Content -Path $logFile -Value "COMANDO: $TaskCommand`n" -Encoding UTF8

    $startTime = Get-Date
    $ErrorActionPreference = "Continue"
    & $JAVA_CMD @javaArgs 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $logFile -Append | Out-Null
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    $duration = ((Get-Date) - $startTime).TotalSeconds
    $minutes = [math]::Floor($duration / 60)
    $seconds = [math]::Round($duration % 60, 2)

    $temExcecao = Select-String -Path $logFile -Pattern "Exception|Error:" -Quiet
    $faltando = @($OutputFiles | Where-Object { !(Test-Path $_) -or (Get-Item $_).Length -eq 0 })

    if ($exitCode -eq 0 -and !$temExcecao -and $faltando.Count -eq 0) {
        Write-Host "  OK  [$DatasetName] $LearnerName - $TestType (${minutes}m ${seconds}s)" -ForegroundColor Green
        foreach ($f in $OutputFiles) {
            Write-Host ("      {0} ({1:F2} MB)" -f (Split-Path -Leaf $f), ((Get-Item $f).Length / 1MB)) -ForegroundColor Gray
        }
        return $true
    }

    $motivo = if ($temExcecao) { "exceção no log" } elseif ($faltando.Count) { "arquivo(s) não criado(s)" } else { "exit code $exitCode" }
    Write-Host "  ERRO [$DatasetName] $LearnerName - $TestType : $motivo (veja $logFile)" -ForegroundColor Red
    Add-Content -Path (Join-Path $LogDir "erros.log") -Value "$timestamp - $DatasetName - $LearnerName - $TestType - $motivo"
    return $false
}

# ========================================
# VERIFICAÇÕES INICIAIS
# ========================================

Write-Host ("`n" + ("=" * 60)) -ForegroundColor Cyan
Write-Host "VERIFICAÇÕES INICIAIS" -ForegroundColor Cyan
Write-Host (("=" * 60) + "`n") -ForegroundColor Cyan

$PYTHON_CMD = (Get-Command python -ErrorAction SilentlyContinue).Source
if (!$PYTHON_CMD) { $PYTHON_CMD = (Get-Command py -ErrorAction SilentlyContinue).Source }
if (!$PYTHON_CMD) { Write-Host "ERRO: Python não encontrado (necessário para converter CSV -> ARFF)" -ForegroundColor Red; exit 1 }
Write-Host "OK  Python: $PYTHON_CMD" -ForegroundColor Green

if (!$SomenteConverter) {
    if (!$JAVA_CMD) { Write-Host "ERRO: Java não encontrado (defina JAVA_HOME ou coloque java no PATH)" -ForegroundColor Red; exit 1 }
    $ErrorActionPreference = "Continue"
    $javaVersion = (& $JAVA_CMD -version 2>&1 | Select-Object -First 1) -join ""
    $ErrorActionPreference = "Stop"
    Write-Host "OK  Java: $javaVersion" -ForegroundColor Green

    $classesNecessarias = @("moa\DoTask.class") + ($LEARNERS | ForEach-Object { "moa\classifiers\" + ($_.class -replace '\.', '\') + ".class" })
    foreach ($c in $classesNecessarias) {
        if (!(Test-Path (Join-Path $MOA_CLASSES $c))) {
            Write-Host "ERRO: $c não encontrado em $MOA_CLASSES" -ForegroundColor Red
            Write-Host "      Compile o projeto moa (Eclipse: Project > Build, ou 'mvn compile' na pasta moa)" -ForegroundColor Yellow
            exit 1
        }
    }
    Write-Host "OK  Classes do MOA: $MOA_CLASSES" -ForegroundColor Green

    foreach ($dep in @("weka-dev", "sizeofag", "guava", "commons-math3")) {
        if (!($cpEntries | Where-Object { (Split-Path -Leaf $_) -like "$dep-*" })) {
            Write-Host "ERRO: dependência $dep não encontrada em $M2_REPO" -ForegroundColor Red
            exit 1
        }
    }
    Write-Host "OK  Dependências encontradas no repositório Maven local" -ForegroundColor Green
}

if ($DATASETS.Count -eq 0) { Write-Host "ERRO: nenhuma base selecionada" -ForegroundColor Red; exit 1 }
if ($LEARNERS.Count -eq 0) { Write-Host "ERRO: nenhum learner selecionado" -ForegroundColor Red; exit 1 }

New-Item -ItemType Directory -Path $ARFF_DIR -Force | Out-Null
foreach ($dataset in $DATASETS) {
    $csv = Join-Path $BASES_DIR $dataset.csv
    if (!(Test-Path $csv)) { Write-Host "ERRO: Base não encontrada: $csv" -ForegroundColor Red; exit 1 }
    $dataset.file = Convert-BaseParaArff -Dataset $dataset
    $dataset.outputDir = Join-Path $RESULT_DIR $dataset.name
    $dataset.logDir = Join-Path $dataset.outputDir "logs"
    New-Item -ItemType Directory -Path $dataset.logDir -Force | Out-Null
    Write-Host "OK  Base: $($dataset.name) -> $($dataset.file)" -ForegroundColor Green
}

if ($SomenteConverter) { Write-Host "`nConversão concluída." -ForegroundColor Green; exit 0 }

Write-Host "`nOK  Todas as verificações passaram!`n" -ForegroundColor Green

# ========================================
# PROCESSAMENTO PRINCIPAL
# ========================================

$totalIniciados = 0
$totalErros = 0
$limite = if ($MaxInstancias -gt 0) { " -i $MaxInstancias" } else { "" }

foreach ($dataset in $DATASETS) {
    $datasetName = $dataset.name
    $datasetFile = $dataset.file
    $outputDir = $dataset.outputDir
    $logDir = $dataset.logDir
    $delays = $dataset.delays

    Write-Host ("`n" + ("=" * 60)) -ForegroundColor Cyan
    Write-Host "DATASET: $datasetName" -ForegroundColor Cyan
    Write-Host (("=" * 60) + "`n") -ForegroundColor Cyan

    # ---------- FASE 1: PREQUENTIAL (sem delay) ----------
    if (!$SomenteDelayed) {
        Write-Host "`n--- FASE 1: PREQUENTIAL (sem delay) ---`n" -ForegroundColor Yellow

        foreach ($learner in $LEARNERS) {
            $metricas = Join-Path $outputDir "metricas_$($learner.name).csv"
            $predicoes = Join-Path $outputDir "pred_$($learner.name).csv"

            $task = "EvaluatePrequential -l $($learner.class) -s (ArffFileStream -f $datasetFile) -e $EVALUATOR -f $FrequenciaAmostra$limite -d $metricas -o $predicoes -r"

            $ok = Execute-MOATask -TaskCommand $task -OutputFiles @($metricas, $predicoes) `
                -DatasetName $datasetName -LearnerName $learner.name `
                -TestType "Prequential" -LogDir $logDir
            $totalIniciados++
            if (!$ok) { $totalErros++ }
        }
    }

    # ---------- FASE 2: PREQUENTIAL DELAYED ----------
    if (!$SomentePrequential) {
        Write-Host "`n--- FASE 2: PREQUENTIAL DELAYED ---`n" -ForegroundColor Yellow

        for ($delayIndex = 0; $delayIndex -lt $delays.Count; $delayIndex++) {
            $delay = $delays[$delayIndex]
            $delayNumber = $delayIndex + 1

            Write-Host "`n  Delay $delayNumber (= $delay instâncias)`n" -ForegroundColor Magenta

            foreach ($learner in $LEARNERS) {
                $metricas = Join-Path $outputDir "metricas_$($learner.name)_delayed$delayNumber.csv"
                $predicoes = Join-Path $outputDir "pred_$($learner.name)_delayed$delayNumber.csv"

                $task = "EvaluatePrequentialDelayed -l $($learner.class) -s (ArffFileStream -f $datasetFile) -k $delay -e $EVALUATOR -f $FrequenciaAmostra$limite -d $metricas -o $predicoes -r"

                $ok = Execute-MOATask -TaskCommand $task -OutputFiles @($metricas, $predicoes) `
                    -DatasetName $datasetName -LearnerName $learner.name `
                    -TestType "Prequential_Delayed_$delayNumber" -LogDir $logDir
                $totalIniciados++
                if (!$ok) { $totalErros++ }
            }
        }
    }
}

# ========================================
# RESUMO FINAL
# ========================================

Write-Host ("`n" + ("=" * 60)) -ForegroundColor Green
Write-Host "RESUMO FINAL - TESTES CONCLUÍDOS!" -ForegroundColor Green
Write-Host (("=" * 60) + "`n") -ForegroundColor Green

foreach ($dataset in $DATASETS) {
    Write-Host "`nDataset: $($dataset.name)" -ForegroundColor Cyan
    Write-Host "   Diretório: $($dataset.outputDir)`n" -ForegroundColor White

    $csvFiles = Get-ChildItem $dataset.outputDir -Filter "*.csv" -ErrorAction SilentlyContinue
    if ($csvFiles) {
        foreach ($file in $csvFiles) {
            Write-Host ("   - {0} [{1:F2} MB] - {2}" -f $file.Name, ($file.Length / 1MB), $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")) -ForegroundColor Gray
        }
    } else {
        Write-Host "   Nenhum arquivo encontrado" -ForegroundColor Yellow
    }

    $errorLog = Join-Path $dataset.logDir "erros.log"
    if (Test-Path $errorLog) {
        Write-Host "`n   Erros registrados: $(@(Get-Content $errorLog).Count) (veja $errorLog)" -ForegroundColor Yellow
    }
}

Write-Host ("`n" + ("=" * 60)) -ForegroundColor Green
Write-Host "Testes executados: $totalIniciados | com erro: $totalErros" -ForegroundColor White
Write-Host (("=" * 60) + "`n") -ForegroundColor Green
Write-Host "metricas_*.csv = métricas por janela (-d) | pred_*.csv = predição,classe real,prob. classe 0,prob. classe 1 por instância (-o -r)" -ForegroundColor Cyan
