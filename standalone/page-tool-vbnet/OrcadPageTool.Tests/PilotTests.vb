Option Strict On
Option Explicit On

Imports System.IO
Imports System.Threading
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' 對話框自動駕駛：綁定目標行程、control id 0 的處理照 Python 語意、先記 notices 再按。
''' 時序一律「輪詢到預期狀態或期限到」：機器慢只會讓測試多等一下，不會讓它失敗。
''' </summary>
Public Module PilotTests

    ''' <summary>測試用的 pilot 期限（輪詢等預期的按鍵或執行緒結束）。</summary>
    Friend Const PilotDeadlineMs As Integer = 10000

    Private Function Btn(id As Integer, label As String) As KeyValuePair(Of Integer, String)
        Return New KeyValuePair(Of Integer, String)(id, label)
    End Function

    Private Function Dlg(h As Integer, title As String, text As String, ParamArray buttons As KeyValuePair(Of Integer, String)()) As Dialog
        Return New Dialog(New IntPtr(h), title, text, buttons)
    End Function

    ''' <summary>記錄每一次按鍵（hwnd、id、按下的時間）。</summary>
    Private Class PressLog
        Private ReadOnly _lock As New Object()
        Private ReadOnly _items As New List(Of Tuple(Of Integer, Integer, Double))
        Private ReadOnly _clock As Stopwatch = Stopwatch.StartNew()

        Public Sub Add(d As Dialog, cid As Integer)
            SyncLock _lock
                _items.Add(Tuple.Create(d.Hwnd.ToInt32(), cid, _clock.Elapsed.TotalSeconds))
            End SyncLock
        End Sub

        Public Function Items() As List(Of Tuple(Of Integer, Integer, Double))
            SyncLock _lock
                Return New List(Of Tuple(Of Integer, Integer, Double))(_items)
            End SyncLock
        End Function

        Public Function Ids(h As Integer) As List(Of Integer)
            Return Items().Where(Function(x) x.Item1 = h).Select(Function(x) x.Item2).ToList()
        End Function

        Public Function FirstId(h As Integer) As Integer?
            Dim l = Ids(h)
            Return If(l.Count > 0, CType(l(0), Integer?), Nothing)
        End Function

        ''' <summary>
        ''' 去彈跳：同一個框（hwnd＋id）不能連按。沒有冷卻的 pilot 每 0.1 秒（interval）就會再按一次；
        ''' 有 8 秒冷卻時，兩次按鍵至少隔 8 秒（機器慢讓 pilot 跑超過 8 秒時重按是規格允許的）。
        ''' 計時取在按鍵函式裡，跟 pilot 自己讀時間的時點有排程誤差，所以門檻放在 2 秒：
        ''' 抓得到連按，也不會因為機器慢而誤判。
        ''' </summary>
        Public Function CooldownViolations() As List(Of String)
            Dim bad As New List(Of String)
            For Each g In Items().GroupBy(Function(x) x.Item1.ToString() & ":" & x.Item2.ToString())
                Dim ts = g.Select(Function(x) x.Item3).ToList()
                For i = 1 To ts.Count - 1
                    If ts(i) - ts(i - 1) < 2.0 Then bad.Add("hwnd:id " & g.Key & ": " & (ts(i) - ts(i - 1)).ToString("0.00") & "s")
                Next
            Next
            Return bad
        End Function
    End Class

    ''' <summary>停掉 pilot 並輪詢到它的執行緒真的結束。</summary>
    Private Function StopAndJoin(pilot As DialogPilot) As Boolean
        pilot.Stop(0)
        Return WaitUntil(Function() Not pilot.IsAlive, PilotDeadlineMs)
    End Function

    Sub Pilot_TargetExited_PressesNothing()
        Section("[pilot] Pilot_TargetExited_PressesNothing")
        Dim p = Process.Start(New ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "PING.EXE"), "-n 2 127.0.0.1") With {
                              .UseShellExecute = False, .CreateNoWindow = True})
        Dim target = ProcessRef.Open(p.Id)          ' p 握著 handle，所以這一定是同一個行程
        CheckTrue("目標行程已結束（handle 仍持有）", WaitUntil(Function() target.HasExited, Patience))
        Dim enumCalls = 0
        Dim presses As New List(Of Integer)
        Dim pilot As New DialogPilot(target, "schematic", 0.1)
        pilot.EnumFn = Function(pid)
                           Interlocked.Increment(enumCalls)
                           Return New List(Of Dialog) From {Dlg(1, "pstswp", "fake notice", Btn(2, "OK"))}
                       End Function
        pilot.PressFn = Sub(d, cid)
                            SyncLock presses
                                presses.Add(cid)
                            End SyncLock
                        End Sub
        pilot.Start()
        ' 不先 Stop：目標已結束的 pilot 必須自己結束。要是它不理 HasExited，就會一直列舉、按鍵，
        ' 執行緒也不會結束，這裡等到期限就失敗。
        Dim ended = WaitUntil(Function() Not pilot.IsAlive, PilotDeadlineMs)
        CheckTrue("pilot 執行緒自行結束（期限 " & (PilotDeadlineMs \ 1000).ToString() & " 秒）", ended)
        pilot.Stop(0)
        Check("沒有任何按鍵呼叫", 0, presses.Count)
        Check("連列舉都沒有做", 0, Volatile.Read(enumCalls))
        p.Dispose()
    End Sub

    Sub Pilot_ButtonIdZero_FallsBackLikePython()
        Section("[pilot] Pilot_ButtonIdZero_FallsBackLikePython")
        Dim target = ProcessRef.Open(Process.GetCurrentProcess().Id)   ' 活著的目標
        Dim dialogs As New List(Of Dialog) From {
            Dlg(11, "Capture Custom Launch", "Skip custom TCL scripts?", Btn(0, "Yes"), Btn(0, "No")),
            Dlg(12, "About OrCAD Capture", "version 17.2", Btn(0, "OK")),
            Dlg(13, "OrCAD Capture", "QUESTION(ORCAP-1680): 要不要存回復原的專案", Btn(0, "是(Y)"), Btn(0, "否(N)")),
            Dlg(14, "Capture Custom Launch", "normal ids", Btn(6, "Yes"), Btn(5, "No")),
            Dlg(15, "Capture.exe", "Capture quit unexpectedly", Btn(0, "Close"), Btn(3, "Archive Project")),
            Dlg(16, "OrCAD Capture", "ORCAP-1680 again", Btn(0, "否(N)"), Btn(9, "No")),
            Dlg(17, "Save", "Do you want to save changes?", Btn(6, "Yes"), Btn(7, "No"))}
        Dim log As New PressLog()
        Dim pilot As New DialogPilot(target, "schematic", 0.1)
        pilot.EnumFn = Function(pid) dialogs
        pilot.PressFn = Sub(d, cid) log.Add(d, cid)
        pilot.Start()
        ' 輪詢到每一個該按的框都按過、存檔問句也列進 blocked 為止
        Dim expectedHwnds = {11, 12, 13, 14, 15, 16}
        Dim done = WaitUntil(Function() expectedHwnds.All(Function(h) log.FirstId(h).HasValue) AndAlso pilot.Blocked.Count >= 1,
                             PilotDeadlineMs)
        CheckTrue("所有該按的框都在期限內按過", done)
        CheckTrue("pilot 停得下來", StopAndJoin(pilot))
        Check("Custom Launch：No 的 id 是 0 -> 用預設 2（d.bid(""No"") or 2）", CType(2, Integer?), log.FirstId(11))
        Check("About：OK 的 id 是 0 -> 用預設 1", CType(1, Integer?), log.FirstId(12))
        Check("ORCAP-1680：否(N) 與 No 都找不到有效 id -> IDNO 7", CType(7, Integer?), log.FirstId(13))
        Check("Custom Launch：正常 id 照用（No=5）", CType(5, Integer?), log.FirstId(14))
        Check("崩潰框：Close 的 id 是 0 仍照 Python（is not None）按 0", CType(0, Integer?), log.FirstId(15))
        Check("ORCAP-1680：否(N) 是 0 -> 退到 No=9", CType(9, Integer?), log.FirstId(16))
        Check("存檔問句：一律不按", New List(Of Integer), log.Ids(17))
        Check("同一個框 8 秒內只按一次（冷卻）", New List(Of String), log.CooldownViolations())
        CheckTrue("存檔問句被列入 blocked（只列一次）", pilot.Blocked.Count = 1 AndAlso pilot.Blocked(0).Contains("Do you want to save"), pilot.Blocked)
        CheckTrue("崩潰旗標", pilot.Crashed)
        CheckTrue("崩潰框的全文記進 notices", pilot.Notices.Any(Function(n) n.Contains("quit unexpectedly")), pilot.Notices)
        target.Dispose()
    End Sub

    Sub Pilot_NoticeRecordedBeforePress()
        Section("[pilot] 單鈕通知框：按下去的那一刻 notices 已經有這個框")
        Dim target = ProcessRef.Open(Process.GetCurrentProcess().Id)
        Dim pilot As New DialogPilot(target, "cancel", 0.1)
        Dim seenAtPress As New List(Of Integer)
        pilot.EnumFn = Function(pid) New List(Of Dialog) From {Dlg(21, "pstswp", "ERROR(ORCAP-1240): Unable to open file", Btn(2, "確定"))}
        pilot.PressFn = Sub(d, cid)
                            SyncLock seenAtPress
                                seenAtPress.Add(pilot.Notices.Count)
                            End SyncLock
                        End Sub
        pilot.Start()
        Dim pressed = WaitUntil(Function()
                                    SyncLock seenAtPress
                                        Return seenAtPress.Count >= 1
                                    End SyncLock
                                End Function, PilotDeadlineMs)
        CheckTrue("期限內按了", pressed)
        CheckTrue("pilot 停得下來", StopAndJoin(pilot))
        Dim first As Integer = -1
        SyncLock seenAtPress
            If seenAtPress.Count > 0 Then first = seenAtPress(0)
        End SyncLock
        Check("第一次按的時候 notices 已經有 1 筆（先記再按）", 1, first)
        Dim notices = pilot.Notices
        CheckTrue("notices 是框的全文", notices.Count >= 1 AndAlso notices(0) = "[pstswp] ERROR(ORCAP-1240): Unable to open file  buttons={2:確定}", notices)
        CheckTrue("紀錄寫明是單鈕通知", pilot.Log.Any(Function(l) l.Contains("單鈕通知 -> 確定")), pilot.Log)
        target.Dispose()
    End Sub

    Sub Pilot_SelectProjectType()
        Section("[pilot] Select Project Type：cancel 模式只按 Cancel；schematic 模式先選 Schematic 再按 OK，每個 hwnd 只一次")
        For Each mode In {"cancel", "schematic"}
            Dim target = ProcessRef.Open(Process.GetCurrentProcess().Id)
            Dim pilot As New DialogPilot(target, mode, 0.1)
            pilot.RadioPauseMs = 10
            Dim log As New PressLog()
            pilot.EnumFn = Function(pid) New List(Of Dialog) From {
                Dlg(31, "Select Project Type", "", Btn(1, "OK"), Btn(2, "Cancel"), Btn(1001, "Schematic"), Btn(1002, "PCB"))}
            pilot.PressFn = Sub(d, cid) log.Add(d, cid)
            Dim want = If(mode = "cancel", New List(Of Integer) From {2}, New List(Of Integer) From {1001, 1})
            pilot.Start()
            ' 輪詢到預期的按鍵都出現（或期限到），再停掉 pilot
            Dim done = WaitUntil(Function() log.Ids(31).Count >= want.Count, PilotDeadlineMs)
            CheckTrue(mode & " 模式：期限內按完", done, log.Ids(31))
            CheckTrue(mode & " 模式：pilot 停得下來", StopAndJoin(pilot))
            Dim ids = log.Ids(31)
            Check(mode & " 模式：按鍵順序", want, ids.Take(want.Count).ToList())
            ' 之後若有重按，一定是 8 秒冷卻之後（機器慢時規格允許），不能是連按
            Check(mode & " 模式：沒有在 8 秒內重按", New List(Of String), log.CooldownViolations())
            target.Dispose()
        Next
    End Sub

    Public Sub RunAll()
        Pilot_TargetExited_PressesNothing()
        Pilot_ButtonIdZero_FallsBackLikePython()
        Pilot_NoticeRecordedBeforePress()
        Pilot_SelectProjectType()
    End Sub

End Module
