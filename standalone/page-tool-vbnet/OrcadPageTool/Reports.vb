Option Strict On
Option Explicit On

Imports System.Globalization

Namespace OrcadPageTool

    ''' <summary>一頁 schematic page 的掃描結果。Parts／Wires 在不取統計時是 -1。</summary>
    Public NotInheritable Class Page
        Public ReadOnly Property Schematic As String
        Public ReadOnly Property Name As String
        Public ReadOnly Property Parts As Integer
        Public ReadOnly Property Wires As Integer
        ''' <summary>頁名是否符合 pattern（符合就保留）。</summary>
        Public ReadOnly Property Keep As Boolean

        ''' <summary>解析 ::pp::scan 回傳的一行（欄位以 \x1f 分隔）。</summary>
        Public Sub New(line As String)
            Dim f = line.Split(ChrW(&H1F))
            Schematic = f(0)
            Name = f(1)
            Parts = Integer.Parse(Py.Strip(f(2)), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture)
            Wires = Integer.Parse(Py.Strip(f(3)), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture)
            Keep = f(4) = "1"
        End Sub

        Public Sub New(schematic As String, name As String, parts As Integer, wires As Integer, keep As Boolean)
            Me.Schematic = schematic
            Me.Name = name
            Me.Parts = parts
            Me.Wires = wires
            Me.Keep = keep
        End Sub

        Public Overrides Function ToString() As String
            Return String.Format(CultureInfo.InvariantCulture, "Page({0}, parts={1}, wires={2}, keep={3})",
                                 Py.Repr(Name), Parts, Wires, Py.ReprBool(Keep))
        End Function
    End Class

    ''' <summary>Prune 的結果。</summary>
    Public NotInheritable Class PruneReport
        Public Property Deleted As Integer
        Public Property Failed As Integer
        Public Property Messages As String = ""
        Public Property Kept As New List(Of Page)
        Public Property Dropped As New List(Of Page)
        Public Property Saved As Boolean
        Public Property Verified As Boolean
        ''' <summary>True＝已存檔，但 Capture 沒關掉（或無法確認它結束了、無法確認 bridge 屬於它），所以沒有從磁碟驗收。</summary>
        Public Property VerifySkipped As Boolean
        Public Property Backup As String = ""
        Public Property Closed As Boolean
        ''' <summary>這次刪頁流程實際用來存檔的 Capture.exe 完整路徑。</summary>
        Public Property CaptureExe As String = ""
        ''' <summary>
        ''' Nothing＝沒有跑 netlist（沒要求、沒有頁需要刪除、或重開驗收沒過）；
        ''' 只有驗收 PASS 之後才保證是一個 NetlistReport，不論那次 netlist 成不成功。
        ''' </summary>
        Public Property Netlist As NetlistReport

        Public Overrides Function ToString() As String
            Dim nl = If(Netlist Is Nothing, "None", "ok=" & Py.ReprBool(Netlist.Ok))
            Return String.Format(CultureInfo.InvariantCulture,
                                 "PruneReport(deleted={0}, failed={1}, saved={2}, verified={3}, closed={4}, netlist={5})",
                                 Deleted, Failed, Py.ReprBool(Saved), Py.ReprBool(Verified), Py.ReprBool(Closed), nl)
        End Function
    End Class

    ''' <summary>Netlist 的結果。pstswp 一旦啟動就一定回這個，成敗看 Ok。</summary>
    Public NotInheritable Class NetlistReport
        Public Property Ok As Boolean
        Public Property OutDir As String = ""
        Public Property Files As New List(Of String)
        Public Property Log As String = ""
        ''' <summary>pstswp 的結束碼（有號 32 位元）；逾時或沒跑到時是 Nothing。</summary>
        Public Property ExitCode As Integer?
        Public Property Errors As String = ""
        ''' <summary>本次寫出的 netlist.log 裡含 ERROR( 的行數；log 是舊檔時為 0。</summary>
        Public Property ErrorCount As Integer
        Public Property Warnings As Integer
        ''' <summary>過程中被自動駕駛按掉的對話框全文（每個一筆）。</summary>
        Public Property Dialogs As New List(Of String)
        Public Property TimedOut As Boolean
        Public Property Pstswp As String = ""
        Public Property Cfg As String = ""
        Public Property Seconds As Double
        Public Property DsnUntouched As Boolean = True

        Public Overrides Function ToString() As String
            Return String.Format(CultureInfo.InvariantCulture,
                                 "NetlistReport(ok={0}, exit_code={1}, errors={2}, warnings={3}, timed_out={4})",
                                 Py.ReprBool(Ok), Py.ReprInt(ExitCode), ErrorCount, Warnings, Py.ReprBool(TimedOut))
        End Function
    End Class

    ''' <summary>一套 Cadence 安裝（對應 Python 版的 Install）。</summary>
    Public NotInheritable Class CaptureInstall
        Public ReadOnly Property Root As String
        Public ReadOnly Property Exe As String
        ''' <summary>"ours"／"foreign"／"none"</summary>
        Public ReadOnly Property ShimState As String
        ''' <summary>目前正在執行的就是這一套嗎。</summary>
        Public ReadOnly Property Running As Boolean

        Public Sub New(root As String, exe As String, shimState As String, running As Boolean)
            Me.Root = root
            Me.Exe = exe
            Me.ShimState = shimState
            Me.Running = running
        End Sub

        Public Overrides Function ToString() As String
            Return "Install(" & Py.Repr(Root) & ", " & ShimState & ", running=" & Py.ReprBool(Running) & ")"
        End Function
    End Class

    ''' <summary>EnsureBridge／EnsureCapture 的結果：接上的 Capture PID 與盯著它的對話框自動駕駛。</summary>
    Public NotInheritable Class CaptureSession
        Public ReadOnly Property Pid As Integer
        Public ReadOnly Property Pilot As DialogPilot

        Public Sub New(pid As Integer, pilot As DialogPilot)
            Me.Pid = pid
            Me.Pilot = pilot
        End Sub
    End Class

End Namespace
