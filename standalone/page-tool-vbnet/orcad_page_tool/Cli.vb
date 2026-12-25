Option Strict On
Option Explicit On

Imports System.Globalization
Imports System.IO
Imports OrcadPageTool

''' <summary>
''' orcad_page_tool.exe 的子命令（check／install／uninstall／prune／netlist）。
''' 選項、預設值、相依規則、exit code 與中文訊息都與 Python 版相同；指出程式名稱的字串
''' （重跑指令、安裝提示）改成 orcad_page_tool.exe。
''' </summary>
Public Module Cli

    Public Const Prog As String = "orcad_page_tool.exe"

    Private Sub P(Optional m As String = "")
        Console.Out.WriteLine(m)
    End Sub

    Private Function Inv(v As Integer) As String
        Return v.ToString(CultureInfo.InvariantCulture)
    End Function

    Public Function BuildParser() As ArgParser
        Dim ap As New ArgParser(Prog, "OrCAD Capture 批次刪頁工具（含 capbridge 自動部署）。" &
                                      "install，以及 bridge 沒有回應、也沒有 shim 時的 prune（含 dry run，不含 --ephemeral），" &
                                      "會寫入 Cadence 安裝目錄與 %LOCALAPPDATA%，留下常駐 shim，" &
                                      "之後每次啟動 Capture 都會在 127.0.0.1:9925 開一個沒有身分驗證的 port。" &
                                      "prune 會開啟、關閉 Capture，存檔後的重開驗收還可能強制結束它自己啟動的 Capture（連同它的子行程）；" &
                                      "install 也可能為了驗證而重開 Capture。" &
                                      "執行期間會自動回答部分 Capture 對話框，並可能搶走前景視窗。")

        ap.Subs.Add(New SubSpec("check", "看環境：Cadence 安裝、shim、Capture、bridge"))

        Dim s = New SubSpec("install", "安裝 capbridge autoload")
        s.Options.Add(New OptSpec("--root", True, "ROOT", help:="Cadence 安裝根目錄（含 tools\bin\Capture.exe 的那一層）"))
        s.Options.Add(New OptSpec("--force", False,
                                  help:="取代別人的 capbridgeInit.tcl（會先改名備份）。帶本工具標記的 shim 不加 --force 也會直接覆寫，不留備份"))
        s.Options.Add(New OptSpec("--once", False, help:="不安裝常駐，只印出手動 source 的指令"))
        s.Options.Add(New OptSpec("--yes", False,
                                  help:="不互動詢問（自動化用）。執行中的 Capture 就是這一套時，會直接關閉它來驗證"))
        s.Options.Add(New OptSpec("--project-type", True, choices:={"schematic", "cancel"}, defaultValue:="schematic"))
        ap.Subs.Add(s)

        s = New SubSpec("uninstall", "移除本工具安裝的 shim 與 payload")
        s.Options.Add(New OptSpec("--root", True, "ROOT",
                                  help:="只移除這一套的 shim，先用 check 確認路徑。空白或無效的路徑會被拒絕，什麼都不移除。" &
                                        "偵測得到的安裝只看檔案裡的本工具標記，別的帳號裝的 shim 也會刪除。" &
                                        "沒有偵測到別的 shim 在用時，payload 資料夾會連同裡面的其他檔案整個刪除"))
        ap.Subs.Add(s)

        s = New SubSpec("prune", "只保留頁名符合 regex 的頁，其餘刪除")
        s.Positionals.Add(New KeyValuePair(Of String, String)("dsn", "要處理的 .DSN 路徑"))
        s.Options.Add(New OptSpec("--pattern", True, "PATTERN",
                                  help:="保留哪些頁的 Tcl regexp（必填，沒有預設值；例如 ^KEEP_）", required:=True))
        s.Options.Add(New OptSpec("--commit", False,
                                  help:="真的刪除（預設只做 dry run）。bridge 沒有回應、也沒有 shim 時，" &
                                        "dry run 也會先安裝常駐 shim（--ephemeral 除外）"))
        s.Options.Add(New OptSpec("--save", False,
                                  help:="刪除後存檔並重開驗收（需要 --commit）。Capture 沒關掉、或無法確認 bridge 屬於它時，" &
                                        "只存檔不驗收，結束碼 1"))
        s.Options.Add(New OptSpec("--no-backup", False, help:="跳過備份（不建議）"))
        s.Options.Add(New OptSpec("--keep-open", False,
                                  help:="跑完不要關掉 Capture（預設會關；只關本工具用的那一個）。" &
                                        "--save 的重開驗收仍然會先關閉一次"))
        s.Options.Add(New OptSpec("--project-type", True, choices:={"schematic", "cancel"}, defaultValue:="schematic",
                                  help:="Select Project Type 對話框怎麼回答（預設 schematic，會建 .opj）。" &
                                        "dry run 一律用 cancel，不會在設計資料夾建立 .opj"))
        s.Options.Add(New OptSpec("--netlist", False,
                                  help:="存檔並重開驗收 PASS 後，另外用 pstswp 產生 Allegro netlist" &
                                        "（需要同時搭配 --commit --save）"))
        s.Options.Add(New OptSpec("--netlist-dir", True, "NETLIST_DIR", help:="netlist 輸出資料夾（預設 <DSN 資料夾>\allegro）"))
        s.Options.Add(New OptSpec("--netlist-cfg", True, "NETLIST_CFG", help:="pstswp 用的 cfg 檔（預設 Cadence 安裝內建的 allegro.cfg）"))
        s.Options.Add(New OptSpec("--root", True, "ROOT",
                                  help:="只用這一套 Cadence 的 Capture 與 pstswp（含 tools\bin\Capture.exe 的那一層）。" &
                                        "不給就照舊自動判斷"))
        s.Options.Add(New OptSpec("--ephemeral", False,
                                  help:="用完即棄：不放常駐 shim，只為這次啟動的 Capture 寫一次性 autoload 檔，用完即刪" &
                                        "（需要 --root；已有 Capture 在跑就拒絕）。" &
                                        "執行期間 9925 一樣開著；加了 --keep-open，或 Capture 沒有關掉時，會開到你關掉 Capture 為止。" &
                                        "dry run 也會把 payload 寫進 %LOCALAPPDATA%，並移除 --root 那一套裡這個帳號的常駐 shim"))
        ap.Subs.Add(s)

        s = New SubSpec("netlist", "不開 Capture，直接對已存檔的 DSN 跑 pstswp 產生 netlist")
        s.Positionals.Add(New KeyValuePair(Of String, String)("dsn", "要處理的 .DSN 路徑"))
        s.Options.Add(New OptSpec("--out", True, "OUT", help:="輸出資料夾（預設 <DSN 資料夾>\allegro）"))
        s.Options.Add(New OptSpec("--cfg", True, "CFG", help:="pstswp 用的 cfg 檔（預設 Cadence 安裝內建的 allegro.cfg）"))
        s.Options.Add(New OptSpec("--root", True, "ROOT", help:="Cadence 安裝根目錄（含 tools\bin\pstswp.exe 的那一層）"))
        ap.Subs.Add(s)
        Return ap
    End Function

    ' ---- netlist 輸出 ----

    Public Function DefaultNetlistOut(dsn As String) As String
        Return Path.Combine(Py.Dirname(Py.Abspath(dsn)), "allegro")
    End Function

    Public Function DefaultNetlistCfg(root As String) As String
        If String.IsNullOrEmpty(root) Then Return Nothing
        Return Path.Combine(root, "tools", "capture", "allegro.cfg")
    End Function

    ''' <summary>失敗時印出來、可以直接貼上重跑的指令。只在非預設值時才帶 --out／--cfg。</summary>
    Public Function NetlistRerunCmd(dsn As String, root As String, Optional outDir As String = Nothing, Optional cfg As String = Nothing) As String
        Dim parts As New List(Of String) From {Prog & " netlist """ & dsn & """"}
        If Not String.IsNullOrEmpty(root) Then parts.Add("--root """ & root & """")
        ' 路徑本身不合法時 Python 的 abspath 照樣成立、比對結果是「不同」，所以照樣帶上
        Dim outFull = If(String.IsNullOrEmpty(outDir), Nothing, Py.TryAbspath(outDir))
        If Not String.IsNullOrEmpty(outDir) AndAlso (outFull Is Nothing OrElse Py.Normcase(outFull) <> Py.Normcase(DefaultNetlistOut(dsn))) Then
            parts.Add("--out """ & outDir & """")
        End If
        Dim defaultCfg = DefaultNetlistCfg(root)
        Dim cfgFull = If(String.IsNullOrEmpty(cfg), Nothing, Py.TryAbspath(cfg))
        If Not String.IsNullOrEmpty(cfg) AndAlso (String.IsNullOrEmpty(defaultCfg) OrElse cfgFull Is Nothing OrElse
                                                   Py.Normcase(cfgFull) <> Py.Normcase(defaultCfg)) Then
            parts.Add("--cfg """ & cfg & """")
        End If
        Return String.Join(" ", parts)
    End Function

    Public Sub PrintNetlistResult(rep As NetlistReport, Optional rerunCmd As String = Nothing)
        P()
        P("--- netlist ---")
        P("  結果       : " & If(rep.Ok, "成功", "失敗"))
        P("  pstswp     : " & rep.Pstswp)
        P("  cfg        : " & rep.Cfg)
        P("  輸出資料夾  : " & rep.OutDir)
        P("  exit code  : " & Py.ReprInt(rep.ExitCode) & If(rep.TimedOut, "（逾時）", ""))
        P("  ERROR      : " & Inv(rep.ErrorCount))
        P("  WARNING    : " & Inv(rep.Warnings))
        P("  耗時       : " & Py.Fixed(rep.Seconds, 1) & " 秒")
        If rep.DsnUntouched Then
            P("  來源 DSN   : 未被改動 ✓")
        Else
            P("  來源 DSN   : ⚠ md5 跟執行前不一樣，請立刻檢查來源檔案！")
        End If
        If Not rep.Ok Then
            If rep.Dialogs IsNot Nothing AndAlso rep.Dialogs.Count > 0 Then
                P("  對話框     : 過程中有對話框被自動駕駛按掉，這通常才是真正的失敗原因")
                For Each d In rep.Dialogs
                    P("    " & d)
                Next
            End If
            If Not String.IsNullOrEmpty(rep.Log) Then P("  log        : " & rep.Log)
            If Not String.IsNullOrEmpty(rep.Errors) Then
                P("  錯誤內容（最多顯示 12 行）：")
                For Each line In Py.SplitLines(rep.Errors).Take(12)
                    P("    " & line)
                Next
            End If
            If Not String.IsNullOrEmpty(rerunCmd) Then P("  重跑：" & rerunCmd)
        End If
    End Sub

    ' ---- 子命令 ----

    Private Function ReadLine() As String
        Dim line = If(Seams.ReadLineFn IsNot Nothing, Seams.ReadLineFn(), Console.In.ReadLine())
        If line Is Nothing Then
            ' 在提示時按 Ctrl+C，.NET 的主控台讀取會回 Nothing，而 Ctrl+C 的處理在另一個執行緒上
            ' 稍後才到。等一下中斷訊號：有就當中斷（回 130），沒有才是真的 EOF。
            Dim tok = PageTool.CancelToken
            If tok.CanBeCanceled AndAlso (tok.IsCancellationRequested OrElse tok.WaitHandle.WaitOne(250)) Then
                Throw New OperationCanceledException(tok)
            End If
            Throw New EndOfStreamException("讀取輸入時遇到 EOF")
        End If
        Return line
    End Function

    Private Function Ask(prompt As String) As String
        Console.Out.Write(prompt)
        Console.Out.Flush()
        Return Py.Strip(ReadLine()).ToLowerInvariant()
    End Function

    Public Function CmdCheck(a As ParsedArgs) As Integer
        P(New String("="c, 68))
        P("Cadence Capture 安裝")
        P(New String("="c, 68))
        Dim installs = PageTool.FindInstalls()
        If installs.Count = 0 Then P("  找不到任何安裝。")
        For Each i In installs
            Dim tag As String
            Select Case i.ShimState
                Case "ours" : tag = "已安裝本工具的 bridge"
                Case "foreign" : tag = "有別人的 capbridgeInit.tcl（不會被覆蓋）"
                Case Else : tag = "未安裝"
            End Select
            Dim mark = If(i.Running, "  ← 目前執行中的就是這一套", "")
            P("  " & i.Root & mark & vbLf & "      Capture.exe : " & i.Exe & vbLf & "      shim        : " & tag)
        Next
        P()
        P("payload   : " & PageTool.InstalledTcl & " " & If(File.Exists(PageTool.InstalledTcl), "（存在）", "（不存在）"))
        Dim pids = PageTool.CapturePids()
        P("Capture   : " & If(pids.Count > 0, "執行中 PID " & Py.ReprInts(pids), "沒有在跑"))
        P("bridge    : " & If(PageTool.BridgeAlive(), "有回應 ✓", "沒有回應"))
        Return 0
    End Function

    ''' <summary>安裝已經完成，只是沒有驗證：說明原因，請使用者自行重開。</summary>
    Private Function InstallUnverified(why As String) As Integer
        P("  " & why)
        P("  已安裝，請自行重開 Capture，再用 check 驗證。")
        Return 0
    End Function

    ''' <summary>
    ''' 安裝之後的驗證。執行中的 Capture 只有在「正好一個、在這個工作階段、確定是 root 這一套」時才關，而且只溫和
    ''' 關閉；其他情況一律不動它，請使用者自行重開。每一個 Capture.exe 都算，不分工作階段與路徑。
    ''' 重開時只啟動 root 的 Capture.exe。
    ''' </summary>
    Private Function VerifyInstall(a As ParsedArgs, root As String) As Integer
        P(vbLf & "驗證中（要看 port 有沒有在聽，不是看檔案存不存在）…")
        Dim running As List(Of CaptureCandidate) = Nothing
        Try
            running = PageTool.SessionCaptureCandidates()
        Catch ex As BridgeException
            Return InstallUnverified("無法列出執行中的 Capture，或讀不到它的執行檔路徑，所以不做驗證，也不關閉任何 Capture。")
        End Try
        If running.Count > 0 Then
            P("  Capture 正在執行 —— shim 要下次啟動才生效。")
            If running.Any(Function(c) String.IsNullOrEmpty(c.ImagePath)) Then
                Return InstallUnverified("無法列出執行中的 Capture，或讀不到它的執行檔路徑，所以不做驗證，也不關閉任何 Capture。")
            End If
            If running.Count > 1 Then
                Return InstallUnverified("有 " & Inv(running.Count) & " 個 Capture 在執行（PID " & Py.ReprInts(running.Select(Function(c) c.Pid)) &
                                         "），不做驗證，也不關閉任何一個。")
            End If
            Dim target = running(0).Pid
            If running(0).SessionId <> PageTool.OwnSessionId Then
                Return InstallUnverified("執行中的 Capture（PID " & Inv(target) & "）在別的 Windows 工作階段，不關閉它。")
            End If
            ' 問使用者之前就握住這個行程：提示停多久，PID 都不會被別的程式重用
            Using hold = ProcessRef.Open(target)
                If hold.HasExited Then
                    Return InstallUnverified("無法確認執行中的 Capture（PID " & Inv(target) & "）屬於哪一套，不關閉它。")
                End If
                Dim image = PageTool.HeldImage(hold)
                If Not PageTool.IsRootExe(image, root) Then
                    Return InstallUnverified("執行中的 Capture（PID " & Inv(target) & "）不是這次安裝的這一套，不關閉它：" & vbLf &
                                             "      " & If(String.IsNullOrEmpty(image), "（讀不到執行檔路徑）", image))
                End If
                If Not a.Flag("--yes") AndAlso Ask("  現在關閉並重開 Capture（PID " & Inv(target) & "，" & image & "）驗證？輸入 yes：") <> "yes" Then
                    P("  跳過驗證。之後重開 Capture 再跑 check 即可。")
                    Return 0
                End If
                ' 提示期間什麼都可能變：同一個行程、同一套、沒有別的 Capture 才動手
                If Not PageTool.StillOnlyCaptureOfRoot(hold, root) Then
                    Return InstallUnverified("剛才那個 Capture 已經結束、換了一套，或又開了別的 Capture，不關閉任何 Capture。")
                End If
                If Not PageTool.CloseCapture(target) Then
                    Return InstallUnverified("Capture（PID " & Inv(target) & "）沒有關掉，或無法確認它已經結束。本工具不會強制關閉它，" &
                                             "請先處理裡面沒存檔的設計。")
                End If
            End Using
        End If
        Dim sess = PageTool.EnsureCapture(a.Value("--project-type"), root:=root)
        sess.Pilot.Stop()
        If Not PageTool.IsRootExe(PageTool.ProcessExe(sess.Pid), root) Then
            Return InstallUnverified("接上的 Capture（PID " & Inv(sess.Pid) & "）不是這次安裝的這一套，驗證不算數。")
        End If
        ' 有回應的可能是別的程式，查不到持有者也不算
        If PageTool.BridgePid() <> sess.Pid Then
            Return InstallUnverified("無法確認 bridge（" & PageTool.BridgeHost & ":" & Inv(PageTool.BridgePort) & "）屬於這次的 Capture（PID " &
                                     Inv(sess.Pid) & "），驗證不算數。")
        End If
        P("  bridge 有回應，Capture PID " & Inv(sess.Pid) & " ✓  安裝完成。")
        Return 0
    End Function

    Public Function CmdInstall(a As ParsedArgs) As Integer
        If a.Flag("--once") Then
            ' 只看 DLL 同資料夾那一份，不往上搜尋
            Dim payload = PageTool.PayloadBesideDll
            If payload Is Nothing OrElse Not File.Exists(payload) Then
                P("找不到 " & If(payload, "capbridge.tcl（無法判斷 DLL 所在的資料夾）"))
                Return 2
            End If
            ' 印出來的 source {…} 會被貼進 Capture：路徑含大括號就拒絕（與安裝時的 payload 路徑同一條規則）
            If PageTool.HasBrace(payload.Replace("\", "/")) Then Throw New BridgeException(PageTool.PayloadBraceMessage(payload))
            P("不安裝常駐。需要用的時候，把下面這一行貼進 Capture 的")
            P("Command Window（View > Toolbar > Command Window）：" & vbLf)
            P("    source {" & payload.Replace("\", "/") & "}" & vbLf)
            P("關掉 Capture 就沒了，下次要用再貼一次。")
            P("貼上之後到關掉這個 Capture 為止，127.0.0.1:9925 會開著，沒有身分驗證，這台機器上的任何帳號都連得到，" &
              "能以你的身分執行任意 Tcl。")
            Return 0
        End If

        P("安裝會讓「每次啟動 Capture」都在 127.0.0.1:9925 開一個沒有身分驗證的 port。")
        P("它只綁 loopback（別台機器連不到），但這台機器上的任何帳號、任何程式都連得到，")
        P("不只是你自己的程式：同一台電腦上其他登入的使用者、服務底下跑的程式也一樣。")
        P("連上的程式可以在 Capture 裡以你的身分執行任意 Tcl —— 包含讀寫你的檔案、")
        P("關掉有未存檔內容的 Capture。")
        P("共用電腦或多人登入的機器（例如遠端桌面主機）請不要裝常駐：多人登入的主機用 prune --root <那一套> --ephemeral，只有你在用時才改用 install --once。")
        Dim yes = a.Flag("--yes")
        If Not yes Then
            If Ask(vbLf & "了解並繼續安裝？輸入 yes：") <> "yes" Then
                P("取消。")
                Return 1
            End If
        End If
        Dim root = PageTool.Install(a.Value("--root"), force:=a.Flag("--force"))
        P(vbLf & "已安裝到：" & root)
        P("  payload : " & PageTool.InstalledTcl)
        P("  shim    : " & Path.Combine(root, PageTool.ShimRel))
        Return VerifyInstall(a, root)
    End Function

    Public Function CmdUninstall(a As ParsedArgs) As Integer
        Dim removed = PageTool.Uninstall(a.Value("--root"))
        If removed.Count > 0 Then
            P("已移除：")
            For Each r In removed
                P("  " & r)
            Next
        ElseIf Directory.Exists(PageTool.InstallDir) Then
            P("沒有完整移除任何項目，原因見上面的訊息。")
        Else
            P("沒有找到本工具安裝的東西（別人的 capbridgeInit.tcl 不會被動）。")
        End If
        Return 0
    End Function

    ''' <summary>abspath；路徑本身不合法（.NET 拒絕的字元）時回 Nothing。</summary>
    Private Function SafeAbspath(p As String) As String
        Try
            Return Py.Abspath(p)
        Catch ex As Exception When TypeOf ex Is ArgumentException OrElse TypeOf ex Is NotSupportedException OrElse
                                   TypeOf ex Is PathTooLongException
            Return Nothing
        End Try
    End Function

    Public Function CmdPrune(a As ParsedArgs) As Integer
        Dim raw = a.Positionals("dsn")
        Dim dsn = SafeAbspath(raw)
        If dsn Is Nothing OrElse Not File.Exists(dsn) Then
            P("找不到檔案：" & If(dsn, raw))
            Return 2
        End If
        If Not dsn.ToLowerInvariant().EndsWith(".dsn", StringComparison.Ordinal) Then
            P("路徑必須是 .DSN 檔")
            Return 2
        End If
        ' dry run 與 --commit 都一樣：碰 bridge 之前先擋。路徑會被包進 Tcl 的 {…}
        Try
            PageTool.Fwd(dsn)
        Catch ex As BridgeException
            P("路徑含有大括號 { 或 }，無法安全地傳進 Capture 的 Tcl，拒絕處理：" & dsn)
            P("請把檔名或資料夾名稱裡的大括號拿掉再執行。")
            Return 2
        End Try
        Dim pattern = a.Value("--pattern")
        ' pattern 一樣會被包進 {…}
        Dim why = PageTool.PatternProblem(pattern)
        If why IsNot Nothing Then
            P(why & "，無法安全地傳進 Capture 的 Tcl，拒絕處理：" & pattern)
            P("Tcl regexp 裡的大括號要成對（例如 {2}）；要比對大括號本身請寫成 \{ 或 \}。")
            Return 2
        End If

        Dim save = a.Flag("--save")
        Dim commit = a.Flag("--commit")
        P(New String("="c, 68))
        P("設計    : " & dsn)
        P("pattern : " & pattern)
        P("模式    : " & If(save, "刪除 + 存檔", If(commit, "刪除（不存檔）", "DRY RUN（設計不會被改）")))
        P(New String("="c, 68))

        If Not commit Then
            ' dry run 承諾設計沒被動到，所以一律 cancel；Schematic + OK 會生出 .opj
            Dim pages = PageTool.Scan(dsn, pattern, withStats:=False, projectType:="cancel", keepOpen:=a.Flag("--keep-open"),
                                      root:=a.Value("--root"), ephemeral:=a.Flag("--ephemeral"))
            Dim keep = pages.Where(Function(x) x.Keep).ToList()
            Dim drop = pages.Where(Function(x) Not x.Keep).ToList()
            P(vbLf & "共 " & Inv(pages.Count) & " 頁：保留 " & Inv(keep.Count) & "、刪除 " & Inv(drop.Count) & vbLf)
            P("保留：")
            For Each x In keep
                P("  + " & x.Name)
            Next
            P(vbLf & "刪除：")
            For Each x In drop
                P("  - " & x.Name)
            Next
            P(vbLf & "DRY RUN 結束，設計沒有被動到。要真的刪加 --commit。")
            Return 0
        End If

        Dim rep = PageTool.Prune(dsn, pattern, save:=save, backup:=Not a.Flag("--no-backup"),
                                 projectType:=a.Value("--project-type"), verbose:=True, keepOpen:=a.Flag("--keep-open"),
                                 netlist:=a.Flag("--netlist"), netlistDir:=a.Value("--netlist-dir"),
                                 netlistCfg:=a.Value("--netlist-cfg"), root:=a.Value("--root"),
                                 ephemeral:=a.Flag("--ephemeral"))
        If Not String.IsNullOrEmpty(rep.Backup) Then P(vbLf & "要退回原狀就用備份：" & rep.Backup)
        Dim dbk = Py.SplitextRoot(dsn) & "_0.DBK"
        ' 沒存檔時，那裡就算有也是以前留下的
        If rep.Saved AndAlso File.Exists(dbk) Then P("旁邊有 Capture 存檔時留下的備份檔：" & dbk & "（要用之前先看修改時間，確認是這次產生的）")
        If Not String.IsNullOrEmpty(rep.CaptureExe) Then P("本次使用的 Capture.exe：" & rep.CaptureExe)

        If rep.Netlist IsNot Nothing Then
            Dim root = If(String.IsNullOrEmpty(rep.CaptureExe), Nothing, Py.RootFromExe(rep.CaptureExe))
            ' --root：重跑指令帶選中的 ROOT
            If a.Value("--root") IsNot Nothing Then root = If(Py.TryAbspath(a.Value("--root")), a.Value("--root"))
            Dim rerun As String = Nothing
            If Not rep.Netlist.Ok Then rerun = NetlistRerunCmd(dsn, root, a.Value("--netlist-dir"), a.Value("--netlist-cfg"))
            PrintNetlistResult(rep.Netlist, rerun)
        End If

        If Not save Then Return 0
        Return If(rep.Verified AndAlso (rep.Netlist Is Nothing OrElse rep.Netlist.Ok), 0, 1)
    End Function

    Public Function CmdNetlist(a As ParsedArgs) As Integer
        Dim raw = a.Positionals("dsn")
        Dim dsn = SafeAbspath(raw)
        If dsn Is Nothing OrElse Not File.Exists(dsn) Then
            P("找不到檔案：" & If(dsn, raw))
            Return 2
        End If
        If Not dsn.ToLowerInvariant().EndsWith(".dsn", StringComparison.Ordinal) Then
            P("路徑必須是 .DSN 檔")
            Return 2
        End If

        P(New String("="c, 68))
        P("設計    : " & dsn)
        P("模式    : netlist（不開 Capture，直接對這份已存檔的 DSN 跑 pstswp）")
        P(New String("="c, 68))

        Dim rep = PageTool.Netlist(dsn, a.Value("--out"), a.Value("--cfg"), a.Value("--root"))
        Dim rerun As String = Nothing
        If Not rep.Ok Then rerun = NetlistRerunCmd(dsn, a.Value("--root"), a.Value("--out"), a.Value("--cfg"))
        PrintNetlistResult(rep, rerun)
        Return If(rep.Ok, 0, 1)
    End Function

    Private Function ArgFail(ap As ArgParser, msg As String) As ArgError
        Return New ArgError(ap.MainUsage(), ap.Prog, msg)
    End Function

    ''' <summary>
    ''' CLI 入口：回傳 exit code（成功 0；驗收或 netlist 失敗 1；參數、BridgeException、CaptureException 2；
    ''' 中斷 130）。不動 Console.OutputEncoding：編不進主控台字碼頁的字元由 .NET 印成 ?，不會當掉。
    ''' </summary>
    Public Function Run(argv As IList(Of String)) As Integer
        Dim ap = BuildParser()
        Dim a As ParsedArgs
        Try
            a = ap.Parse(argv)
            ' pattern 必填：沒有預設值，沒給或空字串都在碰任何檔案與 Capture 之前結束（結束碼 2）
            If a.Cmd = "prune" AndAlso String.IsNullOrEmpty(a.Value("--pattern")) Then
                Throw ArgFail(ap, PageTool.PatternRequiredMessage())
            End If
            If a.Flag("--save") AndAlso Not a.Flag("--commit") Then
                Throw ArgFail(ap, "--save 需要搭配 --commit")
            End If
            If a.Flag("--netlist") AndAlso Not (a.Flag("--commit") AndAlso a.Flag("--save")) Then
                Throw ArgFail(ap, "--netlist 需要同時搭配 --commit 與 --save" &
                                  "（pstswp 讀的是磁碟檔，沒存檔就等於對刪頁前的設計產生 netlist）")
            End If
            ' 跟 Python 的真假值判斷一樣：空字串算沒給
            If (Not String.IsNullOrEmpty(a.Value("--netlist-dir")) OrElse Not String.IsNullOrEmpty(a.Value("--netlist-cfg"))) AndAlso
               Not a.Flag("--netlist") Then
                Throw ArgFail(ap, "--netlist-dir / --netlist-cfg 需要搭配 --netlist")
            End If
            Dim ncfg = a.Value("--netlist-cfg")
            If Not String.IsNullOrEmpty(ncfg) AndAlso Not File.Exists(ncfg) Then
                Throw ArgFail(ap, "--netlist-cfg 指定的檔案不存在：" & ncfg)
            End If
            ' 1.3.0：--ephemeral 只對 --root 指定的那一套寫一次性檔
            If a.Flag("--ephemeral") AndAlso String.IsNullOrEmpty(a.Value("--root")) Then
                Throw ArgFail(ap, PageTool.EphemeralNeedsRootMessage())
            End If
        Catch h As HelpRequested
            Console.Out.Write(h.Text)
            Return 0
        Catch e As ArgError
            Console.Error.WriteLine(e.Usage)
            Console.Error.WriteLine(e.Prog & ": error: " & e.Message)
            Return 2
        End Try

        Try
            Select Case a.Cmd
                Case "check" : Return CmdCheck(a)
                Case "install" : Return CmdInstall(a)
                Case "uninstall" : Return CmdUninstall(a)
                Case "prune" : Return CmdPrune(a)
                Case Else : Return CmdNetlist(a)
            End Select
        Catch e As BridgeException
            P(vbLf & "錯誤：" & e.Message)
            Return 2
        Catch e As CaptureException
            P(vbLf & "錯誤：" & e.Message)
            Return 2
        Catch e As PruneInterruptedException
            P(vbLf & "中斷。" & e.Message)
            Return 130
        Catch e As OperationCanceledException
            P(vbLf & "中斷。若尚未存檔，磁碟上的設計沒有受影響。")
            Return 130
        Finally
            Console.Out.Flush()
        End Try
    End Function

End Module
