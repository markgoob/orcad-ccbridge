Option Strict On
Option Explicit On

Imports System.Net.Sockets
Imports System.Text
Imports System.Text.RegularExpressions

Namespace OrcadPageTool

    Partial Public NotInheritable Class PageTool

        ' \A…\z：整串比對，不接受結尾的換行
        Private Shared ReadOnly TokenRe As New Regex("\A(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})*\z", RegexOptions.CultureInvariant)

        ''' <summary>回應大小上限：超過就中止。</summary>
        Friend Const MaxReplyBytes As Integer = 64 * 1024 * 1024

        Friend Shared ReadOnly Property EffectivePort As Integer
            Get
                Return If(Seams.PortOverride, BridgePort)
            End Get
        End Property

        Private Shared Function TimeoutMessage(timeout As Double) As String
            Return "Capture " & Py.Fixed(timeout, 0) & " 秒沒有回應。可能是 modal dialog 擋住、" &
                   "腳本還在跑，或主執行緒卡死。"
        End Function

        ''' <summary>有時限的連線（非同步 connect ＋ 等待）；逾時拋 TimeoutException。</summary>
        Private Shared Function ConnectTimed(host As String, port As Integer, timeoutMs As Integer) As Socket
            Dim s As New Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)
            Try
                Dim ar = s.BeginConnect(host, port, Nothing, Nothing)
                Dim waits As New List(Of Threading.WaitHandle) From {ar.AsyncWaitHandle}
                If CancelToken.CanBeCanceled Then waits.Add(CancelToken.WaitHandle)
                Dim idx = Threading.WaitHandle.WaitAny(waits.ToArray(), Math.Max(0, timeoutMs))
                If idx = Threading.WaitHandle.WaitTimeout Then Throw New TimeoutException()
                If idx = 1 Then Throw New OperationCanceledException(CancelToken)
                s.EndConnect(ar)
                Return s
            Catch
                s.Close()
                Throw
            End Try
        End Function

        ''' <summary>
        ''' 送一段 Tcl 給 bridge，回傳結果字串。Capture 端執行失敗拋 <see cref="CaptureException"/>，
        ''' 連線、逾時或回應格式問題拋 <see cref="BridgeException"/>。
        ''' timeout 是整個往返的期限（連線、送出、讀回應合計），回應超過 64 MB 就中止。
        ''' </summary>
        Public Shared Function Tcl(script As String, Optional timeout As Double = 120.0) As String
            ' prune --root（1.2.0）：綁定過對端之後，每一次送出之前都再確認持有者沒換人。不給 --root 時不會有綁定。
            If BoundPeerPid <> 0 Then
                Try
                    CheckBoundPeer()
                Catch ex As BridgeException
                    Throw New NotSentException(ex.Message)
                End Try
            End If
            If Seams.TclFn IsNot Nothing Then Return Seams.TclFn(script, timeout)
            If Py.Strip(script).Length = 0 Then Throw New BridgeException("refusing to send an empty script")
            Dim payload = Encoding.ASCII.GetBytes("::ccb::ev " & Py.Quote(script) & vbLf)
            Dim sw = Stopwatch.StartNew()
            Dim totalMs = timeout * 1000.0
            Dim remaining As Func(Of Integer) =
                Function() CInt(Math.Max(0.0, Math.Min(Integer.MaxValue - 1.0, totalMs - sw.Elapsed.TotalMilliseconds)))

            Dim buf As New IO.MemoryStream()
            Dim nl As Integer = -1
            Try
                Dim connect = If(Seams.ConnectFn, New Func(Of String, Integer, Integer, Socket)(AddressOf ConnectTimed))
                Using s = connect(BridgeHost, EffectivePort, remaining())
                    ' 送出
                    Dim sent = 0
                    While sent < payload.Length
                        Dim r = remaining()
                        If r <= 0 Then Throw New TimeoutException()
                        s.SendTimeout = Math.Max(1, r)
                        sent += s.Send(payload, sent, payload.Length - sent, SocketFlags.None)
                    End While
                    ' 讀到第一個換行、連線關閉、逾時或超過上限為止
                    Dim chunk(65535) As Byte
                    While nl < 0
                        ThrowIfCancelled()
                        Dim r = remaining()
                        If r <= 0 Then Throw New TimeoutException()
                        Dim sliceUs = CInt(Math.Min(r, 250)) * 1000
                        If Not s.Poll(sliceUs, SelectMode.SelectRead) Then Continue While
                        s.ReceiveTimeout = Math.Max(1, remaining())
                        Dim n = s.Receive(chunk, 0, chunk.Length, SocketFlags.None)
                        If n = 0 Then Exit While
                        Dim start = CInt(buf.Length)
                        Dim at = Array.IndexOf(chunk, CByte(10), 0, n)
                        buf.Write(chunk, 0, n)
                        If at >= 0 Then nl = start + at
                        If nl < 0 AndAlso buf.Length > MaxReplyBytes Then
                            Throw New BridgeException("bridge 的回應超過 64 MB 還沒結束，中止（回應大小上限）")
                        End If
                    End While
                End Using
            Catch ex As TimeoutException
                Throw New BridgeException(TimeoutMessage(timeout))
            Catch ex As SocketException
                If ex.SocketErrorCode = SocketError.TimedOut Then Throw New BridgeException(TimeoutMessage(timeout))
                Dim why = "連不上 bridge（" & BridgeHost & ":" & EffectivePort.ToString(Globalization.CultureInfo.InvariantCulture) & "）：" & ex.Message
                If ex.SocketErrorCode = SocketError.ConnectionRefused Then Throw New NotSentException(why)
                Throw New BridgeException(why)
            Catch ex As ObjectDisposedException
                Throw New BridgeException("連不上 bridge（" & BridgeHost & ":" & EffectivePort.ToString(Globalization.CultureInfo.InvariantCulture) & "）：" & ex.Message)
            End Try

            If nl < 0 Then
                Throw New BridgeException("Capture 回了不完整的封包（連線在回覆前就斷了，通常代表崩潰）")
            End If
            Dim head(nl - 1) As Byte
            Array.Copy(buf.GetBuffer(), head, nl)
            ' ASCII 解碼、非 ASCII 位元組變 U+FFFD（Python 的 decode("ascii", "replace")）
            Dim line As New StringBuilder(head.Length)
            For Each b In head
                line.Append(If(b < 128, ChrW(b), ChrW(&HFFFD)))
            Next
            Dim text = line.ToString()
            Dim sp = text.IndexOf(" "c)          ' 第一個空白切開（str.partition）
            Dim code = If(sp < 0, text, text.Substring(0, sp))
            Dim token = If(sp < 0, "", text.Substring(sp + 1))
            If Not TokenRe.IsMatch(token) Then Throw New BridgeException("回覆的 token 格式不合法")
            Dim result = Py.UnquoteToken(token)
            If code <> "0" Then Throw New CaptureException(result)
            Return result
        End Function

        ''' <summary>bridge 有沒有回應（送 expr {1+1}）。</summary>
        Public Shared Function BridgeAlive(Optional timeout As Double = 4.0) As Boolean
            If Seams.BridgeAliveFn IsNot Nothing Then Return Seams.BridgeAliveFn(timeout)
            Try
                Tcl("expr {1+1}", timeout)
                Return True
            Catch ex As Exception When Not IsCancel(ex)
                Return False
            End Try
        End Function

    End Class

End Namespace
