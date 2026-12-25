Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text
Imports System.Threading
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' 後續修正的測試：PID 身分綁定、收尾與 netlist 前的中斷、不合法路徑字元、
''' 安裝提示時的 Ctrl+C、install --once 的大括號、空字串選項。
''' </summary>
Public Module FollowUpTests

    ''' <summary>記錄所有 taskkill／netstat 呼叫；taskkill 之後可選擇讓假 Capture「消失」並送出中斷。</summary>
    Private Class HelperRecorder
        Public ReadOnly Calls As New List(Of String)
        Public OnTaskkill As Action

        Public Sub Install()
            Seams.RunHelperFn = Function(psi)
                                    SyncLock Calls
                                        Calls.Add(Path.GetFileName(psi.FileName).ToLowerInvariant() & " " & psi.Arguments)
                                    End SyncLock
                                    If Path.GetFileName(psi.FileName).ToLowerInvariant() = "taskkill.exe" AndAlso OnTaskkill IsNot Nothing Then OnTaskkill()
                                    Return ""
                                End Function
        End Sub

        Public ReadOnly Property Taskkills As List(Of String)
            Get
                SyncLock Calls
                    Return Calls.Where(Function(c) c.StartsWith("taskkill.exe", StringComparison.Ordinal)).ToList()
                End SyncLock
            End Get
        End Property
    End Class

    ' ---- PID 身分綁定 ----

    Sub TestPidIdentityBinding()
        Section("[PID 綁定] 已經不是（或從來不是）本工作階段 Capture 的 PID，絕不交給 taskkill")
        Dim live = StartLongLived()
        Try
            Dim lp = live.Id
            Dim rec As New HelperRecorder()
            rec.Install()

            ' 活著但不是 Capture（行程清單裡沒有它）
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate)
            Check("KillCapture(不是 Capture 的活行程) 回 False（沒有證實它結束）", False, PageTool.KillCapture(lp, 0.0))
            Check("CloseCapture(不是 Capture 的活行程) 回 False", False, PageTool.CloseCapture(lp))
            ' 同名但不同工作階段、或路徑不對
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate) From {
                New CaptureCandidate(lp, PageTool.OwnSessionId + 1, "C:\X\tools\bin\Capture.exe"),
                New CaptureCandidate(lp, PageTool.OwnSessionId, "C:\evil\Capture.exe")}
            Check("KillCapture(別的工作階段／路徑不對) 回 False", False, PageTool.KillCapture(lp, 0.0))
            Check("CloseCapture(別的工作階段／路徑不對) 回 False", False, PageTool.CloseCapture(lp))
            ' 已經結束的行程：清單還宣稱它是 Capture，但握到的 handle 已經結束。
            ' gone 這個 Process 物件一直握著 handle 到檢查完為止，所以這個 PID 不會被別的行程重用：
            ' 產品開到的一定是這個已結束的行程，不是剛好拿到同一個號碼的新行程。
            Dim gone = Process.Start(New ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "PING.EXE"), "-n 1 127.0.0.1") With {
                                     .UseShellExecute = False, .CreateNoWindow = True})
            CheckTrue("短命的行程已結束（握著 handle）", gone.WaitForExit(Patience))
            Dim gp = gone.Id
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate) From {
                New CaptureCandidate(gp, PageTool.OwnSessionId, "C:\X\tools\bin\Capture.exe")}
            Check("KillCapture(已結束的 PID) 回 True", True, PageTool.KillCapture(gp, 0.0))
            Check("CloseCapture(已結束的 PID) 回 True", True, PageTool.CloseCapture(gp))
            gone.Dispose()
            ' 從來不存在的 PID
            Dim never = Integer.MaxValue - 3
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate) From {
                New CaptureCandidate(never, PageTool.OwnSessionId, "C:\X\tools\bin\Capture.exe")}
            Check("KillCapture(從來不存在的 PID) 回 True", True, PageTool.KillCapture(never, 0.0))
            Check("以上全部：taskkill 一次都沒被呼叫", New List(Of String), rec.Taskkills)

            ' 對照：真的是我們的 Capture 時照常送 taskkill。KillCapture 要等握住的 handle 真的結束才回 True，
            ' 所以假的 taskkill 要像真的一樣結束行程；用另一個活行程當受害者，lp 留給下面的自動駕駛測試
            Dim victim = StartLongLived()
            Try
                Dim vp = victim.Id
                Dim alive = True
                Seams.CaptureCandidatesFn = Function()
                                                If alive Then Return New List(Of CaptureCandidate) From {
                                                    New CaptureCandidate(vp, PageTool.OwnSessionId, "C:\X\tools\bin\Capture.exe")}
                                                Return New List(Of CaptureCandidate)
                                            End Function
                rec.OnTaskkill = Sub()
                                     alive = False
                                     victim.Kill()
                                 End Sub
                PageTool.NoteLaunched(ProcessRef.Open(vp))          ' 這次自己啟動的才帶 /T
                ' 期限給 60 秒：行程一結束就回；期限只是為了機器再慢也不會走到 /F
                Check("KillCapture(我們的 Capture) 回 True", True, PageTool.KillCapture(vp, 60.0))
                Check("對照組：taskkill 只送給驗明正身的 PID", New List(Of String) From {"taskkill.exe /PID " & vp.ToString() & " /T"}, rec.Taskkills)
            Finally
                rec.OnTaskkill = Nothing
                PageTool.ForgetLaunched()
                KillQuietly(victim)
            End Try

            ' 對話框自動駕駛：不是我們的 Capture 就一開始就停手
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate)
            Dim p1 = PageTool.NewCapturePilot(lp, "schematic")
            Dim enum1 = 0
            p1.EnumFn = Function(pid)
                            Interlocked.Increment(enum1)
                            Return New List(Of Dialog)
                        End Function
            p1.Start()
            ' 不先 Stop：不是我們的 Capture 時，自動駕駛必須自己結束，而且一次都不列舉
            CheckTrue("NewCapturePilot(不是 Capture) 的自動駕駛自行結束（期限內）",
                      WaitUntil(Function() Not p1.IsAlive, PilotTests.PilotDeadlineMs))
            p1.Stop(0)
            Check("NewCapturePilot(不是 Capture) 一次都沒有列舉對話框", 0, Volatile.Read(enum1))
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate) From {
                New CaptureCandidate(lp, PageTool.OwnSessionId, "C:\X\tools\bin\Capture.exe")}
            Dim p2 = PageTool.NewCapturePilot(lp, "schematic")
            Dim enum2 = 0
            p2.EnumFn = Function(pid)
                            Interlocked.Increment(enum2)
                            Return New List(Of Dialog)
                        End Function
            p2.Start()
            ' 列舉了兩輪以上，代表它通過了「目標還活著」的檢查、正在盯著這個 Capture
            CheckTrue("NewCapturePilot(我們的 Capture) 的自動駕駛在盯著（列舉了兩輪以上）",
                      WaitUntil(Function() Volatile.Read(enum2) >= 2, PilotTests.PilotDeadlineMs))
            p2.Stop(0)
        Finally
            Seams.Reset()
            KillQuietly(live)
        End Try
    End Sub

    ' ---- prune --root 重開驗收時，上一個 Capture 還在結束中 ----

    Sub TestKillWaitsForRealExit()
        Section("[KillCapture] KillCapture 等行程真的結束才回；結束途中讀不到路徑的 Capture 不會讓 --root 重開中止")
        ' 實測（一份頁數很多的大設計）：KillCapture 送出 taskkill 之後，Capture 在結束途中已經讀不到映像路徑，
        ' 先從 CapturePids() 消失；舊版就此回 True，緊接著 EnsureCaptureRoot 的 RootCapturePids 看到這個
        ' 讀不到路徑的 Capture，以「讀不到執行檔路徑」中止（結束碼 2）。
        Dim victim = StartLongLived()
        Dim rec As New HelperRecorder()
        Try
            Dim vp = victim.Id
            Dim killRequested = False
            ' 像真的 Capture：taskkill 之後還要一段時間才結束，這段期間清單裡的映像路徑是空字串
            Seams.CaptureCandidatesFn = Function()
                                            If victim.HasExited Then Return New List(Of CaptureCandidate)
                                            Return New List(Of CaptureCandidate) From {
                                                New CaptureCandidate(vp, PageTool.OwnSessionId, If(killRequested, "", "C:\X\tools\bin\Capture.exe"))}
                                        End Function
            rec.Install()
            rec.OnTaskkill = Sub()
                                 killRequested = True
                                 Dim t As New Thread(Sub()
                                                         Thread.Sleep(1500)
                                                         Try
                                                             victim.Kill()
                                                         Catch ex As Exception
                                                         End Try
                                                     End Sub) With {.IsBackground = True}
                                 t.Start()
                             End Sub
            PageTool.NoteLaunched(ProcessRef.Open(vp))
            Check("KillCapture 回 True", True, PageTool.KillCapture(vp, 60.0))
            PageTool.ForgetLaunched()
            CheckTrue("KillCapture 回 True 時行程已經真的結束", victim.HasExited)
            Check("只送一次溫和的 taskkill（沒有走到 /F）", New List(Of String) From {"taskkill.exe /PID " & vp.ToString() & " /T"}, rec.Taskkills)
            ' --root 重開時的嚴格清單：不會再看到讀不到路徑的 Capture，不會中止
            Dim pids As List(Of Integer) = Nothing
            Dim err As String = Nothing
            Try
                pids = PageTool.RootCapturePids()
            Catch ex As BridgeException
                err = ex.Message
            End Try
            CheckTrue("RootCapturePids 沒有中止", err Is Nothing, err)
            CheckTrue("RootCapturePids 不含已結束的 PID", pids IsNot Nothing AndAlso Not pids.Contains(vp))
        Finally
            rec.OnTaskkill = Nothing
            Seams.Reset()
            KillQuietly(victim)
        End Try
    End Sub

    ''' <summary>受害行程在 1.5 秒後結束（模擬 Capture 收到關閉要求之後還要一段時間才真的結束）。</summary>
    Private Sub KillLater(victim As Process)
        Dim t As New Thread(Sub()
                                Thread.Sleep(1500)
                                Try
                                    victim.Kill()
                                Catch ex As Exception
                                End Try
                            End Sub) With {.IsBackground = True}
        t.Start()
    End Sub

    ''' <summary>--root 的嚴格清單在關閉之後不中止、也不含已結束的 PID。</summary>
    Private Sub CheckRootListClean(tag As String, vp As Integer)
        Dim pids As List(Of Integer) = Nothing
        Dim err As String = Nothing
        Try
            pids = PageTool.RootCapturePids()
        Catch ex As BridgeException
            err = ex.Message
        End Try
        CheckTrue(tag & "：RootCapturePids 沒有中止", err Is Nothing, err)
        CheckTrue(tag & "：RootCapturePids 不含已結束的 PID", pids IsNot Nothing AndAlso Not pids.Contains(vp))
    End Sub

    Sub TestCloseWaitsForRealExit()
        Section("[CloseCapture] CloseCapture 也等行程真的結束才回；結束途中讀不到路徑的 Capture 不會讓下一次 --root 呼叫中止")
        ' 收尾的 CloseCapture 若在 Capture 還在結束時就回 True，緊接著的下一次 --root 呼叫（DLL 連續 Prune、
        ' Scan 後接 Prune、批次檔連跑）會在 RootCapturePids 看到它而中止，跟 KillCapture 的那一項是同一類問題。
        Dim victim = StartLongLived()
        Dim rec As New HelperRecorder()
        Try
            Dim vp = victim.Id
            Dim closeRequested = False
            Seams.CaptureCandidatesFn = Function()
                                            If victim.HasExited Then Return New List(Of CaptureCandidate)
                                            Return New List(Of CaptureCandidate) From {
                                                New CaptureCandidate(vp, PageTool.OwnSessionId, If(closeRequested, "", "C:\X\tools\bin\Capture.exe"))}
                                        End Function
            rec.Install()
            rec.OnTaskkill = Sub()
                                 closeRequested = True
                                 KillLater(victim)
                             End Sub
            Check("CloseCapture 回 True", True, PageTool.CloseCapture(vp))
            CheckTrue("CloseCapture 回 True 時行程已經真的結束", victim.HasExited)
            Check("只送一次 WM_CLOSE（不含 /F，也不含 /T）", New List(Of String) From {"taskkill.exe /PID " & vp.ToString()}, rec.Taskkills)
            CheckRootListClean("CloseCapture", vp)
        Finally
            rec.OnTaskkill = Nothing
            Seams.Reset()
            KillQuietly(victim)
        End Try
    End Sub

    Sub TestKillForceWaitsForRealExit()
        Section("[KillCapture /F] KillCapture 走到 /F 之後也等行程真的結束才回")
        ' WM_CLOSE 被忽略（路徑一直讀得到），期限到了改送 /F；/F 之後行程在結束途中讀不到路徑，1.5 秒後才真的結束
        Dim victim = StartLongLived()
        Dim rec As New HelperRecorder()
        Try
            Dim vp = victim.Id
            Dim forced = False
            Seams.CaptureCandidatesFn = Function()
                                            If victim.HasExited Then Return New List(Of CaptureCandidate)
                                            Return New List(Of CaptureCandidate) From {
                                                New CaptureCandidate(vp, PageTool.OwnSessionId, If(forced, "", "C:\X\tools\bin\Capture.exe"))}
                                        End Function
            rec.Install()
            rec.OnTaskkill = Sub()
                                 Dim calls = rec.Taskkills
                                 If calls.Count > 0 AndAlso calls(calls.Count - 1).EndsWith(" /F", StringComparison.Ordinal) Then
                                     forced = True
                                     KillLater(victim)
                                 End If
                             End Sub
            PageTool.NoteLaunched(ProcessRef.Open(vp))
            Check("KillCapture 回 True", True, PageTool.KillCapture(vp, 1.0))
            PageTool.ForgetLaunched()
            CheckTrue("KillCapture 回 True 時行程已經真的結束", victim.HasExited)
            Check("先 WM_CLOSE、期限到才 /F", New List(Of String) From {"taskkill.exe /PID " & vp.ToString() & " /T",
                                                                     "taskkill.exe /PID " & vp.ToString() & " /T /F"}, rec.Taskkills)
            CheckRootListClean("KillCapture /F", vp)
        Finally
            rec.OnTaskkill = Nothing
            Seams.Reset()
            KillQuietly(victim)
        End Try
    End Sub

    Sub TestInstallPromptHoldsIdentity()
        Section("[PID 綁定] install 在確認提示期間 Capture 換人：之後不會對那個 PID 送 taskkill，也不重開")
        Dim live = StartLongLived()
        Dim tmp = NewTmp("page_tool_vb_fu_")
        Try
            Dim lp = live.Id
            Dim root = MakeInstall(Path.Combine(tmp, "Cadence", "SPB_A"), autoload:=True)
            Dim rootExe = Path.Combine(root, "tools", "bin", "Capture.exe")
            Seams.InstallDirOverride = Path.Combine(tmp, "LocalAppData", "OrcadPageTool")
            Seams.InstallPatterns = {Path.Combine(tmp, "Cadence", "*")}
            Seams.LaunchHook = Sub(exe) Throw New TripwireException("launch")
            Seams.ConnectFn = Function(h, p, t)
                                  Throw New TripwireException("connect")
                              End Function
            Dim isCapture = True
            Seams.CaptureCandidatesFn = Function()
                                            If isCapture Then Return New List(Of CaptureCandidate) From {
                                                New CaptureCandidate(lp, PageTool.OwnSessionId, rootExe)}
                                            Return New List(Of CaptureCandidate)
                                        End Function
            Seams.HeldImageFn = Function(pid, img) rootExe
            Seams.BridgePidFn = Function() lp
            Dim ensureCalls = 0
            Seams.EnsureCaptureFn = Function(pt, w, r, e)
                                        ensureCalls += 1
                                        Return New CaptureSession(4321, New DialogPilot(ProcessRef.Open(0), pt, 1.0))
                                    End Function
            Dim rec As New HelperRecorder()
            rec.Install()
            Dim asks = 0
            Seams.ReadLineFn = Function()
                                   asks += 1
                                   If asks = 2 Then isCapture = False       ' 使用者在提示期間把 Capture 關了
                                   Return "yes"
                               End Function
            Dim res = RunMain("install", "--root", root)
            Check("install exit 0", 0, res.Item1)
            Check("問了兩次（安裝確認、重開確認）", 2, asks)
            Check("提示期間 Capture 換人：taskkill 一次都沒送", New List(Of String), rec.Taskkills)
            Check("提示期間 Capture 換人：不接著 EnsureCapture", 0, ensureCalls)
            CheckTrue("提示期間 Capture 換人：請使用者自行重開", res.Item2.Contains(CheckLater), res.Item2)
        Finally
            Seams.Reset()
            KillQuietly(live)
            RmTree(tmp)
        End Try
    End Sub

    ' ---- 收尾與 netlist 前的中斷 ----

    ''' <summary>
    ''' 假的 Capture 環境：PruneImpl 全程走得完（掃描、刪除、存檔、重開驗收），全部經由注入點。
    ''' 「Capture」是一個活著的 ping 行程，行程清單注入點宣稱它是 Capture。
    ''' </summary>
    Private Class FakeCaptureEnv
        Implements IDisposable
        Public ReadOnly Live As Process = StartLongLived()
        Public ReadOnly Tmp As String = NewTmp("page_tool_vb_fu_")
        Public ReadOnly Dsn As String
        Public ReadOnly Cts As New CancellationTokenSource()
        Public ReadOnly Launches As New List(Of String)
        Public CaptureAlive As Boolean = True
        Public OnScan As Action
        Public CandidateCalls As Integer
        Private _pruned As Boolean

        Public Sub New()
            Dsn = MakeDsn(Path.Combine(Tmp, "dsn"), "flow.DSN", 4096)
            Dim lp = Live.Id
            Dim fwd = Dsn.Replace("\", "/")
            Seams.CaptureCandidatesFn = Function()
                                            Interlocked.Increment(CandidateCalls)
                                            If CaptureAlive Then Return New List(Of CaptureCandidate) From {
                                                New CaptureCandidate(lp, PageTool.OwnSessionId, "C:\X\tools\bin\Capture.exe")}
                                            Return New List(Of CaptureCandidate)
                                        End Function
            Seams.EnsureBridgeFn = Function(pt, rt)
                                       PageTool.NoteLaunched(ProcessRef.Open(lp))      ' 當成這次自己啟動的 Capture
                                       Return New CaptureSession(lp, New DialogPilot(ProcessRef.Open(0), pt, 1.0))
                                   End Function
            Seams.EnsureCaptureFn = Function(pt, w, r, e) New CaptureSession(lp, New DialogPilot(ProcessRef.Open(0), pt, 1.0))
            Seams.KillCaptureFn = Function(pid, t) True
            Seams.BridgePidFn = Function() lp          ' 重開驗收之前要確認 bridge 屬於這個 Capture
            Seams.ConnectFn = Function(h, p, t)
                                  Throw New TripwireException("connect")
                              End Function
            Seams.LaunchHook = Sub(exe)
                                   SyncLock Launches
                                       Launches.Add(exe)
                                   End SyncLock
                                   Throw New TripwireException("launch " & exe)
                               End Sub
            Seams.TclFn = Function(s, t)
                              If s.StartsWith("::pp::whichdesign", StringComparison.Ordinal) Then Return fwd
                              If s.StartsWith("::pp::scan", StringComparison.Ordinal) Then
                                  If OnScan IsNot Nothing Then OnScan()
                                  Dim keep = "SCH" & ChrW(&H1F) & "KEEP_01" & ChrW(&H1F) & "3" & ChrW(&H1F) & "5" & ChrW(&H1F) & "1"
                                  If _pruned Then Return keep
                                  Return keep & vbLf & "SCH" & ChrW(&H1F) & "DROP_ME" & ChrW(&H1F) & "1" & ChrW(&H1F) & "1" & ChrW(&H1F) & "0"
                              End If
                              If s.StartsWith("::pp::prune", StringComparison.Ordinal) Then
                                  _pruned = True
                                  Return "1" & ChrW(&H1F) & "0" & ChrW(&H1F)
                              End If
                              If s.StartsWith("::pp::save", StringComparison.Ordinal) Then
                                  File.AppendAllText(Dsn, "saved")     ' 存檔後磁碟檔真的變了
                                  Return "1" & ChrW(&H1F) & "1"
                              End If
                              Return ""
                          End Function
            PageTool.CancelToken = Cts.Token
        End Sub

        Public Sub Dispose() Implements IDisposable.Dispose
            Seams.Reset()
            KillQuietly(Live)
            RmTree(Tmp)
        End Sub
    End Class

    Sub TestCancelDuringFinalClose()
        Section("[中斷] 收尾（溫和關閉）期間按 Ctrl+C：回 130、印中斷說明、pstswp 從未啟動")
        For Each mode In {"close-wait", "closed-first-poll"}
            Using env As New FakeCaptureEnv()
                Dim rec As New HelperRecorder()
                Dim callsAtCancel = -1
                Dim sinceCancel As New Stopwatch()
                rec.OnTaskkill = Sub()
                                     callsAtCancel = Volatile.Read(env.CandidateCalls)
                                     sinceCancel.Start()
                                     env.Cts.Cancel()
                                     If mode = "closed-first-poll" Then env.CaptureAlive = False
                                 End Sub
                rec.Install()
                Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist")
                sinceCancel.Stop()
                Check(mode & ": exit 130", 130, res.Item1)
                CheckTrue(mode & ": 印出中斷說明", res.Item2.Contains("中斷。若尚未存檔，磁碟上的設計沒有受影響。"), res.Item2)
                CheckTrue(mode & ": 收尾的溫和關閉有送出", rec.Taskkills.Count = 1 AndAlso Not rec.Taskkills(0).Contains("/F"), rec.Taskkills)
                CheckTrue(mode & ": 最終驗收有跑到（中斷發生在收尾）", res.Item2.Contains("最終驗收 PASS"), res.Item2)
                Check(mode & ": pstswp 從未啟動", New List(Of String), env.Launches)
                CheckTrue(mode & ": 沒有建立 netlist 輸出資料夾", Not Directory.Exists(Path.Combine(Path.GetDirectoryName(env.Dsn), "allegro")))
                ' 1.2.1 起關閉等待看的是握住的 handle（每 0.5 秒、最多 30 秒），不再查行程清單，
                ' 所以「之後查行程清單的次數」只證明沒有重新開始查清單；中斷後要很快停，另外用時間判斷。
                ' 期限 10 秒遠小於收尾的 30 秒：真的沒停的話會等滿 30 秒，機器再慢也分得出來。
                Dim pollsAfter = Volatile.Read(env.CandidateCalls) - callsAtCancel
                CheckTrue(mode & ": 中斷後沒有繼續查行程清單（< 5 次）", callsAtCancel >= 0 AndAlso pollsAfter < 5, pollsAfter)
                CheckTrue(mode & ": 中斷後沒有繼續等 Capture 關閉（< 10 秒；收尾期限 30 秒）", sinceCancel.IsRunning = False AndAlso sinceCancel.Elapsed.TotalSeconds < 10, sinceCancel.Elapsed.TotalSeconds)
            End Using
        Next

        ' DLL：Prune 以 OperationCanceledException 結束
        Using env As New FakeCaptureEnv()
            Dim rec As New HelperRecorder()
            rec.OnTaskkill = Sub() env.Cts.Cancel()
            rec.Install()
            Dim ex = Catching(Sub() PageTool.Prune(env.Dsn, KeepPattern, save:=True, netlist:=True, verbose:=False))
            CheckTrue("DLL Prune：以 OperationCanceledException 結束", TypeOf ex Is OperationCanceledException, ex)
            Check("DLL Prune：pstswp 從未啟動", New List(Of String), env.Launches)
        End Using

        ' dry run（Scan，--keep-open 不做收尾關閉）：掃描期間按下 Ctrl+C，照樣回 130
        Using env As New FakeCaptureEnv()
            env.OnScan = Sub() env.Cts.Cancel()
            Dim rec As New HelperRecorder()
            rec.Install()
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open")
            Check("dry run --keep-open：exit 130", 130, res.Item1)
            CheckTrue("dry run：沒有印出 DRY RUN 結束", Not res.Item2.Contains("DRY RUN 結束"), res.Item2)
        End Using
    End Sub

    Sub TestCancelBeforeNetlistLaunch()
        Section("[中斷] 中斷已經發生時，NetlistCore 不啟動 pstswp")
        Dim d = NewTmp("page_tool_vb_fu_")
        Dim cts As New CancellationTokenSource()
        Dim launches As New List(Of String)
        Try
            Dim root = MakeInstall(Path.Combine(d, "install"))
            Dim dsn = MakeDsn(Path.Combine(d, "dsn"), "c.DSN")
            Dim outDir = Path.Combine(d, "dsn", "allegro")
            Seams.LaunchHook = Sub(exe) launches.Add(exe)
            PageTool.CancelToken = cts.Token
            cts.Cancel()
            Dim ex = Catching(Sub() PageTool.NetlistCore(dsn, outDir, Nothing, root, 30.0, False, NetlistTests.FakeArgv0()))
            CheckTrue("已中斷：OperationCanceledException", TypeOf ex Is OperationCanceledException, ex)
            Check("已中斷：pstswp 從未啟動", New List(Of String), launches)
            CheckTrue("已中斷：沒有建立輸出資料夾", Not Directory.Exists(outDir))

            ' 複製暫存 DSN 的時候才中斷：啟動前最後一次檢查擋下
            Dim cts2 As New CancellationTokenSource()
            PageTool.CancelToken = cts2.Token
            Dim tmpDirs As New List(Of String)
            Seams.TempCreatedHook = Sub(p) tmpDirs.Add(p)
            Seams.CopyFileFn = Sub(s, t)
                                   File.Copy(s, t, True)
                                   cts2.Cancel()
                               End Sub
            ex = Catching(Sub() PageTool.NetlistCore(dsn, outDir, Nothing, root, 30.0, False, NetlistTests.FakeArgv0()))
            CheckTrue("複製時中斷：OperationCanceledException", TypeOf ex Is OperationCanceledException, ex)
            Check("複製時中斷：pstswp 從未啟動", New List(Of String), launches)
            CheckTrue("複製時中斷：暫存資料夾已刪除", tmpDirs.Count = 1 AndAlso Not Directory.Exists(tmpDirs(0)), tmpDirs)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- 不合法路徑字元 ----

    Sub TestOddPathCharacters()
        Section("[路徑字元] .NET 拒絕的路徑字元：跟 Python 一樣報 BridgeError（exit 2），不是未預期的錯誤")
        Dim d = NewTmp("page_tool_vb_fu_")
        Try
            Dim root = MakeInstall(Path.Combine(d, "install"))
            Dim dsn = MakeDsn(Path.Combine(d, "dsn"), "d.DSN")
            Dim tw As New Tripwires("find_installs", "copy", "run", "ensure_bridge", "ensure_capture", "install", "kill")
            Dim r = RunMain("netlist", dsn, "--root", root, "--out", "a|b")
            Check("netlist --out ""a|b"" -> exit 2", 2, r.Item1)
            CheckTrue("  訊息：無法建立輸出資料夾", r.Item2.Contains("錯誤：無法建立輸出資料夾 a|b"), r.Item2)
            r = RunMain("netlist", dsn, "--root", root, "--cfg", "a|b")
            Check("netlist --cfg ""a|b"" -> exit 2", 2, r.Item1)
            CheckTrue("  訊息：找不到 cfg 檔", r.Item2.Contains("錯誤：找不到 cfg 檔：a|b"), r.Item2)
            r = RunMain("netlist", dsn, "--root", "a|b")
            Check("netlist --root ""a|b"" -> exit 2", 2, r.Item1)
            CheckTrue("  訊息：--root 指定的路徑不存在", r.Item2.Contains("錯誤：--root 指定的路徑不存在：a|b"), r.Item2)
            Check("以上都沒有啟動任何行程", New List(Of String), tw.Calls)
            Seams.Reset()

            ' install／uninstall --root "a|b"（隔離的假安裝）
            Seams.InstallDirOverride = Path.Combine(d, "LocalAppData", "OrcadPageTool")
            Seams.InstallPatterns = {Path.Combine(d, "Cadence", "*")}
            Seams.CapturePidsFn = Function() New List(Of Integer)
            Seams.KillCaptureFn = Function(pid, t)
                                      Throw New TripwireException("kill")
                                  End Function
            Seams.EnsureCaptureFn = Function(pt, w, rr, e)
                                        Throw New TripwireException("ensure_capture")
                                    End Function
            r = RunMain("install", "--yes", "--root", "a|b")
            Check("install --root ""a|b"" -> exit 2", 2, r.Item1)
            CheckTrue("  訊息：不是有效的安裝根目錄", r.Item2.Contains("a|b 底下沒有 tools\bin\Capture.exe，不是有效的安裝根目錄"), r.Item2)
            CheckTrue("  沒有寫任何 payload", Not Directory.Exists(Path.Combine(d, "LocalAppData")))
            Directory.CreateDirectory(Seams.InstallDirOverride)
            File.WriteAllText(Path.Combine(Seams.InstallDirOverride, "capbridge.tcl"), "payload")
            r = RunMain("uninstall", "--root", "a|b")
            Check("uninstall --root ""a|b"" -> exit 2（和 Python 版相同，不當成比不到）", 2, r.Item1)
            CheckTrue("  說明不是有效的路徑，沒有移除任何東西", r.Item2.Contains("不是有效的路徑，沒有移除任何東西：a|b"), r.Item2)
            CheckTrue("  payload 還在", File.Exists(Path.Combine(Seams.InstallDirOverride, "capbridge.tcl")))
            Seams.Reset()

            ' prune：驗收已通過，netlist-dir 不合法 -> 收進報表，CLI 回 1 並印備份與重跑指令
            Dim capExe = Path.Combine(root, "tools", "bin", "Capture.exe")
            Seams.PruneImplFn = Function(a)
                                    Dim rep As New PruneReport With {.Verified = True, .Saved = True, .CaptureExe = capExe,
                                                                     .Backup = "FAKE_backup_20260101_000000.DSN"}
                                    rep.Dropped.Add(New Page("SCH", "P", 1, 1, False))
                                    Return rep
                                End Function
            tw = New Tripwires("find_installs", "copy", "run", "ensure_bridge", "ensure_capture", "install", "kill")
            Dim apiRep = PageTool.Prune(dsn, KeepPattern, save:=True, netlist:=True, netlistDir:="a|b", verbose:=False)
            CheckTrue("DLL Prune：沒有拋例外，Netlist.Ok=False", apiRep.Netlist IsNot Nothing AndAlso Not apiRep.Netlist.Ok)
            CheckTrue("DLL Prune：錯誤內容說明輸出資料夾", apiRep.Netlist IsNot Nothing AndAlso apiRep.Netlist.Errors.Contains("無法建立輸出資料夾"),
                      If(apiRep.Netlist Is Nothing, "", apiRep.Netlist.Errors))
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--netlist-dir", "a|b")
            Check("CLI prune --netlist-dir ""a|b"" -> exit 1", 1, r.Item1)
            CheckTrue("  印出備份那一行", r.Item2.Contains("要退回原狀就用備份：FAKE_backup_20260101_000000.DSN"), r.Item2)
            CheckTrue("  印出本次 Capture.exe", r.Item2.Contains("本次使用的 Capture.exe：" & capExe), r.Item2)
            CheckTrue("  印出含 --out 的重跑指令", r.Item2.Contains("重跑：orcad_page_tool.exe netlist """ & dsn & """ --root """ & root & """ --out ""a|b"""), r.Item2)
            Check("  沒有啟動任何行程", New List(Of String), tw.Calls)

            ' 驗收通過後，netlist 拋出任何例外（中斷以外）都收進報表
            Seams.NetlistForPruneFn = Function(a, b, c, e, v)
                                          Throw New InvalidOperationException("unexpected（測試注入）")
                                      End Function
            apiRep = PageTool.Prune(dsn, KeepPattern, save:=True, netlist:=True, verbose:=False)
            CheckTrue("DLL Prune：任何例外都變成 Netlist.Ok=False",
                      apiRep.Netlist IsNot Nothing AndAlso Not apiRep.Netlist.Ok AndAlso apiRep.Netlist.Errors.Contains("unexpected"))
            Seams.NetlistForPruneFn = Function(a, b, c, e, v)
                                          Throw New OperationCanceledException()
                                      End Function
            Dim ex = Catching(Sub() PageTool.Prune(dsn, KeepPattern, save:=True, netlist:=True, verbose:=False))
            CheckTrue("DLL Prune：中斷照樣往外傳", TypeOf ex Is OperationCanceledException, ex)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- 安裝提示時的 Ctrl+C ----

    Sub TestCtrlCAtInstallPrompt()
        Section("[Ctrl+C] 在 install 的確認提示按 Ctrl+C：回 130，不是未預期的錯誤")
        Dim d = NewTmp("page_tool_vb_fu_")
        Try
            Dim root = MakeInstall(Path.Combine(d, "Cadence", "SPB_A"), autoload:=True)
            Seams.InstallDirOverride = Path.Combine(d, "LocalAppData", "OrcadPageTool")
            Seams.InstallPatterns = {Path.Combine(d, "Cadence", "*")}
            Seams.CapturePidsFn = Function() New List(Of Integer)
            Dim before = Listing(d)

            ' 中斷訊號先到，主控台讀取回 Nothing
            Dim cts As New CancellationTokenSource()
            PageTool.CancelToken = cts.Token
            Seams.ReadLineFn = Function()
                                   cts.Cancel()
                                   Return Nothing
                               End Function
            Dim r = RunMain("install", "--root", root)
            Check("Ctrl+C（訊號先到）-> exit 130", 130, r.Item1)
            CheckTrue("  印出中斷說明", r.Item2.Contains("中斷。若尚未存檔，磁碟上的設計沒有受影響。"), r.Item2)
            Check("  沒有寫入任何檔案", before, Listing(d))

            ' 主控台讀取停在提示上（seam 擋在測試控制的事件上）；Ctrl+C 的處理在另一個執行緒送出訊號，
            ' 之後讀取才回 Nothing。順序由測試決定，沒有競態。
            Dim cts2 As New CancellationTokenSource()
            PageTool.CancelToken = cts2.Token
            Dim entered As New ManualResetEventSlim(False)
            Dim release As New ManualResetEventSlim(False)
            Seams.ReadLineFn = Function()
                                   entered.Set()
                                   release.Wait(Patience)
                                   Return Nothing
                               End Function
            Dim handler As New Thread(Sub()
                                          entered.Wait(Patience)
                                          cts2.Cancel()          ' 像 Ctrl+C 處理常式那樣送出中斷
                                          release.Set()          ' 然後主控台讀取才回 Nothing
                                      End Sub)
            handler.IsBackground = True
            handler.Start()
            r = RunMain("install", "--root", root)
            Check("Ctrl+C（讀取停在提示時送出訊號，之後讀取回 Nothing）-> exit 130", 130, r.Item1)

            ' 真的 EOF（沒有中斷）：維持原本的 EOF 行為（交給 Program.Main 印未預期的錯誤、回 1）
            PageTool.CancelToken = New CancellationTokenSource().Token
            Seams.ReadLineFn = Function() Nothing
            Dim ex = Catching(Sub() RunMain("install", "--root", root))
            CheckTrue("EOF（沒有中斷）-> EndOfStreamException", TypeOf ex Is EndOfStreamException, ex)
            Check("  沒有寫入任何檔案", before, Listing(d))
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- install --once 的大括號 ----

    Sub TestInstallOnceRejectsBraces()
        Section("[install --once] install --once：DLL 所在路徑含大括號就拒絕（exit 2），不印 source 指令")
        Dim d = NewTmp("page_tool_vb_fu_")
        Try
            Dim braced = Path.Combine(d, "x}y")
            Directory.CreateDirectory(braced)
            File.WriteAllText(Path.Combine(braced, "capbridge.tcl"), "payload")
            Seams.AssemblyDirOverride = braced
            Dim r = RunMain("install", "--once")
            Check("exit 2", 2, r.Item1)
            CheckTrue("訊息與安裝時的 payload 檢查相同", r.Item2.Contains("錯誤：payload 路徑含有大括號，無法安全地寫進 shim 的 Tcl：" & Path.Combine(braced, "capbridge.tcl")), r.Item2)
            CheckTrue("沒有印出 source 指令", Not r.Item2.Contains("source {"), r.Item2)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- 空字串選項 ----

    Sub TestEmptyOptionValues()
        Section("[空字串選項] --netlist-dir／--netlist-cfg 給空字串：跟 Python 一樣當作沒給")
        Dim d = NewTmp("page_tool_vb_fu_")
        Try
            Dim dsn = MakeDsn(d, "e.DSN")
            Dim tw As New Tripwires()
            Seams.ScanFn = Function(a, b, c, e, f, rt) New List(Of Page)
            Dim r = RunMain("prune", dsn, "--pattern", KeepPattern, "--netlist-dir", "")
            Check("dry run 加 --netlist-dir """" -> exit 0", 0, r.Item1)
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--netlist-cfg=")
            Check("dry run 加 --netlist-cfg= -> exit 0", 0, r.Item1)
            Dim seen As PruneArgs = Nothing
            Seams.PruneFn = Function(a)
                                seen = a
                                Return New PruneReport With {.Verified = True}
                            End Function
            r = RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--save", "--netlist", "--netlist-cfg", "")
            Check("--netlist-cfg """" 不在參數檢查就被擋 -> 交給 Prune", 0, r.Item1)
            CheckTrue("  Prune 收到空的 netlistCfg", seen IsNot Nothing AndAlso seen.NetlistCfg = "")
            Check("  沒有碰到任何 tripwire", New List(Of String), tw.Calls)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
    End Sub

    ' ---- 重開驗收與 install 驗證：誰開的 Capture、送什麼、怎麼算結束（與 mock/page_tool_root_test.py 的 test_reopen_*、test_install_verify 對應）----

    Private Const Unverified As String = "已存檔，尚未從磁碟驗收"
    Private Const CheckLater As String = "請自行重開 Capture，再用 check 驗證"
    Private Const OddExe As String = "C:\Games\Capture.exe"

    ''' <summary>
    ''' 兩套假的 Cadence，「Capture」是活著的 ping 行程。EnsureCapture、KillCapture 與 CloseCapture 都是真的，
    ''' 只有 taskkill、行程清單、執行檔路徑、存檔問句、bridge 與關閉的期限是假的。
    ''' Stubborn：收到溫和關閉不會結束，只有 /F 有效。Prompt：收到溫和關閉之後跳出存檔問句。
    ''' </summary>
    Private Class ReopenEnv
        Implements IDisposable
        Public ReadOnly Tmp As String = NewTmp("page_tool_vb_reopen_")
        Public ReadOnly RootA As String
        Public ReadOnly RootB As String
        Public ReadOnly Dsn As String
        Public ReadOnly LockFile As String
        Public ReadOnly Procs As New Dictionary(Of Integer, Process)
        Public ReadOnly Exes As New Dictionary(Of Integer, String)
        Public ReadOnly Running As New List(Of Integer)
        ''' <summary>不在本工作階段的行程：PID -&gt; 工作階段；沒列在這裡的都算本工作階段。</summary>
        Public ReadOnly Sessions As New Dictionary(Of Integer, Integer)
        Public Owner As Integer
        Public Stubborn As Boolean
        Public Prompt As Boolean
        ''' <summary>False：列不出行程（跟 RealCaptureCandidates 失敗時一樣回空清單）。</summary>
        Public ListOk As Boolean = True
        Public ReadOnly Taskkills As New List(Of String)
        Public ReadOnly Launches As New List(Of String)
        Public ReadOnly LaunchedPids As New List(Of Integer)
        Public ReadOnly LocksAtLaunch As New List(Of Boolean)
        ''' <summary>啟動後 bridge 的持有者（參數是新 Capture 的 PID）；預設就是它自己。</summary>
        Public OnLaunch As Func(Of Integer, Integer)
        Public OnSave As Action
        Private _pruned As Boolean

        Public Sub New(Optional stubborn As Boolean = False, Optional prompt As Boolean = False)
            Me.Stubborn = stubborn OrElse prompt
            Me.Prompt = prompt
            RootA = MakeInstall(Path.Combine(Tmp, "Cadence", "SPB_17.2"), autoload:=True)
            RootB = MakeInstall(Path.Combine(Tmp, "Cadence", "SPB_17.4"), autoload:=True)
            Dsn = MakeDsn(Path.Combine(Tmp, "dsn"), "close.DSN", 4096)
            LockFile = Dsn & "lck"
            Seams.InstallDirOverride = Path.Combine(Tmp, "LocalAppData", "OrcadPageTool")
            Seams.InstallPatterns = {Path.Combine(Tmp, "Cadence", "*")}
            Seams.CloseTimeoutS = 1.0
            Seams.SavePromptFn = Function(pid) Me.Prompt AndAlso Taskkills.Count > 0
            Seams.CaptureCandidatesFn = Function()
                                            Dim out As New List(Of CaptureCandidate)
                                            If ListOk Then
                                                For Each p In Running
                                                    Dim sid = PageTool.OwnSessionId
                                                    If Sessions.ContainsKey(p) Then sid = Sessions(p)
                                                    out.Add(New CaptureCandidate(p, sid, Exes(p)))
                                                Next
                                            End If
                                            Return out
                                        End Function
            Seams.ProcessExeFn = Function(pid)
                                     Dim e As String = Nothing
                                     Return If(Exes.TryGetValue(pid, e), e, "")
                                 End Function
            Seams.HeldImageFn = Function(pid, img)
                                    Dim e As String = Nothing
                                    Return If(Exes.TryGetValue(pid, e), e, "")
                                End Function
            Seams.BridgePidFn = Function() Owner
            Seams.BridgeAliveFn = Function(t) Owner <> 0
            Seams.ConnectFn = Function(h, p, t)
                                  Throw New TripwireException("connect")
                              End Function
            Seams.LaunchCaptureFn = Function(exe)
                                        Launches.Add(exe)
                                        LocksAtLaunch.Add(File.Exists(LockFile))
                                        Dim pid = AddProc(exe)
                                        LaunchedPids.Add(pid)
                                        Owner = If(OnLaunch Is Nothing, pid, OnLaunch(pid))
                                        Return pid
                                    End Function
            Seams.RunHelperFn = Function(psi)
                                    If Path.GetFileName(psi.FileName).ToLowerInvariant() <> "taskkill.exe" Then
                                        Throw New TripwireException("run_helper " & psi.FileName)
                                    End If
                                    Taskkills.Add(psi.Arguments)
                                    If psi.Arguments.EndsWith("/F", StringComparison.Ordinal) OrElse Not Me.Stubborn Then
                                        EndProc(Integer.Parse(psi.Arguments.Split(" "c)(1), Globalization.CultureInfo.InvariantCulture))
                                    End If
                                    Return ""
                                End Function
            Dim fwd = Dsn.Replace("\", "/")
            Dim sep = ChrW(&H1F)
            Seams.TclFn = Function(s, t)
                              If s.StartsWith("Open {", StringComparison.Ordinal) AndAlso Not File.Exists(LockFile) Then
                                  File.WriteAllText(LockFile, "")
                              End If
                              If s.StartsWith("::pp::whichdesign", StringComparison.Ordinal) Then Return fwd
                              If s.StartsWith("::pp::scan", StringComparison.Ordinal) Then
                                  Dim keep = "SCH" & sep & "KEEP_01" & sep & "3" & sep & "5" & sep & "1"
                                  If _pruned Then Return keep
                                  Return keep & vbLf & "SCH" & sep & "DROP_ME" & sep & "1" & sep & "1" & sep & "0"
                              End If
                              If s.StartsWith("::pp::prune", StringComparison.Ordinal) Then
                                  _pruned = True
                                  Return "1" & sep & "0" & sep
                              End If
                              If s.StartsWith("::pp::save", StringComparison.Ordinal) Then
                                  File.AppendAllText(Dsn, "saved")
                                  If OnSave IsNot Nothing Then OnSave()
                                  Return "1" & sep & "1"
                              End If
                              Return ""
                          End Function
        End Sub

        Public Function AddProc(exe As String) As Integer
            Dim p = StartLongLived()
            Procs(p.Id) = p
            Exes(p.Id) = exe
            Running.Add(p.Id)
            Return p.Id
        End Function

        Public Function AddRunning(root As String, Optional own As Boolean = False) As Integer
            Dim pid = AddProc(CaptureExeOf(root))
            If own Then Owner = pid
            Return pid
        End Function

        ''' <summary>在別的工作階段執行的 Capture。</summary>
        Public Function AddOtherSession(root As String) As Integer
            Dim pid = AddProc(CaptureExeOf(root))
            Sessions(pid) = PageTool.OwnSessionId + 1
            Return pid
        End Function

        Public Sub EndProc(pid As Integer)
            Procs(pid).Kill()
            Procs(pid).WaitForExit(Patience)
            Running.Remove(pid)
            If Owner = pid Then Owner = 0
        End Sub

        Public Shared Function CaptureExeOf(root As String) As String
            Return Path.Combine(root, "tools", "bin", "Capture.exe")
        End Function

        Public Sub WriteShim(root As String)
            File.WriteAllBytes(Path.Combine(root, PageTool.ShimRel), New UTF8Encoding(False).GetBytes(PageTool.ShimBody(PageTool.InstalledTcl)))
        End Sub

        Public Function Commit(ParamArray extra As String()) As Tuple(Of Integer, String, String)
            Dim argv As New List(Of String) From {"prune", Dsn, "--pattern", KeepPattern, "--commit", "--save"}
            argv.AddRange(extra)
            Return RunMain(argv.ToArray())
        End Function

        Public Sub Dispose() Implements IDisposable.Dispose
            Seams.Reset()
            For Each p In Procs.Values
                KillQuietly(p)
            Next
            RmTree(Tmp)
        End Sub
    End Class

    ''' <summary>已存檔、沒有驗收：結束碼 1、有說明、鎖檔還在、沒有再啟動，也沒有驗收結果。</summary>
    Private Sub CheckUnverified(tag As String, env As ReopenEnv, res As Tuple(Of Integer, String, String), launches As Integer)
        Check(tag & "：結束碼 1", 1, res.Item1)
        CheckTrue(tag & "：訊息說明已存檔但尚未從磁碟驗收", res.Item2.Contains(Unverified), res.Item2)
        CheckTrue(tag & "：沒有印出最終驗收", Not res.Item2.Contains("最終驗收"), res.Item2)
        Check(tag & "：沒有重開 Capture", launches, env.Launches.Count)
        CheckTrue(tag & "：鎖檔沒有清", File.Exists(env.LockFile))
    End Sub

    Sub TestReopenAttached()
        Section("[重開驗收] 接上原本就開著的 Capture：只送一次溫和關閉，沒有 /F 也沒有 /T")
        For Each how In {"normal", "stubborn", "prompt"}
            Using env As New ReopenEnv(stubborn:=(how = "stubborn"), prompt:=(how = "prompt"))
                env.WriteShim(env.RootA)
                Dim pid = env.AddRunning(env.RootA, own:=True)
                ' normal 加 --keep-open：收尾不關，只看重開驗收那一次
                Dim res = If(how = "normal", env.Commit("--keep-open"), env.Commit())
                Check(how & "：只送一次溫和關閉，不含 /F 與 /T", New List(Of String) From {"/PID " & pid.ToString()}, env.Taskkills)
                If how = "normal" Then
                    Check(how & "：結束碼 0", 0, res.Item1)
                    Check(how & "：重開的是同一支 Capture.exe", New List(Of String) From {ReopenEnv.CaptureExeOf(env.RootA)}, env.Launches)
                    CheckTrue(how & "：最終驗收 PASS", res.Item2.Contains("最終驗收 PASS"), res.Item2)
                Else
                    CheckUnverified(how, env, res, 0)
                    CheckTrue(how & "：那個 Capture 還在", Not env.Procs(pid).HasExited)
                End If
            End Using
        Next
        Using env As New ReopenEnv(stubborn:=True)
            env.WriteShim(env.RootA)
            env.AddRunning(env.RootA, own:=True)
            Dim ran = 0
            Seams.NetlistForPruneFn = Function(a, b, c, e, v)
                                          ran += 1
                                          Return New NetlistReport()
                                      End Function
            Dim out = ""
            Dim rep As PruneReport = Nothing
            out = CaptureOut(Sub() rep = PageTool.Prune(env.Dsn, KeepPattern, save:=True, netlist:=True))
            CheckTrue("DLL Prune：Saved=True、Verified=False、VerifySkipped=True", rep.Saved AndAlso Not rep.Verified AndAlso rep.VerifySkipped, rep)
            Check("DLL Prune：沒有驗收就不產生 netlist", 0, ran)
            CheckTrue("DLL Prune：說明原因", out.Contains("還沒有從磁碟驗收，不產生 netlist"), out)
        End Using
    End Sub

    Sub TestReopenLaunched()
        Section("[重開驗收] 這次自己啟動的 Capture：照舊先溫和、逾時才 /F；跳出存檔問句就不送 /F")
        For Each how In {"stubborn", "prompt"}
            Using env As New ReopenEnv(stubborn:=(how = "stubborn"), prompt:=(how = "prompt"))
                env.WriteShim(env.RootA)
                Dim res = env.Commit("--keep-open")
                Dim pid = env.LaunchedPids(0).ToString()
                Dim want As New List(Of String) From {"/PID " & pid & " /T"}
                If how = "stubborn" Then want.Add("/PID " & pid & " /T /F")
                Check(how & "：taskkill 的參數", want, env.Taskkills)
                If how = "prompt" Then
                    CheckUnverified(how, env, res, 1)
                Else
                    Check(how & "：結束碼 0", 0, res.Item1)
                    Check(how & "：啟動兩次（含重開）", 2, env.Launches.Count)
                End If
            End Using
        Next
    End Sub

    Sub TestReopenIdentity()
        Section("[重開驗收] 分不出是誰開的就當成使用者的：中途換成別的 PID、上一次操作啟動的")
        Using env As New ReopenEnv(stubborn:=True)
            env.WriteShim(env.RootA)
            Dim other = 0
            env.OnLaunch = Function(pid)
                               other = env.AddRunning(env.RootA)
                               Return other
                           End Function
            Dim res = env.Commit()
            Check("中途換成別的 PID：只對那一個送一次溫和關閉", New List(Of String) From {"/PID " & other.ToString()}, env.Taskkills)
            CheckUnverified("中途換成別的 PID", env, res, 1)
        End Using
        Using env As New ReopenEnv(stubborn:=True)
            env.WriteShim(env.RootA)
            Dim sess As CaptureSession = Nothing
            CaptureOut(Sub() sess = PageTool.EnsureBridge())
            Dim res = env.Commit()
            Check("上一次操作啟動的：只送一次溫和關閉", New List(Of String) From {"/PID " & sess.Pid.ToString()}, env.Taskkills)
            CheckUnverified("上一次操作啟動的", env, res, 1)
            sess.Pilot.Stop(0)
        End Using
    End Sub

    Sub TestReopenUnconfirmed()
        Section("[重開驗收] 列不出行程、認不出行程：不送 taskkill、算沒關掉，不清鎖檔也不重開")
        For Each how In {"列不出行程", "執行檔不是 Capture"}
            Using env As New ReopenEnv()
                env.WriteShim(env.RootA)
                Dim pid = env.AddRunning(env.RootA, own:=True)
                Dim listFails = (how = "列不出行程")
                env.OnSave = Sub()
                                 If listFails Then
                                     env.ListOk = False
                                 Else
                                     env.Exes(pid) = "C:\Games\Capture.exe"
                                 End If
                             End Sub
                Dim res = env.Commit()
                Check(how & "：沒有送 taskkill", New List(Of String), env.Taskkills)
                CheckUnverified(how, env, res, 0)
            End Using
        Next
    End Sub

    Sub TestReopenBridgeOwner()
        Section("[重開驗收] 存檔後查不出 bridge 的持有者，或持有者是別的 PID：不送關閉、不清鎖檔、不重開")
        For Each who In {"自己啟動的", "接上的"}
            For Each how In {"查不出持有者", "持有者是別的 PID"}
                Using env As New ReopenEnv()
                    env.WriteShim(env.RootA)
                    Seams.BridgeAliveFn = Function(t) True          ' 不管持有者是誰，bridge 都有回應
                    Dim known = (how = "持有者是別的 PID")          ' 這一種一開始是對的，存檔那一刻才換人
                    Dim attached = (who = "接上的")
                    Dim pid = 0
                    If attached Then
                        pid = env.AddRunning(env.RootA, own:=known)
                    ElseIf Not known Then
                        env.OnLaunch = Function(launchedPid) 0
                    End If
                    Dim other = 0
                    env.OnSave = Sub()
                                     If known Then other = env.AddRunning(env.RootB, own:=True)
                                 End Sub
                    Dim res = env.Commit()
                    If Not attached Then pid = env.LaunchedPids(0)
                    Dim tag = who & "/" & how
                    Dim ownerText = If(known, "PID " & other.ToString(), "查不到")
                    Check(tag & "：沒有送 taskkill（收尾也沒有）", New List(Of String), env.Taskkills)
                    CheckUnverified(tag, env, res, If(attached, 0, 1))
                    CheckTrue(tag & "：訊息說明無法確認 bridge 屬於這次的 Capture", res.Item2.Contains("無法確認 bridge"), res.Item2)
                    CheckTrue(tag & "：訊息列出這次的 Capture 與持有者",
                              res.Item2.Contains("PID " & pid.ToString()) AndAlso res.Item2.Contains(ownerText), res.Item2)
                    CheckTrue(tag & "：訊息沒有說「沒有關掉」", Not res.Item2.Contains("沒有關掉"), res.Item2)
                End Using
            Next
        Next
    End Sub

    ' ---- 讀不到有沒有存檔問句時不強制結束 ----

    Sub TestNoForceWithoutPromptCheck()
        Section("[KillCapture] 查不到有沒有存檔問句（查詢拋例外、EnumWindows 失敗）：不送 /F")
        For Each how In {"問句查詢拋例外", "EnumWindows 失敗", "EnumWindows 成功、沒有問句"}
            Using env As New ReopenEnv(stubborn:=True)
                Dim pid = env.AddRunning(env.RootA, own:=True)
                Dim enumOk = (how = "EnumWindows 成功、沒有問句")
                If how = "問句查詢拋例外" Then
                    Seams.SavePromptFn = Function(q)
                                             Throw New InvalidOperationException("enum failed（測試注入）")
                                         End Function
                Else
                    Seams.SavePromptFn = Nothing          ' 走真的查詢，只在列舉視窗那一層換掉結果
                    Seams.EnumWindowsFn = Function(cb) enumOk
                End If
                PageTool.NoteLaunched(ProcessRef.Open(pid))          ' 強制只用在這次自己啟動的
                Dim want As New List(Of String) From {"/PID " & pid.ToString() & " /T"}
                If enumOk Then want.Add("/PID " & pid.ToString() & " /T /F")
                Check(how & "：KillCapture 的回傳值", enumOk, PageTool.KillCapture(pid))
                Check(how & "：taskkill 的參數", want, env.Taskkills)
                If how = "EnumWindows 失敗" Then
                    ExpectThrows(Of InvalidOperationException)("DialogsStrict：列舉失敗就拋例外", Sub() PageTool.DialogsStrict(pid))
                    Check("Dialogs（自動駕駛用）：列舉失敗照舊回清單，不拋例外", 0, PageTool.Dialogs(pid).Count)
                End If
                PageTool.ForgetLaunched()
            End Using
        Next
    End Sub

    ' ---- 與 mock/page_tool_security_test.py 的 test_force_only_when_sure 對應 ----

    Sub TestForceOnlyWhenSure()
        Section("[KillCapture] 強制結束只用在這次自己啟動的、而且確定還在執行的 Capture")
        Using env As New ReopenEnv(stubborn:=True)
            Dim pid = env.AddRunning(env.RootA, own:=True)
            PageTool.ForgetLaunched()
            Check("不是這次啟動的，關不掉：回 False", False, PageTool.KillCapture(pid))
            Check("不是這次啟動的：只送一次溫和關閉，沒有 /T 與 /F", New List(Of String) From {"/PID " & pid.ToString()}, env.Taskkills)
        End Using
        Using env As New ReopenEnv()
            Dim pid = env.AddRunning(env.RootA, own:=True)
            PageTool.ForgetLaunched()
            Check("不是這次啟動的，溫和關閉就結束：回 True", True, PageTool.KillCapture(pid))
            Check("不是這次啟動的，結束了也沒有 /T", New List(Of String) From {"/PID " & pid.ToString()}, env.Taskkills)
        End Using
        ' 送出溫和關閉之後，查詢 handle 開始失敗（WAIT_FAILED）：查不出狀態，不送 /F
        Using env As New ReopenEnv(stubborn:=True)
            Dim pid = env.AddRunning(env.RootA, own:=True)
            PageTool.NoteLaunched(ProcessRef.Open(pid))
            Seams.WaitResultFn = Function(q, r) If(env.Taskkills.Count > 0, UInteger.MaxValue, r)
            Check("查不出行程狀態：回 False", False, PageTool.KillCapture(pid))
            Check("查不出行程狀態：不送 /F", New List(Of String) From {"/PID " & pid.ToString() & " /T"}, env.Taskkills)
            CheckTrue("查不出行程狀態：行程確實還活著", Not env.Procs(pid).HasExited)
            PageTool.ForgetLaunched()
        End Using
    End Sub

    Sub TestReopenLocks()
        Section("[重開驗收] 只清這次才出現的鎖檔；開啟前就在的不動")
        For Each before In {False, True}
            Using env As New ReopenEnv()
                env.WriteShim(env.RootA)
                If before Then File.WriteAllText(env.LockFile, "someone else")
                Dim res = env.Commit("--keep-open")
                Dim tag = If(before, "開啟前就有鎖檔", "開啟前沒有鎖檔")
                Check(tag & "：結束碼 0", 0, res.Item1)
                Check(tag & "：兩次啟動時鎖檔在不在", New List(Of Boolean) From {before, before}, env.LocksAtLaunch)
                If before Then Check(tag & "：內容沒變", "someone else", File.ReadAllText(env.LockFile))
            End Using
        Next
    End Sub

    Private Sub CheckLeftAlone(tag As String, env As ReopenEnv, res As Tuple(Of Integer, String, String))
        Check(tag & "：結束碼 0（已安裝）", 0, res.Item1)
        CheckTrue(tag & "：shim 已寫入", File.Exists(Path.Combine(env.RootA, PageTool.ShimRel)))
        Check(tag & "：沒有關閉任何 Capture", New List(Of String), env.Taskkills)
        Check(tag & "：沒有啟動 Capture", New List(Of String), env.Launches)
        CheckTrue(tag & "：請使用者自行重開後驗證", res.Item2.Contains(CheckLater), res.Item2)
        CheckTrue(tag & "：沒有說安裝完成", Not res.Item2.Contains("安裝完成"), res.Item2)
    End Sub

    Sub TestInstallVerifyOnlyOwnRoot()
        Section("[install 驗證] 只溫和關閉這次安裝的那一套；其他情況都不關，請使用者自行重開")
        Using env As New ReopenEnv()
            env.AddRunning(env.RootB, own:=True)
            Dim res = RunMain("install", "--yes", "--root", env.RootA)
            CheckLeftAlone("執行中的是別套", env, res)
            CheckTrue("執行中的是別套：印出它的完整路徑", res.Item2.Contains(ReopenEnv.CaptureExeOf(env.RootB)), res.Item2)
        End Using
        Using env As New ReopenEnv()
            env.Exes(env.AddRunning(env.RootA, own:=True)) = ""
            CheckLeftAlone("讀不到路徑", env, RunMain("install", "--yes", "--root", env.RootA))
        End Using
        Using env As New ReopenEnv()
            env.AddRunning(env.RootA, own:=True)
            env.AddRunning(env.RootB)
            CheckLeftAlone("同時有多個 Capture", env, RunMain("install", "--yes", "--root", env.RootA))
        End Using
        Using env As New ReopenEnv()
            Seams.CaptureCandidatesFn = Function()
                                            Throw New InvalidOperationException("listing failed")
                                        End Function
            CheckLeftAlone("列不出執行中的 Capture", env, RunMain("install", "--yes", "--root", env.RootA))
        End Using
        ' 每一個 Capture.exe 都算：別的工作階段的、路徑不是 \tools\bin\Capture.exe 結尾的
        Using env As New ReopenEnv()
            Dim pid = env.AddOtherSession(env.RootA)
            Dim res = RunMain("install", "--yes", "--root", env.RootA)
            CheckLeftAlone("別的工作階段有一個 Capture", env, res)
            CheckTrue("別的工作階段有一個 Capture：說明原因",
                      res.Item2.Contains("（PID " & pid.ToString() & "）在別的 Windows 工作階段"), res.Item2)
        End Using
        Using env As New ReopenEnv()
            env.AddProc(OddExe)
            Dim res = RunMain("install", "--yes", "--root", env.RootA)
            CheckLeftAlone("有一個路徑不同的同名程式", env, res)
            CheckTrue("有一個路徑不同的同名程式：印出它的完整路徑", res.Item2.Contains(OddExe), res.Item2)
        End Using
        Using env As New ReopenEnv()
            env.AddRunning(env.RootA, own:=True)
            env.AddOtherSession(env.RootB)
            CheckLeftAlone("這一套在跑、別的工作階段也有一個 Capture", env, RunMain("install", "--yes", "--root", env.RootA))
        End Using
        Using env As New ReopenEnv()
            env.AddRunning(env.RootA, own:=True)
            env.AddProc(OddExe)
            CheckLeftAlone("這一套在跑、另有路徑不同的同名程式", env, RunMain("install", "--yes", "--root", env.RootA))
        End Using
        For Each change In {"換成別套", "已經結束", "多開了一個", "別的工作階段多開了一個", "多了路徑不同的同名程式"}
            Using env As New ReopenEnv()
                Dim pid = env.AddRunning(env.RootA, own:=True)
                Dim what = change
                Dim asks = 0
                Seams.ReadLineFn = Function()
                                       asks += 1
                                       If asks = 2 Then
                                           If what = "換成別套" Then env.Exes(pid) = ReopenEnv.CaptureExeOf(env.RootB)
                                           If what = "已經結束" Then env.EndProc(pid)
                                           If what = "多開了一個" Then env.AddRunning(env.RootB)
                                           If what = "別的工作階段多開了一個" Then env.AddOtherSession(env.RootB)
                                           If what = "多了路徑不同的同名程式" Then env.AddProc(OddExe)
                                       End If
                                       Return "yes"
                                   End Function
                Dim res = RunMain("install", "--root", env.RootA)
                Check("回答 yes 之後" & change & "：問了兩次", 2, asks)
                CheckLeftAlone("回答 yes 之後" & change, env, res)
            End Using
        Next
        Using env As New ReopenEnv()
            Dim pid = env.AddRunning(env.RootA, own:=True)
            Seams.ReadLineFn = Function() "yes"
            Dim res = RunMain("install", "--root", env.RootA)
            Check("同一套：結束碼 0", 0, res.Item1)
            Check("同一套：只送一次溫和關閉", New List(Of String) From {"/PID " & pid.ToString()}, env.Taskkills)
            Check("同一套：重開的是這次安裝的 root", New List(Of String) From {ReopenEnv.CaptureExeOf(env.RootA)}, env.Launches)
            CheckTrue("同一套：詢問時印出完整路徑", res.Item2.Contains(ReopenEnv.CaptureExeOf(env.RootA)), res.Item2)
            CheckTrue("同一套：印出安裝完成", res.Item2.Contains("安裝完成"), res.Item2)
        End Using
        Using env As New ReopenEnv(stubborn:=True)
            Dim pid = env.AddRunning(env.RootA, own:=True)
            Dim res = RunMain("install", "--yes", "--root", env.RootA)
            Check("同一套但關不掉：結束碼 0（已安裝）", 0, res.Item1)
            Check("同一套但關不掉：只送一次溫和關閉，沒有 /F 與 /T", New List(Of String) From {"/PID " & pid.ToString()}, env.Taskkills)
            Check("同一套但關不掉：沒有啟動", New List(Of String), env.Launches)
            CheckTrue("同一套但關不掉：請使用者自行重開", res.Item2.Contains(CheckLater), res.Item2)
        End Using
        Using env As New ReopenEnv()
            env.WriteShim(env.RootB)
            Dim res = RunMain("install", "--yes", "--root", env.RootA)
            Check("沒有 Capture 在跑、另一套也有 shim：結束碼 0", 0, res.Item1)
            Check("沒有 Capture 在跑、另一套也有 shim：啟動的是這次安裝的 root",
                  New List(Of String) From {ReopenEnv.CaptureExeOf(env.RootA)}, env.Launches)
            CheckTrue("沒有 Capture 在跑、另一套也有 shim：印出安裝完成", res.Item2.Contains("安裝完成"), res.Item2)
        End Using
        ' 9925 有回應，但持有者不是這次的 Capture，或查不到：那個回應不能當成安裝成功
        For Each label In {"查不到 bridge 的持有者", "bridge 的持有者是別的 PID"}
            Using env As New ReopenEnv()
                Dim other = (label = "bridge 的持有者是別的 PID")
                Dim asked = 0
                Seams.BridgeAliveFn = Function(t) True
                Seams.BridgePidFn = Function()
                                        asked += 1
                                        If Not other Then Return 0
                                        Return If(asked = 1, env.LaunchedPids(0), 99999)
                                    End Function
                Dim res = RunMain("install", "--yes", "--root", env.RootA)
                Check(label & "：結束碼 0（已安裝）", 0, res.Item1)
                CheckTrue(label & "：沒有說安裝完成", Not res.Item2.Contains("安裝完成"), res.Item2)
                CheckTrue(label & "：說明原因，請使用者用 check 驗證",
                          res.Item2.Contains("無法確認 bridge（127.0.0.1:9925）屬於這次的 Capture（PID " & env.LaunchedPids(0).ToString() & "）") AndAlso
                          res.Item2.Contains(CheckLater), res.Item2)
            End Using
        Next
    End Sub

    ' ---- 掃描與刪頁的回應讀不到就中止（Tcl 端由 mock/page_tool_once_tcl_test.py 的 case_tcl_lib_vb 測）----

    Sub TestUnreadableReplies()
        Section("[讀不到就中止] 掃描與刪頁的回應不完整：不刪頁、不存檔；重掃核對頁名")
        Dim sep = ChrW(&H1F)
        Dim line = Function(sch As String, name As String, parts As String, wires As String, keep As String) String.Join(sep.ToString(), {sch, name, parts, wires, keep})
        Dim drop = vbLf & line("SCH", "DROP_ME", "1", "1", "0")
        Dim bad As New Dictionary(Of String, String) From {
            {"頁名是空的", line("SCH", "", "3", "5", "0") & vbLf & line("SCH", "KEEP_01", "3", "5", "1")},
            {"schematic 名稱是空的", line("", "KEEP_01", "3", "5", "1") & drop},
            {"零件數讀不到", line("SCH", "KEEP_01", "-1", "5", "1") & drop},
            {"wire 數讀不到", line("SCH", "KEEP_01", "3", "-1", "1") & drop},
            {"零件數不是數字", line("SCH", "KEEP_01", "?", "5", "1") & drop},
            {"欄位不夠", "KEEP_01" & drop}}
        For Each kv In bad
            Dim reply = kv.Value
            Dim sent = RunWithReplies(Function(s, usual) If(s.StartsWith("::pp::scan", StringComparison.Ordinal), reply, usual), kv.Key, "")
            CheckTrue(kv.Key & "：沒有送出刪頁", Not sent.Any(Function(s) s.StartsWith("::pp::prune", StringComparison.Ordinal)), sent)
        Next
        For Each reply In {"?" & sep & "0" & sep, ""}
            Dim r = reply
            Dim tag = "刪頁的回應是 " & Py.Repr(reply)
            Dim sent = RunWithReplies(Function(s, usual) If(s.StartsWith("::pp::prune", StringComparison.Ordinal), r, usual), tag, MemoryChanged)
            CheckTrue(tag & "：沒有存檔", Not sent.Any(Function(s) s.StartsWith("::pp::save", StringComparison.Ordinal)), sent)
        Next
        Dim failedSent = RunWithReplies(Function(s, usual) If(s.StartsWith("::pp::prune", StringComparison.Ordinal), "1" & sep & "1" & sep & "FAILED DROP_ME", usual),
                                        "有頁面刪除失敗", "有頁面刪除失敗，未存檔：FAILED DROP_ME" & vbLf & MemoryChanged)
        CheckTrue("有頁面刪除失敗：沒有存檔", Not failedSent.Any(Function(s) s.StartsWith("::pp::save", StringComparison.Ordinal)), failedSent)
        Dim pruned = False
        Dim after = RunWithReplies(Function(s, usual)
                                       If s.StartsWith("::pp::prune", StringComparison.Ordinal) Then pruned = True
                                       If pruned AndAlso s.StartsWith("::pp::scan", StringComparison.Ordinal) Then Return usual.Replace("KEEP_01", "KEEP_09")
                                       Return usual
                                   End Function, "保留的頁換了名稱", "未存檔")
        CheckTrue("保留的頁換了名稱：沒有存檔", Not after.Any(Function(s) s.StartsWith("::pp::save", StringComparison.Ordinal)), after)
        Dim twice = RunWithReplies(Function(s, usual)
                                       If s.StartsWith("::pp::scan", StringComparison.Ordinal) Then Return usual & vbLf & line("SCH", "KEEP_01", "3", "5", "1")
                                       Return usual
                                   End Function, "保留的頁在同一個 schematic 裡頁名重複",
                                   "無法逐頁核對 —— 中止，沒有刪除任何頁：" & vbLf & "  SCH / KEEP_01（重複 2 次）")
        CheckTrue("保留的頁在同一個 schematic 裡頁名重複：在送出刪頁之前就中止",
                  Not twice.Any(Function(s) s.StartsWith("::pp::prune", StringComparison.Ordinal)), twice)
        CheckTrue("保留的頁在同一個 schematic 裡頁名重複：沒有存檔", Not twice.Any(Function(s) s.StartsWith("::pp::save", StringComparison.Ordinal)), twice)

        Dim lines As New List(Of String)
        Dim out As Action(Of String) = Sub(m) lines.Add(m)
        Dim s1 As New Page("S1", "PAGE1", 3, 5, True)
        Dim s2 As New Page("S2", "PAGE1", 4, 5, True)
        Check("不同 schematic 的同名頁少了一頁：不通過", False,
              PageTool.Same(New List(Of Page) From {s1, s2}, New List(Of Page) From {s2}, out))
        CheckTrue("不同 schematic 的同名頁少了一頁：說明是哪一頁", lines.Any(Function(l) l.Contains("缺少的頁") AndAlso l.Contains("S1 / PAGE1")), lines)
        Check("不同 schematic 的同名頁都在：通過", True,
              PageTool.Same(New List(Of Page) From {s1, s2}, New List(Of Page) From {s2, s1}, out))
        Check("同一個 schematic 裡頁名重複：不通過", False,
              PageTool.Same(New List(Of Page) From {s1, s1}, New List(Of Page) From {s1, s1}, out))
        Check("同一個 schematic 裡頁名重複、少了其中一頁：不通過", False,
              PageTool.Same(New List(Of Page) From {s1, s1}, New List(Of Page) From {s1}, out))
    End Sub

    Private Const MemoryChanged As String = "這一份設計在 Capture 的記憶體裡可能已經少了一些頁，不要存檔"
    Private Const OtherDesigns As String = "同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否"
    Private Const DiskChanged As String = "磁碟上的檔案可能已經被改寫"

    ''' <summary>提醒的全文：每一句都在告訴使用者按哪一個鈕，所以逐字比對。</summary>
    Private Function MemoryNote(dsn As String) As String
        Return "這一份設計在 Capture 的記憶體裡可能已經少了一些頁，不要存檔。這個檔案在磁碟上沒有受影響：" & vbLf &
               "  " & dsn & vbLf &
               "Capture 還開著的話，不論現在或之後關閉，問到要不要儲存這一份就選否；這一份在執行之前還沒存檔的修改也會一起放棄。" & vbLf &
               "同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否；分不出問的是哪一份就先按取消，把其他設計存好再關。" & vbLf &
               "再執行一次之前，要先關掉這個 Capture（這一份不存檔）；不然下一次會把已經少了頁的內容當成原本的設計，驗收照樣會通過。"
    End Function

    ' ---- 存檔指令送出之後才失敗（與 mock/page_tool_root_test.py 的 test_save_failures 對應）----

    Sub TestSaveFailures()
        Section("[存檔] 存檔指令送出之後的任何失敗，訊息都帶「磁碟可能已改寫」與備份位置，例外類別不變")
        Dim sep = ChrW(&H1F).ToString()
        Dim cases As New Dictionary(Of String, Tuple(Of Func(Of String), Type, String)) From {
            {"逾時", Tuple.Create(Of Func(Of String), Type, String)(Function()
                                                                      Throw New BridgeException("Capture 1800 秒沒有回應。")
                                                                  End Function, GetType(BridgeException), "Capture 1800 秒沒有回應")},
            {"Tcl 出錯", Tuple.Create(Of Func(Of String), Type, String)(Function()
                                                                         Throw New CaptureException("invalid command name")
                                                                     End Function, GetType(CaptureException), "invalid command name")},
            {"只有一個欄位", Tuple.Create(Of Func(Of String), Type, String)(Function() "1", GetType(BridgeException), "實際 1 個")},
            {"三個欄位", Tuple.Create(Of Func(Of String), Type, String)(Function() String.Join(sep, {"1", "1", "1"}), GetType(BridgeException), "實際 3 個")},
            {"回報失敗", Tuple.Create(Of Func(Of String), Type, String)(Function() "1" & sep & "0", GetType(BridgeException), "SaveDesign=0")},
            {"存檔後讀不到檔案", Tuple.Create(Of Func(Of String), Type, String)(Nothing, GetType(BridgeException), "in use（測試注入）")},
            {"存檔後讀不到檔案大小", Tuple.Create(Of Func(Of String), Type, String)(Nothing, GetType(BridgeException), "存檔之後讀不到磁碟上的檔案")}}
        For Each kv In cases
            For Each backup In {True, False}
                Dim reply = kv.Value.Item1
                Dim tag = kv.Key & If(backup, "", "、沒有備份")
                Using env As New FakeCaptureEnv()
                    Dim usual = Seams.TclFn
                    Dim saveSent = False
                    Seams.TclFn = Function(s, t)
                                      If s.StartsWith("::pp::save", StringComparison.Ordinal) Then
                                          saveSent = True
                                          If reply IsNot Nothing Then Return reply()
                                      End If
                                      Return usual(s, t)
                                  End Function
                    If kv.Key = "存檔後讀不到檔案大小" Then
                        Seams.Md5Fn = Function(p)
                                          Dim h = Md5(p)
                                          If saveSent AndAlso p = env.Dsn Then File.Delete(p)      ' 算完 md5，檔案就不見了
                                          Return h
                                      End Function
                    ElseIf reply Is Nothing Then
                        Seams.Md5Fn = Function(p)
                                          If saveSent AndAlso p = env.Dsn Then Throw New IOException("in use（測試注入）")
                                          Return Md5(p)
                                      End Function
                    End If
                    Dim a As New PruneArgs With {.Dsn = env.Dsn, .Pattern = KeepPattern, .Save = True, .Backup = backup, .Verbose = False,
                                                 .ProjectType = "schematic", .KeepOpen = True}
                    Dim ex = Catching(Sub() PageTool.PruneImpl(a))
                    Dim msg = If(ex Is Nothing, "", ex.Message)
                    Check(tag & "：例外類別", kv.Value.Item2, If(ex Is Nothing, Nothing, ex.GetType()))
                    CheckTrue(tag & "：保留原本的原因", msg.Contains(kv.Value.Item3), msg)
                    CheckTrue(tag & "：說明磁碟可能已經改寫", msg.Contains("磁碟上的檔案可能已經被改寫"), msg)
                    Dim kept = Directory.GetFiles(Path.GetDirectoryName(env.Dsn), "*_backup_*.DSN")
                    CheckTrue(tag & "：說明備份在哪裡", If(backup, kept.Length = 1 AndAlso msg.Contains(kept(0)), msg.Contains("沒有做備份（--no-backup）")), msg)
                End Using
            Next
        Next
        Using env As New FakeCaptureEnv()                          ' 送出之前就失敗：存檔指令沒有送出
            Dim usual = Seams.TclFn
            Seams.TclFn = Function(s, t)
                              If s.StartsWith("::pp::save", StringComparison.Ordinal) Then Throw New NotSentException("不送出指令（測試注入）")
                              Return usual(s, t)
                          End Function
            Dim a As New PruneArgs With {.Dsn = env.Dsn, .Pattern = KeepPattern, .Save = True, .Backup = True, .Verbose = False,
                                         .ProjectType = "schematic", .KeepOpen = True}
            Dim ex = Catching(Sub() PageTool.PruneImpl(a))
            Dim msg = If(ex Is Nothing, "", ex.Message)
            Check("沒有送出：例外類別", GetType(BridgeException), If(ex Is Nothing, Nothing, ex.GetType()))
            CheckTrue("沒有送出：訊息說沒有送出，不說磁碟可能已經改寫", msg.Contains("存檔指令沒有送出") AndAlso Not msg.Contains("可能已經被改寫"), msg)
            CheckTrue("沒有送出：提醒寫出是哪一份設計", msg.Contains(MemoryChanged) AndAlso msg.Contains("  " & env.Dsn & vbLf), msg)
        End Using
    End Sub

    ' ---- 刪頁送出之後、存檔之前的失敗（與 mock/page_tool_root_test.py 的 test_memory_reminder 對應）----

    Private Delegate Function TclStub(script As String, usual As Func(Of String), afterDelete As Boolean) As String

    ''' <summary>把假 bridge 換成 stub，記下送出的指令；afterDelete＝這一個指令之前已經送過刪頁。</summary>
    Private Function Stub(env As FakeCaptureEnv, change As TclStub) As List(Of String)
        Dim sent As New List(Of String)
        Dim usual = Seams.TclFn
        Dim deleted = False
        Seams.TclFn = Function(s, t)
                          Dim before = deleted
                          If s.StartsWith("::pp::prune", StringComparison.Ordinal) Then deleted = True
                          sent.Add(s)
                          Return change(s, Function() usual(s, t), before)
                      End Function
        Return sent
    End Function

    Private Function IsCmd(s As String, name As String) As Boolean
        Return s.StartsWith("::pp::" & name, StringComparison.Ordinal)
    End Function

    Private Function Raise(ex As Exception) As String
        Throw ex
    End Function

    Sub TestMemoryReminder()
        Section("[記憶體提醒] 刪頁送出之後、存檔之前的每一種失敗，都說明是哪一份設計、不要存檔、其他設計照自己的需要")
        Dim sep = ChrW(&H1F).ToString()
        Dim slow = Function() Raise(New BridgeException("Capture 120 秒沒有回應。"))
        Dim tclErr = Function() Raise(New CaptureException("invalid command name"))
        Dim cases As New List(Of Tuple(Of String, TclStub, Type, String)) From {
            Tuple.Create(Of String, TclStub, Type, String)("刪頁逾時", Function(s, u, d) If(IsCmd(s, "prune"), slow(), u()), GetType(BridgeException), "沒有回應"),
            Tuple.Create(Of String, TclStub, Type, String)("刪頁時 Tcl 出錯", Function(s, u, d) If(IsCmd(s, "prune"), tclErr(), u()), GetType(CaptureException), "invalid command name"),
            Tuple.Create(Of String, TclStub, Type, String)("刪頁的結果讀不懂", Function(s, u, d) If(IsCmd(s, "prune"), "?", u()), GetType(BridgeException), "讀不懂"),
            Tuple.Create(Of String, TclStub, Type, String)("有頁面刪除失敗", Function(s, u, d) If(IsCmd(s, "prune"), String.Join(sep, {"1", "1", "FAILED DROP_ME"}), u()), GetType(BridgeException), "FAILED DROP_ME"),
            Tuple.Create(Of String, TclStub, Type, String)("重掃逾時", Function(s, u, d) If(d AndAlso IsCmd(s, "scan"), slow(), u()), GetType(BridgeException), "沒有回應"),
            Tuple.Create(Of String, TclStub, Type, String)("重掃時 bridge 換人", Function(s, u, d) If(d AndAlso IsCmd(s, "scan"), Raise(New NotSentException("不送出指令")), u()), GetType(NotSentException), "不送出指令"),
            Tuple.Create(Of String, TclStub, Type, String)("驗收不過", Function(s, u, d) If(d AndAlso IsCmd(s, "scan"), u().Replace("KEEP_01", "KEEP_09"), u()), GetType(BridgeException), "驗收失敗"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前查不到 active design", Function(s, u, d) If(d AndAlso IsCmd(s, "whichdesign"), tclErr(), u()), GetType(CaptureException), "invalid command name"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前 active design 換了", Function(s, u, d) If(d AndAlso IsCmd(s, "whichdesign"), "C:/other/x.DSN", u()), GetType(BridgeException), "拒絕存檔"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前 active design 的名稱含 ?", Function(s, u, d) If(d AndAlso IsCmd(s, "whichdesign"), "D:/??/B.DSN", u()), GetType(BridgeException), "拒絕存檔"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前 active design 的名稱多一個冒號", Function(s, u, d) If(d AndAlso IsCmd(s, "whichdesign"), "D:/x:y/B.DSN", u()), GetType(BridgeException), "拒絕存檔"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前 active design 的路徑太長", Function(s, u, d) If(d AndAlso IsCmd(s, "whichdesign"), "D:/" & New String("a"c, 300) & "/B.DSN", u()), GetType(BridgeException), "拒絕存檔"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前讀不到檔案", Function(s, u, d) u(), GetType(BridgeException), "in use（測試注入）"),
            Tuple.Create(Of String, TclStub, Type, String)("存檔前沒有權限讀檔案", Function(s, u, d) u(), GetType(BridgeException), "denied（測試注入）")}
        For Each c In cases
            Using env As New FakeCaptureEnv()
                Dim before = Md5(env.Dsn)
                Dim sent = Stub(env, c.Item2)
                If c.Item1.StartsWith("存檔前讀不到檔案", StringComparison.Ordinal) OrElse c.Item1.StartsWith("存檔前沒有權限", StringComparison.Ordinal) Then
                    Seams.Md5Fn = Function(p)
                                      If p = env.Dsn AndAlso sent.Any(Function(s) IsCmd(s, "prune")) Then Throw If(c.Item4.StartsWith("denied", StringComparison.Ordinal), CType(New UnauthorizedAccessException(c.Item4), Exception), New IOException(c.Item4))
                                      Return Md5(p)
                                  End Function
                End If
                Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open")
                Check(c.Item1 & "：命令列結束碼 2", 2, res.Item1)
                CheckTrue(c.Item1 & "：沒有送出存檔，磁碟檔不變",
                          sent.Any(Function(s) IsCmd(s, "prune")) AndAlso Not sent.Any(Function(s) IsCmd(s, "save")) AndAlso Md5(env.Dsn) = before, sent)
            End Using
            Using env As New FakeCaptureEnv()
                Dim sent = Stub(env, c.Item2)
                If c.Item1.StartsWith("存檔前讀不到檔案", StringComparison.Ordinal) OrElse c.Item1.StartsWith("存檔前沒有權限", StringComparison.Ordinal) Then
                    Seams.Md5Fn = Function(p)
                                      If p = env.Dsn AndAlso sent.Any(Function(s) IsCmd(s, "prune")) Then Throw If(c.Item4.StartsWith("denied", StringComparison.Ordinal), CType(New UnauthorizedAccessException(c.Item4), Exception), New IOException(c.Item4))
                                      Return Md5(p)
                                  End Function
                End If
                Dim ex = PruneError(env)
                Dim msg = If(ex Is Nothing, "", ex.Message)
                Check(c.Item1 & "：例外類別", c.Item3, If(ex Is Nothing, Nothing, ex.GetType()))
                CheckTrue(c.Item1 & "：保留原本的原因與 InnerException", msg.Contains(c.Item4) AndAlso ex.InnerException IsNot Nothing, msg)
                CheckTrue(c.Item1 & "：提醒只附一次，寫出設計的完整路徑",
                          msg.Contains(MemoryChanged) AndAlso msg.IndexOf(MemoryChanged, StringComparison.Ordinal) = msg.LastIndexOf(MemoryChanged, StringComparison.Ordinal) AndAlso
                          msg.Contains("  " & env.Dsn & vbLf), msg)
                CheckTrue(c.Item1 & "：提醒的全文逐字相同，放在最後", msg.EndsWith(vbLf & MemoryNote(env.Dsn), StringComparison.Ordinal), msg)
            End Using
        Next

        Using env As New FakeCaptureEnv()                          ' 存檔回報成功但檔案沒變
            Stub(env, Function(s, u, d) If(IsCmd(s, "save"), "1" & sep & "1", u()))
            Dim ex = PruneError(env)
            Dim msg = If(ex Is Nothing, "", ex.Message)
            CheckTrue("存檔後檔案沒變：只說能確定的事，並附上提醒",
                      TypeOf ex Is BridgeException AndAlso msg.Contains("能確定的只有這個檔案沒有變") AndAlso Not msg.Contains("這代表存到") AndAlso
                      msg.Contains(MemoryChanged) AndAlso msg.Contains(OtherDesigns), msg)
        End Using
        Using env As New FakeCaptureEnv()                          ' 刪頁指令確定沒有送出：設計沒有被動到，原樣往外拋
            Dim refused As New NotSentException("連不上 bridge（測試注入）")
            Stub(env, Function(s, u, d) If(IsCmd(s, "prune"), Raise(refused), u()))
            Dim ex = PruneError(env)
            CheckTrue("刪頁指令沒有送出：原樣往外拋，不附提醒", ex Is refused AndAlso Not ex.Message.Contains("不要存檔"), ex)
        End Using
        Using env As New FakeCaptureEnv()                          ' Capture 已經不在
            Stub(env, Function(s, u, d)
                          If IsCmd(s, "prune") Then env.CaptureAlive = False
                          Return u()
                      End Function)
            Dim ex = PruneError(env)
            Dim msg = If(ex Is Nothing, "", ex.Message)
            CheckTrue("Capture 在刪除後當掉：不叫使用者關掉它", msg.Contains("在刪除後崩潰") AndAlso Not msg.Contains("不要存檔"), msg)
        End Using
    End Sub

    ''' <summary>--commit --save --keep-open 跑一次 Prune，回傳拋出的例外。</summary>
    Private Function PruneError(env As FakeCaptureEnv, Optional backup As Boolean = True) As Exception
        Return Catching(Sub() PageTool.Prune(env.Dsn, KeepPattern, save:=True, backup:=backup, verbose:=False, keepOpen:=True))
    End Function

    ' ---- 刪頁或存檔送出之後中斷（與 mock/page_tool_root_test.py 的 test_interrupted 對應）----

    Sub TestInterruptedAfterDelete()
        Section("[中斷] 刪頁或存檔送出之後按 Ctrl+C：說明設計現在的狀態，結束碼 130")
        Const Plain As String = "中斷。若尚未存檔，磁碟上的設計沒有受影響。"
        Dim last As Func(Of String, String) = Function(o) o.Substring(Math.Max(0, o.LastIndexOf("中斷。", StringComparison.Ordinal)))
        ' 真正的 Tcl 會在等回覆時發現中斷；這裡在同一個位置取消並拋出
        Dim cancel As Func(Of FakeCaptureEnv, String) = Function(e)
                                                            e.Cts.Cancel()
                                                            Throw New OperationCanceledException(e.Cts.Token)
                                                        End Function
        For Each backup In {True, False}
            Dim tag = If(backup, "", "、沒有備份")
            Dim extra = If(backup, New String() {}, {"--no-backup"})
            Dim where As Func(Of FakeCaptureEnv, String) =
                Function(e) If(backup, Directory.GetFiles(Path.GetDirectoryName(e.Dsn), "*_backup_*.DSN").DefaultIfEmpty("?").First(), "沒有做備份（--no-backup）")
            Using env As New FakeCaptureEnv()                      ' 已經寫進磁碟，還沒收到回覆
                Stub(env, Function(s, u, d)
                              Dim r = u()
                              Return If(IsCmd(s, "save"), cancel(env), r)
                          End Function)
                Dim res = RunMain({"prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open"}.Concat(extra).ToArray())
                Check("存檔時中斷" & tag & "：結束碼 130", 130, res.Item1)
                Dim m = last(res.Item2)
                CheckTrue("存檔時中斷" & tag & "：說可能已經送出、磁碟可能已經改寫、備份在哪裡",
                          m.Contains("存檔指令可能已經送出") AndAlso m.Contains(DiskChanged) AndAlso m.Contains(where(env)), res.Item2)
                CheckTrue("存檔時中斷" & tag & "：不再說磁碟沒有受影響", Not m.Contains("沒有受影響"), m)
            End Using
            Using env As New FakeCaptureEnv()                      ' 存檔失敗、已經組好提醒，收尾關閉時才按 Ctrl+C
                Dim rec As New HelperRecorder()
                rec.OnTaskkill = Sub() env.Cts.Cancel()
                rec.Install()
                Stub(env, Function(s, u, d) If(IsCmd(s, "save"), Raise(New BridgeException("Capture 1800 秒沒有回應。")), u()))
                Dim res = RunMain({"prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save"}.Concat(extra).ToArray())
                Check("存檔失敗後在收尾時中斷" & tag & "：結束碼 130", 130, res.Item1)
                Dim m = last(res.Item2)
                CheckTrue("存檔失敗後在收尾時中斷" & tag & "：原因與磁碟提醒都還在",
                          m.Contains("Capture 1800 秒沒有回應") OrElse res.Item2.Contains("Capture 1800 秒沒有回應"), res.Item2)
                CheckTrue("存檔失敗後在收尾時中斷" & tag & "：備份在哪裡", res.Item2.Contains(DiskChanged) AndAlso m.Contains(where(env)), res.Item2)
            End Using
        Next
        For Each cmd In {"prune", "scan"}
            Dim name = cmd
            Using env As New FakeCaptureEnv()
                Dim sent = Stub(env, Function(s, u, d) If(IsCmd(s, name) AndAlso (d OrElse name = "prune"), cancel(env), u()))
                Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open")
                Check(name & " 時中斷：結束碼 130", 130, res.Item1)
                CheckTrue(name & " 時中斷：還沒有存檔，提醒寫出是哪一份設計",
                          res.Item2.Contains("還沒有送出存檔指令") AndAlso res.Item2.Contains(MemoryChanged) AndAlso res.Item2.Contains("  " & env.Dsn & vbLf) AndAlso
                          res.Item2.Contains(OtherDesigns) AndAlso Not res.Item2.Contains(DiskChanged) AndAlso Not res.Item2.Contains(Plain), res.Item2)
                CheckTrue(name & " 時中斷：沒有送出存檔", Not sent.Any(Function(s) IsCmd(s, "save")), sent)
            End Using
        Next
        Using env As New FakeCaptureEnv()                          ' 存檔前最後一個查詢回來之後才發現中斷
            Dim sent = Stub(env, Function(s, u, d)
                                     If d AndAlso IsCmd(s, "whichdesign") Then env.Cts.Cancel()
                                     Return u()
                                 End Function)
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open")
            CheckTrue("送出存檔之前已經中斷：不再送出存檔，附上提醒",
                      res.Item1 = 130 AndAlso Not sent.Any(Function(s) IsCmd(s, "save")) AndAlso res.Item2.Contains(MemoryChanged), res.Item2)
        End Using
        Using env As New FakeCaptureEnv()
            Stub(env, Function(s, u, d) If(IsCmd(s, "scan"), cancel(env), u()))
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save", "--keep-open")
            CheckTrue("刪頁之前中斷：照舊的說明", res.Item1 = 130 AndAlso res.Item2.Contains(Plain) AndAlso Not res.Item2.Contains(MemoryChanged), res.Item2)
        End Using
        Using env As New FakeCaptureEnv()
            Dim rec As New HelperRecorder()
            rec.OnTaskkill = Sub() env.Cts.Cancel()
            rec.Install()
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit")
            CheckTrue("沒有 --save、驗收通過後在收尾時中斷：照舊的說明，不叫使用者不要存檔",
                      res.Item1 = 130 AndAlso res.Item2.Contains("記憶體中驗收 PASS") AndAlso res.Item2.Contains(Plain) AndAlso Not res.Item2.Contains(MemoryChanged), res.Item2)
        End Using
        ' README 寫明的範圍：刪頁送出之前、或已經存好之後的失敗，收尾時中斷只印一般的中斷說明
        Using env As New FakeCaptureEnv()
            Dim rec As New HelperRecorder()
            rec.OnTaskkill = Sub() env.Cts.Cancel()
            rec.Install()
            Dim sep = ChrW(&H1F).ToString()
            Dim sent = Stub(env, Function(s, u, d) If(IsCmd(s, "scan"), String.Join(sep, {"SCH", "MAIN", "3", "5", "0"}), u()))
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save")
            CheckTrue("刪頁送出之前就失敗、收尾時中斷：只印一般的中斷說明",
                      res.Item1 = 130 AndAlso Not sent.Any(Function(s) IsCmd(s, "prune")) AndAlso res.Item2.Contains("共 1 頁：保留 0") AndAlso
                      res.Item2.Contains(Plain) AndAlso Not res.Item2.Contains("一頁都沒比中") AndAlso Not res.Item2.Contains("已存檔"), res.Item2)
        End Using
        Using env As New FakeCaptureEnv()
            Dim rec As New HelperRecorder()
            rec.OnTaskkill = Sub() env.Cts.Cancel()
            rec.Install()
            Dim saved = False
            Stub(env, Function(s, u, d)
                          If IsCmd(s, "save") Then saved = True
                          Return If(saved AndAlso IsCmd(s, "scan"), Raise(New BridgeException("重掃失敗（測試注入）")), u())
                      End Function)
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--commit", "--save")
            Dim o = res.Item2
            CheckTrue("存好之後重開驗收失敗、收尾時中斷：一般的中斷說明，前面有「已存檔」那一行",
                      res.Item1 = 130 AndAlso saved AndAlso o.Contains(vbLf & "已存檔：") AndAlso Not o.Contains("最終驗收") AndAlso
                      o.LastIndexOf(Plain, StringComparison.Ordinal) > o.IndexOf("已存檔：", StringComparison.Ordinal) AndAlso
                      Not o.Contains("重掃失敗") AndAlso Not o.Contains(DiskChanged) AndAlso Not o.Contains(MemoryChanged), o)
        End Using
        Using env As New FakeCaptureEnv()
            Stub(env, Function(s, u, d)
                          Dim r = u()
                          Return If(IsCmd(s, "save"), cancel(env), r)
                      End Function)
            Dim ex = PruneError(env)
            CheckTrue("DLL：照樣拋 OperationCanceledException，訊息帶磁碟提醒", TypeOf ex Is OperationCanceledException AndAlso ex.Message.Contains(DiskChanged), ex)
        End Using
    End Sub

    ' ---- 例外跨 AppDomain 傳遞要能序列化往返 ----

    ''' <summary>測試執行檔可能由別的程式載入，型別一律從已經載入的組件找。</summary>
    Private Class LoadedBinder
        Inherits Runtime.Serialization.SerializationBinder
        Public Overrides Function BindToType(assemblyName As String, typeName As String) As Type
            Return GetType(PageTool).Assembly.GetType(typeName)
        End Function
    End Class

    Sub TestExceptionsRoundTrip()
        Section("[例外] BinaryFormatter 往返之後類別與訊息不變")
        For Each ex In New Exception() {New BridgeException("a"), New CaptureException("b"), New NotSentException("c")}
            Dim original = ex
            Dim back As Exception = Nothing
            Dim failed = Catching(Sub()
                                      Dim bf As New Runtime.Serialization.Formatters.Binary.BinaryFormatter() With {.Binder = New LoadedBinder()}
                                      Using ms As New MemoryStream()
                                          bf.Serialize(ms, original)
                                          ms.Position = 0
                                          back = DirectCast(bf.Deserialize(ms), Exception)
                                      End Using
                                  End Sub)
            CheckTrue(original.GetType().Name & "：往返", failed Is Nothing AndAlso back IsNot Nothing AndAlso
                      back.GetType() Is original.GetType() AndAlso back.Message = original.Message, If(failed, back))
        Next
    End Sub

    ' ---- 刪頁前關閉頁面視窗（與 mock/page_tool_root_test.py 的 test_page_window_list 對應）----

    Private Const WindowListFailed As String = "列不出 Capture 的視窗（EnumWindows 失敗），無法確認頁面視窗都關了 —— 中止。" & vbLf &
                                               "還沒有刪頁，設計沒有被動到；頁面視窗可能已經關掉一部分。"

    Sub TestPageWindowList()
        Section("[讀不到就中止] 刪頁前關閉頁面視窗：EnumWindows 失敗就中止，不刪頁、不印「確認全部關完」")
        For Each how In {"第一次列舉就失敗", "關完複查時失敗", "列舉成功"}
            Dim failAt = If(how = "第一次列舉就失敗", 1, If(how = "關完複查時失敗", 2, Integer.MaxValue))
            Dim fails = (how <> "列舉成功")
            Using env As New FakeCaptureEnv()
                Dim calls = 0
                Dim sent As New List(Of String)
                Dim usual = Seams.TclFn
                Seams.TclFn = Function(s, t)
                                  sent.Add(s)
                                  Return usual(s, t)
                              End Function
                Seams.EnumWindowsFn = Function(cb)
                                          calls += 1
                                          Return calls < failAt
                                      End Function
                Dim a As New PruneArgs With {.Dsn = env.Dsn, .Pattern = KeepPattern, .Save = fails, .Verbose = True,
                                             .ProjectType = "schematic", .KeepOpen = True}
                Dim ex As Exception = Nothing
                Dim printed = CaptureOut(Sub() ex = Catching(Sub() PageTool.PruneImpl(a)))
                Dim pruneSent = sent.Any(Function(s) s.StartsWith("::pp::prune", StringComparison.Ordinal))
                If fails Then
                    CheckTrue(how & "：BridgeException", TypeOf ex Is BridgeException, ex)
                    CheckTrue(how & "：沒有送出 ::pp::prune", Not pruneSent, sent)
                    Check(how & "：說明列不出視窗、設計沒有被動到", WindowListFailed, If(ex Is Nothing, "", ex.Message))
                    CheckTrue(how & "：沒有印出「確認全部關完」", Not printed.Contains("確認全部關完"), printed)
                Else
                    CheckTrue(how & "：沒有拋例外", ex Is Nothing, ex)
                    CheckTrue(how & "：有送出 ::pp::prune", pruneSent, sent)
                    CheckTrue(how & "：印出「確認全部關完」", printed.Contains("確認全部關完"), printed)
                End If
            End Using
        Next
    End Sub

    ''' <summary>用改過的 Tcl 回應跑一次 PruneImpl，確認拋 BridgeException（訊息含 want），回傳送出的指令。</summary>
    Private Function RunWithReplies(change As Func(Of String, String, String), tag As String, want As String) As List(Of String)
        Dim sent As New List(Of String)
        Using env As New FakeCaptureEnv()
            Dim usual = Seams.TclFn
            Seams.TclFn = Function(s, t)
                              sent.Add(s)
                              Return change(s, usual(s, t))
                          End Function
            Dim ex = ExpectThrows(Of BridgeException)(tag & "：BridgeException",
                                                      Sub() PageTool.PruneImpl(New PruneArgs With {.Dsn = env.Dsn, .Pattern = KeepPattern, .Save = True,
                                                                                                   .ProjectType = "schematic", .KeepOpen = True}))
            If ex IsNot Nothing Then CheckTrue(tag & "：訊息", ex.Message.Contains(want), ex.Message)
        End Using
        Return sent
    End Function

    Public Sub RunAll()
        TestPidIdentityBinding()
        TestKillWaitsForRealExit()
        TestCloseWaitsForRealExit()
        TestKillForceWaitsForRealExit()
        TestInstallPromptHoldsIdentity()
        TestCancelDuringFinalClose()
        TestCancelBeforeNetlistLaunch()
        TestOddPathCharacters()
        TestCtrlCAtInstallPrompt()
        TestInstallOnceRejectsBraces()
        TestEmptyOptionValues()
        TestReopenAttached()
        TestReopenLaunched()
        TestReopenIdentity()
        TestReopenUnconfirmed()
        TestReopenBridgeOwner()
        TestNoForceWithoutPromptCheck()
        TestForceOnlyWhenSure()
        TestReopenLocks()
        TestInstallVerifyOnlyOwnRoot()
        TestUnreadableReplies()
        TestSaveFailures()
        TestMemoryReminder()
        TestInterruptedAfterDelete()
        TestExceptionsRoundTrip()
        TestPageWindowList()
    End Sub

End Module
