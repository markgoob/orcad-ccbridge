Option Strict On
Option Explicit On

Imports System.Globalization
Imports System.Text
Imports System.Threading

Namespace OrcadPageTool

    ''' <summary>一個 #32770 對話框的快照：標題、Static 文字、按鈕（control id 與去掉 &amp; 的標籤）。</summary>
    Public NotInheritable Class Dialog
        Public ReadOnly Property Hwnd As IntPtr
        Public ReadOnly Property Title As String
        Public ReadOnly Property Text As String
        Public ReadOnly Property Buttons As IReadOnlyList(Of KeyValuePair(Of Integer, String))

        Friend Sub New(hwnd As IntPtr)
            Me.Hwnd = hwnd
            Title = Win.Text(hwnd)
            Dim st As New List(Of String)
            Dim bt As New List(Of KeyValuePair(Of Integer, String))
            For Each k In Win.Kids(hwnd)
                Dim c = Win.Cls(k)
                Dim t = Win.Text(k)
                If Py.Strip(t).Length = 0 Then Continue For
                If c = "Static" Then
                    st.Add(String.Join(" ", Py.SplitWs(t)))
                ElseIf c = "Button" Then
                    bt.Add(New KeyValuePair(Of Integer, String)(NativeMethods.GetDlgCtrlID(k), Py.Strip(t.Replace("&", ""))))
                End If
            Next
            Text = String.Join(" / ", st)
            Buttons = bt
        End Sub

        ''' <summary>測試用：直接給內容，不讀真的視窗。</summary>
        Friend Sub New(hwnd As IntPtr, title As String, text As String, buttons As IEnumerable(Of KeyValuePair(Of Integer, String)))
            Me.Hwnd = hwnd
            Me.Title = title
            Me.Text = text
            Me.Buttons = buttons.ToList()
        End Sub

        Public ReadOnly Property Hay As String
            Get
                Return Title & " / " & Text
            End Get
        End Property

        ''' <summary>標籤（不分大小寫）對應的 control id；找不到回 Nothing。</summary>
        Public Function Bid(label As String) As Integer?
            Dim want = label.ToLowerInvariant()
            For Each b In Buttons
                If b.Value.ToLowerInvariant() = want Then Return b.Key
            Next
            Return Nothing
        End Function

        ''' <summary>
        ''' Python 的 <c>d.bid(x) or 預設</c>：找不到或 control id 為 0（Python 的假值）都改用預設。
        ''' </summary>
        Friend Shared Function OrDefault(id As Integer?, fallback As Integer) As Integer
            If id.HasValue AndAlso id.Value <> 0 Then Return id.Value
            Return fallback
        End Function

        ''' <summary>對話框送 WM_COMMAND。比 BM_CLICK 可靠，BM_CLICK 對崩潰對話框沒有作用。</summary>
        Public Sub Press(cid As Integer)
            Dim hook = Seams.PressHook
            If hook IsNot Nothing Then
                hook(Me, cid)
            Else
                PressCore(cid)
            End If
        End Sub

        Friend Sub PressCore(cid As Integer)
            NativeMethods.SetForegroundWindow(Hwnd)
            NativeMethods.PostMessage(Hwnd, NativeMethods.WM_COMMAND, New IntPtr(cid), IntPtr.Zero)
        End Sub

        Public Overrides Function ToString() As String
            Dim b = String.Join(", ", Buttons.Select(Function(x) x.Key.ToString(CultureInfo.InvariantCulture) & ":" & x.Value))
            Return "[" & Title & "] " & Text & "  buttons={" & b & "}"
        End Function
    End Class

    ''' <summary>視窗列舉的小工具（對應 Python 的 _text／_cls／_pid_of／_tops／_kids）。</summary>
    Friend NotInheritable Class Win
        Private Sub New()
        End Sub

        Friend Shared Function Text(h As IntPtr) As String
            Dim b As New StringBuilder(4096)
            NativeMethods.GetWindowText(h, b, 4096)
            Return b.ToString()
        End Function

        Friend Shared Function Cls(h As IntPtr) As String
            Dim b As New StringBuilder(256)
            NativeMethods.GetClassName(h, b, 256)
            Return b.ToString()
        End Function

        Friend Shared Function PidOf(h As IntPtr) As Integer
            Dim p As Integer
            NativeMethods.GetWindowThreadProcessId(h, p)
            Return p
        End Function

        ''' <summary>
        ''' 那個行程的最上層視窗。EnumWindows 失敗時清單不完整：strict 為 True 就拋 InvalidOperationException，
        ''' 否則照舊回已經列到的。
        ''' </summary>
        Friend Shared Function Tops(pid As Integer, Optional strict As Boolean = False) As List(Of IntPtr)
            Dim out As New List(Of IntPtr)
            Dim cb As NativeMethods.EnumWindowsProc =
                Function(h, l)
                    If PidOf(h) = pid Then out.Add(h)
                    Return True
                End Function
            Dim ok = If(Seams.EnumWindowsFn IsNot Nothing, Seams.EnumWindowsFn(cb), NativeMethods.EnumWindows(cb, IntPtr.Zero))
            GC.KeepAlive(cb)
            If strict AndAlso Not ok Then Throw New InvalidOperationException("EnumWindows 失敗，視窗清單不完整")
            Return out
        End Function

        Friend Shared Function Kids(h As IntPtr) As List(Of IntPtr)
            Dim out As New List(Of IntPtr)
            Dim cb As NativeMethods.EnumWindowsProc =
                Function(k, l)
                    out.Add(k)
                    Return True
                End Function
            NativeMethods.EnumChildWindows(h, cb, IntPtr.Zero)
            GC.KeepAlive(cb)
            Return out
        End Function
    End Class

    ''' <summary>
    ''' 背景執行緒，在等 bridge 回應的同時依固定的規則按掉一部分對話框。
    ''' modal dialog 會擋住 bridge，而 bridge 就跑在被擋住的那個執行緒上，只能從行程外面清。
    ''' 規則、順序、8 秒冷卻都與 Python 版相同；另外持有目標行程的 handle，每一輪先確認目標
    ''' 還活著，已結束就停止（不會按到 PID 被重用的別的行程的框）。
    ''' </summary>
    Public NotInheritable Class DialogPilot

        Public Const DlgClass As String = "#32770"
        Friend Shared ReadOnly BlockPatterns As String() = {"do you want to save", "save changes", "orcap-2151"}
        Friend Const RecoveryPrompt As String = "orcap-1680"
        Friend Const IDNO As Integer = 7        ' 中文版 Capture：是=6 否=7 取消=2 確定=1

        Public ReadOnly Property Pid As Integer
        Public ReadOnly Property ProjectType As String
        Public ReadOnly Property Interval As Double

        Private ReadOnly _target As ProcessRef
        Private ReadOnly _stop As New ManualResetEvent(False)
        Private ReadOnly _lock As New Object()
        Private ReadOnly _log As New List(Of String)
        Private ReadOnly _blocked As New List(Of String)
        Private ReadOnly _notices As New List(Of String)
        Private _crashed As Boolean
        Private _thread As Thread

        ''' <summary>測試用：列舉對話框的函式（預設 PageTool.Dialogs）。</summary>
        Friend EnumFn As Func(Of Integer, List(Of Dialog))
        ''' <summary>測試用：按鈕的函式（預設 Dialog.Press）。</summary>
        Friend PressFn As Action(Of Dialog, Integer)
        ''' <summary>測試用：select project type 之間的停頓（毫秒）。</summary>
        Friend RadioPauseMs As Integer = 300

        Public Sub New(pid As Integer, Optional projectType As String = "schematic", Optional interval As Double = 1.0)
            Me.New(ProcessRef.Open(pid), projectType, interval)
        End Sub

        Friend Sub New(target As ProcessRef, projectType As String, interval As Double)
            _target = target
            Pid = target.Pid
            Me.ProjectType = projectType
            Me.Interval = interval
            EnumFn = AddressOf PageTool.Dialogs
            PressFn = Sub(d, c) d.Press(c)
        End Sub

        ''' <summary>事件紀錄（複本）。</summary>
        Public ReadOnly Property Log As List(Of String)
            Get
                SyncLock _lock
                    Return New List(Of String)(_log)
                End SyncLock
            End Get
        End Property

        ''' <summary>被擋下、沒有自動回答的對話框（會寫檔的問句）。</summary>
        Public ReadOnly Property Blocked As List(Of String)
            Get
                SyncLock _lock
                    Return New List(Of String)(_blocked)
                End SyncLock
            End Get
        End Property

        ''' <summary>單鈕通知框與崩潰框的全文，每按一次記一筆；Netlist 拿它判斷失敗原因。</summary>
        Public ReadOnly Property Notices As List(Of String)
            Get
                SyncLock _lock
                    Return New List(Of String)(_notices)
                End SyncLock
            End Get
        End Property

        Public ReadOnly Property Crashed As Boolean
            Get
                SyncLock _lock
                    Return _crashed
                End SyncLock
            End Get
        End Property

        Public ReadOnly Property IsAlive As Boolean
            Get
                Dim t = _thread
                Return t IsNot Nothing AndAlso t.IsAlive
            End Get
        End Property

        Public Sub Start()
            Dim t As New Thread(AddressOf Run)
            t.IsBackground = True
            t.Name = "DialogPilot " & Pid.ToString(CultureInfo.InvariantCulture)
            _thread = t
            t.Start()
        End Sub

        ''' <summary>
        ''' 停止前先多守 drainS 秒。Capture 常在 bridge 呼叫已經返回之後才把對話框跳出來；
        ''' 馬上停掉的話那個框會留在畫面上，擋住下一次操作。被擋下的框故意不按、會一直在，
        ''' 所以有硬上限 max(drainS*4, 30) 秒。
        ''' </summary>
        Public Sub [Stop](Optional drainS As Double = 6.0)
            If drainS > 0 AndAlso IsAlive Then
                Dim sw = Stopwatch.StartNew()
                Dim deadline = drainS
                Dim hardStop = Math.Max(drainS * 4, 30.0)
                While sw.Elapsed.TotalSeconds < deadline AndAlso sw.Elapsed.TotalSeconds < hardStop
                    Try
                        If Not _target.HasExited AndAlso EnumFn(Pid).Count > 0 Then
                            deadline = sw.Elapsed.TotalSeconds + drainS   ' 有動靜就重新計時
                        End If
                    Catch ex As Exception
                    End Try
                    ' Stop 常在 Finally 裡被呼叫：已經中斷（Ctrl+C）就不再多守，也不拋例外
                    If PageTool.PauseQuiet(500) Then Exit While
                End While
            End If
            _stop.Set()
        End Sub

        Private Sub Note(m As String)
            SyncLock _lock
                _log.Add(DateTime.Now.ToString("HH:mm:ss", CultureInfo.InvariantCulture) & "  " & m)
            End SyncLock
        End Sub

        Private Sub Run()
            Dim seen As New HashSet(Of IntPtr)
            Dim pressed As New Dictionary(Of IntPtr, Double)   ' hwnd -> 上次按下的時間（秒）
            Dim clock = Stopwatch.StartNew()
            Dim nowS As Func(Of Double) = Function() clock.Elapsed.TotalSeconds + 1000000.0

            ' 同一個 hwnd 在 cooldown 內只按一次。notice=True 時先記 notices 再按：
            ' 按下去之後行程可能馬上結束，Netlist 在另一個執行緒讀 notices。
            Dim once As Func(Of Dialog, Integer, String, Boolean, Boolean) =
                Function(d, cid, noteText, notice)
                    Dim n = nowS()
                    Dim last As Double = 0.0
                    pressed.TryGetValue(d.Hwnd, last)
                    If n - last < 8.0 Then Return False
                    pressed(d.Hwnd) = n
                    If notice Then
                        SyncLock _lock
                            _notices.Add(d.ToString())
                        End SyncLock
                    End If
                    PressFn(d, cid)
                    Note(noteText)
                    Return True
                End Function

            Try
                While Not _stop.WaitOne(0)
                    ' 目標行程已結束就停止，不再列舉、不再按任何框
                    If _target.HasExited Then Exit While
                    Dim ds As List(Of Dialog)
                    Try
                        ds = EnumFn(Pid)
                    Catch ex As Exception
                        ds = New List(Of Dialog)
                    End Try
                    For Each d In ds
                        Dim low = d.Hay.ToLowerInvariant()

                        ' 崩潰後的下一次啟動會問要不要跳過自訂 TCL。選 Yes 會安靜地停用
                        ' autoload，症狀只是 bridge 沒在聽。一定要選 No。
                        If low.Contains("custom launch") OrElse low.Contains("skip custom tcl") Then
                            once(d, Dialog.OrDefault(d.Bid("No"), 2),
                                 "Capture Custom Launch 安全模式 -> No（保留 autoload）", False)
                            Continue For
                        End If

                        If low.Contains(RecoveryPrompt) Then
                            once(d, Dialog.OrDefault(d.Bid("否(N)"), Dialog.OrDefault(d.Bid("No"), IDNO)),
                                 "ORCAP-1680 復原提示 -> 否（不寫回磁碟；「是」永遠不按）", False)
                            Continue For
                        End If

                        If BlockPatterns.Any(Function(p) low.Contains(p)) Then
                            If seen.Add(d.Hwnd) Then
                                SyncLock _lock
                                    _blocked.Add(d.ToString())
                                End SyncLock
                                Note("BLOCKED（會寫檔，留給人決定）: " & d.ToString())
                            End If
                            Continue For
                        End If

                        If low.Contains("quit unexpectedly") Then
                            SyncLock _lock
                                _crashed = True
                            End SyncLock
                            Dim cid = d.Bid("Close")
                            If cid.HasValue Then
                                once(d, cid.Value, "Capture 崩潰，按 Close（不按 Archive Project）", True)
                            End If
                            Continue For
                        End If

                        If low.Contains("select project type") OrElse low.Contains("associated project") Then
                            ' 每個 hwnd 只處理一次，多按一次 OK 就多開一個設計
                            Dim last As Double = 0.0
                            pressed.TryGetValue(d.Hwnd, last)
                            If nowS() - last < 8.0 Then Continue For
                            If ProjectType = "cancel" Then
                                Dim cid = d.Bid("Cancel")
                                If cid.HasValue Then
                                    once(d, cid.Value, "Select Project Type -> Cancel（不建立 .opj）", False)
                                End If
                            Else
                                Dim rid = d.Bid("Schematic")
                                If rid.HasValue Then
                                    PressFn(d, rid.Value)            ' 選單選鈕，不會關閉對話框
                                    Thread.Sleep(RadioPauseMs)
                                End If
                                Dim cid = d.Bid("OK")
                                If cid.HasValue Then
                                    once(d, cid.Value, "Select Project Type -> Schematic + OK（會建立 .opj）", False)
                                End If
                            End If
                            Continue For
                        End If

                        If low.Contains("about orcad capture") Then
                            once(d, Dialog.OrDefault(d.Bid("OK"), 1), "關掉 About 視窗", False)
                            Continue For
                        End If

                        If low.Contains("not properly closed") AndAlso low.Contains("re-loaded") Then
                            once(d, 1, "未正常關閉通知 -> 確定（重新載入）", False)
                            Continue For
                        End If

                        ' 其餘的單鈕框一律按掉，留著會把 bridge 擋死。只看有文字的按鈕數量，沒有另外
                        ' 判斷按下去是否安全，也不檢查按鈕看不看得見、能不能按。不比對字串，是因為
                        ' 介面語言與 control id 都靠不住（ORCAP-1240 的「確定」id 是 2）。
                        ' 認得出來的存檔問句在上面已經被攔下。
                        If d.Buttons.Count = 1 Then
                            Dim t = d.Text
                            If t.Length > 90 Then t = t.Substring(0, 90)
                            once(d, d.Buttons(0).Key, "單鈕通知 -> " & d.Buttons(0).Value & "：" & t, True)
                            Continue For
                        End If

                        If seen.Add(d.Hwnd) Then
                            Note("UNKNOWN（多個選項，不敢替你選，留著）: " & d.ToString())
                        End If
                    Next
                    If _stop.WaitOne(CInt(Interval * 1000)) Then Exit While
                End While
            Catch ex As Exception
                ' 背景執行緒的例外會讓整個行程結束；這裡跟 Python 的執行緒一樣只結束自己
                Note("自動駕駛停止（" & ex.GetType().Name & "：" & ex.Message & "）")
            Finally
                _target.Dispose()
            End Try
        End Sub

    End Class

End Namespace
