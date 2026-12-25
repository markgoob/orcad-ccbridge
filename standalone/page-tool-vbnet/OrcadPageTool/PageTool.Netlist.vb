Option Strict On
Option Explicit On

Imports System.ComponentModel
Imports System.Globalization
Imports System.IO
Imports System.Runtime.InteropServices
Imports System.Text

Namespace OrcadPageTool

    Partial Public NotInheritable Class PageTool

        Private Shared ReadOnly NetlistDatNames As String() = {"pstchip.dat", "pstxnet.dat", "pstxprt.dat"}

        ''' <summary>
        ''' 單一檔案的 (修改時間, 大小)；不存在回 Nothing。資料夾也照 os.stat 的樣子回（大小 0）。
        ''' 「這是不是這次執行寫的」只比執行前後有沒有變，跟本機時鐘無關。
        ''' </summary>
        Friend Shared Function FileSnapshot(p As String) As Tuple(Of Long, Long)
            Try
                If File.Exists(p) Then
                    Dim fi As New FileInfo(p)
                    Return Tuple.Create(fi.LastWriteTimeUtc.Ticks, fi.Length)
                End If
                If Directory.Exists(p) Then
                    Return Tuple.Create(New DirectoryInfo(p).LastWriteTimeUtc.Ticks, 0L)
                End If
            Catch ex As Exception When Not IsCancel(ex)
            End Try
            Return Nothing
        End Function

        Private Shared Function DatSnapshot(outDir As String) As Dictionary(Of String, Tuple(Of Long, Long))
            Dim d As New Dictionary(Of String, Tuple(Of Long, Long))
            For Each n In NetlistDatNames
                d(n) = FileSnapshot(Path.Combine(outDir, n))
            Next
            Return d
        End Function

        ''' <summary>netlist.log 是 pstswp 自己寫的，UTF-8 解不動就退回 Windows 系統內碼（ANSI）。</summary>
        Friend Shared Function DecodeLog(b As Byte()) As String
            Try
                Return New UTF8Encoding(False, True).GetString(b)
            Catch ex As DecoderFallbackException
                Return Encoding.Default.GetString(b)
            End Try
        End Function

        ''' <summary>
        ''' ERROR( 行組成給人看的錯誤內容：10 行以內整段；超過就留前 10 行、加一行「共 N 條」，
        ''' 再把最後一條（pstswp 的中止總結）原樣帶出來。
        ''' </summary>
        Friend Shared Function FormatErrLines(errLines As List(Of String)) As String
            Dim shown = errLines.Take(10).ToList()
            If errLines.Count > 10 Then
                shown.Add("…（共 " & errLines.Count.ToString(CultureInfo.InvariantCulture) & " 條 ERROR，最後一條：）")
                shown.Add(errLines(errLines.Count - 1))
            End If
            Return String.Join(vbLf, shown)
        End Function

        Private Shared Function DatCheck(outDir As String, snap As Dictionary(Of String, Tuple(Of Long, Long)),
                                         ByRef files As List(Of String), ByRef problems As List(Of String)) As Boolean
            files = New List(Of String)
            problems = New List(Of String)
            For Each name In NetlistDatNames
                Dim p = Path.Combine(outDir, name)
                files.Add(p)
                Dim st = FileSnapshot(p)
                If st Is Nothing Then
                    problems.Add(name & ": 不存在")
                    Continue For
                End If
                If st.Item2 = 0 Then
                    problems.Add(name & ": 是空檔")
                    Continue For
                End If
                Dim first(8) As Byte
                Dim got = 0
                Try
                    Using f As New FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite Or FileShare.Delete)
                        While got < first.Length
                            Dim n = f.Read(first, got, first.Length - got)
                            If n = 0 Then Exit While
                            got += n
                        End While
                    End Using
                Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                    problems.Add(name & ": 讀取失敗 " & ex.Message)
                    Continue For
                End Try
                If got < 9 OrElse Encoding.ASCII.GetString(first, 0, 9) <> "FILE_TYPE" Then
                    problems.Add(name & ": 第一行不是 FILE_TYPE")
                    Continue For
                End If
                Dim before As Tuple(Of Long, Long) = Nothing
                snap.TryGetValue(name, before)
                If before IsNot Nothing AndAlso before.Equals(st) Then
                    problems.Add(name & ": 沒有被寫入（跟執行前一模一樣）")
                End If
            Next
            Return problems.Count = 0
        End Function

        Friend Shared Function Signed32(v As UInteger) As Integer
            Return CInt(If(v >= &H80000000UI, CLng(v) - &H100000000L, CLng(v)))
        End Function

        ''' <summary>
        ''' 建立名字隨機的暫存資料夾：CreateDirectory 在名字已經存在時失敗，不會沿用別人先建好的資料夾。
        ''' </summary>
        Private Shared Function MakeTempDir() As String
            Dim name = If(Seams.TempNameFn IsNot Nothing, Seams.TempNameFn(), Path.GetRandomFileName().Replace(".", ""))
            Dim p = Path.Combine(Path.GetTempPath(), "orcad_page_tool_netlist_" & name)
            If Not NativeMethods.CreateDirectory(p, IntPtr.Zero) Then
                Throw New IOException(New Win32Exception(Marshal.GetLastWin32Error()).Message & "：" & p)
            End If
            If Seams.TempCreatedHook IsNot Nothing Then Seams.TempCreatedHook(p)
            Return p
        End Function

        Private Shared Sub MakeDirs(p As String)
            If Seams.CreateDirectoryFn IsNot Nothing Then
                Seams.CreateDirectoryFn(p)
                Return
            End If
            Directory.CreateDirectory(p)
        End Sub

        ''' <summary>
        ''' 在暫存複本上跑 pstswp，產生 Allegro netlist；不碰 Capture、不碰使用者的 DSN。
        ''' 無法啟動（root 解析不到、pstswp.exe 或 cfg 檔不存在、建資料夾／複製暫存檔失敗）一律拋
        ''' BridgeException，而且發生在啟動任何行程之前。pstswp 一旦啟動，一律回 NetlistReport，成敗看 Ok；
        ''' 除了中斷（OperationCanceledException），其他例外都收進報表，不往外拋。
        ''' </summary>
        Public Shared Function Netlist(dsn As String, Optional outDir As String = Nothing, Optional cfg As String = Nothing,
                                       Optional root As String = Nothing, Optional timeout As Double = 600.0,
                                       Optional verbose As Boolean = True) As NetlistReport
            If Seams.NetlistFn IsNot Nothing Then Return Seams.NetlistFn(dsn, outDir, cfg, root)
            Return NetlistCore(dsn, outDir, cfg, root, timeout, verbose, Nothing)
        End Function

        ''' <summary>
        ''' pstswpArgv0 是測試用的私有注入點：給一個 argv 前綴（例如 {python.exe, fake_pstswp.py}）
        ''' 取代真正的 pstswp.exe 路徑，其餘參數不變。
        ''' </summary>
        Friend Shared Function NetlistCore(dsn As String, outDir As String, cfg As String, root As String,
                                           timeout As Double, verbose As Boolean,
                                           pstswpArgv0 As IList(Of String)) As NetlistReport
            Dim out As Action(Of String) = Sub(m)
                                               If verbose Then Print(m)
                                           End Sub

            ' 已經中斷就不做任何事（不在中斷之後才啟動 pstswp）
            ThrowIfCancelled()
            dsn = Py.Abspath(dsn)
            root = ResolveNetlistRoot(root)
            Dim pstswp = Path.Combine(root, "tools", "bin", "pstswp.exe")
            If Not File.Exists(pstswp) Then Throw New BridgeException("找不到 pstswp.exe：" & pstswp)
            If cfg Is Nothing Then cfg = Path.Combine(root, "tools", "capture", "allegro.cfg")
            Dim cfgFull = Py.TryAbspath(cfg)
            If cfgFull Is Nothing OrElse Not File.Exists(cfgFull) Then Throw New BridgeException("找不到 cfg 檔：" & If(cfgFull, cfg))
            cfg = cfgFull

            If Not String.IsNullOrEmpty(outDir) Then
                Dim outFull = Py.TryAbspath(outDir)
                If outFull Is Nothing Then
                    Throw New BridgeException("無法建立輸出資料夾 " & outDir & "：路徑含有不合法的字元")
                End If
                outDir = outFull
            Else
                outDir = Path.Combine(Py.Dirname(dsn), "allegro")
            End If
            Try
                MakeDirs(outDir)
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Throw New BridgeException("無法建立輸出資料夾 " & outDir & "：" & ex.Message, ex)
            End Try

            Dim srcMd5 As String
            Try
                srcMd5 = Md5(dsn)
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Throw New BridgeException("讀取來源 DSN 失敗：" & ex.Message, ex)
            End Try
            Dim tmp As String
            Try
                tmp = MakeTempDir()
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Throw New BridgeException("無法建立暫存資料夾：" & ex.Message, ex)
            End Try

            Dim rep As NetlistReport
            Try
                Dim copy = Path.Combine(tmp, Path.GetFileName(dsn))
                Try
                    CopyFile2(dsn, copy)
                Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                    Throw New BridgeException("複製 DSN 到暫存資料夾失敗：" & ex.Message, ex)
                End Try
                If Md5(copy) <> srcMd5 Then Throw New BridgeException("複製後 md5 不符，中止")

                ' ---- 這一行之後 pstswp 隨時可能已經啟動：任何失敗都收進 NetlistReport，
                ' ---- 不再往外拋（中斷除外，清理完照樣往外傳）。
                rep = New NetlistReport With {.Pstswp = pstswp, .Cfg = cfg, .OutDir = outDir}
                Dim proc As ProcessRef = Nothing
                Dim pilot As DialogPilot = Nothing
                Try
                    Dim snap = DatSnapshot(outDir)
                    Dim logPath = Path.Combine(outDir, "netlist.log")
                    Dim logSnap = FileSnapshot(logPath)
                    Dim argv As New List(Of String)(If(pstswpArgv0, New List(Of String) From {pstswp}))
                    argv.AddRange({"-pst", "-d", copy, "-n", outDir, "-c", cfg,
                                   "-v", "3", "-l", "254", "-s", "", "-j", "PCB Footprint",
                                   "-hpath", "HPathForCollision"})
                    Dim stdoutPath = Path.Combine(tmp, "pstswp_stdout.log")
                    Dim stderrPath = Path.Combine(tmp, "pstswp_stderr.log")
                    Dim t0 = Stopwatch.StartNew()
                    out("執行 pstswp -> " & outDir)
                    Dim rc As UInteger? = Nothing
                    Using fo As New FileStream(stdoutPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite),
                          fe As New FileStream(stderrPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite),
                          nul = NativeMethods.CreateFile("NUL", NativeMethods.GENERIC_READ,
                                                         NativeMethods.FILE_SHARE_READ Or NativeMethods.FILE_SHARE_WRITE,
                                                         IntPtr.Zero, NativeMethods.OPEN_EXISTING, 0, IntPtr.Zero)
                        If nul.IsInvalid Then Throw New Win32Exception(Marshal.GetLastWin32Error())
                        ThrowIfCancelled()          ' 啟動 pstswp 前最後一次確認沒有被中斷
                        proc = StartWithStdHandles(argv, tmp, nul, fo.SafeFileHandle, fe.SafeFileHandle)
                        pilot = New DialogPilot(proc.Pid, "cancel")
                        pilot.Start()
                        While True
                            ThrowIfCancelled()
                            If proc.HasExited Then
                                rc = proc.ExitCode()
                                Exit While
                            End If
                            Dim left = timeout - t0.Elapsed.TotalSeconds
                            If left <= 0 Then
                                rep.TimedOut = True
                                Exit While
                            End If
                            ' 有時限的等待：最多 0.5 秒一輪
                            Dim slice = CInt(Math.Min(500.0, Math.Max(1.0, left * 1000.0)))
                            proc.WaitExit(slice)
                        End While
                    End Using
                    ThrowIfCancelled()
                    rep.Seconds = t0.Elapsed.TotalSeconds

                    If rep.TimedOut Then
                        rep.Errors = "逾時（" & Py.Fixed(timeout, 0) & " 秒），已終止該行程。"
                    Else
                        rep.ExitCode = If(rc.HasValue, CType(Signed32(rc.Value), Integer?), Nothing)
                        Dim stderrBytes As Byte() = ReadAllBytesOrEmpty(stderrPath)
                        Dim stdoutBytes As Byte() = ReadAllBytesOrEmpty(stdoutPath)

                        rep.Log = logPath
                        ' 這次執行前後 netlist.log 的快照沒變，代表它是上一輪留下來的舊檔
                        ' （ORCAP-36019：log 檔打不開，pstswp 完全沒寫新的），一律當作沒有 log 可用。
                        Dim curLogSnap = FileSnapshot(logPath)
                        Dim logFresh = curLogSnap IsNot Nothing AndAlso Not curLogSnap.Equals(logSnap)
                        Dim staleNote As String = Nothing
                        Dim logText = ""
                        If logFresh Then
                            Try
                                logText = DecodeLog(File.ReadAllBytes(logPath))
                            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                                logFresh = False
                            End Try
                        End If
                        If Not logFresh AndAlso curLogSnap IsNot Nothing Then
                            staleNote = "netlist.log 不是這次執行寫的（沿用舊檔），已忽略"
                        End If

                        Dim logLines = Py.SplitLines(logText)
                        Dim errLines = If(logFresh, logLines.Where(Function(l) l.Contains("ERROR(")).ToList(), New List(Of String))
                        rep.ErrorCount = errLines.Count
                        rep.Warnings = If(logFresh, logLines.Where(Function(l) l.Contains("WARNING(")).Count(), 0)
                        Dim files As List(Of String) = Nothing
                        Dim datProblems As List(Of String) = Nothing
                        Dim datOk = DatCheck(outDir, snap, files, datProblems)
                        rep.Files = files
                        Dim notices = pilot.Notices
                        rep.Dialogs = notices

                        rep.Ok = (rep.ExitCode.HasValue AndAlso rep.ExitCode.Value = 0 AndAlso datOk AndAlso
                                  errLines.Count = 0 AndAlso notices.Count = 0)
                        If Not rep.Ok Then
                            ' 對話框（被按掉的）優先：那才是真正的失敗原因，log 的 ERROR 接在後面補充
                            If notices.Count > 0 Then
                                Dim parts As New List(Of String)(notices)
                                If errLines.Count > 0 Then parts.Add(FormatErrLines(errLines))
                                rep.Errors = String.Join(vbLf, parts)
                            ElseIf errLines.Count > 0 Then
                                rep.Errors = FormatErrLines(errLines)
                            ElseIf datProblems.Count > 0 Then
                                rep.Errors = String.Join("; ", datProblems)
                            Else
                                Dim text = Py.Strip(DecodeLog(stderrBytes))
                                If text.Length = 0 Then text = Py.Strip(DecodeLog(stdoutBytes))
                                rep.Errors = If(text.Length > 0, text, "exit code " & Py.ReprInt(rep.ExitCode))
                            End If
                            If staleNote IsNot Nothing Then
                                rep.Errors = If(rep.Errors.Length > 0, rep.Errors & vbLf & staleNote, staleNote)
                            End If
                        End If
                    End If
                Catch ex As OperationCanceledException
                    Throw
                Catch ex As Exception
                    rep.Ok = False
                    rep.Errors = ex.Message
                Finally
                    If proc IsNot Nothing Then
                        If Not proc.HasExited Then
                            Try
                                NativeMethods.TerminateProcess(proc.Handle, 1UI)
                                proc.WaitExit(10000)
                            Catch ex As Exception
                            End Try
                        End If
                        proc.Dispose()
                    End If
                    If pilot IsNot Nothing Then pilot.Stop(0)   ' 測試／逾時的清理路徑，不多等
                End Try
            Finally
                SafeRemoveTree(tmp)
            End Try

            rep.DsnUntouched = File.Exists(dsn) AndAlso SafeMd5(dsn) = srcMd5
            out("pstswp 結束：exit=" & Py.ReprInt(rep.ExitCode) & "  timeout=" & Py.ReprBool(rep.TimedOut) & "  " &
                "ok=" & Py.ReprBool(rep.Ok) & "  耗時 " & Py.Fixed(rep.Seconds, 1) & "s")
            Return rep
        End Function

        Private Shared Function SafeMd5(p As String) As String
            Try
                Return Md5(p)
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Return ""
            End Try
        End Function

        Private Shared Function ReadAllBytesOrEmpty(p As String) As Byte()
            Try
                Using f As New FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite Or FileShare.Delete)
                    Using ms As New MemoryStream()
                        f.CopyTo(ms)
                        Return ms.ToArray()
                    End Using
                End Using
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Return New Byte() {}
            End Try
        End Function

    End Class

End Namespace
