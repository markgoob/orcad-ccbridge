Option Strict On
Option Explicit On

Namespace OrcadPageTool

    ''' <summary>
    ''' bridge 連線、回應格式、前置檢查失敗，或流程判斷必須中止時拋出（對應 Python 版的 BridgeError）。
    ''' </summary>
    <Serializable>
    Public Class BridgeException
        Inherits Exception

        Public Sub New(message As String)
            MyBase.New(message)
        End Sub

        Public Sub New(message As String, inner As Exception)
            MyBase.New(message, inner)
        End Sub

        Protected Sub New(info As Runtime.Serialization.SerializationInfo,
                          context As Runtime.Serialization.StreamingContext)
            MyBase.New(info, context)
        End Sub
    End Class

    ''' <summary>指令確定沒有送到 Capture：送出前的對端檢查沒過，或連線被拒。</summary>
    <Serializable>
    Friend NotInheritable Class NotSentException
        Inherits BridgeException

        Public Sub New(message As String)
            MyBase.New(message)
        End Sub

        Public Sub New(message As String, inner As Exception)
            MyBase.New(message, inner)
        End Sub

        Private Sub New(info As Runtime.Serialization.SerializationInfo,
                        context As Runtime.Serialization.StreamingContext)
            MyBase.New(info, context)
        End Sub
    End Class

    ''' <summary>
    ''' 刪頁或存檔指令可能已經送出之後才中斷（Ctrl+C），Message 說明設計現在的狀態。照樣是 OperationCanceledException。
    ''' </summary>
    <Serializable>
    Friend NotInheritable Class PruneInterruptedException
        Inherits OperationCanceledException

        Public Sub New(message As String, inner As Exception, token As Threading.CancellationToken)
            MyBase.New(message, inner, token)
        End Sub

        Private Sub New(info As Runtime.Serialization.SerializationInfo,
                        context As Runtime.Serialization.StreamingContext)
            MyBase.New(info, context)
        End Sub
    End Class

    ''' <summary>
    ''' Capture 端的 Tcl 執行失敗（bridge 回了非 0 的結果碼）時拋出，Message 是 Tcl 的錯誤內容
    ''' （對應 Python 版的 CaptureError）。
    ''' </summary>
    <Serializable>
    Public Class CaptureException
        Inherits Exception

        Public Sub New(message As String)
            MyBase.New(message)
        End Sub

        Public Sub New(message As String, inner As Exception)
            MyBase.New(message, inner)
        End Sub

        Protected Sub New(info As Runtime.Serialization.SerializationInfo,
                          context As Runtime.Serialization.StreamingContext)
            MyBase.New(info, context)
        End Sub
    End Class

End Namespace
