Option Strict On
Option Explicit On

Imports System.Text.RegularExpressions

''' <summary>選項定義。</summary>
Public NotInheritable Class OptSpec
    Public ReadOnly Name As String            ' 例如 "--netlist-dir"
    Public ReadOnly TakesValue As Boolean
    Public ReadOnly Metavar As String
    Public ReadOnly Choices As String()
    Public ReadOnly DefaultValue As String
    Public ReadOnly Help As String
    ''' <summary>必填（只影響 usage 的顯示：不加中括號）；有沒有給由 Cli.Run 檢查。</summary>
    Public ReadOnly Required As Boolean

    Public Sub New(name As String, takesValue As Boolean, Optional metavar As String = Nothing,
                   Optional choices As String() = Nothing, Optional defaultValue As String = Nothing,
                   Optional help As String = Nothing, Optional required As Boolean = False)
        Me.Name = name
        Me.TakesValue = takesValue
        Me.Metavar = metavar
        Me.Choices = choices
        Me.DefaultValue = defaultValue
        Me.Help = help
        Me.Required = required
    End Sub
End Class

''' <summary>子命令定義。</summary>
Public NotInheritable Class SubSpec
    Public ReadOnly Name As String
    Public ReadOnly Help As String
    Public ReadOnly Options As New List(Of OptSpec)
    Public ReadOnly Positionals As New List(Of KeyValuePair(Of String, String))   ' 名稱, 說明

    Public Sub New(name As String, help As String)
        Me.Name = name
        Me.Help = help
    End Sub
End Class

''' <summary>解析結果。</summary>
Public NotInheritable Class ParsedArgs
    Public Cmd As String
    Public ReadOnly Values As New Dictionary(Of String, String)(StringComparer.Ordinal)
    Public ReadOnly Flags As New HashSet(Of String)(StringComparer.Ordinal)
    Public ReadOnly Positionals As New Dictionary(Of String, String)(StringComparer.Ordinal)

    Public Function Flag(name As String) As Boolean
        Return Flags.Contains(name)
    End Function

    Public Function Value(name As String) As String
        Dim v As String = Nothing
        Values.TryGetValue(name, v)
        Return v
    End Function
End Class

''' <summary>參數錯誤：印用法與原因、回 2（對應 argparse 的 ap.error）。</summary>
Public NotInheritable Class ArgError
    Inherits Exception
    Public ReadOnly Usage As String
    Public ReadOnly Prog As String

    Public Sub New(usage As String, prog As String, message As String)
        MyBase.New(message)
        Me.Usage = usage
        Me.Prog = prog
    End Sub
End Class

''' <summary>要求印出說明並結束（-h／--help）。</summary>
Public NotInheritable Class HelpRequested
    Inherits Exception
    Public ReadOnly Text As String

    Public Sub New(text As String)
        MyBase.New("help")
        Me.Text = text
    End Sub
End Class

