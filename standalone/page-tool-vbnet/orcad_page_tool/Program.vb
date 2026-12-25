Option Strict On
Option Explicit On

Imports System.Threading
Imports OrcadPageTool

Public Module Program

    Private ReadOnly Cts As New CancellationTokenSource()

    ''' <summary>
    ''' 第一次 Ctrl+C：不立刻結束，改成送出中斷訊號，讓正在跑的流程清理完（砍掉 pstswp、刪暫存資料夾、
    ''' 停掉自動駕駛）再回 130。第二次 Ctrl+C 就照 Windows 預設直接結束。
    ''' </summary>
    Private Sub OnCancel(sender As Object, e As ConsoleCancelEventArgs)
        If Not Cts.IsCancellationRequested Then
            e.Cancel = True
            Cts.Cancel()
        End If
    End Sub

    Public Function Main(args As String()) As Integer
        PageTool.CancelToken = Cts.Token
        AddHandler Console.CancelKeyPress, AddressOf OnCancel
        Try
            Return Cli.Run(args)
        Catch ex As Exception
            ' Python 版在這種情況會印 traceback、回 1
            Console.Out.Flush()
            Console.Error.WriteLine()
            Console.Error.WriteLine("未預期的錯誤：" & ex.ToString())
            Return 1
        End Try
    End Function

End Module
