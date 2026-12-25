Option Strict On
Option Explicit On

Imports System.IO
Imports System.Reflection
Imports System.Threading

Namespace OrcadPageTool

    ''' <summary>
    ''' OrCAD Capture 批次刪頁工具（含 capbridge 自動部署）。只保留頁名符合 regex 的 schematic page，
    ''' 其餘刪除；另可在存檔驗收後用 pstswp 產生 Allegro netlist。Windows only。
    ''' <para>
    ''' 注意：<see cref="EnsureBridge"/>（以及會呼叫它的 <see cref="Scan"/>、<see cref="Prune"/>）在機器上
    ''' 完全沒有任何 shim 時會自動安裝 autoload，不會詢問；之後每次啟動 Capture 都會在
    ''' 127.0.0.1:9925 開一個沒有身分驗證的 port。這個 port 只綁 loopback，但這台機器上的
    ''' 任何帳號、任何程式都連得到。
    ''' </para>
    ''' </summary>
    Partial Public NotInheritable Class PageTool

        Private Sub New()
        End Sub

        Public Const BridgeHost As String = "127.0.0.1"
        Public Const BridgePort As Integer = 9925
        Friend Const US As Char = ChrW(&H1F)

        ''' <summary>寫進 shim 的識別標記，用來分辨 capbridgeInit.tcl 是不是本工具寫的；別人的不覆蓋。</summary>
        Public Const ShimMarker As String = "ORCAD_PAGE_TOOL_SHIM_V1"
        Public Shared ReadOnly ShimRel As String = Path.Combine("tools", "capture", "tclscripts", "capAutoLoad", "capbridgeInit.tcl")
        Public Shared ReadOnly AutoloadRel As String = Path.Combine("tools", "capture", "tclscripts", "capAutoLoad")

        ''' <summary>
        ''' 中斷訊號（CLI 的 Ctrl+C）。所有輪詢等待都會檢查它，取消時拋 OperationCanceledException，
        ''' 清理（砍掉 pstswp、刪暫存資料夾、停掉自動駕駛）照樣做完。對應 Python 的 KeyboardInterrupt。
        ''' </summary>
        Friend Shared CancelToken As CancellationToken = CancellationToken.None

        ''' <summary>可被中斷的 sleep。</summary>
        Friend Shared Sub Pause(ms As Integer)
            Dim tok = CancelToken
            If Not tok.CanBeCanceled Then
                Thread.Sleep(Math.Max(0, ms))
                Return
            End If
            tok.ThrowIfCancellationRequested()
            If tok.WaitHandle.WaitOne(Math.Max(0, ms)) Then Throw New OperationCanceledException(tok)
        End Sub

        ''' <summary>不拋例外的 sleep；已中斷時回 True（給 Finally 裡的清理用）。</summary>
        Friend Shared Function PauseQuiet(ms As Integer) As Boolean
            Dim tok = CancelToken
            If Not tok.CanBeCanceled Then
                Thread.Sleep(Math.Max(0, ms))
                Return False
            End If
            If tok.IsCancellationRequested Then Return True
            Return tok.WaitHandle.WaitOne(Math.Max(0, ms))
        End Function

        Friend Shared Sub ThrowIfCancelled()
            CancelToken.ThrowIfCancellationRequested()
        End Sub

        ''' <summary>Python 的 <c>except Exception</c>：不吃掉中斷。</summary>
        Friend Shared Function IsCancel(ex As Exception) As Boolean
            Return TypeOf ex Is OperationCanceledException
        End Function

        ' ---- 輸出 ----
        Friend Shared Sub Print(Optional m As String = "")
            Console.Out.WriteLine(m)
            Console.Out.Flush()
        End Sub

        ' ---- 位置 ----

        ''' <summary>本 DLL 所在的資料夾（Assembly.Location）；install --once 只看這裡。</summary>
        Friend Shared ReadOnly Property AssemblyDir As String
            Get
                If Seams.AssemblyDirOverride IsNot Nothing Then Return Seams.AssemblyDirOverride
                Dim loc = GetType(PageTool).Assembly.Location
                If String.IsNullOrEmpty(loc) Then Return ""        ' 從記憶體載入時沒有位置
                Return Path.GetDirectoryName(loc)
            End Get
        End Property

        ''' <summary>
        ''' DLL 旁邊的 capbridge.tcl（只給 install --once 印路徑用；安裝時用內嵌資源）。
        ''' DLL 沒有檔案位置（從記憶體載入）時回 Nothing，不退回目前資料夾。
        ''' </summary>
        Public Shared ReadOnly Property PayloadBesideDll As String
            Get
                Dim d = AssemblyDir
                If String.IsNullOrEmpty(d) Then Return Nothing
                Return Path.Combine(d, "capbridge.tcl")
            End Get
        End Property

        ''' <summary>payload 的安裝資料夾：%LOCALAPPDATA%\OrcadPageTool（放在 Cadence 樹外面）。</summary>
        Public Shared ReadOnly Property InstallDir As String
            Get
                If Seams.InstallDirOverride IsNot Nothing Then Return Seams.InstallDirOverride
                Dim lad = Environment.GetEnvironmentVariable("LOCALAPPDATA")
                If lad Is Nothing Then lad = AssemblyDir
                If String.IsNullOrEmpty(lad) Then lad = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)
                Return Path.Combine(lad, "OrcadPageTool")
            End Get
        End Property

        Public Shared ReadOnly Property InstalledTcl As String
            Get
                Return Path.Combine(InstallDir, "capbridge.tcl")
            End Get
        End Property

        ' ---- 內嵌資源 ----

        Friend Shared Function ResourceBytes(name As String) As Byte()
            Using s = GetType(PageTool).Assembly.GetManifestResourceStream(name)
                If s Is Nothing Then Return Nothing
                Using ms As New MemoryStream()
                    s.CopyTo(ms)
                    Return ms.ToArray()
                End Using
            End Using
        End Function

        ''' <summary>capbridge.tcl 的位元組（建置時嵌入）。</summary>
        Friend Shared Function PayloadBytes() As Byte()
            Return ResourceBytes("capbridge.tcl")
        End Function

        Private Shared _tclLib As String

        ''' <summary>送進 Capture 的 Tcl 函式庫，與 Python 版的 TCL_LIB 位元組相同。</summary>
        Public Shared ReadOnly Property TclLib As String
            Get
                If _tclLib Is Nothing Then
                    Dim b = ResourceBytes("page_tool_lib.tcl")
                    _tclLib = New Text.UTF8Encoding(False, True).GetString(b)
                End If
                Return _tclLib
            End Get
        End Property

        ' ---- 對話框 ----

        ''' <summary>指定行程目前可見的 #32770 對話框。視窗列舉失敗時回已經列到的（自動駕駛用）。</summary>
        Public Shared Function Dialogs(pid As Integer) As List(Of Dialog)
            Return DialogsOf(Win.Tops(pid))
        End Function

        ''' <summary>與 Dialogs 相同，但視窗列舉失敗時拋例外，不回不完整的清單（關閉流程找存檔問句用）。</summary>
        Friend Shared Function DialogsStrict(pid As Integer) As List(Of Dialog)
            Return DialogsOf(Win.Tops(pid, strict:=True))
        End Function

        Private Shared Function DialogsOf(tops As List(Of IntPtr)) As List(Of Dialog)
            Dim out As New List(Of Dialog)
            For Each h In tops
                If Win.Cls(h) = DialogPilot.DlgClass AndAlso NativeMethods.IsWindowVisible(h) Then
                    out.Add(New Dialog(h))
                End If
            Next
            Return out
        End Function

        ''' <summary>那個行程目前開著的頁面視窗（hwnd, 標題）。列不出視窗時拋 BridgeException，不當成沒有視窗。</summary>
        Private Shared Function PageWindows(pid As Integer) As List(Of Tuple(Of IntPtr, String))
            Dim tops As List(Of IntPtr)
            Try
                tops = Win.Tops(pid, strict:=True)
            Catch ex As InvalidOperationException
                Throw New BridgeException("列不出 Capture 的視窗（EnumWindows 失敗），無法確認頁面視窗都關了 —— 中止。" & vbLf &
                                          "還沒有刪頁，設計沒有被動到；頁面視窗可能已經關掉一部分。", ex)
            End Try
            Dim found As New List(Of Tuple(Of IntPtr, String))
            For Each top In tops
                For Each k In Win.Kids(top)
                    If Win.Cls(k) <> "MDIClient" Then Continue For
                    For Each m In Win.Kids(k)
                        If NativeMethods.GetParent(m) <> k Then Continue For
                        Dim t = Win.Text(m)
                        If t.Contains("(") AndAlso t.Contains(":") AndAlso t.Contains(")") Then
                            found.Add(Tuple.Create(m, t))
                        End If
                    Next
                Next
            Next
            Return found
        End Function

        ''' <summary>
        ''' 關掉頁面 MDI 子視窗，輪詢到真的關完；關完之後重新列一次，確認沒有頁面視窗才算數。
        ''' 只碰標題形如 "/ - (SCHEMATIC1 : PAGE_NAME)" 的視窗；
        ''' Start Page 與專案管理員不是這個形狀，不會被碰。標題裡沒有設計名稱，分不出是哪一份設計的頁面，
        ''' 所以同一個 Capture 裡其他設計的頁面視窗也會被關掉。回傳（關閉數量, 關不掉的視窗）；列不出視窗時拋 BridgeException。
        ''' </summary>
        Friend Shared Function ClosePageWindows(pid As Integer, Optional timeout As Double = 30.0) As Tuple(Of Integer, List(Of Tuple(Of IntPtr, String)))
            Dim targets = PageWindows(pid)
            For Each x In targets
                NativeMethods.PostMessage(x.Item1, NativeMethods.WM_CLOSE, IntPtr.Zero, IntPtr.Zero)
            Next
            Dim sw = Stopwatch.StartNew()
            Do
                Dim remaining = targets.Where(Function(x) NativeMethods.IsWindow(x.Item1)).ToList()
                If remaining.Count = 0 Then remaining = PageWindows(pid)
                If remaining.Count = 0 OrElse sw.Elapsed.TotalSeconds >= timeout Then
                    Return Tuple.Create(targets.Count, remaining)
                End If
                Pause(250)
            Loop
        End Function

    End Class

End Namespace
