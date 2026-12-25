Option Strict On
Option Explicit On

Imports System.Globalization
Imports System.IO

Namespace OrcadPageTool

    Partial Public NotInheritable Class PageTool

        ''' <summary>
        ''' 路徑轉正斜線。Tcl 的 {} 裡反斜線是字面值，但大括號會壞掉，含大括號的路徑直接拒絕。
        ''' </summary>
        Friend Shared Function Fwd(p As String) As String
            Dim q = Py.Abspath(p).Replace("\", "/")
            If q.Contains("{") OrElse q.Contains("}") Then
                Throw New BridgeException("路徑含有大括號，無法安全地傳進 Tcl：" & p)
            End If
            Return q
        End Function

        ''' <summary>pattern 沒給或是空字串時的訊息（與 Python 版 _pattern_required_message 逐字相同）。</summary>
        Friend Shared Function PatternRequiredMessage() As String
            Return "必須指定要保留哪些頁的 pattern（Tcl regexp，CLI 用 --pattern），沒有預設值，也不接受空字串；" &
                   "例如 ^KEEP_ 只保留頁名以 KEEP_ 開頭的頁。"
        End Function

        ''' <summary>pattern 必填：沒有預設值，Nothing 或空字串在任何備份與 bridge 呼叫之前拋 BridgeException（結束碼 2）。</summary>
        Friend Shared Sub RequirePattern(pattern As String)
            If String.IsNullOrEmpty(pattern) Then Throw New BridgeException(PatternRequiredMessage())
        End Sub

        ''' <summary>
        ''' pattern 會被包進 Tcl 的 {…} 送出。依 Tcl 自己的規則檢查：反斜線跳脫下一個字元、
        ''' 其餘的大括號必須成對、最後不能留下一個跳脫到結尾大括號的反斜線。控制字元與落單的 surrogate 也拒絕。
        ''' {2} 這類量詞照常可用；不符就在任何 bridge 呼叫之前拒絕。回傳錯誤原因，合法時回 Nothing。
        ''' 與 Python 版 _pattern_problem 相同。
        ''' </summary>
        Friend Shared Function PatternProblem(pattern As String) As String
            If pattern Is Nothing Then Return "pattern 是空的"
            Dim k = 0
            While k < pattern.Length
                Dim ch = pattern(k)
                If Char.IsControl(ch) Then Return "pattern 含有控制字元"
                If Char.IsSurrogate(ch) Then
                    If Not Char.IsHighSurrogate(ch) OrElse k + 1 >= pattern.Length OrElse Not Char.IsLowSurrogate(pattern(k + 1)) Then
                        Return "pattern 含有落單的 surrogate"
                    End If
                    k += 1
                End If
                k += 1
            End While
            Dim depth = 0
            Dim i = 0
            While i < pattern.Length
                Dim c = pattern(i)
                If c = "\"c Then
                    If i + 1 >= pattern.Length Then Return "pattern 結尾有奇數個反斜線"
                    i += 2
                    Continue While
                End If
                If c = "{"c Then
                    depth += 1
                ElseIf c = "}"c Then
                    depth -= 1
                    If depth < 0 Then Return "pattern 的大括號不成對（多了 }）"
                End If
                i += 1
            End While
            If depth <> 0 Then Return "pattern 的大括號不成對（少了 }）"
            Return Nothing
        End Function

        Friend Shared Sub CheckPattern(pattern As String)
            Dim why = PatternProblem(pattern)
            If why IsNot Nothing Then
                Throw New BridgeException(why & "，無法安全地傳進 Tcl：" & pattern)
            End If
        End Sub

        Private Shared Sub CopyFile2(src As String, dst As String)
            If Seams.CopyFileFn IsNot Nothing Then
                Seams.CopyFileFn(src, dst)
                Return
            End If
            File.Copy(src, dst, True)   ' CopyFile 會保留修改時間（shutil.copy2）
        End Sub

        Friend Shared Function Md5(p As String) As String
            If Seams.Md5Fn IsNot Nothing Then Return Seams.Md5Fn(p)
            Return Py.Md5File(p)
        End Function

        Private Shared Sub PushLib()
            Tcl(TclLib, 60)
        End Sub

        ''' <summary>開啟設計。跟其他送進 Tcl 的路徑一樣過大括號檢查（第二道，不靠呼叫端記得做）。</summary>
        Friend Shared Sub OpenDesign(dsn As String, Optional timeout As Double = 300.0)
            Tcl("Open {" & Fwd(dsn) & "}", timeout)
        End Sub

        Friend Shared Function ScanRaw(pattern As String, withStats As Boolean, Optional want As String = "", Optional timeout As Double = 900.0) As List(Of Page)
            CheckPattern(pattern)          ' 第二道，不靠呼叫端記得做
            Dim raw = Tcl("::pp::scan {" & pattern & "} " & If(withStats, "1", "0") & " {" & want.Replace("\", "/") & "}", timeout)
            Dim pages As List(Of Page)
            Try
                pages = raw.Split(ChrW(10)).Where(Function(l) Py.Strip(l).Length > 0).Select(Function(l) New Page(l)).ToList()
            Catch ex As Exception When TypeOf ex Is FormatException OrElse TypeOf ex Is IndexOutOfRangeException OrElse TypeOf ex Is OverflowException
                Throw New BridgeException("掃描的結果讀不懂，中止。")
            End Try
            For Each pg In pages
                If Py.Strip(pg.Schematic).Length = 0 OrElse Py.Strip(pg.Name).Length = 0 Then
                    Throw New BridgeException("掃描的結果裡有 schematic 或頁的名稱是空的，中止。")
                End If
                If withStats AndAlso (pg.Parts < 0 OrElse pg.Wires < 0) Then
                    Throw New BridgeException("讀不到頁 " & pg.Name & " 的零件數或 wire 數，中止。")
                End If
            Next
            Return pages
        End Function

        ''' <summary>送出刪頁，回傳 ::pp::prune 的原始回應。</summary>
        Friend Shared Function DeletePages(pattern As String, want As String, Optional timeout As Double = 1800.0) As String
            CheckPattern(pattern)          ' 第二道，不靠呼叫端記得做
            Return Tcl("::pp::prune {" & pattern & "} {" & want & "}", timeout)
        End Function

        ''' <summary>
        ''' 開啟設計並回傳每頁的 Page，唯讀。projectType 預設 "cancel"：對沒有 .opj 的設計按
        ''' Schematic + OK 會在使用者的資料夾建立一個 .opj，違背唯讀的承諾。
        ''' pattern 必填（沒有預設值）；Nothing 或空字串、路徑含 { 或 }、或 pattern 大括號不成對時，
        ''' 在任何 bridge 呼叫（包含自動安裝與啟動 Capture）之前拋 BridgeException。
        ''' </summary>
        Public Shared Function Scan(dsn As String, pattern As String, Optional withStats As Boolean = True,
                                    Optional projectType As String = "cancel", Optional keepOpen As Boolean = True) As List(Of Page)
            Return Scan(dsn, pattern, withStats, projectType, keepOpen, Nothing)
        End Function

        ''' <summary>
        ''' Scan 的 --root 多載（1.2.0）。root 是 Nothing 時等於不帶 root 的多載；給定時只用那一套 Cadence 的 Capture，
        ''' root 不合格時同樣在任何 bridge 呼叫之前拋 BridgeException。
        ''' </summary>
        Public Shared Function Scan(dsn As String, pattern As String, withStats As Boolean, projectType As String,
                                    keepOpen As Boolean, root As String) As List(Of Page)
            Return Scan(dsn, pattern, withStats, projectType, keepOpen, root, False)
        End Function

        ''' <summary>
        ''' Scan 的 --ephemeral 多載（1.3.0）。ephemeral=True 時一定要給 root：不放常駐 shim，只為這次啟動的 Capture
        ''' 寫一次性 autoload 檔，用完即刪；已經有 Capture 在跑就拋 BridgeException，不接上。
        ''' </summary>
        Public Shared Function Scan(dsn As String, pattern As String, withStats As Boolean, projectType As String,
                                    keepOpen As Boolean, root As String, ephemeral As Boolean) As List(Of Page)
            If Seams.ScanFn IsNot Nothing Then Return Seams.ScanFn(dsn, pattern, withStats, projectType, keepOpen, root)
            RequirePattern(pattern)
            dsn = Py.Abspath(dsn)
            ' 路徑含 { 或 } 會在 Open {…} 裡變成 Tcl 注入，一定要在任何 bridge 呼叫之前擋下
            Dim want = Fwd(dsn)
            CheckPattern(pattern)
            If ephemeral AndAlso root Is Nothing Then Throw New BridgeException(EphemeralNeedsRootMessage())
            ' --root：ROOT、執行中的 Capture 與 shim 的檢查在任何安裝、啟動之前做完
            If ephemeral Then
                root = PrecheckEphemeral(root, False)
            ElseIf root IsNot Nothing Then
                root = PrecheckRoot(root)
            Else
                ClearBoundPeer()
            End If
            Dim sess = If(root Is Nothing, EnsureBridge(projectType),
                          If(ephemeral, EnsureBridgeEphemeral(projectType, root), EnsureBridge(projectType, root)))
            Try
                PushLib()
                OpenDesign(dsn)
                Return ScanRaw(pattern, withStats, want)
            Finally
                If root IsNot Nothing Then ClearBoundPeer()
                If sess.Pilot IsNot Nothing Then sess.Pilot.Stop()
                If Not keepOpen Then
                    Try
                        CloseCapture(sess.Pid, sess.Pilot)
                    Catch ex As OperationCanceledException
                    End Try
                End If
                ' 收尾期間按了 Ctrl+C：跟 Python 一樣以中斷結束，不當成正常完成
                If CancelToken.IsCancellationRequested Then Throw New OperationCanceledException(CancelToken)
            End Try
        End Function

        Private Shared Function LockFiles(dsn As String) As String()
            Return {Py.SplitextRoot(dsn) & ".DSNlck", dsn & "lck"}
        End Function

        ''' <summary>刪掉 paths 裡的鎖檔。呼叫端只給「開啟設計之前不存在、這次才出現」的那些。</summary>
        Private Shared Sub ClearLocks(paths As IEnumerable(Of String))
            For Each p In paths
                If File.Exists(p) Then
                    Try
                        File.Delete(p)
                    Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                    End Try
                End If
            Next
        End Sub

        ''' <summary>
        ''' 逐頁比對零件數與 wire 數。以（schematic, 頁名）認頁：不同 schematic 可以有同名的頁。
        ''' </summary>
        Friend Shared Function Same(beforeKept As List(Of Page), after As List(Of Page), out As Action(Of String)) As Boolean
            Dim keyOf As Func(Of Page, String) = Function(p) p.Schematic & US & p.Name
            Dim base As New Dictionary(Of String, Tuple(Of Integer, Integer))(StringComparer.Ordinal)
            For Each p In beforeKept
                base(keyOf(p)) = Tuple.Create(p.Parts, p.Wires)
            Next
            Dim now As New Dictionary(Of String, Tuple(Of Integer, Integer))(StringComparer.Ordinal)
            For Each p In after
                now(keyOf(p)) = Tuple.Create(p.Parts, p.Wires)
            Next
            Dim many = beforeKept.Concat(after).Select(Function(p) p.Schematic).Distinct(StringComparer.Ordinal).Count() > 1
            Dim label As Func(Of String, String) =
                Function(k) If(many, k.Replace(US.ToString(), " / "), k.Substring(k.IndexOf(US) + 1))
            Dim fmt As Func(Of Tuple(Of Integer, Integer), String) =
                Function(t) If(t Is Nothing, "None", "(" & t.Item1.ToString(CultureInfo.InvariantCulture) & ", " & t.Item2.ToString(CultureInfo.InvariantCulture) & ")")
            Dim ok = True
            out(vbLf & "逐頁驗收（刪除前 vs 現在）：")
            If base.Count <> beforeKept.Count OrElse now.Count <> after.Count Then
                out("  同一個 schematic 裡有頁名重複，無法逐頁核對。")
                ok = False
            End If
            For Each n In base.Keys.OrderBy(Function(k) k, StringComparer.Ordinal)
                Dim a = base(n)
                Dim b As Tuple(Of Integer, Integer) = Nothing
                now.TryGetValue(n, b)
                Dim sameOne = b IsNot Nothing AndAlso a.Equals(b)
                ok = ok AndAlso sameOne
                out("  " & If(sameOne, "OK  ", "DIFF") & " " & label(n).PadRight(28) & " 前=" & fmt(a) & "  後=" & fmt(b))
            Next
            Dim extra = now.Keys.Where(Function(k) Not base.ContainsKey(k)).OrderBy(Function(k) k, StringComparer.Ordinal).Select(label).ToList()
            Dim missing = base.Keys.Where(Function(k) Not now.ContainsKey(k)).OrderBy(Function(k) k, StringComparer.Ordinal).Select(label).ToList()
            If extra.Count > 0 Then
                out("  多出來的頁：" & Py.ReprList(extra))
                ok = False
            End If
            If missing.Count > 0 Then
                out("  缺少的頁：" & Py.ReprList(missing))
                ok = False
            End If
            Return ok
        End Function

        ''' <summary>
        ''' 現在持有 bridge 的 Capture 的 PID，查不出來回 0。--root 與 --ephemeral 已經綁定對端（每一次送出指令
        ''' 之前都確認過），直接用綁定的結果，不另外再查一次。
        ''' </summary>
        Private Shared Function BridgeOwner() As Integer
            Return If(BoundPeerPid <> 0, BoundPeerPid, BridgePid())
        End Function

        Private Shared Function VerifyUnownedMessage(pid As Integer, owner As Integer) As String
            Return "⚠ 已存檔，尚未從磁碟驗收：無法確認 bridge（127.0.0.1:" & Inv(BridgePort) & "）屬於這次的 Capture，所以不關閉任何 Capture。" & vbLf &
                   "  這次的 Capture ：PID " & Inv(pid) & vbLf &
                   "  bridge 的持有者：" & If(owner = 0, "查不到", "PID " & Inv(owner)) & vbLf &
                   "  也沒有清鎖檔、沒有重開驗收。請先處理 Capture 裡還沒存檔的設計、自己關掉它，" & vbLf &
                   "  再用同一個 pattern 跑一次 dry run，確認磁碟上的頁是對的。"
        End Function

        Private Shared Function VerifySkippedMessage(pid As Integer) As String
            Return "⚠ 已存檔，尚未從磁碟驗收：Capture（PID " & pid.ToString(CultureInfo.InvariantCulture) & "）沒有關掉，或無法確認它已經結束。" & vbLf &
                   "  所以沒有清鎖檔，也沒有重開驗收；本工具不會再對它送關閉。" & vbLf &
                   "  它可能還有其他設計沒存檔：請先處理那些設計、自己關掉 Capture，" & vbLf &
                   "  再用同一個 pattern 跑一次 dry run，確認磁碟上的頁是對的。"
        End Function

        ''' <summary>要保留的頁裡，在同一個 schematic 頁名重複的那些：「SCH1 / PAGE1（重複 2 次）」。</summary>
        Private Shared Function DuplicateKeptPages(kept As List(Of Page)) As List(Of String)
            Return kept.GroupBy(Function(p) p.Schematic & US & p.Name, StringComparer.Ordinal).
                Where(Function(g) g.Count() > 1).OrderBy(Function(g) g.Key, StringComparer.Ordinal).
                Select(Function(g) g.First().Schematic & " / " & g.First().Name & "（重複 " & Inv(g.Count()) & " 次）").ToList()
        End Function

        Private Shared Function DuplicatePagesMessage(dup As List(Of String)) As String
            Return "要保留的頁在同一個 schematic 裡頁名重複，刪除之後無法逐頁核對 —— 中止，沒有刪除任何頁：" & vbLf & "  " &
                   String.Join(vbLf & "  ", dup)
        End Function

        ''' <summary>
        ''' 刪頁指令送出之後、存檔指令送出之前才失敗時，每一種訊息都要帶的提醒。沒有 --keep-open 時，這段文字印出來
        ''' 之前本工具已經要求關閉過一次 Capture，所以「已經要求關閉」與「還開著」兩種情況都要說得通。
        ''' </summary>
        Private Shared Function MemoryChanged(dsn As String) As String
            Return "這一份設計在 Capture 的記憶體裡可能已經少了一些頁，不要存檔。這個檔案在磁碟上沒有受影響：" & vbLf &
                   "  " & dsn & vbLf &
                   "Capture 還開著的話，不論現在或之後關閉，問到要不要儲存這一份就選否；這一份在執行之前還沒存檔的修改也會一起放棄。" & vbLf &
                   "同一個 Capture 裡的其他設計照你自己的需要存檔，不要跟著選否；分不出問的是哪一份就先按取消，把其他設計存好再關。" & vbLf &
                   "再執行一次之前，要先關掉這個 Capture（這一份不存檔）；不然下一次會把已經少了頁的內容當成原本的設計，驗收照樣會通過。"
        End Function

        ''' <summary>以原本的類別重新包裝，訊息後面附上記憶體的提醒；原本的例外放在 InnerException。</summary>
        Private Shared Function WithMemoryNote(ex As Exception, dsn As String) As Exception
            Dim m = ex.Message & vbLf & MemoryChanged(dsn)
            If TypeOf ex Is NotSentException Then Return New NotSentException(m, ex)
            If TypeOf ex Is CaptureException Then Return New CaptureException(m, ex)
            Return New BridgeException(m, ex)
        End Function

        ''' <summary>存檔指令送出之後才失敗時，每一種訊息都要帶的提醒：磁碟可能已經改寫，備份在哪裡。</summary>
        Private Shared Function DiskNote(backup As String) As String
            Return "磁碟上的檔案可能已經被改寫，" &
                   If(String.IsNullOrEmpty(backup), "但這次沒有做備份（--no-backup），沒有檔案可以比對。", "請先跟備份比對：" & backup)
        End Function

        Private Enum PruneStage
            ''' <summary>沒有要提醒的。</summary>
            None
            ''' <summary>刪頁指令可能已經送出，還沒有存檔。</summary>
            Deleting
            ''' <summary>存檔指令可能已經送出，還沒確認存好。</summary>
            Saving
        End Enum

        ''' <summary>刪頁流程走到哪裡，給中斷時的說明用。</summary>
        Private NotInheritable Class PruneProgress
            Public At As PruneStage = PruneStage.None
            ''' <summary>已經組好的錯誤訊息；收尾時被中斷才不會不見。</summary>
            Public Failure As String
            Public Dsn As String
            Public Backup As String

            Public Function Note() As String
                If At = PruneStage.None Then Return Nothing
                If Failure IsNot Nothing Then Return "中斷之前已經發生錯誤：" & Failure
                If At = PruneStage.Saving Then Return "存檔指令可能已經送出。" & DiskNote(Backup)
                Return "還沒有送出存檔指令。" & vbLf & MemoryChanged(Dsn)
            End Function
        End Class

        ''' <summary>
        ''' Prune 的本體（刪除、存檔、重開驗收、收尾）；公開的 Prune 在它之後依存檔與重開驗收的結果決定要不要跑 netlist。
        ''' 流程在 PruneFlow，這裡只處理 Ctrl+C：收尾做完之後，把設計現在的狀態放進例外的訊息。
        ''' </summary>
        Friend Shared Function PruneImpl(a As PruneArgs) As PruneReport
            If Seams.PruneImplFn IsNot Nothing Then Return Seams.PruneImplFn(a)
            Dim progress As New PruneProgress()
            Try
                Return PruneFlow(progress, a)
            Catch ex As OperationCanceledException When progress.At <> PruneStage.None
                Throw New PruneInterruptedException(progress.Note(), ex, CancelToken)
            End Try
        End Function

        Private Shared Function PruneFlow(progress As PruneProgress, a As PruneArgs) As PruneReport
            ' pattern 必填：沒給或空字串不留備份檔、不裝 shim、不啟動 Capture。
            RequirePattern(a.Pattern)
            Dim dsn = Py.Abspath(a.Dsn)
            progress.Dsn = dsn
            Dim pattern = a.Pattern
            ' 大括號檢查放在最前面：被拒絕的路徑不留備份檔、不裝 shim、不啟動 Capture。
            Dim want = Fwd(dsn)
            CheckPattern(pattern)
            ' --root：ROOT 的檢查也放在備份之前，無效的 ROOT 不留備份、不裝 shim、不啟動 Capture
            ' --ephemeral（1.3.0）：一樣在備份之前做完它自己的入口檢查（只讀不寫）
            If a.Ephemeral AndAlso a.Root Is Nothing Then Throw New BridgeException(EphemeralNeedsRootMessage())
            Dim root = If(a.Root Is Nothing, Nothing, If(a.Ephemeral, PrecheckEphemeral(a.Root, False), PrecheckRoot(a.Root)))
            If root Is Nothing Then ClearBoundPeer()
            Dim rep As New PruneReport()
            Dim verbose = a.Verbose
            Dim out As Action(Of String) = Sub(m)
                                               If verbose Then Print(m)
                                           End Sub

            If a.Backup Then
                rep.Backup = Py.SplitextRoot(dsn) & "_backup_" & Py.Stamp() & ".DSN"
                CopyFile2(dsn, rep.Backup)
                If Md5(dsn) <> Md5(rep.Backup) Then Throw New BridgeException("備份 md5 不符，中止")
                progress.Backup = rep.Backup
                out("備份 -> " & rep.Backup & "  md5 " & Md5(dsn) & " ✓")
            End If

            ForgetLaunched()
            Dim sess = If(root Is Nothing, EnsureBridge(a.ProjectType),
                          If(a.Ephemeral, EnsureBridgeEphemeral(a.ProjectType, root), EnsureBridge(a.ProjectType, root)))
            Dim pid = sess.Pid
            Dim pilot = sess.Pilot
            rep.CaptureExe = ProcessExe(pid)
            Dim pilots As New List(Of DialogPilot)
            Dim newLocks As New List(Of String)          ' 開啟設計之前不存在的鎖檔，之後才准清
            Dim closeSent = False
            Try
                PushLib()
                newLocks = LockFiles(dsn).Where(Function(p) ReparseState(p) = 0).ToList()
                OpenDesign(dsn)
                Dim opened = Tcl("::pp::whichdesign", 60)
                Dim openedPath = Py.TryAbspath(opened)          ' 不能當成路徑的名稱是 Nothing，一樣不是目標檔
                If openedPath Is Nothing OrElse Py.Normcase(openedPath) <> Py.Normcase(dsn) Then
                    Throw New BridgeException("開起來的設計不是目標檔：" & opened)
                End If

                Dim cw = ClosePageWindows(pid)
                If cw.Item2.Count > 0 Then
                    Throw New BridgeException("有 " & cw.Item2.Count.ToString(CultureInfo.InvariantCulture) & " 個頁面視窗關不掉 —— 中止" &
                                              "（刪除 view 還開著的頁會讓 Capture 當掉）")
                End If
                out("頁面視窗：關閉 " & cw.Item1.ToString(CultureInfo.InvariantCulture) & " 個，確認全部關完 ✓")

                Dim before = ScanRaw(pattern, True, want)
                rep.Kept = before.Where(Function(p) p.Keep).ToList()
                rep.Dropped = before.Where(Function(p) Not p.Keep).ToList()
                out("共 " & before.Count.ToString(CultureInfo.InvariantCulture) & " 頁：保留 " & rep.Kept.Count.ToString(CultureInfo.InvariantCulture) &
                    "、刪除 " & rep.Dropped.Count.ToString(CultureInfo.InvariantCulture))
                If rep.Kept.Count = 0 Then Throw New BridgeException("pattern " & Py.Repr(pattern) & " 一頁都沒比中 —— 中止")
                If rep.Dropped.Count = 0 Then
                    out("沒有需要刪除的頁。")
                    Return rep
                End If
                Dim dup = DuplicateKeptPages(rep.Kept)
                If dup.Count > 0 Then Throw New BridgeException(DuplicatePagesMessage(dup))

                CheckPattern(pattern)                       ' 不合格就在這裡中止，這時還沒有送出刪頁
                ' 從這裡到存檔之前，任何失敗都代表記憶體裡可能已經少了頁，訊息都要帶同一段提醒
                progress.At = PruneStage.Deleting
                Dim answered = False
                Dim crashed = False
                Dim beforeMd5 As String
                Try
                    Dim res = DeletePages(pattern, want).Split(US)
                    answered = True
                    Dim deleted, failed As Integer
                    If res.Length < 2 OrElse
                       Not Integer.TryParse(Py.Strip(res(0)), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, deleted) OrElse
                       Not Integer.TryParse(Py.Strip(res(1)), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, failed) Then
                        Throw New BridgeException("刪頁的結果讀不懂，未存檔。")
                    End If
                    rep.Deleted = deleted
                    rep.Failed = failed
                    rep.Messages = If(res.Length > 2, res(2), "")
                    out("刪除 " & rep.Deleted.ToString(CultureInfo.InvariantCulture) & " 頁，失敗 " & rep.Failed.ToString(CultureInfo.InvariantCulture))
                    If rep.Failed <> 0 Then Throw New BridgeException("有頁面刪除失敗，未存檔：" & rep.Messages)
                    If Not CapturePids().Contains(pid) Then
                        crashed = True
                        Throw New BridgeException("Capture 在刪除後崩潰。因為沒有存檔，磁碟上的設計沒有受影響。")
                    End If

                    Dim after = ScanRaw(pattern, True, want)
                    If Not Same(rep.Kept, after, out) Then
                        Throw New BridgeException("驗收失敗 —— 未存檔。")
                    End If
                    out("記憶體中驗收 PASS")

                    If Not a.Save Then
                        progress.At = PruneStage.None          ' 驗收過了，要不要存檔由使用者決定，中斷時不必叫他不要存
                        out("未存檔。滿意就在 Capture 按 File > Save；不滿意關掉不存即可。" & vbLf &
                            "沒有加 --keep-open 時，接著會要求關閉 Capture；跳出要不要存檔的問句時，由你決定。")
                        Return rep
                    End If

                    ' 存檔前再確認 active design 還是目標檔
                    Dim nowOpen = Tcl("::pp::whichdesign", 60)
                    Dim nowPath = Py.TryAbspath(nowOpen)        ' 不能當成路徑的名稱是 Nothing，一樣不是目標檔
                    If nowPath Is Nothing OrElse Py.Normcase(nowPath) <> Py.Normcase(dsn) Then
                        Throw New BridgeException(
                            "存檔前檢查失敗：目前的 active design 是" & vbLf & "  " & nowOpen & vbLf &
                            "不是要處理的" & vbLf & "  " & dsn & vbLf &
                            "拒絕存檔（會存到錯的設計上）。")
                    End If

                    Try
                        beforeMd5 = Md5(dsn)
                    Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                        Throw New BridgeException("存檔之前讀不到磁碟上的檔案，未存檔：" & ex.Message, ex)
                    End Try
                Catch ex As NotSentException When Not answered
                    progress.At = PruneStage.None           ' 刪頁指令確定沒有送出，設計沒有被動到
                    Throw
                Catch ex As Exception When Not crashed AndAlso (TypeOf ex Is BridgeException OrElse TypeOf ex Is CaptureException)
                    ' crashed：行程已經不在，沒有東西要關
                    Throw WithMemoryNote(ex, dsn)
                End Try

                ThrowIfCancelled()          ' 送出存檔之前已經按了 Ctrl+C，就不要再送
                ' 從送出這一個指令開始，失敗都不代表沒有存檔：Capture 可能已經寫了，只是沒有回覆
                progress.At = PruneStage.Saving
                Dim kk As String()
                Try
                    kk = Tcl("::pp::save {" & want & "}", 1800).Split(US)
                Catch ex As NotSentException
                    Throw New BridgeException("存檔指令沒有送出：" & ex.Message & vbLf & MemoryChanged(dsn), ex)
                Catch ex As BridgeException
                    Throw New BridgeException("存檔指令送出後失敗：" & ex.Message & vbLf & DiskNote(rep.Backup))
                Catch ex As CaptureException
                    Throw New CaptureException("存檔指令送出後失敗：" & ex.Message & vbLf & DiskNote(rep.Backup))
                End Try
                If kk.Length <> 2 Then
                    Throw New BridgeException("存檔的結果讀不懂（預期 2 個欄位，實際 " & Inv(kk.Length) & " 個）。" & vbLf & DiskNote(rep.Backup))
                End If
                Dim k1 = kk(0)
                Dim k2 = kk(1)
                If k1 <> "1" OrElse k2 <> "1" Then
                    Throw New BridgeException("存檔沒有回報成功：MarkAllLibForSave=" & k1 & " SaveDesign=" & k2 & vbLf & DiskNote(rep.Backup))
                End If

                ' 回報 OK 不是證據，磁碟檔真的變了才是
                Dim afterMd5 As String
                Dim size As Long
                Try
                    afterMd5 = Md5(dsn)
                    size = New FileInfo(dsn).Length
                Catch ex As Exception When TypeOf ex Is IOException OrElse TypeOf ex Is UnauthorizedAccessException
                    Throw New BridgeException("存檔之後讀不到磁碟上的檔案：" & ex.Message & vbLf & DiskNote(rep.Backup))
                End Try
                If afterMd5 = beforeMd5 Then
                    Throw New BridgeException(
                        "SaveDesign 回報成功，但磁碟上的檔案完全沒變（md5 相同）。" & vbLf &
                        "能確定的只有這個檔案沒有變；可能存到別的地方或別的設計去了。" & vbLf & MemoryChanged(dsn))
                End If
                rep.Saved = True
                progress.At = PruneStage.None
                out("已存檔：" & size.ToString("N0", CultureInfo.InvariantCulture) & " bytes  md5 " & afterMd5)

                ' 存檔回報 OK 不算驗收，重開 Capture 從磁碟重讀再比一次
                out("重開 Capture，從磁碟重新讀入驗收…")
                Dim sameExe = ProcessExe(pid)          ' 重開時要用同一支 Capture.exe
                Dim oldPilot = pilot
                pilot = Nothing
                oldPilot.Stop(0)
                pilots.Add(oldPilot)
                closeSent = True                        ' 關閉最多只送下面這一次，收尾不再送
                ' 指令是送給 bridge 的持有者，關閉是送給 pid：兩者不是同一個，或查不出來，就不能關它，
                ' 也不能清鎖檔、重開（剛存檔的可能是別的 Capture，它還開著這份設計）
                Dim owner = BridgeOwner()
                If owner <> pid Then
                    rep.VerifySkipped = True
                    out(VerifyUnownedMessage(pid, owner))
                    Return rep
                End If
                ' 這次自己啟動的才可以在逾時後強制結束；接上的、分不出是誰開的只溫和關閉
                Dim gone = If(IsLaunched(pid), KillCapture(pid), CloseCapture(pid))
                If Not gone Then
                    ' 沒有證實它結束：不清鎖檔、不重開（會接回同一個行程，讀到的是記憶體而不是磁碟）
                    rep.VerifySkipped = True
                    out(VerifySkippedMessage(pid))
                    Return rep
                End If
                pid = 0                                 ' 已經結束，之後不再對這個 PID 做任何事
                ClearLocks(newLocks)
                If root Is Nothing Then
                    sess = EnsureCapture(a.ProjectType, exe:=If(String.IsNullOrEmpty(sameExe), Nothing, sameExe))
                ElseIf a.Ephemeral Then
                    ' --ephemeral：重開重新走一次啟動路徑（完整的入口檢查、PortTaken、新的一次性檔）
                    ClearBoundPeer()
                    sess = EnsureCaptureEphemeral(a.ProjectType, 180.0, root)
                Else
                    ' --root：重開一樣只用 ROOT 的 Capture.exe，並重新做對端綁定
                    ClearBoundPeer()
                    sess = EnsureCaptureRoot(a.ProjectType, 180.0, root, Nothing)
                End If
                pid = sess.Pid
                closeSent = False                       ' 重開的這一個還沒關過
                pilot = sess.Pilot
                rep.CaptureExe = ProcessExe(pid)
                PushLib()
                OpenDesign(dsn)
                rep.Verified = Same(rep.Kept, ScanRaw(pattern, True, want), out)
                out("最終驗收 " & If(rep.Verified, "PASS ✓", "FAIL ✗"))
                Return rep
            Catch ex As Exception When TypeOf ex Is BridgeException OrElse TypeOf ex Is CaptureException
                progress.Failure = ex.Message               ' 收尾時按 Ctrl+C 會蓋掉這個例外，先記下來
                Throw
            Finally
                If root IsNot Nothing Then ClearBoundPeer()
                If pilot IsNot Nothing Then
                    pilot.Stop()
                    pilots.Add(pilot)
                End If
                If Not a.KeepOpen AndAlso pid <> 0 AndAlso Not closeSent Then
                    ' 收尾：只關本工具正在用的那一個 PID，而且只溫和關。
                    Dim closedOk = False
                    Try
                        closedOk = CloseCapture(pid, pilot)
                    Catch ex As OperationCanceledException
                    End Try
                    If closedOk Then
                        rep.Closed = True
                        out("")
                        out("Capture 已關閉。")
                    ElseIf Not CancelToken.IsCancellationRequested Then
                        out("")
                        out("⚠ Capture 沒有關掉，或無法確認它已經結束。最常見的原因是它跳出了「要不要存檔」的" &
                            "問句，代表那個行程裡還有東西沒存。留給你處理，本工具不會強制關閉。")
                    End If
                End If
                If verbose Then
                    Dim entries = pilots.SelectMany(Function(p) p.Log).ToList()
                    Dim blocked = pilots.SelectMany(Function(p) p.Blocked).ToList()
                    If entries.Count > 0 Then
                        out(vbLf & "--- 對話框自動駕駛 ---")
                        For Each l In entries
                            out("  " & l)
                        Next
                    End If
                    If blocked.Count > 0 Then
                        out(vbLf & "⚠ 下列對話框被擋下沒有自動回答（會寫使用者檔案），請自己處理：")
                        For Each b In blocked
                            out("  " & b)
                        Next
                    End If
                End If
                ForgetLaunched()
                ' 收尾（自動駕駛多守的時間、溫和關閉）期間按了 Ctrl+C：紀錄照印，然後以中斷結束，
                ' 跟 Python 的 KeyboardInterrupt 從 finally 往外傳一樣。
                If CancelToken.IsCancellationRequested Then Throw New OperationCanceledException(CancelToken)
            End Try
        End Function

        ''' <summary>Prune 呼叫 Netlist 的間接層（netlist 分支測試的替換點）。</summary>
        Friend Shared Function NetlistForPrune(dsn As String, outDir As String, cfg As String, root As String, verbose As Boolean) As NetlistReport
            If Seams.NetlistForPruneFn IsNot Nothing Then Return Seams.NetlistForPruneFn(dsn, outDir, cfg, root, verbose)
            Return Netlist(dsn, outDir, cfg, root, verbose:=verbose)
        End Function

        ''' <summary>
        ''' 刪除頁名「不」符合 pattern 的頁；save=False 時只改記憶體，不寫回磁碟。
        ''' netlist=True 時，在存檔並且重開驗收 PASS（Verified）之後另外呼叫 pstswp 產生 Allegro netlist；
        ''' 之後 netlist 的任何失敗都收進 rep.Netlist（Ok=False），不拋例外。
        ''' pattern 必填（沒有預設值）；Nothing 或空字串、路徑含大括號或 pattern 大括號不成對時，
        ''' 在備份與任何 bridge 呼叫之前拋 BridgeException。一頁都沒比中時照舊中止，不刪任何頁。
        ''' 失敗拋 BridgeException 或 CaptureException。
        ''' </summary>
        Public Shared Function Prune(dsn As String, pattern As String, Optional save As Boolean = False,
                                     Optional backup As Boolean = True, Optional projectType As String = "schematic",
                                     Optional verbose As Boolean = True, Optional keepOpen As Boolean = False,
                                     Optional netlist As Boolean = False, Optional netlistDir As String = Nothing,
                                     Optional netlistCfg As String = Nothing) As PruneReport
            Return Prune(dsn, pattern, save, backup, projectType, verbose, keepOpen, netlist, netlistDir, netlistCfg, Nothing)
        End Function

        ''' <summary>
        ''' Prune 的 --root 多載（1.2.0）。root 是 Nothing 時等於不帶 root 的多載；給定時整個流程（含 --save 的重開與
        ''' netlist 的 pstswp）只用那一套 Cadence，入口檢查不通過時不留備份、拋 BridgeException。
        ''' </summary>
        Public Shared Function Prune(dsn As String, pattern As String, save As Boolean, backup As Boolean, projectType As String,
                                     verbose As Boolean, keepOpen As Boolean, netlist As Boolean, netlistDir As String,
                                     netlistCfg As String, root As String) As PruneReport
            Return Prune(dsn, pattern, save, backup, projectType, verbose, keepOpen, netlist, netlistDir, netlistCfg, root, False)
        End Function

        ''' <summary>
        ''' Prune 的 --ephemeral 多載（1.3.0）。ephemeral=True 時一定要給 root：不放常駐 shim，每次啟動 Capture
        ''' （含 --save 的重開）之前寫一個一次性 autoload 檔，用完即刪；已經有 Capture 在跑就拋 BridgeException，不接上。
        ''' </summary>
        Public Shared Function Prune(dsn As String, pattern As String, save As Boolean, backup As Boolean, projectType As String,
                                     verbose As Boolean, keepOpen As Boolean, netlist As Boolean, netlistDir As String,
                                     netlistCfg As String, root As String, ephemeral As Boolean) As PruneReport
            Dim a As New PruneArgs With {
                .Dsn = dsn, .Pattern = pattern, .Save = save, .Backup = backup, .ProjectType = projectType,
                .Verbose = verbose, .KeepOpen = keepOpen, .Netlist = netlist, .NetlistDir = netlistDir, .NetlistCfg = netlistCfg,
                .Root = root, .Ephemeral = ephemeral}
            If Seams.PruneFn IsNot Nothing Then Return Seams.PruneFn(a)
            Dim rep = PruneImpl(a)
            ThrowIfCancelled()          ' 中斷之後不再進到 netlist
            Dim out As Action(Of String) = Sub(m)
                                               If verbose Then Print(m)
                                           End Sub
            If Not netlist Then Return rep
            If Not rep.Verified Then
                out("")
                If rep.Dropped.Count = 0 Then
                    out("沒有頁需要刪除，不產生 netlist：這時候的判斷依據是 Capture 記憶體裡" &
                        "的設計，不是磁碟檔，磁碟上未必是目標狀態。確定磁碟檔已經是要的內容，" &
                        "改用 netlist 子命令直接產生。")
                ElseIf rep.VerifySkipped Then
                    out("存檔之後還沒有從磁碟驗收，不產生 netlist。")
                Else
                    out("最終驗收沒有通過，不產生 netlist。")
                End If
                Return rep
            End If

            Dim nlRoot = If(String.IsNullOrEmpty(rep.CaptureExe), Nothing, Py.RootFromExe(rep.CaptureExe))
            ' --root：pstswp 一定取自選中的 ROOT（對端綁定已經確認本次的 Capture 就在 ROOT）
            If root IsNot Nothing Then nlRoot = If(Py.TryAbspath(root), root)
            Try
                ' --root：pstswp.exe 與路徑上各層在執行前再確認一次不是 reparse point（失敗收進 rep.Netlist）
                If root IsNot Nothing Then CheckNoReparse(nlRoot)
                rep.Netlist = NetlistForPrune(Py.Abspath(dsn), netlistDir, netlistCfg, nlRoot, verbose)
            Catch ex As Exception When Not IsCancel(ex)
                ' 驗收已經通過，存檔不能因為 netlist 失敗而變得像沒發生過：除了中斷，任何例外都收進報表
                rep.Netlist = New NetlistReport With {.Ok = False, .Errors = ex.Message}
            End Try
            Return rep
        End Function

    End Class

End Namespace
