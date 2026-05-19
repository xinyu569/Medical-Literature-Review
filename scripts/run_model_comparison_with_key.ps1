param(
    [string]$Gold = "benchmarks/hard_queries.json",
    [int]$MaxIterations = 4,
    [int]$MaxResults = 8
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = "AIHubMix API Key"
$form.Size = New-Object System.Drawing.Size(460, 160)
$form.StartPosition = "CenterScreen"
$form.Topmost = $true

$label = New-Object System.Windows.Forms.Label
$label.Location = New-Object System.Drawing.Point(12, 15)
$label.Size = New-Object System.Drawing.Size(420, 20)
$label.Text = "Enter AIHubMix API key. It will not be printed or saved."
$form.Controls.Add($label)

$textBox = New-Object System.Windows.Forms.TextBox
$textBox.Location = New-Object System.Drawing.Point(15, 45)
$textBox.Size = New-Object System.Drawing.Size(410, 24)
$textBox.UseSystemPasswordChar = $true
$form.Controls.Add($textBox)

$okButton = New-Object System.Windows.Forms.Button
$okButton.Location = New-Object System.Drawing.Point(260, 82)
$okButton.Size = New-Object System.Drawing.Size(75, 28)
$okButton.Text = "Run"
$okButton.DialogResult = [System.Windows.Forms.DialogResult]::OK
$form.AcceptButton = $okButton
$form.Controls.Add($okButton)

$cancelButton = New-Object System.Windows.Forms.Button
$cancelButton.Location = New-Object System.Drawing.Point(350, 82)
$cancelButton.Size = New-Object System.Drawing.Size(75, 28)
$cancelButton.Text = "Cancel"
$cancelButton.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
$form.CancelButton = $cancelButton
$form.Controls.Add($cancelButton)

$result = $form.ShowDialog()
if ($result -ne [System.Windows.Forms.DialogResult]::OK -or [string]::IsNullOrWhiteSpace($textBox.Text)) {
    Write-Host "Cancelled. No key was used."
    exit 1
}

$env:AIHUBMIX_API_KEY = $textBox.Text

$runs = @(
    @{ Model = "deepseek-chat"; Output = "outputs/agent_vs_baseline_hard_deepseek.md" },
    @{ Model = "claude-3-5-haiku-20241022"; Output = "outputs/agent_vs_baseline_hard_haiku.md" },
    @{ Model = "gpt-4o-mini"; Output = "outputs/agent_vs_baseline_hard_gpt4omini.md" }
)

$exitCode = 0
foreach ($run in $runs) {
    Write-Host "Running $($run.Model) -> $($run.Output)"
    $args = @(
        "-m", "med_review_agent.ab_eval",
        "--gold", "$Gold",
        "--max-iterations", "$MaxIterations",
        "--max-results", "$MaxResults",
        "--provider", "aihubmix",
        "--llm-model", "$($run.Model)",
        "--output", "$($run.Output)"
    )
    python @args
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        Write-Host "Run failed for $($run.Model) with exit code $exitCode"
        break
    }
}

Remove-Item Env:\AIHUBMIX_API_KEY -ErrorAction SilentlyContinue
exit $exitCode
