Option Strict On
Option Explicit On

Imports System.IO
Imports System.Text

Namespace OrcadPageTool

    Partial Public NotInheritable Class PageTool

        Friend Shared ReadOnly DefaultInstallPatterns As String() =
            {"C:\Cadence\Cadence_SPB_*", "C:\Cadence\SPB_*", "C:\Cadence\*", "D:\Cadence\Cadence_SPB_*"}

        ''' <summary>glob.glob 的單層版本：&lt;資料夾&gt;\&lt;萬用字元&gt;，略過以 . 開頭的名稱。</summary>
        Private Shared Function GlobDirs(pattern As String) As List(Of String)
            Dim out As New List(Of String)
            Dim dir = Path.GetDirectoryName(pattern)
            Dim leaf = Path.GetFileName(pattern)
            Try
                If Not Directory.Exists(dir) Then Return out
                For Each d In Directory.EnumerateFileSystemEntries(dir, leaf)
                    Dim name = Path.GetFileName(d)
                    If name.StartsWith(".", StringComparison.Ordinal) Then Continue For
                    out.Add(Path.Combine(dir, name))
                Next
            Catch ex As Exception When Not IsCancel(ex)
            End Try
            Return out
        End Function

        Private Shared Function ReadShimState(shim As String) As String
            If Not File.Exists(shim) Then Return "none"
            Try
                Dim body = New UTF8Encoding(False, False).GetString(File.ReadAllBytes(shim))
                Return If(body.Contains(ShimMarker), "ours", "foreign")
            Catch ex As Exception When Not IsCancel(ex)
                Return "foreign"
            End Try
        End Function

        ''' <summary>
        ''' 找出這台機器上的 Cadence 安裝。從執行中的 Capture 反推出來的安裝會標記 Running；
        ''' 多版本並存時那是唯一能確定「使用者實際啟動的是哪一套」的依據。
        ''' 已知限制：自動探索相信 C:\Cadence\* 與 D:\Cadence\Cadence_SPB_* 底下的資料夾，不檢查是誰放的。
        ''' </summary>
        Public Shared Function FindInstalls() As List(Of CaptureInstall)
            If Seams.FindInstallsFn IsNot Nothing Then Return Seams.FindInstallsFn()
            Dim running As New HashSet(Of String)(StringComparer.Ordinal)
            Dim roots As New Dictionary(Of String, String)(StringComparer.Ordinal)
            For Each pid In CapturePids()
                Dim exe = ProcessExe(pid)
                If exe.ToLowerInvariant().EndsWith("capture.exe", StringComparison.Ordinal) Then
                    Dim key = Py.Normcase(Py.RootFromExe(exe))
                    roots(key) = exe
                    running.Add(key)
                End If
            Next
            For Each pat In If(Seams.InstallPatterns, DefaultInstallPatterns)
                For Each root In GlobDirs(pat)
                    Dim exe = Path.Combine(root, "tools", "bin", "Capture.exe")
                    If File.Exists(exe) Then
                        Dim key = Py.Normcase(root)
                        If Not roots.ContainsKey(key) Then roots(key) = exe
                    End If
                Next
            Next

            Dim out As New List(Of CaptureInstall)
            For Each key In roots.Keys.OrderBy(Function(k) k, StringComparer.Ordinal)
                Dim exe = roots(key)
                Dim root = Py.RootFromExe(exe)
                Dim state = ReadShimState(Path.Combine(root, ShimRel))
                out.Add(New CaptureInstall(root, exe, state, running.Contains(key)))
            Next
            Return out
        End Function

        ''' <summary>挑一個安裝來裝 shim。挑不出來就拋錯要求 --root，不用猜的。</summary>
        Friend Shared Function PickInstall(installs As List(Of CaptureInstall)) As CaptureInstall
            For Each i In installs
                If i.Running Then Return i
            Next
            Dim ours = installs.Where(Function(i) i.ShimState = "ours").ToList()
            If ours.Count = 1 Then Return ours(0)
            If installs.Count = 1 Then Return installs(0)
            Dim lines = String.Join(vbLf, installs.Select(Function(i) "    --root """ & i.Root & """   (shim: " & i.ShimState & ")"))
            Throw New BridgeException(
                "這台機器有多個 Cadence 安裝，而且 Capture 沒有在執行，所以無法判斷" & vbLf &
                "你實際用的是哪一套。裝錯版本的症狀是 Capture 開得起來、看起來完全" & vbLf &
                "正常、bridge 卻永遠不回應 —— 所以這裡不猜。" & vbLf &
                "請先開啟你平常用的 Capture 再執行一次，或用 --root 明確指定：" & vbLf & lines)
        End Function

        ''' <summary>
        ''' 單獨呼叫 Netlist 時決定 pstswp 在哪個安裝：--root → 執行中的 Capture → 唯一裝了本工具 shim
        ''' 的安裝 → 唯一裝了任何 shim 的安裝 → 唯一的安裝；都不成立就報錯列出 --root 選項，不猜。
        ''' </summary>
        Friend Shared Function ResolveNetlistRoot(root As String) As String
            If root IsNot Nothing Then
                Dim full = Py.TryAbspath(root)
                If full Is Nothing OrElse Not Directory.Exists(full) Then
                    Throw New BridgeException("--root 指定的路徑不存在：" & If(full, root))
                End If
                Return full
            End If
            Dim installs = FindInstalls()
            If installs.Count = 0 Then
                Throw New BridgeException(
                    "找不到任何 Cadence Capture 安裝，無法判斷 pstswp 在哪裡。" &
                    "用 --root 指定安裝根目錄" &
                    "（就是含有 tools\bin\Capture.exe 的那一層）。")
            End If
            For Each i In installs
                If i.Running Then Return i.Root
            Next
            Dim ours = installs.Where(Function(i) i.ShimState = "ours").ToList()
            If ours.Count = 1 Then Return ours(0).Root
            Dim withshim = installs.Where(Function(i) i.ShimState <> "none").ToList()
            If withshim.Count = 1 Then Return withshim(0).Root
            If installs.Count = 1 Then Return installs(0).Root
            Dim lines = String.Join(vbLf, installs.Select(Function(i) "    --root """ & i.Root & """   (shim: " & i.ShimState & ")"))
            Throw New BridgeException(
                "這台機器有多個 Cadence 安裝，無法判斷要用哪一套 pstswp，不猜。" & vbLf &
                "請用 --root 明確指定：" & vbLf & lines)
        End Function

        Friend Shared Function HasBrace(s As String) As Boolean
            Return s.Contains("{") OrElse s.Contains("}")
        End Function

        ''' <summary>payload 路徑含大括號時的訊息（install --once 也用同一句）。</summary>
        Friend Shared Function PayloadBraceMessage(p As String) As String
            Return "payload 路徑含有大括號，無法安全地寫進 shim 的 Tcl：" & p
        End Function

        ''' <summary>shim 的內容；與 Python 版 _shim_body() 位元組相同（兩版互認）。</summary>
        Friend Shared Function ShimBody(installedTcl As String) As String
            Dim src = installedTcl.Replace("\", "/")
            Return "# " & ShimMarker & vbLf &
                   "# OrCAD Capture autoload shim installed by orcad_page_tool.py." & vbLf &
                   "# Delete this file to uninstall; nothing else under the Cadence tree was touched." & vbLf &
                   "catch { source {" & src & "} }" & vbLf
        End Function

        ''' <summary>
        ''' 安裝 autoload shim，回傳安裝到的 root。payload（capbridge.tcl）取自建置時嵌入 DLL 的資源，
        ''' 寫到 %LOCALAPPDATA%\OrcadPageTool\；shim 寫到 &lt;root&gt;\tools\capture\tclscripts\capAutoLoad\。
        ''' 別人的 capbridgeInit.tcl 不覆蓋（force=True 時改名備份，不刪除）。
        ''' 請用實際執行 Capture 的那個帳號安裝：shim 指向安裝者自己的 %LOCALAPPDATA%。
        ''' </summary>
        Public Shared Function Install(Optional root As String = Nothing, Optional force As Boolean = False, Optional quiet As Boolean = False) As String
            If Seams.InstallFn IsNot Nothing Then Return Seams.InstallFn(root, force, quiet)
            Dim payload = PayloadBytes()
            If payload Is Nothing OrElse payload.Length = 0 Then
                Throw New BridgeException("找不到 capbridge.tcl（這個 DLL 建置時沒有把它嵌入）")
            End If

            ' root 明講時直接用，不要求先探索成功；裝在掃描範圍外正是 --root 的用途
            Dim installs = If(root Is Nothing, FindInstalls(), New List(Of CaptureInstall))
            If root Is Nothing AndAlso installs.Count = 0 Then
                Throw New BridgeException(
                    "找不到任何 Cadence Capture 安裝。掃描過：" &
                    "C:\Cadence\Cadence_SPB_*、C:\Cadence\SPB_*、D:\Cadence\...。" &
                    "如果裝在別的地方，用 --root 指定安裝根目錄" &
                    "（就是含有 tools\bin\Capture.exe 的那一層）。")
            End If

            If root Is Nothing Then
                Dim chosen = PickInstall(installs)
                root = chosen.Root
                If Not quiet Then
                    Dim why = If(chosen.Running, "這是目前正在執行的 Capture", "這是唯一的候選安裝")
                    Print("  目標安裝：" & root & vbLf & "      （" & why & "）")
                End If
            End If
            Dim rootFull = Py.TryAbspath(root)
            If rootFull Is Nothing Then
                Throw New BridgeException(root & " 底下沒有 tools\bin\Capture.exe，不是有效的安裝根目錄")
            End If
            root = rootFull
            Dim exe = Path.Combine(root, "tools", "bin", "Capture.exe")
            If Not File.Exists(exe) Then
                Throw New BridgeException(root & " 底下沒有 tools\bin\Capture.exe，不是有效的安裝根目錄")
            End If

            ' 先檢查完所有會擋下安裝的理由，再動任何檔案
            Dim autoload = Path.Combine(root, AutoloadRel)
            If Not Directory.Exists(autoload) Then Throw New BridgeException("autoload 目錄不存在：" & autoload)
            Dim shim = Path.Combine(root, ShimRel)
            Dim existingForeign = False
            If File.Exists(shim) Then
                Dim body = New UTF8Encoding(False, False).GetString(File.ReadAllBytes(shim))
                If Not body.Contains(ShimMarker) Then
                    If Not force Then
                        Throw New BridgeException(
                            shim & vbLf & "已經有一個**不是本工具寫的** capbridgeInit.tcl。" &
                            "很可能是別的工具或開發環境在用，覆蓋掉會把它弄壞。" & vbLf &
                            "確定要取代就加 --force（會先改名備份，不會刪除）。")
                    End If
                    existingForeign = True
                End If
            End If
            ' payload 路徑會被包進 shim 的 source {…}；含大括號就拒絕，而且不寫任何檔案
            Dim installed = InstalledTcl
            Dim installedFwd = installed.Replace("\", "/")
            If HasBrace(installedFwd) Then Throw New BridgeException(PayloadBraceMessage(installed))

            ' payload 放在 Cadence 樹外面，升級 Cadence 不會弄丟
            Directory.CreateDirectory(InstallDir)
            File.WriteAllBytes(installed, payload)
            If Py.Md5Hex(payload) <> Py.Md5File(installed) Then
                Throw New BridgeException("capbridge.tcl 複製後 md5 不符，中止")
            End If

            ' 取代別人的 shim 時改名備份，不刪除
            If existingForeign Then
                Dim bak = shim & ".bak_" & Py.Stamp()
                File.Move(shim, bak)
                If Not quiet Then Print("  既有的 shim 已改名備份 -> " & bak)
            End If

            File.WriteAllBytes(shim, New UTF8Encoding(False).GetBytes(ShimBody(installed)))
            ' 讀回來驗證，不相信「寫入沒丟例外」就算成功
            Dim back = New UTF8Encoding(False, True).GetString(File.ReadAllBytes(shim))
            If Not back.Contains(ShimMarker) OrElse Not back.Contains(installedFwd) Then
                Throw New BridgeException("shim 寫入後讀回來不對：" & shim)
            End If
            Return root
        End Function

        ''' <summary>
        ''' install 驗證用：握住的行程還活著、執行檔仍是 root 的 Capture.exe，而且它是唯一在跑的 Capture（不分工作階段與路徑）。
        ''' </summary>
        Friend Shared Function StillOnlyCaptureOfRoot(hold As ProcessRef, root As String) As Boolean
            If hold.HasExited OrElse Not IsRootExe(HeldImage(hold), root) Then Return False
            Try
                Dim cands = SessionCaptureCandidates()
                Return cands.Count = 1 AndAlso cands(0).Pid = hold.Pid
            Catch ex As BridgeException
                Return False
            End Try
        End Function

        ''' <summary>
        ''' 刪除資料夾樹，不穿過 reparse point：junction／symlink 只刪連結本身，不進去刪目標的內容。
        ''' 錯誤一律忽略（對應 shutil.rmtree(ignore_errors=True)）。
        ''' </summary>
        Friend Shared Sub SafeRemoveTree(dir As String)
            Try
                Dim attrs = File.GetAttributes(dir)
                If (attrs And FileAttributes.ReparsePoint) = FileAttributes.ReparsePoint Then
                    If (attrs And FileAttributes.Directory) = FileAttributes.Directory Then
                        Directory.Delete(dir, False)
                    Else
                        File.Delete(dir)
                    End If
                    Return
                End If
                If (attrs And FileAttributes.Directory) <> FileAttributes.Directory Then
                    File.Delete(dir)
                    Return
                End If
            Catch ex As Exception When Not IsCancel(ex)
                Return
            End Try
            Dim entries As String() = {}
            Try
                entries = Directory.GetFileSystemEntries(dir)
            Catch ex As Exception When Not IsCancel(ex)
            End Try
            For Each e In entries
                Try
                    Dim a = File.GetAttributes(e)
                    If (a And FileAttributes.ReparsePoint) = FileAttributes.ReparsePoint Then
                        If (a And FileAttributes.Directory) = FileAttributes.Directory Then
                            Directory.Delete(e, False)
                        Else
                            File.Delete(e)
                        End If
                    ElseIf (a And FileAttributes.Directory) = FileAttributes.Directory Then
                        SafeRemoveTree(e)
                    Else
                        If (a And FileAttributes.ReadOnly) = FileAttributes.ReadOnly Then
                            File.SetAttributes(e, a And Not FileAttributes.ReadOnly)
                        End If
                        File.Delete(e)
                    End If
                Catch ex As Exception When Not IsCancel(ex)
                End Try
            Next
            Try
                Directory.Delete(dir, False)
            Catch ex As Exception When Not IsCancel(ex)
            End Try
        End Sub

        ''' <summary>自動安裝（不會問使用者）之前印出來：會裝什麼、有什麼影響、不想裝怎麼辦。印完就寫入，不等人確認。</summary>
        Friend Shared Sub PrintAutoInstallNotice(Optional rootGiven As Boolean = False)
            Print("  還沒有常駐 shim，接著會自動安裝：")
            Print("    會寫入 Cadence 安裝目錄的 " & ShimRel & "，以及 " & InstalledTcl & "。")
            Print("    之後每次啟動這套 Capture，都會在 " & BridgeHost & ":" & Inv(BridgePort) & " 開一個沒有身分驗證的 port，" &
                  "連得到它的帳號都能以你的身分執行任意 Tcl。")
            Print("    不會停下來等你確認。不想裝的話，改用 " & If(rootGiven, "--ephemeral", "install --once，或是 --root 加上 --ephemeral") &
                  "；裝好之後可以用 uninstall 移除。")
        End Sub

        ''' <summary>自動安裝之後印出來：裝到哪裡、怎麼移除。影響在安裝之前就說過（PrintAutoInstallNotice）。</summary>
        Friend Shared Sub PrintAutoInstalled(root As String)
            Print("  已自動安裝常駐 shim：" & Path.Combine(root, ShimRel))
            Print("    要移除它，請執行 orcad_page_tool.exe uninstall --root """ & root & """")
        End Sub

        ''' <summary>開頭是不是磁碟機代號：只認一個英文字母加冒號。</summary>
        Private Shared Function HasDrive(p As String) As Boolean
            Return p.Length >= 2 AndAlso p(1) = ":"c AndAlso ((p(0) >= "A"c AndAlso p(0) <= "Z"c) OrElse (p(0) >= "a"c AndAlso p(0) <= "z"c))
        End Function

        ''' <summary>
        ''' LOCALAPPDATA 沒有設定、空白或不是絕對路徑時為真：確認不了 payload 資料夾在哪裡，InstallDir 可能落在
        ''' DLL 旁邊或目前資料夾底下，那裡的 OrcadPageTool 可能是使用者自己的資料夾。
        ''' </summary>
        Friend Shared Function PayloadDirUncertain() As Boolean
            If Seams.InstallDirOverride IsNot Nothing Then Return False
            Dim lad = If(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "").Replace("/"c, "\"c)
            Return Not (lad.StartsWith("\\", StringComparison.Ordinal) OrElse (HasDrive(lad) AndAlso lad.Length > 2 AndAlso lad(2) = "\"c))
        End Function

        ''' <summary>
        ''' uninstall --root 的絕對路徑。空白，或不能當成路徑的字串，都在刪任何東西之前拋 BridgeException。
        ''' 規則與 Python 版相同：&lt; &gt; " | ? * 與控制字元，以及磁碟機代號（一個英文字母加冒號）以外的冒號，
        ''' 都不能出現在路徑裡。開頭是 \\?\ 時，先去掉這一段再檢查。
        ''' </summary>
        Private Shared Function UninstallRoot(root As String) As String
            If Py.Strip(root).Length = 0 Then
                Throw New BridgeException("uninstall --root 是空白的，不知道要移除哪一套，沒有移除任何東西。" & vbLf &
                                          "請先用 check 確認路徑；要移除偵測到的每一套，就不要加 --root。")
            End If
            Dim rest = If(root.StartsWith("\\?\", StringComparison.Ordinal), root.Substring(4), root)
            Dim full As String = Nothing
            If Not rest.Any(Function(c) "<>""|?*".IndexOf(c) >= 0 OrElse c < " "c) AndAlso
               If(HasDrive(rest), rest.Substring(2), rest).IndexOf(":"c) < 0 Then
                full = Py.TryAbspath(root)
            End If
            If full Is Nothing Then Throw New BridgeException("uninstall --root 不是有效的路徑，沒有移除任何東西：" & root)
            Return full
        End Function

        ''' <summary>
        ''' 移除本工具安裝的 shim（別人的不動）；沒有任何本工具的 shim 還指著共用的 payload 時才刪 payload 資料夾。
        ''' LOCALAPPDATA 沒有設定、空白或不是絕對路徑時，確認不了 payload 資料夾在哪裡，不刪它。
        ''' 回傳真的移除了的路徑。root 是空白或無法解析時拋 BridgeException，什麼都不刪；Nothing＝偵測到的每一套。
        ''' </summary>
        Public Shared Function Uninstall(Optional root As String = Nothing) As List(Of String)
            Dim removed As New List(Of String)
            Dim want = If(root Is Nothing, Nothing, UninstallRoot(root))
            Dim installs = FindInstalls()
            If want IsNot Nothing Then
                ' 1.2.0：--root 那一套的路徑上不能有 reparse point（不論有沒有被自動探索找到）
                CheckNoReparse(want)
                ' 不在自動探索的清單裡（例如 prune --root 裝在掃描範圍外）：只刪位元組完全相同的 shim，不動 payload
                If Not installs.Any(Function(i) Py.Normcase(i.Root) = Py.Normcase(want)) Then Return UninstallUndiscovered(want)
            End If
            For Each i In installs
                If want IsNot Nothing AndAlso Py.Normcase(i.Root) <> Py.Normcase(want) Then Continue For
                If i.ShimState <> "ours" Then Continue For
                Dim shim = Path.Combine(i.Root, ShimRel)
                Try
                    File.Delete(shim)
                    removed.Add(shim)
                Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                    Print("  移除失敗 " & shim & ": " & ex.Message)
                End Try
            Next
            ' 共用的 payload 只在沒有任何本工具的 shim 指著它時才刪
            Dim still = FindInstalls().Where(Function(i) i.ShimState = "ours").ToList()
            If still.Count > 0 Then
                Print("  保留共用的 payload，因為還有其他安裝在用它：")
                For Each i In still
                    Print("    " & i.Root)
                Next
            ElseIf PayloadDirUncertain() Then
                Print("  環境變數 LOCALAPPDATA 沒有設定、空白，或不是絕對路徑，無法確認 payload 資料夾在哪裡，所以保留它，沒有刪除。")
            ElseIf Directory.Exists(InstallDir) Then
                SafeRemoveTree(InstallDir)
                ' 刪除的錯誤被忽略了，所以看資料夾還在不在，不當成一定刪掉了
                If Directory.Exists(InstallDir) Then
                    Print("  ⚠ payload 資料夾沒有刪掉，或沒有刪乾淨：" & InstallDir)
                Else
                    removed.Add(InstallDir)
                End If
            End If
            Return removed
        End Function

        ''' <summary>
        ''' 接上執行中的 Capture，沒有就啟動一個。exe 給定時直接用它（重開時用同一支 Capture.exe）。
        ''' </summary>
        Public Shared Function EnsureCapture(Optional projectType As String = "schematic", Optional waitS As Double = 180.0,
                                             Optional root As String = Nothing, Optional exe As String = Nothing) As CaptureSession
            If Seams.EnsureCaptureFn IsNot Nothing Then Return Seams.EnsureCaptureFn(projectType, waitS, root, exe)
            ClearBoundPeer()          ' 1.2.0 起維持 1.1.0 的行為：不沿用 --root 的對端綁定
            ForgetLaunched()
            Dim pids = CapturePids()
            Dim pid As Integer
            Dim pilot As DialogPilot = Nothing
            If pids.Count > 0 Then
                pid = BridgePid()
                If pid = 0 Then
                    If pids.Count = 1 Then
                        pid = pids(0)
                    Else
                        ' 多個 Capture 在跑而 bridge 還沒回應，分不出哪一個是目標
                        Throw New BridgeException(
                            "有 " & pids.Count.ToString(Globalization.CultureInfo.InvariantCulture) &
                            " 個 Capture 同時在執行（PID " & Py.ReprInts(pids) & "），而且 bridge 還沒回應，" &
                            "無法判斷該對哪一個動作。請只留下你要處理的那一個再執行一次。")
                    End If
                End If
                pilot = NewCapturePilot(pid, projectType)
                pilot.Start()
                Dim sw = Stopwatch.StartNew()
                Try
                    While sw.Elapsed.TotalSeconds < 60
                        If BridgeAlive() Then
                            Dim real = BridgePid()
                            If real <> 0 AndAlso real <> pid Then
                                ' bridge 活過來之後才問得到真正的持有者，不同就換過去
                                pilot.Stop(0)
                                pid = real
                                pilot = NewCapturePilot(pid, projectType)
                                pilot.Start()
                            End If
                            Return New CaptureSession(pid, pilot)
                        End If
                        Pause(2000)
                    End While
                Catch ex As OperationCanceledException
                    pilot.Stop(0)
                    Throw
                End Try
                pilot.Stop(0)          ' 錯誤路徑，不要再多等
                Throw New BridgeException(
                    "Capture 在跑，但 bridge 沒有回應。最常見的原因是**上次崩潰之後**" & vbLf &
                    "啟動時的「Capture Custom Launch」安全模式對話框被選了 YES" & vbLf &
                    "（Skip Custom TCL scripts），那會安靜地停用 autoload。" & vbLf &
                    "請關掉 Capture 再讓本程式重開，或確認 install 有做過。")
            End If

            If exe Is Nothing Then
                If root IsNot Nothing Then
                    exe = Path.Combine(root, "tools", "bin", "Capture.exe")
                Else
                    Dim installs = FindInstalls()
                    Dim ours = installs.Where(Function(i) i.ShimState = "ours").ToList()
                    If ours.Count > 0 Then
                        exe = ours(ours.Count - 1).Exe
                    Else
                        ' shim 不是我們裝的，但只要有 shim 就可能供得起 bridge；有唯一候選才用
                        Dim withshim = installs.Where(Function(i) i.ShimState <> "none").ToList()
                        If withshim.Count = 1 Then
                            exe = withshim(0).Exe
                            Print("  用既有的（非本工具安裝的）shim：" & withshim(0).Root)
                        Else
                            Throw New BridgeException("還沒安裝 bridge。先執行：orcad_page_tool.exe install")
                        End If
                    End If
                End If
            End If
            Print("啟動 Capture：" & exe)
            LaunchCapture(exe)

            pid = 0
            Dim sw2 = Stopwatch.StartNew()
            Try
                While sw2.Elapsed.TotalSeconds < waitS
                    If pid = 0 Then
                        Dim found = CapturePids()
                        If found.Count > 0 Then
                            pid = found(0)
                            pilot = NewCapturePilot(pid, projectType)
                            pilot.Start()
                        End If
                    ElseIf BridgeAlive() Then
                        Dim real = BridgePid()
                        If real <> 0 AndAlso real <> pid Then
                            pilot.Stop(0)
                            pid = real
                            pilot = NewCapturePilot(pid, projectType)
                            pilot.Start()
                        End If
                        Return New CaptureSession(pid, pilot)
                    End If
                    Pause(2000)
                End While
            Catch ex As OperationCanceledException
                If pilot IsNot Nothing Then pilot.Stop(0)
                Throw
            End Try
            If pilot IsNot Nothing Then pilot.Stop(0)          ' 錯誤路徑，不要再多等
            Throw New BridgeException("Capture 啟動了，但 bridge 在 " & Py.Fixed(waitS, 0) & " 秒內沒有回應")
        End Function

        ''' <summary>
        ''' 需要時自動安裝並啟動 Capture，回傳接上的 Capture 與它的對話框自動駕駛。
        ''' 只有在完全沒有任何 shim 時才安裝，寫入之前印出說明，但不會詢問（dry run 也一樣）；已經有 shim（就算不是本工具
        ''' 裝的）就直接用。安裝後每次啟動 Capture 都會開 127.0.0.1:9925，這台機器上的任何帳號都連得到。
        ''' </summary>
        Public Shared Function EnsureBridge(Optional projectType As String = "schematic") As CaptureSession
            If Seams.EnsureBridgeFn IsNot Nothing Then Return Seams.EnsureBridgeFn(projectType, Nothing)
            ClearBoundPeer()          ' 1.2.0：不給 root 的流程不沿用 --root 的對端綁定
            If BridgeAlive() Then Return EnsureCapture(projectType)
            Dim installs = FindInstalls()
            If Not installs.Any(Function(i) i.ShimState <> "none") Then
                If installs.Count > 0 Then         ' 一套都沒有時不印說明，Install() 會說掃描過哪些地方
                    PickInstall(installs)          ' 挑不出要裝哪一套就在這裡拋錯，不先說會安裝
                    PrintAutoInstallNotice()
                End If
                PrintAutoInstalled(Install())
            End If
            Return EnsureCapture(projectType)
        End Function

    End Class

End Namespace
