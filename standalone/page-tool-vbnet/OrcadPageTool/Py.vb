Option Strict On
Option Explicit On

Imports System.Globalization
Imports System.IO
Imports System.Security.Cryptography
Imports System.Text

Namespace OrcadPageTool

    ''' <summary>
    ''' 與 Python 版逐字對等所需的小工具：字串切割、路徑、repr、百分比編碼、命令列引號。
    ''' 每一個的結果都要和 Python 版相同，測試用 Python 產生的預期值逐一比對。
    ''' </summary>
    Friend Module Py

        ' ---- str.isspace() / split() / strip() / splitlines() ----

        ''' <summary>CPython str.isspace() 的字元集合（Unicode White_Space 加上 \x1c-\x1f）。</summary>
        Friend Function IsSpace(c As Char) As Boolean
            Select Case AscW(c)
                Case &H9 To &HD, &H1C To &H1F, &H20, &H85, &HA0, &H1680, &H2000 To &H200A,
                     &H2028, &H2029, &H202F, &H205F, &H3000
                    Return True
                Case Else
                    Return False
            End Select
        End Function

        Friend Function Strip(s As String) As String
            If s Is Nothing Then Return ""
            Dim a = 0
            Dim b = s.Length
            While a < b AndAlso IsSpace(s(a))
                a += 1
            End While
            While b > a AndAlso IsSpace(s(b - 1))
                b -= 1
            End While
            Return s.Substring(a, b - a)
        End Function

        ''' <summary>str.split()（不給分隔字元）：以空白區段切開、丟掉空字串。</summary>
        Friend Function SplitWs(s As String) As List(Of String)
            Dim out As New List(Of String)
            Dim i = 0
            While i < s.Length
                While i < s.Length AndAlso IsSpace(s(i))
                    i += 1
                End While
                If i >= s.Length Then Exit While
                Dim j = i
                While j < s.Length AndAlso Not IsSpace(s(j))
                    j += 1
                End While
                out.Add(s.Substring(i, j - i))
                i = j
            End While
            Return out
        End Function

        Private Function IsLineBreak(c As Char) As Boolean
            Select Case AscW(c)
                Case &HA, &HB, &HC, &HD, &H1C, &H1D, &H1E, &H85, &H2028, &H2029
                    Return True
                Case Else
                    Return False
            End Select
        End Function

        ''' <summary>str.splitlines()（不保留行尾）。</summary>
        Friend Function SplitLines(s As String) As List(Of String)
            Dim out As New List(Of String)
            Dim i = 0
            Dim start = 0
            While i < s.Length
                Dim c = s(i)
                If IsLineBreak(c) Then
                    out.Add(s.Substring(start, i - start))
                    If c = ChrW(13) AndAlso i + 1 < s.Length AndAlso s(i + 1) = ChrW(10) Then i += 1
                    i += 1
                    start = i
                Else
                    i += 1
                End If
            End While
            If start < s.Length Then out.Add(s.Substring(start))
            Return out
        End Function

        ' ---- 路徑 ----

        Private Function IsSep(c As Char) As Boolean
            Return c = "\"c OrElse c = "/"c
        End Function

        ''' <summary>
        ''' os.path.abspath：完整路徑、正規化，並且去掉結尾的分隔符號（磁碟根目錄 C:\ 除外）。
        ''' .NET 的 GetFullPath 會保留結尾的反斜線，這裡補上 Python 的行為。
        ''' </summary>
        Friend Function Abspath(p As String) As String
            Dim full As String
            If String.IsNullOrEmpty(p) Then
                full = Directory.GetCurrentDirectory()
            Else
                full = Path.GetFullPath(p)
            End If
            Dim root = Path.GetPathRoot(full)
            If root Is Nothing Then root = ""
            While full.Length > root.Length AndAlso full.Length > 0 AndAlso IsSep(full(full.Length - 1))
                full = full.Substring(0, full.Length - 1)
            End While
            Return full
        End Function

        ''' <summary>
        ''' Abspath，但路徑本身不合法（.NET Framework 的 GetFullPath 拒絕的字元、冒號位置、過長）時回 Nothing。
        ''' Python 的 abspath 不會因此失敗，失敗會出現在之後的 isfile／isdir／makedirs；呼叫端據此
        ''' 丟出跟 Python 相同的 BridgeException。
        ''' </summary>
        Friend Function TryAbspath(p As String) As String
            Try
                Return Abspath(p)
            Catch ex As Exception When TypeOf ex Is ArgumentException OrElse TypeOf ex Is NotSupportedException OrElse
                                       TypeOf ex Is PathTooLongException
                Return Nothing
            End Try
        End Function

        ''' <summary>os.path.normcase（Windows）：轉小寫、正斜線換成反斜線。</summary>
        Friend Function Normcase(p As String) As String
            Return p.Replace("/"c, "\"c).ToLowerInvariant()
        End Function

        ''' <summary>
        ''' 回傳路徑去掉最後一個副檔名之後的部分，資料夾照原樣保留。
        ''' 結果和 Python 版用的 os.path.splitext 相同：\ 與 / 都是資料夾分隔，只看最後一個分隔之後的檔名；
        ''' 副檔名從檔名的最後一個句點開始，結尾的單獨句點也算；
        ''' 檔名開頭連續的句點不算副檔名的起點，沒有副檔名時原樣回傳。
        ''' 只做字串處理，不檢查也不正規化路徑。
        ''' </summary>
        Friend Function SplitextRoot(p As String) As String
            Dim fileName As String = p.Substring(p.LastIndexOfAny({"\"c, "/"c}) + 1)

            ' 先拿掉檔名開頭的句點，剩下的部分只要還有句點，就一定是副檔名的起點。
            Dim body As String = fileName.TrimStart("."c)
            Dim dotInBody As Integer = body.LastIndexOf("."c)
            If dotInBody < 0 Then Return p

            Dim extensionLength As Integer = body.Length - dotInBody
            Return p.Substring(0, p.Length - extensionLength)
        End Function

        Friend Function Dirname(p As String) As String
            Dim d = Path.GetDirectoryName(p)
            Return If(d, p)
        End Function

        ''' <summary>&lt;root&gt;\tools\bin\Capture.exe -&gt; &lt;root&gt;</summary>
        Friend Function RootFromExe(exe As String) As String
            Return Dirname(Dirname(Dirname(exe)))
        End Function

        ' ---- repr ----

        Private Function NeedsEscape(s As String, i As Integer) As Boolean
            Dim cat = CharUnicodeInfo.GetUnicodeCategory(s, i)
            Select Case cat
                Case UnicodeCategory.Control, UnicodeCategory.Format, UnicodeCategory.Surrogate,
                     UnicodeCategory.PrivateUse, UnicodeCategory.OtherNotAssigned,
                     UnicodeCategory.LineSeparator, UnicodeCategory.ParagraphSeparator
                    Return True
                Case UnicodeCategory.SpaceSeparator
                    Return s(i) <> " "c
                Case Else
                    Return False
            End Select
        End Function

        ''' <summary>Python 的 repr(str)。</summary>
        Friend Function Repr(s As String) As String
            If s Is Nothing Then Return "None"
            Dim q = If(s.Contains("'") AndAlso Not s.Contains(""""), """"c, "'"c)
            Dim sb As New StringBuilder()
            sb.Append(q)
            Dim i = 0
            While i < s.Length
                Dim c = s(i)
                Dim cp As Integer
                Dim width = 1
                If Char.IsHighSurrogate(c) AndAlso i + 1 < s.Length AndAlso Char.IsLowSurrogate(s(i + 1)) Then
                    cp = Char.ConvertToUtf32(c, s(i + 1))
                    width = 2
                Else
                    cp = AscW(c) And &HFFFF
                End If
                If c = q OrElse c = "\"c Then
                    sb.Append("\"c).Append(c)
                ElseIf c = ChrW(9) Then
                    sb.Append("\t")
                ElseIf c = ChrW(10) Then
                    sb.Append("\n")
                ElseIf c = ChrW(13) Then
                    sb.Append("\r")
                ElseIf cp < &H20 OrElse cp = &H7F Then
                    sb.Append("\x").Append(cp.ToString("x2", CultureInfo.InvariantCulture))
                ElseIf cp >= &H80 AndAlso NeedsEscape(s, i) Then
                    If cp <= &HFF Then
                        sb.Append("\x").Append(cp.ToString("x2", CultureInfo.InvariantCulture))
                    ElseIf cp <= &HFFFF Then
                        sb.Append("\u").Append(cp.ToString("x4", CultureInfo.InvariantCulture))
                    Else
                        sb.Append("\U").Append(cp.ToString("x8", CultureInfo.InvariantCulture))
                    End If
                Else
                    sb.Append(s, i, width)
                End If
                i += width
            End While
            sb.Append(q)
            Return sb.ToString()
        End Function

        Friend Function ReprList(items As IEnumerable(Of String)) As String
            Return "[" & String.Join(", ", items.Select(Function(x) Repr(x))) & "]"
        End Function

        Friend Function ReprInts(items As IEnumerable(Of Integer)) As String
            Return "[" & String.Join(", ", items.Select(Function(x) x.ToString(CultureInfo.InvariantCulture))) & "]"
        End Function

        Friend Function ReprBool(b As Boolean) As String
            Return If(b, "True", "False")
        End Function

        Friend Function ReprInt(v As Integer?) As String
            Return If(v.HasValue, v.Value.ToString(CultureInfo.InvariantCulture), "None")
        End Function

        ''' <summary>f"{x:.Nf}"：先照 round-half-even 取位，再以不變文化格式輸出。</summary>
        Friend Function Fixed(x As Double, digits As Integer) As String
            Dim r = Math.Round(x, digits, MidpointRounding.ToEven)
            Return r.ToString("F" & digits.ToString(CultureInfo.InvariantCulture), CultureInfo.InvariantCulture)
        End Function

        ' ---- 百分比編碼 ----

        Private ReadOnly Utf8Strict As New UTF8Encoding(False, True)
        Private ReadOnly Utf8Lenient As New UTF8Encoding(False, False)

        Private Function IsUnreserved(b As Byte) As Boolean
            Return (b >= AscW("A"c) AndAlso b <= AscW("Z"c)) OrElse
                   (b >= AscW("a"c) AndAlso b <= AscW("z"c)) OrElse
                   (b >= AscW("0"c) AndAlso b <= AscW("9"c)) OrElse
                   b = AscW("-"c) OrElse b = AscW("."c) OrElse b = AscW("_"c) OrElse b = AscW("~"c)
        End Function

        ''' <summary>
        ''' urllib.parse.quote(s, safe="")：UTF-8 位元組，保留 A-Z a-z 0-9 - . _ ~，其餘 %XX（大寫）。
        ''' 不用 Uri.EscapeDataString（.NET Framework 有長度上限的歷史問題）。
        ''' 字串含有落單的 surrogate（編不成 UTF-8）時拋 ArgumentException，對應 Python 的 UnicodeEncodeError。
        ''' </summary>
        Friend Function Quote(s As String) As String
            Dim bytes As Byte()
            Try
                bytes = Utf8Strict.GetBytes(s)
            Catch ex As EncoderFallbackException
                Throw New ArgumentException("字串含有無法編碼成 UTF-8 的字元（落單的 surrogate）", ex)
            End Try
            Const hexd As String = "0123456789ABCDEF"
            Dim sb As New StringBuilder(bytes.Length * 3)
            For Each b In bytes
                If IsUnreserved(b) Then
                    sb.Append(ChrW(b))
                Else
                    sb.Append("%"c).Append(hexd(b >> 4)).Append(hexd(b And &HF))
                End If
            Next
            Return sb.ToString()
        End Function

        Private Function HexVal(c As Char) As Integer
            If c >= "0"c AndAlso c <= "9"c Then Return AscW(c) - AscW("0"c)
            If c >= "a"c AndAlso c <= "f"c Then Return AscW(c) - AscW("a"c) + 10
            If c >= "A"c AndAlso c <= "F"c Then Return AscW(c) - AscW("A"c) + 10
            Return -1
        End Function

        ''' <summary>
        ''' 已通過 token 正規式的字串 -&gt; 位元組 -&gt; UTF-8 解碼（壞位元組變 U+FFFD）。
        ''' 不得用 Uri.UnescapeDataString：它遇到不合法的 UTF-8 會原樣保留 %XX。
        ''' </summary>
        Friend Function UnquoteToken(token As String) As String
            Dim buf As New List(Of Byte)(token.Length)
            Dim i = 0
            While i < token.Length
                Dim c = token(i)
                If c = "%"c AndAlso i + 2 < token.Length Then
                    Dim h = HexVal(token(i + 1))
                    Dim l = HexVal(token(i + 2))
                    If h >= 0 AndAlso l >= 0 Then
                        buf.Add(CByte(h * 16 + l))
                        i += 3
                        Continue While
                    End If
                End If
                buf.Add(CByte(AscW(c) And &HFF))
                i += 1
            End While
            Return Utf8Lenient.GetString(buf.ToArray())
        End Function

        ' ---- Windows 命令列引號 ----

        ''' <summary>
        ''' 把一串引數組成一條 Windows 命令列字串，引數之間隔一個空白；沒有引數時回傳空字串。
        ''' 依據 Microsoft 公開文件「Parsing C command-line arguments」的規則，
        ''' 讓使用 Microsoft C/C++ 執行階段的程式拆回相同的引數。
        ''' 只有空字串或含空白、Tab 的引數才用雙引號包住；內容裡的雙引號一律寫成 \"。
        ''' 反斜線要不要加倍，取決於它後面（中間只隔著反斜線）是不是雙引號，
        ''' 所以每個引數都從尾端往前讀，先倒著寫出結果，最後再整段反轉。
        ''' </summary>
        Friend Function List2CmdLine(args As IEnumerable(Of String)) As String
            Dim commandLine As New StringBuilder()
            Dim separator As String = ""

            For Each arg As String In args
                Dim enclose As Boolean = arg.Length = 0 OrElse arg.IndexOfAny({" "c, ControlChars.Tab}) >= 0
                Dim mirrored As New StringBuilder()

                ' 右邊緊鄰的（略過反斜線）是不是雙引號；有包住時，最右邊就是收尾的雙引號。
                Dim quoteOnRight As Boolean = enclose
                If enclose Then mirrored.Append(""""c)

                For position As Integer = arg.Length - 1 To 0 Step -1
                    Dim current As Char = arg(position)
                    Select Case current
                        Case """"c
                            ' 倒著寫，反轉之後是 \"
                            mirrored.Append(""""c).Append("\"c)
                            quoteOnRight = True
                        Case "\"c
                            mirrored.Append("\"c, If(quoteOnRight, 2, 1))
                        Case Else
                            mirrored.Append(current)
                            quoteOnRight = False
                    End Select
                Next

                If enclose Then mirrored.Append(""""c)

                Dim token As Char() = mirrored.ToString().ToCharArray()
                Array.Reverse(token)
                commandLine.Append(separator).Append(token)
                separator = " "
            Next

            Return commandLine.ToString()
        End Function

        ' ---- md5 ----

        Friend Function Md5Hex(bytes As Byte()) As String
            Using h = MD5.Create()
                Return Hex(h.ComputeHash(bytes))
            End Using
        End Function

        Friend Function Md5File(p As String) As String
            Using h = MD5.Create()
                Using f As New FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite Or FileShare.Delete, 1 << 20)
                    Return Hex(h.ComputeHash(f))
                End Using
            End Using
        End Function

        Private Function Hex(d As Byte()) As String
            Dim sb As New StringBuilder(d.Length * 2)
            For Each b In d
                sb.Append(b.ToString("x2", CultureInfo.InvariantCulture))
            Next
            Return sb.ToString()
        End Function

        Friend Function Stamp() As String
            Return DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture)
        End Function

    End Module

End Namespace
