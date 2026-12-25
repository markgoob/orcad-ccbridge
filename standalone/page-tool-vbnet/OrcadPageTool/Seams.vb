Option Strict On
Option Explicit On

Imports System.Diagnostics
Imports System.Net.Sockets

Namespace OrcadPageTool

    ''' <summary>
    ''' 測試用的私有注入點（Friend，只對 InternalsVisibleTo 的測試組件與 exe 可見）。
    ''' 全部預設 Nothing，代表走真正的實作；出貨的程式碼從不設定它們。
    ''' 對應 Python 測試裡的 monkeypatch 目標。
    ''' </summary>
    Friend NotInheritable Class Seams

        Private Sub New()
        End Sub

        ' ---- bridge ----
        ''' <summary>(host, port, timeoutMs) -&gt; 已連上的 Socket。對應 socket.create_connection。</summary>
        Friend Shared ConnectFn As Func(Of String, Integer, Integer, Socket)
        Friend Shared PortOverride As Integer?
        Friend Shared TclFn As Func(Of String, Double, String)
        Friend Shared BridgeAliveFn As Func(Of Double, Boolean)

        ' ---- 行程與系統資訊 ----
        ''' <summary>攔截 netstat／taskkill 的啟動資訊並回傳假的 stdout（Windows 內建工具的測試用）。</summary>
        Friend Shared RunHelperFn As Func(Of ProcessStartInfo, String)
        Friend Shared CaptureCandidatesFn As Func(Of List(Of CaptureCandidate))
        Friend Shared CapturePidsFn As Func(Of List(Of Integer))
        Friend Shared BridgePidFn As Func(Of Integer)
        ''' <summary>ProcessExe 的替換點（prune --root 的對端與安裝根目錄檢查測試用）。</summary>
        Friend Shared ProcessExeFn As Func(Of Integer, String)
        ''' <summary>LaunchCapture 的替換點：回傳假的 PID，不啟動任何行程（prune --root 測試用）。</summary>
        Friend Shared LaunchCaptureFn As Func(Of String, Integer)
        Friend Shared KillCaptureFn As Func(Of Integer, Double, Boolean)
        ''' <summary>CloseCapture 的替換點（pid, pilot, timeout）；回 True＝行程真的結束了。</summary>
        Friend Shared CloseCaptureFn As Func(Of Integer, DialogPilot, Double, Boolean)
        ''' <summary>那個 PID 有沒有開著「要不要存檔」的問句（關閉流程的測試用）。</summary>
        Friend Shared SavePromptFn As Func(Of Integer, Boolean)
        ''' <summary>取代 EnumWindows（拿到同一個 callback）；回 False＝列舉失敗（測試用）。</summary>
        Friend Shared EnumWindowsFn As Func(Of NativeMethods.EnumWindowsProc, Boolean)
        ''' <summary>改寫 ProcessRef 查詢 handle 的結果：(PID, WaitForSingleObject 實際回的值) -&gt; 要用的值（測試用）。</summary>
        Friend Shared WaitResultFn As Func(Of Integer, UInteger, UInteger)
        ''' <summary>取代 KillCapture 與 CloseCapture 等待溫和關閉的秒數（測試用）。</summary>
        Friend Shared CloseTimeoutS As Double?
        ''' <summary>任何真正的行程（Capture、pstswp）啟動之前呼叫，參數是執行檔路徑。拋例外就不啟動。</summary>
        Friend Shared LaunchHook As Action(Of String)

        ' ---- 安裝 ----
        Friend Shared FindInstallsFn As Func(Of List(Of CaptureInstall))
        Friend Shared InstallPatterns As String()
        Friend Shared InstallDirOverride As String
        Friend Shared AssemblyDirOverride As String
        Friend Shared InstallFn As Func(Of String, Boolean, Boolean, String)
        ''' <summary>(projectType, root)；root 是 Nothing（不指定）或已經通過入口檢查的 --root。給了 root 時回傳的對端照樣要通過綁定。</summary>
        Friend Shared EnsureBridgeFn As Func(Of String, String, CaptureSession)
        Friend Shared EnsureCaptureFn As Func(Of String, Double, String, String, CaptureSession)

        ' ---- 檔案 ----
        Friend Shared CopyFileFn As Action(Of String, String)
        Friend Shared CreateDirectoryFn As Action(Of String)
        Friend Shared Md5Fn As Func(Of String, String)
        Friend Shared TempNameFn As Func(Of String)
        Friend Shared TempCreatedHook As Action(Of String)

        ' ---- 高階流程（netlist 分支與 CLI 測試）----
        ''' <summary>(dsn, pattern, withStats, projectType, keepOpen, root)</summary>
        Friend Shared ScanFn As Func(Of String, String, Boolean, String, Boolean, String, List(Of Page))
        Friend Shared PruneImplFn As Func(Of PruneArgs, PruneReport)
        Friend Shared PruneFn As Func(Of PruneArgs, PruneReport)
        Friend Shared NetlistForPruneFn As Func(Of String, String, String, String, Boolean, NetlistReport)
        Friend Shared NetlistFn As Func(Of String, String, String, String, NetlistReport)

        ' ---- 對話框 ----
        Friend Shared PressHook As Action(Of Dialog, Integer)

        ' ---- 互動輸入 ----
        Friend Shared ReadLineFn As Func(Of String)

        ' ---- 用完即棄（prune --ephemeral，1.3.0）----
        ''' <summary>取代 %LOCALAPPDATA%（一次性檔裡的 LOCALAPPDATA）。</summary>
        Friend Shared LocalAppDataOverride As String
        ''' <summary>取代 USERDOMAIN\USERNAME。</summary>
        Friend Shared CurrentUserFn As Func(Of String)
        ''' <summary>取代目前使用者的 SID 字串。</summary>
        Friend Shared CurrentUserSidFn As Func(Of String)
        ''' <summary>路徑 -&gt; 擁有者 SID 字串（讀不到回 Nothing）。</summary>
        Friend Shared OwnerSidFn As Func(Of String, String)
        ''' <summary>資料夾 -&gt; 可以寫入它的一般使用者群組名稱（讀不到 ACL 回 Nothing）。</summary>
        Friend Shared LooseWritersFn As Func(Of String, List(Of String))
        ''' <summary>PID -&gt; 這個 PID 在聽 bridge port 的本機位址（例如 127.0.0.1:9925）。</summary>
        Friend Shared ListenerAddrsFn As Func(Of Integer, List(Of String))
        Friend Shared NowUnixFn As Func(Of Long)
        Friend Shared NonceFn As Func(Of String)
        ''' <summary>一次性檔經由 handle 讀到的最終路徑，交給測試改寫（模擬資料夾被調包）。</summary>
        Friend Shared OnceFinalPathFn As Func(Of String, String)
        ''' <summary>
        ''' 一次性檔寫入的故障注入：("write", 要寫的位元組) 與 ("readback", 讀回的位元組)，回傳實際使用的位元組；
        ''' 拋 IOException 就模擬寫入或讀回失敗。
        ''' </summary>
        Friend Shared OnceFaultFn As Func(Of String, Byte(), Byte())
        ''' <summary>bridge 回應之後的檢查失敗時，關閉本次啟動的 Capture（pid, pilot）；回 True＝行程真的結束了。</summary>
        Friend Shared CloseLaunchedFn As Func(Of Integer, DialogPilot, Boolean)
        ''' <summary>從握住的 handle 讀到的執行檔路徑（pid, 實際讀到的）-&gt; 要用的路徑（CloseLaunched 與 install 驗證的測試用）。</summary>
        Friend Shared HeldImageFn As Func(Of Integer, String, String)
        ''' <summary>CloseLaunched 裡取代 CloseCapture 的呼叫（只在 --ephemeral 的關閉路徑使用；測試用）。</summary>
        Friend Shared EphCloseCaptureFn As Func(Of Integer, DialogPilot, Boolean)

        Friend Shared Sub Reset()
            ConnectFn = Nothing
            PortOverride = Nothing
            TclFn = Nothing
            BridgeAliveFn = Nothing
            RunHelperFn = Nothing
            CaptureCandidatesFn = Nothing
            CapturePidsFn = Nothing
            BridgePidFn = Nothing
            ProcessExeFn = Nothing
            LaunchCaptureFn = Nothing
            KillCaptureFn = Nothing
            CloseCaptureFn = Nothing
            SavePromptFn = Nothing
            EnumWindowsFn = Nothing
            WaitResultFn = Nothing
            CloseTimeoutS = Nothing
            LaunchHook = Nothing
            FindInstallsFn = Nothing
            InstallPatterns = Nothing
            InstallDirOverride = Nothing
            AssemblyDirOverride = Nothing
            InstallFn = Nothing
            EnsureBridgeFn = Nothing
            EnsureCaptureFn = Nothing
            CopyFileFn = Nothing
            CreateDirectoryFn = Nothing
            Md5Fn = Nothing
            TempNameFn = Nothing
            TempCreatedHook = Nothing
            ScanFn = Nothing
            PruneImplFn = Nothing
            PruneFn = Nothing
            NetlistForPruneFn = Nothing
            NetlistFn = Nothing
            PressHook = Nothing
            ReadLineFn = Nothing
            LocalAppDataOverride = Nothing
            CurrentUserFn = Nothing
            CurrentUserSidFn = Nothing
            OwnerSidFn = Nothing
            LooseWritersFn = Nothing
            ListenerAddrsFn = Nothing
            NowUnixFn = Nothing
            NonceFn = Nothing
            OnceFinalPathFn = Nothing
            OnceFaultFn = Nothing
            CloseLaunchedFn = Nothing
            HeldImageFn = Nothing
            EphCloseCaptureFn = Nothing
            PageTool.CancelToken = Threading.CancellationToken.None
            PageTool.ClearBoundPeer()
        End Sub

    End Class

    ''' <summary>Prune／_prune_impl 的參數包（注入點用）。</summary>
    Friend NotInheritable Class PruneArgs
        Friend Dsn As String
        Friend Pattern As String
        Friend Save As Boolean
        Friend Backup As Boolean
        Friend ProjectType As String
        Friend Verbose As Boolean
        Friend KeepOpen As Boolean
        Friend Netlist As Boolean
        Friend NetlistDir As String
        Friend NetlistCfg As String
        ''' <summary>prune --root；Nothing＝不指定。</summary>
        Friend Root As String
        ''' <summary>prune --ephemeral（1.3.0）；需要 Root。</summary>
        Friend Ephemeral As Boolean
    End Class

    ''' <summary>CapturePids 的候選行程（注入點用，候選行程篩選的測試）。</summary>
    Friend NotInheritable Class CaptureCandidate
        Friend Pid As Integer
        Friend SessionId As Integer
        Friend ImagePath As String

        Friend Sub New(pid As Integer, sessionId As Integer, imagePath As String)
            Me.Pid = pid
            Me.SessionId = sessionId
            Me.ImagePath = imagePath
        End Sub
    End Class

End Namespace
