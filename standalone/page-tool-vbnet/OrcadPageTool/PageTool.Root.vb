Option Strict On
Option Explicit On

Imports System.Globalization
Imports System.IO
Imports System.Text

Namespace OrcadPageTool

    ''' <summary>
    ''' prune --root（1.2.0）。這個檔案裡的東西只在給了 root 時使用；不給 root 時走原本的流程。
    ''' 訊息文字與 Python 版（orcad_page_tool.py 的 prune --root 區塊）逐字相同。
    ''' </summary>
    Partial Public NotInheritable Class PageTool

        ' ---- 綁定過的對端 ----

        ''' <summary>BindPeer 成功之後的 Capture PID；0＝沒有綁定（不給 --root 時永遠是 0）。</summary>
        Friend Shared BoundPeerPid As Integer
        Friend Shared BoundPeerRoot As String

        Friend Shared Sub ClearBoundPeer()
            BoundPeerPid = 0
            BoundPeerRoot = Nothing
        End Sub

        ''' <summary>Tcl 送出之前呼叫：綁定過的對端必須仍然持有 bridge，不然一個指令都不送。</summary>
        Friend Shared Sub CheckBoundPeer()
            Dim want = BoundPeerPid
            If want = 0 Then Return
            Dim owner = RootBridgePid()
            If owner <> want Then
                Throw New BridgeException(
                    "bridge（127.0.0.1:" & Inv(BridgePort) & "）的持有者已經不是剛才確認過的 Capture，不送出指令：" & vbLf &
                    "  確認過的 Capture：PID " & Inv(want) & vbLf &
                    "  目前的持有者   ：" & If(owner = 0, "查不到", "PID " & Inv(owner)))
            End If
        End Sub

        Private Shared Function Inv(v As Integer) As String
            Return v.ToString(CultureInfo.InvariantCulture)
        End Function

        ' ---- 行程清單 ----

        Private Shared Function ListFailMessage() As String
            Return "無法列出執行中的 Capture（或讀不到它們的工作階段），無法確認有沒有別套的 Capture 在跑。" & vbLf &
                   "--root 模式不猜，中止。"
        End Function

        ''' <summary>列出 Capture 行程；任何一個讀不到工作階段就拋例外（--root 模式不猜）。</summary>
        Private Shared Function RealCaptureCandidatesStrict() As List(Of CaptureCandidate)
            Dim out As New List(Of CaptureCandidate)
            For Each p In Process.GetProcessesByName("Capture")
                Try
                    out.Add(New CaptureCandidate(p.Id, p.SessionId, ProcessExe(p.Id)))
                Finally
                    p.Dispose()
                End Try
            Next
            Return out
        End Function

        ''' <summary>
        ''' 每一個 Capture.exe，不分工作階段與路徑（與 Python 版 _session_capture_candidates 相同）。
        ''' 列不出行程、讀不到工作階段就拋 BridgeException（不猜）。
        ''' </summary>
        Friend Shared Function SessionCaptureCandidates() As List(Of CaptureCandidate)
            Dim cands As List(Of CaptureCandidate)
            Try
                cands = If(Seams.CaptureCandidatesFn IsNot Nothing, Seams.CaptureCandidatesFn(), RealCaptureCandidatesStrict())
            Catch ex As Exception When Not IsCancel(ex)
                Throw New BridgeException(ListFailMessage())
            End Try
            If cands Is Nothing Then Throw New BridgeException(ListFailMessage())
            Return cands
        End Function

        ''' <summary>
        ''' --root 模式的 CapturePids：本工作階段、映像路徑以 \tools\bin\Capture.exe 結尾的行程。
        ''' 列不出行程、讀不到工作階段，或本工作階段有讀不到路徑的 Capture.exe，一律拋 BridgeException（fail closed）。
        ''' </summary>
        Friend Shared Function RootCapturePids() As List(Of Integer)
            If Seams.CapturePidsFn IsNot Nothing Then Return Seams.CapturePidsFn()
            Dim cands = SessionCaptureCandidates()
            Dim own = OwnSessionId
            Dim out As New List(Of Integer)
            For Each c In cands
                If c.SessionId < 0 Then Throw New BridgeException(ListFailMessage())
                If c.SessionId <> own Then Continue For
                If String.IsNullOrEmpty(c.ImagePath) Then
                    Throw New BridgeException(
                        "這個工作階段有一個 Capture.exe（PID " & Inv(c.Pid) & "）讀不到執行檔路徑，無法確認它屬於哪一套。" & vbLf &
                        "--root 模式不猜，中止。請先關掉它再執行一次。")
                End If
                If Not c.ImagePath.EndsWith("\tools\bin\Capture.exe", StringComparison.OrdinalIgnoreCase) Then Continue For
                out.Add(c.Pid)
            Next
            Return out
        End Function

        ''' <summary>--root 模式的 BridgePid：持有 bridge port、而且在 RootCapturePids 裡的 PID；判斷不出來回 0。</summary>
        Friend Shared Function RootBridgePid() As Integer
            If Seams.BridgePidFn IsNot Nothing Then Return Seams.BridgePidFn()
            Dim owner = PortOwnerPid()
            Return If(owner <> 0 AndAlso RootCapturePids().Contains(owner), owner, 0)
        End Function

        ' ---- ROOT 的檢查 ----

        ''' <summary>--root 模式要確認不是 reparse point 的各層，加上 Capture.exe 與 pstswp.exe 兩個檔。</summary>
        Private Shared Function RootChain(root As String) As List(Of String)
            Return New List(Of String) From {
                root,
                Path.Combine(root, "tools"),
                Path.Combine(root, "tools", "bin"),
                Path.Combine(root, "tools", "bin", "Capture.exe"),
                Path.Combine(root, "tools", "bin", "pstswp.exe"),
                Path.Combine(root, "tools", "capture"),
                Path.Combine(root, "tools", "capture", "tclscripts"),
                Path.Combine(root, "tools", "capture", "tclscripts", "capAutoLoad"),
                Path.Combine(root, ShimRel)}
        End Function

        ''' <summary>0＝不存在、1＝一般檔案或資料夾、2＝reparse point、3＝讀不到屬性。不跟隨連結。</summary>
        Friend Shared Function ReparseState(p As String) As Integer
            Try
                Dim a = File.GetAttributes(p)
                Return If((a And FileAttributes.ReparsePoint) = FileAttributes.ReparsePoint, 2, 1)
            Catch ex As FileNotFoundException
                Return 0
            Catch ex As DirectoryNotFoundException
                Return 0
            Catch ex As Exception When Not IsCancel(ex)
                Return 3
            End Try
        End Function

        ''' <summary>RootChain 的每一項都不得是 reparse point；讀不到屬性也拒絕。不存在的項目不算問題。</summary>
        Friend Shared Sub CheckNoReparse(root As String)
            For Each p In RootChain(root)
                Select Case ReparseState(p)
                    Case 2
                        Throw New BridgeException(
                            "--root 的路徑上有 junction 或符號連結（reparse point），為了避免寫到別的地方，拒絕使用：" & vbLf &
                            "  " & p & vbLf & "（--root：" & root & "）")
                    Case 3
                        Throw New BridgeException(
                            "讀不到 --root 路徑上這一層的屬性，無法確認它不是 junction 或符號連結，拒絕使用：" & vbLf &
                            "  " & p & vbLf & "（--root：" & root & "）")
                End Select
            Next
        End Sub

        ''' <summary>
        ''' 正規化成絕對路徑，底下要有 tools\bin\Capture.exe，路徑上不能有 reparse point。
        ''' 回傳正規化後的 root；不通過拋 BridgeException（結束碼 2），不寫任何檔案、不啟動任何行程。
        ''' </summary>
        Friend Shared Function ValidateRoot(root As String) As String
            Dim full = If(String.IsNullOrEmpty(root), Nothing, Py.TryAbspath(root))
            If full Is Nothing OrElse Not Directory.Exists(full) Then
                Throw New BridgeException("--root 指定的路徑不存在：" & If(full, If(root, "")))
            End If
            CheckNoReparse(full)
            If Not File.Exists(Path.Combine(full, "tools", "bin", "Capture.exe")) Then
                Throw New BridgeException(full & " 底下沒有 tools\bin\Capture.exe，不是有效的安裝根目錄")
            End If
            Return full
        End Function

        ''' <summary>exe 正規化之後（不分大小寫）必須正好是 root\tools\bin\Capture.exe。</summary>
        Friend Shared Function IsRootExe(exe As String, root As String) As Boolean
            If String.IsNullOrEmpty(exe) Then Return False
            Dim full = Py.TryAbspath(exe)
            If full Is Nothing Then Return False
            Return Py.Normcase(full) = Py.Normcase(Path.Combine(root, "tools", "bin", "Capture.exe"))
        End Function

        ' ---- shim ----

        ''' <summary>
        ''' 嚴格的 shim 判定：檔案位元組等於 ShimBody(InstalledTcl) 的 UTF-8（無 BOM）才是 "ours"；
        ''' 不存在是 "none"；其餘（資料夾、連結、含標記但載入別的 payload、讀不到）一律 "foreign"。
        ''' </summary>
        Friend Shared Function StrictShimState(root As String) As String
            Dim shim = Path.Combine(root, ShimRel)
            Select Case ReparseState(shim)
                Case 0 : Return "none"
                Case 1
                Case Else : Return "foreign"
            End Select
            If Directory.Exists(shim) Then Return "foreign"
            Try
                Dim want = New UTF8Encoding(False).GetBytes(ShimBody(InstalledTcl))
                Return If(File.ReadAllBytes(shim).SequenceEqual(want), "ours", "foreign")
            Catch ex As Exception When Not IsCancel(ex)
                Return "foreign"
            End Try
        End Function

        Private Shared Function ShimExistsMessage(shim As String) As String
            Return "--root 模式只用新建檔案的方式寫入 shim，但這個檔案已經存在，不覆蓋：" & vbLf & "  " & shim
        End Function

        Private Shared Function ForeignShimMessage(root As String) As String
            Return "--root 指定的安裝已經有 capbridgeInit.tcl，但內容跟本工具這一版會寫的不一樣，不使用也不覆蓋：" & vbLf &
                   "  " & Path.Combine(root, ShimRel) & vbLf &
                   "它可能是別的工具、別的帳號，或本工具舊版寫的。確定是本工具留下的，先執行" & vbLf &
                   "uninstall --root """ & root & """ 再試；不是的話請保留它，改用別的安裝。"
        End Function

        Private Shared Function NoShimMessage(root As String) As String
            Return "--root 指定的安裝沒有本工具的 shim，無法確認 bridge 是誰載入的，不接上也不啟動 Capture：" & vbLf &
                   "  " & Path.Combine(root, ShimRel) & vbLf &
                   "沒有 Capture 在跑時本工具會自動安裝；已經有 Capture 在跑的話，請先關掉它再執行一次；" &
                   "不想留常駐 shim 就加 --ephemeral。"
        End Function

        ''' <summary>接上或啟動之前：root 的 shim 一定要是本工具的（嚴格判定），不然結束碼 2。</summary>
        Private Shared Sub RequireOwnShim(root As String)
            Select Case StrictShimState(root)
                Case "ours"
                Case "none" : Throw New BridgeException(NoShimMessage(root))
                Case Else : Throw New BridgeException(ForeignShimMessage(root))
            End Select
        End Sub

        Private Shared Function PortTakenMessage() As String
            Return "127.0.0.1:" & Inv(BridgePort) &
                   " 已經有程式在回應，但這個工作階段沒有執行中的 Capture，無法確認對方是誰。" & vbLf &
                   "不安裝、不啟動 Capture，也不送出任何指令。請先找出佔用這個 port 的程式並關掉它。"
        End Function

        ''' <summary>執行中的每一個 Capture 都要正好是 root\tools\bin\Capture.exe。取不到路徑也拒絕。</summary>
        Private Shared Sub CheckRunningInRoot(root As String, pids As List(Of Integer))
            For Each p In pids
                Dim exe = ProcessExe(p)
                If String.IsNullOrEmpty(exe) Then
                    Throw New BridgeException(
                        "取不到執行中 Capture（PID " & Inv(p) & "）的執行檔路徑，無法確認它屬於 --root 指定的安裝：" & vbLf &
                        "  " & root & vbLf & "不改用自動選版。請先關掉這個 Capture 再執行一次。")
                End If
                If Not IsRootExe(exe, root) Then
                    Throw New BridgeException(
                        "有 Capture 正在執行，但它不屬於 --root 指定的安裝，不接上它：" & vbLf &
                        "  --root 指定的安裝：" & root & vbLf &
                        "  執行中的 Capture ：" & exe & "（PID " & Inv(p) & "）" & vbLf &
                        "請先關掉這個 Capture，或改用它所在的安裝當 --root。")
                End If
            Next
        End Sub

        ''' <summary>
        ''' prune --root 的入口檢查，在 Scan／PruneImpl 碰到備份、shim 或 Capture 之前執行。
        ''' 回傳正規化後的 root。不通過拋 BridgeException（結束碼 2）。
        ''' </summary>
        Friend Shared Function PrecheckRoot(root As String) As String
            ClearBoundPeer()
            Dim full = ValidateRoot(root)
            Dim pids = RootCapturePids()
            If pids.Count > 0 Then
                CheckRunningInRoot(full, pids)
                RequireOwnShim(full)
                Return full
            End If
            If BridgeAlive() Then Throw New BridgeException(PortTakenMessage())
            Select Case StrictShimState(full)
                Case "foreign"
                    Throw New BridgeException(ForeignShimMessage(full))
                Case "none"
                    Dim autoload = Path.Combine(full, AutoloadRel)
                    If Not Directory.Exists(autoload) Then Throw New BridgeException("autoload 目錄不存在：" & autoload)
                    If HasBrace(InstalledTcl.Replace("\", "/")) Then Throw New BridgeException(PayloadBraceMessage(InstalledTcl))
            End Select
            Return full
        End Function

        ' ---- 對端綁定 ----

        ''' <summary>
        ''' 送出 probe 以外的 Tcl 之前：bridge 的持有者必須就是本次接上或啟動的那個 Capture，而且它正好是
        ''' root\tools\bin\Capture.exe。通過就記下綁定（之後每次 Tcl 都會再確認）；不通過就停掉自動駕駛並拋 BridgeException。
        ''' </summary>
        Friend Shared Sub BindPeer(pid As Integer, root As String, pilot As DialogPilot)
            ClearBoundPeer()
            Dim why As String = Nothing
            Dim owner = RootBridgePid()
            If owner = 0 OrElse owner <> pid Then
                why = "bridge（127.0.0.1:" & Inv(BridgePort) &
                      "）的持有者不是本次接上或啟動的 Capture，不送出任何指令：" & vbLf &
                      "  本次的 Capture：PID " & Inv(pid) & vbLf &
                      "  bridge 的持有者：" & If(owner = 0, "查不到", "PID " & Inv(owner))
            Else
                Dim exe = ProcessExe(pid)
                If String.IsNullOrEmpty(exe) Then
                    why = "取不到 Capture（PID " & Inv(pid) & "）的執行檔路徑，無法確認它屬於 --root 指定的安裝：" & vbLf &
                          "  " & root & vbLf & "不改用自動選版，不送出任何指令。"
                ElseIf Not IsRootExe(exe, root) Then
                    why = "接上的 Capture 不屬於 --root 指定的安裝，不送出任何指令：" & vbLf &
                          "  --root 指定的安裝：" & root & vbLf &
                          "  接上的 Capture   ：" & exe & "（PID " & Inv(pid) & "）"
                End If
            End If
            If why IsNot Nothing Then
                If pilot IsNot Nothing Then pilot.Stop(0)
                Throw New BridgeException(why)
            End If
            BoundPeerPid = pid
            BoundPeerRoot = root
        End Sub

        ' ---- 安裝 ----

        Private Shared Function InstallIoMessage(installed As String, shim As String) As String
            Return "在 --root 指定的安裝寫入 bridge 時發生檔案錯誤，已中止：" & vbLf &
                   "  payload：" & installed & vbLf &
                   "  shim   ：" & shim
        End Function

        ''' <summary>
        ''' prune --root 的安裝：只裝到 root，shim 用新建檔案的方式寫入（FileMode.CreateNew），已經存在就失敗，
        ''' 不覆蓋、不改名備份。payload 的寫法與 Install 相同。檔案錯誤一律變成 BridgeException（結束碼 2）。
        ''' </summary>
        Friend Shared Function InstallNew(root As String, Optional quiet As Boolean = True) As String
            If Seams.InstallFn IsNot Nothing Then Return Seams.InstallFn(root, False, quiet)
            Dim payload = PayloadBytes()
            If payload Is Nothing OrElse payload.Length = 0 Then
                Throw New BridgeException("找不到 capbridge.tcl（這個 DLL 建置時沒有把它嵌入）")
            End If
            Dim full = ValidateRoot(root)
            Dim autoload = Path.Combine(full, AutoloadRel)
            If Not Directory.Exists(autoload) Then Throw New BridgeException("autoload 目錄不存在：" & autoload)
            Dim shim = Path.Combine(full, ShimRel)
            If ReparseState(shim) <> 0 Then Throw New BridgeException(ShimExistsMessage(shim))
            ' payload 路徑含大括號就拒絕，而且不寫任何檔案
            Dim installed = InstalledTcl
            If HasBrace(installed.Replace("\", "/")) Then Throw New BridgeException(PayloadBraceMessage(installed))
            Dim want = New UTF8Encoding(False).GetBytes(ShimBody(installed))
            Try
                Directory.CreateDirectory(InstallDir)
                File.WriteAllBytes(installed, payload)
                If Py.Md5Hex(payload) <> Py.Md5File(installed) Then
                    Throw New BridgeException("capbridge.tcl 複製後 md5 不符，中止")
                End If
                Try
                    Using fs As New FileStream(shim, FileMode.CreateNew, FileAccess.Write, FileShare.None)
                        fs.Write(want, 0, want.Length)
                    End Using
                Catch ex As IOException When ReparseState(shim) <> 0
                    ' 檢查之後、寫入之前有人先放了東西：不覆蓋
                    Throw New BridgeException(ShimExistsMessage(shim))
                End Try
                If Not File.ReadAllBytes(shim).SequenceEqual(want) Then
                    Throw New BridgeException("shim 寫入後讀回來不對：" & shim)
                End If
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Throw New BridgeException(InstallIoMessage(installed, shim))
            End Try
            Return full
        End Function

        ''' <summary>
        ''' uninstall --root 的 root 不在自動探索的清單裡：只刪位元組完全等於 ShimBody(InstalledTcl)
        ''' 的 shim；其他的留著並說明。共用的 payload 在這條路徑一律保留。
        ''' </summary>
        Friend Shared Function UninstallUndiscovered(root As String) As List(Of String)
            Dim removed As New List(Of String)
            Dim shim = Path.Combine(root, ShimRel)
            If ReparseState(shim) <> 0 Then
                If StrictShimState(root) = "ours" Then
                    Try
                        File.Delete(shim)
                        removed.Add(shim)
                    Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                        Print("  移除失敗 " & shim & ": " & ex.Message)
                    End Try
                Else
                    Print("  不是本工具這一版寫的 shim，保留不動：" & shim)
                End If
            End If
            If Directory.Exists(InstallDir) Then
                Print("  --root 不在自動探索的範圍內，無法確認其他安裝有沒有在用共用的 payload，所以保留它：" & InstallDir)
            End If
            Return removed
        End Function

        ' ---- 接上與啟動 ----

        ''' <summary>
        ''' EnsureBridge 的 --root 版本：入口檢查再做一次（DLL 直接呼叫也一樣安全），沒有 Capture 在跑而且
        ''' root 沒有 shim 時只對 root 安裝，接著接上或啟動 root 的 Capture 並綁定對端。不看其他安裝。
        ''' </summary>
        Private Shared Function EnsureBridgeRoot(projectType As String, root As String) As CaptureSession
            Dim full = PrecheckRoot(root)
            If RootCapturePids().Count = 0 AndAlso StrictShimState(full) = "none" Then
                PrintAutoInstallNotice(rootGiven:=True)
                PrintAutoInstalled(InstallNew(full, quiet:=True))
            End If
            Return EnsureCaptureRoot(projectType, 180.0, full, Nothing)
        End Function

        Private Shared Function LaunchFailMessage(exe As String) As String
            Return "無法啟動 --root 指定的 Capture：" & vbLf & "  " & exe
        End Function

        ''' <summary>
        ''' EnsureCapture 的 --root 版本（內部用；公開的 EnsureCapture 維持 1.1.0）。已有 Capture 在跑：全部屬於 root
        ''' 才接上（選 PID 的規則照 1.1.0）。沒有：啟動 root\tools\bin\Capture.exe。兩種情況都要求 root 的 shim 是本工具的，
        ''' 並在回傳之前綁定對端，不會換到別的 PID。
        ''' </summary>
        Friend Shared Function EnsureCaptureRoot(projectType As String, waitS As Double, root As String, exe As String) As CaptureSession
            ClearBoundPeer()
            ForgetLaunched()
            Dim want = ValidateRoot(root)
            Dim wantExe = Path.Combine(want, "tools", "bin", "Capture.exe")
            If exe IsNot Nothing AndAlso Not IsRootExe(exe, want) Then
                Throw New BridgeException(
                    "指定的 Capture.exe 不屬於 --root 指定的安裝：" & vbLf &
                    "  --root 指定的安裝：" & want & vbLf & "  Capture.exe      ：" & exe)
            End If
            Dim pilot As DialogPilot = Nothing
            Dim pids = RootCapturePids()
            If pids.Count > 0 Then
                CheckRunningInRoot(want, pids)
                RequireOwnShim(want)
                Dim pid = RootBridgePid()
                If pid = 0 Then
                    If pids.Count = 1 Then
                        pid = pids(0)
                    Else
                        Throw New BridgeException(
                            "有 " & Inv(pids.Count) & " 個 Capture 同時在執行（PID " & Py.ReprInts(pids) & "），而且 bridge 還沒回應，" &
                            "無法判斷該對哪一個動作。請只留下你要處理的那一個再執行一次。")
                    End If
                End If
                pilot = NewCapturePilot(pid, projectType)
                pilot.Start()
                Dim sw = Stopwatch.StartNew()
                Try
                    While sw.Elapsed.TotalSeconds < 60
                        If BridgeAlive() Then
                            BindPeer(pid, want, pilot)
                            Return New CaptureSession(pid, pilot)
                        End If
                        Pause(2000)
                    End While
                Catch ex As OperationCanceledException
                    pilot.Stop(0)
                    Throw
                Catch ex As BridgeException
                    pilot.Stop(0)
                    Throw
                End Try
                pilot.Stop(0)
                Throw New BridgeException(
                    "Capture 在跑，但 bridge 沒有回應。最常見的原因是**上次崩潰之後**" & vbLf &
                    "啟動時的「Capture Custom Launch」安全模式對話框被選了 YES" & vbLf &
                    "（Skip Custom TCL scripts），那會安靜地停用 autoload。" & vbLf &
                    "請關掉 Capture 再讓本程式重開，或確認 install 有做過。")
            End If

            If BridgeAlive() Then Throw New BridgeException(PortTakenMessage())
            RequireOwnShim(want)
            Print("啟動 Capture：" & wantExe)
            Dim launched As Integer
            Try
                launched = LaunchCapture(wantExe)
            Catch ex As Exception When Not IsCancel(ex)
                Throw New BridgeException(LaunchFailMessage(wantExe))
            End Try
            Dim sw2 = Stopwatch.StartNew()
            Try
                While sw2.Elapsed.TotalSeconds < waitS
                    If pilot Is Nothing AndAlso RootCapturePids().Contains(launched) Then
                        pilot = NewCapturePilot(launched, projectType)
                        pilot.Start()
                    End If
                    If pilot IsNot Nothing AndAlso BridgeAlive() Then
                        BindPeer(launched, want, pilot)
                        Return New CaptureSession(launched, pilot)
                    End If
                    Pause(2000)
                End While
            Catch ex As OperationCanceledException
                If pilot IsNot Nothing Then pilot.Stop(0)
                Throw
            Catch ex As BridgeException
                If pilot IsNot Nothing Then pilot.Stop(0)
                Throw
            End Try
            If pilot IsNot Nothing Then pilot.Stop(0)
            Throw New BridgeException("Capture 啟動了，但 bridge 在 " & Py.Fixed(waitS, 0) & " 秒內沒有回應")
        End Function

        ''' <summary>
        ''' EnsureBridge 的 --root 多載（1.2.0）。root 是 Nothing 時等於 EnsureBridge(projectType)。
        ''' 測試的替換點 EnsureBridgeFn 也拿得到 root，但入口檢查與對端綁定照樣要過，不能被它繞過。
        ''' </summary>
        Public Shared Function EnsureBridge(projectType As String, root As String) As CaptureSession
            If root Is Nothing Then Return EnsureBridge(projectType)
            If Seams.EnsureBridgeFn IsNot Nothing Then
                Dim full = PrecheckRoot(root)
                Dim s = Seams.EnsureBridgeFn(projectType, full)
                BindPeer(s.Pid, full, s.Pilot)
                Return s
            End If
            Return EnsureBridgeRoot(projectType, root)
        End Function

    End Class

End Namespace
