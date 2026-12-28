# Make tests\data\office-charts.pptx and office-charts.docx (task 9.22) with the real PowerPoint
# and Word, so the tests read charts exactly as Office saves them. The numbers are made up.
#
#   powershell -ExecutionPolicy Bypass -File tools\make_chart_samples.ps1 [-Out folder] [-Only Word]
#
# Needs Office, and closes the PowerPoint, Word and Excel it opened: it refuses to run while one
# of them is open. Afterwards check what tests\test_office_charts.py expects of the files.

param(
    [string]$Out = (Join-Path $PSScriptRoot '..\tests\data'),
    [ValidateSet('PowerPoint', 'Word', 'Both')][string]$Only = 'Both'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$Out = (Resolve-Path $Out).Path
if (Get-Process WINWORD, POWERPNT, EXCEL -ErrorAction SilentlyContinue) {
    throw 'Close Word, PowerPoint and Excel first.'
}

$column = 51; $bar = 57; $line = 65; $pie = 5
$stacked = 52; $scatter = -4169; $solid = 54; $doughnut = -4120; $area = 1

$days = @(46082, 46083, 46084, 46085)  # 1 to 4 March 2026
$charts = @(
    # Numbers for names: with a word over them, Excel would take them for one more column.
    @{ Title = 'Rate by pH'; Kind = $column; Axis = 'pH'
        Rows = @(@($null, 'Amylase', 'Pepsin'), @(2, $null, 9.5), @(5, 4.25, 3), @(7, 12, 0), @(9, 6.5, $null)) },
    @{ Title = 'Cells per day'; Kind = $line; Dates = $true
        Rows = @(@('Day', 'Cells'), @($days[0], 1200), @($days[1], 2400), @($days[2], 5100), @($days[3], -300)) },
    @{ Title = 'Blood'; Kind = $pie; Percent = $true
        Rows = @(@('Part', 'Share'), @('Plasma', 0.55), @('Red cells', 0.445), @('White cells', 0.005)) },
    @{ Title = 'Favourite subject'; Kind = $bar
        Rows = @(@('Subject', 'Students'), @('Biology & chemistry', 14), @('Maths', 11), @('History', 7)) },
    @{ Title = 'Stacked marks'; Kind = $stacked
        Rows = @(@('Week', 'Pass', 'Fail'), @('One', 10, 2), @('Two', 12, 3)) },
    @{ Title = 'Height and weight'; Kind = $scatter
        Rows = @(@('Height', 'Weight'), @(150, 50), @(160, 58), @(170, 66)) },
    @{ Title = 'Solid columns'; Kind = $solid
        Rows = @(@('Week', 'Pass'), @('One', 10), @('Two', 12)) },
    @{ Title = 'Ring'; Kind = $doughnut
        Rows = @(@('Part', 'Share'), @('A', 3), @('B', 4)) },
    @{ Title = 'Area under'; Kind = $area
        Rows = @(@('Week', 'Pass'), @('One', 10), @('Two', 12)) },
    @{ Title = 'Rain and heat'; Kind = $column; SecondAsLine = $true
        Rows = @(@('Month', 'Rain', 'Heat'), @('May', 80, 21), @('June', 60, 25)) }
)

function Set-ChartData($chart, $about) {
    # Excel refuses calls while it is busy: then all of it again.
    for ($try = 1; ; $try++) {
        try { Set-ChartDataOnce $chart $about; return } catch {
            if ($try -eq 5) { throw }
            Write-Host "  again: $($_.Exception.Message)"
            Start-Sleep -Seconds 1
        }
    }
}

function Set-ChartDataOnce($chart, $about) {
    $book = $null
    for ($try = 0; $null -eq $book -and $try -lt 30; $try++) {  # Excel takes a while to open
        # Word has opened the numbers by itself: asked again, it opens a copy that it then drops.
        if (-not $about.Opened) { $chart.ChartData.Activate() }
        $book = $chart.ChartData.Workbook
        if ($null -eq $book) { Start-Sleep -Seconds 1 }
    }
    if ($null -eq $book) { throw "No numbers sheet for $($about.Title)" }
    $sheet = $book.Worksheets.Item(1)
    $rows = $about.Rows
    $last = "$([char](64 + $rows[0].Count))$($rows.Count)"
    if ($sheet.ListObjects.Count) { $sheet.ListObjects.Item(1).Resize($sheet.Range("A1:$last")) | Out-Null }
    $sheet.Cells.ClearContents() | Out-Null
    $cells = New-Object 'object[,]' $rows.Count, $rows[0].Count
    for ($r = 0; $r -lt $rows.Count; $r++) {
        for ($c = 0; $c -lt $rows[$r].Count; $c++) { $cells[$r, $c] = $rows[$r][$c] }
    }
    $sheet.Range("A1:$last").Value2 = $cells
    if ($about.Dates) { $sheet.Range("A2:A$($rows.Count)").NumberFormat = 'd mmm yyyy' }
    if ($about.Percent) { $sheet.Range("B2:B$($rows.Count)").NumberFormat = '0.0%' }
    $chart.SetSourceData("='$($sheet.Name)'!`$A`$1:`$$($last[0])`$$($rows.Count)", 2)
    $chart.HasTitle = $true
    $chart.ChartTitle.Text = $about.Title
    if ($about.Axis) { $names = $chart.Axes(1); $names.HasTitle = $true; $names.AxisTitle.Text = $about.Axis }
    if ($about.SecondAsLine) { $chart.SeriesCollection(2).ChartType = $line }
    $excel = $book.Application
    $book.Close()
    if ($about.Opened) { $excel.Quit() }  # Word leaves it open
}

function Remove-Names($path) {
    # Office writes your name into the file, and into each numbers sheet inside it.
    $file = [IO.Compression.ZipFile]::Open($path, 'Update')
    try {
        Remove-NamesIn $file
        foreach ($entry in @($file.Entries | Where-Object FullName -like '*.xlsx')) {
            $memory = New-Object IO.MemoryStream
            $stream = $entry.Open(); $stream.CopyTo($memory)
            $book = New-Object IO.Compression.ZipArchive($memory, 'Update', $true)
            Remove-NamesIn $book
            $book.Dispose()
            $stream.SetLength(0); $memory.Position = 0; $memory.CopyTo($stream); $stream.Close()
        }
    } finally { $file.Dispose() }
}

function Remove-NamesIn($package) {
    $about = $package.GetEntry('docProps/core.xml')
    $reader = New-Object IO.StreamReader($about.Open())
    $text = $reader.ReadToEnd(); $reader.Close()
    $about.Delete()
    $writer = New-Object IO.StreamWriter($package.CreateEntry('docProps/core.xml').Open())
    $writer.Write(($text -replace '(<(dc:creator|cp:lastModifiedBy)>)[^<]*', '$1')); $writer.Close()
}

function Wait-Office {
    # What PowerShell still holds keeps a program that was told to quit alive.
    for ($try = 0; $try -lt 100; $try++) {
        [GC]::Collect(); [GC]::WaitForPendingFinalizers()
        if (-not (Get-Process WINWORD, POWERPNT, EXCEL -ErrorAction SilentlyContinue)) { return }
        Start-Sleep -Milliseconds 200
    }
    throw 'An Office program does not close.'
}

# Each chart has a session of its own: the third one in a session often hangs, as Excel opens and
# closes with every chart.

function Add-Slide($path, $about) {
    $powerpoint = New-Object -ComObject PowerPoint.Application
    try {
        if ($null -eq $about) {
            $deck = $powerpoint.Presentations.Add(-1)
            $first = $deck.Slides.Add(1, 1)
            $first.Shapes.Item(1).TextFrame.TextRange.Text = 'Charts of the week'
        } else {
            $deck = $powerpoint.Presentations.Open($path)
            $slide = $deck.Slides.Add($deck.Slides.Count + 1, 11)  # a title only
            $slide.Shapes.Item(1).TextFrame.TextRange.Text = "Slide: $($about.Title)"
            $shape = $slide.Shapes.AddChart2(-1, $about.Kind, 80, 130, 600, 360)
            Set-ChartData $shape.Chart $about
        }
        $deck.SaveAs($path, 24)
        $deck.Close()
    } finally { $powerpoint.Quit() }
}

function Add-Paragraphs([string]$path, $about) {
    $word = New-Object -ComObject Word.Application
    try {
        $word.DisplayAlerts = 0
        if ($null -eq $about) {
            $paper = $word.Documents.Add()
        } else {
            $paper = $word.Documents.Open($path)
            $paper.Content.InsertAfter("About: $($about.Title)")
            $paper.Content.InsertParagraphAfter()
            $place = $paper.Paragraphs.Item($paper.Paragraphs.Count).Range
            $shape = $paper.InlineShapes.AddChart2(-1, $about.Kind, $place)
            $about.Opened = $true
            Set-ChartData $shape.Chart $about
            $paper.Content.InsertParagraphAfter()
        }
        $paper.SaveAs2([ref]$path, [ref]16)  # without [ref] Word hangs
        $paper.Close([ref]0)
    } finally { $word.Quit([ref]0) }
}

if ($Only -ne 'Word') {
    $path = Join-Path $Out 'office-charts.pptx'
    foreach ($about in @($null) + $charts) {
        Write-Host "PowerPoint: $($about.Title)"
        Add-Slide $path $about
        Wait-Office
    }
    Remove-Names $path
}
if ($Only -ne 'PowerPoint') {
    $path = Join-Path $Out 'office-charts.docx'
    foreach ($about in @($null) + $charts) {
        Write-Host "Word: $($about.Title)"
        Add-Paragraphs $path $about
        Wait-Office
    }
    Remove-Names $path
}