''' <summary>
''' 與 Python argparse 行為相同的小型解析器：子命令、--opt value 與 --opt=value、唯一前綴縮寫、
''' choices、必要的位置參數、-- 之後一律當位置參數。
''' </summary>
Public NotInheritable Class ArgParser
    Public ReadOnly Prog As String
    Public ReadOnly Description As String
    Public ReadOnly Subs As New List(Of SubSpec)

    Private Shared ReadOnly NegNum As New Regex("\A-\d+\z|\A-\d*\.\d+\z")

    Public Sub New(prog As String, description As String)
        Me.Prog = prog
        Me.Description = description
    End Sub

    Private Function SubNames() As String
        Return "{" & String.Join(",", Subs.Select(Function(s) s.Name)) & "}"
    End Function

    Public Function MainUsage() As String
        Return "usage: " & Prog & " [-h] " & SubNames() & " ..."
    End Function

    Public Function MainHelp() As String
        Dim sb As New Text.StringBuilder()
        sb.AppendLine(MainUsage())
        sb.AppendLine()
        sb.AppendLine(Description)
        sb.AppendLine()
        sb.AppendLine("positional arguments:")
        sb.AppendLine("  " & SubNames())
        For Each s In Subs
            sb.AppendLine("    " & s.Name.PadRight(20) & s.Help)
        Next
        sb.AppendLine()
        sb.AppendLine("options:")
        sb.AppendLine("  -h, --help            show this help message and exit")
        Return sb.ToString()
    End Function

    Private Shared Function OptUsage(o As OptSpec) As String
        If Not o.TakesValue Then Return o.Name
        If o.Choices IsNot Nothing Then Return o.Name & " {" & String.Join(",", o.Choices) & "}"
        Return o.Name & " " & o.Metavar
    End Function

    Public Function SubUsage(s As SubSpec) As String
        Dim parts As New List(Of String) From {"usage: " & Prog & " " & s.Name, "[-h]"}
        For Each o In s.Options
            parts.Add(If(o.Required, OptUsage(o), "[" & OptUsage(o) & "]"))
        Next
        For Each p In s.Positionals
            parts.Add(p.Key)
        Next
        Return String.Join(" ", parts)
    End Function

    Public Function SubHelp(s As SubSpec) As String
        Dim sb As New Text.StringBuilder()
        sb.AppendLine(SubUsage(s))
        sb.AppendLine()
        If s.Positionals.Count > 0 Then
            sb.AppendLine("positional arguments:")
            For Each p In s.Positionals
                sb.AppendLine("  " & p.Key.PadRight(20) & "  " & p.Value)
            Next
            sb.AppendLine()
        End If
        sb.AppendLine("options:")
        sb.AppendLine("  -h, --help              show this help message and exit")
        For Each o In s.Options
            Dim head = OptUsage(o)
            If String.IsNullOrEmpty(o.Help) Then
                sb.AppendLine("  " & head)
            ElseIf head.Length <= 22 Then
                sb.AppendLine("  " & head.PadRight(22) & "  " & o.Help)
            Else
                sb.AppendLine("  " & head)
                sb.AppendLine(New String(" "c, 26) & o.Help)
            End If
        Next
        Return sb.ToString()
    End Function

    Private Function Fail(s As SubSpec, msg As String) As ArgError
        If s Is Nothing Then Return New ArgError(MainUsage(), Prog, msg)
        Return New ArgError(SubUsage(s), Prog & " " & s.Name, msg)
    End Function

    Private Function Resolve(s As SubSpec, name As String) As OptSpec
        Dim exact = s.Options.FirstOrDefault(Function(o) o.Name = name)
        If exact IsNot Nothing Then Return exact
        Dim hits = s.Options.Where(Function(o) o.Name.StartsWith(name, StringComparison.Ordinal)).ToList()
        If hits.Count = 1 Then Return hits(0)
        If hits.Count > 1 Then
            Throw Fail(s, "ambiguous option: " & name & " could match " & String.Join(", ", hits.Select(Function(o) o.Name)))
        End If
        Return Nothing
    End Function

    Private Shared Function LooksLikeOption(a As String) As Boolean
        Return a.Length > 1 AndAlso a(0) = "-"c AndAlso Not NegNum.IsMatch(a)
    End Function

    Public Function Parse(argv As IList(Of String)) As ParsedArgs
        Dim i = 0
        ' 子命令之前只接受 -h／--help
        While i < argv.Count
            Dim a = argv(i)
            If a = "-h" OrElse (a.StartsWith("--", StringComparison.Ordinal) AndAlso a.Length > 2 AndAlso "--help".StartsWith(a, StringComparison.Ordinal)) Then
                Throw New HelpRequested(MainHelp())
            End If
            If LooksLikeOption(a) Then Throw Fail(Nothing, "unrecognized arguments: " & a)
            Exit While
        End While
        If i >= argv.Count Then Throw Fail(Nothing, "the following arguments are required: cmd")
        Dim spec = Subs.FirstOrDefault(Function(x) x.Name = argv(i))
        If spec Is Nothing Then
            Throw Fail(Nothing, "argument cmd: invalid choice: '" & argv(i) & "' (choose from " &
                       String.Join(", ", Subs.Select(Function(x) "'" & x.Name & "'")) & ")")
        End If
        Dim res As New ParsedArgs With {.Cmd = spec.Name}
        For Each o In spec.Options
            If o.TakesValue AndAlso o.DefaultValue IsNot Nothing Then res.Values(o.Name) = o.DefaultValue
        Next
        Dim pos As New List(Of String)
        Dim onlyPos = False
        i += 1
        While i < argv.Count
            Dim a = argv(i)
            i += 1
            If onlyPos Then
                pos.Add(a)
                Continue While
            End If
            If a = "--" Then
                onlyPos = True
                Continue While
            End If
            If a = "-h" OrElse (a.StartsWith("--", StringComparison.Ordinal) AndAlso a.Length > 2 AndAlso "--help".StartsWith(a, StringComparison.Ordinal) AndAlso Resolve(spec, a) Is Nothing) Then
                Throw New HelpRequested(SubHelp(spec))
            End If
            If a.StartsWith("--", StringComparison.Ordinal) AndAlso a.Length > 2 Then
                Dim name = a
                Dim inline As String = Nothing
                Dim eq = a.IndexOf("="c)
                If eq > 0 Then
                    name = a.Substring(0, eq)
                    inline = a.Substring(eq + 1)
                End If
                Dim o = Resolve(spec, name)
                If o Is Nothing Then Throw Fail(Nothing, "unrecognized arguments: " & a)
                If Not o.TakesValue Then
                    If inline IsNot Nothing Then Throw Fail(spec, "argument " & o.Name & ": ignored explicit argument '" & inline & "'")
                    res.Flags.Add(o.Name)
                    Continue While
                End If
                Dim v As String
                If inline IsNot Nothing Then
                    v = inline
                Else
                    If i >= argv.Count OrElse LooksLikeOption(argv(i)) Then
                        Throw Fail(spec, "argument " & OptLabel(o) & ": expected one argument")
                    End If
                    v = argv(i)
                    i += 1
                End If
                If o.Choices IsNot Nothing AndAlso Not o.Choices.Contains(v) Then
                    Throw Fail(spec, "argument " & o.Name & ": invalid choice: '" & v & "' (choose from " &
                               String.Join(", ", o.Choices.Select(Function(c) "'" & c & "'")) & ")")
                End If
                res.Values(o.Name) = v
                Continue While
            End If
            If LooksLikeOption(a) Then Throw Fail(Nothing, "unrecognized arguments: " & a)
            pos.Add(a)
        End While
        For k = 0 To spec.Positionals.Count - 1
            If k < pos.Count Then res.Positionals(spec.Positionals(k).Key) = pos(k)
        Next
        If pos.Count < spec.Positionals.Count Then
            Throw Fail(spec, "the following arguments are required: " &
                       String.Join(", ", spec.Positionals.Skip(pos.Count).Select(Function(p) p.Key)))
        End If
        If pos.Count > spec.Positionals.Count Then
            Throw Fail(Nothing, "unrecognized arguments: " & String.Join(" ", pos.Skip(spec.Positionals.Count)))
        End If
        Return res
    End Function

    Private Shared Function OptLabel(o As OptSpec) As String
        If o.Choices IsNot Nothing Then Return o.Name
        Return o.Name & " " & o.Metavar
    End Function
End Class
