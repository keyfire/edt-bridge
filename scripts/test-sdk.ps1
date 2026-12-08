# Run regression tests against the installed EDT SDK and an already compiled bridge bundle.
# Build the bundle first. Supply a JDK new enough to read the installed SDK class files.
param(
    [string]$JdkHome = $env:JAVA_HOME,
    [string]$Pool = (Join-Path $env:USERPROFILE '.p2\pool\plugins'),
    [Alias('JunitJar')]
    [string]$Junit = '',
    [string]$Classes = '',
    [string]$Output = ''
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$junitVersion = if ($env:JUNIT_VERSION) { $env:JUNIT_VERSION } else { '1.11.4' }
$junitFileName = "junit-platform-console-standalone-$junitVersion.jar"
$junitUrl = "https://repo1.maven.org/maven2/org/junit/platform/junit-platform-console-standalone/$junitVersion/$junitFileName"

function Resolve-JunitJar {
    param(
        [string]$ExplicitPath,
        [string]$RepoRoot,
        [string]$Version,
        [string]$FileName,
        [string]$DownloadUrl,
        [bool]$ExplicitVersion
    )
    if ($ExplicitPath) {
        if (-not (Test-Path -LiteralPath $ExplicitPath -PathType Leaf)) {
            throw "JUnit jar not found: $ExplicitPath"
        }
        return (Resolve-Path -LiteralPath $ExplicitPath).Path
    }

    $roots = [System.Collections.Generic.List[string]]::new()
    $roots.Add($RepoRoot)

    # In a git worktree, reuse the jar cached in the main checkout before downloading.
    $gitCmd = Get-Command git -ErrorAction SilentlyContinue
    if ($gitCmd) {
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $commonLines = @(& $gitCmd.Source -C $RepoRoot rev-parse --git-common-dir 2>$null)
            $gitExit = $LASTEXITCODE
            $commonDir = if ($commonLines.Count -gt 0) { [string]$commonLines[0] } else { '' }
        } finally {
            $ErrorActionPreference = $prevEap
        }
        if ($gitExit -eq 0 -and $commonDir) {
            $commonPath = $commonDir.Trim()
            if (-not [System.IO.Path]::IsPathRooted($commonPath)) {
                $commonPath = Join-Path $RepoRoot $commonPath
            }
            $commonFull = [System.IO.Path]::GetFullPath($commonPath).TrimEnd('\', '/')
            if ([System.IO.Path]::GetFileName($commonFull) -ieq '.git') {
                $mainRoot = Split-Path -Parent $commonFull
                if ($mainRoot -and -not [string]::Equals(
                    [System.IO.Path]::GetFullPath($mainRoot).TrimEnd('\', '/'),
                    [System.IO.Path]::GetFullPath($RepoRoot).TrimEnd('\', '/'),
                    [System.StringComparison]::OrdinalIgnoreCase
                )) {
                    $roots.Add($mainRoot)
                }
            }
        }
    }

    foreach ($candidateRoot in $roots) {
        $exact = Join-Path $candidateRoot "build\tools\$FileName"
        if (Test-Path -LiteralPath $exact -PathType Leaf) { return $exact }
    }
    if ($env:USERPROFILE) {
        $m2 = Join-Path $env:USERPROFILE ".m2\repository\org\junit\platform\junit-platform-console-standalone\$Version\$FileName"
        if (Test-Path -LiteralPath $m2 -PathType Leaf) { return $m2 }
    }
    if (-not $ExplicitVersion) {
        foreach ($candidateRoot in $roots) {
            $toolsDir = Join-Path $candidateRoot 'build\tools'
            if (-not (Test-Path -LiteralPath $toolsDir -PathType Container)) { continue }
            $cached = Get-ChildItem -LiteralPath $toolsDir -Filter 'junit-platform-console-standalone*.jar' -File -ErrorAction SilentlyContinue |
                Sort-Object Name -Descending | Select-Object -First 1
            if ($cached) { return $cached.FullName }
        }
    }

    $targetDir = Join-Path $RepoRoot 'build\tools'
    New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
    $target = Join-Path $targetDir $FileName
    $tmp = "$target.tmp.$PID"
    Write-Host "downloading junit-platform-console-standalone $Version ..."
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $prevProgress = $ProgressPreference
        $ProgressPreference = 'SilentlyContinue'
        try {
            Invoke-WebRequest -Uri $DownloadUrl -OutFile $tmp -UseBasicParsing
        } finally {
            $ProgressPreference = $prevProgress
        }
        Move-Item -LiteralPath $tmp -Destination $target -Force
    } catch {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
        throw "Failed to download JUnit from $DownloadUrl ($($_.Exception.Message)). Pass -Junit <path> (or -JunitJar <path>)."
    }
    return $target
}

if (-not $Classes) { $Classes = Join-Path $root 'build\bin' }
if (-not $Output) {
    $Output = Join-Path ([System.IO.Path]::GetTempPath()) ('edt-bridge-sdk-tests-' + [guid]::NewGuid().ToString('N'))
}
if (-not (Test-Path -LiteralPath $Classes)) { throw 'Compiled bridge classes not found. Build the bundle first or pass -Classes.' }
if (-not (Test-Path -LiteralPath $Pool)) { throw 'EDT bundle pool not found. Pass -Pool.' }
$Junit = Resolve-JunitJar `
    -ExplicitPath $Junit `
    -RepoRoot $root `
    -Version $junitVersion `
    -FileName $junitFileName `
    -DownloadUrl $junitUrl `
    -ExplicitVersion ([bool]$env:JUNIT_VERSION)
if ($JdkHome) {
    $javac = Join-Path $JdkHome 'bin\javac.exe'
    $java = Join-Path $JdkHome 'bin\java.exe'
} else {
    $javac = (Get-Command javac -ErrorAction Stop).Source
    $java = Join-Path (Split-Path -Parent $javac) 'java.exe'
}
New-Item -ItemType Directory -Force -Path $Output | Out-Null
$sources = @(Get-ChildItem (Join-Path $root 'tests\sdk') -Recurse -Filter '*.java' | ForEach-Object { $_.FullName })
# The wildcard can select an older Guava that is incompatible with the installed Xtext/Guice.
$guava = Get-ChildItem -LiteralPath $Pool -Filter 'com.google.guava_*.jar' |
    Sort-Object Name -Descending | Select-Object -First 1 -ExpandProperty FullName
$classpath = "$Output;$Classes;$Junit;$guava;$Pool\*"
& $javac --release 17 -encoding UTF-8 -cp $classpath -d $Output @sources
if ($LASTEXITCODE -ne 0) { throw "SDK test compilation failed. Check -JdkHome. Output: $Output" }
& $java -cp $classpath org.junit.platform.console.ConsoleLauncher execute --scan-class-path $Output --details=summary --disable-banner
if ($LASTEXITCODE -ne 0) { throw "SDK regression tests failed. Output: $Output" }
