Option Strict On
Option Explicit On

Imports System.Globalization
Imports System.IO
Imports System.Security.AccessControl
Imports System.Security.Cryptography
Imports System.Security.Principal
Imports System.Text
Imports System.Text.RegularExpressions

Namespace OrcadPageTool

    ''' <summary>
    ''' prune --ephemeral（1.3.0，用完即棄）。只在給了 --ephemeral（一定搭配 --root）時使用；不給時走原本的流程。
    ''' 不放常駐 shim：每次啟動 Capture 之前在 capAutoLoad 寫一個只用一次的檔，bridge 回應後立刻刪掉。
    ''' 訊息文字、分類表與一次性檔的位元組都與 Python 版（orcad_page_tool.py 的 prune --ephemeral 區塊）相同。
    ''' </summary>
    Partial Public NotInheritable Class PageTool

        ''' <summary>一次性檔第一行的標記。</summary>
        Public Const OnceMarker As String = "ORCAD_PAGE_TOOL_ONCE_V1"
        ''' <summary>一次性檔的有效期限（秒）。</summary>
        Friend Const OnceLifetimeS As Integer = 600
        Friend Const OncePrefix As String = "orcad_page_tool_once_"
        Friend Shared ReadOnly OnceNameRe As New Regex("\Aorcad_page_tool_once_[0-9a-f]{16}\.tcl\z", RegexOptions.CultureInvariant)

        Private Const SidAdministrators As String = "S-1-5-32-544"
        Private Const SidSystem As String = "S-1-5-18"
        Private Const SidTrustedInstaller As String = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"

        ''' <summary>可寫 capAutoLoad 就要警告的一般使用者群組（SID, 名稱），依這個順序列出。</summary>
        Private Shared ReadOnly LooseGroups As String(,) = {
            {"S-1-5-32-545", "Users"},
            {"S-1-5-11", "Authenticated Users"},
            {"S-1-1-0", "Everyone"}}

        ''' <summary>算「可以寫入」的權限位元：WriteData／AddFile、AppendData／AddSubdirectory、WRITE_DAC、WRITE_OWNER、GENERIC_WRITE、GENERIC_ALL。</summary>
        Private Const LooseWriteMask As Integer = &H2 Or &H4 Or &H40000 Or &H80000 Or &H40000000 Or &H10000000

        ' ---- 環境值 ----

        ''' <summary>%LOCALAPPDATA%（Capture 會繼承同一個值）；沒有設時回 Nothing。</summary>
        Friend Shared Function LocalAppData() As String
            If Seams.LocalAppDataOverride IsNot Nothing Then Return Seams.LocalAppDataOverride
            Dim v = Environment.GetEnvironmentVariable("LOCALAPPDATA")
            Return If(String.IsNullOrEmpty(v), Nothing, v)
        End Function

        ''' <summary>USERDOMAIN\USERNAME；任一個沒有設時回 Nothing。</summary>
        Friend Shared Function CurrentUserName() As String
            If Seams.CurrentUserFn IsNot Nothing Then Return Seams.CurrentUserFn()
            Dim d = Environment.GetEnvironmentVariable("USERDOMAIN")
            Dim u = Environment.GetEnvironmentVariable("USERNAME")
            If String.IsNullOrEmpty(d) OrElse String.IsNullOrEmpty(u) Then Return Nothing
            Return d & "\" & u
        End Function

        Friend Shared Function CurrentUserSid() As String
            If Seams.CurrentUserSidFn IsNot Nothing Then Return Seams.CurrentUserSidFn()
            Using id = WindowsIdentity.GetCurrent()
                Return If(id.User Is Nothing, Nothing, id.User.Value)
            End Using
        End Function

        Friend Shared Function NowUnix() As Long
            If Seams.NowUnixFn IsNot Nothing Then Return Seams.NowUnixFn()
            Return DateTimeOffset.UtcNow.ToUnixTimeSeconds()
        End Function

        ''' <summary>16 位小寫十六進位的 nonce，取自 CSPRNG。</summary>
        Friend Shared Function NewNonce() As String
            If Seams.NonceFn IsNot Nothing Then Return Seams.NonceFn()
            Dim b(7) As Byte
            Using rng = RandomNumberGenerator.Create()
                rng.GetBytes(b)
            End Using
            Return BitConverter.ToString(b).Replace("-", "").ToLowerInvariant()
        End Function

        ' ---- 擁有者與 ACL ----

        ''' <summary>擁有者 SID 字串；讀不到回 Nothing。呼叫前要先確認它不是 reparse point。</summary>
        Friend Shared Function OwnerSid(p As String) As String
            If Seams.OwnerSidFn IsNot Nothing Then Return Seams.OwnerSidFn(p)
            Try
                Dim sec As FileSystemSecurity
                If Directory.Exists(p) Then
                    sec = Directory.GetAccessControl(p, AccessControlSections.Owner)
                Else
                    sec = File.GetAccessControl(p, AccessControlSections.Owner)
                End If
                Dim o = sec.GetOwner(GetType(SecurityIdentifier))
                Return If(o Is Nothing, Nothing, o.Value)
            Catch ex As Exception When Not IsCancel(ex)
                Return Nothing
            End Try
        End Function

        ''' <summary>
        ''' 資料夾的 DACL 裡，允許 Users、Authenticated Users 或 Everyone 寫入（建立檔案、附加、改權限、改擁有者）的群組名稱，
        ''' 依固定順序。只看適用於資料夾本身的 ACE（略過 INHERIT_ONLY），拒絕的 ACE 不扣除（寧可多警告）。
        ''' 沒有 DACL（null DACL）等於 Everyone 可寫。讀不到 ACL 回 Nothing。
        ''' </summary>
        Friend Shared Function LooseWriters(dir As String) As List(Of String)
            If Seams.LooseWritersFn IsNot Nothing Then Return Seams.LooseWritersFn(dir)
            Dim hit As New HashSet(Of String)(StringComparer.Ordinal)
            Try
                Dim sec = Directory.GetAccessControl(dir, AccessControlSections.Access)
                Dim raw As New RawSecurityDescriptor(sec.GetSecurityDescriptorBinaryForm(), 0)
                If raw.DiscretionaryAcl Is Nothing Then
                    hit.Add("S-1-1-0")
                Else
                    For Each ace As GenericAce In raw.DiscretionaryAcl
                        Dim k = TryCast(ace, KnownAce)
                        If k Is Nothing Then Continue For
                        If ace.AceType <> AceType.AccessAllowed Then Continue For
                        If (ace.AceFlags And AceFlags.InheritOnly) = AceFlags.InheritOnly Then Continue For
                        If (k.AccessMask And LooseWriteMask) = 0 Then Continue For
                        hit.Add(k.SecurityIdentifier.Value)
                    Next
                End If
            Catch ex As Exception When Not IsCancel(ex)
                Return Nothing
            End Try
            Dim out As New List(Of String)
            For i = 0 To LooseGroups.GetLength(0) - 1
                If hit.Contains(LooseGroups(i, 0)) Then out.Add(LooseGroups(i, 1))
            Next
            Return out
        End Function

        Private Shared Function TrustedOwner(sid As String, me_ As String) As Boolean
            If sid Is Nothing Then Return False
            Return sid = me_ OrElse sid = SidAdministrators OrElse sid = SidSystem OrElse sid = SidTrustedInstaller
        End Function

        ''' <summary>Capture 會 source 的 *.tcl：副檔名不分大小寫以 .tcl 開頭（含 Windows 萬用字元會比到的 .tclx 之類，寧可多查）。</summary>
        Friend Shared Function IsTclName(name As String) As Boolean
            Dim dot = name.LastIndexOf("."c)
            If dot < 0 Then Return False
            Return name.Substring(dot).StartsWith(".tcl", StringComparison.OrdinalIgnoreCase)
        End Function

        ' ---- 訊息（與 Python 版逐字相同）----

        Friend Shared Function EphemeralNeedsRootMessage() As String
            Return "--ephemeral 需要搭配 --root（只對指定的那一套 Cadence 寫一次性檔）"
        End Function

        Private Shared Function EphemeralRunningMessage(pids As List(Of Integer)) As String
            Return "--ephemeral 只用自己啟動的 Capture，請先關掉 Capture。" & vbLf &
                   "這個工作階段有 Capture 在跑（PID " & Py.ReprInts(pids) & "），不接上它、不寫任何檔案。"
        End Function

        Private Shared Function NotCompatibleShimMessage(shim As String) As String
            Return "--root 指定的安裝已經有 capbridgeInit.tcl，但它不在相容清單上，不使用也不覆蓋：" & vbLf &
                   "  " & shim & vbLf &
                   "--ephemeral 只接受內容與你這個帳號的 shim 逐位元組相同的檔案。請保留它，改用別的安裝，或請它的主人移除。"
        End Function

        Private Shared Function OursOtherTargetMessage(shim As String) As String
            Return "--root 指定的安裝的 capbridgeInit.tcl 帶有本工具的標記，但內容與你這個帳號會寫的不同" & vbLf &
                   "（可能載入別的帳號或別的位置的 payload，或被改過），不使用也不覆蓋：" & vbLf &
                   "  " & shim & vbLf &
                   "確定是本工具留下的，請由安裝它的帳號執行 uninstall --root 移除。"
        End Function

        Private Shared Function UnreadableShimMessage(shim As String) As String
            Return "--root 指定的安裝的 capbridgeInit.tcl 讀不到、是資料夾，或是 junction／符號連結（reparse point），" & vbLf &
                   "無法判斷它是誰的，拒絕使用：" & vbLf & "  " & shim
        End Function

        Private Shared Function AutoloadEntryMessage(p As String, why As String) As String
            Return "capAutoLoad 裡的這個 .tcl " & why & "，Capture 啟動時會執行它，拒絕使用這一套安裝：" & vbLf & "  " & p
        End Function

        Private Shared Function OnceValueMessage(what As String, v As String) As String
            Return "一次性檔要寫入的" & what & "含有無法安全寫進 Tcl 的字元" &
                   "（只接受 ASCII，不能有大括號、| 或結尾的反斜線），拒絕執行：" & v
        End Function

        ' ---- shim 的分類（取代 --ephemeral 時的 RequireOwnShim）----

        ''' <summary>
        ''' capbridgeInit.tcl 的內容分類：ours（逐位元組等於本帳號的 shim）、ours_other（帶本工具標記但不是本帳號的 shim）、
        ''' foreign（其他，包含別的工具寫的 shim，一律拒絕）。
        ''' </summary>
        Friend Shared Function ClassifyShimBytes(b As Byte()) As String
            If b.SequenceEqual(New UTF8Encoding(False).GetBytes(ShimBody(InstalledTcl))) Then Return "ours"
            If New UTF8Encoding(False, False).GetString(b).Contains(ShimMarker) Then Return "ours_other"
            Return "foreign"
        End Function

        ''' <summary>
        ''' --ephemeral 的 shim 判定：none、ours、ours_other、foreign、
        ''' unreadable（讀不到、資料夾、reparse point）。不跟隨連結。
        ''' </summary>
        Friend Shared Function EphemeralShimState(root As String) As String
            Dim shim = Path.Combine(root, ShimRel)
            Select Case ReparseState(shim)
                Case 0 : Return "none"
                Case 1
                Case Else : Return "unreadable"
            End Select
            If Directory.Exists(shim) Then Return "unreadable"
            Dim b As Byte()
            Try
                b = File.ReadAllBytes(shim)
            Catch ex As Exception When Not IsCancel(ex)
                Return "unreadable"
            End Try
            Return ClassifyShimBytes(b)
        End Function

        ''' <summary>capAutoLoad 裡每一個 *.tcl 都要是一般檔，擁有者是目前使用者、Administrators、SYSTEM 或 TrustedInstaller。</summary>
        Friend Shared Sub CheckAutoloadTclOwners(autoload As String)
            Dim entries As String()
            Try
                entries = Directory.GetFileSystemEntries(autoload)
            Catch ex As Exception When Not IsCancel(ex)
                Throw New BridgeException("無法列出 capAutoLoad 的內容，拒絕執行：" & vbLf & "  " & autoload)
            End Try
            Dim me_ = CurrentUserSid()
            For Each e In entries.OrderBy(Function(x) x, StringComparer.Ordinal)
                If Not IsTclName(Path.GetFileName(e)) Then Continue For
                If ReparseState(e) <> 1 OrElse Directory.Exists(e) Then
                    Throw New BridgeException(AutoloadEntryMessage(e, "不是一般檔案（資料夾、junction 或符號連結）"))
                End If
                Dim owner = OwnerSid(e)
                If owner Is Nothing Then Throw New BridgeException(AutoloadEntryMessage(e, "讀不到擁有者"))
                If Not TrustedOwner(owner, me_) Then
                    Throw New BridgeException(AutoloadEntryMessage(e, "的擁有者（" & owner & "）不是你、Administrators、SYSTEM 或 TrustedInstaller"))
                End If
            Next
        End Sub

        ''' <summary>一次性檔要寫入的值：ASCII 可列印字元，不能有大括號與 |，不能以反斜線結尾。合法回 Nothing。</summary>
        Friend Shared Function OnceValueProblem(v As String) As String
            If String.IsNullOrEmpty(v) Then Return "空的"
            For Each c In v
                If AscW(c) < &H20 OrElse AscW(c) > &H7E Then Return "非 ASCII"
                If c = "{"c OrElse c = "}"c OrElse c = "|"c Then Return "特殊字元"
            Next
            If v.EndsWith("\", StringComparison.Ordinal) Then Return "結尾的反斜線"
            Return Nothing
        End Function

        ''' <summary>%LOCALAPPDATA% 轉成正斜線（寫進一次性檔、與 Capture 端的 $env(LOCALAPPDATA) 比對）。</summary>
        Private Shared Function LadForTcl() As String
            Dim lad = LocalAppData()
            Return If(lad Is Nothing, Nothing, lad.Replace("\"c, "/"c))
        End Function

        ''' <summary>payload 與一次性檔要寫入的值都能安全使用；不行就拋 BridgeException。</summary>
        Private Shared Sub CheckEphemeralValues()
            Dim installed = InstalledTcl
            If HasBrace(installed.Replace("\", "/")) Then Throw New BridgeException(PayloadBraceMessage(installed))
            If installed.Any(Function(c) AscW(c) > &H7E OrElse AscW(c) < &H20) Then
                Throw New BridgeException("payload 路徑含有非 ASCII 字元，Capture 用系統字碼頁讀檔時會讀錯，拒絕執行：" & installed)
            End If
            Dim lad = LocalAppData()
            If lad Is Nothing Then Throw New BridgeException("讀不到 LOCALAPPDATA，無法寫一次性檔，拒絕執行。")
            Dim fullInstalled = Py.TryAbspath(installed)
            Dim expected = Py.TryAbspath(Path.Combine(lad, "OrcadPageTool", "capbridge.tcl"))
            If fullInstalled Is Nothing OrElse expected Is Nothing OrElse Py.Normcase(fullInstalled) <> Py.Normcase(expected) Then
                Throw New BridgeException("payload 的位置不在 %LOCALAPPDATA%\OrcadPageTool，一次性檔找不到它，拒絕執行：" & installed)
            End If
            Dim user = CurrentUserName()
            If user Is Nothing Then Throw New BridgeException("讀不到 USERDOMAIN 或 USERNAME，無法寫一次性檔，拒絕執行。")
            If OnceValueProblem(user) IsNot Nothing Then Throw New BridgeException(OnceValueMessage("使用者名稱", user))
            ' 結尾的 \ 或 / 要看轉換成正斜線之前的原始值
            If lad.EndsWith("\", StringComparison.Ordinal) OrElse lad.EndsWith("/", StringComparison.Ordinal) Then
                Throw New BridgeException(OnceValueMessage(" LOCALAPPDATA ", lad))
            End If
            Dim ladFwd = LadForTcl()
            If OnceValueProblem(ladFwd) IsNot Nothing OrElse ladFwd.Contains("\") Then
                Throw New BridgeException(OnceValueMessage(" LOCALAPPDATA ", ladFwd))
            End If
        End Sub

        ''' <summary>
        ''' prune --ephemeral 的入口檢查（在備份、payload、一次性檔與 Capture 之前）。只讀不寫；回傳正規化後的 root。
        ''' warn=True 時才印 capAutoLoad 權限的警告（同一次啟動只印一次）。不通過拋 BridgeException（結束碼 2）。
        ''' </summary>
        Friend Shared Function PrecheckEphemeral(root As String, warn As Boolean) As String
            ClearBoundPeer()
            Dim full = ValidateRoot(root)
            Dim pids = RootCapturePids()
            If pids.Count > 0 Then Throw New BridgeException(EphemeralRunningMessage(pids))
            If BridgeAlive() Then Throw New BridgeException(PortTakenMessage())
            Dim autoload = Path.Combine(full, AutoloadRel)
            If Not Directory.Exists(autoload) Then Throw New BridgeException("autoload 目錄不存在：" & autoload)
            CheckEphemeralValues()
            Dim shim = Path.Combine(full, ShimRel)
            Select Case EphemeralShimState(full)
                Case "none", "ours"
                Case "ours_other"
                    Throw New BridgeException(OursOtherTargetMessage(shim))
                Case "foreign"
                    Throw New BridgeException(NotCompatibleShimMessage(shim))
                Case Else
                    Throw New BridgeException(UnreadableShimMessage(shim))
            End Select
            CheckAutoloadTclOwners(autoload)
            If warn Then
                Dim loose = LooseWriters(autoload)
                If loose Is Nothing Then
                    Print("  ⚠ 讀不到 capAutoLoad 的權限設定，沒有檢查一般使用者能不能寫入：" & autoload)
                ElseIf loose.Count > 0 Then
                    Print("  ⚠ 警告：capAutoLoad 一般使用者也能寫入（" & String.Join("、", loose) & "）：" & autoload)
                    Print("    同一台電腦的其他帳號可以在這裡放 Tcl，任何人下次啟動這套 Capture 都會執行它。" &
                          "本工具照常執行；建議請 IT 收回一般使用者的寫入權。")
                End If
            End If
            Return full
        End Function

        ' ---- 殘留清理與舊的常駐 shim ----

        Private NotInheritable Class OnceHeader
            Friend Expires As Long
            Friend Name As String
            Friend User As String
            Friend Lad As String
        End Class

        ''' <summary>一次性檔的前兩行；格式不對、不是 ASCII 或讀不到回 Nothing。只讀前 4096 位元組。</summary>
        Private Shared Function ReadOnceHeader(p As String) As OnceHeader
            Dim b As Byte()
            Try
                Using fs As New FileStream(p, FileMode.Open, FileAccess.Read, FileShare.Read)
                    Dim buf(4095) As Byte
                    Dim n = 0
                    While n < buf.Length
                        Dim r = fs.Read(buf, n, buf.Length - n)
                        If r = 0 Then Exit While
                        n += r
                    End While
                    ReDim Preserve buf(n - 1)
                    b = buf
                End Using
            Catch ex As Exception When Not IsCancel(ex)
                Return Nothing
            End Try
            If b.Any(Function(x) x > &H7E) Then Return Nothing
            Dim text = Encoding.ASCII.GetString(b)
            Dim lines = text.Split({vbCrLf}, StringSplitOptions.None)
            If lines.Length < 3 OrElse lines(0) <> "# " & OnceMarker Then Return Nothing
            Dim m = Regex.Match(lines(1), "\A# expires=([0-9]{1,18})\|name=([^|]*)\|user=([^|]*)\|lad=([^|]*)\z", RegexOptions.CultureInvariant)
            If Not m.Success Then Return Nothing
            Return New OnceHeader With {
                .Expires = Long.Parse(m.Groups(1).Value, CultureInfo.InvariantCulture),
                .Name = m.Groups(2).Value, .User = m.Groups(3).Value, .Lad = m.Groups(4).Value}
        End Function

        ''' <summary>
        ''' 開始前清掉同一個 capAutoLoad 裡過期、屬於自己的一次性檔。全部條件都要符合才刪：檔名完全符合、一般檔、
        ''' 擁有者是目前使用者、第二行的使用者是目前使用者、第二行的檔名就是它自己、已過期。其他的不動。回傳刪掉的路徑。
        ''' </summary>
        Friend Shared Function CleanStaleOnce(autoload As String) As List(Of String)
            Dim removed As New List(Of String)
            Dim entries As String()
            Try
                entries = Directory.GetFileSystemEntries(autoload)
            Catch ex As Exception When Not IsCancel(ex)
                Return removed
            End Try
            Dim me_ = CurrentUserSid()
            Dim user = CurrentUserName()
            Dim now = NowUnix()
            For Each e In entries.OrderBy(Function(x) x, StringComparer.Ordinal)
                Dim name = Path.GetFileName(e)
                If Not OnceNameRe.IsMatch(name) Then Continue For
                If ReparseState(e) <> 1 OrElse Directory.Exists(e) Then Continue For
                Dim owner = OwnerSid(e)
                If owner Is Nothing OrElse owner <> me_ Then Continue For
                Dim h = ReadOnceHeader(e)
                If h Is Nothing OrElse h.Name <> name Then Continue For
                If user Is Nothing OrElse Not String.Equals(h.User, user, StringComparison.OrdinalIgnoreCase) Then Continue For
                If now <= h.Expires Then Continue For
                Try
                    File.Delete(e)
                    removed.Add(e)
                    Print("  清掉過期的一次性檔：" & e)
                Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                    Print("  ⚠ 過期的一次性檔刪不掉（它已經失效，不會再做任何事）：" & e)
                End Try
            Next
            Return removed
        End Function

        ''' <summary>只移除與本帳號 shim 逐位元組相同、不是 reparse point 的 capbridgeInit.tcl（不論哪一版裝的）；payload 資料夾保留。</summary>
        Friend Shared Function RemoveOldOwnShim(root As String) As Boolean
            Dim shim = Path.Combine(root, ShimRel)
            If EphemeralShimState(root) <> "ours" Then Return False
            Try
                File.Delete(shim)
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Print("  ⚠ 這個帳號用本工具裝的常駐 shim 刪不掉，它會留在原處：" & shim)
                Print("    之後每次啟動這套 Capture，仍會開 127.0.0.1:" & Inv(BridgePort) & "。要移除它，請執行" &
                      " orcad_page_tool.exe uninstall --root """ & root & """，或請系統管理員刪除這個檔案。")
                Return False
            End Try
            Print("  已移除這個帳號用本工具裝的常駐 shim（payload 資料夾保留）：" & shim)
            Return True
        End Function

        ''' <summary>照舊把 payload 安裝並核對到 %LOCALAPPDATA%\OrcadPageTool（不寫 shim，也不呼叫 InstallNew）。</summary>
        Private Shared Sub InstallPayloadOnly()
            Dim payload = PayloadBytes()
            If payload Is Nothing OrElse payload.Length = 0 Then
                Throw New BridgeException("找不到 capbridge.tcl（這個 DLL 建置時沒有把它嵌入）")
            End If
            Dim installed = InstalledTcl
            Try
                Directory.CreateDirectory(InstallDir)
                File.WriteAllBytes(installed, payload)
                If Py.Md5Hex(payload) <> Py.Md5File(installed) Then
                    Throw New BridgeException("capbridge.tcl 複製後 md5 不符，中止")
                End If
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                Throw New BridgeException("寫入 payload 時發生檔案錯誤，已中止：" & vbLf & "  " & installed)
            End Try
        End Sub

        ' ---- 一次性檔 ----

        ''' <summary>
        ''' 一次性檔的內容（ASCII、CRLF）。與 Python 版 _once_body() 位元組相同。
        ''' 載入時依序：比對身分與期限（不符就什麼都不做，也不刪）→ 只有檔名與資料夾都符合才自刪 →
        ''' ::ccb 還沒在聽才 source 本工具的 payload → 記下 ::orcad_page_tool_once(nonce|selfdelete|foreign_first|sourced|fp_at_load)。
        ''' 全部包在 catch 裡，不會擋住 Capture 啟動。
        ''' </summary>
        Public Shared Function OnceBody(name As String, user As String, lad As String, expires As Long) As String
            Dim e = expires.ToString(CultureInfo.InvariantCulture)
            Dim nonce = name
            If nonce.StartsWith(OncePrefix, StringComparison.Ordinal) Then nonce = nonce.Substring(OncePrefix.Length)
            If nonce.EndsWith(".tcl", StringComparison.Ordinal) Then nonce = nonce.Substring(0, nonce.Length - 4)
            Dim lines = {
                "# " & OnceMarker,
                "# expires=" & e & "|name=" & name & "|user=" & user & "|lad=" & lad,
                "# One-shot autoload file written by orcad_page_tool (prune --ephemeral) for a",
                "# single Capture start. It acts only for the account above, only until the",
                "# expiry time (Unix seconds), and only when sourced from capAutoLoad under its",
                "# own name; when it acts it deletes itself first. Safe to delete at any time.",
                "catch {apply {{} {",
                "    set name {" & name & "}",
                "    set user {" & user & "}",
                "    set lad {" & lad & "}",
                "    set expires " & e,
                "    set nonce {" & nonce & "}",
                "    if {![string equal -nocase $user ""$::env(USERDOMAIN)\\$::env(USERNAME)""]} { return }",
                "    if {![string equal -nocase $lad [string map {\\ /} $::env(LOCALAPPDATA)]]} { return }",
                "    if {[clock seconds] > $expires} { return }",
                "    set selfdelete skip",
                "    set me [info script]",
                "    if {[string equal $name [file tail $me]] && [string equal -nocase capAutoLoad [file tail [file dirname $me]]]} {",
                "        set selfdelete [catch {file delete -- $me}]",
                "    }",
                "    set listening 0",
                "    catch {",
                "        if {[info exists ::ccb::mListener] && $::ccb::mListener ne ""0"" && $::ccb::mListener ne """"} {",
                "            fconfigure $::ccb::mListener -sockname",
                "            set listening 1",
                "        }",
                "    }",
                "    set sourced 0",
                "    if {!$listening} {",
                "        set sourced [expr {![catch {uplevel #0 [list source [file join $lad OrcadPageTool capbridge.tcl]]}]}]",
                "    }",
                "    set n 0",
                "    set len 0",
                "    catch {",
                "        foreach p [info procs ::ccb::*] {",
                "            incr n",
                "            incr len [string length [info body $p]]",
                "        }",
                "    }",
                "    array unset ::orcad_page_tool_once",
                "    array set ::orcad_page_tool_once [list nonce $nonce selfdelete $selfdelete foreign_first $listening sourced $sourced fp_at_load ""$n/$len""]",
                "}}}"}
            Return String.Join(vbCrLf, lines) & vbCrLf
        End Function

        ''' <summary>GetFinalPathNameByHandle 的結果去掉 \\?\ 前綴；失敗回 Nothing。</summary>
        Private Shared Function FinalPathOf(h As Microsoft.Win32.SafeHandles.SafeFileHandle) As String
            Dim sb As New StringBuilder(1024)
            Dim n = NativeMethods.GetFinalPathNameByHandle(h, sb, sb.Capacity, 0)
            If n <= 0 Then Return Nothing
            If n >= sb.Capacity Then
                sb = New StringBuilder(n + 1)
                n = NativeMethods.GetFinalPathNameByHandle(h, sb, sb.Capacity, 0)
                If n <= 0 OrElse n >= sb.Capacity Then Return Nothing
            End If
            Dim s = sb.ToString()
            If s.StartsWith("\\?\UNC\", StringComparison.Ordinal) Then Return "\\" & s.Substring(8)
            If s.StartsWith("\\?\", StringComparison.Ordinal) Then Return s.Substring(4)
            Return s
        End Function

        ''' <summary>資料夾經由 handle 的最終路徑；失敗回 Nothing。</summary>
        Private Shared Function FinalPathOfDir(dir As String) As String
            Using h = NativeMethods.CreateFile(dir, NativeMethods.FILE_READ_ATTRIBUTES,
                                               NativeMethods.FILE_SHARE_READ Or NativeMethods.FILE_SHARE_WRITE Or NativeMethods.FILE_SHARE_DELETE,
                                               IntPtr.Zero, NativeMethods.OPEN_EXISTING, NativeMethods.FILE_FLAG_BACKUP_SEMANTICS, IntPtr.Zero)
                If h Is Nothing OrElse h.IsInvalid Then Return Nothing
                Return FinalPathOf(h)
            End Using
        End Function

        Private Shared Function OnceIoMessage(p As String) As String
            Return "在 capAutoLoad 寫入一次性檔時發生檔案錯誤（capAutoLoad 要可寫），已中止：" & vbLf & "  " & p
        End Function

        ''' <summary>
        ''' 以新建檔案（CreateNew）寫入一次性檔。寫入內容之前，經由 handle 確認它不是 reparse point，而且最終路徑正好是
        ''' capAutoLoad（同樣經由 handle 取得的最終路徑）底下的這個檔名。不符就不寫內容、刪掉剛建的空檔並拋例外。
        ''' 寫入內容失敗、讀回失敗或讀回不符時，也刪掉這次呼叫剛建立的檔（盡力而為，不蓋掉原本的錯誤）再拋例外。
        ''' 檔案本來就存在（CreateNew 失敗）時不是這次建立的，不刪。
        ''' </summary>
        Friend Shared Function WriteOnceFile(autoload As String, name As String, body As Byte()) As String
            Dim p = Path.Combine(autoload, name)
            Dim dirFinal = FinalPathOfDir(autoload)
            If dirFinal Is Nothing Then Throw New BridgeException(OnceIoMessage(p))
            Dim why As String = Nothing
            Dim created = False
            Try
                ' ReadWrite：GetFileInformationByHandle 需要讀取屬性的權限
                Using fs As New FileStream(p, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None)
                    created = True
                    Dim info As New NativeMethods.BY_HANDLE_FILE_INFORMATION()
                    Dim fin = FinalPathOf(fs.SafeFileHandle)
                    If Seams.OnceFinalPathFn IsNot Nothing Then fin = Seams.OnceFinalPathFn(fin)
                    If Not NativeMethods.GetFileInformationByHandle(fs.SafeFileHandle, info) Then
                        why = "讀不到剛建立的一次性檔的屬性"
                    ElseIf (info.dwFileAttributes And NativeMethods.FILE_ATTRIBUTE_REPARSE_POINT) <> 0 Then
                        why = "剛建立的一次性檔是 reparse point"
                    ElseIf fin Is Nothing OrElse Py.Normcase(fin) <> Py.Normcase(Path.Combine(dirFinal, name)) Then
                        why = "剛建立的一次性檔實際落在 capAutoLoad 以外的地方（" & If(fin, "查不到") & "）"
                    Else
                        Dim data = If(Seams.OnceFaultFn IsNot Nothing, Seams.OnceFaultFn("write", body), body)
                        fs.Write(data, 0, data.Length)
                    End If
                End Using
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                If created Then DeleteCreatedOnce(p)
                Throw New BridgeException(OnceIoMessage(p))
            End Try
            If why IsNot Nothing Then
                DeleteCreatedOnce(p)
                Throw New BridgeException(why & "，不寫入內容、不啟動 Capture：" & vbLf & "  " & p)
            End If
            Dim back As Byte()
            Try
                back = File.ReadAllBytes(p)
                If Seams.OnceFaultFn IsNot Nothing Then back = Seams.OnceFaultFn("readback", back)
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                DeleteCreatedOnce(p)
                Throw New BridgeException(OnceIoMessage(p))
            End Try
            If Not back.SequenceEqual(body) Then
                DeleteCreatedOnce(p)
                Throw New BridgeException("一次性檔寫入後讀回來不對：" & p)
            End If
            Return p
        End Function

        ''' <summary>刪掉這次呼叫剛建立的一次性檔（盡力而為；刪不掉不拋例外，讓原本的錯誤照常往外拋）。</summary>
        Private Shared Sub DeleteCreatedOnce(p As String)
            Try
                If ReparseState(p) <> 0 Then File.Delete(p)
            Catch ex As Exception When Not IsCancel(ex)
            End Try
        End Sub

        ''' <summary>
        ''' 刪除一次性檔（連結只刪連結本身）。回傳刪之前它還在不在。刪不掉時印出路徑與警告（同一個檔只印一次），
        ''' 不拋例外、不改結束碼：它到期後也會失效，下次執行時會被清掉。
        ''' </summary>
        Private Shared Function DeleteOnceQuiet(p As String, ByRef warned As Boolean) As Boolean
            If ReparseState(p) = 0 Then Return False
            Try
                File.Delete(p)
            Catch ex As Exception When Not IsCancel(ex)
                If Not warned Then
                    Print("  ⚠ 一次性檔刪不掉（" & Py.Fixed(OnceLifetimeS / 60.0, 0) & " 分鐘後自動失效，下次執行時會清掉）：" & p)
                    warned = True
                End If
            End Try
            Return True
        End Function

        ' ---- 接上之後 ----

        ''' <summary>netstat -ano（System32）裡這個 PID 在聽 bridge port 的本機位址，去掉重複、排序。</summary>
        Friend Shared Function ListenerAddrs(pid As Integer) As List(Of String)
            If Seams.ListenerAddrsFn IsNot Nothing Then Return Seams.ListenerAddrsFn(pid)
            Dim out = RunHelperQuiet(Sys32("netstat"), {"-ano"}, 20)
            Return ParseListenerAddrs(out, pid, BridgePort)
        End Function

        Friend Shared Function ParseListenerAddrs(netstatOut As String, pid As Integer, port As Integer) As List(Of String)
            Dim suffix = ":" & port.ToString(CultureInfo.InvariantCulture)
            Dim want = pid.ToString(CultureInfo.InvariantCulture)
            Dim found As New SortedSet(Of String)(StringComparer.Ordinal)
            For Each line In Py.SplitLines(If(netstatOut, ""))
                Dim f = Py.SplitWs(line)
                If f.Count >= 5 AndAlso f(0).ToUpperInvariant() = "TCP" AndAlso f(3).ToUpperInvariant() = "LISTENING" AndAlso
                   f(1).EndsWith(suffix, StringComparison.Ordinal) AndAlso f(4) = want Then
                    found.Add(f(1))
                End If
            Next
            Return found.ToList()
        End Function

        ''' <summary>bridge 的 listener 必須正好是 127.0.0.1:9925，這個 PID 沒有在別的位址聽同一個 port。</summary>
        Friend Shared Sub CheckListener(pid As Integer)
            Dim addrs = ListenerAddrs(pid)
            Dim want = BridgeHost & ":" & Inv(BridgePort)
            If addrs.Count = 1 AndAlso addrs(0) = want Then Return
            Throw New BridgeException(
                "bridge 的 listener 不是只有 " & want & "，不送出任何指令：" & vbLf &
                "  Capture：PID " & Inv(pid) & vbLf &
                "  在聽的位址：" & If(addrs.Count = 0, "查不到", String.Join(", ", addrs)))
        End Sub

        ''' <summary>經 bridge 讀回一次性檔記下的值與現在的 ::ccb 指紋（空白分隔的 key=value）。</summary>
        Friend Const OnceProbeScript As String =
            "set r {}; " &
            "if {[array exists ::orcad_page_tool_once]} {lappend r once.loaded=1; " &
            "foreach k {nonce selfdelete foreign_first sourced fp_at_load} {" &
            "if {[info exists ::orcad_page_tool_once($k)]} {lappend r once.$k=$::orcad_page_tool_once($k)} else {lappend r once.$k=-}}" &
            "} else {lappend r once.loaded=0}; " &
            "set n 0; set len 0; " &
            "catch {foreach p [info procs ::ccb::*] {incr n; incr len [string length [info body $p]]}}; " &
            "lappend r fp_now=$n/$len; join $r { }"

        ''' <summary>經 bridge 重新 source 本工具的 payload（花括號檢查沿用 Fwd），再確認 ::ccb::version 是 wire protocol v2。回傳 version。</summary>
        Private Shared Function ResourceOwnPayload() As String
            Dim payload = PayloadBytes()
            If payload Is Nothing OrElse Py.Md5Hex(payload) <> InstalledMd5(InstalledTcl) Then
                Throw New BridgeException("payload 跟這一版內嵌的 capbridge.tcl 不符（md5），不重新載入：" & InstalledTcl)
            End If
            Tcl("source {" & Fwd(InstalledTcl) & "}", 60)
            Dim ver = Tcl("::ccb::version", 30)
            If Not ver.Contains("wire protocol v2") Then
                Throw New BridgeException("重新載入本工具的 payload 之後，::ccb::version 不是 wire protocol v2，中止：" & ver)
            End If
            Return ver
        End Function

        Private Shared Function InstalledMd5(p As String) As String
            Try
                Return Py.Md5File(p)
            Catch ex As Exception When Not IsCancel(ex)
                Return ""
            End Try
        End Function

        ' ---- 啟動 ----

        ''' <summary>
        ''' prune --ephemeral 的啟動（第一次與 --save 重開都走這裡）：完整的入口檢查（含 PortTaken）→ 殘留清理 → 移除舊的常駐 shim →
        ''' 安裝並核對 payload → 新建一次性檔 → 啟動 root\tools\bin\Capture.exe → bridge 回應後立刻刪一次性檔 →
        ''' BindPeer → listener 必須正好是 127.0.0.1:9925 → 讀回 once 的值 → 重新 source 本工具的 payload → version 是 v2。
        ''' 不接上已經在跑的 Capture，不呼叫 InstallNew。一次性檔在 Finally 一律再刪一次。
        ''' bridge 回應之後的檢查失敗時，清理之後溫和關閉這次啟動的那個 PID（CloseCapture），
        ''' 結果附在原本的錯誤訊息後面。bridge 一直沒回應（例如授權對話框）與中斷（Ctrl+C）不關，照舊。
        ''' </summary>
        Friend Shared Function EnsureCaptureEphemeral(projectType As String, waitS As Double, root As String) As CaptureSession
            ForgetLaunched()
            Dim full = PrecheckEphemeral(root, True)
            Dim autoload = Path.Combine(full, AutoloadRel)
            Dim wantExe = Path.Combine(full, "tools", "bin", "Capture.exe")
            CleanStaleOnce(autoload)
            RemoveOldOwnShim(full)
            InstallPayloadOnly()
            Dim nonce = NewNonce()
            Dim name = OncePrefix & nonce & ".tcl"
            If Not OnceNameRe.IsMatch(name) Then Throw New BridgeException("nonce 的格式不對：" & nonce)
            Dim body = Encoding.ASCII.GetBytes(OnceBody(name, CurrentUserName(), LadForTcl(), NowUnix() + OnceLifetimeS))
            Dim once As String = Nothing
            Dim warned = False
            Dim pilot As DialogPilot = Nothing
            Dim launched As Integer = 0
            Dim answered = False
            Try
                once = WriteOnceFile(autoload, name, body)
                Print("一次性 autoload 檔：" & once)
                Print("啟動 Capture：" & wantExe)
                Try
                    launched = LaunchCapture(wantExe)
                Catch ex As Exception When Not IsCancel(ex)
                    Throw New BridgeException(LaunchFailMessage(wantExe))
                End Try
                Dim sw = Stopwatch.StartNew()
                While sw.Elapsed.TotalSeconds < waitS
                    If pilot Is Nothing AndAlso RootCapturePids().Contains(launched) Then
                        pilot = NewCapturePilot(launched, projectType)
                        pilot.Start()
                    End If
                    If pilot IsNot Nothing AndAlso BridgeAlive() Then
                        answered = True
                        ' bridge 回應之後立刻刪掉一次性檔，記下 page-tool 去刪時它還在不在
                        Dim present = DeleteOnceQuiet(once, warned)
                        BindPeer(launched, full, pilot)
                        CheckListener(launched)
                        Dim state = Tcl(OnceProbeScript, 30)
                        Dim ver = ResourceOwnPayload()
                        Print("  once: present_at_delete=" & If(present, "1", "0") & " " & state &
                              " listener=" & BridgeHost & ":" & Inv(BridgePort) & " version=" & ver)
                        If Not state.Contains("once.nonce=" & nonce) Then
                            Print("  ⚠ 讀不到這次一次性檔的 nonce：它可能沒有被 Capture 載入（bridge 由別的 shim 載入）。")
                        End If
                        Return New CaptureSession(launched, pilot)
                    End If
                    Pause(2000)
                End While
                Throw New BridgeException("Capture 啟動了，但 bridge 在 " & Py.Fixed(waitS, 0) & " 秒內沒有回應")
            Catch ex As Exception When TypeOf ex Is OperationCanceledException OrElse TypeOf ex Is BridgeException OrElse TypeOf ex Is CaptureException
                ClearBoundPeer()
                If pilot IsNot Nothing Then pilot.Stop(0)
                If Not answered OrElse IsCancel(ex) OrElse launched = 0 Then Throw
                If once IsNot Nothing Then DeleteOnceQuiet(once, warned)
                Dim note = CloseLaunchedNote(launched, pilot, full)
                If TypeOf ex Is CaptureException Then Throw New CaptureException(ex.Message & vbLf & note)
                Throw New BridgeException(ex.Message & vbLf & note, ex)
            Finally
                If once IsNot Nothing Then DeleteOnceQuiet(once, warned)
            End Try
        End Function

        ''' <summary>
        ''' bridge 回應之後的檢查失敗時：關閉這次啟動的那一個 PID，回傳附在錯誤訊息後面的一行說明。
        ''' 關閉期間按了 Ctrl+C：照樣以中斷結束。
        ''' </summary>
        Friend Shared Function CloseLaunchedNote(pid As Integer, pilot As DialogPilot, root As String) As String
            Dim closed = False
            Try
                closed = If(Seams.CloseLaunchedFn IsNot Nothing, Seams.CloseLaunchedFn(pid, pilot), CloseLaunched(pid, pilot, root))
            Catch ex As OperationCanceledException
                closed = False
            Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is InvalidOperationException OrElse
                                       TypeOf ex Is ComponentModel.Win32Exception
                closed = False
            End Try
            If CancelToken.IsCancellationRequested Then Throw New OperationCanceledException(CancelToken)
            If closed Then Return "已關閉本次啟動的 Capture（PID " & Inv(pid) & "）。"
            Return "⚠ 本次啟動的 Capture（PID " & Inv(pid) & "）沒有關掉，127.0.0.1:" & Inv(BridgePort) &
                   " 可能還開著。下次執行之前，請先關掉這個 Capture。"
        End Function

        Private Const ERROR_INVALID_PARAMETER As Integer = 87

        ''' <summary>握住的行程的執行檔完整路徑（QueryFullProcessImageName）；讀不到回空字串。</summary>
        Friend Shared Function HeldImage(hold As ProcessRef) As String
            Dim img = ""
            If hold.Handle IsNot Nothing AndAlso Not hold.Handle.IsInvalid AndAlso Not hold.Handle.IsClosed Then
                Dim size = 32768
                Dim buf As New StringBuilder(size)
                If NativeMethods.QueryFullProcessImageName(hold.Handle, 0, buf, size) Then img = buf.ToString()
            End If
            If Seams.HeldImageFn IsNot Nothing Then img = Seams.HeldImageFn(hold.Pid, img)
            Return img
        End Function

        ''' <summary>
        ''' 溫和關閉這次啟動的那一個 PID，其他 PID 一律不碰。回 True＝行程真的結束了（與 Python 版 _close_launched 相同）：
        ''' 先握住那個行程的 handle，一直握到最後，PID 不會被重用。開不了 handle 時，只有 PID 已經不存在才算關掉。
        ''' 已經結束就算關掉。讀不到執行檔路徑時再看一次 handle：結束了算關掉，否則算沒關掉、不送關閉。
        ''' 執行檔不是正好 root\tools\bin\Capture.exe（IsRootExe）就不送關閉、算沒關掉。符合才照舊呼叫 CloseCapture。
        ''' 結束與否只看這裡握住的 handle（ExitConfirmed：查詢失敗不算結束）。
        ''' </summary>
        Friend Shared Function CloseLaunched(pid As Integer, pilot As DialogPilot, root As String) As Boolean
            If pid <= 0 Then Return False
            Dim h = NativeMethods.OpenProcess(NativeMethods.SYNCHRONIZE Or NativeMethods.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            If h Is Nothing OrElse h.IsInvalid Then
                Dim err = Runtime.InteropServices.Marshal.GetLastWin32Error()
                If h IsNot Nothing Then h.Dispose()
                Return err = ERROR_INVALID_PARAMETER
            End If
            Using hold = ProcessRef.Adopt(pid, h)
                If hold.ExitConfirmed Then Return True
                Dim img = HeldImage(hold)
                If String.IsNullOrEmpty(img) Then Return hold.ExitConfirmed
                If Not IsRootExe(img, root) Then Return False
                Try
                    If Seams.EphCloseCaptureFn IsNot Nothing Then
                        Seams.EphCloseCaptureFn(pid, pilot)
                    Else
                        CloseCapture(pid, pilot)
                    End If
                Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is InvalidOperationException OrElse
                                           TypeOf ex Is ComponentModel.Win32Exception
                End Try
                Return hold.ExitConfirmed
            End Using
        End Function

        ''' <summary>EnsureBridge 的 --ephemeral 版本。EnsureBridgeFn 設了也一樣要過入口檢查與對端綁定。</summary>
        Friend Shared Function EnsureBridgeEphemeral(projectType As String, root As String) As CaptureSession
            If Seams.EnsureBridgeFn IsNot Nothing Then
                Dim full = PrecheckEphemeral(root, False)
                Dim s = Seams.EnsureBridgeFn(projectType, full)
                BindPeer(s.Pid, full, s.Pilot)
                Return s
            End If
            Return EnsureCaptureEphemeral(projectType, 180.0, root)
        End Function

    End Class

End Namespace
