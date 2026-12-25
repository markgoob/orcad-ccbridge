Option Strict On
Option Explicit On

Imports System.IO
Imports System.Security.Cryptography
Imports System.Text
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>tripwire 被觸發（Python 測試裡的 AssertionError）。</summary>
Public Class TripwireException
    Inherits Exception
    Public Sub New(m As String)
        MyBase.New(m)
    End Sub
End Class

''' <summary>正常路徑通過檢查、走到下一步的證據（Python 測試裡的 Reached）。</summary>
Public Class ReachedException
    Inherits Exception
    Public Sub New()
        MyBase.New("reached")
    End Sub
End Class

Public Module T

    ''' <summary>測試用的保留 pattern（pattern 必填，沒有預設值）。</summary>
    Public Const KeepPattern As String = "^KEEP_"

    Public PassCount As Integer
    Public FailCount As Integer
    Private ReadOnly RealOut As TextWriter = Console.Out

    Public Sub Say(m As String)
        RealOut.WriteLine(m)
        RealOut.Flush()
    End Sub

    Public Sub Section(title As String)
        Say("")
        Say("TEST: " & title)
    End Sub

    Private Function Show(o As Object) As String
        If o Is Nothing Then Return "Nothing"
        Dim s = TryCast(o, String)
        If s IsNot Nothing Then Return """" & s & """"
        Dim e = TryCast(o, IEnumerable)
        If e IsNot Nothing Then
            Dim parts As New List(Of String)
            For Each x In e
                parts.Add(Show(x))
            Next
            Return "[" & String.Join(", ", parts) & "]"
        End If
        Return o.ToString()
    End Function

    Private Function Same(a As Object, b As Object) As Boolean
        If a Is Nothing OrElse b Is Nothing Then Return a Is Nothing AndAlso b Is Nothing
        If TypeOf a Is String OrElse TypeOf b Is String Then Return Object.Equals(a, b)
        Dim ea = TryCast(a, IEnumerable)
        Dim eb = TryCast(b, IEnumerable)
        If ea IsNot Nothing AndAlso eb IsNot Nothing Then
            Dim la = ea.Cast(Of Object)().ToList()
            Dim lb = eb.Cast(Of Object)().ToList()
            If la.Count <> lb.Count Then Return False
            For i = 0 To la.Count - 1
                If Not Same(la(i), lb(i)) Then Return False
            Next
            Return True
        End If
        Return Object.Equals(a, b)
    End Function

    Public Sub Check(name As String, want As Object, got As Object)
        If Same(want, got) Then
            PassCount += 1
            Say("  ok   " & name)
        Else
            FailCount += 1
            Say("  FAIL " & name & vbLf & "       expected: " & Show(want) & vbLf & "       actual  : " & Show(got))
        End If
    End Sub

    Public Sub CheckTrue(name As String, cond As Boolean, Optional detail As Object = Nothing)
        If cond Then
            PassCount += 1
            Say("  ok   " & name)
        Else
            FailCount += 1
            Say("  FAIL " & name & If(detail Is Nothing, "", "  (" & Show(detail) & ")"))
        End If
    End Sub

    Public Function ExpectThrows(Of TEx As Exception)(name As String, act As Action) As TEx
        Try
            act()
        Catch ex As TEx
            PassCount += 1
            Say("  ok   " & name & "  (" & ex.Message.Replace(vbLf, " ").Substring(0, Math.Min(160, ex.Message.Replace(vbLf, " ").Length)) & ")")
            Return ex
        Catch ex As Exception
            FailCount += 1
            Say("  FAIL " & name & "  wrong exception: " & ex.GetType().Name & ": " & ex.Message)
            Return Nothing
        End Try
        FailCount += 1
        Say("  FAIL " & name & "  沒有拋出例外")
        Return Nothing
    End Function

    ''' <summary>跑一段程式並記下它拋出的例外（沒有拋就回 Nothing）。</summary>
    Public Function Catching(act As Action) As Exception
        Try
            act()
        Catch ex As Exception
            Return ex
        End Try
        Return Nothing
    End Function

    ' ---- 環境 ----

    Private _repo As String

    ''' <summary>repo 根目錄（含 capbridge.tcl 與 mock\fake_pstswp.py）。</summary>
    Public ReadOnly Property RepoRoot As String
        Get
            If _repo IsNot Nothing Then Return _repo
            Dim env = Environment.GetEnvironmentVariable("ORCAD_PAGE_TOOL_REPO")
            If Not String.IsNullOrEmpty(env) Then
                _repo = env
                Return _repo
            End If
            Dim d = AppDomain.CurrentDomain.BaseDirectory
            While d IsNot Nothing
                If File.Exists(Path.Combine(d, "capbridge.tcl")) AndAlso File.Exists(Path.Combine(d, "mock", "fake_pstswp.py")) Then
                    _repo = d
                    Return d
                End If
                d = Path.GetDirectoryName(d.TrimEnd("\"c))
            End While
            Throw New InvalidOperationException("找不到 repo 根目錄（設 ORCAD_PAGE_TOOL_REPO）")
        End Get
    End Property

    Public ReadOnly Property FakePstswp As String
        Get
            Return Path.Combine(RepoRoot, "mock", "fake_pstswp.py")
        End Get
    End Property

    Private _py As String

    ''' <summary>
    ''' 底層 Python 直譯器（不是 venv 或 WindowsApps 的轉址器）：pilot 靠 PID 盯對話框，
    ''' 假 pstswp 一定要是直接的子行程。
    ''' </summary>
    Public ReadOnly Property BasePython As String
        Get
            If _py IsNot Nothing Then Return _py
            Dim env = Environment.GetEnvironmentVariable("ORCAD_TEST_PYTHON")
            Dim cand As String = Nothing
            If Not String.IsNullOrEmpty(env) Then
                cand = env
            Else
                For Each pdir In (If(Environment.GetEnvironmentVariable("PATH"), "")).Split(";"c)
                    If pdir.Length = 0 OrElse pdir.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0 Then Continue For
                    Dim p = Path.Combine(pdir.Trim(""""c), "python.exe")
                    If File.Exists(p) Then
                        cand = p
                        Exit For
                    End If
                Next
            End If
            If cand Is Nothing Then Throw New InvalidOperationException("找不到 python.exe（設 ORCAD_TEST_PYTHON）")
            Dim psi As New ProcessStartInfo(cand, "-c ""import os,sys;print(os.path.join(sys.base_prefix,'python.exe'))""") With {
                .UseShellExecute = False, .RedirectStandardOutput = True, .CreateNoWindow = True}
            Using p = Process.Start(psi)
                Dim o = p.StandardOutput.ReadToEnd().Trim()
                p.WaitForExit(20000)
                _py = If(File.Exists(o), o, cand)
            End Using
            Return _py
        End Get
    End Property

    Public Function NewTmp(prefix As String) As String
        Dim d = Path.Combine(Path.GetTempPath(), prefix & Path.GetRandomFileName().Replace(".", ""))
        Directory.CreateDirectory(d)
        Return d
    End Function

    ''' <summary>測試暫存資料夾的清理：先把 junction 拆掉，再遞迴刪除。</summary>
    Public Sub RmTree(d As String)
        Try
            If Directory.Exists(d) Then PageTool.SafeRemoveTree(d)
        Catch ex As Exception
        End Try
    End Sub

    Private ReadOnly Rng As New Random(12345)

    Public Function MakeDsn(dir As String, Optional name As String = "T.DSN", Optional size As Integer = 4096) As String
        Directory.CreateDirectory(dir)
        Dim p = Path.Combine(dir, name)
        Dim b(size - 1) As Byte
        SyncLock Rng
            Rng.NextBytes(b)
        End SyncLock
        File.WriteAllBytes(p, b)
        Return p
    End Function

    Public Function MakeInstall(root As String, Optional capture As Boolean = True, Optional pstswp As Boolean = True,
                                Optional cfg As Boolean = True, Optional shim As String = Nothing,
                                Optional autoload As Boolean = False) As String
        Dim binDir = Path.Combine(root, "tools", "bin")
        Dim capDir = Path.Combine(root, "tools", "capture")
        Directory.CreateDirectory(binDir)
        Directory.CreateDirectory(capDir)
        If capture Then File.WriteAllBytes(Path.Combine(binDir, "Capture.exe"), New Byte() {})
        If pstswp Then File.WriteAllBytes(Path.Combine(binDir, "pstswp.exe"), New Byte() {})
        If cfg Then File.WriteAllBytes(Path.Combine(capDir, "allegro.cfg"), New Byte() {})
        If shim IsNot Nothing OrElse autoload Then
            Dim shimDir = Path.Combine(capDir, "tclscripts", "capAutoLoad")
            Directory.CreateDirectory(shimDir)
            If shim IsNot Nothing Then
                Dim marker = If(shim = "ours", PageTool.ShimMarker, "third party shim, not ours")
                File.WriteAllText(Path.Combine(shimDir, "capbridgeInit.tcl"), marker, New UTF8Encoding(False))
            End If
        End If
        Return root
    End Function

    Public Function Md5(p As String) As String
        Using h = System.Security.Cryptography.MD5.Create(), f = File.OpenRead(p)
            Return BitConverter.ToString(h.ComputeHash(f)).Replace("-", "").ToLowerInvariant()
        End Using
    End Function

    ' 長壽的無害子行程（ping 約 10 分鐘，遠長於任何一個測試），當成「活著的行程」用；
    ' 測試結束時由 KillQuietly 收掉。Process.Start 回傳的物件握著 handle，PID 不會被重用。
    Public Function StartLongLived() As Process
        Dim psi As New ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "PING.EXE"), "-n 600 127.0.0.1") With {
            .UseShellExecute = False, .CreateNoWindow = True}
        Return Process.Start(psi)
    End Function

    ' ---- 時序：一律「輪詢到條件成立或期限到」，不用固定 sleep 之後直接斷言 ----

    ''' <summary>一般期限：只在條件真的不成立時才會等滿，機器慢不會讓測試失敗。</summary>
    Public Const Patience As Integer = 30000

    ''' <summary>輪詢到 cond 成立（回 True）或 timeoutMs 到期（回 False）。</summary>
    Public Function WaitUntil(cond As Func(Of Boolean), Optional timeoutMs As Integer = Patience) As Boolean
        Dim sw = Stopwatch.StartNew()
        While True
            If cond() Then Return True
            If sw.ElapsedMilliseconds >= timeoutMs Then Return cond()
            Threading.Thread.Sleep(25)
        End While
        Return False
    End Function

    ' ---- 行程身分：不憑 PID 數字判斷「我們的行程」還在不在 ----

    <Runtime.InteropServices.DllImport("kernel32.dll", SetLastError:=True)>
    Private Function GetProcessTimes(h As Microsoft.Win32.SafeHandles.SafeProcessHandle, ByRef creation As Long, ByRef [exit] As Long,
                                     ByRef kernel As Long, ByRef user As Long) As <Runtime.InteropServices.MarshalAs(Runtime.InteropServices.UnmanagedType.Bool)> Boolean
    End Function

    ''' <summary>握著的 handle 對應行程的建立時間（UTC）；查不到回 Nothing。</summary>
    Public Function CreationUtc(h As Microsoft.Win32.SafeHandles.SafeProcessHandle) As DateTime?
        If h Is Nothing OrElse h.IsInvalid OrElse h.IsClosed Then Return Nothing
        Dim c, e, k, u As Long
        If Not GetProcessTimes(h, c, e, k, u) Then Return Nothing
        Return DateTime.FromFileTimeUtc(c)
    End Function

    ''' <summary>
    ''' 依「身分證據」開啟行程：provenAliveAtUtc 是一個那個行程確定還活著、而且確定是我們的那一刻
    ''' （例如它自己寫出 PID 檔的時間，或我們剛啟動它之後）。PID 被重用的新行程一定是在原本那個
    ''' 結束之後才建立的，建立時間會晚於這一刻；所以建立時間不晚於這一刻的，才是原本那個行程。
    ''' 回傳握著 handle 的 ProcessRef：原本那個行程已經不在時，回傳的參照 HasExited=True。
    ''' </summary>
    Friend Function OpenSameProcess(pid As Integer, provenAliveAtUtc As DateTime) As ProcessRef
        Dim r = ProcessRef.Open(pid)
        If r.HasExited AndAlso (r.Handle Is Nothing OrElse r.Handle.IsInvalid) Then Return r   ' PID 空著：原本那個一定不在了
        Dim c = CreationUtc(r.Handle)
        If c.HasValue AndAlso c.Value <= provenAliveAtUtc Then Return r                        ' 同一個行程（活著或已結束）
        r.Dispose()
        Return ProcessRef.Open(0)                                                              ' 別的行程拿到這個 PID：原本那個已經不在
    End Function

    ''' <summary>原本那個行程（依身分證據認定）在 timeoutMs 內結束了嗎。握著 handle 等，不重新查 PID。</summary>
    Public Function SameProcessExits(pid As Integer, provenAliveAtUtc As DateTime, Optional timeoutMs As Integer = Patience) As Boolean
        Using r = OpenSameProcess(pid, provenAliveAtUtc)
            Return r.WaitExit(timeoutMs)
        End Using
    End Function

    ''' <summary>
    ''' 依身分證據取得可以砍掉的 Process 物件（握著 handle）；不是原本那個行程、或已經不在時回 Nothing。
    ''' 清理時用它砍，絕不以 PID 數字砍別人的行程。
    ''' </summary>
    Public Function OpenKillable(pid As Integer, provenAliveAtUtc As DateTime) As Process
        Dim p As Process = Nothing
        Try
            p = Process.GetProcessById(pid)
            Dim h = p.SafeHandle                      ' 取得並握住 handle，之後 Kill 用的就是它
            Dim c = CreationUtc(h)
            If c.HasValue AndAlso c.Value <= provenAliveAtUtc Then Return p
        Catch ex As Exception
        End Try
        If p IsNot Nothing Then p.Dispose()
        Return Nothing
    End Function

    Public Sub KillQuietly(p As Process)
        If p Is Nothing Then Return
        Try
            If Not p.HasExited Then p.Kill()
            p.WaitForExit(5000)
        Catch ex As Exception
        End Try
        p.Dispose()
    End Sub

    ''' <summary>列出資料夾樹（相對路徑，排序），比對「沒有新增任何檔案」用。</summary>
    Public Function Listing(root As String) As List(Of String)
        Dim out As New List(Of String)
        If Not Directory.Exists(root) Then Return out
        For Each e In Directory.EnumerateFileSystemEntries(root, "*", SearchOption.AllDirectories)
            out.Add(e.Substring(root.Length).TrimStart("\"c))
        Next
        out.Sort(StringComparer.Ordinal)
        Return out
    End Function

    ''' <summary>在程式內呼叫 CLI，回傳 (exit code, stdout, stderr)。</summary>
    Public Function RunMain(ParamArray argv As String()) As Tuple(Of Integer, String, String)
        Dim so As New StringWriter()
        Dim se As New StringWriter()
        Dim oldOut = Console.Out
        Dim oldErr = Console.Error
        Console.SetOut(so)
        Console.SetError(se)
        Dim rc As Integer
        Try
            rc = Cli.Run(argv)
        Finally
            Console.SetOut(oldOut)
            Console.SetError(oldErr)
        End Try
        Return Tuple.Create(rc, so.ToString(), se.ToString())
    End Function

    ''' <summary>擷取一段程式印到 Console.Out 的內容。</summary>
    Public Function CaptureOut(act As Action) As String
        Dim so As New StringWriter()
        Dim oldOut = Console.Out
        Console.SetOut(so)
        Try
            act()
        Finally
            Console.SetOut(oldOut)
        End Try
        Return so.ToString()
    End Function

    ''' <summary>
    ''' 「被拒絕的路徑絕對不該碰到」的東西全部換成會記錄並拋 TripwireException 的函式。
    ''' 記錄是必要的：例外有可能被某個 Catch 吃掉，要同時看 Calls 是不是空的。
    ''' </summary>
    Public Class Tripwires
        Public ReadOnly Calls As New List(Of String)

        Public Sub New(ParamArray allow As String())
            Dim a As New HashSet(Of String)(allow)
            If Not a.Contains("connect") Then Seams.ConnectFn = Function(h, p, t) Trip(Of Net.Sockets.Socket)("socket.connect")
            If Not a.Contains("ensure_bridge") Then Seams.EnsureBridgeFn = Function(pt, rt) Trip(Of CaptureSession)("ensure_bridge")
            If Not a.Contains("ensure_capture") Then Seams.EnsureCaptureFn = Function(pt, w, r, e) Trip(Of CaptureSession)("ensure_capture")
            If Not a.Contains("install") Then Seams.InstallFn = Function(r, f, q) Trip(Of String)("install")
            If Not a.Contains("find_installs") Then Seams.FindInstallsFn = Function() Trip(Of List(Of CaptureInstall))("find_installs")
            If Not a.Contains("copy") Then Seams.CopyFileFn = Sub(s, d) Trip(Of Object)("copy_file")
            If Not a.Contains("run") Then Seams.RunHelperFn = Function(psi) Trip(Of String)("run_helper " & psi.FileName)
            If Not a.Contains("launch") Then Seams.LaunchHook = Sub(exe) Trip(Of Object)("launch " & exe)
            If Not a.Contains("kill") Then Seams.KillCaptureFn = Function(pid, t) Trip(Of Boolean)("kill_capture")
            If Not a.Contains("kill") Then Seams.CloseCaptureFn = Function(pid, pl, t) Trip(Of Boolean)("close_capture")
        End Sub

        Private Function Trip(Of TR)(label As String) As TR
            SyncLock Calls
                Calls.Add(label)
            End SyncLock
            Throw New TripwireException("tripwire: " & label & " 不該被呼叫")
        End Function
    End Class

    ' ---- 入口 ----

    Public Function RunAll() As Integer
        Say("OrcadPageTool.Tests  repo=" & RepoRoot)
        Dim existed = Directory.Exists(Path.Combine(If(Environment.GetEnvironmentVariable("LOCALAPPDATA"), ""), "OrcadPageTool"))
        Dim suites As New List(Of Action) From {
            AddressOf NetlistTests.RunAll,
            AddressOf SecurityTests.RunAll,
            AddressOf BridgeTests.RunAll,
            AddressOf InstallTests.RunAll,
            AddressOf PilotTests.RunAll,
            AddressOf ProcessTests.RunAll,
            AddressOf FollowUpTests.RunAll,
            AddressOf RootTests.RunAll,
            AddressOf EphemeralTests.RunAll
        }
        For Each s In suites
            Try
                s()
            Catch ex As Exception
                FailCount += 1
                Say("  FAIL 測試本身拋出未預期的例外：" & ex.ToString())
            Finally
                Seams.Reset()
            End Try
        Next
        If Not existed Then
            Check("%LOCALAPPDATA%\OrcadPageTool 仍然不存在", False,
                  Directory.Exists(Path.Combine(If(Environment.GetEnvironmentVariable("LOCALAPPDATA"), ""), "OrcadPageTool")))
        End If
        Say("")
        Say("PASS=" & PassCount.ToString() & " FAIL=" & FailCount.ToString())
        Return If(FailCount = 0, 0, 1)
    End Function

End Module

Public Module TestMain

    Public Function Main(args As String()) As Integer
        If args.Length = 2 AndAlso args(0) = "--print-shim-body" Then
            ' parity 測試用：以原始 UTF-8 位元組輸出，不經過主控台編碼
            Dim b = New UTF8Encoding(False).GetBytes(PageTool.ShimBody(args(1)))
            Using so = Console.OpenStandardOutput()
                so.Write(b, 0, b.Length)
            End Using
            Return 0
        End If
        If args.Length = 5 AndAlso args(0) = "--print-once-body" Then
            ' parity 測試用（1.3.0）：一次性檔的原始位元組（name user lad expires）
            Dim b = Encoding.ASCII.GetBytes(PageTool.OnceBody(args(1), args(2), args(3),
                                                              Long.Parse(args(4), Globalization.CultureInfo.InvariantCulture)))
            Using so = Console.OpenStandardOutput()
                so.Write(b, 0, b.Length)
            End Using
            Return 0
        End If
        If args.Length = 3 AndAlso args(0) = "--classify-shim" Then
            ' parity 測試用（1.3.0）：--ephemeral 的 shim 分類（檔案、本工具的 payload 路徑）
            Seams.InstallDirOverride = Path.GetDirectoryName(args(2))
            Dim b = Encoding.ASCII.GetBytes(PageTool.ClassifyShimBytes(File.ReadAllBytes(args(1))))
            Using so = Console.OpenStandardOutput()
                so.Write(b, 0, b.Length)
            End Using
            Return 0
        End If
        If args.Length = 3 AndAlso args(0) = "--dump-resource" Then
            ' parity 測試用：把 DLL 裡的嵌入資源原樣寫到指定檔案
            Dim b = PageTool.ResourceBytes(args(1))
            If b Is Nothing Then Return 2
            File.WriteAllBytes(args(2), b)
            Return 0
        End If
        If args.Length = 2 AndAlso args(0) = "--install-isolated" Then
            ' parity 測試用：在指定的暫存資料夾裡建一套假的 Cadence 樹與假的 INSTALL_DIR，
            ' 用真正的 PageTool.Install 安裝，印出 payload 與 shim 的路徑（UTF-8，一行一個）。
            Dim tmp = args(1)
            Dim fakeRoot = MakeInstall(Path.Combine(tmp, "Cadence", "SPB_T"), autoload:=True)
            Seams.InstallDirOverride = Path.Combine(tmp, "LocalAppData", "OrcadPageTool")
            Seams.InstallPatterns = {Path.Combine(tmp, "Cadence", "*")}
            Seams.CapturePidsFn = Function() New List(Of Integer)
            PageTool.Install(fakeRoot, quiet:=True)
            Dim text = PageTool.InstalledTcl & vbLf & Path.Combine(fakeRoot, PageTool.ShimRel) & vbLf
            Dim b = New UTF8Encoding(False).GetBytes(text)
            Using so = Console.OpenStandardOutput()
                so.Write(b, 0, b.Length)
            End Using
            Return 0
        End If
        Return T.RunAll()
    End Function

End Module
