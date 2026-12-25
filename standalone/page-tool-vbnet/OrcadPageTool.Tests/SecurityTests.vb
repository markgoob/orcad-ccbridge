Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text.RegularExpressions
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' 對應 mock/page_tool_security_test.py（路徑大括號、System32 完整路徑），加上 Capture 行程篩選與 pattern 大括號檢查。
''' </summary>
Public Module SecurityTests

    Private Function BadPaths(tmp As String) As List(Of String)
        Return New List(Of String) From {
            MakeDsn(Path.Combine(tmp, "bad"), "close}brace.DSN", 2048),
            MakeDsn(Path.Combine(tmp, "bad"), "open{brace.DSN", 2048),
            MakeDsn(Path.Combine(tmp, "dir} [exec calc] {x"), "a.DSN", 2048)}
    End Function

    Private Function Rel(p As String, root As String) As String
        Return p.Substring(root.Length).TrimStart("\"c)
    End Function

    Sub TestF1ScanRejectsBraces()
        Section("[大括號] Scan() 在任何 bridge 呼叫之前拒絕含大括號的路徑")
        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            For Each p In BadPaths(tmp)
                Dim name = Rel(p, tmp)
                Dim before = Listing(tmp)
                Dim tw As New Tripwires()
                Dim err = Catching(Sub() PageTool.Scan(p, KeepPattern, projectType:="cancel"))
                Seams.Reset()
                Check("Scan(" & name & ") 拋 BridgeException", "BridgeException", If(err Is Nothing, "none", err.GetType().Name))
                Check("Scan(" & name & ") 沒有碰到任何 tripwire（從未連線）", New List(Of String), tw.Calls)
                Check("Scan(" & name & ") 沒有新增任何檔案", before, Listing(tmp))
            Next
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    Sub TestF1PruneRejectsBraces()
        Section("[大括號] Prune()／PruneImpl() 在備份與 EnsureBridge 之前拒絕含大括號的路徑")
        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            For Each p In BadPaths(tmp)
                Dim name = Rel(p, tmp)
                For Each fnName In {"Prune", "PruneImpl"}
                    For Each save In {False, True}
                        Dim before = Listing(tmp)
                        Dim tw As New Tripwires()
                        Dim err As Exception
                        If fnName = "Prune" Then
                            err = Catching(Sub() PageTool.Prune(p, KeepPattern, save:=save, backup:=True, verbose:=False))
                        Else
                            err = Catching(Sub() PageTool.PruneImpl(New PruneArgs With {.Dsn = p, .Pattern = KeepPattern, .Save = save,
                                                                                         .Backup = True, .ProjectType = "schematic", .Verbose = False}))
                        End If
                        Seams.Reset()
                        Dim tag = fnName & "(" & name & ", save=" & save.ToString() & ")"
                        Check(tag & " 拋 BridgeException", "BridgeException", If(err Is Nothing, "none", err.GetType().Name))
                        Check(tag & " 沒有碰到任何 tripwire", New List(Of String), tw.Calls)
                        Check(tag & " 沒有產生備份或任何檔案", before, Listing(tmp))
                    Next
                Next
            Next
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    Sub TestF1OpenRejectsBraces()
        Section("[大括號] OpenDesign() 本身也擋（第二道）")
        Dim sent As New List(Of String)
        Seams.TclFn = Function(s, t)
                          sent.Add(s)
                          Return ""
                      End Function
        Try
            For Each p In {"D:\x\a}b.DSN", "D:\x{y\a.DSN"}
                Dim err = Catching(Sub() PageTool.OpenDesign(p))
                Check("OpenDesign(" & p & ") 拋 BridgeException", "BridgeException", If(err Is Nothing, "none", err.GetType().Name))
            Next
            Check("OpenDesign 被拒絕時一個 Tcl 都沒送", New List(Of String), sent)
        Finally
            Seams.Reset()
        End Try
    End Sub

    Sub TestF1CliRejectsBraces()
        Section("[大括號] CLI prune（dry run／--commit／--commit --save）回 2，清楚的中文訊息")
        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            For Each p In BadPaths(tmp)
                Dim name = Rel(p, tmp)
                For Each extra In New String()() {New String() {}, New String() {"--commit"}, New String() {"--commit", "--save"}}
                    Dim before = Listing(tmp)
                    Dim tw As New Tripwires()
                    Seams.ScanFn = Function(a, b, c, e, f, rt)
                                       Throw New ReachedException()
                                   End Function
                    Seams.PruneFn = Function(a)
                                        Throw New ReachedException()
                                    End Function
                    Dim argv As New List(Of String) From {"prune", p, "--pattern", KeepPattern}
                    argv.AddRange(extra)
                    Dim res As Tuple(Of Integer, String, String) = Nothing
                    Dim err = Catching(Sub() res = RunMain(argv.ToArray()))
                    Seams.Reset()
                    Dim tag = "prune " & name & " " & If(extra.Length = 0, "(dry run)", String.Join(" ", extra))
                    Check(tag & " -> exit 2", 2, If(res Is Nothing, -1, res.Item1))
                    CheckTrue(tag & " 訊息說明大括號", res IsNot Nothing AndAlso res.Item2.Contains("大括號") AndAlso res.Item2.Contains("拒絕處理"),
                              If(res Is Nothing, err, CObj(res.Item2)))
                    Check(tag & " 沒有碰到任何 tripwire", New List(Of String), tw.Calls)
                    Check(tag & " 沒有產生備份或任何檔案", before, Listing(tmp))
                Next
            Next
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    Sub TestF1NormalPathsStillPass()
        Section("[大括號] 正常路徑（含空白與中文）照舊通過")
        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            Dim dsn = MakeDsn(Path.Combine(tmp, "設計 資料夾"), "測試 頁 T01.DSN", 2048)
            Check("Fwd 正常路徑轉正斜線", Path.GetFullPath(dsn).Replace("\", "/"), PageTool.Fwd(dsn))

            Dim sent As New List(Of String)
            Seams.TclFn = Function(s, t)
                              sent.Add(s)
                              Return ""
                          End Function
            PageTool.OpenDesign(dsn)
            Seams.Reset()
            Check("OpenDesign 送出的 Tcl 格式與 Python 版相同", New List(Of String) From {"Open {" & Path.GetFullPath(dsn).Replace("\", "/") & "}"}, sent)

            Dim tw As New Tripwires("ensure_bridge")
            Seams.EnsureBridgeFn = Function(pt, rt)
                                       Throw New ReachedException()
                                   End Function
            Dim err = Catching(Sub() PageTool.Scan(dsn, KeepPattern))
            Seams.Reset()
            Check("Scan(正常路徑) 通過檢查、走到 EnsureBridge", "ReachedException", If(err Is Nothing, "none", err.GetType().Name))
            Check("Scan(正常路徑) 沒有碰到其他 tripwire", New List(Of String), tw.Calls)

            Dim beforeNames = Directory.GetFiles(Path.GetDirectoryName(dsn)).Select(Function(x) Path.GetFileName(x)).ToList()
            tw = New Tripwires("ensure_bridge", "copy")
            Seams.EnsureBridgeFn = Function(pt, rt)
                                       Throw New ReachedException()
                                   End Function
            err = Catching(Sub() PageTool.PruneImpl(New PruneArgs With {.Dsn = dsn, .Pattern = KeepPattern, .Backup = True,
                                                                         .ProjectType = "schematic", .Verbose = False}))
            Seams.Reset()
            Check("PruneImpl(正常路徑) 通過檢查、走到 EnsureBridge", "ReachedException", If(err Is Nothing, "none", err.GetType().Name))
            Check("PruneImpl(正常路徑) 沒有碰到其他 tripwire", New List(Of String), tw.Calls)
            Dim newNames = Directory.GetFiles(Path.GetDirectoryName(dsn)).Select(Function(x) Path.GetFileName(x)).Except(beforeNames).ToList()
            CheckTrue("PruneImpl(正常路徑) 照舊產生一份備份",
                      newNames.Count = 1 AndAlso newNames(0).StartsWith("測試 頁 T01_backup_", StringComparison.Ordinal), newNames)
            If newNames.Count = 1 Then
                Check("備份內容與原檔相同", Md5(dsn), Md5(Path.Combine(Path.GetDirectoryName(dsn), newNames(0))))
            End If

            tw = New Tripwires()
            Seams.ScanFn = Function(a, b, c, e, f, rt) New List(Of Page)
            Dim res = RunMain("prune", dsn, "--pattern", KeepPattern)
            Seams.Reset()
            Check("CLI dry run(正常路徑) -> exit 0", 0, res.Item1)
            CheckTrue("CLI dry run(正常路徑) 沒有大括號訊息", Not res.Item2.Contains("大括號"))
            Check("CLI dry run(正常路徑) 沒有碰到任何 tripwire", New List(Of String), tw.Calls)
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    ' ---- System32 完整路徑 ----

    Private Class FakeHelpers
        Public ReadOnly Psis As New List(Of ProcessStartInfo)
        Public Alive As Boolean = True
        Public KillNeedsForce As Boolean
        Public Pid As Integer = 1234
        ''' <summary>taskkill 生效時一併結束的真行程（KillCapture 要等握住的 handle 真的結束才回 True）。</summary>
        Public Victim As Process

        Public Sub Install()
            Seams.RunHelperFn = AddressOf Run
            Seams.CaptureCandidatesFn = Function()
                                            If Alive Then
                                                Return New List(Of CaptureCandidate) From {
                                                    New CaptureCandidate(Pid, PageTool.OwnSessionId, "C:\Fake\tools\bin\Capture.exe")}
                                            End If
                                            Return New List(Of CaptureCandidate)
                                        End Function
        End Sub

        Private Function Run(psi As ProcessStartInfo) As String
            Psis.Add(psi)
            Dim base = Path.GetFileName(psi.FileName).ToLowerInvariant()
            If base.StartsWith("netstat", StringComparison.Ordinal) Then
                Return vbCrLf & "Active Connections" & vbCrLf & vbCrLf & "  Proto  Local Address  Foreign Address  State  PID" & vbCrLf &
                       "  TCP    127.0.0.1:9925  0.0.0.0:0  LISTENING  " & Pid.ToString() & vbCrLf
            End If
            If base.StartsWith("taskkill", StringComparison.Ordinal) Then
                If psi.Arguments.Contains("/F") OrElse Not KillNeedsForce Then
                    Alive = False
                    If Victim IsNot Nothing Then Victim.Kill()
                End If
            End If
            Return ""
        End Function
    End Class

    Private Sub CheckSys32(tag As String, f As FakeHelpers, names As String())
        CheckTrue(tag & ": 至少呼叫了一次", f.Psis.Count > 0)
        For Each psi In f.Psis
            Dim base = Path.GetFileNameWithoutExtension(psi.FileName).ToLowerInvariant()
            CheckTrue(tag & ": " & base & " 在允許清單內", names.Contains(base), psi.FileName)
            Check(tag & ": " & base & " 用 System32 完整路徑", Path.Combine(Environment.SystemDirectory, base & ".exe"), psi.FileName)
            CheckTrue(tag & ": " & base & " 是絕對路徑", Path.IsPathRooted(psi.FileName) AndAlso psi.FileName.Contains("\"), psi.FileName)
            CheckTrue(tag & ": " & base & " 不經過 shell", Not psi.UseShellExecute)
        Next
    End Sub

    Sub TestD112HelpersUseSystem32()
        Section("[System32] netstat／taskkill 一律以 System32 完整路徑啟動")
        ' KillCapture／CloseCapture 會先握住 handle 驗明正身，所以假 Capture 要是一個活著的行程
        Dim live = StartLongLived()
        Try
            Dim lp = live.Id
            Dim lps = lp.ToString()
            Dim f As New FakeHelpers() With {.Pid = lp}
            f.Install()
            Check("PortOwnerPid 回傳值", lp, PageTool.PortOwnerPid())
            CheckSys32("PortOwnerPid", f, {"netstat"})
            Seams.Reset()

            f = New FakeHelpers() With {.Pid = lp}
            f.Install()
            Check("BridgePid 回傳值", lp, PageTool.BridgePid())
            CheckSys32("BridgePid", f, {"netstat"})
            Seams.Reset()

            ' KillCapture 要等 handle 真的結束：用另一個活行程當受害者，/F 生效時把它結束（lp 留給 CloseCapture）
            Dim victim = StartLongLived()
            Dim kills As List(Of String)
            Try
                Dim vps = victim.Id.ToString()
                f = New FakeHelpers() With {.KillNeedsForce = True, .Pid = victim.Id, .Victim = victim}
                f.Install()
                PageTool.NoteLaunched(ProcessRef.Open(victim.Id))          ' 強制只用在這次自己啟動的
                Check("KillCapture(timeout=0) 回 True", True, PageTool.KillCapture(victim.Id, 0.0))
                kills = f.Psis.Where(Function(p) Path.GetFileName(p.FileName).ToLowerInvariant() = "taskkill.exe").Select(Function(p) p.Arguments).ToList()
                Check("KillCapture 兩次 taskkill 的參數不變", New List(Of String) From {"/PID " & vps & " /T", "/PID " & vps & " /T /F"}, kills)
                CheckSys32("KillCapture", f, {"taskkill"})
            Finally
                PageTool.ForgetLaunched()
                Seams.Reset()
                KillQuietly(victim)
            End Try

            ' CloseCapture 也要等 handle 真的結束：另一個受害者，WM_CLOSE 生效時結束它
            Dim victim2 = StartLongLived()
            Try
                Dim v2s = victim2.Id.ToString()
                f = New FakeHelpers() With {.Pid = victim2.Id, .Victim = victim2}
                f.Install()
                Check("CloseCapture 回 True", True, PageTool.CloseCapture(victim2.Id))
                kills = f.Psis.Where(Function(p) Path.GetFileName(p.FileName).ToLowerInvariant() = "taskkill.exe").Select(Function(p) p.Arguments).ToList()
                Check("CloseCapture 的 taskkill 參數（不含 /F，也不含 /T）", New List(Of String) From {"/PID " & v2s}, kills)
                CheckSys32("CloseCapture", f, {"taskkill"})
            Finally
                Seams.Reset()
                KillQuietly(victim2)
            End Try

            Check("Sys32 取自 GetSystemDirectory", Path.Combine(Environment.SystemDirectory, "taskkill.exe"), PageTool.Sys32("taskkill"))
            Dim old = Environment.GetEnvironmentVariable("SystemRoot")
            Environment.SetEnvironmentVariable("SystemRoot", "X:\FakeRoot")
            Check("Sys32 不受 SystemRoot 環境變數影響", Path.Combine(Environment.SystemDirectory, "netstat.exe"), PageTool.Sys32("netstat"))
            Environment.SetEnvironmentVariable("SystemRoot", old)
        Finally
            Seams.Reset()
            KillQuietly(live)
        End Try

        ' 原始碼裡沒有以裸名啟動的輔助程式
        Dim srcDir = Path.Combine(RepoRoot, "standalone", "page-tool-vbnet", "OrcadPageTool")
        Dim re As New Regex("""(?:tasklist|netstat|taskkill|cmd|powershell)(?:\.exe)?""", RegexOptions.IgnoreCase)
        Dim hits As New List(Of String)
        For Each f In Directory.GetFiles(srcDir, "*.vb")
            Dim lineNo = 0
            For Each line In File.ReadAllLines(f)
                lineNo += 1
                For Each m As Match In re.Matches(line)
                    If Not line.Contains("Sys32(" & m.Value & ")") Then hits.Add(Path.GetFileName(f) & ":" & lineNo.ToString() & " " & m.Value)
                Next
            Next
        Next
        Check("原始碼中未經 Sys32() 的輔助程式名稱", New List(Of String), hits)
    End Sub

    ' ---- Capture 行程篩選 ----

    Sub TestD113CaptureFilter()
        Section("[行程篩選] Capture 行程只認同一個工作階段、映像路徑以 \tools\bin\Capture.exe 結尾")
        Dim own = PageTool.OwnSessionId
        Dim cands As New List(Of CaptureCandidate) From {
            New CaptureCandidate(1, own, "C:\Cadence\A\tools\bin\Capture.exe"),
            New CaptureCandidate(2, own + 1, "C:\Cadence\A\tools\bin\Capture.exe"),
            New CaptureCandidate(3, own, "C:\evil\Capture.exe"),
            New CaptureCandidate(4, own, "D:\X\TOOLS\BIN\capture.EXE"),
            New CaptureCandidate(5, own, ""),
            New CaptureCandidate(6, own, "C:\A\tools\bin\Capture.exe.bak"),
            New CaptureCandidate(7, own, Nothing),
            New CaptureCandidate(8, own, "C:\A\tools\bin\NotCapture.exe")}
        Check("篩選結果", New List(Of Integer) From {1, 4}, PageTool.FilterCaptureCandidates(cands, own))
        Seams.CaptureCandidatesFn = Function() cands
        Try
            Check("CapturePids() 走同一個篩選", New List(Of Integer) From {1, 4}, PageTool.CapturePids())
        Finally
            Seams.Reset()
        End Try
    End Sub

    ' ---- pattern 的大括號 ----

    Sub TestD117PatternValidation()
        Section("[pattern] pattern 大括號必須成對、結尾不可有奇數個反斜線")
        Dim accept = {"^KEEP_[0-9]+.*", "^T[0-9]{2}", "a{1,3}b", "x\}", "x\{", "\\", "a\\\\", "(a|b){2}c", ""}
        For Each p In accept
            Check("接受 " & p, CType(Nothing, String), PageTool.PatternProblem(p))
        Next
        Dim reject = {"a}", "x} [exec y] {", "\{} [exec calc] {x}", "{a", "a\", "a\\\", "}{", "a{b}}c{"}
        For Each p In reject
            CheckTrue("拒絕 " & p, PageTool.PatternProblem(p) IsNot Nothing)
        Next

        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            Dim dsn = MakeDsn(tmp, "pat.DSN", 1024)
            For Each p In {"a}", "x} [exec y] {", "\{} [exec calc] {x}"}
                Dim before = Listing(tmp)
                Dim tw As New Tripwires()
                Dim e1 = Catching(Sub() PageTool.Scan(dsn, p))
                Dim e2 = Catching(Sub() PageTool.Prune(dsn, p, save:=True, verbose:=False))
                Seams.Reset()
                Check("Scan(pattern=" & p & ") 拋 BridgeException", "BridgeException", If(e1 Is Nothing, "none", e1.GetType().Name))
                Check("Prune(pattern=" & p & ") 拋 BridgeException", "BridgeException", If(e2 Is Nothing, "none", e2.GetType().Name))
                Check("pattern=" & p & " 沒有碰到任何 tripwire（從未連線）", New List(Of String), tw.Calls)
                Check("pattern=" & p & " 沒有產生備份", before, Listing(tmp))

                tw = New Tripwires()
                Seams.ScanFn = Function(a, b, c, e, f, rt)
                                   Throw New ReachedException()
                               End Function
                Seams.PruneFn = Function(a)
                                    Throw New ReachedException()
                                End Function
                Dim res = RunMain("prune", dsn, "--pattern", p)
                Dim res2 = RunMain("prune", dsn, "--pattern=" & p, "--commit", "--save")
                Seams.Reset()
                Check("CLI prune --pattern " & p & " -> exit 2", 2, res.Item1)
                Check("CLI prune --pattern=" & p & " --commit --save -> exit 2", 2, res2.Item1)
                CheckTrue("CLI 訊息說明拒絕處理", res.Item2.Contains("拒絕處理"), res.Item2)
                Check("CLI pattern=" & p & " 沒有碰到任何 tripwire", New List(Of String), tw.Calls)
            Next
            ' 合法的 pattern 通過檢查、走到 EnsureBridge
            Dim tw2 As New Tripwires("ensure_bridge")
            Seams.EnsureBridgeFn = Function(pt, rt)
                                       Throw New ReachedException()
                                   End Function
            Dim e3 = Catching(Sub() PageTool.Scan(dsn, "^T[0-9]{2}"))
            Seams.Reset()
            Check("Scan(pattern=^T[0-9]{2}) 通過檢查、走到 EnsureBridge", "ReachedException", If(e3 Is Nothing, "none", e3.GetType().Name))
            Check("合法 pattern 沒有碰到其他 tripwire", New List(Of String), tw2.Calls)
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    ''' <summary>失敗訊息與檢查名稱用的可印形式（控制字元與 surrogate 以 \uXXXX 表示）。</summary>
    Private Function Shown(p As String) As String
        Return String.Concat(p.Select(Function(c) If(Char.IsControl(c) OrElse Char.IsSurrogate(c), "\u" & AscW(c).ToString("x4"), c.ToString())))
    End Function

    Sub TestPatternRefusedBeforeAnything()
        Section("[pattern] 大括號不成對、結尾單獨的反斜線、控制字元與落單的 surrogate：送出之前就拒絕（與 Python 版同一組值）")
        Dim good = {"x{2}", "\{", "\}", "^KEEP_", "^電源_", ChrW(&HD83D) & ChrW(&HDE00)}
        For Each p In good
            Check("放行 " & Shown(p), CType(Nothing, String), PageTool.PatternProblem(p))
        Next
        Dim bad = {"}", "{", "\", "\\}", "a} ; exit ; {", "a" & vbLf & "b", "a" & vbTab & "b", ChrW(0).ToString(), "a" & ChrW(&H7F), ChrW(&H85).ToString(),
                   ChrW(&HD800).ToString(), "a" & ChrW(&HDC00) & "b", ChrW(&HDE00) & ChrW(&HD83D)}
        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            Dim dsn = MakeDsn(tmp, "pat.DSN", 1024)
            For Each p In bad
                Dim name = Shown(p)
                Dim pat = p
                CheckTrue("拒絕 " & name, PageTool.PatternProblem(pat) IsNot Nothing)
                Dim before = Listing(tmp)
                Dim tw As New Tripwires()
                Dim e1 = Catching(Sub() PageTool.Scan(dsn, pat))
                Dim e2 = Catching(Sub() PageTool.Prune(dsn, pat, save:=True, verbose:=False))
                Seams.Reset()
                Check("Scan(pattern=" & name & ") 拋 BridgeException", "BridgeException", If(e1 Is Nothing, "none", e1.GetType().Name))
                Check("Prune(pattern=" & name & ") 拋 BridgeException", "BridgeException", If(e2 Is Nothing, "none", e2.GetType().Name))
                Check("pattern=" & name & " 沒有啟動或接上 Capture，也沒有連線", New List(Of String), tw.Calls)
                Check("pattern=" & name & " 沒有建立備份", before, Listing(tmp))

                tw = New Tripwires()
                Dim res = RunMain("prune", dsn, "--pattern=" & pat)
                Dim res2 = RunMain("prune", dsn, "--pattern=" & pat, "--commit", "--save")
                Seams.Reset()
                Check("CLI dry run --pattern=" & name & " -> 結束碼 2", 2, res.Item1)
                Check("CLI --commit --save --pattern=" & name & " -> 結束碼 2", 2, res2.Item1)
                CheckTrue("CLI --pattern=" & name & " 訊息說明拒絕處理", res.Item2.Contains("拒絕處理") AndAlso res2.Item2.Contains("拒絕處理"), res.Item2)
                Check("CLI --pattern=" & name & " 沒有碰到任何 tripwire", New List(Of String), tw.Calls)
                Check("CLI --pattern=" & name & " 沒有建立備份", before, Listing(tmp))
            Next
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    Sub TestPatternCheckedAgainBeforeSend()
        Section("[pattern] 送出掃描與刪頁之前再擋一次")
        Dim sent As New List(Of String)
        Seams.TclFn = Function(s, t)
                          sent.Add(s)
                          Return ""
                      End Function
        Try
            For Each p In {"}", "a} ; exit ; {", "\"}
                Dim pat = p
                ExpectThrows(Of BridgeException)("ScanRaw(" & pat & ") 拋 BridgeException", Sub() PageTool.ScanRaw(pat, False))
                ExpectThrows(Of BridgeException)("DeletePages(" & pat & ") 拋 BridgeException", Sub() PageTool.DeletePages(pat, "C:/x.DSN"))
            Next
            Check("被拒絕時一個 Tcl 都沒送", New List(Of String), sent)
            PageTool.DeletePages("x{2}", "C:/x.DSN")
            Check("DeletePages 合法的 pattern 照原樣送出", New List(Of String) From {"::pp::prune {x{2}} {C:/x.DSN}"}, sent)
        Finally
            Seams.Reset()
        End Try
    End Sub

    ' ---- CLI 的說明與提示 ----

    Sub TestHelpAndDbk()
        Section("[CLI] prune --help 的 usage 把 --pattern 標成必填；這次真的存檔才提到 _0.DBK")
        Dim help = RunMain("prune", "--help")
        Dim usage = help.Item2.Split(ChrW(10))(0)
        Check("prune --help 結束碼 0", 0, help.Item1)
        CheckTrue("usage 有 --pattern PATTERN", usage.Contains(" --pattern PATTERN "), usage)
        CheckTrue("usage 沒有把 --pattern 放在中括號裡", Not usage.Contains("[--pattern"), usage)
        CheckTrue("其他選項仍在中括號裡", usage.Contains("[--commit]") AndAlso usage.Contains("[--root ROOT]"), usage)
        Dim squeeze As Func(Of String, String) = Function(x) New String(x.Where(Function(c) Not Char.IsWhiteSpace(c)).ToArray())
        Dim pruneHelp = squeeze(help.Item2)
        Dim mainHelp = squeeze(RunMain("--help").Item2)
        Dim unHelp = squeeze(RunMain("uninstall", "--help").Item2)
        CheckTrue("主說明：強制結束會連同子行程", mainHelp.Contains("強制結束它自己啟動的Capture（連同它的子行程）"), mainHelp)
        CheckTrue("uninstall：空白或無效的 --root 會被拒絕，別的帳號裝的也會刪除",
                  unHelp.Contains("空白或無效的路徑會被拒絕") AndAlso unHelp.Contains("別的帳號裝的shim也會刪除") AndAlso
                  Not unHelp.Contains("等於沒給") AndAlso Not unHelp.Contains("刪除失敗也會顯示已移除"), unHelp)
        CheckTrue("prune：dry run 用 cancel 的理由只說不建 .opj",
                  pruneHelp.Contains("不會在設計資料夾建立.opj") AndAlso Not pruneHelp.Contains("留下任何東西"), pruneHelp)
        CheckTrue("prune：--ephemeral 執行期間 9925 一樣開著", pruneHelp.Contains("執行期間9925一樣開著；加了--keep-open，"), pruneHelp)

        Dim tmp = NewTmp("page_tool_vb_sec_")
        Try
            Dim dsn = MakeDsn(tmp, "d.DSN", 1024)
            MakeDsn(tmp, "d_0.DBK", 1024)
            ' 第三組：加了 --save 但沒有要刪的頁，這次沒有存檔，旁邊的 _0.DBK 是以前留下的
            For Each c In {Tuple.Create(False, False), Tuple.Create(True, True), Tuple.Create(True, False)}
                Dim save = c.Item1
                Dim s = c.Item2
                Dim tag = If(save, "有", "沒有") & " --save、Saved=" & s.ToString()
                Seams.PruneFn = Function(a) New PruneReport With {.Saved = s, .Verified = s}
                Dim res = If(save, RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save"),
                             RunMain("prune", dsn, "--pattern", KeepPattern, "--commit"))
                Check(tag & "：結束碼", If(save AndAlso Not s, 1, 0), res.Item1)
                Check(tag & "：有沒有提到 _0.DBK", s, res.Item2.Contains("_0.DBK"))
                Check(tag & "：提到時請使用者先看修改時間", s, res.Item2.Contains("要用之前先看修改時間"))
                CheckTrue(tag & "：不說它就是原檔", Not res.Item2.Contains("一份原檔"), res.Item2)
            Next
        Finally
            Seams.Reset()
            RmTree(tmp)
        End Try
    End Sub

    Public Sub RunAll()
        TestF1ScanRejectsBraces()
        TestF1PruneRejectsBraces()
        TestF1OpenRejectsBraces()
        TestF1CliRejectsBraces()
        TestF1NormalPathsStillPass()
        TestD112HelpersUseSystem32()
        TestD113CaptureFilter()
        TestD117PatternValidation()
        TestPatternRefusedBeforeAnything()
        TestPatternCheckedAgainBeforeSend()
        TestHelpAndDbk()
    End Sub

End Module
