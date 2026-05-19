param(
    [string]$Gold = "benchmarks/hard_queries.json",
    [int]$Limit = 2,
    [int]$MaxIterations = 4,
    [int]$MaxResults = 8,
    [string]$Output = "outputs/agent_vs_baseline_hard_smoke.md"
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = "DeepSeek API Key"
$form.Size = New-Object System.Drawing.Size(460, 160)
$form.StartPosition = "CenterScreen"
$form.Topmost = $true

$label = New-Object System.Windows.Forms.Label
$label.Location = New-Object System.Drawing.Point(12, 15)
$label.Size = New-Object System.Drawing.Size(420, 20)
$label.Text = "Enter DeepSeek API key. It will not be printed or saved."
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

$env:DEEPSEEK_API_KEY = $textBox.Text

$args = @(
    "-m", "med_review_agent.ab_eval",
    "--gold", "$Gold",
    "--limit", "$Limit",
    "--max-iterations", "$MaxIterations",
    "--max-results", "$MaxResults",
    "--output", "$Output"
)

python @args
$exitCode = $LASTEXITCODE

Remove-Item Env:\DEEPSEEK_API_KEY -ErrorAction SilentlyContinue
exit $exitCode
