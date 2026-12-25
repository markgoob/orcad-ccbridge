Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' prune --ephemeral（1.3.0，用完即棄）的離線測試。
''' 假的 Cadence 樹、假的 %LOCALAPPDATA% 與 INSTALL_DIR 都在暫存資料夾裡；「Capture」是活著的 ping 行程，
''' 行程清單、執行檔路徑、bridge 持有者、listener 位址、擁有者與 Tcl 回應都由注入點提供。
''' 不啟動真的 Capture.exe／pstswp.exe，不開 socket，不碰 C:\Cadence 與 %LOCALAPPDATA%\OrcadPageTool。
''' </summary>
Public Module EphemeralTests

    Private Const US As Char = ChrW(&H1F)
    Private Const FakeUser As String = "TESTDOM\tester"
    Private Const Now0 As Long = 1800000000L
    Private Const MeSid As String = "S-1-5-21-1000000000-2000000000-3000000000-1001"
    Private Const OtherSid As String = "S-1-5-21-1111111111-2222222222-3333333333-1002"
    Private Const AdminsSid As String = "S-1-5-32-544"

    Private Function PageLine(name As String, parts As Integer, keep As Boolean) As String
        Return "SCH" & US & name & US & parts.ToString() & US & "5" & US & If(keep, "1", "0")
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

    ''' <summary>假的環境。RootA 是 --root 指定的那一套（只有它）；Lad 是假的 %LOCALAPPDATA%。</summary>
    Private Class EphEnv
        Implements IDisposable

        Public ReadOnly Tmp As String = NewTmp("page_tool_vb_eph_")
        Public ReadOnly Lad As String
        Public ReadOnly InstallDir As String
        Public ReadOnly RootA As String
        Public ReadOnly Autoload As String
        Public ReadOnly Shim As String
        Public ReadOnly Dsn As String
        Public ReadOnly Procs As New List(Of Process)
        Public ReadOnly Exes As New Dictionary(Of Integer, String)
        Public ReadOnly Running As New List(Of Integer)
        Public Owner As Integer
        Public ExtraAlive As Boolean
        Public ReadOnly Launches As New List(Of String)
        Public ReadOnly Kills As New List(Of Integer)
        Public ReadOnly Scripts As New List(Of String)
        Public ReadOnly Trips As New List(Of String)
        ''' <summary>每次啟動的那一刻，capAutoLoad 裡的一次性檔（檔名, 位元組）。</summary>
        Public ReadOnly OnceAtLaunch As New List(Of Tuple(Of String, Byte()))
        Public ReadOnly Nonces As New List(Of String)
        Public Version As String = "capbridge wire protocol v2, port 9925"
        Public Listener As New List(Of String) From {"127.0.0.1:9925"}
        Public ReadOnly Owners As New Dictionary(Of String, String)(StringComparer.OrdinalIgnoreCase)
        Public Loose As New List(Of String)
        Public OnLaunch As Action(Of Integer)
        Public OnKill As Action(Of Integer)
        ''' <summary>回 Nothing 就用預設的回應。</summary>
        Public OnScript As Func(Of String, String)
        ''' <summary>啟動的假 Capture 的 PID，依啟動順序。</summary>
        Public ReadOnly LaunchedPids As New List(Of Integer)
        ''' <summary>bridge 回應之後的檢查失敗時被要求關閉的 PID。</summary>
        Public ReadOnly Closes As New List(Of Integer)
        ''' <summary>False：模擬關不掉（行程沒有結束）。</summary>
        Public CloseOk As Boolean = True
        Private _pruned As Boolean

        Public Sub New()
            Lad = Path.Combine(Tmp, "LocalAppData")
            InstallDir = Path.Combine(Lad, "OrcadPageTool")
            RootA = MakeInstall(Path.Combine(Tmp, "Cadence", "SPB_17.2"), autoload:=True)
            Autoload = Path.Combine(RootA, PageTool.AutoloadRel)
            Shim = Path.Combine(RootA, PageTool.ShimRel)
            Dsn = MakeDsn(Path.Combine(Tmp, "dsn"), "eph.DSN", 4096)
            Directory.CreateDirectory(Lad)
            Seams.InstallDirOverride = InstallDir
            Seams.LocalAppDataOverride = Lad
            Seams.CurrentUserFn = Function() FakeUser
            Seams.CurrentUserSidFn = Function() MeSid
            Seams.OwnerSidFn = Function(p)
                                   Dim s As String = Nothing
                                   Return If(Owners.TryGetValue(Path.GetFullPath(p), s), s, MeSid)
                               End Function
            Seams.LooseWritersFn = Function(d) Loose
            Seams.ListenerAddrsFn = Function(pid) New List(Of String)(Listener)
            Seams.NowUnixFn = Function() Now0
            Seams.NonceFn = Function()
                                Dim n = "00000000000000" & (&HA0 + Nonces.Count).ToString("x2")
                                Nonces.Add(n)
                                Return n
                            End Function
            Seams.FindInstallsFn = Function() Trip(Of List(Of CaptureInstall))("find_installs")
            Seams.InstallFn = Function(r, f, q) Trip(Of String)("install " & r)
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
                                   If Not exe.EndsWith("Capture.exe", StringComparison.OrdinalIgnoreCase) Then Trip(Of Object)("launch " & exe)
                               End Sub
            Seams.LaunchCaptureFn = Function(exe)
                                        Launches.Add(exe)
                                        For Each f In Directory.GetFiles(Autoload, "orcad_page_tool_once_*")
                                            OnceAtLaunch.Add(Tuple.Create(Path.GetFileName(f), File.ReadAllBytes(f)))
                                        Next
                                        Dim pid = AddProc(exe)
                                        LaunchedPids.Add(pid)
                                        Owner = pid
                                        If OnLaunch IsNot Nothing Then OnLaunch(pid)
                                        Return pid
                                    End Function
            Seams.CloseLaunchedFn = Function(pid, pl)
                                        Closes.Add(pid)
                                        If CloseOk Then
                                            SyncLock Running
                                                Running.Remove(pid)
                                            End SyncLock
                                            If Owner = pid Then Owner = 0
                                        End If
                                        Return CloseOk
                                    End Function
            Seams.KillCaptureFn = Function(pid, t)
                                      Kills.Add(pid)
                                      SyncLock Running
                                          Running.Remove(pid)
                                      End SyncLock
                                      If Owner = pid Then Owner = 0
                                      If OnKill IsNot Nothing Then OnKill(pid)
                                      Return True
                                  End Function
            Seams.ConnectFn = Function(h, p, t) Trip(Of Net.Sockets.Socket)("socket.connect")
            Seams.RunHelperFn = Function(psi) Trip(Of String)("run_helper " & psi.FileName)
            Dim fwd = Dsn.Replace("\", "/")
            Seams.TclFn = Function(s, t)
                              SyncLock Scripts
                                  Scripts.Add(s)
                              End SyncLock
                              If OnScript IsNot Nothing Then
                                  Dim r = OnScript(s)
                                  If r IsNot Nothing Then Return r
                              End If
                              If s = PageTool.OnceProbeScript Then
                                  Return "once.loaded=1 once.nonce=" & If(Nonces.Count > 0, Nonces(Nonces.Count - 1), "-") &
                                         " once.selfdelete=0 once.foreign_first=0 once.sourced=1 once.fp_at_load=20/900 fp_now=20/900"
                              End If
                              If s = "::ccb::version" Then Return Version
                              If s.StartsWith("::pp::whichdesign", StringComparison.Ordinal) Then Return fwd
                              If s.StartsWith("::pp::scan", StringComparison.Ordinal) Then
                                  Dim keep = PageLine("KEEP_01", 3, True)
                                  Return If(_pruned, keep, keep & vbLf & PageLine("DROP_ME", 1, False))
                              End If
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

        Public Function Trip(Of TR)(label As String) As TR
            SyncLock Trips
                Trips.Add(label)
            End SyncLock
            Throw New TripwireException("tripwire: " & label & " 不該被呼叫")
        End Function

        ''' <summary>同一個環境跑第二次之前：忘掉上一次 --keep-open 留下的假 Capture。</summary>
        Public Sub ForgetCaptures()
            SyncLock Running
                Running.Clear()
            End SyncLock
            Owner = 0
        End Sub

        Public Function AddProc(exe As String, Optional running As Boolean = True) As Integer
            Dim p = StartLongLived()
            Procs.Add(p)
            SyncLock Me.Running
                Exes(p.Id) = exe
                If running Then Me.Running.Add(p.Id)
            End SyncLock
            Return p.Id
        End Function

        Public ReadOnly Property OnceLeft As String()
            Get
                Return Directory.GetFileSystemEntries(Autoload, "orcad_page_tool_once_*")
            End Get
        End Property

        Public ReadOnly Property SentResource As Boolean
            Get
                SyncLock Scripts
                    Return Scripts.Any(Function(s) s = "source {" & Path.Combine(InstallDir, "capbridge.tcl").Replace("\", "/") & "}")
                End SyncLock
            End Get
        End Property

        Public ReadOnly Property SentPp As Boolean
            Get
                SyncLock Scripts
                    Return Scripts.Any(Function(s) s.StartsWith("::pp::", StringComparison.Ordinal))
                End SyncLock
            End Get
        End Property

        Public Function Run(mode As String, ParamArray extra As String()) As Tuple(Of Integer, String, String)
            Dim args As New List(Of String) From {"prune", Dsn, "--pattern", KeepPattern}
            If mode = "commit" Then args.AddRange({"--commit", "--save"})
            args.AddRange({"--keep-open", "--root", RootA, "--ephemeral"})
            args.AddRange(extra)
            Return RunMain(args.ToArray())
        End Function

        Public Sub Dispose() Implements IDisposable.Dispose
            Seams.Reset()
            For Each p In Procs
                KillQuietly(p)
            Next
            RmTree(Tmp)
        End Sub
    End Class

    Private Function Backups(dsn As String) As String()
        Return Directory.GetFiles(Path.GetDirectoryName(dsn), "*_backup_*.DSN")
    End Function

    Private Function OurShimBytes(env As EphEnv) As Byte()
        Return New UTF8Encoding(False).GetBytes(PageTool.ShimBody(Path.Combine(env.InstallDir, "capbridge.tcl")))
    End Function

    ' ---- 一次性檔的位元組 ----

    Sub Eph_OnceBodyBytes()
        Section("[ephemeral] 一次性檔的位元組：ASCII、CRLF、標記、第二行的值、身分與期限、自刪條件")
        Dim name = "orcad_page_tool_once_0123456789abcdef.tcl"
        Dim text = PageTool.OnceBody(name, FakeUser, "C:/Users/tester/AppData/Local", 1800000600L)
        Dim b = Encoding.ASCII.GetBytes(text)
        CheckTrue("全部是 ASCII", text.All(Function(c) AscW(c) < 128))
        Dim lines = text.Split({vbCrLf}, StringSplitOptions.None)
        CheckTrue("只有 CRLF（沒有單獨的 LF 或 CR）", text.Replace(vbCrLf, "").IndexOfAny({ChrW(10), ChrW(13)}) < 0)
        CheckTrue("以 CRLF 結尾", text.EndsWith(vbCrLf, StringComparison.Ordinal))
        Check("第一行是標記", "# ORCAD_PAGE_TOOL_ONCE_V1", lines(0))
        Check("第二行是這次的值", "# expires=1800000600|name=" & name & "|user=" & FakeUser & "|lad=C:/Users/tester/AppData/Local", lines(1))
        CheckTrue("全部包在 catch 裡", text.Contains(vbCrLf & "catch {apply {{} {" & vbCrLf) AndAlso text.EndsWith("}}}" & vbCrLf, StringComparison.Ordinal))
        CheckTrue("身分：比對 USERDOMAIN\USERNAME，不符就 return",
                  text.Contains("    set user {" & FakeUser & "}") AndAlso
                  text.Contains("if {![string equal -nocase $user ""$::env(USERDOMAIN)\\$::env(USERNAME)""]} { return }"))
        CheckTrue("身分：比對 LOCALAPPDATA，不符就 return",
                  text.Contains("if {![string equal -nocase $lad [string map {\\ /} $::env(LOCALAPPDATA)]]} { return }"))
        CheckTrue("期限：過期就 return", text.Contains("    set expires 1800000600") AndAlso text.Contains("if {[clock seconds] > $expires} { return }"))
        Dim iDel = text.IndexOf("file delete", StringComparison.Ordinal)
        Dim iId = text.IndexOf("$::env(USERDOMAIN)", StringComparison.Ordinal)
        Dim iSrc = text.IndexOf("uplevel #0 [list source", StringComparison.Ordinal)
        CheckTrue("順序：身分與期限 → 自刪 → source → 記錄", iId < iDel AndAlso iDel < iSrc AndAlso iSrc < text.IndexOf("array set ::orcad_page_tool_once", StringComparison.Ordinal))
        CheckTrue("自刪條件：檔名正好是自己、所在資料夾是 capAutoLoad（不分大小寫）",
                  text.Contains("if {[string equal $name [file tail $me]] && [string equal -nocase capAutoLoad [file tail [file dirname $me]]]} {"))
        CheckTrue("不符時記成 skip", text.Contains("set selfdelete skip"))
        CheckTrue("::ccb 沒在聽才 source 本工具的 payload", text.Contains("if {!$listening} {") AndAlso text.Contains("[file join $lad OrcadPageTool capbridge.tcl]"))
        CheckTrue("記下 nonce 與四個值", text.Contains("[list nonce $nonce selfdelete $selfdelete foreign_first $listening sourced $sourced fp_at_load ""$n/$len""]") AndAlso
                  text.Contains("set nonce {0123456789abcdef}"))
        Check("位元組 = ASCII(文字)", text.Length, b.Length)
    End Sub

    ' ---- 生命週期 ----

    Sub Eph_Lifecycle()
        Section("[ephemeral] 寫入 → 啟動 → bridge 回應後刪除；dry run 與 --commit --save（重開寫新的一次性檔）")
        For Each mode In {"dry", "commit"}
            Using env As New EphEnv()
                Dim before = Listing(env.RootA)
                Dim res = env.Run(mode)
                Check(mode & ": exit 0", 0, res.Item1)
                Check(mode & ": 啟動次數（commit --save 含重開）", If(mode = "dry", 1, 2), env.Launches.Count)
                Check(mode & ": 每次啟動時都有一個一次性檔", env.Launches.Count, env.OnceAtLaunch.Count)
                For i = 0 To env.OnceAtLaunch.Count - 1
                    Dim nm = env.OnceAtLaunch(i).Item1
                    Check(mode & ": 第 " & (i + 1).ToString() & " 次的檔名用這次的 nonce", "orcad_page_tool_once_" & env.Nonces(i) & ".tcl", nm)
                    CheckTrue(mode & ": 第 " & (i + 1).ToString() & " 次的內容 = OnceBody(...)",
                              env.OnceAtLaunch(i).Item2.SequenceEqual(Encoding.ASCII.GetBytes(
                                  PageTool.OnceBody(nm, FakeUser, env.Lad.Replace("\", "/"), Now0 + 600))))
                Next
                If mode = "commit" Then CheckTrue("commit: 重開用新的 nonce", env.Nonces.Count = 2 AndAlso env.Nonces(0) <> env.Nonces(1), env.Nonces)
                Check(mode & ": 跑完沒有留下一次性檔", 0, env.OnceLeft.Length)
                Check(mode & ": capAutoLoad 跟執行前相同（沒有常駐 shim）", before, Listing(env.RootA))
                CheckTrue(mode & ": payload 照舊安裝到 INSTALL_DIR", File.Exists(Path.Combine(env.InstallDir, "capbridge.tcl")))
                CheckTrue(mode & ": 印出一次性檔與 once 的值",
                          res.Item2.Contains("一次性 autoload 檔：" & Path.Combine(env.Autoload, "orcad_page_tool_once_" & env.Nonces(0) & ".tcl")) AndAlso
                          res.Item2.Contains("  once: present_at_delete=1 once.loaded=1 once.nonce=" & env.Nonces(0)) AndAlso
                          res.Item2.Contains(" listener=127.0.0.1:9925 version=capbridge wire protocol v2"), res.Item2)
                CheckTrue(mode & ": 重新 source 了本工具的 payload", env.SentResource, env.Scripts)
                Check(mode & ": 沒有呼叫 Install／自動探索", New List(Of String), env.Trips)
                If mode = "commit" Then CheckTrue("commit: 最終驗收 PASS", res.Item2.Contains("最終驗收 PASS"), res.Item2)
            End Using
        Next

        ' Capture 載入時已經自刪：page-tool 去刪時檔已經不在
        Using env As New EphEnv()
            env.OnLaunch = Sub(pid)
                               For Each f In Directory.GetFiles(env.Autoload, "orcad_page_tool_once_*")
                                   File.Delete(f)
                               Next
                           End Sub
            Dim res = env.Run("dry")
            Check("已自刪：exit 0", 0, res.Item1)
            CheckTrue("已自刪：present_at_delete=0", res.Item2.Contains("once: present_at_delete=0"), res.Item2)
        End Using

        ' 錯誤路徑：一次性檔一律刪掉
        Dim cases As New List(Of Tuple(Of String, Action(Of EphEnv), String)) From {
            Tuple.Create(Of String, Action(Of EphEnv), String)("bridge 持有者不是啟動的那一個",
                Sub(e) e.OnLaunch = Sub(pid) e.Owner = e.AddProc(CaptureExeOf(e.RootA), running:=False), "持有者不是本次接上或啟動的 Capture"),
            Tuple.Create(Of String, Action(Of EphEnv), String)("啟動失敗",
                Sub(e) Seams.LaunchCaptureFn = Function(x)
                                                   Throw New ComponentModel.Win32Exception(5)
                                               End Function, "無法啟動 --root 指定的 Capture"),
            Tuple.Create(Of String, Action(Of EphEnv), String)("讀回 once 時 Capture 端錯誤",
                Sub(e) e.OnScript = Function(s) If(s = PageTool.OnceProbeScript, CStr(Throws(New CaptureException("boom"))), Nothing), "boom"),
            Tuple.Create(Of String, Action(Of EphEnv), String)("重新 source 失敗",
                Sub(e) e.OnScript = Function(s) If(s.StartsWith("source {", StringComparison.Ordinal), CStr(Throws(New CaptureException("source failed"))), Nothing), "source failed")}
        For Each c In cases
            For Each mode In {"dry", "commit"}
                Using env As New EphEnv()
                    c.Item2.Invoke(env)
                    Dim res = env.Run(mode)
                    Dim tag = c.Item1 & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息", res.Item2.Contains(c.Item3), res.Item2)
                    Check(tag & ": 沒有留下一次性檔", 0, env.OnceLeft.Length)
                    CheckTrue(tag & ": 沒有送出刪頁或掃描", Not env.SentPp, env.Scripts)
                    Check(tag & ": 綁定已清掉", 0, PageTool.BoundPeerPid)
                    If c.Item1 = "啟動失敗" Then
                        Check(tag & ": 沒有啟動成功，不關任何 Capture", New List(Of Integer), env.Closes)
                    Else
                        ' bridge 回應之後的失敗，只關這次啟動的那一個 PID
                        Check(tag & ": 關閉了這次啟動的那一個 PID", New List(Of Integer) From {env.LaunchedPids(0)}, env.Closes)
                        CheckTrue(tag & ": 原本的錯誤先印，再印關閉的結果",
                                  res.Item2.IndexOf(c.Item3, StringComparison.Ordinal) >= 0 AndAlso
                                  res.Item2.IndexOf(c.Item3, StringComparison.Ordinal) < res.Item2.IndexOf("已關閉本次啟動的 Capture（PID " & env.LaunchedPids(0).ToString() & "）", StringComparison.Ordinal), res.Item2)
                    End If
                End Using
            Next
        Next

        ' bridge 一直沒回應（直接呼叫，等待很短）
        Using env As New EphEnv()
            env.OnLaunch = Sub(pid) env.Owner = 0
            Dim ex = ExpectThrows(Of BridgeException)("bridge 沒回應 -> BridgeException",
                                                      Sub() CaptureOut(Sub() PageTool.EnsureCaptureEphemeral("schematic", 0.5, env.RootA)))
            If ex IsNot Nothing Then CheckTrue("bridge 沒回應：訊息", ex.Message.Contains("秒內沒有回應"), ex.Message)
            Check("bridge 沒回應：沒有留下一次性檔", 0, env.OnceLeft.Length)
            Check("bridge 沒回應：照舊不關 Capture", New List(Of Integer), env.Closes)
        End Using

        ' 刪不掉：印出路徑與警告，不改結束碼
        Using env As New EphEnv()
            Dim held As FileStream = Nothing
            env.OnLaunch = Sub(pid)
                               Dim f = Directory.GetFiles(env.Autoload, "orcad_page_tool_once_*")(0)
                               held = New FileStream(f, FileMode.Open, FileAccess.Read, FileShare.Read)
                           End Sub
            Try
                Dim res = env.Run("dry")
                Check("刪不掉：exit 0（不改結束碼）", 0, res.Item1)
                CheckTrue("刪不掉：印出警告與路徑", res.Item2.Contains("一次性檔刪不掉") AndAlso res.Item2.Contains("orcad_page_tool_once_" & env.Nonces(0)), res.Item2)
                Check("刪不掉：警告只印一次", 1, CountOf(res.Item2, "一次性檔刪不掉"))
            Finally
                If held IsNot Nothing Then held.Dispose()
            End Try
        End Using
    End Sub

    Private Function Throws(ex As Exception) As Object
        Throw ex
    End Function

    Private Function CountOf(hay As String, needle As String) As Integer
        Dim n = 0
        Dim i = hay.IndexOf(needle, StringComparison.Ordinal)
        While i >= 0
            n += 1
            i = hay.IndexOf(needle, i + needle.Length, StringComparison.Ordinal)
        End While
        Return n
    End Function

    ' ---- 經由 handle 確認最終路徑 ----

    Sub Eph_F8_FinalPath()
        Section("[ephemeral] 一次性檔經由 handle 讀到的最終路徑不在 capAutoLoad：不寫內容、不啟動、不留檔")
        Using env As New EphEnv()
            Seams.OnceFinalPathFn = Function(p) "C:\elsewhere\" & Path.GetFileName(p)
            Dim res = env.Run("dry")
            Check("exit 2", 2, res.Item1)
            CheckTrue("訊息", res.Item2.Contains("實際落在 capAutoLoad 以外的地方"), res.Item2)
            Check("沒有啟動", New List(Of String), env.Launches)
            Check("沒有留下一次性檔", 0, env.OnceLeft.Length)
        End Using
        Using env As New EphEnv()
            ' 真的路徑（不經過替換點）：位元組正確、名稱正確
            Dim body = Encoding.ASCII.GetBytes("x" & vbCrLf)
            Dim p = PageTool.WriteOnceFile(env.Autoload, "orcad_page_tool_once_00000000000000ff.tcl", body)
            CheckTrue("WriteOnceFile：寫在 capAutoLoad、位元組正確", File.ReadAllBytes(p).SequenceEqual(body))
            ExpectThrows(Of BridgeException)("WriteOnceFile：已存在就失敗（CreateNew）",
                                             Sub() PageTool.WriteOnceFile(env.Autoload, "orcad_page_tool_once_00000000000000ff.tcl", Encoding.ASCII.GetBytes("y")))
            CheckTrue("WriteOnceFile：已存在的檔不是這次建立的，不刪、不改", File.Exists(p) AndAlso File.ReadAllBytes(p).SequenceEqual(body))
        End Using
    End Sub

    ' ---- 寫入或讀回核對失敗時，刪掉這次剛建立的一次性檔 ----

    Sub Eph_WriteFailuresCleanUp()
        Section("[ephemeral] 寫入內容失敗、讀回失敗、讀回不符：拋 BridgeException，剛建立的一次性檔已刪掉")
        Dim cases As New List(Of Tuple(Of String, Func(Of String, Byte(), Byte()), String)) From {
            Tuple.Create(Of String, Func(Of String, Byte(), Byte()), String)("寫入失敗",
                Function(stage, b) If(stage = "write", CType(Throws(New IOException("disk full")), Byte()), b), "寫入一次性檔時發生檔案錯誤"),
            Tuple.Create(Of String, Func(Of String, Byte(), Byte()), String)("讀回失敗",
                Function(stage, b) If(stage = "readback", CType(Throws(New IOException("read error")), Byte()), b), "寫入一次性檔時發生檔案錯誤"),
            Tuple.Create(Of String, Func(Of String, Byte(), Byte()), String)("讀回不符",
                Function(stage, b) If(stage = "readback", b.Concat({CByte(65)}).ToArray(), b), "讀回來不對")}
        For Each c In cases
            Using env As New EphEnv()
                Seams.OnceFaultFn = c.Item2
                Dim name = "orcad_page_tool_once_00000000000000e1.tcl"
                Dim ex = ExpectThrows(Of BridgeException)(c.Item1 & " -> BridgeException",
                                                          Sub() PageTool.WriteOnceFile(env.Autoload, name, Encoding.ASCII.GetBytes("x" & vbCrLf)))
                If ex IsNot Nothing Then CheckTrue(c.Item1 & "：原本的錯誤訊息", ex.Message.Contains(c.Item3), ex.Message)
                CheckTrue(c.Item1 & "：剛建立的一次性檔已刪掉", Not File.Exists(Path.Combine(env.Autoload, name)))
                ' 整個流程：不啟動、不留檔
                Dim res = env.Run("dry")
                Check(c.Item1 & "（CLI）：exit 2", 2, res.Item1)
                Check(c.Item1 & "（CLI）：沒有啟動", New List(Of String), env.Launches)
                Check(c.Item1 & "（CLI）：沒有留下一次性檔", 0, env.OnceLeft.Length)
            End Using
        Next
    End Sub

    ' ---- attach 拒絕 ----

    Sub Eph_AttachRefused()
        Section("[ephemeral] 這個工作階段已有 Capture 在跑：exit 2，不接上、不寫任何檔、不留備份")
        For Each which In {"root", "other"}
            For Each mode In {"dry", "commit"}
                Using env As New EphEnv()
                    Dim pid = env.AddProc(If(which = "root", CaptureExeOf(env.RootA), "C:\Cadence\SPB_99\tools\bin\Capture.exe"))
                    env.Owner = pid
                    Dim before = Listing(env.Tmp)
                    Dim res = env.Run(mode)
                    Dim tag = which & "/" & mode
                    Check(tag & ": exit 2", 2, res.Item1)
                    CheckTrue(tag & ": 訊息", res.Item2.Contains("--ephemeral 只用自己啟動的 Capture，請先關掉 Capture"), res.Item2)
                    Check(tag & ": 沒有寫任何檔（整個暫存資料夾相同）", before, Listing(env.Tmp))
                    Check(tag & ": 沒有啟動", New List(Of String), env.Launches)
                    Check(tag & ": 沒有送出任何 Tcl", New List(Of String), env.Scripts)
                End Using
            Next
        Next
        ' --save 重開前又有一個 Capture 冒出來：重開不接上它
        Using env As New EphEnv()
            env.OnKill = Sub(pid) env.AddProc(CaptureExeOf(env.RootA))
            Dim res = env.Run("commit")
            Check("重開前有 Capture：exit 2", 2, res.Item1)
            CheckTrue("重開前有 Capture：訊息", res.Item2.Contains("--ephemeral 只用自己啟動的 Capture"), res.Item2)
            Check("重開前有 Capture：只啟動過第一次", 1, env.Launches.Count)
            Check("重開前有 Capture：沒有留下一次性檔", 0, env.OnceLeft.Length)
        End Using
        ' 9925 已經有東西回應、沒有 Capture：PortTaken
        Using env As New EphEnv()
            env.ExtraAlive = True
            Dim res = env.Run("commit")
            Check("PortTaken：exit 2", 2, res.Item1)
            CheckTrue("PortTaken：訊息", res.Item2.Contains("已經有程式在回應"), res.Item2)
            Check("PortTaken：沒有留下備份", 0, Backups(env.Dsn).Length)
        End Using
    End Sub

    ' ---- InstallNew 不被呼叫 ----

    Sub Eph_NoInstallNew()
        Section("[ephemeral] 不呼叫 InstallNew／Install，不寫 capbridgeInit.tcl")
        Using env As New EphEnv()
            Dim res = env.Run("commit")
            Check("exit 0", 0, res.Item1)
            Check("Install 的替換點沒有被呼叫", New List(Of String), env.Trips)
            CheckTrue("沒有 capbridgeInit.tcl", Not File.Exists(env.Shim))
        End Using
    End Sub

    ' ---- 分類表 ----

    ''' <summary>別的工具寫的 shim：從啟動 Capture 的帳號的 LOCALAPPDATA 載入它自己的 server，檔案裡沒有路徑。</summary>
    Private Function OtherToolShimV2() As Byte()
        Return Encoding.ASCII.GetBytes("# capbridgeInit.tcl - autoload shim written by another tool. shim-version: 2" & vbCrLf &
                                       "#" & vbCrLf &
                                       "catch { source [file join $env(LOCALAPPDATA) OtherTool capbridge.tcl] }" & vbCrLf)
    End Function

    ''' <summary>別的工具寫的 shim：把 server 的路徑直接寫進檔案。</summary>
    Private Function OtherToolShimV1(tclPath As String) As Byte()
        Return New UTF8Encoding(False).GetBytes("# capbridgeInit.tcl - autoload shim written by another tool." & vbCrLf &
                                                "#      " & tclPath & vbCrLf &
                                                vbCrLf &
                                                "catch { source {" & tclPath.Replace("\", "/") & "} }" & vbCrLf)
    End Function

    Sub Eph_ShimTable()
        Section("[ephemeral] capbridgeInit.tcl 的分類表：每一列（別的工具寫的 shim 一律當外來的拒絕）")
        Dim otherPayload = Function(e As EphEnv) Path.Combine(e.Lad, "OtherTool", "capbridge.tcl")
        Dim rows As New List(Of Tuple(Of String, Func(Of EphEnv, Byte()), Integer, String)) From {
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("沒有", Nothing, 0, Nothing),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("本工具的（本帳號）", Function(e) OurShimBytes(e), 0, "已移除這個帳號用本工具裝的常駐 shim"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("本工具標記、別的帳號",
                Function(e) New UTF8Encoding(False).GetBytes(PageTool.ShimBody("C:\Users\someone\AppData\Local\OrcadPageTool\capbridge.tcl")), 2, "帶有本工具的標記"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("本工具的（本帳號），換行被改過",
                Function(e) Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(OurShimBytes(e)).Replace(vbLf, vbCrLf)), 2,
                "內容與你這個帳號會寫的不同" & vbLf & "（可能載入別的帳號或別的位置的 payload，或被改過）"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("其他外來，說明接受的條件",
                Function(e) Encoding.ASCII.GetBytes("puts hi" & vbLf), 2, "只接受內容與你這個帳號的 shim 逐位元組相同的檔案"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("別的工具（載入本帳號 LOCALAPPDATA 底下它自己的 server）",
                Function(e) OtherToolShimV2(), 2, "不在相容清單上"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("別的工具（路徑指向本帳號）",
                Function(e) OtherToolShimV1(otherPayload(e)), 2, "不在相容清單上"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("別的工具（路徑指向別的帳號）",
                Function(e) OtherToolShimV1("C:\Users\someone\AppData\Local\OtherTool\capbridge.tcl"), 2, "不在相容清單上"),
            Tuple.Create(Of String, Func(Of EphEnv, Byte()), Integer, String)("其他外來（Capture MCP 之類）",
                Function(e) New UTF8Encoding(False).GetBytes("catch { source {D:/tools/other-bridge/capbridgeInit.tcl} }" & vbLf), 2, "不在相容清單上")}
        For Each r In rows
            Using env As New EphEnv()
                If r.Item2 IsNot Nothing Then File.WriteAllBytes(env.Shim, r.Item2.Invoke(env))
                Dim before = If(File.Exists(env.Shim), File.ReadAllBytes(env.Shim), Nothing)
                Dim res = env.Run("dry")
                Check(r.Item1 & ": exit " & r.Item3.ToString(), r.Item3, res.Item1)
                If r.Item4 IsNot Nothing Then CheckTrue(r.Item1 & ": 訊息", res.Item2.Contains(r.Item4), res.Item2)
                If r.Item3 = 2 Then
                    CheckTrue(r.Item1 & ": 訊息寫出檔名", res.Item2.Contains(env.Shim), res.Item2)
                    Check(r.Item1 & ": 沒有啟動", New List(Of String), env.Launches)
                    Check(r.Item1 & ": 沒有寫一次性檔", 0, env.OnceAtLaunch.Count + env.OnceLeft.Length)
                    CheckTrue(r.Item1 & ": shim 原封不動", File.ReadAllBytes(env.Shim).SequenceEqual(before))
                End If
            End Using
        Next

        ' 讀不到（被別的程式獨占開啟）
        Using env As New EphEnv()
            File.WriteAllBytes(env.Shim, OtherToolShimV2())
            Using lockIt As New FileStream(env.Shim, FileMode.Open, FileAccess.Read, FileShare.None)
                Dim res = env.Run("dry")
                Check("讀不到: exit 2", 2, res.Item1)
                CheckTrue("讀不到: 訊息", res.Item2.Contains("讀不到、是資料夾") AndAlso res.Item2.Contains(env.Shim), res.Item2)
                Check("讀不到: 沒有啟動", New List(Of String), env.Launches)
            End Using
        End Using
        ' 是資料夾
        Using env As New EphEnv()
            Directory.CreateDirectory(env.Shim)
            Dim res = env.Run("dry")
            Check("資料夾: exit 2", 2, res.Item1)
            Check("資料夾: 沒有啟動", New List(Of String), env.Launches)
        End Using
        ' reparse point（junction）
        Using env As New EphEnv()
            Dim target = Path.Combine(env.Tmp, "junction_target")
            Directory.CreateDirectory(target)
            CheckTrue("建立 junction（capbridgeInit.tcl -> 別處）", MakeJunction(env.Shim, target))
            Dim res = env.Run("dry")
            Check("reparse: exit 2", 2, res.Item1)
            CheckTrue("reparse: 訊息", res.Item2.Contains("reparse point") AndAlso res.Item2.Contains("capbridgeInit.tcl"), res.Item2)
            Check("reparse: 沒有啟動", New List(Of String), env.Launches)
            CheckTrue("reparse: junction 還在", (File.GetAttributes(env.Shim) And FileAttributes.ReparsePoint) = FileAttributes.ReparsePoint)
        End Using

        ' 別的工具的 shim，它要載入的 payload 也存在而且屬於本人：照樣當外來的拒絕，不看 payload
        Using env As New EphEnv()
            File.WriteAllBytes(env.Shim, OtherToolShimV2())
            Dim p = otherPayload(env)
            Directory.CreateDirectory(Path.GetDirectoryName(p))
            File.WriteAllText(p, "# fake payload of another tool")
            Dim before = File.ReadAllBytes(env.Shim)
            Dim res = env.Run("dry")
            Check("別的工具的 shim、payload 屬於本人：exit 2", 2, res.Item1)
            CheckTrue("別的工具的 shim、payload 屬於本人：訊息", res.Item2.Contains("不在相容清單上") AndAlso res.Item2.Contains(env.Shim), res.Item2)
            Check("別的工具的 shim、payload 屬於本人：沒有啟動", New List(Of String), env.Launches)
            CheckTrue("別的工具的 shim、payload 屬於本人：shim 原封不動", File.ReadAllBytes(env.Shim).SequenceEqual(before))
        End Using

        ' 分類函式本身：別的工具的 shim 不會被判成 none 或 ours
        Using env As New EphEnv()
            Dim v2 = OtherToolShimV2()
            Dim v2lf = Encoding.ASCII.GetBytes(Encoding.ASCII.GetString(v2).Replace(vbCrLf, vbLf))
            Check("ClassifyShimBytes：別的工具的 shim（v2 形式）是 foreign", "foreign", PageTool.ClassifyShimBytes(v2))
            Check("ClassifyShimBytes：別的工具的 shim（v1 形式、本帳號）是 foreign", "foreign",
                  PageTool.ClassifyShimBytes(OtherToolShimV1(otherPayload(env))))
            Check("ClassifyShimBytes：別的工具的 shim（v2 形式換成 LF）是 foreign", "foreign", PageTool.ClassifyShimBytes(v2lf))
            Check("ClassifyShimBytes：本工具的", "ours", PageTool.ClassifyShimBytes(OurShimBytes(env)))
        End Using
    End Sub

    ' ---- 其他 *.tcl 的擁有者 ----

    Sub Eph_AutoloadOwners()
        Section("[ephemeral] capAutoLoad 裡其他 *.tcl 的擁有者不是本人／Administrators／SYSTEM／TrustedInstaller 就拒絕")
        For Each kv In {Tuple.Create(OtherSid, 2), Tuple.Create(AdminsSid, 0), Tuple.Create("S-1-5-18", 0), Tuple.Create(MeSid, 0)}
            For Each nm In {"other.tcl", "UPPER.TCL", "x.tclx"}
                Using env As New EphEnv()
                    Dim p = Path.Combine(env.Autoload, nm)
                    File.WriteAllText(p, "puts hi")
                    env.Owners(Path.GetFullPath(p)) = kv.Item1
                    Dim res = env.Run("dry")
                    Check(nm & " 擁有者 " & kv.Item1 & "：exit " & kv.Item2.ToString(), kv.Item2, res.Item1)
                    If kv.Item2 = 2 Then
                        CheckTrue(nm & "：訊息寫出檔名與擁有者", res.Item2.Contains(p) AndAlso res.Item2.Contains(OtherSid), res.Item2)
                        Check(nm & "：沒有啟動", New List(Of String), env.Launches)
                        Check(nm & "：沒有寫一次性檔", 0, env.OnceLeft.Length)
                    End If
                End Using
            Next
        Next
        Using env As New EphEnv()
            ' 不是 .tcl 的檔案不看
            Dim p = Path.Combine(env.Autoload, "readme.txt")
            File.WriteAllText(p, "x")
            env.Owners(Path.GetFullPath(p)) = OtherSid
            Check("不是 .tcl：不看擁有者，exit 0", 0, env.Run("dry").Item1)
        End Using
        Using env As New EphEnv()
            ' 讀不到擁有者也拒絕
            Dim p = Path.Combine(env.Autoload, "noowner.tcl")
            File.WriteAllText(p, "x")
            Seams.OwnerSidFn = Function(x) If(Path.GetFileName(x) = "noowner.tcl", Nothing, MeSid)
            Dim res = env.Run("dry")
            Check("讀不到擁有者：exit 2", 2, res.Item1)
            CheckTrue("讀不到擁有者：訊息", res.Item2.Contains("讀不到擁有者"), res.Item2)
        End Using
        Using env As New EphEnv()
            ' 一般使用者可寫 capAutoLoad：警告，不拒絕
            env.Loose = New List(Of String) From {"Users", "Authenticated Users"}
            Dim res = env.Run("dry")
            Check("一般使用者可寫：exit 0", 0, res.Item1)
            CheckTrue("一般使用者可寫：印出警告", res.Item2.Contains("⚠ 警告：capAutoLoad 一般使用者也能寫入（Users、Authenticated Users）"), res.Item2)
            Check("一般使用者可寫：警告只印一次", 1, CountOf(res.Item2, "一般使用者也能寫入"))
        End Using
        ' 真正的實作（不經過替換點）：暫存檔的擁有者是本人；ACL 讀得到；不存在的資料夾回 Nothing
        Dim d = NewTmp("page_tool_vb_eph_acl_")
        Try
            Dim f = Path.Combine(d, "a.tcl")
            File.WriteAllText(f, "x")
            Check("OwnerSid（真的）= CurrentUserSid（真的）", PageTool.CurrentUserSid(), PageTool.OwnerSid(f))
            CheckTrue("LooseWriters（真的）讀得到 ACL", PageTool.LooseWriters(d) IsNot Nothing)
            CheckTrue("LooseWriters（真的）不存在的資料夾回 Nothing", PageTool.LooseWriters(Path.Combine(d, "nope")) Is Nothing)
            Check("OwnerSid（真的）不存在回 Nothing", Nothing, PageTool.OwnerSid(Path.Combine(d, "nope.tcl")))
        Finally
            RmTree(d)
        End Try
    End Sub

    ' ---- listener 與 version ----

    Sub Eph_Listener()
        Section("[ephemeral] listener 必須正好是 127.0.0.1:9925；不是就 exit 2，不送出刪頁指令")
        Dim cases As New Dictionary(Of String, List(Of String)) From {
            {"0.0.0.0", New List(Of String) From {"0.0.0.0:9925"}},
            {"127.0.0.1 加 [::]", New List(Of String) From {"127.0.0.1:9925", "[::]:9925"}},
            {"查不到", New List(Of String)}}
        For Each kv In cases
            Using env As New EphEnv()
                env.Listener = kv.Value
                Dim res = env.Run("commit")
                Check(kv.Key & "：exit 2", 2, res.Item1)
                CheckTrue(kv.Key & "：訊息", res.Item2.Contains("bridge 的 listener 不是只有 127.0.0.1:9925"), res.Item2)
                CheckTrue(kv.Key & "：沒有送出任何 Tcl", env.Scripts.Count = 0, env.Scripts)
                Check(kv.Key & "：沒有留下一次性檔", 0, env.OnceLeft.Length)
                Check(kv.Key & "：沒有留下備份以外的東西（備份照舊）", 1, Backups(env.Dsn).Length)
                Check(kv.Key & "：關閉了這次啟動的那一個 PID", New List(Of Integer) From {env.LaunchedPids(0)}, env.Closes)
                CheckTrue(kv.Key & "：原本的錯誤先印，再印已關閉",
                          res.Item2.IndexOf("bridge 的 listener 不是只有", StringComparison.Ordinal) <
                          res.Item2.IndexOf("已關閉本次啟動的 Capture（PID " & env.LaunchedPids(0).ToString() & "）", StringComparison.Ordinal), res.Item2)
            End Using
        Next
        ' 關不掉：印出 PID，說明 9925 可能還開著，下次執行前要先關掉；結束碼照樣 2
        Using env As New EphEnv()
            env.Listener = New List(Of String) From {"0.0.0.0:9925"}
            env.CloseOk = False
            Dim other = env.AddProc(CaptureExeOf(env.RootA), running:=False)
            Dim res = env.Run("dry")
            Dim pid = env.LaunchedPids(0)
            Check("關不掉：exit 2", 2, res.Item1)
            Check("關不掉：只試著關這次啟動的那一個", New List(Of Integer) From {pid}, env.Closes)
            CheckTrue("關不掉：沒有碰其他 PID", Not env.Closes.Contains(other) AndAlso env.Kills.Count = 0)
            CheckTrue("關不掉：訊息寫出 PID、9925 可能還開著、下次執行前要先關掉",
                      res.Item2.Contains("本次啟動的 Capture（PID " & pid.ToString() & "）沒有關掉，127.0.0.1:9925 可能還開著。下次執行之前，請先關掉這個 Capture。"), res.Item2)
            CheckTrue("關不掉：原本的錯誤先印", res.Item2.IndexOf("bridge 的 listener 不是只有", StringComparison.Ordinal) <
                      res.Item2.IndexOf("沒有關掉", StringComparison.Ordinal), res.Item2)
        End Using
        Dim sample = "  Proto  Local Address          Foreign Address        State           PID" & vbCrLf &
                     "  TCP    127.0.0.1:9925         0.0.0.0:0              LISTENING       4242" & vbCrLf &
                     "  TCP    0.0.0.0:19925          0.0.0.0:0              LISTENING       4242" & vbCrLf &
                     "  TCP    127.0.0.1:9925         127.0.0.1:50000        ESTABLISHED     4242" & vbCrLf &
                     "  TCP    [::]:9925              [::]:0                 LISTENING       4242" & vbCrLf &
                     "  TCP    127.0.0.1:9925         0.0.0.0:0              LISTENING       77" & vbCrLf &
                     "  UDP    0.0.0.0:9925           *:*                                    4242" & vbCrLf
        Check("ParseListenerAddrs：只算這個 PID 的 LISTENING、port 正好是 9925",
              New List(Of String) From {"127.0.0.1:9925", "[::]:9925"}, PageTool.ParseListenerAddrs(sample, 4242, 9925))
        ' 真的 ListenerAddrs 用 System32 的 netstat -ano
        Dim seen As New List(Of String)
        Try
            Seams.RunHelperFn = Function(psi)
                                    seen.Add(psi.FileName & " " & psi.Arguments)
                                    Return sample
                                End Function
            Check("ListenerAddrs：解析 netstat 的輸出", New List(Of String) From {"127.0.0.1:9925", "[::]:9925"}, PageTool.ListenerAddrs(4242))
            Check("ListenerAddrs：System32 的 netstat -ano", New List(Of String) From {Path.Combine(Environment.SystemDirectory, "netstat.exe") & " -ano"}, seen)
        Finally
            Seams.Reset()
        End Try
    End Sub

    Sub Eph_VersionNotV2()
        Section("[ephemeral] 重新 source 自己的 payload 之後 ::ccb::version 不是 v2：中止（exit 2），不送出刪頁指令")
        For Each mode In {"dry", "commit"}
            Using env As New EphEnv()
                env.Version = "capbridge wire protocol v1, port 9925"
                Dim res = env.Run(mode)
                Check(mode & "：exit 2", 2, res.Item1)
                CheckTrue(mode & "：訊息", res.Item2.Contains("不是 wire protocol v2"), res.Item2)
                CheckTrue(mode & "：先重新 source 才問 version", env.SentResource, env.Scripts)
                CheckTrue(mode & "：沒有送出刪頁或掃描", Not env.SentPp, env.Scripts)
                Check(mode & "：沒有留下一次性檔", 0, env.OnceLeft.Length)
                Check(mode & "：關閉了這次啟動的那一個 PID", New List(Of Integer) From {env.LaunchedPids(0)}, env.Closes)
                CheckTrue(mode & "：已關閉的說明接在原本的錯誤後面",
                          res.Item2.IndexOf("不是 wire protocol v2", StringComparison.Ordinal) <
                          res.Item2.IndexOf("已關閉本次啟動的 Capture", StringComparison.Ordinal), res.Item2)
            End Using
        Next
        ' --save 重開（同一個函式）時 version 不是 v2：只關重開的那一個，第一個已經由重開流程關掉
        Using env As New EphEnv()
            env.OnKill = Sub(pid) env.Version = "capbridge wire protocol v1, port 9925"
            Dim res = env.Run("commit")
            Check("重開時 version 不對：exit 2", 2, res.Item1)
            Check("重開時 version 不對：啟動兩次", 2, env.LaunchedPids.Count)
            Check("重開時 version 不對：只關重開的那一個", New List(Of Integer) From {env.LaunchedPids(1)}, env.Closes)
            Check("重開時 version 不對：沒有留下一次性檔", 0, env.OnceLeft.Length)
        End Using
        Using env As New EphEnv()
            ' payload 在 source 之前被換掉（md5 不符）：不 source
            env.OnLaunch = Sub(pid) File.AppendAllText(Path.Combine(env.InstallDir, "capbridge.tcl"), "# tampered")
            Dim res = env.Run("dry")
            Check("payload 被換掉：exit 2", 2, res.Item1)
            CheckTrue("payload 被換掉：訊息", res.Item2.Contains("md5"), res.Item2)
            CheckTrue("payload 被換掉：沒有 source", Not env.SentResource, env.Scripts)
            Check("payload 被換掉：關閉了這次啟動的那一個 PID", New List(Of Integer) From {env.LaunchedPids(0)}, env.Closes)
        End Using
        Using env As New EphEnv()
            ' Ctrl+C（OperationCanceledException）：照舊不關
            env.OnScript = Function(s) If(s = PageTool.OnceProbeScript, CStr(Throws(New OperationCanceledException())), Nothing)
            ExpectThrows(Of OperationCanceledException)("中斷 -> OperationCanceledException",
                                                        Sub() CaptureOut(Sub() PageTool.EnsureCaptureEphemeral("schematic", 5.0, env.RootA)))
            Check("中斷：不關 Capture", New List(Of Integer), env.Closes)
            Check("中斷：沒有留下一次性檔", 0, env.OnceLeft.Length)
        End Using
    End Sub

    ' ---- 殘留清理 ----

    Sub Eph_StaleCleanup()
        Section("[ephemeral] 殘留清理只刪全部條件都符合的檔：檔名、一般檔、擁有者、第二行的使用者、已過期")
        Using env As New EphEnv()
            Dim lad = env.Lad.Replace("\", "/")
            Dim mk = Function(nonce As String, user As String, expires As Long) As String
                         Dim n = "orcad_page_tool_once_" & nonce & ".tcl"
                         Dim p = Path.Combine(env.Autoload, n)
                         File.WriteAllBytes(p, Encoding.ASCII.GetBytes(PageTool.OnceBody(n, user, lad, expires)))
                         Return p
                     End Function
            Dim gone = mk("00000000000000c1", FakeUser, Now0 - 1)
            Dim goneCase = mk("00000000000000c2", FakeUser.ToUpperInvariant(), Now0 - 100)
            Dim notExpired = mk("00000000000000c3", FakeUser, Now0)
            Dim otherUser = mk("00000000000000c4", "TESTDOM\someone", Now0 - 1)
            Dim otherOwner = mk("00000000000000c5", FakeUser, Now0 - 1)
            env.Owners(Path.GetFullPath(otherOwner)) = AdminsSid
            Dim badName = Path.Combine(env.Autoload, "orcad_page_tool_once_00000000000000C6.tcl")
            File.WriteAllBytes(badName, Encoding.ASCII.GetBytes(PageTool.OnceBody(Path.GetFileName(badName), FakeUser, lad, Now0 - 1)))
            Dim wrongInner = Path.Combine(env.Autoload, "orcad_page_tool_once_00000000000000c7.tcl")
            File.WriteAllBytes(wrongInner, Encoding.ASCII.GetBytes(PageTool.OnceBody("orcad_page_tool_once_00000000000000c8.tcl", FakeUser, lad, Now0 - 1)))
            Dim garbage = Path.Combine(env.Autoload, "orcad_page_tool_once_00000000000000c9.tcl")
            File.WriteAllText(garbage, "# not a once file" & vbCrLf & "# expires=1|name=x|user=y|lad=z" & vbCrLf)
            Dim lfOnly = Path.Combine(env.Autoload, "orcad_page_tool_once_00000000000000ca.tcl")
            File.WriteAllBytes(lfOnly, Encoding.ASCII.GetBytes(PageTool.OnceBody(Path.GetFileName(lfOnly), FakeUser, lad, Now0 - 1).Replace(vbCrLf, vbLf)))
            Dim dirLike = Path.Combine(env.Autoload, "orcad_page_tool_once_00000000000000cb.tcl")
            Directory.CreateDirectory(dirLike)
            Dim removed = CaptureOutList(Function() PageTool.CleanStaleOnce(env.Autoload))
            Check("只刪了兩個（過期、本人、使用者相符；使用者比對不分大小寫）",
                  New List(Of String) From {gone, goneCase}, removed)
            For Each kept In {notExpired, otherUser, otherOwner, badName, wrongInner, garbage, lfOnly}
                CheckTrue("留著：" & Path.GetFileName(kept), File.Exists(kept))
            Next
            CheckTrue("留著：同名的資料夾", Directory.Exists(dirLike))
        End Using
        ' 整個流程裡也會清：在啟動之前
        Using env As New EphEnv()
            Dim n = "orcad_page_tool_once_00000000000000d1.tcl"
            Dim p = Path.Combine(env.Autoload, n)
            File.WriteAllBytes(p, Encoding.ASCII.GetBytes(PageTool.OnceBody(n, FakeUser, env.Lad.Replace("\", "/"), Now0 - 1)))
            Dim res = env.Run("dry")
            Check("流程裡清掉：exit 0", 0, res.Item1)
            CheckTrue("流程裡清掉：啟動時它已經不在", env.OnceAtLaunch.Count = 1 AndAlso env.OnceAtLaunch(0).Item1 <> n, env.OnceAtLaunch.Select(Function(x) x.Item1).ToList())
            CheckTrue("流程裡清掉：印出", res.Item2.Contains("清掉過期的一次性檔：" & p), res.Item2)
        End Using
    End Sub

    Private Function CaptureOutList(f As Func(Of List(Of String))) As List(Of String)
        Dim r As List(Of String) = Nothing
        CaptureOut(Sub() r = f())
        Return r
    End Function

    ' ---- 移除舊的常駐 shim ----

    Sub Eph_D2_RemoveOldShim()
        Section("[ephemeral] 只移除與本帳號 shim 逐位元組相同的舊常駐 shim；payload 資料夾保留")
        Using env As New EphEnv()
            File.WriteAllBytes(env.Shim, OurShimBytes(env))
            Directory.CreateDirectory(env.InstallDir)
            File.WriteAllText(Path.Combine(env.InstallDir, "keep.txt"), "x")
            Dim res = env.Run("dry")
            Check("逐位元組相同：exit 0", 0, res.Item1)
            CheckTrue("逐位元組相同：已移除", Not File.Exists(env.Shim))
            CheckTrue("逐位元組相同：印出一行", res.Item2.Contains("已移除這個帳號用本工具裝的常駐 shim（payload 資料夾保留）：" & env.Shim), res.Item2)
            CheckTrue("payload 資料夾保留", File.Exists(Path.Combine(env.InstallDir, "keep.txt")))
        End Using
        For Each vr In {"多一個換行", "CRLF"}
            Using env As New EphEnv()
                Dim b = OurShimBytes(env)
                If vr = "多一個換行" Then
                    b = b.Concat({CByte(10)}).ToArray()
                Else
                    b = New UTF8Encoding(False).GetBytes(New UTF8Encoding(False).GetString(b).Replace(vbLf, vbCrLf))
                End If
                File.WriteAllBytes(env.Shim, b)
                Dim res = env.Run("dry")
                Check(vr & "：exit 2（帶標記但不是本帳號這一版）", 2, res.Item1)
                CheckTrue(vr & "：沒有刪", File.Exists(env.Shim) AndAlso File.ReadAllBytes(env.Shim).SequenceEqual(b))
            End Using
        Next
        Using env As New EphEnv()
            ' 不給 --ephemeral：照舊（1.2.1）的 prune --root 不會移除它
            File.WriteAllBytes(env.Shim, OurShimBytes(env))
            Seams.InstallFn = Nothing
            Dim res = RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--keep-open", "--root", env.RootA)
            Check("不給 --ephemeral：exit 0", 0, res.Item1)
            CheckTrue("不給 --ephemeral：shim 還在", File.Exists(env.Shim))
            Check("不給 --ephemeral：沒有一次性檔", 0, env.OnceAtLaunch.Count)
        End Using
    End Sub

    ' ---- 沒有 --root ----

    Sub Eph_NeedsRoot()
        Section("[ephemeral] 沒有 --root：exit 2；DLL 也拒絕")
        Using env As New EphEnv()
            Dim before = Listing(env.Tmp)
            For Each extra In {New String() {}, New String() {"--commit", "--save"}}
                Dim args As New List(Of String) From {"prune", env.Dsn, "--pattern", KeepPattern, "--ephemeral"}
                args.AddRange(extra)
                Dim res = RunMain(args.ToArray())
                Dim tag = If(extra.Length = 0, "dry", "commit")
                Check(tag & "：exit 2", 2, res.Item1)
                CheckTrue(tag & "：stderr 說明需要 --root", res.Item3.Contains("--ephemeral 需要搭配 --root"), res.Item3)
            Next
            Check("--root 是空字串：exit 2", 2, RunMain("prune", env.Dsn, "--pattern", KeepPattern, "--ephemeral", "--root", "").Item1)
            ExpectThrows(Of BridgeException)("DLL Prune(..., root:=Nothing, ephemeral:=True)",
                                             Sub() PageTool.Prune(env.Dsn, KeepPattern, False, True, "schematic", False, True, False, Nothing, Nothing, Nothing, True))
            ExpectThrows(Of BridgeException)("DLL Scan(..., root:=Nothing, ephemeral:=True)",
                                             Sub() PageTool.Scan(env.Dsn, KeepPattern, True, "cancel", True, Nothing, True))
            Check("沒有寫任何檔", before, Listing(env.Tmp))
            Check("沒有啟動", New List(Of String), env.Launches)
        End Using
    End Sub

    ' ---- 一次性檔要寫入的值 ----

    Sub Eph_Values()
        Section("[ephemeral] 一次性檔要寫入的值不安全（大括號、非 ASCII、|）：exit 2，不寫任何檔")
        For Each u In {"DOM\a{b", "DOM\使用者", "DOM\a|b"}
            Using env As New EphEnv()
                Seams.CurrentUserFn = Function() u
                Dim before = Listing(env.Tmp)
                Dim res = env.Run("dry")
                Check(u & "：exit 2", 2, res.Item1)
                CheckTrue(u & "：訊息", res.Item2.Contains("無法安全寫進 Tcl"), res.Item2)
                Check(u & "：沒有寫任何檔", before, Listing(env.Tmp))
            End Using
        Next
        Using env As New EphEnv()
            Seams.InstallDirOverride = Path.Combine(env.Tmp, "elsewhere", "OrcadPageTool")
            Dim res = env.Run("dry")
            Check("payload 不在 LOCALAPPDATA：exit 2", 2, res.Item1)
            CheckTrue("payload 不在 LOCALAPPDATA：訊息", res.Item2.Contains("不在 %LOCALAPPDATA%\OrcadPageTool"), res.Item2)
        End Using
        Check("OnceValueProblem：合法", Nothing, PageTool.OnceValueProblem("C:/Users/a b/AppData/Local"))
        Check("OnceValueProblem：結尾反斜線", "結尾的反斜線", PageTool.OnceValueProblem("DOM\"))
    End Sub

    ' ---- CLI 與簽章 ----

    Sub Eph_CliSurface()
        Section("[ephemeral] CLI：prune 有 --ephemeral；不給時參數照 1.2.1 傳遞；新的多載")
        Dim h = RunMain("prune", "--help")
        CheckTrue("prune --help 列出 --ephemeral", h.Item2.Contains("--ephemeral"), h.Item2)
        Dim d = NewTmp("page_tool_vb_eph_cli_")
        Try
            Dim dsn = MakeDsn(d, "c.DSN")
            Dim seen As New List(Of String)
            Seams.PruneFn = Function(a)
                                seen.Add(If(a.Root, "<Nothing>") & "|" & a.Ephemeral.ToString())
                                Return New PruneReport()
                            End Function
            RunMain("prune", dsn, "--pattern", KeepPattern, "--commit")
            RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--root", "X:\r")
            RunMain("prune", dsn, "--pattern", KeepPattern, "--commit", "--root", "X:\r", "--ephemeral")
            Check("PruneArgs.Root|Ephemeral", New List(Of String) From {"<Nothing>|False", "X:\r|False", "X:\r|True"}, seen)
        Finally
            Seams.Reset()
            RmTree(d)
        End Try
        Dim t = GetType(PageTool)
        Dim s = GetType(String), b = GetType(Boolean)
        CheckTrue("新的多載 Prune(..., root, ephemeral)",
                  t.GetMethod("Prune", Reflection.BindingFlags.Public Or Reflection.BindingFlags.Static, Nothing, {s, s, b, b, s, b, b, b, s, s, s, b}, Nothing) IsNot Nothing)
        CheckTrue("新的多載 Scan(..., root, ephemeral)",
                  t.GetMethod("Scan", Reflection.BindingFlags.Public Or Reflection.BindingFlags.Static, Nothing, {s, s, b, s, b, s, b}, Nothing) IsNot Nothing)
    End Sub

    Sub Eph_D2_CannotRemove()
        Section("[ephemeral] 舊的常駐 shim 刪不掉：照常執行，警告寫明後果與移除方法")
        Using env As New EphEnv()
            File.WriteAllBytes(env.Shim, OurShimBytes(env))
            Using held As New FileStream(env.Shim, FileMode.Open, FileAccess.Read, FileShare.Read)
                Dim res = env.Run("dry")
                Check("刪不掉：exit 0（行為不變）", 0, res.Item1)
                CheckTrue("刪不掉：shim 還在", File.Exists(env.Shim))
                CheckTrue("刪不掉：說明 shim 會留著", res.Item2.Contains("這個帳號用本工具裝的常駐 shim 刪不掉，它會留在原處：" & env.Shim), res.Item2)
                CheckTrue("刪不掉：說明之後每次啟動仍會開 9925", res.Item2.Contains("之後每次啟動這套 Capture，仍會開 127.0.0.1:9925"), res.Item2)
                CheckTrue("刪不掉：說明移除方法", res.Item2.Contains("orcad_page_tool.exe uninstall --root """ & env.RootA & """") AndAlso
                          res.Item2.Contains("請系統管理員刪除這個檔案"), res.Item2)
            End Using
        End Using
    End Sub

    ' ---- CloseLaunched 握住 handle，只看 handle 判斷結束，執行檔不符或讀不到就不送關閉 ----

    Sub Eph_CloseLaunchedRealHandle()
        Section("[ephemeral] CloseLaunched：握住 handle；執行檔不符或讀不到不送關閉；只看 handle 判斷結束")
        Dim root = "C:\FakeCadence\SPB_X"
        Dim rootExe = Path.Combine(root, "tools", "bin", "Capture.exe")
        Dim helpers As New List(Of String)
        Dim closes As New List(Of Integer)
        Dim reset = Sub()
                        Seams.Reset()
                        helpers.Clear()
                        closes.Clear()
                        Seams.RunHelperFn = Function(psi)
                                                helpers.Add(psi.FileName & " " & psi.Arguments)
                                                Return ""
                                            End Function
                    End Sub
        ' 1. 列不出行程（列舉失敗時 RealCaptureCandidates 回空清單）：CloseCapture 認不出行程，什麼都不送 -> 沒關掉
        Dim p = StartLongLived()
        Try
            reset()
            Seams.HeldImageFn = Function(pid, img) rootExe
            Seams.CaptureCandidatesFn = Function() New List(Of CaptureCandidate)
            Dim note = CaptureOutNote(Function() PageTool.CloseLaunchedNote(p.Id, Nothing, root))
            CheckTrue("列不出行程：印「沒有關掉」", note.Contains("（PID " & p.Id.ToString() & "）沒有關掉，127.0.0.1:9925 可能還開著"), note)
            Check("列不出行程：沒有送出 taskkill", New List(Of String), helpers)
            CheckTrue("列不出行程：行程確實還活著", Not p.HasExited)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 2. 執行檔不是 root\tools\bin\Capture.exe：不送任何關閉
        p = StartLongLived()
        Try
            reset()
            Seams.EphCloseCaptureFn = Function(pid, pl)
                                          closes.Add(pid)
                                          Return True
                                      End Function
            Dim note = CaptureOutNote(Function() PageTool.CloseLaunchedNote(p.Id, Nothing, root))
            Check("執行檔不符：沒有呼叫 CloseCapture", New List(Of Integer), closes)
            Check("執行檔不符：沒有送出 taskkill", New List(Of String), helpers)
            CheckTrue("執行檔不符：印「沒有關掉」", note.Contains("沒有關掉"), note)
            CheckTrue("執行檔不符：行程沒被動到", Not p.HasExited)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 3. 正常：執行檔相符（不分大小寫）、真的 CloseCapture 送出 taskkill、行程真的結束 -> 已關閉
        p = StartLongLived()
        Try
            reset()
            Dim pid0 = p.Id
            Seams.HeldImageFn = Function(pid, img) rootExe.ToUpperInvariant()
            Seams.CapturePidsFn = Function() If(p.HasExited, New List(Of Integer), New List(Of Integer) From {pid0})
            Seams.RunHelperFn = Function(psi)
                                    helpers.Add(Path.GetFileName(psi.FileName) & " " & psi.Arguments)
                                    p.Kill()
                                    p.WaitForExit(Patience)
                                    Return ""
                                End Function
            Dim note = CaptureOutNote(Function() PageTool.CloseLaunchedNote(pid0, Nothing, root & "\"))
            Check("正常：印「已關閉」", "已關閉本次啟動的 Capture（PID " & pid0.ToString() & "）。", note)
            Check("正常：只對這一個 PID 送一次溫和的 taskkill（不含 /F 與 /T）", New List(Of String) From {"taskkill.exe /PID " & pid0.ToString()}, helpers)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 4. CloseCapture 回 True，但握住的 handle 說還在跑 -> 沒關掉
        p = StartLongLived()
        Try
            reset()
            Seams.HeldImageFn = Function(pid, img) rootExe
            Seams.EphCloseCaptureFn = Function(pid, pl)
                                          closes.Add(pid)
                                          Return True
                                      End Function
            Check("handle 說還在跑：算沒關掉", False, PageTool.CloseLaunched(p.Id, Nothing, root))
            Check("handle 說還在跑：只對這一個 PID 呼叫 CloseCapture", New List(Of Integer) From {p.Id}, closes)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 5. 已經結束：算關掉，不呼叫 CloseCapture
        p = StartLongLived()
        Try
            reset()
            p.Kill()
            p.WaitForExit(Patience)
            Seams.EphCloseCaptureFn = Function(pid, pl)
                                          closes.Add(pid)
                                          Return True
                                      End Function
            Check("已經結束：算關掉", True, PageTool.CloseLaunched(p.Id, Nothing, root))
            Check("已經結束：沒有呼叫 CloseCapture", New List(Of Integer), closes)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 6. 讀不到執行檔路徑、行程還在跑 -> 沒關掉、不送關閉
        p = StartLongLived()
        Try
            reset()
            Seams.HeldImageFn = Function(pid, img) ""
            Seams.EphCloseCaptureFn = Function(pid, pl)
                                          closes.Add(pid)
                                          Return True
                                      End Function
            Check("讀不到執行檔、還在跑：算沒關掉", False, PageTool.CloseLaunched(p.Id, Nothing, root))
            Check("讀不到執行檔、還在跑：沒有呼叫 CloseCapture", New List(Of Integer), closes)
            CheckTrue("讀不到執行檔、還在跑：行程沒被動到", Not p.HasExited)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 7. 讀執行檔路徑的那一刻剛好結束（讀不到）-> 再看一次 handle，算關掉
        p = StartLongLived()
        Try
            reset()
            Dim pp = p
            Seams.HeldImageFn = Function(pid, img)
                                    pp.Kill()
                                    pp.WaitForExit(Patience)
                                    Return ""
                                End Function
            Seams.EphCloseCaptureFn = Function(pid, pl)
                                          closes.Add(pid)
                                          Return True
                                      End Function
            Check("讀不到執行檔、已經結束：算關掉", True, PageTool.CloseLaunched(p.Id, Nothing, root))
            Check("讀不到執行檔、已經結束：沒有呼叫 CloseCapture", New List(Of Integer), closes)
        Finally
            Seams.Reset()
            KillQuietly(p)
        End Try
        ' 8. 查詢 handle 失敗（WAIT_FAILED）不是結束的證據：三個判斷點各自從那一刻開始失敗，行程都還活著 -> 沒關掉
        For Each point In {"一開始", "讀不到執行檔之後", "送出關閉之後"}
            p = StartLongLived()
            Try
                reset()
                Dim at = point
                Dim failing = (at = "一開始")
                Seams.WaitResultFn = Function(pid, r) If(failing, UInteger.MaxValue, r)
                Seams.HeldImageFn = Function(pid, img)
                                        If at <> "讀不到執行檔之後" Then Return rootExe
                                        failing = True
                                        Return ""
                                    End Function
                Seams.EphCloseCaptureFn = Function(pid, pl)
                                              closes.Add(pid)
                                              failing = True
                                              Return True
                                          End Function
                Check("handle 查詢失敗（" & at & "）：算沒關掉", False, PageTool.CloseLaunched(p.Id, Nothing, root))
                Check("handle 查詢失敗（" & at & "）：呼叫 CloseCapture 的次數", If(at = "讀不到執行檔之後", 0, 1), closes.Count)
                CheckTrue("handle 查詢失敗（" & at & "）：行程確實還活著", Not p.HasExited)
            Finally
                Seams.Reset()
                KillQuietly(p)
            End Try
        Next
    End Sub

    Private Function CaptureOutNote(f As Func(Of String)) As String
        Dim r As String = Nothing
        CaptureOut(Sub() r = f())
        Return r
    End Function

    ' ---- LOCALAPPDATA 結尾的 \ 或 / ----

    Sub Eph_LadTrailingSeparator()
        Section("[ephemeral] LOCALAPPDATA 以 \ 或 / 結尾：exit 2，不寫任何檔")
        For Each sep In {"\", "/"}
            Using env As New EphEnv()
                Seams.LocalAppDataOverride = env.Lad & sep
                Dim before = Listing(env.Tmp)
                Dim res = env.Run("dry")
                Check("結尾 " & sep & "：exit 2", 2, res.Item1)
                CheckTrue("結尾 " & sep & "：訊息（原始值）",
                          res.Item2.Contains("一次性檔要寫入的 LOCALAPPDATA 含有無法安全寫進 Tcl 的字元") AndAlso
                          res.Item2.Contains("拒絕執行：" & env.Lad & sep), res.Item2)
                Check("結尾 " & sep & "：沒有寫任何檔", before, Listing(env.Tmp))
                Check("結尾 " & sep & "：沒有啟動", New List(Of String), env.Launches)
            End Using
        Next
    End Sub

    Public Sub RunAll()
        Dim tests As New List(Of Action) From {
            AddressOf Eph_OnceBodyBytes, AddressOf Eph_Lifecycle, AddressOf Eph_F8_FinalPath, AddressOf Eph_AttachRefused,
            AddressOf Eph_NoInstallNew, AddressOf Eph_ShimTable, AddressOf Eph_AutoloadOwners, AddressOf Eph_Listener,
            AddressOf Eph_VersionNotV2, AddressOf Eph_StaleCleanup, AddressOf Eph_D2_RemoveOldShim, AddressOf Eph_NeedsRoot,
            AddressOf Eph_Values, AddressOf Eph_CliSurface, AddressOf Eph_WriteFailuresCleanUp, AddressOf Eph_D2_CannotRemove,
            AddressOf Eph_CloseLaunchedRealHandle, AddressOf Eph_LadTrailingSeparator}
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
