# Windows PowerShell 5.1 / .NET Windows Forms. No Python is needed to open this window.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'build_process.ps1')
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$base = Join-Path $env:LOCALAPPDATA 'LUNA\BuildCenter'
[void](New-Item -ItemType Directory -Force -Path $base)
$mutex = [System.Threading.Mutex]::new($false, 'Local\LUNA_NativeBuildCenter_023')
$locked = $false
try { try {$locked=$mutex.WaitOne(0)} catch [System.Threading.AbandonedMutexException] {$locked=$true}
if (-not $locked) { [void][System.Windows.Forms.MessageBox]::Show('Build Center is already open.','LUNA'); return }
$bg=[Drawing.Color]::FromArgb(12,16,36); $panel=[Drawing.Color]::FromArgb(23,30,54); $fg=[Drawing.Color]::FromArgb(220,226,255); $muted=[Drawing.Color]::FromArgb(170,184,220)
$form=New-Object Windows.Forms.Form
$form.Text='LUNA BUILD CENTER | Developer Edition';$form.Size=New-Object Drawing.Size(900,700);$form.MinimumSize=New-Object Drawing.Size(720,580);$form.StartPosition='CenterScreen';$form.BackColor=$bg;$form.ForeColor=$fg;$form.Font=New-Object Drawing.Font('Segoe UI',10)
$ico=Join-Path $root 'release\assets\luna_voice_v3.ico';if(Test-Path -LiteralPath $ico){$form.Icon=New-Object Drawing.Icon($ico)}
$layout=New-Object Windows.Forms.TableLayoutPanel;$layout.Dock='Fill';$layout.Padding=New-Object Windows.Forms.Padding(22);$layout.ColumnCount=1;$layout.RowCount=7
foreach($h in @(50,34,68,60,46,24)){[void]$layout.RowStyles.Add(([System.Windows.Forms.RowStyle]::new([System.Windows.Forms.SizeType]::Absolute,$h)))}
[void]$layout.RowStyles.Add(([System.Windows.Forms.RowStyle]::new([System.Windows.Forms.SizeType]::Percent,100)))
$form.Controls.Add($layout)
function New-Label($text,$size,$color){$l=New-Object Windows.Forms.Label;$l.Text=$text;$l.Font=New-Object Drawing.Font('Segoe UI',$size);$l.ForeColor=$color;$l.Dock='Fill';$l.TextAlign='MiddleLeft';return $l}
function New-Button($text,$color){$b=New-Object Windows.Forms.Button;$b.Text=$text;$b.Dock='Fill';$b.BackColor=$color;$b.ForeColor=$fg;$b.FlatStyle='Flat';$b.FlatAppearance.BorderSize=0;$b.UseVisualStyleBackColor=$false;return $b}
$title=New-Label 'LUNA BUILD CENTER' 24 $fg;$layout.Controls.Add($title,0,0)
$versionLabel=New-Label '' 11 $muted;$layout.Controls.Add($versionLabel,0,1)
$status=New-Label 'Preparing on-demand build environment...' 11 $fg;$status.BackColor=$panel;$layout.Controls.Add($status,0,2)
$build=New-Button 'BUILD EXE | QA CANDIDATE' ([Drawing.Color]::FromArgb(19,105,171));$build.Enabled=$false;$layout.Controls.Add($build,0,3)
$actions=New-Object Windows.Forms.TableLayoutPanel;$actions.Dock='Fill';$actions.ColumnCount=3
[void]$actions.ColumnStyles.Add(([System.Windows.Forms.ColumnStyle]::new([System.Windows.Forms.SizeType]::Percent,33.333)));[void]$actions.ColumnStyles.Add(([System.Windows.Forms.ColumnStyle]::new([System.Windows.Forms.SizeType]::Percent,33.333)))
[void]$actions.ColumnStyles.Add(([System.Windows.Forms.ColumnStyle]::new([System.Windows.Forms.SizeType]::Percent,33.334)))
$retry=New-Button 'Kiểm tra / Tự sửa' $panel;$open=New-Button 'Mở thư mục EXE' $panel;$reportButton=New-Button 'Báo cáo giọng' $panel;$reportButton.Enabled=$false;$actions.Controls.Add($retry,0,0);$actions.Controls.Add($open,1,0);$actions.Controls.Add($reportButton,2,0);$layout.Controls.Add($actions,0,4)
$bar=New-Object Windows.Forms.ProgressBar;$bar.Dock='Fill';$bar.Style='Blocks';$layout.Controls.Add($bar,0,5)
$log=New-Object Windows.Forms.TextBox;$log.Multiline=$true;$log.ReadOnly=$true;$log.ScrollBars='Both';$log.WordWrap=$false;$log.BackColor=[Drawing.Color]::FromArgb(8,13,28);$log.ForeColor=$fg;$log.Font=New-Object Drawing.Font('Consolas',10);$log.Dock='Fill';$layout.Controls.Add($log,0,6)
$script:workerPath=Join-Path $PSScriptRoot 'start_build_worker.ps1';$script:powerShellPath=Join-Path $PSHOME 'powershell.exe'
$script:job=$null;$script:stdout=$null;$script:stderr=$null;$script:action='';$script:shownLog='';$script:ready=$false;$script:exitSeen=$null;$script:candidateDir=$null;$script:collectionPath=Join-Path $root 'RELEASE_EXE\On_Demand_Report.json'
function Refresh-Version { $v=Get-Content -Raw -LiteralPath (Join-Path $root 'config\voice_build_version.json') | ConvertFrom-Json; $script:currentOutput=Join-Path $root ('RELEASE_EXE\LIGHTWEIGHT\V'+$v.version); $versionLabel.Text=('Ocean Blue Premium | V'+$v.version+' | PATCH '+$v.patch+' | Windows x64 | Lightweight On-Demand') }
function Start-JobLuna([string]$action){
    if($null -ne $script:job){return}
    try {
        Refresh-Version
        $script:ready=$false;$script:candidateDir=$null;$reportButton.Enabled=$false;$build.Enabled=$false;$retry.Enabled=$false;$bar.Style='Marquee';$status.Text=if($action -eq 'build'){'Đang BUILD EXE - kiểm tra lại đầu vào...'}else{'Đang chuẩn bị công cụ...'}
        $script:exitSeen=$null;$script:action=$action;$stamp=[Guid]::NewGuid().ToString('N');$script:stdout=Join-Path $base ('native-'+$stamp+'.log');$script:stderr=Join-Path $base ('native-'+$stamp+'.err.log');$script:shownLog='';$log.Text=''
        $worker=$script:workerPath;$ps=$script:powerShellPath
        $script:job=Start-LunaProcess $ps @('-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$worker,'-Action',$action) $script:stdout $script:stderr
    }catch{$status.Text='BLOCKED: '+$_.Exception.Message;$retry.Enabled=$true;$bar.Style='Blocks'}
}
function Read-Log($path){if($path -and (Test-Path -LiteralPath $path)){try{return (Get-Content -Encoding UTF8 -LiteralPath $path -Tail 180 -ErrorAction Stop) -join "`r`n"}catch{}};return ''}
$timer=New-Object Windows.Forms.Timer;$timer.Interval=600
$timer.Add_Tick({
    if($null -eq $script:job){return}
    $outText=Read-Log $script:stdout;$errText=Read-Log $script:stderr;$text=$outText+"`r`n"+$errText
    if($text -ne $script:shownLog){$log.Text=$text;$log.SelectionStart=$log.TextLength;$log.ScrollToCaret();$script:shownLog=$text}
    if($script:action -eq 'build'){ $phases=[regex]::Matches($outText,'(?m)^LUNA_BUILD_PHASE ([A-Z_]+)'); if($phases.Count -gt 0){$phase=$phases[$phases.Count-1].Groups[1].Value; $status.Text=('Đang BUILD EXE | '+$phase)} }
    if($script:job.Process.HasExited -and $null -eq $script:exitSeen){$script:exitSeen=[DateTime]::UtcNow}
    if($script:job.Process.HasExited -and (($script:job.OutTask.IsCompleted -and $script:job.ErrTask.IsCompleted) -or (([DateTime]::UtcNow-$script:exitSeen).TotalSeconds -gt 10))){
        $rc=$null
        try {$rc=Complete-LunaProcess $script:job 1000} catch {$log.AppendText("`r`nProcess error: $($_.Exception.Message)")}
        finally {Close-LunaProcess $script:job;$script:job=$null;$bar.Style='Blocks';$retry.Enabled=$true}
        $outText=Read-Log $script:stdout
        if($null -ne $rc -and $rc -eq 0 -and $script:action -eq 'prepare' -and $outText -match '(?m)^LUNA_PREPARE_OK\s*$'){$script:ready=$true;if($outText -match '(?m)^LUNA_LOCAL_QA_ONLY\s*$'){$script:collectionPath=Join-Path $root 'RELEASE_EXE\Local_Collection_Report.json';$status.Text='QA nội bộ - chưa được phân phối. Xem báo cáo giọng.';if($outText -match '(?m)^LUNA_COVERAGE included=(\d+) omitted=(\d+) issues=(\d+)\s*$'){$status.Text=('QA nội bộ | '+$Matches[1]+' ID thu thập | '+$Matches[2]+' ID đã cài bị thiếu | '+$Matches[3]+' vấn đề. Không phát hành.')};$reportButton.Enabled=(Test-Path -LiteralPath $script:collectionPath -PathType Leaf);$build.Text='BUILD EXE | QA NỘI BỘ - KHÔNG PHÁT HÀNH'}elseif($outText -match '(?m)^LUNA_ON_DEMAND catalog=(\d+) preinstalled=0\s*$'){$script:collectionPath=Join-Path $root 'RELEASE_EXE\On_Demand_Report.json';$status.Text=('QA tải theo nhu cầu | '+$Matches[1]+' giọng hiển thị (kiểm tra nguồn sạch) | 0 model giọng cài sẵn. WebView2 chỉ cài khi thiếu.');$reportButton.Enabled=(Test-Path -LiteralPath $script:collectionPath -PathType Leaf);$build.Text='BUILD EXE | LIGHTWEIGHT QA'}else{$status.Text='Da chuan bi. Co the build ban QA.';$build.Text='BUILD EXE | QA CANDIDATE'};$build.Enabled=$true;$bar.Value=100}
        elseif($null -ne $rc -and $rc -eq 0 -and $script:action -eq 'build' -and $outText -match '(?m)^LUNA_BUILD_QA_OK\s*$'){$status.Text='Setup.exe đã qua kiểm tra tĩnh. Chưa nghiệm thu Windows sạch; không phát hành.';if($outText -match '(?m)^QA candidate: (.+)\s*$'){$dir=$Matches[1].Trim();$baseOut=$script:currentOutput;if($dir.StartsWith($baseOut+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $dir -PathType Container)){$script:candidateDir=$dir}};if($script:candidateDir){$reportButton.Enabled=(Test-Path -LiteralPath (Join-Path $script:candidateDir ([IO.Path]::GetFileName($script:collectionPath))) -PathType Leaf)};$script:ready=$true;$build.Enabled=$true;$bar.Value=100}
        else{$status.Text='BUILD chưa thành công | Xem nhật ký và RELEASE_EXE\BUILD_DIAGNOSTICS.';$script:ready=$false;$build.Enabled=$false;$bar.Value=0;if($outText -match 'Local QA collector:' -and (Test-Path -LiteralPath $script:collectionPath -PathType Leaf)){$reportButton.Enabled=$true}}
        $exitText=if($null -eq $rc){'UNKNOWN (blocked)'}else{[string]$rc}
        $log.AppendText("`r`nExit: $exitText | Log: $script:stdout")
    }
})
$build.Add_Click({if($script:ready){Start-JobLuna 'build'}});$retry.Add_Click({Start-JobLuna 'prepare'});$open.Add_Click({$dir=if($script:candidateDir){$script:candidateDir}else{Refresh-Version; $script:currentOutput};[void](New-Item -ItemType Directory -Force -Path $dir);[System.Diagnostics.Process]::Start('explorer.exe',('"'+$dir+'"')) | Out-Null})
$reportButton.Add_Click({$path=$script:collectionPath;if($script:candidateDir){$copy=Join-Path $script:candidateDir ([IO.Path]::GetFileName($script:collectionPath));if(Test-Path -LiteralPath $copy -PathType Leaf){$path=$copy}};if(Test-Path -LiteralPath $path -PathType Leaf){[System.Diagnostics.Process]::Start('notepad.exe',('"'+$path+'"')) | Out-Null}})
$form.Add_FormClosing({param($sender,$e) if($null -ne $script:job){$e.Cancel=$true;$status.Text='Dang chay tac vu. Khong dong de tranh gian doan cai dat.'}})
$form.Add_Shown({Start-JobLuna 'prepare'});$timer.Start();[void]$form.ShowDialog();$timer.Stop();$timer.Dispose();$form.Dispose()
} finally {if($locked){$mutex.ReleaseMutex()};$mutex.Dispose()}
