Option Strict On
Option Explicit On

Imports System.IO
Imports System.Net
Imports System.Net.Sockets
Imports System.Text
Imports System.Threading
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' 有界的 bridge client 與百分比編碼（預期值由 Python 產生）。
''' 假的 bridge 是本機 loopback 上的 TcpListener（隨機 port，經由 Seams.PortOverride 指過去）。
''' </summary>
Public Module BridgeTests

    ''' <summary>一次性的假 bridge：接受一個連線，讀到換行，交給 handler 回應。</summary>
    Private Class FakeBridge
        Implements IDisposable
        Public ReadOnly Listener As TcpListener
        Public Received As String
        Private ReadOnly _thread As Thread

        Public Sub New(handler As Action(Of NetworkStream))
            Listener = New TcpListener(IPAddress.Loopback, 0)
            Listener.Start()
            _thread = New Thread(Sub()
                                     Try
                                         Using c = Listener.AcceptTcpClient()
                                             Dim ns = c.GetStream()
                                             Dim buf As New MemoryStream()
                                             Dim one(0) As Byte
                                             While True
                                                 Dim n = ns.Read(one, 0, 1)
                                                 If n = 0 Then Exit While
                                                 buf.WriteByte(one(0))
                                                 If one(0) = 10 Then Exit While
                                             End While
                                             Received = Encoding.ASCII.GetString(buf.ToArray())
                                             handler(ns)
                                         End Using
                                     Catch ex As Exception
                                     End Try
                                 End Sub)
            _thread.IsBackground = True
            _thread.Start()
            Seams.PortOverride = Port
        End Sub

        Public ReadOnly Property Port As Integer
            Get
                Return DirectCast(Listener.LocalEndpoint, IPEndPoint).Port
            End Get
        End Property

        Public Sub Dispose() Implements IDisposable.Dispose
            Seams.PortOverride = Nothing
            Try
                Listener.Stop()
            Catch ex As Exception
            End Try
            _thread.Join(5000)
        End Sub
    End Class

    Private Sub Send(ns As NetworkStream, s As String)
        Dim b = Encoding.ASCII.GetBytes(s)
        ns.Write(b, 0, b.Length)
        ns.Flush()
    End Sub

    Private Function B64(s As String) As String
        Return Encoding.UTF8.GetString(Convert.FromBase64String(s))
    End Function

    Private Function DataFile(name As String) As String
        Return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "testdata", name)
    End Function

    Sub TestQuoteVectors()
        Section("[百分比編碼] 百分比編碼與 Python quote(s, safe="""") 逐一相同（預期值由 Python 產生）")
        Dim n = 0
        Dim bad As New List(Of String)
        For Each line In File.ReadAllLines(DataFile("quote_vectors.tsv"))
            If line.Length = 0 Then Continue For
            Dim f = line.Split(ControlChars.Tab)
            Dim input = B64(f(0))
            Dim want = B64(f(1))
            Dim got = Py.Quote(input)
            n += 1
            If got <> want Then bad.Add("len=" & input.Length.ToString())
        Next
        CheckTrue("quote 向量數量 >= 15", n >= 15, n)
        Check("quote 全部相同（含中文、{}、%、換行、9000 字元、TCL_LIB 全文、非 BMP）", New List(Of String), bad)
        ExpectThrows(Of ArgumentException)("quote 落單的 surrogate -> 拒絕（Python: UnicodeEncodeError）",
                                           Sub() Py.Quote("a" & ChrW(&HD800) & "b"))
    End Sub

    Sub TestUnquoteVectors()
        Section("[百分比解碼] 百分比解碼：位元組 -> UTF-8（壞位元組 U+FFFD），與 Python unquote(errors=""replace"") 相同")
        ' 已知差異（解碼一律用 UTF8.GetString）：.NET Framework 對「編碼成 UTF-8 的 surrogate」與
        ' 「超過 U+10FFFF」這兩種不合法序列，替換成 U+FFFD 的個數比 Python 少。兩邊都不會留下 %XX、
        ' 都不會拋例外，差別只在 U+FFFD 的個數；這裡把 .NET 的實際結果釘住，其餘向量必須與 Python 相同。
        Dim knownDiff As New Dictionary(Of String, String) From {
            {"%ED%A0%80", New String(ChrW(&HFFFD), 2)},
            {"%F4%90%80%80", New String(ChrW(&HFFFD), 3)}}
        Dim n = 0
        Dim bad As New List(Of String)
        For Each line In File.ReadAllLines(DataFile("unquote_vectors.tsv"))
            If line.Length = 0 Then Continue For
            Dim f = line.Split(ControlChars.Tab)
            Dim token = B64(f(0))
            Dim want = B64(f(1))
            Dim got = Py.UnquoteToken(token)
            n += 1
            If knownDiff.ContainsKey(token) Then
                Check("已知差異 " & token & "：Python " & want.Length.ToString() & " 個 U+FFFD、.NET " & knownDiff(token).Length.ToString() & " 個",
                      knownDiff(token), got)
                CheckTrue("已知差異 " & token & "：Python 端確實全是 U+FFFD", want.All(Function(c) c = ChrW(&HFFFD)))
                Continue For
            End If
            If got <> want Then
                bad.Add(token & " -> " & String.Join(" ", got.Select(Function(c) AscW(c).ToString("X4"))) &
                        " (Python " & String.Join(" ", want.Select(Function(c) AscW(c).ToString("X4"))) & ")")
            End If
        Next
        CheckTrue("unquote 向量數量 >= 15", n >= 15, n)
        Check("unquote 全部相同", New List(Of String), bad)
    End Sub

    Private Function Timed(act As Action, ByRef seconds As Double) As Exception
        Dim sw = Stopwatch.StartNew()
        Dim e = Catching(act)
        seconds = sw.Elapsed.TotalSeconds
        Return e
    End Function

    Sub TestBridgeClient()
        Section("[bridge client] bridge client：格式、切割、token 正規式、上限、整體期限")
        Dim secs As Double

        ' 正常回應、送出的封包
        Dim script = "::pp::scan {^KEEP_[0-9]+.*} 1 {D:/設計/a b.DSN}"
        Using fb As New FakeBridge(Sub(ns) Send(ns, "0 abc%20d%E4%B8%AD" & vbLf & "trailing ignored"))
            Check("正常回應解碼", "abc d中", PageTool.Tcl(script, 5.0))
            Check("送出的封包 = ::ccb::ev + quote + LF", "::ccb::ev " & Py.Quote(script) & vbLf, fb.Received)
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "1 boom%21" & vbLf))
            Dim e = ExpectThrows(Of CaptureException)("結果碼非 0 -> CaptureException", Sub() PageTool.Tcl("x", 5.0))
            If e IsNot Nothing Then Check("CaptureException 的內容是解碼後的結果", "boom!", e.Message)
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "0 a b" & vbLf))
            Dim e = ExpectThrows(Of BridgeException)("第一個空白切開：token 'a b' 含空白 -> 不合法", Sub() PageTool.Tcl("x", 5.0))
            If e IsNot Nothing Then Check("訊息", "回覆的 token 格式不合法", e.Message)
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "0" & vbLf))
            Check("沒有空白：token 是空字串 -> 回空字串", "", PageTool.Tcl("x", 5.0))
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "0 abc" & vbCrLf))
            ExpectThrows(Of BridgeException)("token 結尾的 CR 不被 \z 接受", Sub() PageTool.Tcl("x", 5.0))
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "0 ab%2" & vbLf))
            ExpectThrows(Of BridgeException)("不完整的 %XX -> 不合法", Sub() PageTool.Tcl("x", 5.0))
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "0 %C3%28%FF" & vbLf))
            Check("壞 UTF-8 -> U+FFFD（不是原樣保留 %XX）", ChrW(&HFFFD) & "(" & ChrW(&HFFFD), PageTool.Tcl("x", 5.0))
        End Using

        Using fb As New FakeBridge(Sub(ns) Send(ns, "0 abc"))
            Dim e = ExpectThrows(Of BridgeException)("回應沒有換行就斷線 -> 不完整的封包", Sub() PageTool.Tcl("x", 5.0))
            If e IsNot Nothing Then CheckTrue("訊息提到不完整", e.Message.Contains("不完整"), e.Message)
        End Using

        ' 64 MB 上限：送 80 MB 沒有換行之後連線保持開著（最多 150 秒）。只有上限能讓讀取提早結束：
        ' 沒有上限的話會一直讀到 120 秒的期限，訊息也會是逾時而不是 64 MB。
        Using fb As New FakeBridge(Sub(ns)
                                       Dim chunk(1024 * 1024 - 1) As Byte
                                       For i = 0 To chunk.Length - 1
                                           chunk(i) = 97
                                       Next
                                       Try
                                           For i = 1 To 80
                                               ns.Write(chunk, 0, chunk.Length)
                                           Next
                                           ns.ReadTimeout = 150000
                                           Dim one(0) As Byte
                                           ns.Read(one, 0, 1)            ' 等對方關閉連線（或 150 秒）
                                       Catch ex As Exception
                                       End Try
                                   End Sub)
            Dim e = Timed(Sub() PageTool.Tcl("x", 120.0), secs)
            CheckTrue("超過 64 MB 沒有換行 -> BridgeException", TypeOf e Is BridgeException, e)
            CheckTrue("訊息提到 64 MB", e IsNot Nothing AndAlso e.Message.Contains("64 MB"), e)
            CheckTrue("是上限停下來的，不是等到 120 秒期限（< 90 秒）", secs < 90, secs)
        End Using

        ' 完全不回應：整體期限
        ' 完全不回應：連線保持開著、不回任何東西（最多 60 秒）。只有期限能讓它結束。
        Using fb As New FakeBridge(Sub(ns)
                                       Try
                                           ns.ReadTimeout = 60000
                                           Dim one(0) As Byte
                                           ns.Read(one, 0, 1)            ' 等對方關閉連線（或 60 秒）
                                       Catch ex As Exception
                                       End Try
                                   End Sub)
            Dim e = Timed(Sub() PageTool.Tcl("x", 1.5), secs)
            CheckTrue("不回應 -> BridgeException", TypeOf e Is BridgeException, e)
            CheckTrue("逾時訊息與 Python 相同（1.5 秒四捨六入五成雙 -> 2）",
                      e IsNot Nothing AndAlso e.Message = "Capture 2 秒沒有回應。可能是 modal dialog 擋住、腳本還在跑，或主執行緒卡死。", e)
            ' 下限證明期限有被遵守（沒有提早放棄）；上限只證明它沒有等到對方 60 秒後斷線
            CheckTrue("期限到才結束（≥ 1.3 秒），而且沒有等到對方斷線（< 20 秒）", secs >= 1.3 AndAlso secs < 20, secs)
        End Using

        ' 一點一點地送：Python 的每次 recv 逾時永遠不會觸發，整體期限會
        Using fb As New FakeBridge(Sub(ns)
                                       Try
                                           For i = 1 To 400                 ' 約 60 秒
                                               Send(ns, "a")
                                               Thread.Sleep(150)
                                           Next
                                       Catch ex As Exception
                                       End Try
                                   End Sub)
            Dim e = Timed(Sub() PageTool.Tcl("x", 1.0), secs)
            CheckTrue("持續慢慢送 -> 整體期限到就中止", TypeOf e Is BridgeException AndAlso e.Message.StartsWith("Capture 1 秒沒有回應", StringComparison.Ordinal), e)
            CheckTrue("期限到才結束（≥ 0.9 秒），沒有被慢速送出拖到 60 秒（< 20 秒）", secs >= 0.9 AndAlso secs < 20, secs)
        End Using

        ' 連不上：綁住一個 port 但不 Listen，連過去一定被拒絕；整段期間握著它，別的程式拿不到這個 port
        Dim holder As New Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)
        holder.Bind(New IPEndPoint(IPAddress.Loopback, 0))
        Seams.PortOverride = DirectCast(holder.LocalEndPoint, IPEndPoint).Port
        Try
            Dim e = Timed(Sub() PageTool.Tcl("x", 5.0), secs)
            CheckTrue("沒人在聽 -> BridgeException「連不上 bridge」", TypeOf e Is BridgeException AndAlso e.Message.StartsWith("連不上 bridge（127.0.0.1:", StringComparison.Ordinal), e)
            Check("BridgeAlive() -> False", False, PageTool.BridgeAlive(2.0))
        Finally
            Seams.PortOverride = Nothing
            holder.Close()
        End Try

        ' 空腳本：不連線
        Dim tw As New Tripwires("find_installs", "copy", "run", "launch", "ensure_bridge", "ensure_capture", "install", "kill")
        Try
            Dim e = ExpectThrows(Of BridgeException)("空腳本 -> 拒絕", Sub() PageTool.Tcl("  " & vbLf, 5.0))
            If e IsNot Nothing Then Check("訊息", "refusing to send an empty script", e.Message)
            Check("空腳本沒有連線", New List(Of String), tw.Calls)
        Finally
            Seams.Reset()
        End Try
    End Sub

    Public Sub RunAll()
        TestQuoteVectors()
        TestUnquoteVectors()
        TestBridgeClient()
    End Sub

End Module
