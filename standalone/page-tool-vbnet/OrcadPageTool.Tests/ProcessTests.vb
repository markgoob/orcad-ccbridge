Option Strict On
Option Explicit On

Imports System.IO
Imports System.IO.Pipes
Imports System.Text
Imports System.Threading
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>Capture 啟動不繼承 handle，以及 pstswp 啟動（引號、期限、暫存資料夾、工作目錄）。</summary>
Public Module ProcessTests

    Private Function B64(s As String) As String
        Return Encoding.UTF8.GetString(Convert.FromBase64String(s))
    End Function

    Sub TestList2CmdLineVectors()
        Section("[命令列] 命令列引號與 Python subprocess.list2cmdline 逐字相同（預期值由 Python 產生）")
        Dim n = 0
        Dim bad As New List(Of String)
        For Each line In File.ReadAllLines(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "testdata", "cmdline_vectors.tsv"))
            If line.Length = 0 Then Continue For
            Dim f = line.Split(ControlChars.Tab)
            Dim count = Integer.Parse(f(0))
            Dim want = B64(f(1))
            Dim args As New List(Of String)
            For i = 0 To count - 1
                args.Add(B64(f(2 + i)))
            Next
            Dim got = Py.List2CmdLine(args)
            n += 1
            If got <> want Then bad.Add("[" & String.Join("|", args) & "] -> " & got & "  (Python " & want & ")")
        Next
        CheckTrue("向量數量 >= 15", n >= 15, n)
        Check("list2cmdline 全部相同（結尾反斜線、磁碟根目錄、空白、空字串、中文）", New List(Of String), bad)
    End Sub

    Sub TestAbspath()
        Section("[路徑] 路徑先去掉結尾分隔符號（等同 os.path.abspath）")
        Check("C:\x\ -> C:\x", "C:\x", Py.Abspath("C:\x\"))
        Check("C:\x\\\ -> C:\x", "C:\x", Py.Abspath("C:\x\\\"))
        Check("C:/x/y/ -> C:\x\y", "C:\x\y", Py.Abspath("C:/x/y/"))
        Check("C:\ 保持 C:\", "C:\", Py.Abspath("C:\"))
        Check("D:\a\.\b\..\c -> D:\a\c", "D:\a\c", Py.Abspath("D:\a\.\b\..\c"))
        Check("空字串 -> 目前資料夾", Directory.GetCurrentDirectory().TrimEnd("\"c), Py.Abspath(""))
        Check("normcase", "c:\x\y", Py.Normcase("C:/X/y"))
        Check("splitext root: a.DSN", "D:\a", Py.SplitextRoot("D:\a.DSN"))
        Check("splitext root: .cshrc 不算副檔名", "D:\x\.cshrc", Py.SplitextRoot("D:\x\.cshrc"))
        Check("splitext root: 資料夾名稱有點", "D:\a.b\c", Py.SplitextRoot("D:\a.b\c"))
        Check("repr", "'^KEEP_[0-9]+.*'", Py.Repr("^KEEP_[0-9]+.*"))
        Check("repr 含單引號", """it's""", Py.Repr("it's"))
        Check("repr 反斜線與換行", "'a\\b\n'", Py.Repr("a\b" & vbLf))
        Check("repr 中文照原樣", "['頁一', 'T01']", Py.ReprList({"頁一", "T01"}))
        Check("Fixed .1f 四捨六入五成雙", "0.2", Py.Fixed(0.25, 1))
        Check("Fixed .0f", "600", Py.Fixed(600.0, 0))
        Check("splitlines", New List(Of String) From {"a", "b", "", "c"}, Py.SplitLines("a" & vbCrLf & "b" & vbLf & vbLf & "c" & vbLf))
        Check("split()", New List(Of String) From {"TCP", "127.0.0.1:9925", "LISTENING"}, Py.SplitWs("  TCP" & vbTab & "127.0.0.1:9925   LISTENING " & vbCrLf))
        Check("Signed32(0xFFFFFFFF) = -1", -1, PageTool.Signed32(&HFFFFFFFFUI))
        Check("Signed32(3) = 3", 3, PageTool.Signed32(3UI))
    End Sub

    ''' <summary>
    ''' 反證：可繼承的 pipe 寫入端存在時，用 LaunchCapture 啟動一個長壽的程式，關掉我方的寫入端後，
    ''' 讀取端要立刻拿到 EOF（子行程沒有繼承）。對照組用 Process.Start（UseShellExecute=False，會繼承）
    ''' 證明這個測試抓得到繼承：對照組拿不到 EOF，逾時後由測試砍掉它。
    ''' </summary>
    Sub TestD3NoHandleInheritance()
        Section("[Capture 啟動] 啟動 Capture 不繼承 handle（反證＋對照組）")
        Dim ping = Path.Combine(Environment.SystemDirectory, "PING.EXE")

        ' 在背景讀一次：回傳一個「讀到 EOF 了嗎」的 Task。讀取一直擋著，代表還有人握著寫入端。
        Dim startRead = Function(server As AnonymousPipeServerStream) As Tasks.Task(Of Boolean)
                            Return Tasks.Task.Factory.StartNew(
                                Function()
                                    Try
                                        Dim buf(15) As Byte
                                        Return server.Read(buf, 0, buf.Length) = 0
                                    Catch ex As Exception
                                        Return True
                                    End Try
                                End Function, Tasks.TaskCreationOptions.LongRunning)
                        End Function

        ' 受測組：LaunchCapture（CreateProcess，bInheritHandles=FALSE，工作目錄＝執行檔所在資料夾）。
        ' 子行程活 10 分鐘，遠長於觀察期；判斷依據是「子行程還活著的時候就讀到 EOF」，不是讀得多快。
        Using server As New AnonymousPipeServerStream(PipeDirection.In, HandleInheritability.Inheritable)
            Dim pidTest = PageTool.LaunchCapture(ping, "-n 600 127.0.0.1")
            Dim launchedAt = DateTime.UtcNow
            Dim child = OpenKillable(pidTest, launchedAt)      ' 以建立時間驗明正身後握住 handle
            CheckTrue("LaunchCapture：拿得到剛啟動的子行程（握 handle）", child IsNot Nothing)
            server.DisposeLocalCopyOfClientHandle()
            Dim readTask = startRead(server)
            Dim eof = readTask.Wait(Patience) AndAlso readTask.Result
            CheckTrue("LaunchCapture：關掉我方寫入端後讀到 EOF（子行程沒有握住 pipe）", eof)
            CheckTrue("LaunchCapture：讀到 EOF 時長壽的子行程仍在執行（EOF 不是因為它結束）",
                      child IsNot Nothing AndAlso Not child.HasExited)
            KillQuietly(child)
        End Using

        ' 對照組：Process.Start（UseShellExecute=False 一律 bInheritHandles=TRUE）。
        ' 觀察窗 3 秒內子行程一定還活著（它活 10 分鐘，事後再確認一次）；它握著寫入端，讀取不可能結束。
        Using server As New AnonymousPipeServerStream(PipeDirection.In, HandleInheritability.Inheritable)
            Dim psi As New ProcessStartInfo(ping, "-n 600 127.0.0.1") With {.UseShellExecute = False, .CreateNoWindow = True}
            Dim ctl = Process.Start(psi)
            server.DisposeLocalCopyOfClientHandle()
            Dim readTask = startRead(server)
            Dim endedEarly = readTask.Wait(3000)
            Dim ctlAlive = Not ctl.HasExited
            CheckTrue("對照組：子行程活著的整個觀察窗裡都拿不到 EOF（它繼承了寫入端；證明測試抓得到繼承）",
                      Not endedEarly AndAlso ctlAlive, If(ctlAlive, "EOF", "對照組子行程提早結束"))
            KillQuietly(ctl)
            CheckTrue("對照組：砍掉之後才拿到 EOF", readTask.Wait(Patience) AndAlso readTask.Result)
        End Using

        ' 工作目錄＝執行檔所在資料夾：用 python 寫出 cwd，輪詢到檔案內容完整為止
        Dim d = NewTmp("page_tool_vb_d3_")
        Try
            Dim dump = Path.Combine(d, "cwd.txt")
            Dim want = Path.GetDirectoryName(BasePython).ToLowerInvariant()
            PageTool.LaunchCapture(BasePython, "-c ""import os;open(r'" & dump & ".part','w').write(os.getcwd());os.replace(r'" & dump & ".part',r'" & dump & "')""")
            ' LaunchCapture 用執行檔所在資料夾當工作目錄；這裡改用 python 所在資料夾驗證規則本身
            Dim got = ""
            WaitUntil(Function()
                          Try
                              If File.Exists(dump) Then got = File.ReadAllText(dump).ToLowerInvariant()
                          Catch ex As IOException
                          End Try
                          Return got = want
                      End Function)
            Check("工作目錄＝執行檔所在資料夾", want, If(got = "", "(沒有寫出)", got))
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestGrandchildHoldsStdout()
        Section("[pstswp 啟動] 假 pstswp 產生一個握住 stdout 的孫行程，netlist 不會卡住")
        Dim d = NewTmp("page_tool_vb_d116_")
        Dim gpidFile = Path.Combine(d, "grandchild.pid")
        ' 孫行程活 10 分鐘，遠長於 netlist 的 120 秒 timeout：netlist 要是在等它，就一定會逾時。
        Dim code = "import subprocess,sys,os;" &
                   "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(600)'],stdout=1,stderr=2,stdin=subprocess.DEVNULL);" &
                   "open(r'" & gpidFile & "','w').write(str(p.pid));" &
                   "sys.stdout.write('parent done');sys.stdout.flush();sys.exit(0)"
        Dim grandchild As Process = Nothing
        Try
            Dim r = NetlistTests.RunFakeScenario("grandchild", d, timeout:=120.0,
                                                 argv0:=New List(Of String) From {BasePython, "-c", code})
            CheckTrue("孫行程確實啟動了", File.Exists(gpidFile))
            If File.Exists(gpidFile) Then
                ' 父行程在孫行程建立之後才寫 PID 檔：以寫檔時間驗明正身再握住 handle
                grandchild = OpenKillable(Integer.Parse(File.ReadAllText(gpidFile).Trim()), New FileInfo(gpidFile).LastWriteTimeUtc)
            End If
            CheckTrue("netlist 返回時孫行程仍然活著、握著 stdout（所以 netlist 沒有等它）",
                      grandchild IsNot Nothing AndAlso Not grandchild.HasExited)
            CheckTrue("沒有被當成逾時（沒有卡在孫行程握著的 stdout 上）", Not r.Rep.TimedOut, r.Rep.Seconds)
            Check("父行程的 exit code 照常取得", CType(0, Integer?), r.Rep.ExitCode)
            KillQuietly(grandchild)
            grandchild = Nothing
            ' 孫行程握著暫存資料夾裡的 stdout 檔，清理可能留下殘骸；砍掉之後由測試收掉
            If r.TmpDir IsNot Nothing Then
                WaitUntil(Function()
                              RmTree(r.TmpDir)
                              Return Not Directory.Exists(r.TmpDir)
                          End Function)
            End If
        Finally
            KillQuietly(grandchild)
            RmTree(d)
        End Try
    End Sub

    Sub TestTempDirMustBeNew()
        Section("[pstswp 啟動] 暫存資料夾名稱隨機，已經存在就視為失敗（不沿用別人先建好的資料夾）")
        Dim d = NewTmp("page_tool_vb_d116_")
        Dim fixedName = "vbtest" & Path.GetRandomFileName().Replace(".", "")
        Dim squat = Path.Combine(Path.GetTempPath(), "orcad_page_tool_netlist_" & fixedName)
        Try
            Directory.CreateDirectory(squat)
            File.WriteAllText(Path.Combine(squat, "planted.txt"), "planted")
            Dim root = MakeInstall(Path.Combine(d, "install"))
            Dim dsn = MakeDsn(Path.Combine(d, "dsn"), "t.DSN")
            Seams.TempNameFn = Function() fixedName
            Dim tw As New Tripwires("find_installs", "copy", "run", "connect", "ensure_bridge", "ensure_capture", "install", "kill")
            Dim e = ExpectThrows(Of BridgeException)("名稱已存在 -> BridgeException", Sub() PageTool.Netlist(dsn, root:=root, verbose:=False))
            If e IsNot Nothing Then CheckTrue("訊息說明無法建立暫存資料夾", e.Message.StartsWith("無法建立暫存資料夾", StringComparison.Ordinal), e.Message)
            Check("沒有啟動任何行程", New List(Of String), tw.Calls)
            Check("被佔用的資料夾內容原封不動", New List(Of String) From {"planted.txt"}, Listing(squat))
            Seams.Reset()

            ' 兩次呼叫得到不同的名字
            Dim names As New List(Of String)
            Seams.TempCreatedHook = Sub(p) names.Add(p)
            Seams.LaunchHook = Sub(exe) Throw New TripwireException("stop here")
            PageTool.NetlistCore(dsn, Nothing, Nothing, root, 5.0, False, Nothing)
            PageTool.NetlistCore(dsn, Nothing, Nothing, root, 5.0, False, Nothing)
            CheckTrue("兩次的暫存資料夾名稱不同", names.Count = 2 AndAlso names(0) <> names(1), names)
            CheckTrue("啟動失敗後暫存資料夾仍被刪除", names.All(Function(p) Not Directory.Exists(p)), names)
        Finally
            Seams.Reset()
            RmTree(squat)
            RmTree(d)
        End Try
    End Sub

    Sub TestWorkingDirIsTemp()
        Section("[pstswp 啟動] pstswp 的工作目錄＝暫存資料夾")
        Dim d = NewTmp("page_tool_vb_d116_")
        Dim dump = Path.Combine(d, "cwd.txt")
        Try
            Dim code = "import os,sys;open(r'" & dump & "','w').write(os.getcwd());sys.exit(5)"
            Dim r = NetlistTests.RunFakeScenario("cwd", d, argv0:=New List(Of String) From {BasePython, "-c", code})
            CheckTrue("子行程寫出了 cwd", File.Exists(dump))
            Check("cwd = 本次的暫存資料夾", If(r.TmpDir, "?").ToLowerInvariant(), If(File.Exists(dump), File.ReadAllText(dump).ToLowerInvariant(), ""))
            Check("exit code 照常取得", CType(5, Integer?), r.Rep.ExitCode)
        Finally
            RmTree(d)
        End Try
    End Sub

    Sub TestProcessRef()
        Section("[ProcessRef] 持有 handle 的行程參照：活著／結束的判斷")
        Dim p = StartLongLived()           ' p 握著 handle，PID 在整個測試裡不會被重用
        Using r = ProcessRef.Open(p.Id)
            CheckTrue("活著時 HasExited=False", Not r.HasExited)
            p.Kill()
            CheckTrue("結束後 HasExited=True（handle 仍持有；輪詢到期限）", WaitUntil(Function() r.HasExited))
        End Using
        KillQuietly(p)
        Using r = ProcessRef.Open(0)
            CheckTrue("開不了的 PID 視為已結束", r.HasExited)
        End Using
    End Sub

    Public Sub RunAll()
        TestList2CmdLineVectors()
        TestAbspath()
        TestProcessRef()
        TestD3NoHandleInheritance()
        TestGrandchildHoldsStdout()
        TestTempDirMustBeNew()
        TestWorkingDirIsTemp()
    End Sub

End Module
