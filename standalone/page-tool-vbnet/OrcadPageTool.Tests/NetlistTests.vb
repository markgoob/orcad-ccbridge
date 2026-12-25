Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text
Imports System.Threading
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' 對應 mock/page_tool_netlist_test.py 的每一項。假 pstswp 沿用 mock/fake_pstswp.py，
''' 透過 NetlistCore 的 argv 前綴注入點啟動（底層 Python 直譯器是直接的子行程）。
''' </summary>
Public Module NetlistTests

    Public Class FakeRun
        Public Rep As NetlistReport
        Public Dsn As String
        Public OutDir As String
        Public SrcMd5 As String
        Public InstallRoot As String
        Public PidFile As String
        Public ArgvDump As String
        Public TmpDir As String
    End Class

    Public ReadOnly OldLogLines As String() = {
        "{ Using PSTWRITER at 09:00:00（上一輪留下來的舊檔） }",
        "WARNING(ORCAP-99999): 這是舊檔的 WARNING，不該被算進這一輪",
        "ERROR(ORCAP-99999): 這是舊檔的 ERROR，不該被當成這次的診斷"}

    Public Function FakeArgv0() As List(Of String)
        Return New List(Of String) From {BasePython, FakePstswp}
    End Function

    Public Function RunFakeScenario(scenario As String, tmpRoot As String, Optional timeout As Double = 120.0,
                                    Optional preStale As Boolean = False, Optional preLogLines As String() = Nothing,
                                    Optional argv0 As List(Of String) = Nothing) As FakeRun
        Dim r As New FakeRun()
        r.InstallRoot = MakeInstall(Path.Combine(tmpRoot, "install"))
        r.Dsn = MakeDsn(Path.Combine(tmpRoot, "dsn_dir"), scenario & " design.DSN")
        r.OutDir = Path.Combine(Path.GetDirectoryName(r.Dsn), "allegro")
        r.SrcMd5 = Md5(r.Dsn)
        If preStale Then
            Directory.CreateDirectory(r.OutDir)
            For Each n In {"pstchip.dat", "pstxnet.dat", "pstxprt.dat"}
                File.WriteAllBytes(Path.Combine(r.OutDir, n), Encoding.ASCII.GetBytes("FILE_TYPE stale leftover" & vbCrLf))
            Next
        End If
        If preLogLines IsNot Nothing Then
            Directory.CreateDirectory(r.OutDir)
            File.WriteAllText(Path.Combine(r.OutDir, "netlist.log"), String.Join(vbLf, preLogLines) & vbLf, New UTF8Encoding(False))
        End If
        r.PidFile = Path.Combine(tmpRoot, "fake.pid")
        r.ArgvDump = Path.Combine(tmpRoot, "argv_dump.json")
        Dim env As New Dictionary(Of String, String) From {
            {"FAKE_PSTSWP_SCENARIO", scenario}, {"FAKE_PSTSWP_PID_FILE", r.PidFile}, {"FAKE_PSTSWP_ARGV_DUMP", r.ArgvDump}}
        Dim saved = env.Keys.ToDictionary(Function(k) k, Function(k) Environment.GetEnvironmentVariable(k))
        For Each kv In env
            Environment.SetEnvironmentVariable(kv.Key, kv.Value)
        Next
        Dim tmpDirs As New List(Of String)
        Seams.TempCreatedHook = Sub(p) tmpDirs.Add(p)
        Try
            ' popup 情境：假 pstswp 的框是一般的 MessageBox，可能拿到鍵盤焦點。自動駕駛按下之前，它可能被
            ' 自動駕駛以外的東西關掉（遇過連續幾個框都在自動駕駛按之前就關了；推測是框搶到鍵盤焦點，
            ' 被使用者在別的視窗打的 Enter／空白鍵按掉）。這時候自動駕駛根本沒有按鍵，這一輪無法判斷規格，重跑，最多 90 秒。
            ' 判斷依據是按鍵函式的紀錄：自動駕駛只要按過，就照常檢查（按了卻沒記到 notices 仍然是失敗）；
            ' 框一直沒被按會逾時，也照常檢查。所以重跑不會掩蓋任何一種真正的失敗。
            Dim budget = Stopwatch.StartNew()
            Dim attempt = 0
            While True
                attempt += 1
                Dim presses = 0
                Dim inner = Seams.PressHook
                If scenario = "popup" Then
                    Seams.PressHook = Sub(dlg, cid)
                                          Interlocked.Increment(presses)
                                          If inner IsNot Nothing Then inner(dlg, cid) Else dlg.PressCore(cid)
                                      End Sub
                End If
                Try
                    r.Rep = PageTool.NetlistCore(r.Dsn, r.OutDir, Nothing, r.InstallRoot, timeout, False, If(argv0, FakeArgv0()))
                Finally
                    If scenario = "popup" Then Seams.PressHook = inner
                End Try
                Dim dismissedElsewhere = scenario = "popup" AndAlso Not r.Rep.TimedOut AndAlso r.Rep.Dialogs.Count = 0 AndAlso
                                         Volatile.Read(presses) = 0
                If Not dismissedElsewhere Then Exit While
                Say("  note 假 pstswp 的框在自動駕駛按下之前就被別的東西關掉（第 " & attempt.ToString() & " 次），這一輪無法判斷，重跑")
                If budget.Elapsed.TotalSeconds > 90 Then Exit While
            End While
        Finally
            For Each kv In saved
                Environment.SetEnvironmentVariable(kv.Key, kv.Value)
            Next
            Seams.TempCreatedHook = Nothing
        End Try
        r.TmpDir = If(tmpDirs.Count > 0, tmpDirs(tmpDirs.Count - 1), Nothing)
        Return r
    End Function

    Private Function ReadPid(p As String) As Integer
        Return Integer.Parse(File.ReadAllText(p).Trim())
    End Function

    ' 假程式自己寫出 PID 檔：寫檔的那一刻它一定活著、一定是我們的子行程。以此為身分證據，
    ' 之後握著 handle 判斷它結束了沒有，不憑 PID 數字（數字可能已經被別的行程重用）。
    Private Function FakeExited(pidFile As String) As Boolean
        Dim pid = ReadPid(pidFile)
        Return SameProcessExits(pid, New FileInfo(pidFile).LastWriteTimeUtc)
    End Function

    ''' <summary>極簡 JSON 字串陣列解析（fake_pstswp 的 json.dump(sys.argv)）。</summary>
    Public Function ParseJsonStringArray(s As String) As List(Of String)
        Dim out As New List(Of String)
        Dim i = s.IndexOf("["c) + 1
        While i < s.Length
            Dim c = s(i)
            If c = """"c Then
                Dim sb As New StringBuilder()
                i += 1
                While s(i) <> """"c
                    If s(i) = "\"c Then
                        i += 1
                        Select Case s(i)
                            Case "n"c : sb.Append(vbLf)
                            Case "t"c : sb.Append(vbTab)
                            Case "r"c : sb.Append(vbCr)
                            Case "b"c : sb.Append(ChrW(8))
                            Case "f"c : sb.Append(ChrW(12))
                            Case "u"c
                                sb.Append(ChrW(Convert.ToInt32(s.Substring(i + 1, 4), 16)))
                                i += 4
                            Case Else : sb.Append(s(i))
                        End Select
                    Else
                        sb.Append(s(i))
                    End If
                    i += 1
                End While
                out.Add(sb.ToString())
            ElseIf c = "]"c Then
                Exit While
            End If
            i += 1
        End While
        Return out
    End Function

    Sub TestArgvAndSuccess()
        Section("argv 逐項相同 + 成功情境的所有不變量")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("success", d)
            Dim rep = r.Rep
            CheckTrue("success: ok=True", rep.Ok, rep.Errors)
            Check("success: exit_code", CType(0, Integer?), rep.ExitCode)
            Check("success: warnings=160", 160, rep.Warnings)
            CheckTrue("success: 沒有被按掉的對話框", rep.Dialogs.Count = 0)
            CheckTrue("success: 沒有逾時", Not rep.TimedOut)
            CheckTrue("success: 三個 .dat 都在 files 裡",
                      {"pstchip.dat", "pstxnet.dat", "pstxprt.dat"}.All(Function(n) String.Join(" ", rep.Files).Contains(n)))
            CheckTrue("success: 沒有卡住（1 MB stdout 沒有讓它等到 120 秒 timeout）", Not rep.TimedOut AndAlso rep.Seconds < 100, rep.Seconds)
            CheckTrue("success: dsn_untouched", rep.DsnUntouched)
            CheckTrue("success: 來源 DSN md5 真的沒變", Md5(r.Dsn) = r.SrcMd5)

            Dim argv = ParseJsonStringArray(File.ReadAllText(r.ArgvDump, Encoding.UTF8))
            Dim dVal = argv(argv.IndexOf("-d") + 1)
            Check("success: -d 檔名與來源相同", Path.GetFileName(r.Dsn), Path.GetFileName(dVal))
            CheckTrue("success: -d 複本資料夾與來源不同",
                      Path.GetDirectoryName(dVal).ToLowerInvariant() <> Path.GetDirectoryName(r.Dsn).ToLowerInvariant())
            Check("success: -s 後面是空字串", "", argv(argv.IndexOf("-s") + 1))
            Dim expected = New List(Of String) From {
                Path.GetFullPath(FakePstswp), "-pst", "-d", dVal, "-n", Path.GetFullPath(r.OutDir), "-c", rep.Cfg,
                "-v", "3", "-l", "254", "-s", "", "-j", "PCB Footprint", "-hpath", "HPathForCollision"}
            Check("success: argv 與參考指令逐項相同", expected, argv)
            CheckTrue("success: 暫存資料夾事後已刪除", r.TmpDir IsNot Nothing AndAlso Not Directory.Exists(r.TmpDir), r.TmpDir)
            CheckTrue("success: 暫存資料夾名稱以 orcad_page_tool_netlist_ 開頭",
                      r.TmpDir IsNot Nothing AndAlso Path.GetFileName(r.TmpDir).StartsWith("orcad_page_tool_netlist_", StringComparison.Ordinal), r.TmpDir)
            CheckTrue("success: 假程式事後已結束（握 handle 判斷）", FakeExited(r.PidFile))
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestErrorReportingManyErrors()
        Section("超過 10 條 ERROR 時，error_count 正確，而且看得到最後一條（Aborting 總結）")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("abort_many", d)
            Dim rep = r.Rep
            CheckTrue("abort_many: not ok", Not rep.Ok)
            Check("abort_many: error_count", 15, rep.ErrorCount)
            CheckTrue("abort_many: ToString 帶 error count", rep.ToString().Contains("errors=" & rep.ErrorCount.ToString()), rep.ToString())
            Dim lines = rep.Errors.Split(ChrW(10))
            Check("abort_many: errors 共 12 行（10 條 + 摘要行 + 最後一條）", 12, lines.Length)
            CheckTrue("abort_many: 前 10 行都是 ERROR( 開頭的行", lines.Take(10).All(Function(l) l.Contains("ERROR(")))
            CheckTrue("abort_many: 第 11 行是「共 N 條」的摘要", lines(10).Contains("共 " & rep.ErrorCount.ToString() & " 條 ERROR"), lines(10))
            CheckTrue("abort_many: 最後一行是 ORCAP-36018 的中止總結",
                      lines(11).Contains("ORCAP-36018") AndAlso lines(11).Contains("Aborting"), lines(11))
            CheckTrue("abort_many: 來源 DSN md5 沒變", Md5(r.Dsn) = r.SrcMd5)

            Dim out = CaptureOut(Sub() Cli.PrintNetlistResult(rep))
            CheckTrue("PrintNetlistResult: 印出「結果 : 失敗」", out.Contains("結果       : 失敗"), out)
            CheckTrue("PrintNetlistResult: ERROR 是數字 15，不是「有/無」", out.Contains("ERROR      : 15"), out)
            CheckTrue("PrintNetlistResult: 印出來源 DSN 未被改動", out.Contains("來源 DSN") AndAlso out.Contains("未被改動"), out)
            CheckTrue("PrintNetlistResult: 最後一條 ERROR（36018）有被印出來", out.Contains("ORCAP-36018"), out)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestPrintDsnTouchedWarning()
        Section("PrintNetlistResult() 對 DsnUntouched=False 印出明顯的警告")
        Dim rep As New NetlistReport With {.Ok = True, .ExitCode = 0, .ErrorCount = 0, .DsnUntouched = False,
                                           .Pstswp = "x", .Cfg = "y", .OutDir = "z"}
        Dim out = CaptureOut(Sub() Cli.PrintNetlistResult(rep))
        CheckTrue("DsnUntouched=False -> 印出警告記號", out.Contains("⚠"))
        CheckTrue("DsnUntouched=False -> 印出「來源 DSN」", out.Contains("來源 DSN"))
    End Sub

    Sub TestCliNetlistErrorCount()
        Section("netlist 子命令的 CLI 輸出含數字 ERROR 計數與「結果」行")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim dsn = MakeDsn(d, "cli_err.DSN")
            Dim errs As New List(Of String)
            For i = 0 To 6
                errs.Add("ERROR(ORCAP-36002): fake part " & i.ToString())
            Next
            For i = 0 To 6
                errs.Add("ERROR(ORCAP-36022): fake net " & i.ToString())
            Next
            errs.Add("ERROR(ORCAP-36018): Aborting Netlisting... Please correct the above errors and retry.")
            Dim shown = errs.Take(10).ToList()
            shown.Add("…（共 " & errs.Count.ToString() & " 條 ERROR，最後一條：）")
            shown.Add(errs(errs.Count - 1))
            Seams.NetlistFn = Function(ds, o, c, rt) New NetlistReport With {
                .Ok = False, .ExitCode = 1, .ErrorCount = errs.Count, .Errors = String.Join(vbLf, shown),
                .Pstswp = "C:\Fake\tools\bin\pstswp.exe", .Cfg = "C:\Fake\tools\capture\allegro.cfg",
                .OutDir = Path.Combine(d, "allegro"), .DsnUntouched = True, .Seconds = 1.2}
            Dim res = RunMain("netlist", dsn)
            Seams.NetlistFn = Nothing
            Dim out = res.Item2
            Check("CLI netlist: exit 1（pstswp 有跑但判定失敗）", 1, res.Item1)
            CheckTrue("CLI netlist: 印出數字 ERROR 計數", out.Contains("ERROR      : " & errs.Count.ToString()), out)
            CheckTrue("CLI netlist: 印出「結果 : 失敗」", out.Contains("結果       : 失敗"), out)
            CheckTrue("CLI netlist: 印出來源 DSN 未被改動", out.Contains("來源 DSN") AndAlso out.Contains("未被改動"), out)
            CheckTrue("CLI netlist: 最後一條 ERROR（36018）在輸出裡看得到", out.Contains("ORCAP-36018"), out)
            CheckTrue("CLI netlist: 重跑指令以 orcad_page_tool.exe netlist 開頭",
                      out.Contains("重跑：orcad_page_tool.exe netlist """ & dsn & """"), out)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestMd5OsErrorPrelaunch()
        Section("啟動任何行程之前讀來源 DSN 失敗（IOException）-> 包成 BridgeException")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim root = MakeInstall(Path.Combine(d, "install"))
            Dim dsn = MakeDsn(Path.Combine(d, "dsn_dir"), "md5err.DSN")
            Seams.Md5Fn = Function(p)
                              If String.Equals(Path.GetFullPath(p), dsn, StringComparison.OrdinalIgnoreCase) Then
                                  Throw New IOException("simulated read failure（測試注入）")
                              End If
                              Return Md5(p)
                          End Function
            Dim tw As New Tripwires("find_installs", "copy", "run", "connect", "ensure_bridge", "ensure_capture", "install", "kill")
            ExpectThrows(Of BridgeException)("Md5 讀來源 DSN 的 IOException 被包成 BridgeException",
                                             Sub() PageTool.Netlist(dsn, root:=root, verbose:=False))
            Check("行程從未啟動", New List(Of String), tw.Calls)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    Sub TestCliValidation()
        Section("CLI 參數檢查（exit 2，且不會跑到刪頁本體）")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim dsn = MakeDsn(d, "cli.DSN")
            Dim calls = 0
            Seams.PruneImplFn = Function(a)
                                    calls += 1
                                    Throw New TripwireException("不該被呼叫")
                                End Function
            Check("--netlist 缺 --save -> exit 2", 2, RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--netlist").Item1)
            Check("缺 --save 時刪頁本體未被呼叫", 0, calls)
            Check("--netlist 缺 --commit -> exit 2", 2, RunMain("prune", dsn, "--pattern", KeepPattern, "--save", "--netlist").Item1)
            Check("--netlist-dir 缺 --netlist -> exit 2", 2, RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist-dir", d).Item1)
            Check("--netlist-cfg 缺 --netlist -> exit 2", 2,
                  RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist-cfg", Path.Combine(d, "x.cfg")).Item1)
            Dim r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--netlist-cfg", Path.Combine(d, "does_not_exist.cfg"))
            Check("--netlist-cfg 指到不存在的檔案 -> exit 2", 2, r.Item1)
            CheckTrue("參數錯誤印出用法與原因", r.Item3.Contains("usage:") AndAlso r.Item3.Contains("--netlist-cfg 指定的檔案不存在"), r.Item3)
            Check("--save 缺 --commit -> exit 2", 2, RunMain("prune", dsn, "--pattern", KeepPattern, "--save").Item1)
            Check("--project-type 不在 choices -> exit 2", 2, RunMain("prune", dsn, "--pattern", KeepPattern, "--project-type", "maybe").Item1)
            Check("未知選項 -> exit 2", 2, RunMain("prune", dsn, "--pattern", KeepPattern, "--bogus").Item1)
            Check("缺 dsn -> exit 2", 2, RunMain("prune").Item1)
            Check("沒有子命令 -> exit 2", 2, RunMain().Item1)
            Check("以上全部參數錯誤都沒有呼叫刪頁本體", 0, calls)
            Dim h = RunMain("prune", "--help")
            Check("prune --help -> exit 0", 0, h.Item1)
            CheckTrue("prune --help 列出 --netlist-cfg", h.Item2.Contains("--netlist-cfg"), h.Item2)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    Sub TestAbort()
        Section("假 pstswp 中止（log 有 ERROR、exit 1）")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("abort", d)
            Dim rep = r.Rep
            CheckTrue("abort: not ok", Not rep.Ok)
            Check("abort: exit_code", CType(1, Integer?), rep.ExitCode)
            CheckTrue("abort: 錯誤內容帶出 ERROR 行", rep.Errors.Contains("ORCAP-36002"), rep.Errors)
            CheckTrue("abort: 來源 DSN md5 沒變", Md5(r.Dsn) = r.SrcMd5)
            CheckTrue("abort: 暫存資料夾已刪除", r.TmpDir IsNot Nothing AndAlso Not Directory.Exists(r.TmpDir))
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestPopup()
        Section("假 pstswp 跳單鈕通知框（MessageBoxW），被自動駕駛按掉")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("popup", d)
            Dim rep = r.Rep
            CheckTrue("popup: not ok", Not rep.Ok)
            CheckTrue("popup: 框被按掉、沒有卡到逾時（沒按掉就會一直等到 120 秒）", Not rep.TimedOut, rep.Seconds)
            CheckTrue("popup: dialogs 記到框的全文", rep.Dialogs.Count > 0, rep.Dialogs)
            CheckTrue("popup: errors 帶有框的全文", rep.Dialogs.Count > 0 AndAlso rep.Errors.Contains(rep.Dialogs(0)), rep.Errors)
            Check("popup: exit code 是 -1（0xFFFFFFFF 折回有號）", CType(-1, Integer?), rep.ExitCode)
            CheckTrue("popup: 來源 DSN md5 沒變", Md5(r.Dsn) = r.SrcMd5)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestPopupNoticeBeforePress()
        Section("pilot 按下去之後被延遲，dialogs 仍然要記到（先記再按）")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Seams.PressHook = Sub(dlg, cid)
                              dlg.PressCore(cid)
                              Thread.Sleep(1500)
                          End Sub
        Try
            Dim r = RunFakeScenario("popup", d)
            Dim rep = r.Rep
            CheckTrue("popup(slow press): not ok", Not rep.Ok)
            CheckTrue("popup(slow press): dialogs 記到框的全文", rep.Dialogs.Count > 0, rep.Dialogs)
            CheckTrue("popup(slow press): errors 帶有框的全文",
                      rep.Dialogs.Count > 0 AndAlso rep.Errors.Contains(rep.Dialogs(0)), rep.Errors)
        Finally
            Seams.PressHook = Nothing
            RmTree(d)
        End Try
    End Sub

    Sub TestStale()
        Section("輸出資料夾已有舊 .dat，假程式 exit 0 但不寫 -> 判定失敗")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("stale", d, preStale:=True)
            Dim rep = r.Rep
            CheckTrue("stale: not ok", Not rep.Ok)
            Check("stale: exit_code 仍是 0", CType(0, Integer?), rep.ExitCode)
            CheckTrue("stale: 錯誤說明沒有被寫入", rep.Errors.Contains("沒有被寫入"), rep.Errors)
            CheckTrue("stale: 來源 DSN md5 沒變", Md5(r.Dsn) = r.SrcMd5)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestStaleLogPopup()
        Section("舊 netlist.log 還在 + 這次跳單鈕框 -> 診斷是對話框，不是舊 ERROR")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("popup", d, preLogLines:=OldLogLines)
            Dim rep = r.Rep
            CheckTrue("stale_log+popup: not ok", Not rep.Ok)
            Check("stale_log+popup: error_count=0（舊 log 被判定過期，不採計）", 0, rep.ErrorCount)
            Check("stale_log+popup: warnings=0（同上）", 0, rep.Warnings)
            CheckTrue("stale_log+popup: errors 開頭是對話框全文",
                      rep.Dialogs.Count > 0 AndAlso rep.Errors.StartsWith(rep.Dialogs(0), StringComparison.Ordinal), rep.Errors)
            CheckTrue("stale_log+popup: errors 不含舊檔的 ERROR 內容", Not rep.Errors.Contains("ORCAP-99999"), rep.Errors)
            Dim out = CaptureOut(Sub() Cli.PrintNetlistResult(rep))
            CheckTrue("stale_log+popup: CLI 輸出含對話框全文", rep.Dialogs.Count > 0 AndAlso out.Contains(rep.Dialogs(0)), out)
            CheckTrue("stale_log+popup: CLI 輸出不含舊 ERROR 行", Not out.Contains("ORCAP-99999"), out)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestStaleLogSuccess()
        Section("舊 netlist.log 還在 + 這次成功寫出新 log -> 用新的，不用舊的")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim rep = RunFakeScenario("success", d, preLogLines:=OldLogLines).Rep
            CheckTrue("stale_log+success: ok", rep.Ok, rep.Errors)
            Check("stale_log+success: error_count=0", 0, rep.ErrorCount)
            Check("stale_log+success: warnings=160（這次新寫的 log）", 160, rep.Warnings)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestStaleLogAbort()
        Section("舊 netlist.log 還在 + 這次中止並寫出新 log -> 新 log 正常解析")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim rep = RunFakeScenario("abort", d, preLogLines:=OldLogLines).Rep
            CheckTrue("stale_log+abort: not ok", Not rep.Ok)
            Check("stale_log+abort: error_count=2", 2, rep.ErrorCount)
            CheckTrue("stale_log+abort: errors 含這次的 ERROR", rep.Errors.Contains("ORCAP-36002"), rep.Errors)
            CheckTrue("stale_log+abort: errors 不含舊檔內容", Not rep.Errors.Contains("ORCAP-99999"), rep.Errors)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestStaleLogNoWrite()
        Section("假 pstswp 完全沒寫 log（連舊檔都不碰）-> 判定成舊檔，忽略")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim rep = RunFakeScenario("no_log", d, preLogLines:=OldLogLines).Rep
            CheckTrue("stale_log+no_log: not ok", Not rep.Ok)
            Check("stale_log+no_log: error_count=0", 0, rep.ErrorCount)
            Check("stale_log+no_log: warnings=0", 0, rep.Warnings)
            CheckTrue("stale_log+no_log: errors 提到沿用舊檔", rep.Errors.Contains("沿用舊檔"), rep.Errors)
            CheckTrue("stale_log+no_log: errors 不含舊檔的 ERROR 內容", Not rep.Errors.Contains("ORCAP-99999"), rep.Errors)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestStdioTolerant()
        Section("輸出編不進主控台字碼頁時印成 ?，不會當掉；不改 Console.OutputEncoding")
        ' (1) 程式內：Console.Out 換成 cp950 的 StreamWriter，✓／⚠ 會變成 ?
        Dim ms As New MemoryStream()
        Dim w As New StreamWriter(ms, Encoding.GetEncoding(950))
        Dim oldOut = Console.Out
        Dim err As Exception = Nothing
        Console.SetOut(w)
        Try
            Cli.PrintNetlistResult(New NetlistReport With {.Ok = True, .ExitCode = 0, .DsnUntouched = True, .Pstswp = "x", .Cfg = "y", .OutDir = "z"})
            Cli.PrintNetlistResult(New NetlistReport With {.Ok = False, .ExitCode = 1, .DsnUntouched = False, .Errors = "fake failure", .Pstswp = "x", .Cfg = "y", .OutDir = "z"})
            w.Flush()
        Catch ex As Exception
            err = ex
        Finally
            Console.SetOut(oldOut)
        End Try
        CheckTrue("cp950: 沒有拋例外", err Is Nothing, err)
        Dim text = Encoding.GetEncoding(950).GetString(ms.ToArray())
        CheckTrue("cp950: 印出結果 : 成功", text.Contains("結果       : 成功"), text)
        CheckTrue("cp950: 印出結果 : 失敗", text.Contains("結果       : 失敗"), text)
        CheckTrue("cp950: ✓／⚠ 被替換成 ?（沒有整段消失）", text.Contains("未被改動 ?") AndAlso text.Contains(": ? md5"), text)

        ' (2) Cli.Run 前後 Console.OutputEncoding 不變
        Dim before = Console.OutputEncoding.CodePage
        RunMain("netlist", "Z:\does\not\exist.DSN")
        Check("Cli.Run 沒有改 Console.OutputEncoding", before, Console.OutputEncoding.CodePage)

        ' (3) 真的 exe、stdout 被重導向：假安裝的 pstswp.exe 是 hostname.exe 的複本（會立刻以非 0 結束），
        '     結果要印出 ✓ 那一行；exe 不能當掉。
        Dim d = NewTmp("page_tool_vb_stdio_")
        Try
            Dim root = MakeInstall(Path.Combine(d, "install"), pstswp:=False)
            File.Copy(Path.Combine(Environment.SystemDirectory, "hostname.exe"), Path.Combine(root, "tools", "bin", "pstswp.exe"))
            Dim dsn = MakeDsn(Path.Combine(d, "dsn"), "stdio.DSN")
            Dim exe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "orcad_page_tool.exe")
            Dim psi As New ProcessStartInfo(exe, "netlist """ & dsn & """ --root """ & root & """") With {
                .UseShellExecute = False, .RedirectStandardOutput = True, .RedirectStandardError = True, .CreateNoWindow = True}
            Using p = Process.Start(psi)
                Dim so = p.StandardOutput.BaseStream
                Dim outBuf As New MemoryStream()
                Dim errTask = p.StandardError.ReadToEndAsync()
                ' 讀取有時限：exe 卡住、或 stdout 被長壽的子行程繼承時，這裡記 FAIL 並砍掉它，不會讓測試卡死
                Dim outTask = Threading.Tasks.Task.Run(Sub() so.CopyTo(outBuf))
                Dim finished = p.WaitForExit(Patience * 4) AndAlso outTask.Wait(Patience) AndAlso errTask.Wait(Patience)
                If Not finished Then
                    Try
                        p.Kill()
                    Catch ex As Exception
                    End Try
                    p.WaitForExit(5000)
                End If
                CheckTrue("exe 重導向: 期限內結束，stdout／stderr 都讀到 EOF", finished)
                If Not finished Then Return
                Dim errText = errTask.Result
                Check("exe 重導向: exit code 1（pstswp 有跑但判定失敗）", 1, p.ExitCode)
                CheckTrue("exe 重導向: stderr 沒有未預期的例外", Not errText.Contains("Exception") AndAlso Not errText.Contains("未預期"), errText)
                Dim outText = Encoding.Default.GetString(outBuf.ToArray())
                CheckTrue("exe 重導向: 有印出 netlist 結果", outText.Contains("--- netlist ---") AndAlso outText.Contains("ERROR      : 0"), outText)
            End Using
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestTimeout()
        Section("假 pstswp 掛住，逾時只終止那一個 PID")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Try
            Dim r = RunFakeScenario("hang", d, timeout:=3.0)
            Dim rep = r.Rep
            CheckTrue("timeout: timed_out=True", rep.TimedOut)
            CheckTrue("timeout: not ok", Not rep.Ok)
            Check("timeout: exit_code 是 None", CType(Nothing, Integer?), rep.ExitCode)
            CheckTrue("timeout: errors 說明逾時", rep.Errors.Contains("逾時（3 秒）"), rep.Errors)
            ' 下限證明期限有被遵守（沒有提早放棄）；上限只證明是逾時切斷、不是等假程式 60 秒後自己結束
            CheckTrue("timeout: 花費時間 ≥ timeout 預算、而且遠短於假程式自己結束的 60 秒", rep.Seconds >= 2.9 AndAlso rep.Seconds < 45, rep.Seconds)
            CheckTrue("timeout: 該行程已被終止（握 handle 判斷）", FakeExited(r.PidFile))
            CheckTrue("timeout: 來源 DSN md5 沒變", Md5(r.Dsn) = r.SrcMd5)
            CheckTrue("timeout: 暫存資料夾已刪除", r.TmpDir IsNot Nothing AndAlso Not Directory.Exists(r.TmpDir))
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestCtrlC()
        Section("等待迴圈中注入中斷訊號（Ctrl+C），照樣往外拋且清理乾淨")
        Dim d = NewTmp("page_tool_vb_netlist_")
        Dim cts As New CancellationTokenSource()
        Try
            Dim root = MakeInstall(Path.Combine(d, "install"))
            Dim dsn = MakeDsn(Path.Combine(d, "dsn_dir"), "kbint.DSN")
            Dim outDir = Path.Combine(Path.GetDirectoryName(dsn), "allegro")
            Dim pidfile = Path.Combine(d, "fake.pid")
            Environment.SetEnvironmentVariable("FAKE_PSTSWP_SCENARIO", "hang")
            Environment.SetEnvironmentVariable("FAKE_PSTSWP_PID_FILE", pidfile)
            Dim tmpDirs As New List(Of String)
            Seams.TempCreatedHook = Sub(p) tmpDirs.Add(p)
            PageTool.CancelToken = cts.Token
            ' 等假程式寫出 PID 檔（代表確實已經在跑、netlist 已經在等它）再送出中斷
            Dim cancelAt As New Stopwatch()
            Dim watcher As New Thread(Sub()
                                          WaitUntil(Function() File.Exists(pidfile), Patience * 3)
                                          cancelAt.Start()
                                          cts.Cancel()
                                      End Sub)
            watcher.IsBackground = True
            watcher.Start()
            ' netlist 的 timeout 給 600 秒：唯一能讓它早早回來的是中斷
            Dim ex = Catching(Sub() PageTool.NetlistCore(dsn, outDir, Nothing, root, 600.0, False, FakeArgv0()))
            Dim afterCancel = cancelAt.Elapsed.TotalSeconds
            Environment.SetEnvironmentVariable("FAKE_PSTSWP_SCENARIO", Nothing)
            Environment.SetEnvironmentVariable("FAKE_PSTSWP_PID_FILE", Nothing)
            CheckTrue("Ctrl+C: 以 OperationCanceledException 往外傳播", TypeOf ex Is OperationCanceledException, ex)
            CheckTrue("Ctrl+C: 中斷後就結束（沒有等到假程式 60 秒後自己結束、也沒有等 600 秒逾時）", cancelAt.IsRunning AndAlso afterCancel < 45, afterCancel)
            CheckTrue("Ctrl+C: 暫存資料夾已刪除", tmpDirs.Count > 0 AndAlso Not Directory.Exists(tmpDirs(tmpDirs.Count - 1)), tmpDirs)
            If File.Exists(pidfile) Then
                CheckTrue("Ctrl+C: 該行程已被終止（握 handle 判斷）", FakeExited(pidfile))
            Else
                CheckTrue("Ctrl+C: 假程式來得及寫 PID 檔", False)
            End If

            ' CLI：中斷回 130 並印出說明
            PageTool.CancelToken = CancellationToken.None
            Dim dsn2 = MakeDsn(d, "cli_int.DSN")
            Seams.NetlistFn = Function(a, b, c, e)
                                  Throw New OperationCanceledException()
                              End Function
            Dim res = RunMain("netlist", dsn2)
            Check("Ctrl+C: CLI 回 130", 130, res.Item1)
            CheckTrue("Ctrl+C: CLI 印出中斷說明", res.Item2.Contains("中斷。若尚未存檔，磁碟上的設計沒有受影響。"), res.Item2)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- prune 什麼時候才跑 netlist ----

    Private Function FakeRep(dropped As Integer, verified As Boolean, Optional captureExe As String = "",
                             Optional backup As String = "FAKE_backup_20260101_000000.DSN") As PruneReport
        Dim r As New PruneReport With {.Verified = verified, .CaptureExe = captureExe, .Saved = True, .Backup = backup}
        For i = 1 To dropped
            r.Dropped.Add(New Page("SCH", "PAGE" & i.ToString(), 1, 1, False))
        Next
        Return r
    End Function

    Sub TestD8Gate()
        Section("netlist 閘門 -- netlist 只在 rep.Verified 為真時才啟動")
        Dim d = NewTmp("page_tool_vb_d8_")
        Try
            Dim dsn = MakeDsn(d, "d8.DSN")
            Dim nlGuard As Func(Of String, String, String, String, Boolean, NetlistReport) =
                Function(a, b, c, e, v)
                    Throw New TripwireException("沒有頁需要刪除時不該跑 netlist")
                End Function

            ' 1) 沒有頁需要刪除
            Dim calls = 0
            Seams.PruneImplFn = Function(a)
                                    calls += 1
                                    Return FakeRep(0, False)
                                End Function
            Seams.NetlistForPruneFn = nlGuard
            Dim r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist")
            Check("netlist 閘門沒有頁需要刪除: exit 1", 1, r.Item1)
            Check("netlist 閘門沒有頁需要刪除: 刪頁本體呼叫一次", 1, calls)
            CheckTrue("netlist 閘門沒有頁需要刪除: 提到 netlist 子命令", r.Item2.Contains("netlist 子命令"), r.Item2)
            CheckTrue("netlist 閘門沒有頁需要刪除: 印出備份路徑", r.Item2.Contains("備份"))

            ' 2) 有刪頁但重開驗收失敗
            Seams.PruneImplFn = Function(a) FakeRep(1, False)
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist")
            Check("netlist 閘門驗收失敗: exit 1", 1, r.Item1)
            CheckTrue("netlist 閘門驗收失敗: 說明沒有通過驗收", r.Item2.Contains("驗收"), r.Item2)

            ' 3) verified，netlist 成功
            Dim fakeInstall = Path.Combine(d, "install3")
            Dim captureExe = Path.Combine(fakeInstall, "tools", "bin", "Capture.exe")
            Dim nlCalls As New List(Of String())
            Seams.PruneImplFn = Function(a) FakeRep(1, True, captureExe)
            Seams.NetlistForPruneFn = Function(ds, o, c, rt, v)
                                          nlCalls.Add({ds, o, c, rt})
                                          Return New NetlistReport With {.Ok = True, .ExitCode = 0,
                                              .Pstswp = Path.Combine(If(rt, ""), "tools", "bin", "pstswp.exe"),
                                              .Cfg = Path.Combine(If(rt, ""), "tools", "capture", "allegro.cfg"), .OutDir = If(o, "")}
                                      End Function
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist")
            Check("netlist 閘門 verified+ok: exit 0", 0, r.Item1)
            Check("netlist 閘門 verified+ok: netlist 被呼叫一次", 1, nlCalls.Count)
            Check("netlist 閘門 verified+ok: root 正確", fakeInstall, If(nlCalls.Count > 0, nlCalls(0)(3), Nothing))

            ' 4) verified，netlist 失敗
            Seams.NetlistForPruneFn = Function(ds, o, c, rt, v) New NetlistReport With {.Ok = False, .Errors = "假裝失敗", .Pstswp = "x", .Cfg = "y", .OutDir = "z"}
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist")
            Check("netlist 閘門 verified+fail: exit 1", 1, r.Item1)
            CheckTrue("netlist 閘門 verified+fail: 印出錯誤內容", r.Item2.Contains("假裝失敗"), r.Item2)
            CheckTrue("netlist 閘門 verified+fail: 重跑指令用 orcad_page_tool.exe", r.Item2.Contains("重跑：orcad_page_tool.exe netlist"), r.Item2)

            ' 5) 沒加 --netlist
            Seams.NetlistForPruneFn = nlGuard
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save")
            Check("netlist 閘門沒加 --netlist: exit 0（沿用 v1.0.2 公式）", 0, r.Item1)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    Sub TestD8CannotStart()
        Section("netlist 閘門 -- verified=True 但 netlist 沒能啟動（三種情況）")
        Dim d = NewTmp("page_tool_vb_d8_")
        Try
            Dim dsn = MakeDsn(d, "cannot_start.DSN")

            ' (a) 缺 pstswp.exe：透過 CLI，走真正的 Netlist 解析鏈路
            Dim rootA = MakeInstall(Path.Combine(d, "install_a"), pstswp:=False)
            Dim capA = Path.Combine(rootA, "tools", "bin", "Capture.exe")
            Seams.PruneImplFn = Function(a) FakeRep(1, True, capA)
            Dim tw As New Tripwires("find_installs", "copy", "connect", "ensure_bridge", "ensure_capture", "install", "kill", "run")
            Dim r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist")
            Check("netlist 閘門缺 pstswp.exe: 回 1", 1, r.Item1)
            CheckTrue("netlist 閘門缺 pstswp.exe: 錯誤訊息含 pstswp.exe", r.Item2.Contains("pstswp.exe"), r.Item2)
            CheckTrue("netlist 閘門缺 pstswp.exe: 印出備份路徑", r.Item2.Contains("備份"))
            CheckTrue("netlist 閘門缺 pstswp.exe: 印出重跑指令", r.Item2.Contains("重跑"))
            CheckTrue("netlist 閘門缺 pstswp.exe: 印出本次 Capture.exe", r.Item2.Contains("Capture.exe"))
            Check("netlist 閘門缺 pstswp.exe: 沒有啟動任何行程", New List(Of String), tw.Calls)

            ' (b) 缺 cfg：透過模組 Prune()
            Dim rootB = MakeInstall(Path.Combine(d, "install_b"), cfg:=False)
            Dim capB = Path.Combine(rootB, "tools", "bin", "Capture.exe")
            Seams.PruneImplFn = Function(a) FakeRep(1, True, capB)
            Dim rep = PageTool.Prune(dsn, KeepPattern, save:=True, netlist:=True, verbose:=False)
            CheckTrue("netlist 閘門缺 cfg: Prune() 沒有拋例外、正常回傳 rep", rep IsNot Nothing)
            CheckTrue("netlist 閘門缺 cfg: rep.Netlist.Ok=False", rep.Netlist IsNot Nothing AndAlso Not rep.Netlist.Ok)
            CheckTrue("netlist 閘門缺 cfg: 錯誤內容含 cfg 檔", rep.Netlist IsNot Nothing AndAlso rep.Netlist.Errors.Contains("cfg"), If(rep.Netlist Is Nothing, "", rep.Netlist.Errors))
            CheckTrue("netlist 閘門缺 cfg: rep.Saved/Backup 保留", rep.Saved AndAlso rep.Backup.Length > 0)

            ' (c) 建資料夾時 IOException
            Dim rootC = MakeInstall(Path.Combine(d, "install_c"))
            Dim capC = Path.Combine(rootC, "tools", "bin", "Capture.exe")
            Seams.PruneImplFn = Function(a) FakeRep(1, True, capC)
            Seams.CreateDirectoryFn = Sub(p) Throw New IOException("permission denied（測試注入）")
            rep = PageTool.Prune(dsn, KeepPattern, save:=True, netlist:=True, verbose:=False)
            CheckTrue("netlist 閘門 makedirs IOException: rep.Netlist.Ok=False", rep.Netlist IsNot Nothing AndAlso Not rep.Netlist.Ok)
            CheckTrue("netlist 閘門 makedirs IOException: 錯誤內容保留原始訊息",
                      rep.Netlist IsNot Nothing AndAlso rep.Netlist.Errors.Contains("permission denied"), If(rep.Netlist Is Nothing, "", rep.Netlist.Errors))
            Check("netlist 閘門三種情況都沒有啟動任何行程", New List(Of String), tw.Calls)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    Sub TestD4Resolution()
        Section("安裝解析 -- pstswp 所在安裝的解析順序")
        Dim d = NewTmp("page_tool_vb_d4_")
        Try
            Dim explicitRoot = Path.Combine(d, "explicit_root")
            Directory.CreateDirectory(explicitRoot)
            Seams.FindInstallsFn = Function()
                                       Throw New TripwireException("--root 給定時不該呼叫 FindInstalls")
                                   End Function
            Check("安裝解析：--root 優先", explicitRoot, PageTool.ResolveNetlistRoot(explicitRoot))
            Check("安裝解析：--root 結尾的反斜線被去掉（abspath）", explicitRoot, PageTool.ResolveNetlistRoot(explicitRoot & "\"))

            Dim mk = Function(root As String, state As String, running As Boolean) New CaptureInstall(root, root & "\tools\bin\Capture.exe", state, running)
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall) From {mk("C:\FakeA", "none", False), mk("C:\FakeB", "foreign", True)}
            Check("安裝解析：執行中的安裝優先", "C:\FakeB", PageTool.ResolveNetlistRoot(Nothing))
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall) From {mk("C:\FakeA", "ours", False), mk("C:\FakeB", "foreign", False)}
            Check("安裝解析：唯一 ours 優先於唯一有 shim", "C:\FakeA", PageTool.ResolveNetlistRoot(Nothing))
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall) From {mk("C:\FakeA", "foreign", False), mk("C:\FakeB", "none", False)}
            Check("安裝解析：唯一有 shim（沒有 ours 時）", "C:\FakeA", PageTool.ResolveNetlistRoot(Nothing))
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall) From {mk("C:\FakeA", "none", False)}
            Check("安裝解析：唯一的安裝（沒有任何 shim）", "C:\FakeA", PageTool.ResolveNetlistRoot(Nothing))
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall) From {mk("C:\FakeA", "none", False), mk("C:\FakeB", "none", False)}
            Dim e = ExpectThrows(Of BridgeException)("安裝解析：兩套都沒 shim 且沒在執行 -> BridgeException", Sub() PageTool.ResolveNetlistRoot(Nothing))
            If e IsNot Nothing Then
                CheckTrue("安裝解析：錯誤訊息列出兩個 --root 選項",
                          e.Message.Contains("--root ""C:\FakeA""") AndAlso e.Message.Contains("--root ""C:\FakeB"""), e.Message)
            End If
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall)
            ExpectThrows(Of BridgeException)("安裝解析：沒有任何安裝 -> BridgeException", Sub() PageTool.ResolveNetlistRoot(Nothing))

            Dim rootNoPstswp = MakeInstall(Path.Combine(d, "no_pstswp"), pstswp:=False)
            Dim dsn = MakeDsn(Path.Combine(d, "dsn_dir"), "d4.DSN")
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall) From {
                New CaptureInstall(rootNoPstswp, Path.Combine(rootNoPstswp, "tools", "bin", "Capture.exe"), "none", False)}
            Dim tw As New Tripwires("find_installs", "copy", "connect", "ensure_bridge", "ensure_capture", "install", "kill", "run")
            ExpectThrows(Of BridgeException)("安裝解析：缺 pstswp.exe -> BridgeException（行程從未啟動）",
                                             Sub() PageTool.Netlist(dsn, verbose:=False))
            Check("安裝解析：行程從未啟動", New List(Of String), tw.Calls)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    Public Sub RunAll()
        TestArgvAndSuccess()
        TestErrorReportingManyErrors()
        TestPrintDsnTouchedWarning()
        TestCliNetlistErrorCount()
        TestMd5OsErrorPrelaunch()
        TestCliValidation()
        TestAbort()
        TestPopup()
        TestPopupNoticeBeforePress()
        TestStale()
        TestStaleLogPopup()
        TestStaleLogSuccess()
        TestStaleLogAbort()
        TestStaleLogNoWrite()
        TestStdioTolerant()
        TestTimeout()
        TestCtrlC()
        TestD8Gate()
        TestD8CannotStart()
        TestD4Resolution()
    End Sub

End Module
