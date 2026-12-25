Option Strict On
Option Explicit On

Imports System.ComponentModel
Imports System.Globalization
Imports System.IO
Imports System.Runtime.InteropServices
Imports System.Text
Imports Microsoft.Win32.SafeHandles

Namespace OrcadPageTool

    Partial Public NotInheritable Class PageTool

        ' ---- Windows 內建工具 ----

        ''' <summary>
        ''' Windows 內建工具（netstat／taskkill）的完整路徑。用裸名啟動時 Windows 會先找本程式所在的
        ''' 資料夾與目前資料夾，放一支同名的 exe 在那裡就會被執行，所以一律指到系統資料夾。
        ''' 取自 Environment.SystemDirectory（GetSystemDirectory），不讀可被改寫的環境變數。
        ''' </summary>
        Friend Shared Function Sys32(name As String) As String
            Return Path.Combine(Environment.SystemDirectory, name & ".exe")
        End Function

        ''' <summary>跑一個輔助程式、回傳它的 stdout（文字）。最多等 timeoutS 秒，逾時就砍掉它。</summary>
        Friend Shared Function RunHelper(fileName As String, args As IEnumerable(Of String), Optional timeoutS As Integer = 20) As String
            Dim psi As New ProcessStartInfo(fileName, Py.List2CmdLine(args)) With {
                .UseShellExecute = False,
                .CreateNoWindow = True,
                .RedirectStandardOutput = True,
                .RedirectStandardError = True,
                .RedirectStandardInput = False
            }
            If Seams.RunHelperFn IsNot Nothing Then Return Seams.RunHelperFn(psi)
            Using p = Process.Start(psi)
                Dim outTask = p.StandardOutput.ReadToEndAsync()
                Dim errTask = p.StandardError.ReadToEndAsync()
                If Not p.WaitForExit(timeoutS * 1000) Then
                    Try
                        p.Kill()
                    Catch ex As Exception
                    End Try
                    p.WaitForExit(5000)
                End If
                If outTask.Wait(5000) Then Return outTask.Result
                Return ""
            End Using
        End Function

        ''' <summary>RunHelper 但失敗時回空字串（對應 Python 的 try/except Exception 包住 subprocess.run）。</summary>
        Private Shared Function RunHelperQuiet(fileName As String, args As IEnumerable(Of String), Optional timeoutS As Integer = 20) As String
            Try
                Return RunHelper(fileName, args, timeoutS)
            Catch ex As Exception When Not IsCancel(ex)
                Return ""
            End Try
        End Function

        ' ---- Capture 行程 ----

        ''' <summary>
        ''' 行程執行檔的完整路徑（QueryFullProcessImageNameW）。多版本 Cadence 並存時，這是判斷
        ''' 「執行中的是哪一套」唯一可靠的依據。取不到回空字串。
        ''' </summary>
        Public Shared Function ProcessExe(pid As Integer) As String
            If Seams.ProcessExeFn IsNot Nothing Then Return Seams.ProcessExeFn(pid)
            If pid <= 0 Then Return ""
            Using h = NativeMethods.OpenProcess(NativeMethods.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                If h Is Nothing OrElse h.IsInvalid Then Return ""
                Dim size = 32768
                Dim buf As New StringBuilder(size)
                If NativeMethods.QueryFullProcessImageName(h, 0, buf, size) Then Return buf.ToString()
                Return ""
            End Using
        End Function

        Private Shared Function RealCaptureCandidates() As List(Of CaptureCandidate)
            Dim out As New List(Of CaptureCandidate)
            Dim procs As Process() = {}
            Try
                procs = Process.GetProcessesByName("Capture")
            Catch ex As Exception When Not IsCancel(ex)
                Return out
            End Try
            For Each p In procs
                Try
                    Dim sid = -1
                    Try
                        sid = p.SessionId
                    Catch ex As Exception When Not IsCancel(ex)
                    End Try
                    out.Add(New CaptureCandidate(p.Id, sid, ProcessExe(p.Id)))
                Catch ex As Exception When Not IsCancel(ex)
                Finally
                    p.Dispose()
                End Try
            Next
            Return out
        End Function

        Private Shared _ownSession As Integer = -2

        Friend Shared ReadOnly Property OwnSessionId As Integer
            Get
                If _ownSession = -2 Then
                    Using me_ = Process.GetCurrentProcess()
                        _ownSession = me_.SessionId
                    End Using
                End If
                Return _ownSession
            End Get
        End Property

        ''' <summary>
        ''' 候選行程的篩選：只認同一個工作階段（SessionId 與本行程相同）、而且映像路徑以
        ''' \tools\bin\Capture.exe 結尾（不分大小寫）的行程。
        ''' </summary>
        Friend Shared Function FilterCaptureCandidates(cands As IEnumerable(Of CaptureCandidate), ownSession As Integer) As List(Of Integer)
            Dim out As New List(Of Integer)
            For Each c In cands
                If c.SessionId <> ownSession Then Continue For
                If c.ImagePath Is Nothing OrElse
                   Not c.ImagePath.EndsWith("\tools\bin\Capture.exe", StringComparison.OrdinalIgnoreCase) Then Continue For
                out.Add(c.Pid)
            Next
            Return out
        End Function

        ''' <summary>本工作階段裡正在執行的 Capture.exe 的 PID。</summary>
        Public Shared Function CapturePids() As List(Of Integer)
            If Seams.CapturePidsFn IsNot Nothing Then Return Seams.CapturePidsFn()
            Dim cands = If(Seams.CaptureCandidatesFn IsNot Nothing, Seams.CaptureCandidatesFn(), RealCaptureCandidates())
            Return FilterCaptureCandidates(cands, OwnSessionId)
        End Function

        ''' <summary>
        ''' 在聽 127.0.0.1:&lt;port&gt; 的 PID，找不到回 0。解析 netstat -ano -p TCP（System32 完整路徑）。
        ''' bridge 活著只證明有某個行程持有這個 port，不代表就是列出的第一個 Capture。
        ''' </summary>
        Public Shared Function PortOwnerPid(Optional port As Integer = BridgePort) As Integer
            Dim out = RunHelperQuiet(Sys32("netstat"), {"-ano", "-p", "TCP"}, 20)
            Dim suffix = ":" & port.ToString(CultureInfo.InvariantCulture)
            For Each line In Py.SplitLines(out)
                Dim f = Py.SplitWs(line)
                If f.Count >= 5 AndAlso f(0).ToUpperInvariant() = "TCP" AndAlso f(3).ToUpperInvariant() = "LISTENING" Then
                    If f(1).EndsWith(suffix, StringComparison.Ordinal) Then
                        Dim v As Integer
                        If Integer.TryParse(f(4), NumberStyles.AllowLeadingSign Or NumberStyles.AllowLeadingWhite Or NumberStyles.AllowTrailingWhite, CultureInfo.InvariantCulture, v) Then Return v
                    End If
                End If
            Next
            Return 0
        End Function

        ''' <summary>持有 bridge port 而且真的是（本工作階段的）Capture 的那個 PID，判斷不出來回 0。</summary>
        Public Shared Function BridgePid() As Integer
            If Seams.BridgePidFn IsNot Nothing Then Return Seams.BridgePidFn()
            Dim owner = PortOwnerPid()
            Return If(owner <> 0 AndAlso CapturePids().Contains(owner), owner, 0)
        End Function

        ' ---- 這次操作自己啟動的 Capture ----

        ''' <summary>
        ''' 啟動時留下的行程 handle；Nothing＝這次沒有啟動，或接上的是原本就在跑的 Capture。
        ''' 握著 handle，PID 不會被別的行程重用，所以比 PID 就等於比行程身分。
        ''' 每一次接上或啟動（Ensure*）都先清掉：上一次操作啟動的、使用者可能已經拿去用了，不算自己的。
        ''' </summary>
        Private Shared _launched As ProcessRef

        Friend Shared Sub ForgetLaunched()
            Dim old = _launched
            _launched = Nothing
            If old IsNot Nothing Then old.Dispose()
        End Sub

        Friend Shared Sub NoteLaunched(hold As ProcessRef)
            ForgetLaunched()
            _launched = hold
        End Sub

        ''' <summary>pid 是不是這次操作自己啟動的那一個。中途換成別的 PID 就不是，當成使用者的。</summary>
        Friend Shared Function IsLaunched(pid As Integer) As Boolean
            Return pid <> 0 AndAlso _launched IsNot Nothing AndAlso _launched.Pid = pid
        End Function

        ' ---- 關閉 ----

        ''' <summary>那個行程有沒有開著「要不要存檔」的問句。視窗列舉失敗時拋例外，由呼叫端決定。</summary>
        Private Shared Function SavePromptUp(pid As Integer) As Boolean
            If Seams.SavePromptFn IsNot Nothing Then Return Seams.SavePromptFn(pid)
            For Each d In DialogsStrict(pid)
                Dim low = d.Hay.ToLowerInvariant()
                If DialogPilot.BlockPatterns.Any(Function(b) low.Contains(b)) Then Return True
            Next
            Return False
        End Function

        ''' <summary>
        ''' KillCapture 與 CloseCapture 共用的本體。回 True＝握住的 handle 證實行程真的結束了。
        ''' 先握住 handle 再驗明正身，一直握到最後，PID 不會被重用。認不出是本工作階段的 Capture（列不出行程、
        ''' 讀不到路徑、不是 Capture、拒絕存取）就什麼都不送、回 False；PID 已經不存在或已經結束才回 True。
        ''' 溫和關閉（WM_CLOSE）只送一次。force 為 False 時沒有 /F 也沒有 /T；為 True 時逾時才 /F，但只要跳出存檔問句、
        ''' 讀不到有沒有問句，或查不出行程是不是還在執行，就不送 /F。
        ''' 送出之後要等握住的 handle 變成 signaled 才回 True，不只看它從 CapturePids() 消失：Capture 結束途中就已經讀不到
        ''' 映像路徑而先從清單消失，那時候回 True 的話，緊接著的 --root 呼叫會在 RootCapturePids 看到這個還在結束中、
        ''' 讀不到路徑的 Capture 而中止（大設計關閉得慢時會遇到）。
        ''' </summary>
        Private Shared Function ShutCapture(pid As Integer, timeout As Double, force As Boolean) As Boolean
            If Seams.CloseTimeoutS.HasValue Then timeout = Seams.CloseTimeoutS.Value
            Dim h = NativeMethods.OpenProcess(NativeMethods.SYNCHRONIZE Or NativeMethods.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            If h Is Nothing OrElse h.IsInvalid Then
                Dim err = Marshal.GetLastWin32Error()
                If h IsNot Nothing Then h.Dispose()
                ' 開不了：PID 已經不存在才算結束；拒絕存取等其他原因一律算沒有證實
                Return err = ERROR_INVALID_PARAMETER
            End If
            Using hold = ProcessRef.Adopt(pid, h)
                If hold.ExitConfirmed Then Return True
                If Not IsOurCapture(hold) Then Return hold.ExitConfirmed
                Dim target = pid.ToString(CultureInfo.InvariantCulture)
                RunHelperQuiet(Sys32("taskkill"), If(force, {"/PID", target, "/T"}, {"/PID", target}), 60)
                Dim sw = Stopwatch.StartNew()
                While sw.Elapsed.TotalSeconds < timeout
                    If hold.ExitConfirmed Then Return True
                    Dim prompt = False
                    Try
                        prompt = SavePromptUp(pid)
                    Catch ex As Exception When Not IsCancel(ex)
                    End Try
                    If prompt Then Return hold.ExitConfirmed          ' 有東西還沒存檔，交給人
                    Pause(500)
                End While
                If hold.ExitConfirmed Then Return True
                If Not force Then Return False
                Dim blocked = True
                Try
                    blocked = SavePromptUp(pid)
                Catch ex As Exception When Not IsCancel(ex)
                End Try
                If blocked Then Return hold.ExitConfirmed
                ' HasExited 在查詢失敗時也是 True：剛好結束，或查不出狀態，都不強制
                If hold.HasExited Then Return hold.ExitConfirmed
                RunHelperQuiet(Sys32("taskkill"), {"/PID", target, "/T", "/F"}, 60)
                sw.Restart()
                While sw.Elapsed.TotalSeconds < 10
                    If hold.ExitConfirmed Then Return True
                    Pause(500)
                End While
                Return hold.ExitConfirmed
            End Using
        End Function

        ''' <summary>
        ''' 關掉這次操作自己啟動的那一個 Capture：先 taskkill /PID /T（WM_CLOSE），逾時才 /F。
        ''' 強制（與帶子行程的 /T）只用在 IsLaunched(pid) 成立的時候。使用者原本開著的 Capture 可能還有別的設計沒存檔，
        ''' 強制結束會一起丟掉；給了那種 PID 就跟 CloseCapture 一樣只溫和關閉。
        ''' 不用 taskkill /IM，那會連使用者另外開著的 Capture 一起殺掉。
        ''' 沒有證實行程結束就回 False（規則見 ShutCapture）。
        ''' </summary>
        Public Shared Function KillCapture(pid As Integer, Optional timeout As Double = 20.0) As Boolean
            If Seams.KillCaptureFn IsNot Nothing Then Return Seams.KillCaptureFn(pid, timeout)
            If pid = 0 Then Return False
            Return ShutCapture(pid, timeout, IsLaunched(pid))
        End Function

        ''' <summary>
        ''' 溫和關閉：只送一次 WM_CLOSE，永遠不強制，也不帶 /T（不動 Capture 的子行程）。收尾、以及關閉使用者原本開著的
        ''' Capture 都用這個。跳出存檔問句就放棄關閉、留給人處理。沒有證實行程結束就回 False（規則見 ShutCapture）；
        ''' pid 是 0 時沒有東西要關，回 True。
        ''' </summary>
        Public Shared Function CloseCapture(pid As Integer, Optional pilot As DialogPilot = Nothing, Optional timeout As Double = 30.0) As Boolean
            If Seams.CloseCaptureFn IsNot Nothing Then Return Seams.CloseCaptureFn(pid, pilot, timeout)
            If pid = 0 Then Return True
            Return ShutCapture(pid, timeout, False)
        End Function

        ''' <summary>
        ''' 已經握住 handle 的行程是不是（仍然是）本工作階段、映像路徑以 \tools\bin\Capture.exe 結尾的 Capture。
        ''' handle 握住之後 PID 不會被重用，所以這個檢查的結果在放開 handle 之前都成立。
        ''' </summary>
        Friend Shared Function IsOurCapture(hold As ProcessRef) As Boolean
            If hold Is Nothing OrElse hold.Pid = 0 OrElse hold.HasExited Then Return False
            Return CapturePids().Contains(hold.Pid)
        End Function

        ''' <summary>
        ''' 為 Capture 建立對話框自動駕駛：先握住 handle、再驗明正身。不是我們的 Capture（已結束、
        ''' PID 被別的程式重用）就給一個已結束的目標，自動駕駛什麼都不會做。
        ''' </summary>
        Friend Shared Function NewCapturePilot(pid As Integer, projectType As String) As DialogPilot
            Dim target = ProcessRef.Open(pid)
            If Not IsOurCapture(target) Then
                target.Dispose()
                target = ProcessRef.Open(0)
            End If
            Return New DialogPilot(target, projectType, 1.0)
        End Function

        ' ---- 啟動行程 ----

        ''' <summary>
        ''' 啟動 Capture：CreateProcess，bInheritHandles=FALSE（不讓長壽的 Capture 握住呼叫端的
        ''' pipe 或檔案），lpApplicationName 給完整路徑，工作目錄＝執行檔所在的 &lt;root&gt;\tools\bin。
        ''' extraArgs 只給測試用（handle 繼承的反證測試用它啟動一個長壽的假程式）。回傳 PID。
        ''' 啟動的行程記在 _launched（IsLaunched 用它認出「自己啟動的」）。
        ''' </summary>
        Friend Shared Function LaunchCapture(exe As String, Optional extraArgs As String = Nothing) As Integer
            If Seams.LaunchHook IsNot Nothing Then Seams.LaunchHook(exe)
            If Seams.LaunchCaptureFn IsNot Nothing Then
                Dim fakePid = Seams.LaunchCaptureFn(exe)
                NoteLaunched(ProcessRef.Open(fakePid))
                Return fakePid
            End If
            Dim full = Py.Abspath(exe)
            Dim cmd As New StringBuilder(Py.List2CmdLine({full}))
            If Not String.IsNullOrEmpty(extraArgs) Then cmd.Append(" "c).Append(extraArgs)
            Dim si As New NativeMethods.STARTUPINFO()
            si.cb = Marshal.SizeOf(GetType(NativeMethods.STARTUPINFO))
            Dim pi As New NativeMethods.PROCESS_INFORMATION()
            Dim workDir = Py.Dirname(full)
            If Not NativeMethods.CreateProcess(full, cmd, IntPtr.Zero, IntPtr.Zero, False, 0, IntPtr.Zero,
                                               workDir, si, pi) Then
                Throw New BridgeException("無法啟動 Capture：" & full & "：" & New Win32Exception(Marshal.GetLastWin32Error()).Message)
            End If
            NativeMethods.CloseHandle(pi.hThread)
            ' 留著 process handle：之後要關它時，靠它確認還是同一個行程
            NoteLaunched(ProcessRef.Adopt(pi.dwProcessId, New SafeProcessHandle(pi.hProcess, True)))
            Return pi.dwProcessId
        End Function

        ''' <summary>
        ''' 以三個標準 handle 啟動行程（等同 Python Popen(stdin/stdout/stderr=檔案, close_fds=True)）：
        ''' STARTF_USESTDHANDLES＋PROC_THREAD_ATTRIBUTE_HANDLE_LIST，子行程只繼承這三個 handle。
        ''' stdout／stderr 直接寫進檔案，不經過 pipe，孫行程握住它們也不會讓這裡卡住。
        ''' 回傳持有 process handle 的 ProcessRef。
        ''' </summary>
        Friend Shared Function StartWithStdHandles(argv As IList(Of String), workDir As String,
                                                   stdin As SafeFileHandle, stdout As SafeFileHandle,
                                                   stderr As SafeFileHandle) As ProcessRef
            If Seams.LaunchHook IsNot Nothing Then Seams.LaunchHook(argv(0))
            Dim cmd As New StringBuilder(Py.List2CmdLine(argv))
            Dim stdHandles = {stdin, stdout, stderr}
            Dim added As New List(Of SafeHandle)
            Dim attrList = IntPtr.Zero
            Dim handleArray = IntPtr.Zero
            Try
                For Each h In stdHandles
                    Dim ok = False
                    h.DangerousAddRef(ok)
                    added.Add(h)
                    If Not NativeMethods.SetHandleInformation(h, NativeMethods.HANDLE_FLAG_INHERIT, NativeMethods.HANDLE_FLAG_INHERIT) Then
                        Throw New Win32Exception(Marshal.GetLastWin32Error())
                    End If
                Next
                ' 同一個 handle 不能在清單裡出現兩次；這裡三個一定不同
                Dim distinct = stdHandles.Select(Function(x) x.DangerousGetHandle()).Distinct().ToArray()
                handleArray = Marshal.AllocHGlobal(IntPtr.Size * distinct.Length)
                For i = 0 To distinct.Length - 1
                    Marshal.WriteIntPtr(handleArray, i * IntPtr.Size, distinct(i))
                Next
                Dim size = IntPtr.Zero
                NativeMethods.InitializeProcThreadAttributeList(IntPtr.Zero, 1, 0, size)
                attrList = Marshal.AllocHGlobal(size)
                If Not NativeMethods.InitializeProcThreadAttributeList(attrList, 1, 0, size) Then
                    Marshal.FreeHGlobal(attrList)
                    attrList = IntPtr.Zero
                    Throw New Win32Exception(Marshal.GetLastWin32Error())
                End If
                If Not NativeMethods.UpdateProcThreadAttribute(attrList, 0, New IntPtr(NativeMethods.PROC_THREAD_ATTRIBUTE_HANDLE_LIST),
                                                              handleArray, New IntPtr(IntPtr.Size * distinct.Length),
                                                              IntPtr.Zero, IntPtr.Zero) Then
                    Throw New Win32Exception(Marshal.GetLastWin32Error())
                End If
                Dim si As New NativeMethods.STARTUPINFOEX()
                si.StartupInfo.cb = Marshal.SizeOf(GetType(NativeMethods.STARTUPINFOEX))
                si.StartupInfo.dwFlags = NativeMethods.STARTF_USESTDHANDLES
                si.StartupInfo.hStdInput = stdin.DangerousGetHandle()
                si.StartupInfo.hStdOutput = stdout.DangerousGetHandle()
                si.StartupInfo.hStdError = stderr.DangerousGetHandle()
                si.lpAttributeList = attrList
                Dim pi As New NativeMethods.PROCESS_INFORMATION()
                If Not NativeMethods.CreateProcessEx(argv(0), cmd, IntPtr.Zero, IntPtr.Zero, True,
                                                     NativeMethods.EXTENDED_STARTUPINFO_PRESENT, IntPtr.Zero,
                                                     workDir, si, pi) Then
                    Throw New Win32Exception(Marshal.GetLastWin32Error())
                End If
                NativeMethods.CloseHandle(pi.hThread)
                Return ProcessRef.Adopt(pi.dwProcessId, New SafeProcessHandle(pi.hProcess, True))
            Finally
                For Each h In added
                    NativeMethods.SetHandleInformation(DirectCast(h, SafeFileHandle), NativeMethods.HANDLE_FLAG_INHERIT, 0)
                    h.DangerousRelease()
                Next
                If attrList <> IntPtr.Zero Then
                    NativeMethods.DeleteProcThreadAttributeList(attrList)
                    Marshal.FreeHGlobal(attrList)
                End If
                If handleArray <> IntPtr.Zero Then Marshal.FreeHGlobal(handleArray)
            End Try
        End Function

    End Class

End Namespace
