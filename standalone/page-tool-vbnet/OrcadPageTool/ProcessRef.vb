Option Strict On
Option Explicit On

Imports Microsoft.Win32.SafeHandles

Namespace OrcadPageTool

    ''' <summary>
    ''' 持有目標行程的 handle。只要 handle 沒關，Windows 就不會把這個 PID
    ''' 配給別的行程，對話框自動駕駛與關閉流程因此不會動到 PID 被重用的新行程。
    ''' </summary>
    Friend NotInheritable Class ProcessRef
        Implements IDisposable

        Private ReadOnly _handle As SafeProcessHandle
        Public ReadOnly Property Pid As Integer

        Private Sub New(pid As Integer, handle As SafeProcessHandle)
            Me.Pid = pid
            _handle = handle
        End Sub

        ''' <summary>以 SYNCHRONIZE｜PROCESS_QUERY_LIMITED_INFORMATION 開啟；開不了（已結束、權限不足）就是「已結束」。</summary>
        Public Shared Function Open(pid As Integer) As ProcessRef
            Dim h As SafeProcessHandle = Nothing
            If pid > 0 Then
                h = NativeMethods.OpenProcess(NativeMethods.SYNCHRONIZE Or NativeMethods.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            End If
            Return New ProcessRef(pid, h)
        End Function

        ''' <summary>接管一個已經開好的 process handle（例如 CreateProcess 回傳的）。</summary>
        Friend Shared Function Adopt(pid As Integer, handle As SafeProcessHandle) As ProcessRef
            Return New ProcessRef(pid, handle)
        End Function

        Friend ReadOnly Property Handle As SafeProcessHandle
            Get
                Return _handle
            End Get
        End Property

        ''' <summary>現在查一次 handle 的狀態（不等待）。</summary>
        Private Function WaitNow() As UInteger
            Dim r = NativeMethods.WaitForSingleObject(_handle, 0)
            Return If(Seams.WaitResultFn IsNot Nothing, Seams.WaitResultFn(Pid, r), r)
        End Function

        ''' <summary>handle 無效、查詢失敗或已經關掉都視為已結束（fail closed：不再對它做任何事）。</summary>
        Public ReadOnly Property HasExited As Boolean
            Get
                If _handle Is Nothing OrElse _handle.IsInvalid OrElse _handle.IsClosed Then Return True
                Try
                    Return WaitNow() <> NativeMethods.WAIT_TIMEOUT
                Catch ex As ObjectDisposedException
                    Return True
                End Try
            End Get
        End Property

        ''' <summary>
        ''' 握住的 handle 證實行程已經結束。跟 HasExited 相反，handle 無效或查詢失敗都算「沒有證實」；
        ''' 關閉流程用它判斷能不能清鎖檔、重開 Capture。
        ''' </summary>
        Friend ReadOnly Property ExitConfirmed As Boolean
            Get
                If _handle Is Nothing OrElse _handle.IsInvalid OrElse _handle.IsClosed Then Return False
                Try
                    Return WaitNow() = NativeMethods.WAIT_OBJECT_0
                Catch ex As ObjectDisposedException
                    Return False
                End Try
            End Get
        End Property

        ''' <summary>等到結束或逾時；回傳是否已結束。</summary>
        Friend Function WaitExit(ms As Integer) As Boolean
            If _handle Is Nothing OrElse _handle.IsInvalid OrElse _handle.IsClosed Then Return True
            Try
                Return NativeMethods.WaitForSingleObject(_handle, CUInt(Math.Max(0, ms))) <> NativeMethods.WAIT_TIMEOUT
            Catch ex As ObjectDisposedException
                Return True
            End Try
        End Function

        Friend Function ExitCode() As UInteger?
            If _handle Is Nothing OrElse _handle.IsInvalid OrElse _handle.IsClosed Then Return Nothing
            Dim code As UInteger
            If NativeMethods.GetExitCodeProcess(_handle, code) Then Return code
            Return Nothing
        End Function

        Public Sub Dispose() Implements IDisposable.Dispose
            If _handle IsNot Nothing Then _handle.Dispose()
        End Sub

    End Class

End Namespace
