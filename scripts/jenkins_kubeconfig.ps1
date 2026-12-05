# Writes a kubeconfig that Jenkins (a container on minikube's network) can use: server = <minikube ip>:8443.
# Upload the file in Jenkins: Manage Jenkins -> Credentials -> (global) -> Add -> Secret file, ID kubeconfig-idea-validator
Set-Location (Split-Path $PSScriptRoot -Parent)
$ip = (minikube -p idea-validator ip).Trim()
$cfg = (kubectl config view --minify --flatten --context idea-validator) -join "`n"
$cfg = $cfg -replace 'server: https://[^\s]+', "server: https://${ip}:8443"
$out = Join-Path $HOME "kubeconfig-jenkins.yaml"
[IO.File]::WriteAllText($out, $cfg + "`n")
Write-Host "Wrote $out (server https://${ip}:8443). Upload it as a Secret file credential; never commit it." -ForegroundColor Green
