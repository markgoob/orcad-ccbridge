Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' prune --root（1.2.0）的離線測試：驗收情境 (a)～(j) 與固定訊息的實際輸出。
''' 全部經由注入點：假的 Cadence 樹與假的 INSTALL_DIR 都在暫存資料夾裡；「Capture」是活著的 ping 行程，
''' 行程清單、執行檔路徑、bridge 持有者與 Tcl 回應都由注入點提供。不啟動真的 Capture.exe／pstswp.exe，
''' 不開 socket，不碰 C:\Cadence、D:\Cadence 與真正的 %LOCALAPPDATA%\OrcadPageTool。
''' </summary>
Public Module RootTests

    Private Const US As Char = ChrW(&H1F)

    Private Function PageLine(name As String, parts As Integer, keep As Boolean) As String
        Return "SCH" & US & name & US & parts.ToString() & US & "5" & US & If(keep, "1", "0")
    End Function

    Private Function ShimOf(root As String) As String
        Return Path.Combine(root, PageTool.ShimRel)
    End Function

    Private Function StrictShimBytes() As Byte()
        Return New UTF8Encoding(False).GetBytes(PageTool.ShimBody(PageTool.InstalledTcl))
    End Function

    Private Function Backups(dsn As String) As String()
        Return Directory.GetFiles(Path.GetDirectoryName(dsn), "*_backup_*.DSN")
    End Function

    Private Function CaptureExeOf(root As String) As String
        Return Path.Combine(root, "tools", "bin", "Capture.exe")
    End Function

    Private Function MakeJunction(link As String, target As String) As Boolean
        Dim psi As New ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                                        "/c mklink /J """ & link & """ """ & target & """") With {
            .UseShellExecute = False, .CreateNoWindow = True, .RedirectStandardOutput = True, .RedirectStandardError = True}
        Using p = Process.Start(psi)
            p.StandardOutput.ReadToEnd()
            If Not p.WaitForExit(Patience * 2) Then Return False
            Return p.ExitCode = 0 AndAlso (File.GetAttributes(link) And FileAttributes.ReparsePoint) = FileAttributes.ReparsePoint
        End Using
    End Function

    ''' <summary>
    ''' 假的多套 Cadence 環境。RootA 是 --root 指定的那一套（SPB_17.2），RootB 是另一套（SPB_17.4）。
    ''' </summary>
    Private Class RootEnv
        Implements IDisposable

        Public ReadOnly Tmp As String = NewTmp("page_tool_vb_root_")
        Public ReadOnly Cadence As String
        Public ReadOnly InstallDir As String
        Public ReadOnly RootA As String
        Public ReadOnly RootB As String
        Public ReadOnly Dsn As String
        Public ReadOnly Procs As New List(Of Process)
        Public ReadOnly Exes As New Dictionary(Of Integer, String)
        Public ReadOnly Running As New List(Of Integer)
        Public Owner As Integer
        Public ExtraAlive As Boolean
        Public ReadOnly Launches As New List(Of String)
        Public ReadOnly Kills As New List(Of Integer)
        ''' <summary>溫和關閉（CloseCapture）的 PID。</summary>
        Public ReadOnly Closes As New List(Of Integer)
        Public ReadOnly Scripts As New List(Of String)
        Public ReadOnly Trips As New List(Of String)
        ''' <summary>啟動後 bridge 的持有者（參數是新 Capture 的 PID）；預設就是它自己。</summary>
        Public OnLaunch As Func(Of Integer, Integer)
        Public OnKill As Action(Of Integer)
        ''' <summary>每個送到假 bridge 的 Tcl 記錄之後呼叫。</summary>
        Public OnScript As Action(Of String)

        ''' <summary>
        ''' 改用候選行程清單（CaptureCandidatesFn）：Running 裡的行程以本工作階段、登記的路徑列出，再加上 extra。
        ''' --root 的 RootCapturePids 與 1.1.0 的 CapturePids 都從這裡篩。
        ''' </summary>
        Public Sub UseCandidates(ParamArray extra As CaptureCandidate())
            Seams.CapturePidsFn = Nothing
            Seams.CaptureCandidatesFn = Function()
                                            Dim out As New List(Of CaptureCandidate)
                                            SyncLock Running
                                                For Each p In Running
                                                    out.Add(New CaptureCandidate(p, PageTool.OwnSessionId, Exes(p)))
                                                Next
                                            End SyncLock
                                            out.AddRange(extra)
                                            Return out
                                        End Function
        End Sub
        ''' <summary>scan 的頁面：all＝整份都是保留頁、none＝一頁都沒比中、finaldiff＝重開後內容不同。</summary>
        Public Mode As String = "normal"
        Private _pruned As Boolean
        Private _killed As Boolean

        Public Sub New(Optional tripFindInstalls As Boolean = True)
            Cadence = Path.Combine(Tmp, "Cadence")
            InstallDir = Path.Combine(Tmp, "LocalAppData", "OrcadPageTool")
            RootA = MakeInstall(Path.Combine(Cadence, "SPB_17.2"), autoload:=True)
            RootB = MakeInstall(Path.Combine(Cadence, "SPB_17.4"), autoload:=True)
            Dsn = MakeDsn(Path.Combine(Tmp, "dsn"), "root.DSN", 4096)
            Seams.InstallDirOverride = InstallDir
            Seams.InstallPatterns = {Path.Combine(Cadence, "*")}
            If tripFindInstalls Then
                ' --root 的流程不看自動探索的清單
                Seams.FindInstallsFn = Function() Trip(Of List(Of CaptureInstall))("find_installs")
            End If
            Seams.CapturePidsFn = Function()
                                      SyncLock Running
                                          Return New List(Of Integer)(Running)
                                      End SyncLock
                                  End Function
            Seams.ProcessExeFn = Function(pid)
                                     SyncLock Running
                                         Dim e As String = Nothing
                                         Return If(Exes.TryGetValue(pid, e), e, "")
                                     End SyncLock
                                 End Function
            Seams.BridgePidFn = Function() Owner
            Seams.BridgeAliveFn = Function(t) Owner <> 0 OrElse ExtraAlive
            Seams.LaunchHook = Sub(exe)
                                   If Not exe.EndsWith("Capture.exe", StringComparison.OrdinalIgnoreCase) Then
                                       Trip(Of Object)("launch " & exe)
                                   End If
                               End Sub
            Seams.LaunchCaptureFn = Function(exe)
                                        Launches.Add(exe)
                                        Dim pid = AddProc(exe)
                                        Owner = If(OnLaunch Is Nothing, pid, OnLaunch(pid))
                                        Return pid
                                    End Function
            Seams.KillCaptureFn = Function(pid, t)
                                      Kills.Add(pid)
                                      SyncLock Running
                                          Running.Remove(pid)
                                      End SyncLock
                                      If Owner = pid Then Owner = 0
                                      _killed = True
                                      If OnKill IsNot Nothing Then OnKill(pid)
                                      Return True
                                  End Function
            Seams.CloseCaptureFn = Function(pid, pl, t)
                                       Closes.Add(pid)
                                       SyncLock Running
                                           Running.Remove(pid)
                                       End SyncLock
                                       If Owner = pid Then Owner = 0
                                       Return True
                                   End Function
            Seams.ConnectFn = Function(h, p, t) Trip(Of Net.Sockets.Socket)("socket.connect")
            Seams.RunHelperFn = Function(psi) Trip(Of String)("run_helper " & psi.FileName)
            Dim fwd = Dsn.Replace("\", "/")
            Seams.TclFn = Function(s, t)
                              SyncLock Scripts
                                  Scripts.Add(s.Substring(0, Math.Min(40, s.Length)))
                              End SyncLock
                              If OnScript IsNot Nothing Then OnScript(s)
                              If s.StartsWith("::pp::whichdesign", StringComparison.Ordinal) Then Return fwd
                              If s.StartsWith("::pp::scan", StringComparison.Ordinal) Then Return ScanReply()
                              If s.StartsWith("::pp::prune", StringComparison.Ordinal) Then
                                  _pruned = True
                                  Return "1" & US & "0" & US
                              End If
                              If s.StartsWith("::pp::save", StringComparison.Ordinal) Then
                                  File.AppendAllText(Dsn, "saved")
                                  Return "1" & US & "1"
                              End If
                              Return ""
                          End Function
        End Sub

        Private Function ScanReply() As String
            Select Case Mode
                Case "all"
                    Return PageLine("KEEP_01", 3, True) & vbLf & PageLine("KEEP_02", 4, True)
                Case "none"
                    Return PageLine("MAIN", 3, False) & vbLf & PageLine("POWER", 4, False)
            End Select
            Dim keepParts = If(Mode = "finaldiff" AndAlso _killed, 9, 3)
            Dim keep = PageLine("KEEP_01", keepParts, True)
            If _pruned Then Return keep
            Return keep & vbLf & PageLine("DROP_ME", 1, False)
        End Function

        Public Function Trip(Of TR)(label As String) As TR
            SyncLock Trips
                Trips.Add(label)
            End SyncLock
            Throw New TripwireException("tripwire: " & label & " 不該被呼叫")
        End Function

        ''' <summary>啟動一個活著的 ping 當成「Capture」，登記它的執行檔路徑並放進行程清單。</summary>
        Public Function AddProc(exe As String, Optional running As Boolean = True) As Integer
            Dim p = StartLongLived()
            Procs.Add(p)
            SyncLock Me.Running
                Exes(p.Id) = exe
                If running Then Me.Running.Add(p.Id)
            End SyncLock
            Return p.Id
        End Function

        Public Function AddRunning(root As String, Optional own As Boolean = False) As Integer
            Dim pid = AddProc(CaptureExeOf(root))
            If own Then Owner = pid
            Return pid
        End Function

        Public Sub WriteShim(root As String, bytes As Byte())
            File.WriteAllBytes(ShimOf(root), bytes)
        End Sub

        Public ReadOnly Property SentDelete As Boolean
            Get
                SyncLock Scripts
                    Return Scripts.Any(Function(s) s.StartsWith("::pp::prune", StringComparison.Ordinal))
                End SyncLock
            End Get
        End Property

        Public Sub Dispose() Implements IDisposable.Dispose
            Seams.Reset()
            For Each p In Procs
                KillQuietly(p)
            Next
            RmTree(Tmp)
        End Sub
    End Class

    ' ---- (a) ----

    Sub Root_A_InstallsOnlyIntoRoot()
        Section("[--root (a)] 多套安裝、另一套有本工具 shim、ROOT 沒有：只裝到 ROOT，啟動 ROOT 的 Capture.exe")
        For Each mode In {"dry", "commit"}
            Using env As New RootEnv()
                env.WriteShim(env.RootB, StrictShimBytes())
                Dim bBefore = File.ReadAllBytes(ShimOf(env.RootB))
                Dim res = If(mode = "dry",
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA))
                Check(mode & ": exit 0", 0, res.Item1)
                CheckTrue(mode & ": ROOT 的 shim 已寫入，位元組 = ShimBody(InstalledTcl)",
                          File.Exists(ShimOf(env.RootA)) AndAlso File.ReadAllBytes(ShimOf(env.RootA)).SequenceEqual(StrictShimBytes()))
                CheckTrue(mode & ": 另一套的 shim 原封不動", File.ReadAllBytes(ShimOf(env.RootB)).SequenceEqual(bBefore))
                CheckTrue(mode & ": 啟動的都是 ROOT 的 Capture.exe",
                          env.Launches.Count > 0 AndAlso env.Launches.All(Function(x) x = CaptureExeOf(env.RootA)), env.Launches)
                Check(mode & ": 啟動次數（commit --save 含重開）", If(mode = "dry", 1, 2), env.Launches.Count)
                CheckTrue(mode & ": 印出啟動 ROOT 的 Capture", res.Item2.Contains("啟動 Capture：" & CaptureExeOf(env.RootA)), res.Item2)
                Check(mode & ": 沒有用到自動探索（FindInstalls）", New List(Of String), env.Trips)
                If mode = "commit" Then
                    CheckTrue("commit: 本次使用的 Capture.exe 是 ROOT 的", res.Item2.Contains("本次使用的 Capture.exe：" & CaptureExeOf(env.RootA)), res.Item2)
                    CheckTrue("commit: 最終驗收 PASS", res.Item2.Contains("最終驗收 PASS"), res.Item2)
                Else
                    CheckTrue("dry: 列出保留與刪除的頁", res.Item2.Contains("  + KEEP_01") AndAlso res.Item2.Contains("  - DROP_ME"), res.Item2)
                End If
            End Using
        Next

        ' DLL：Install 只被呼叫一次，而且只對 ROOT
        Using env As New RootEnv()
            env.WriteShim(env.RootB, StrictShimBytes())
            Dim installs As New List(Of String)
            Seams.InstallFn = Function(r, f, q)
                                  installs.Add(r & "|" & f.ToString() & "|" & q.ToString())
                                  env.WriteShim(r, StrictShimBytes())      ' 啟動前要求 ROOT 的 shim 是本工具的
                                  Return r
                              End Function
            Dim pages = PageTool.Scan(env.Dsn, KeepPattern, True, "cancel", True, env.RootA & "\")
            Check("DLL Scan：Install 只對 ROOT（正規化後）呼叫一次", New List(Of String) From {env.RootA & "|False|True"}, installs)
            Check("DLL Scan：讀到兩頁", 2, pages.Count)
            Check("DLL Scan：啟動 ROOT 的 Capture.exe", New List(Of String) From {CaptureExeOf(env.RootA)}, env.Launches)
        End Using
    End Sub

    ' ---- (b) 與多個 Capture ----

    Sub Root_B_RunningCaptureOfOtherInstall()
        Section("[--root (b)] 有 Capture 在跑但屬於別套：結束碼 2，不安裝、不啟動、不留備份")
        For Each mode In {"dry", "commit"}
            For Each which In {"other-only", "mixed"}
                Using env As New RootEnv()
                    If which = "mixed" Then env.AddRunning(env.RootA)
                    Dim bPid = env.AddRunning(env.RootB, own:=True)
                    Dim aBefore = Listing(env.RootA)
                    Dim res = If(mode = "dry",
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA))
                    Dim tag = mode & "/" & which
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息說明不屬於 ROOT，並列出兩邊的路徑",
                              res.Item2.Contains("不屬於 --root 指定的安裝") AndAlso res.Item2.Contains(env.RootA) AndAlso
                              res.Item2.Contains(CaptureExeOf(env.RootB)), res.Item2)
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                    Check(tag & ": ROOT 沒有被動到（沒有安裝 shim）", aBefore, Listing(env.RootA))
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                    Check(tag & ": 沒有留下備份", 0, Backups(env.Dsn).Length)
                    CheckTrue(tag & ": 沒有建立 INSTALL_DIR", Not Directory.Exists(env.InstallDir))
                    CheckTrue(tag & ": 不印重跑指令", Not res.Item2.Contains("重跑："), res.Item2)
                End Using
            Next
        Next

        ' 取不到執行中 Capture 的執行檔路徑：同樣拒絕，不退回自動選版
        Using env As New RootEnv()
            Dim pid = env.AddRunning(env.RootA, own:=True)
            env.Exes(pid) = ""
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("取不到 exe：exit 2", 2, res.Item1)
            CheckTrue("取不到 exe：訊息說明", res.Item2.Contains("取不到執行中 Capture"), res.Item2)
            Check("取不到 exe：沒有送出任何 Tcl", New List(Of String), env.Scripts)
        End Using
    End Sub

    ' ---- (c) ----

    Sub Root_C_AttachRunningRootCapture()
        Section("[--root (c)] 執行中的 Capture 正是 ROOT（而且 ROOT 有本工具的 shim）：接上它，不安裝、不啟動")
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            Dim aPid = env.AddRunning(env.RootA, own:=True)
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("dry: exit 0", 0, res.Item1)
            Check("dry: 沒有啟動", New List(Of String), env.Launches)
            CheckTrue("dry: 有掃描", env.Scripts.Any(Function(s) s.StartsWith("::pp::scan", StringComparison.Ordinal)), env.Scripts)
        End Using
        Using env As New RootEnv()
            ' 多個 Capture 都屬於 ROOT：照 1.1.0，bridge 持有者就是目標
            env.WriteShim(env.RootA, StrictShimBytes())
            env.AddRunning(env.RootA)
            Dim owner = env.AddRunning(env.RootA, own:=True)
            Dim pages = PageTool.Scan(env.Dsn, KeepPattern, True, "cancel", True, env.RootA)
            Check("兩個 ROOT 的 Capture：接上 bridge 持有者，沒有啟動", New List(Of String), env.Launches)
            Check("兩個 ROOT 的 Capture：讀到兩頁", 2, pages.Count)
        End Using
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            Dim aPid = env.AddRunning(env.RootA, own:=True)
            Dim rep = PageTool.Prune(env.Dsn, KeepPattern, True, True, "schematic", False, True, False, Nothing, Nothing, env.RootA)
            CheckTrue("commit: 最終驗收通過", rep.Verified)
            Check("commit: 第一次接上的是執行中的 ROOT Capture（沒有啟動）；重開才啟動 ROOT 的 Capture.exe",
                  New List(Of String) From {CaptureExeOf(env.RootA)}, env.Launches)
            Check("commit: 只溫和關掉自己接上的那一個", New List(Of Integer) From {aPid}, env.Closes)
            Check("commit: 接上的 Capture 不用會強制的 KillCapture", New List(Of Integer), env.Kills)
            Check("commit: CaptureExe 是 ROOT 的", CaptureExeOf(env.RootA), rep.CaptureExe)
            Check("commit: 有一份備份", 1, Backups(env.Dsn).Length)
        End Using
    End Sub

    ' ---- (d) ----

    Sub Root_D_InvalidRoot()
        Section("[--root (d)] ROOT 不存在／沒有 Capture.exe／路徑上有 junction：結束碼 2，什麼都不動、不留備份")
        Using env As New RootEnv()
            Dim noExe = MakeInstall(Path.Combine(env.Tmp, "NoExe", "SPB_X"), capture:=False, autoload:=True)
            Dim viaJunction = Path.Combine(env.Tmp, "junc_root")
            CheckTrue("建立 junction（junc_root -> ROOT）", MakeJunction(viaJunction, env.RootA))
            ' tools\capture\tclscripts\capAutoLoad 換成 junction
            Dim inner = MakeInstall(Path.Combine(env.Tmp, "Inner", "SPB_I"))
            Dim innerTarget = Path.Combine(env.Tmp, "elsewhere_autoload")
            Directory.CreateDirectory(innerTarget)
            Directory.CreateDirectory(Path.Combine(inner, "tools", "capture", "tclscripts"))
            CheckTrue("建立 junction（capAutoLoad -> 別處）",
                      MakeJunction(Path.Combine(inner, "tools", "capture", "tclscripts", "capAutoLoad"), innerTarget))
            Dim cases As New List(Of Tuple(Of String, String, String)) From {
                Tuple.Create("不存在", Path.Combine(env.Tmp, "nope", "SPB_Z"), "--root 指定的路徑不存在"),
                Tuple.Create("沒有 Capture.exe", noExe, "底下沒有 tools\bin\Capture.exe"),
                Tuple.Create("root 本身是 junction", viaJunction, "reparse point"),
                Tuple.Create("capAutoLoad 是 junction", inner, "reparse point"),
                Tuple.Create("空字串", "", "--root 指定的路徑不存在")}
            Dim watched = {env.RootA, noExe, inner, innerTarget}
            For Each c In cases
                For Each mode In {"dry", "commit"}
                    Dim before = watched.Select(Function(w) String.Join("|", Listing(w))).ToList()
                    Dim res = If(mode = "dry",
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", c.Item2),
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--root", c.Item2))
                    Dim tag = c.Item1 & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息", res.Item2.Contains(c.Item3), res.Item2)
                    Check(tag & ": 目標資料夾沒被動到", before, watched.Select(Function(w) String.Join("|", Listing(w))).ToList())
                    Check(tag & ": 沒有留下 _backup_*.DSN", 0, Backups(env.Dsn).Length)
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                    CheckTrue(tag & ": 沒有建立 INSTALL_DIR", Not Directory.Exists(env.InstallDir))
                Next
            Next
            ' shim 檔本身是 reparse point（符號連結做不出來時用 junction 代替：屬性一樣是 reparse point）
            Dim s = MakeInstall(Path.Combine(env.Tmp, "ShimLink", "SPB_S"), autoload:=True)
            Dim shimTarget = Path.Combine(env.Tmp, "shim_target")
            Directory.CreateDirectory(shimTarget)
            CheckTrue("建立 junction（capbridgeInit.tcl -> 別處）", MakeJunction(ShimOf(s), shimTarget))
            Dim r2 = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--root", s)
            Check("shim 是 reparse point：exit 2", 2, r2.Item1)
            CheckTrue("shim 是 reparse point：訊息", r2.Item2.Contains("reparse point") AndAlso r2.Item2.Contains(ShimOf(s)), r2.Item2)
            Check("shim 是 reparse point：沒有備份", 0, Backups(env.Dsn).Length)
        End Using
    End Sub

    ' ---- (e)／(e2) ----

    Sub Root_E_ForeignShim()
        Section("[--root (e)(e2)] ROOT 有別人的 shim，或含標記但載入別的 payload：結束碼 2，不啟動、不覆蓋")
        Dim variants As New Dictionary(Of String, Byte()) From {
            {"e 別人的 shim", New UTF8Encoding(False).GetBytes("source {C:/someone/else.tcl}" & vbLf)},
            {"e2 含標記但載入別的 payload", New UTF8Encoding(False).GetBytes(PageTool.ShimBody("C:\Users\other\AppData\Local\OrcadPageTool\capbridge.tcl"))},
            {"e2 本工具的內容加上一行", New UTF8Encoding(False).GetBytes(PageTool.ShimBody("X") & "source {C:/evil.tcl}" & vbLf)}}
        For Each kv In variants
            For Each mode In {"dry", "commit"}
                Using env As New RootEnv()
                    Dim body = kv.Value
                    If kv.Key.EndsWith("加上一行", StringComparison.Ordinal) Then
                        body = StrictShimBytes().Concat(New UTF8Encoding(False).GetBytes("source {C:/evil.tcl}" & vbLf)).ToArray()
                    End If
                    env.WriteShim(env.RootA, body)
                    Dim res = If(mode = "dry",
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--root", env.RootA))
                    Dim tag = kv.Key & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息指出 shim 路徑", res.Item2.Contains("不使用也不覆蓋") AndAlso res.Item2.Contains(ShimOf(env.RootA)), res.Item2)
                    CheckTrue(tag & ": shim 原封不動", File.ReadAllBytes(ShimOf(env.RootA)).SequenceEqual(body))
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                    Check(tag & ": 沒有留下備份", 0, Backups(env.Dsn).Length)
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                End Using
            Next
        Next
    End Sub

    ' ---- (g) ----

    Sub Root_G_BridgePeerBinding()
        Section("[--root (g)] 9925 有回應，但持有者不是本次啟動或接上的 Capture：結束碼 2，沒有送出刪頁的 Tcl")
        For Each mode In {"dry", "commit"}
            For Each v In {"other-pid", "owner-unknown", "exe-unknown"}
                Using env As New RootEnv()
                    Select Case v
                        Case "other-pid"
                            ' 持有者是另一個（別套的）行程
                            env.OnLaunch = Function(pid) env.AddProc(CaptureExeOf(env.RootB), running:=False)
                        Case "owner-unknown"
                            env.OnLaunch = Function(pid)
                                               env.ExtraAlive = True
                                               Return 0
                                           End Function
                        Case "exe-unknown"
                            env.OnLaunch = Function(pid)
                                               env.Exes(pid) = ""
                                               Return pid
                                           End Function
                    End Select
                    Dim res = If(mode = "dry",
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA))
                    Dim tag = mode & "/" & v
                    Check(tag & ": exit 2", 2, res.Item1)
                    Check(tag & ": 啟動的是 ROOT 的 Capture.exe", New List(Of String) From {CaptureExeOf(env.RootA)}, env.Launches)
                    Dim want = If(v = "exe-unknown", "取不到 Capture（PID", "持有者不是本次接上或啟動的 Capture")
                    CheckTrue(tag & ": 訊息", res.Item2.Contains(want), res.Item2)
                    CheckTrue(tag & ": 沒有送出刪頁的 Tcl", Not env.SentDelete, env.Scripts)
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                End Using
            Next
        Next

        ' 接上執行中的 ROOT Capture，但 bridge 的持有者是別套的 Capture
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            env.AddRunning(env.RootA)
            env.Owner = env.AddProc(CaptureExeOf(env.RootB), running:=False)
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            Check("接上：持有者屬於別套 -> exit 2", 2, res.Item1)
            CheckTrue("接上：訊息列出兩邊", res.Item2.Contains("接上的 Capture 不屬於 --root 指定的安裝") AndAlso res.Item2.Contains(CaptureExeOf(env.RootB)), res.Item2)
            CheckTrue("接上：沒有送出刪頁的 Tcl", Not env.SentDelete, env.Scripts)
        End Using

        ' 沒有 Capture 在跑，9925 卻已經有東西在回應：不安裝、不啟動
        Using env As New RootEnv()
            env.ExtraAlive = True
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("port 被佔：exit 2", 2, res.Item1)
            CheckTrue("port 被佔：訊息", res.Item2.Contains("已經有程式在回應"), res.Item2)
            Check("port 被佔：沒有啟動", New List(Of String), env.Launches)
            CheckTrue("port 被佔：沒有安裝 shim", Not File.Exists(ShimOf(env.RootA)))
        End Using
    End Sub

    ' ---- (h) ----

    Sub Root_H_ReopenAttachesOtherInstall()
        Section("[--root (h)] --save 重開驗收時接上的 Capture 屬於別套：結束碼 2")
        Using env As New RootEnv()
            env.OnKill = Sub(pid) env.AddRunning(env.RootB, own:=True)
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            Check("exit 2", 2, res.Item1)
            CheckTrue("訊息說明不屬於 ROOT", res.Item2.Contains("不屬於 --root 指定的安裝") AndAlso res.Item2.Contains(CaptureExeOf(env.RootB)), res.Item2)
            Check("只啟動過一次（第一次），重開沒有啟動", New List(Of String) From {CaptureExeOf(env.RootA)}, env.Launches)
            CheckTrue("沒有印出最終驗收", Not res.Item2.Contains("最終驗收"), res.Item2)
        End Using
        ' 重開時 bridge 的持有者不是重開的那個
        Using env As New RootEnv()
            Dim launches = 0
            env.OnLaunch = Function(pid)
                               launches += 1
                               If launches = 1 Then Return pid
                               Return env.AddProc(CaptureExeOf(env.RootB), running:=False)
                           End Function
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            Check("重開後持有者不對：exit 2", 2, res.Item1)
            CheckTrue("重開後持有者不對：訊息", res.Item2.Contains("持有者不是本次接上或啟動的 Capture"), res.Item2)
            Dim scansAfterKill = env.Scripts.Where(Function(s) s.StartsWith("::pp::scan", StringComparison.Ordinal)).Count()
            Check("重開後沒有再掃描（只有刪除前、刪除後各一次）", 2, scansAfterKill)
        End Using
    End Sub

    ' ---- (i) ----

    Sub Root_I_UninstallOutsideScan()
        Section("[--root (i)] uninstall --root 能移除掃描範圍外的 shim")
        Using env As New RootEnv(tripFindInstalls:=False)
            Dim x = MakeInstall(Path.Combine(env.Tmp, "Elsewhere", "SPB_X"), autoload:=True)
            PageTool.InstallNew(x)
            CheckTrue("前提：掃描範圍外裝好了 shim", File.Exists(ShimOf(x)))
            CheckTrue("前提：FindInstalls 看不到它", Not PageTool.FindInstalls().Any(Function(i) i.Root = x))
            Dim res = RunMain("uninstall", "--root", x)
            Check("exit 0", 0, res.Item1)
            CheckTrue("shim 已移除", Not File.Exists(ShimOf(x)))
            CheckTrue("[B] 掃描範圍外：共用的 payload 一律保留", File.Exists(Path.Combine(env.InstallDir, "capbridge.tcl")))
            CheckTrue("[B] 說明保留 payload 的原因", res.Item2.Contains("無法確認其他安裝有沒有在用共用的 payload"), res.Item2)
            CheckTrue("印出已移除", res.Item2.Contains("已移除：") AndAlso res.Item2.Contains(ShimOf(x)), res.Item2)
        End Using
        Using env As New RootEnv(tripFindInstalls:=False)
            ' [B] 含標記、但位元組不是本工具這一版的（載入別的 payload）：掃描範圍外時不刪，並說明
            Dim x = MakeInstall(Path.Combine(env.Tmp, "Elsewhere", "SPB_M"), autoload:=True)
            Dim body = New UTF8Encoding(False).GetBytes(PageTool.ShimBody("C:\Users\other\AppData\Local\OrcadPageTool\capbridge.tcl"))
            File.WriteAllBytes(ShimOf(x), body)
            Dim res = RunMain("uninstall", "--root", x)
            Check("含標記但不是這一版：exit 0", 0, res.Item1)
            CheckTrue("含標記但不是這一版：原封不動", File.ReadAllBytes(ShimOf(x)).SequenceEqual(body))
            CheckTrue("含標記但不是這一版：說明保留", res.Item2.Contains("不是本工具這一版寫的 shim，保留不動"), res.Item2)
        End Using
        Using env As New RootEnv(tripFindInstalls:=False)
            ' [B] 自動探索找得到的那一套：照 1.1.0 的規則（含標記就刪、沒有 ours 了就刪 payload）
            PageTool.InstallNew(env.RootB)
            Dim res = RunMain("uninstall", "--root", env.RootB)
            Check("找得到的那一套：exit 0", 0, res.Item1)
            CheckTrue("找得到的那一套：shim 已移除", Not File.Exists(ShimOf(env.RootB)))
            CheckTrue("找得到的那一套：payload 照 1.1.0 移除", Not Directory.Exists(env.InstallDir))
        End Using
        For Each discovered In {True, False}
            Using env As New RootEnv(tripFindInstalls:=False)
                ' [B] shim 本身是資料夾 junction：不跟隨連結，拒絕（exit 2），目標不動
                Dim x = If(discovered, env.RootB, MakeInstall(Path.Combine(env.Tmp, "Elsewhere", "SPB_K"), autoload:=True))
                Dim target = Path.Combine(env.Tmp, "shim_victim")
                Directory.CreateDirectory(target)
                File.WriteAllText(Path.Combine(target, "keep.txt"), "x")
                CheckTrue("建立 junction（capbridgeInit.tcl -> victim）", MakeJunction(ShimOf(x), target))
                Dim res = RunMain("uninstall", "--root", x)
                Dim tag = If(discovered, "找得到的", "掃描範圍外的")
                Check(tag & " shim 是 junction：exit 2", 2, res.Item1)
                CheckTrue(tag & " shim 是 junction：訊息", res.Item2.Contains("reparse point"), res.Item2)
                CheckTrue(tag & " shim 是 junction：目標不動", File.Exists(Path.Combine(target, "keep.txt")))
                CheckTrue(tag & " shim 是 junction：連結還在", (File.GetAttributes(ShimOf(x)) And FileAttributes.ReparsePoint) = FileAttributes.ReparsePoint)
            End Using
        Next
        Using env As New RootEnv(tripFindInstalls:=False)
            Dim x = MakeInstall(Path.Combine(env.Tmp, "Elsewhere", "SPB_X"), shim:="foreign", autoload:=True)
            Dim before = File.ReadAllBytes(ShimOf(x))
            Dim res = RunMain("uninstall", "--root", x)
            Check("別人的 shim：exit 0", 0, res.Item1)
            CheckTrue("別人的 shim：原封不動", File.ReadAllBytes(ShimOf(x)).SequenceEqual(before))
            CheckTrue("別人的 shim：說明沒有東西可移除", res.Item2.Contains("沒有找到本工具安裝的東西"), res.Item2)
        End Using
        Using env As New RootEnv(tripFindInstalls:=False)
            ' 掃描範圍外、capAutoLoad 是 junction：拒絕，不刪 junction 目標裡的檔案
            Dim x = MakeInstall(Path.Combine(env.Tmp, "Elsewhere", "SPB_J"))
            Dim target = Path.Combine(env.Tmp, "victim")
            Directory.CreateDirectory(target)
            File.WriteAllBytes(Path.Combine(target, "capbridgeInit.tcl"), StrictShimBytes())
            Directory.CreateDirectory(Path.Combine(x, "tools", "capture", "tclscripts"))
            CheckTrue("建立 junction（capAutoLoad -> victim）", MakeJunction(Path.Combine(x, PageTool.AutoloadRel), target))
            Dim res = RunMain("uninstall", "--root", x)
            Check("junction：exit 2", 2, res.Item1)
            CheckTrue("junction：目標裡的檔案還在", File.Exists(Path.Combine(target, "capbridgeInit.tcl")))
        End Using
    End Sub

    ' ---- (j) ----

    Sub Root_J_OwnShimNoInstall()
        Section("[--root (j)] 沒有 Capture 在跑、ROOT 已有本工具的 shim（嚴格）、另一套也有：不呼叫 Install，啟動 ROOT")
        For Each mode In {"dry", "commit"}
            Using env As New RootEnv()
                env.WriteShim(env.RootA, StrictShimBytes())
                env.WriteShim(env.RootB, StrictShimBytes())
                Seams.InstallFn = Function(r, f, q) env.Trip(Of String)("install " & r)
                Dim res = If(mode = "dry",
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA))
                Check(mode & ": exit 0", 0, res.Item1)
                Check(mode & ": 沒有呼叫 Install、沒有用到自動探索", New List(Of String), env.Trips)
                CheckTrue(mode & ": 啟動的都是 ROOT 的 Capture.exe",
                          env.Launches.Count > 0 AndAlso env.Launches.All(Function(x) x = CaptureExeOf(env.RootA)), env.Launches)
            End Using
        Next
    End Sub

    ' ---- 新建檔案寫入 ----

    Sub Root_InstallNewCreateOnly()
        Section("[--root] InstallNew 用新建檔案寫入：已存在就失敗、不覆蓋；新建時位元組正確")
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            Dim e = ExpectThrows(Of BridgeException)("shim 已存在（就算是本工具的）-> BridgeException", Sub() PageTool.InstallNew(env.RootA))
            If e IsNot Nothing Then CheckTrue("訊息說明不覆蓋", e.Message.Contains("不覆蓋"), e.Message)
            Dim other = MakeInstall(Path.Combine(env.Tmp, "Cadence", "SPB_N"), autoload:=True)
            Check("新建：回傳 root", other, PageTool.InstallNew(other))
            CheckTrue("新建：位元組 = ShimBody(InstalledTcl)", File.ReadAllBytes(ShimOf(other)).SequenceEqual(StrictShimBytes()))
            CheckTrue("新建：payload 寫在注入的 INSTALL_DIR", File.Exists(Path.Combine(env.InstallDir, "capbridge.tcl")))
            Check("沒有 .bak_ 備份檔", 0, Directory.GetFiles(Path.GetDirectoryName(ShimOf(env.RootA)), "*.bak_*").Length)
        End Using
        Using env As New RootEnv()
            Dim e = ExpectThrows(Of BridgeException)("EnsureCaptureRoot(root, exe=別套) -> BridgeException",
                                                     Sub() PageTool.EnsureCaptureRoot("schematic", 180.0, env.RootA, CaptureExeOf(env.RootB)))
            Check("EnsureCapture exe 不符：沒有啟動", New List(Of String), env.Launches)
        End Using
    End Sub

    ' ---- 不給 --root：參數照 1.1.0 傳遞 ----

    Sub Root_F_NoRootUnchanged()
        Section("[--root (f)] 不給 --root：Scan／Prune 收到的 root 是 Nothing，給了才傳下去")
        Dim d = NewTmp("page_tool_vb_root_f_")
        Try
            Dim dsn = MakeDsn(d, "f.DSN")
            Dim seen As New List(Of String)
            Seams.PruneFn = Function(a)
                                seen.Add(If(a.Root, "<Nothing>"))
                                Return New PruneReport()
                            End Function
            RunMain("prune", dsn, "--pattern", KeepPattern, "--commit")
            RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--root", "X:\r")
            Check("PruneArgs.Root", New List(Of String) From {"<Nothing>", "X:\r"}, seen)

            ' [J] dry run（Scan）：ScanFn 也拿得到 root
            Dim scans As New List(Of String)
            Seams.ScanFn = Function(a, b, c, e, f, rt)
                               scans.Add(If(rt, "<Nothing>") & "|" & e & "|" & c.ToString())
                               Return New List(Of Page)
                           End Function
            Check("dry run 不給 --root：exit 0", 0, RunMain("prune", dsn, "--pattern", KeepPattern).Item1)
            Check("dry run 給 --root：exit 0", 0, RunMain("prune", dsn, "--pattern", KeepPattern, "--root", "X:\r").Item1)
            ' 舊的五個參數的 Scan 等於 root=Nothing
            PageTool.Scan(dsn, KeepPattern)
            Check("Scan 收到的 root（不給／給／舊的多載）",
                  New List(Of String) From {"<Nothing>|cancel|False", "X:\r|cancel|False", "<Nothing>|cancel|True"}, scans)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- I：1.1.0 的公開簽章仍然存在，而且等於 root=Nothing ----

    Sub Root_I_OldSignaturesKept()
        Section("[I] 1.1.0 的公開簽章原封保留（多載），--root 版本是另外加的多載")
        Dim t = GetType(PageTool)
        Dim sig = Function(name As String, types As Type()) t.GetMethod(name, Reflection.BindingFlags.Public Or Reflection.BindingFlags.Static, Nothing, types, Nothing)
        Dim s = GetType(String), b = GetType(Boolean), dbl = GetType(Double)
        Dim olds As New Dictionary(Of String, Type()) From {
            {"Scan", {s, s, b, s, b}},
            {"Prune", {s, s, b, b, s, b, b, b, s, s}},
            {"EnsureBridge", {s}},
            {"EnsureCapture", {s, dbl, s, s}},
            {"Install", {s, b, b}},
            {"Uninstall", {s}}}
        For Each kv In olds
            Dim m = sig(kv.Key, kv.Value)
            CheckTrue("1.1.0 簽章存在：" & kv.Key & "(" & kv.Value.Length.ToString() & " 個參數)", m IsNot Nothing)
            If m IsNot Nothing Then
                ' Scan／Prune 的 pattern（第二個參數）是必填，沒有預設值；其餘與 1.1.0 相同
                Dim required = If(kv.Key = "Scan" OrElse kv.Key = "Prune", 2, 1)
                CheckTrue(kv.Key & "：除了必填的參數之外都是選填",
                          m.GetParameters().Skip(required).All(Function(p) p.IsOptional) OrElse kv.Key = "Install" OrElse kv.Key = "Uninstall")
                If required = 2 Then
                    CheckTrue(kv.Key & "：pattern 是必填（沒有預設值）", Not m.GetParameters()(1).IsOptional)
                End If
            End If
        Next
        CheckTrue("新的多載 Scan(..., root)", sig("Scan", {s, s, b, s, b, s}) IsNot Nothing)
        CheckTrue("新的多載 Prune(..., root)", sig("Prune", {s, s, b, b, s, b, b, b, s, s, s}) IsNot Nothing)
        CheckTrue("新的多載 EnsureBridge(projectType, root)", sig("EnsureBridge", {s, s}) IsNot Nothing)
        CheckTrue("新的多載沒有選填參數", sig("Prune", {s, s, b, b, s, b, b, b, s, s, s}).GetParameters().All(Function(p) Not p.IsOptional))

        ' 舊的 Prune 多載等於 root=Nothing
        Dim seen As New List(Of String)
        Try
            Seams.PruneFn = Function(a)
                                seen.Add(If(a.Root, "<Nothing>"))
                                Return New PruneReport()
                            End Function
            PageTool.Prune("X:\a.DSN", KeepPattern, save:=False)
            Check("舊的 Prune 多載：root = Nothing", New List(Of String) From {"<Nothing>"}, seen)
            ' 舊的 EnsureBridge 多載：EnsureBridgeFn 收到 root = Nothing
            Dim got As New List(Of String)
            Seams.EnsureBridgeFn = Function(pt, rt)
                                       got.Add(pt & "|" & If(rt, "<Nothing>"))
                                       Return New CaptureSession(0, New DialogPilot(ProcessRef.Open(0), pt, 1.0))
                                   End Function
            PageTool.EnsureBridge()
            Check("舊的 EnsureBridge 多載：root = Nothing", New List(Of String) From {"schematic|<Nothing>"}, got)
        Finally
            Seams.Reset()
        End Try
    End Sub

    ' ---- A：ROOT 的 Capture 已經在跑時也要求 shim 是本工具的（嚴格） ----

    Sub Root_A2_RunningNeedsOwnShim()
        Section("[A] ROOT 的 Capture 已經在跑，但 ROOT 的 shim 不是本工具的（或沒有）：結束碼 2，不接上")
        Dim variants As New Dictionary(Of String, Byte()) From {
            {"沒有 shim", Nothing},
            {"別人的 shim", New UTF8Encoding(False).GetBytes("source {C:/x.tcl}" & vbLf)},
            {"含標記但載入別的 payload", New UTF8Encoding(False).GetBytes(PageTool.ShimBody("C:\other\capbridge.tcl"))}}
        For Each kv In variants
            For Each mode In {"dry", "commit"}
                Using env As New RootEnv()
                    If kv.Value IsNot Nothing Then env.WriteShim(env.RootA, kv.Value)
                    env.AddRunning(env.RootA, own:=True)
                    Dim res = If(mode = "dry",
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA))
                    Dim tag = kv.Key & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息", res.Item2.Contains(If(kv.Value Is Nothing, "沒有本工具的 shim", "不使用也不覆蓋")), res.Item2)
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                    Check(tag & ": 沒有留下備份", 0, Backups(env.Dsn).Length)
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                End Using
            Next
        Next
        ' --save 重開之前（啟動之前）shim 被換掉：不啟動
        Using env As New RootEnv()
            env.OnKill = Sub(pid) env.WriteShim(env.RootA, New UTF8Encoding(False).GetBytes("source {C:/swapped.tcl}" & vbLf))
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            Check("重開前 shim 被換掉：exit 2", 2, res.Item1)
            CheckTrue("重開前 shim 被換掉：訊息", res.Item2.Contains("不使用也不覆蓋"), res.Item2)
            Check("重開前 shim 被換掉：只啟動過第一次", 1, env.Launches.Count)
        End Using
    End Sub

    ' ---- C／D：行程清單只算本工作階段，列不出來或讀不到路徑就 fail closed ----

    Sub Root_CD_ProcessListing()
        Section("[C/D] --root 的行程清單：別的工作階段不算；列不出來、讀不到工作階段或路徑就結束碼 2（不留備份）")
        Dim own = PageTool.OwnSessionId
        Using env As New RootEnv()
            ' 別的工作階段有一個別套的 Capture：不算，照常啟動 ROOT
            env.UseCandidates(New CaptureCandidate(env.AddProc(CaptureExeOf(env.RootB), running:=False), own + 1, CaptureExeOf(env.RootB)))
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("別的工作階段的別套 Capture 不算：exit 0", 0, res.Item1)
            Check("別的工作階段的別套 Capture 不算：啟動 ROOT", New List(Of String) From {CaptureExeOf(env.RootA)}, env.Launches)
        End Using
        Using env As New RootEnv()
            ' 本工作階段裡名字叫 Capture.exe 但不是 Cadence 的（路徑不是 \tools\bin\Capture.exe）：跟 1.1.0 一樣不算
            env.UseCandidates(New CaptureCandidate(env.AddProc("C:\Games\Capture.exe", running:=False), own, "C:\Games\Capture.exe"))
            Check("本工作階段、不是 Cadence 的 Capture.exe：exit 0", 0, RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA).Item1)
        End Using
        Dim cases As New List(Of Tuple(Of String, Func(Of RootEnv, CaptureCandidate), String)) From {
            Tuple.Create(Of String, Func(Of RootEnv, CaptureCandidate), String)(
                "本工作階段的 Capture.exe 讀不到路徑", Function(e) New CaptureCandidate(e.AddProc("", running:=False), own, ""), "讀不到執行檔路徑"),
            Tuple.Create(Of String, Func(Of RootEnv, CaptureCandidate), String)(
                "讀不到工作階段", Function(e) New CaptureCandidate(e.AddProc(CaptureExeOf(e.RootA), running:=False), -1, CaptureExeOf(e.RootA)), "無法列出執行中的 Capture")}
        For Each c In cases
            For Each mode In {"dry", "commit"}
                Using env As New RootEnv()
                    env.UseCandidates(c.Item2(env))
                    Dim res = If(mode = "dry",
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                                 RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--root", env.RootA))
                    Dim tag = c.Item1 & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息", res.Item2.Contains(c.Item3), res.Item2)
                    Check(tag & ": 沒有留下備份", 0, Backups(env.Dsn).Length)
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                    CheckTrue(tag & ": 沒有安裝 shim", Not File.Exists(ShimOf(env.RootA)))
                End Using
            Next
        Next
        For Each mode In {"dry", "commit"}
            Using env As New RootEnv()
                Seams.CapturePidsFn = Nothing
                Seams.CaptureCandidatesFn = Function()
                                                Throw New InvalidOperationException("listing failed")
                                            End Function
                Dim res = If(mode = "dry",
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--root", env.RootA))
                Check("列不出行程/" & mode & ": exit 2", 2, res.Item1)
                CheckTrue("列不出行程/" & mode & ": 訊息", res.Item2.Contains("無法列出執行中的 Capture"), res.Item2)
                Check("列不出行程/" & mode & ": 沒有留下備份", 0, Backups(env.Dsn).Length)
            End Using
        Next
    End Sub

    ' ---- E：「屬於 ROOT」＝正好是 ROOT\tools\bin\Capture.exe ----

    Sub Root_E2_ExactExePath()
        Section("[E] 執行檔在 ROOT 底下、但不是 ROOT\tools\bin\Capture.exe：不算屬於 ROOT")
        Dim odd = Function(root As String) Path.Combine(root, "x", "y", "Capture.exe")
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            env.AddProc(odd(env.RootA))
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("執行中的：exit 2", 2, res.Item1)
            CheckTrue("執行中的：訊息", res.Item2.Contains("不屬於 --root 指定的安裝") AndAlso res.Item2.Contains(odd(env.RootA)), res.Item2)
        End Using
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            env.AddRunning(env.RootA)
            env.Owner = env.AddProc(odd(env.RootA), running:=False)
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("bridge 對端：exit 2", 2, res.Item1)
            CheckTrue("bridge 對端：訊息", res.Item2.Contains("接上的 Capture 不屬於 --root 指定的安裝"), res.Item2)
            Check("bridge 對端：沒有送出任何 Tcl", New List(Of String), env.Scripts)
        End Using
        Using env As New RootEnv()
            ' 啟動的那一個回報的路徑不是 ROOT\tools\bin\Capture.exe
            env.OnLaunch = Function(pid)
                               env.Exes(pid) = odd(env.RootA)
                               Return pid
                           End Function
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("啟動的那一個：exit 2", 2, res.Item1)
            CheckTrue("啟動的那一個：訊息", res.Item2.Contains("接上的 Capture 不屬於 --root 指定的安裝"), res.Item2)
            Check("啟動的那一個：沒有送出任何 Tcl", New List(Of String), env.Scripts)
        End Using
    End Sub

    ' ---- F：Capture.exe 與 pstswp.exe 本身也不得是 reparse point ----

    Sub Root_F2_ExeReparse()
        Section("[F] ROOT\tools\bin\Capture.exe 或 pstswp.exe 是 reparse point：結束碼 2；netlist 之前再檢查一次")
        For Each name In {"Capture.exe", "pstswp.exe"}
            Using env As New RootEnv()
                Dim r = Path.Combine(env.Tmp, "Cadence", "SPB_L")
                Directory.CreateDirectory(Path.Combine(r, "tools", "bin"))
                Directory.CreateDirectory(Path.Combine(r, PageTool.AutoloadRel))
                If name <> "Capture.exe" Then File.WriteAllBytes(Path.Combine(r, "tools", "bin", "Capture.exe"), New Byte() {})
                Dim target = Path.Combine(env.Tmp, "exe_target")
                Directory.CreateDirectory(target)
                CheckTrue("建立 junction（" & name & " -> 別處）", MakeJunction(Path.Combine(r, "tools", "bin", name), target))
                Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--root", r)
                Check(name & ": exit 2", 2, res.Item1)
                CheckTrue(name & ": 訊息", res.Item2.Contains("reparse point") AndAlso res.Item2.Contains(name), res.Item2)
                Check(name & ": 沒有留下備份", 0, Backups(env.Dsn).Length)
            End Using
        Next
        ' netlist 之前：pstswp.exe 在刪頁流程跑完之後被換成連結 -> netlist 不跑，結果收進 rep.Netlist
        Using env As New RootEnv()
            Dim target = Path.Combine(env.Tmp, "exe_target")
            Directory.CreateDirectory(target)
            Seams.PruneImplFn = Function(a)
                                    File.Delete(Path.Combine(env.RootA, "tools", "bin", "pstswp.exe"))
                                    MakeJunction(Path.Combine(env.RootA, "tools", "bin", "pstswp.exe"), target)
                                    Dim rp As New PruneReport With {.Verified = True, .Saved = True, .CaptureExe = CaptureExeOf(env.RootA)}
                                    rp.Dropped.Add(New Page("SCH", "DROP_ME", 1, 1, False))
                                    Return rp
                                End Function
            Seams.NetlistForPruneFn = Function(a, b, c, rt, v) env.Trip(Of NetlistReport)("netlist")
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--root", env.RootA)
            Check("netlist 前 pstswp.exe 變成連結：exit 1", 1, res.Item1)
            CheckTrue("netlist 前 pstswp.exe 變成連結：訊息", res.Item2.Contains("reparse point") AndAlso res.Item2.Contains("pstswp.exe"), res.Item2)
            Check("netlist 前 pstswp.exe 變成連結：pstswp 沒有跑", New List(Of String), env.Trips)
        End Using
    End Sub

    ' ---- G：啟動失敗與安裝時的檔案錯誤 ----

    Sub Root_G2_LaunchAndIoErrors()
        Section("[G] --root 下啟動失敗、安裝 payload／shim 的檔案錯誤：BridgeException，結束碼 2")
        Using env As New RootEnv()
            Seams.LaunchCaptureFn = Function(exe)
                                        Throw New ComponentModel.Win32Exception(5)
                                    End Function
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("啟動失敗：exit 2", 2, res.Item1)
            CheckTrue("啟動失敗：訊息", res.Item2.Contains("無法啟動 --root 指定的 Capture") AndAlso res.Item2.Contains(CaptureExeOf(env.RootA)), res.Item2)
            CheckTrue("啟動失敗：不是未預期的錯誤", Not res.Item2.Contains("未預期"), res.Item2)
        End Using
        Using env As New RootEnv()
            Seams.LaunchCaptureFn = Function(exe)
                                        Throw New ComponentModel.Win32Exception(5)
                                    End Function
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            CheckTrue("--commit 時啟動失敗：exit 2，備份與常駐 shim 都已經在",
                      res.Item1 = 2 AndAlso Backups(env.Dsn).Length = 1 AndAlso File.Exists(ShimOf(env.RootA)), res.Item2)
        End Using
        Using env As New RootEnv()
            ' INSTALL_DIR 的位置是一個檔案：建資料夾失敗
            Directory.CreateDirectory(Path.GetDirectoryName(env.InstallDir))
            File.WriteAllText(env.InstallDir, "not a folder")
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("payload 寫入失敗：exit 2", 2, res.Item1)
            CheckTrue("payload 寫入失敗：訊息", res.Item2.Contains("寫入 bridge 時發生檔案錯誤"), res.Item2)
            CheckTrue("payload 寫入失敗：沒有 shim", Not File.Exists(ShimOf(env.RootA)))
            Check("payload 寫入失敗：沒有啟動", New List(Of String), env.Launches)
        End Using
        Using env As New RootEnv()
            ' shim 的位置已經是一個資料夾：InstallNew 拒絕，不覆蓋
            Directory.CreateDirectory(ShimOf(env.RootA))
            ExpectThrows(Of BridgeException)("shim 位置是資料夾 -> BridgeException", Sub() PageTool.InstallNew(env.RootA))
            CheckTrue("shim 位置是資料夾：資料夾還在", Directory.Exists(ShimOf(env.RootA)))
        End Using
    End Sub

    ' ---- 接上既有的 Capture，綁定時出錯：自動駕駛也要停掉 ----

    Sub Root_AttachBindErrorStopsPilot()
        Section("[K] 接上執行中的 ROOT Capture，綁定時查不出 bridge 的持有者（拋 BridgeException）：自動駕駛也要停掉")
        Using env As New RootEnv()
            env.WriteShim(env.RootA, StrictShimBytes())
            Dim pid = env.AddRunning(env.RootA, own:=True)
            env.UseCandidates()
            Dim looks = 0
            Seams.EnumWindowsFn = Function(cb)
                                      Threading.Interlocked.Increment(looks)
                                      Return True
                                  End Function
            Dim asked = 0
            Seams.BridgePidFn = Function()
                                    asked += 1
                                    If asked > 1 Then
                                        WaitUntil(Function() Threading.Volatile.Read(looks) > 0)      ' 確定自動駕駛真的在看視窗
                                        Throw New BridgeException("列不出行程（測試注入）")
                                    End If
                                    Return pid
                                End Function
            Dim e = ExpectThrows(Of BridgeException)("原本的錯誤照樣往外拋", Sub() PageTool.EnsureCaptureRoot("cancel", 180.0, env.RootA, Nothing))
            CheckTrue("原本的錯誤照樣往外拋：訊息", e IsNot Nothing AndAlso e.Message.Contains("列不出行程（測試注入）"), e)
            CheckTrue("前提：自動駕駛有看過視窗", Threading.Volatile.Read(looks) > 0)
            Threading.Thread.Sleep(1500)                 ' 停止之前可能還有一輪正在跑
            Dim settled = Threading.Volatile.Read(looks)
            Threading.Thread.Sleep(3000)
            Check("自動駕駛停了：之後 3 秒不再看視窗", settled, Threading.Volatile.Read(looks))
        End Using
    End Sub

    ' ---- H：9925 已經有東西回應、沒有 Capture：--commit 也不留備份 ----

    Sub Root_H2_PortTakenCommit()
        Section("[H] 沒有 Capture 在跑、9925 卻有回應：入口就拒絕，--commit 也不留備份")
        Using env As New RootEnv()
            env.ExtraAlive = True
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--root", env.RootA)
            Check("exit 2", 2, res.Item1)
            CheckTrue("訊息", res.Item2.Contains("已經有程式在回應"), res.Item2)
            Check("沒有留下備份", 0, Backups(env.Dsn).Length)
            Check("沒有啟動", New List(Of String), env.Launches)
            CheckTrue("沒有安裝 shim", Not File.Exists(ShimOf(env.RootA)))
        End Using
    End Sub

    ' ---- J：EnsureBridgeFn 也拿得到 root，但入口檢查與對端綁定繞不過 ----

    Sub Root_J2_SeamNotBypass()
        Section("[J] EnsureBridgeFn 設了也繞不過 --root 的入口檢查與對端綁定")
        Using env As New RootEnv()
            Dim calls As New List(Of String)
            Seams.EnsureBridgeFn = Function(pt, rt)
                                       calls.Add(If(rt, "<Nothing>"))
                                       Return New CaptureSession(env.AddProc(CaptureExeOf(env.RootB), running:=False), New DialogPilot(ProcessRef.Open(0), pt, 1.0))
                                   End Function
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", Path.Combine(env.Tmp, "nope"))
            Check("無效的 ROOT：exit 2", 2, res.Item1)
            Check("無效的 ROOT：EnsureBridgeFn 沒被呼叫", New List(Of String), calls)
            env.Owner = 0
            res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("對端不是 ROOT 的：exit 2", 2, res.Item1)
            Check("EnsureBridgeFn 收到正規化後的 root", New List(Of String) From {env.RootA}, calls)
            Check("對端不是 ROOT 的：沒有送出任何 Tcl", New List(Of String), env.Scripts)
        End Using
    End Sub

    ' ---- N：綁定之後每次送出 Tcl 前再確認持有者 ----

    Sub Root_N_PeerRecheckedPerTcl()
        Section("[N] 綁定之後 bridge 持有者換人：下一次 Tcl 之前就拒絕，結束碼 2，不送出")
        For Each mode In {"dry", "commit"}
            Using env As New RootEnv()
                env.OnScript = Sub(s)
                                   ' 第一個指令（推函式庫）送出之後，持有者換成別的行程
                                   If env.Scripts.Count = 1 Then env.Owner = env.AddProc(CaptureExeOf(env.RootA), running:=False)
                               End Sub
                Dim res = If(mode = "dry",
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA),
                             RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA))
                Check(mode & ": exit 2", 2, res.Item1)
                CheckTrue(mode & ": 訊息", res.Item2.Contains("已經不是剛才確認過的 Capture"), res.Item2)
                Check(mode & ": 換人之後一個指令都沒送", 1, env.Scripts.Count)
                Check(mode & ": 綁定在結束時清掉", 0, PageTool.BoundPeerPid)
            End Using
        Next
        ' --save 重開之後換人
        Using env As New RootEnv()
            Dim reopened = False
            env.OnKill = Sub(pid) reopened = True
            env.OnScript = Sub(s)
                               If reopened AndAlso s.StartsWith("::pp::scan", StringComparison.Ordinal) = False AndAlso env.Launches.Count = 2 Then
                                   env.Owner = env.AddProc(CaptureExeOf(env.RootA), running:=False)
                               End If
                           End Sub
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            Check("重開後換人：exit 2", 2, res.Item1)
            CheckTrue("重開後換人：訊息", res.Item2.Contains("已經不是剛才確認過的 Capture"), res.Item2)
            CheckTrue("重開後換人：沒有最終驗收", Not res.Item2.Contains("最終驗收"), res.Item2)
        End Using
        ' 不給 --root：沒有綁定，Tcl 不查持有者
        Using env As New RootEnv()
            Seams.BridgePidFn = Function() env.Trip(Of Integer)("bridge_pid")
            Seams.EnsureBridgeFn = Function(pt, rt) New CaptureSession(0, New DialogPilot(ProcessRef.Open(0), pt, 1.0))
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open")
            Check("不給 --root：exit 0", 0, res.Item1)
            Check("不給 --root：沒有查 bridge 持有者", New List(Of String), env.Trips)
        End Using
    End Sub

    ' ---- pattern 必填 ----

    Sub Root_PatternRequired()
        Section("[pattern 必填] 沒給 --pattern 或空字串：結束碼 2，碰任何檔案、shim 與 Capture 之前就拒絕；DLL 也一樣")
        Dim msg = PageTool.PatternRequiredMessage()
        For Each c In {Tuple.Create("沒給 --pattern", New String() {}), Tuple.Create("--pattern 空字串", New String() {"--pattern", ""})}
            For Each mode In {"dry", "commit"}
                Using env As New RootEnv()
                    Dim before = Listing(env.RootA)
                    Dim args As New List(Of String) From {"prune", env.Dsn}
                    If mode = "commit" Then args.AddRange({"--commit", "--save"})
                    args.AddRange(c.Item2)
                    args.AddRange({"--root", env.RootA})
                    Dim res = RunMain(args.ToArray())
                    Dim tag = c.Item1 & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": stderr 印出 pattern 必填的訊息", res.Item3.Contains(msg), res.Item3)
                    Check(tag & ": ROOT 沒有新增或刪除任何檔案", before, Listing(env.RootA))
                    Check(tag & ": 沒有留下 _backup_*.DSN", 0, Backups(env.Dsn).Length)
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                    CheckTrue(tag & ": 沒有建立 INSTALL_DIR", Not Directory.Exists(env.InstallDir))
                End Using
            Next
        Next
        Using env As New RootEnv()
            Dim calls As New List(Of Tuple(Of String, Action)) From {
                Tuple.Create(Of String, Action)("Scan(pattern=Nothing)", Sub() PageTool.Scan(env.Dsn, Nothing, True, "cancel", True, env.RootA)),
                Tuple.Create(Of String, Action)("Scan(pattern="""")", Sub() PageTool.Scan(env.Dsn, "", True, "cancel", True, env.RootA)),
                Tuple.Create(Of String, Action)("Prune(pattern=Nothing)", Sub() PageTool.Prune(env.Dsn, Nothing, True, True, "schematic", False, True, False, Nothing, Nothing, env.RootA)),
                Tuple.Create(Of String, Action)("Prune(pattern="""")", Sub() PageTool.Prune(env.Dsn, "", True, True, "schematic", False, True, False, Nothing, Nothing, env.RootA))}
            For Each c In calls
                Dim ex = ExpectThrows(Of BridgeException)(c.Item1 & " -> BridgeException", Sub() CaptureOut(c.Item2))
                If ex IsNot Nothing Then Check(c.Item1 & "：訊息是 pattern 必填", msg, ex.Message)
            Next
            Check("DLL：沒有留下 _backup_*.DSN", 0, Backups(env.Dsn).Length)
            Check("DLL：沒有啟動", New List(Of String), env.Launches)
            Check("DLL：沒有送出任何 Tcl", New List(Of String), env.Scripts)
        End Using
    End Sub

    ' ---- 固定訊息的實際輸出（CLI＋--root）----

    Sub Root_CliFixedMessages()
        Section("[--root 實際輸出] 整份都是保留頁／一頁都沒比中／最終驗收沒有通過／netlist 失敗的重跑指令")
        Using env As New RootEnv()
            env.Mode = "all"
            Seams.NetlistForPruneFn = Function(a, b, c, r, v) env.Trip(Of NetlistReport)("netlist")
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--keep-open", "--root", env.RootA)
            Check("整份都是保留頁：exit 1", 1, res.Item1)
            CheckTrue("整份都是保留頁：印出「沒有需要刪除的頁。」", res.Item2.Contains("沒有需要刪除的頁。"), res.Item2)
            CheckTrue("整份都是保留頁：印出「沒有頁需要刪除，不產生 netlist」", res.Item2.Contains("沒有頁需要刪除，不產生 netlist"), res.Item2)
            Check("整份都是保留頁：netlist 沒有跑", New List(Of String), env.Trips)
        End Using
        Using env As New RootEnv()
            env.Mode = "none"
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open", "--root", env.RootA)
            Check("一頁都沒比中：exit 2", 2, res.Item1)
            CheckTrue("一頁都沒比中：印出「一頁都沒比中」", res.Item2.Contains("一頁都沒比中"), res.Item2)
        End Using
        Using env As New RootEnv()
            env.Mode = "finaldiff"
            Seams.NetlistForPruneFn = Function(a, b, c, r, v) env.Trip(Of NetlistReport)("netlist")
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--keep-open", "--root", env.RootA)
            Check("最終驗收沒有通過：exit 1", 1, res.Item1)
            CheckTrue("最終驗收沒有通過：印出「最終驗收沒有通過」", res.Item2.Contains("最終驗收沒有通過"), res.Item2)
            CheckTrue("最終驗收沒有通過：印出 FAIL", res.Item2.Contains("最終驗收 FAIL"), res.Item2)
            Check("最終驗收沒有通過：netlist 沒有跑", New List(Of String), env.Trips)
        End Using
        Using env As New RootEnv()
            Dim nlRoots As New List(Of String)
            Seams.NetlistForPruneFn = Function(a, b, c, r, v)
                                          nlRoots.Add(r)
                                          Return New NetlistReport With {.Ok = False, .Errors = "假裝失敗", .Pstswp = "x", .Cfg = "y", .OutDir = "z"}
                                      End Function
            ' 使用者用不同的大小寫與結尾斜線指定 ROOT：重跑指令與 pstswp 都用正規化後的 ROOT
            Dim given = env.RootA.ToUpperInvariant() & "\"
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--keep-open", "--root", given)
            Dim rootFull = Path.GetFullPath(given).TrimEnd("\"c)
            Check("netlist 失敗：exit 1", 1, res.Item1)
            Check("netlist 的 pstswp 取自選中的 ROOT", New List(Of String) From {rootFull}, nlRoots)
            CheckTrue("netlist 失敗：重跑指令帶 --root", res.Item2.Contains("重跑：orcad_page_tool.exe netlist """ & env.Dsn & """ --root """ & rootFull & """"), res.Item2)
        End Using
        Using env As New RootEnv()
            Dim res = RunMain("prune", Path.Combine(env.Tmp, "missing.DSN"), "--pattern", KeepPattern, "--root", env.RootA)
            Check("找不到檔案：exit 2", 2, res.Item1)
            CheckTrue("找不到檔案：印出「找不到檔案：」", res.Item2.Contains("找不到檔案："), res.Item2)
        End Using
    End Sub

    ' ---- 自動安裝之前的說明（與 mock/page_tool_root_test.py 的 test_auto_install_notice 對應）----

    Sub Root_AutoInstallNotice()
        Section("[自動安裝] 寫入任何檔案之前就印出說明：會裝什麼、port 與任意 Tcl、不想裝怎麼辦")
        For Each withRoot In {False, True}
            Dim label = If(withRoot, "--root", "不給 --root")
            Using env As New RootEnv(tripFindInstalls:=False)
                RmTree(env.RootB)                 ' 只剩一套，不給 --root 也挑得出來
                Dim target = If(withRoot, env.RootA, Nothing)
                ' InstallDir 的位置先放一個檔案：第一次寫入（建資料夾）就失敗，印到那時為止的就是「寫入之前」的輸出
                Directory.CreateDirectory(Path.GetDirectoryName(env.InstallDir))
                File.WriteAllText(env.InstallDir, "")
                Dim ex As Exception = Nothing
                Dim before = CaptureOut(Sub() ex = Catching(Sub() PageTool.EnsureBridge("cancel", target)))
                CheckTrue(label & "：前提：第一次寫入失敗，什麼都沒裝", ex IsNot Nothing AndAlso Not File.Exists(ShimOf(env.RootA)), ex)
                CheckTrue(label & "：第一次寫入之前說明已經印出來", before.Contains("接著會自動安裝"), before)
                CheckTrue(label & "：說明寫了 shim 與 payload 的位置", before.Contains(PageTool.ShimRel) AndAlso before.Contains(PageTool.InstalledTcl), before)
                CheckTrue(label & "：說明寫了 port 與任意 Tcl", before.Contains("127.0.0.1:9925 開一個沒有身分驗證的 port") AndAlso
                          before.Contains("以你的身分執行任意 Tcl"), before)
                CheckTrue(label & "：說明寫了不想裝的做法", before.Contains("不想裝的話，改用 " &
                          If(withRoot, "--ephemeral；", "install --once，或是 --root 加上 --ephemeral；")), before)
                CheckTrue(label & "：這時還沒說已自動安裝", Not before.Contains("已自動安裝常駐 shim"), before)

                File.Delete(env.InstallDir)
                Dim sess As CaptureSession = Nothing
                Dim out = CaptureOut(Sub() sess = PageTool.EnsureBridge("cancel", target))
                sess.Pilot.Stop(0)
                CheckTrue(label & "：真的裝了，並給移除指令", File.Exists(ShimOf(env.RootA)) AndAlso out.Contains("已自動安裝常駐 shim") AndAlso
                          out.Contains("uninstall --root """ & env.RootA & """"), out)
                CheckTrue(label & "：先說明才說已安裝", out.IndexOf("接著會自動安裝", StringComparison.Ordinal) >= 0 AndAlso
                          out.IndexOf("接著會自動安裝", StringComparison.Ordinal) < out.IndexOf("已自動安裝常駐 shim", StringComparison.Ordinal), out)
            End Using
        Next
        Using env As New RootEnv(tripFindInstalls:=False)          ' 兩套都沒有 shim：挑不出來，不能先說會安裝
            Dim ex As Exception = Nothing
            Dim said = CaptureOut(Sub() ex = Catching(Sub() PageTool.EnsureBridge("cancel")))
            CheckTrue("多套安裝挑不出來：拒絕，而且沒有先說會安裝", TypeOf ex Is BridgeException AndAlso Not said.Contains("接著會自動安裝"), said)
            Dim usual = Seams.FindInstallsFn                       ' 一套都沒有：說的是找不到，不是有多套
            Seams.FindInstallsFn = Function() New List(Of CaptureInstall)
            Dim none As Exception = Nothing
            Dim noneSaid = CaptureOut(Sub() none = Catching(Sub() PageTool.EnsureBridge("cancel")))
            Seams.FindInstallsFn = usual
            CheckTrue("一套安裝都沒有：說找不到，而且沒有先說會安裝", TypeOf none Is BridgeException AndAlso none.Message.Contains("找不到任何 Cadence Capture 安裝") AndAlso
                      Not none.Message.Contains("多個 Cadence 安裝") AndAlso Not noneSaid.Contains("接著會自動安裝"), none)
            CheckTrue("多套安裝挑不出來：什麼都沒寫", Not Directory.Exists(env.InstallDir) AndAlso Not File.Exists(ShimOf(env.RootA)) AndAlso
                      Not File.Exists(ShimOf(env.RootB)))
        End Using
    End Sub

    Public Sub RunAll()
        Dim tests As New List(Of Action) From {
            AddressOf Root_A_InstallsOnlyIntoRoot, AddressOf Root_A2_RunningNeedsOwnShim,
            AddressOf Root_B_RunningCaptureOfOtherInstall, AddressOf Root_C_AttachRunningRootCapture,
            AddressOf Root_CD_ProcessListing, AddressOf Root_D_InvalidRoot, AddressOf Root_E_ForeignShim,
            AddressOf Root_E2_ExactExePath, AddressOf Root_F_NoRootUnchanged, AddressOf Root_F2_ExeReparse,
            AddressOf Root_G_BridgePeerBinding, AddressOf Root_G2_LaunchAndIoErrors, AddressOf Root_AttachBindErrorStopsPilot,
            AddressOf Root_H_ReopenAttachesOtherInstall,
            AddressOf Root_H2_PortTakenCommit, AddressOf Root_I_UninstallOutsideScan, AddressOf Root_I_OldSignaturesKept,
            AddressOf Root_J_OwnShimNoInstall, AddressOf Root_J2_SeamNotBypass, AddressOf Root_N_PeerRecheckedPerTcl,
            AddressOf Root_InstallNewCreateOnly, AddressOf Root_CliFixedMessages, AddressOf Root_PatternRequired,
            AddressOf Root_AutoInstallNotice}
        For Each t In tests
            Try
                t()
            Catch ex As Exception
                FailCount += 1
                Say("  FAIL 測試本身拋出未預期的例外：" & ex.ToString())
            Finally
                Seams.Reset()
            End Try
        Next
    End Sub

End Module
