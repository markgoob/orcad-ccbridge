Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text
Imports OrcadPageTool
Imports OrcadPageToolCli

''' <summary>
''' install／uninstall 全部離線、全部隔離：假的 Cadence 樹與假的 INSTALL_DIR 都在測試暫存資料夾裡，
''' 不碰真實的 C:\Cadence 與 %LOCALAPPDATA%\OrcadPageTool。另含內嵌 payload 與路徑大括號、junction 的測試。
''' </summary>
Public Module InstallTests

    Private Class Sandbox
        Implements IDisposable
        Public ReadOnly Tmp As String
        Public ReadOnly Cadence As String
        Public ReadOnly InstallDir As String

        Public Sub New(Optional installDirName As String = "OrcadPageTool")
            Tmp = NewTmp("page_tool_vb_install_")
            Cadence = Path.Combine(Tmp, "Cadence")
            Directory.CreateDirectory(Cadence)
            InstallDir = Path.Combine(Tmp, "LocalAppData", installDirName)
            Seams.InstallDirOverride = InstallDir
            Seams.InstallPatterns = {Path.Combine(Cadence, "*")}
            Seams.CapturePidsFn = Function() New List(Of Integer)
            ' install 的驗證看的是沒有篩選的候選清單：跟著 CapturePidsFn 走，不列真的行程
            Seams.CaptureCandidatesFn = Function() Seams.CapturePidsFn().
                Select(Function(q) New CaptureCandidate(q, PageTool.OwnSessionId, "C:\X\tools\bin\Capture.exe")).ToList()
            ' 安裝後的「重開驗證」與任何行程動作一律不准真的做
            Seams.KillCaptureFn = Function(pid, t)
                                      Throw New TripwireException("kill_capture 不該被呼叫")
                                  End Function
            Seams.EnsureCaptureFn = Function(pt, w, r, e)
                                        Throw New TripwireException("ensure_capture 不該被呼叫")
                                    End Function
            Seams.LaunchHook = Sub(exe) Throw New TripwireException("launch 不該被呼叫")
            Seams.ConnectFn = Function(h, p, t)
                                  Throw New TripwireException("connect 不該被呼叫")
                              End Function
        End Sub

        Public Function Root(name As String, Optional shim As String = Nothing) As String
            Return MakeInstall(Path.Combine(Cadence, name), shim:=shim, autoload:=True)
        End Function

        Public Sub Dispose() Implements IDisposable.Dispose
            Seams.Reset()
            RmTree(Tmp)
        End Sub
    End Class

    Private Function RepoPayload() As Byte()
        Return File.ReadAllBytes(Path.Combine(RepoRoot, "capbridge.tcl"))
    End Function

    Private Function ShimPath(root As String) As String
        Return Path.Combine(root, PageTool.ShimRel)
    End Function

    Sub TestFreshInstall()
        Section("[install] 全新安裝：payload 取自內嵌資源、shim 內容與 Python 相同、讀回為 ours")
        Using sb As New Sandbox()
            Dim root = sb.Root("SPB_A")
            Dim got = PageTool.Install(root, quiet:=True)
            Check("回傳安裝到的 root", root, got)
            Dim installed = Path.Combine(sb.InstallDir, "capbridge.tcl")
            CheckTrue("payload 寫在注入的 INSTALL_DIR", File.Exists(installed))
            CheckTrue("[payload] 寫出的 payload 位元組 = repo 根目錄的 capbridge.tcl", File.Exists(installed) AndAlso RepoPayload().SequenceEqual(File.ReadAllBytes(installed)))
            CheckTrue("[payload] 內嵌資源 = repo 根目錄的 capbridge.tcl", RepoPayload().SequenceEqual(PageTool.PayloadBytes()))
            Dim want = New UTF8Encoding(False).GetBytes(PageTool.ShimBody(installed))
            CheckTrue("shim 位元組 = ShimBody（UTF-8、LF、無 BOM）", File.ReadAllBytes(ShimPath(root)).SequenceEqual(want))
            CheckTrue("shim 內容含正斜線的 payload 路徑", File.ReadAllText(ShimPath(root)).Contains("source {" & installed.Replace("\", "/") & "}"))
            Dim inst = PageTool.FindInstalls()
            Check("FindInstalls 看到一套、判為 ours", "ours", If(inst.Count = 1, inst(0).ShimState, "count=" & inst.Count.ToString()))
            ' 自動探索（不給 root）挑唯一的候選
            Dim out = CaptureOut(Sub() PageTool.Install())
            CheckTrue("不給 root 時挑唯一的候選並說明", out.Contains("目標安裝：" & root) AndAlso out.Contains("這是唯一的候選安裝"), out)
        End Using
    End Sub

    Sub TestForeignRejected()
        Section("[install] 別人的 capbridgeInit.tcl：沒有 --force 就拒絕，而且什麼都不寫")
        Using sb As New Sandbox()
            Dim root = sb.Root("SPB_F", shim:="foreign")
            Dim before = File.ReadAllBytes(ShimPath(root))
            Dim e = ExpectThrows(Of BridgeException)("foreign shim -> BridgeException", Sub() PageTool.Install(root, quiet:=True))
            If e IsNot Nothing Then CheckTrue("訊息說明加 --force", e.Message.Contains("--force"), e.Message)
            CheckTrue("別人的 shim 原封不動", before.SequenceEqual(File.ReadAllBytes(ShimPath(root))))
            CheckTrue("INSTALL_DIR 沒有被建立", Not Directory.Exists(sb.InstallDir))
        End Using
    End Sub

    Sub TestForceBacksUp()
        Section("[install] --force：別人的 shim 改名備份（不刪除），再寫入本工具的 shim")
        Using sb As New Sandbox()
            Dim root = sb.Root("SPB_F", shim:="foreign")
            Dim before = File.ReadAllBytes(ShimPath(root))
            Dim out = CaptureOut(Sub() PageTool.Install(root, force:=True))
            Dim baks = Directory.GetFiles(Path.GetDirectoryName(ShimPath(root)), "capbridgeInit.tcl.bak_*")
            Check("有一份備份", 1, baks.Length)
            If baks.Length = 1 Then CheckTrue("備份內容 = 原本別人的 shim", before.SequenceEqual(File.ReadAllBytes(baks(0))))
            CheckTrue("印出備份路徑", out.Contains("既有的 shim 已改名備份 -> "), out)
            CheckTrue("新的 shim 是 ours", File.ReadAllText(ShimPath(root)).Contains(PageTool.ShimMarker))
        End Using
    End Sub

    Sub TestUninstallOnlyOurs()
        Section("[uninstall] 只刪本工具的 shim；沒有 ours 了才刪 payload")
        Using sb As New Sandbox()
            Dim a = sb.Root("SPB_A")
            Dim b = sb.Root("SPB_B", shim:="foreign")
            PageTool.Install(a, quiet:=True)
            Dim foreignBefore = File.ReadAllBytes(ShimPath(b))
            Dim removed As List(Of String) = Nothing
            CaptureOut(Sub() removed = PageTool.Uninstall())
            CheckTrue("ours 的 shim 已刪", Not File.Exists(ShimPath(a)))
            CheckTrue("別人的 shim 原封不動", File.Exists(ShimPath(b)) AndAlso foreignBefore.SequenceEqual(File.ReadAllBytes(ShimPath(b))))
            CheckTrue("payload 資料夾已刪", Not Directory.Exists(sb.InstallDir))
            Check("回傳移除清單", New List(Of String) From {ShimPath(a), sb.InstallDir}, removed)
        End Using
    End Sub

    Sub TestUninstallSharedPayloadKept()
        Section("[uninstall --root] 另一套還裝著時保留共用的 payload")
        Using sb As New Sandbox()
            Dim a = sb.Root("SPB_A")
            Dim b = sb.Root("SPB_B")
            PageTool.Install(a, quiet:=True)
            PageTool.Install(b, quiet:=True)
            Dim res = RunMain("uninstall", "--root", a)
            Check("exit 0", 0, res.Item1)
            CheckTrue("A 的 shim 已刪", Not File.Exists(ShimPath(a)))
            CheckTrue("B 的 shim 還在", File.Exists(ShimPath(b)))
            CheckTrue("payload 保留", File.Exists(Path.Combine(sb.InstallDir, "capbridge.tcl")))
            CheckTrue("說明保留原因", res.Item2.Contains("保留共用的 payload") AndAlso res.Item2.Contains(b), res.Item2)
            res = RunMain("uninstall")
            CheckTrue("再全部移除：payload 才刪", Not Directory.Exists(sb.InstallDir))
            CheckTrue("印出已移除", res.Item2.Contains("已移除："), res.Item2)
            res = RunMain("uninstall")
            CheckTrue("沒有東西可移除時的說明", res.Item2.Contains("沒有找到本工具安裝的東西"), res.Item2)
        End Using
    End Sub

    Sub TestInstallOnce()
        Section("[install --once] 只印指令、不寫任何檔案；只看 DLL 同資料夾那一份")
        Using sb As New Sandbox()
            Dim root = sb.Root("SPB_A")
            Dim before = Listing(sb.Tmp)
            Dim res = RunMain("install", "--once")
            Dim beside = Path.Combine(Path.GetDirectoryName(GetType(PageTool).Assembly.Location), "capbridge.tcl")
            Check("exit 0", 0, res.Item1)
            CheckTrue("印出 DLL 旁邊那一份的 source 指令", res.Item2.Contains("    source {" & beside.Replace("\", "/") & "}"), res.Item2)
            Check("沒有寫入任何檔案", before, Listing(sb.Tmp))

            ' DLL 旁邊沒有：即使目前資料夾與上層都有 capbridge.tcl，也不往外找
            Dim emptyDir = Path.Combine(sb.Tmp, "dll_dir")
            Directory.CreateDirectory(emptyDir)
            Dim cwdDir = Path.Combine(sb.Tmp, "cwd", "sub")
            Directory.CreateDirectory(cwdDir)
            File.WriteAllText(Path.Combine(cwdDir, "capbridge.tcl"), "planted")
            File.WriteAllText(Path.Combine(sb.Tmp, "capbridge.tcl"), "planted")
            Seams.AssemblyDirOverride = emptyDir
            Dim oldCwd = Directory.GetCurrentDirectory()
            Directory.SetCurrentDirectory(cwdDir)
            Try
                res = RunMain("install", "--once")
            Finally
                Directory.SetCurrentDirectory(oldCwd)
                Seams.AssemblyDirOverride = Nothing
            End Try
            Check("DLL 旁邊沒有 -> exit 2", 2, res.Item1)
            CheckTrue("說明找不到 DLL 旁邊那一份", res.Item2.Contains("找不到 " & Path.Combine(emptyDir, "capbridge.tcl")), res.Item2)
            CheckTrue("沒有印出任何 source 指令", Not res.Item2.Contains("source {"), res.Item2)
        End Using
    End Sub

    Sub TestCliInstallFlow()
        Section("[install CLI] 安裝後的重開驗證以注入點取代，斷言被呼叫的參數")
        Dim live = StartLongLived()          ' 當成執行中的 Capture：驗證前會握住它的 handle
        Try
            Using sb As New Sandbox()
                Dim root = sb.Root("SPB_A")
                Dim rootExe = Path.Combine(root, "tools", "bin", "Capture.exe")
                Dim ensureCalls As New List(Of String)
                Dim killCalls As New List(Of Integer)
                Dim closeCalls As New List(Of Integer)
                Seams.EnsureCaptureFn = Function(pt, w, r, e)
                                            ensureCalls.Add(pt & "|" & If(r, "None") & "|" & If(e, "None"))
                                            Return New CaptureSession(4321, New DialogPilot(ProcessRef.Open(0), pt, 1.0))
                                        End Function
                Seams.ProcessExeFn = Function(q) If(q = 4321, rootExe, "")
                Seams.HeldImageFn = Function(pid, img) rootExe
                Seams.KillCaptureFn = Function(pid, t)
                                          killCalls.Add(pid)
                                          Return True
                                      End Function
                Seams.CloseCaptureFn = Function(pid, pl, t)
                                           closeCalls.Add(pid)
                                           Return True
                                       End Function

                Seams.BridgePidFn = Function() 4321          ' 安裝驗證要確認 bridge 屬於啟動的那一個

                ' 沒有 Capture 在跑：直接 EnsureCapture，不關任何東西
                Dim res = RunMain("install", "--yes", "--root", root)
                Check("exit 0", 0, res.Item1)
                CheckTrue("印出 port 對這台機器所有帳號開放的說明", res.Item2.Contains("這台機器上的任何帳號、任何程式都連得到") AndAlso res.Item2.Contains("install --once"), res.Item2)
                Check("EnsureCapture 被呼叫一次（schematic、帶這次安裝的 root）", New List(Of String) From {"schematic|" & root & "|None"}, ensureCalls)
                Check("KillCapture 沒被呼叫", New List(Of Integer), killCalls)
                Check("CloseCapture 沒被呼叫", New List(Of Integer), closeCalls)
                CheckTrue("印出安裝完成", res.Item2.Contains("Capture PID 4321") AndAlso res.Item2.Contains("安裝完成"), res.Item2)
                CheckTrue("shim 已寫入", File.Exists(ShimPath(root)))

                ' 只有一個 Capture 在跑，而且是這次安裝的 root：--yes 直接溫和關閉再重開
                ensureCalls.Clear()
                Dim lp = live.Id
                Seams.CapturePidsFn = Function() New List(Of Integer) From {lp}
                Seams.BridgePidFn = Function() If(closeCalls.Count = 0, lp, 4321)
                res = RunMain("install", "--yes", "--root", root, "--project-type", "cancel")
                Check("exit 0（有 Capture 在跑）", 0, res.Item1)
                Check("CloseCapture（執行中的那一個）", New List(Of Integer) From {lp}, closeCalls)
                Check("KillCapture 沒被呼叫（有 Capture 在跑）", New List(Of Integer), killCalls)
                Check("EnsureCapture(cancel)", New List(Of String) From {"cancel|" & root & "|None"}, ensureCalls)
                CheckTrue("重開之後 bridge 屬於新的那一個：印出安裝完成", res.Item2.Contains("安裝完成"), res.Item2)

                ' 重開之後接上的不是這次安裝的 root：不說安裝完成
                ensureCalls.Clear()
                closeCalls.Clear()
                Seams.CapturePidsFn = Function() New List(Of Integer)
                Seams.ProcessExeFn = Function(pid) "C:\Other\tools\bin\Capture.exe"
                res = RunMain("install", "--yes", "--root", root)
                Check("接上的不是這一套：exit 0（已安裝）", 0, res.Item1)
                CheckTrue("接上的不是這一套：不說安裝完成", Not res.Item2.Contains("安裝完成") AndAlso res.Item2.Contains("再用 check 驗證"), res.Item2)

                ' 兩個 Capture：不管 bridge 認得哪一個，都不動它們
                closeCalls.Clear()
                ensureCalls.Clear()
                Seams.CapturePidsFn = Function() New List(Of Integer) From {1, 2}
                Seams.BridgePidFn = Function() 0
                res = RunMain("install", "--yes", "--root", root)
                Check("exit 0（兩個 Capture）", 0, res.Item1)
                CheckTrue("說明有多個 Capture，不做驗證", res.Item2.Contains("有 2 個 Capture 在執行（PID [1, 2]），不做驗證"), res.Item2)
                Check("兩個 Capture：沒有 kill", New List(Of Integer), killCalls)
                Check("兩個 Capture：沒有 close", New List(Of Integer), closeCalls)
                Check("兩個 Capture：沒有 EnsureCapture", New List(Of String), ensureCalls)

                ' 沒有 --yes，回答 no：取消、回 1、不寫任何檔案
                Using sb2 As New Sandbox()
                    Dim root2 = sb2.Root("SPB_C")
                    Seams.ReadLineFn = Function() "no"
                    Dim before = Listing(sb2.Tmp)
                    res = RunMain("install", "--root", root2)
                    Check("回答 no -> exit 1", 1, res.Item1)
                    CheckTrue("印出取消", res.Item2.Contains("取消。"), res.Item2)
                    Check("回答 no 沒有寫入任何檔案", before, Listing(sb2.Tmp))
                End Using
            End Using
        Finally
            Seams.Reset()
            KillQuietly(live)
        End Try
    End Sub

    ' ---- 路徑大括號與 junction ----

    Sub Install_PayloadPathWithBrace_WritesNothing()
        Section("[install／uninstall] Install_PayloadPathWithBrace_WritesNothing")
        Using sb As New Sandbox()
            Dim root = sb.Root("SPB_A")
            Dim braced = Path.Combine(sb.Tmp, "we{ird}", "OrcadPageTool")
            Seams.InstallDirOverride = braced
            Dim before = Listing(sb.Tmp)
            Dim e = ExpectThrows(Of BridgeException)("payload 路徑含大括號 -> BridgeException", Sub() PageTool.Install(root, quiet:=True))
            If e IsNot Nothing Then CheckTrue("訊息說明大括號", e.Message.Contains("大括號"), e.Message)
            CheckTrue("shim 不存在", Not File.Exists(ShimPath(root)))
            CheckTrue("payload 不存在", Not File.Exists(Path.Combine(braced, "capbridge.tcl")))
            CheckTrue("INSTALL_DIR 沒有被建立", Not Directory.Exists(braced))
            Check("整個暫存樹沒有任何新增", before, Listing(sb.Tmp))
        End Using
    End Sub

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

    Private Function Snapshot(dir As String) As List(Of String)
        Return Directory.GetFiles(dir, "*", SearchOption.AllDirectories).OrderBy(Function(x) x, StringComparer.Ordinal).
            Select(Function(f) f.Substring(dir.Length) & "=" & Md5(f)).ToList()
    End Function

    Private Function MakeVictim(dir As String) As String
        Directory.CreateDirectory(Path.Combine(dir, "sub"))
        File.WriteAllText(Path.Combine(dir, "important.txt"), "do not delete")
        File.WriteAllText(Path.Combine(dir, "sub", "nested.txt"), "do not delete either")
        Return dir
    End Function

    Sub Uninstall_InstallDirContainsJunction_TargetUntouched()
        Section("[install／uninstall] Uninstall_InstallDirContainsJunction_TargetUntouched")
        Using sb As New Sandbox()
            Dim victim = MakeVictim(Path.Combine(sb.Tmp, "victim"))
            Dim before = Snapshot(victim)
            Directory.CreateDirectory(sb.InstallDir)
            File.WriteAllText(Path.Combine(sb.InstallDir, "capbridge.tcl"), "payload")
            Dim ok = MakeJunction(Path.Combine(sb.InstallDir, "link"), victim)
            CheckTrue("建立 junction（INSTALL_DIR\link -> victim）", ok)
            CaptureOut(Sub() PageTool.Uninstall())
            Check("受害資料夾內容逐檔不變", before, Snapshot(victim))
            CheckTrue("INSTALL_DIR 已刪", Not Directory.Exists(sb.InstallDir))
        End Using
    End Sub

    Sub Uninstall_InstallDirIsJunction_TargetUntouched()
        Section("[install／uninstall] Uninstall_InstallDirIsJunction_TargetUntouched")
        Using sb As New Sandbox()
            Dim victim = MakeVictim(Path.Combine(sb.Tmp, "victim"))
            Dim before = Snapshot(victim)
            Directory.CreateDirectory(Path.GetDirectoryName(sb.InstallDir))
            Dim ok = MakeJunction(sb.InstallDir, victim)
            CheckTrue("建立 junction（INSTALL_DIR -> victim）", ok)
            CaptureOut(Sub() PageTool.Uninstall())
            Check("受害資料夾內容逐檔不變", before, Snapshot(victim))
            CheckTrue("junction 本身已移除", Not Directory.Exists(sb.InstallDir) AndAlso Not File.Exists(sb.InstallDir))
        End Using
    End Sub

    ' ---- uninstall 的 --root 與 payload（與 mock/page_tool_root_test.py 的 test_uninstall_refuses_bad_root 對應）----

    Sub TestUninstallRefusesBadRoot()
        Section("[uninstall] --root 空白或不是有效的路徑：刪任何東西之前拒絕（結束碼 2）")
        For Each bad In {"", "   ", "a|b", "C:\Cadence\SPB_17.2""", "C:\a:b", "C:\a" & ChrW(1) & "b", "C:\a?b", "C:\a*b",
                         ":bad", "1:\bad", ChrW(&HFF23) & ":\bad", "\\?\C:\bad:name", "\\?\C:\a?b"}
            Using sb As New Sandbox()
                Dim a = sb.Root("SPB_A")
                Dim b = sb.Root("SPB_B")
                PageTool.Install(a, quiet:=True)
                PageTool.Install(b, quiet:=True)
                Dim before = Listing(sb.Tmp)
                Dim tag = "--root " & Py.Repr(bad)
                Dim res = RunMain("uninstall", "--root", bad)
                Check(tag & "：結束碼 2", 2, res.Item1)
                Check(tag & "：兩套的 shim 與 payload 都還在", before, Listing(sb.Tmp))
                CheckTrue(tag & "：說明沒有移除任何東西", res.Item2.Contains("沒有移除任何東西") AndAlso Not res.Item2.Contains("已移除："), res.Item2)
            End Using
        Next
        ' 只有 payload、一個 shim 都沒有的時候，無效的路徑也不能把 payload 刪掉
        Using sb As New Sandbox()
            Directory.CreateDirectory(sb.InstallDir)
            File.WriteAllText(Path.Combine(sb.InstallDir, "x"), "")
            For Each bad In {"", "a|b"}
                Dim arg = bad
                ExpectThrows(Of BridgeException)("Uninstall(" & Py.Repr(bad) & ")：拋 BridgeException",
                                                 Sub() CaptureOut(Sub() PageTool.Uninstall(arg)))
                CheckTrue("Uninstall(" & Py.Repr(bad) & ")：payload 還在", File.Exists(Path.Combine(sb.InstallDir, "x")))
            Next
        End Using
    End Sub

    Sub TestUninstallDeviceRootAllowed()
        Section("[uninstall] 合法的 \\?\C:\… 照舊放行，移除那一套的 shim")
        Using sb As New Sandbox()
            Dim a = sb.Root("SPB_A")
            PageTool.Install(a, quiet:=True)
            Dim res = RunMain("uninstall", "--root", "\\?\" & a)
            Check("結束碼 0", 0, res.Item1)
            CheckTrue("shim 已移除", Not File.Exists(ShimPath(a)), res.Item2)
        End Using
    End Sub

    Sub TestUninstallNothingComplete()
        Section("[uninstall] 沒有完整移除任何項目：結尾的說明和前面的原因對得上")
        Using sb As New Sandbox()                    ' 一個 shim 都沒有，payload 只刪掉一部分
            Directory.CreateDirectory(sb.InstallDir)
            File.WriteAllText(Path.Combine(sb.InstallDir, "capbridge.tcl"), "x")
            File.WriteAllText(Path.Combine(sb.InstallDir, "extra.txt"), "x")
            Dim res As Tuple(Of Integer, String, String)
            Using held = New FileStream(Path.Combine(sb.InstallDir, "capbridge.tcl"), FileMode.Open, FileAccess.Read, FileShare.None)
                res = RunMain("uninstall")
            End Using
            Check("payload 只刪掉一部分：結束碼 0", 0, res.Item1)
            CheckTrue("payload 只刪掉一部分：前提成立", Not File.Exists(Path.Combine(sb.InstallDir, "extra.txt")) AndAlso Directory.Exists(sb.InstallDir))
            CheckTrue("payload 只刪掉一部分：不說沒有移除任何東西，請使用者看上面的訊息",
                      Not res.Item2.Contains("沒有移除任何東西") AndAlso res.Item2.Contains("沒有完整移除任何項目，原因見上面的訊息。") AndAlso
                      res.Item2.Contains("⚠ payload 資料夾"), res.Item2)
        End Using
        Using sb As New Sandbox()                    ' --root 指到別人的 shim，payload 保留
            PageTool.Install(sb.Root("SPB_A"), quiet:=True)
            Dim x = MakeInstall(Path.Combine(sb.Tmp, "Elsewhere", "SPB_X"), shim:="foreign", autoload:=True)
            Dim res = RunMain("uninstall", "--root", x)
            CheckTrue("--root 指到別人的 shim：什麼都沒動，結尾的說明與前面的原因對得上",
                      res.Item1 = 0 AndAlso File.Exists(ShimPath(x)) AndAlso Directory.Exists(sb.InstallDir) AndAlso res.Item2.Contains("保留不動") AndAlso
                      res.Item2.Contains("所以保留它") AndAlso res.Item2.TrimEnd().EndsWith("沒有完整移除任何項目，原因見上面的訊息。", StringComparison.Ordinal), res.Item2)
        End Using
    End Sub

    <Runtime.InteropServices.DllImport("kernel32.dll", CharSet:=Runtime.InteropServices.CharSet.Unicode, SetLastError:=True)>
    Private Function SetEnvironmentVariableW(name As String, value As String) As <Runtime.InteropServices.MarshalAs(Runtime.InteropServices.UnmanagedType.Bool)> Boolean
    End Function

    Sub TestUninstallWithoutLocalAppData()
        Section("[uninstall] LOCALAPPDATA 沒有設定、空白或不是絕對路徑：不刪 payload 資料夾，shim 照舊移除")
        Dim oldLad = Environment.GetEnvironmentVariable("LOCALAPPDATA")
        Dim oldCwd = Environment.CurrentDirectory
        For Each label In {"沒有這個變數", "相對路徑", "正常"}
            Using sb As New Sandbox()
                Dim a = sb.Root("SPB_A")
                PageTool.Install(a, quiet:=True)
                Dim beside = Path.Combine(sb.Tmp, "dll", "OrcadPageTool", "a.txt")
                Dim relative = Path.Combine(sb.Tmp, "cwd", "rel", "OrcadPageTool", "a.txt")
                Dim normal = Path.Combine(sb.Tmp, "lad", "OrcadPageTool", "a.txt")
                For Each p In {beside, relative, normal}
                    Directory.CreateDirectory(Path.GetDirectoryName(p))
                    File.WriteAllText(p, "x")
                Next
                Dim printed As String
                Try
                    Seams.InstallDirOverride = Nothing
                    Seams.AssemblyDirOverride = Path.Combine(sb.Tmp, "dll")
                    Environment.CurrentDirectory = Path.Combine(sb.Tmp, "cwd")
                    SetEnvironmentVariableW("LOCALAPPDATA", If(label = "正常", Path.Combine(sb.Tmp, "lad"), If(label = "相對路徑", "rel", Nothing)))
                    printed = CaptureOut(Sub() PageTool.Uninstall())
                Finally
                    SetEnvironmentVariableW("LOCALAPPDATA", oldLad)
                    Environment.CurrentDirectory = oldCwd
                End Try
                CheckTrue(label & "：shim 照舊移除", Not File.Exists(ShimPath(a)), printed)
                CheckTrue(label & "：DLL 旁邊與目前資料夾底下的同名資料夾都還在", File.Exists(beside) AndAlso File.Exists(relative), printed)
                Check(label & "：正常位置的 payload 資料夾", label <> "正常", File.Exists(normal))
                Check(label & "：有沒有印出保留的原因", label <> "正常", printed.Contains("無法確認 payload 資料夾在哪裡，所以保留它，沒有刪除。"))
            End Using
        Next
        ' 空字串時 InstallDir 會落到這個帳號真正的資料夾，所以只問判斷，不執行 Uninstall
        For Each c In {Tuple.Create("", True), Tuple.Create("  ", True), Tuple.Create("C:x", True), Tuple.Create("\x", True),
                       Tuple.Create("C:\x", False), Tuple.Create("\\server\share", False)}
            Try
                SetEnvironmentVariableW("LOCALAPPDATA", c.Item1)
                Check("LOCALAPPDATA 是 " & Py.Repr(c.Item1) & "：要不要保留", c.Item2, PageTool.PayloadDirUncertain())
            Finally
                SetEnvironmentVariableW("LOCALAPPDATA", oldLad)
            End Try
        Next
    End Sub

    Sub TestUninstallPayloadStillThere()
        Section("[uninstall] payload 資料夾真的不在了才列為已移除")
        Using sb As New Sandbox()
            Dim a = sb.Root("SPB_A")
            PageTool.Install(a, quiet:=True)
            Dim res As Tuple(Of Integer, String, String)
            Using held = New FileStream(Path.Combine(sb.InstallDir, "capbridge.tcl"), FileMode.Open, FileAccess.Read, FileShare.None)
                res = RunMain("uninstall")
            End Using
            Check("payload 刪不掉：結束碼 0", 0, res.Item1)
            CheckTrue("payload 刪不掉：資料夾確實還在", Directory.Exists(sb.InstallDir))
            Dim listed = res.Item2.Substring(res.Item2.IndexOf("已移除：", StringComparison.Ordinal) + 1).Split({vbCr, vbLf}, StringSplitOptions.RemoveEmptyEntries)
            CheckTrue("payload 刪不掉：shim 列為已移除，payload 資料夾沒有",
                      listed.Contains("  " & ShimPath(a)) AndAlso Not listed.Contains("  " & sb.InstallDir), res.Item2)
            CheckTrue("payload 刪不掉：印出警告與路徑", res.Item2.Contains("⚠ payload 資料夾沒有刪掉，或沒有刪乾淨：" & sb.InstallDir), res.Item2)
        End Using
    End Sub

    Sub TestShimBodyMatchesPythonFormat()
        Section("[shim] 內容與 Python 版 _shim_body() 的格式逐字相同")
        Dim p = "X:\含 空白\與中文\capbridge.tcl"
        Dim want = "# ORCAD_PAGE_TOOL_SHIM_V1" & vbLf &
                   "# OrCAD Capture autoload shim installed by orcad_page_tool.py." & vbLf &
                   "# Delete this file to uninstall; nothing else under the Cadence tree was touched." & vbLf &
                   "catch { source {X:/含 空白/與中文/capbridge.tcl} }" & vbLf
        Check("ShimBody", want, PageTool.ShimBody(p))
    End Sub

    Public Sub RunAll()
        TestShimBodyMatchesPythonFormat()
        TestFreshInstall()
        TestForeignRejected()
        TestForceBacksUp()
        TestUninstallOnlyOurs()
        TestUninstallSharedPayloadKept()
        TestUninstallRefusesBadRoot()
        TestUninstallDeviceRootAllowed()
        TestUninstallPayloadStillThere()
        TestUninstallNothingComplete()
        TestUninstallWithoutLocalAppData()
        TestInstallOnce()
        TestCliInstallFlow()
        Install_PayloadPathWithBrace_WritesNothing()
        Uninstall_InstallDirContainsJunction_TargetUntouched()
        Uninstall_InstallDirIsJunction_TargetUntouched()
    End Sub

End Module
