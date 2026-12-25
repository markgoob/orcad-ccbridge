Option Strict On
Option Explicit On

Imports System.Runtime.InteropServices
Imports System.Text
Imports Microsoft.Win32.SafeHandles

Namespace OrcadPageTool

    Friend NotInheritable Class NativeMethods

        Private Sub New()
        End Sub

        Friend Const WM_COMMAND As Integer = &H111
        Friend Const WM_CLOSE As Integer = &H10

        Friend Const PROCESS_TERMINATE As Integer = &H1
        Friend Const PROCESS_QUERY_LIMITED_INFORMATION As Integer = &H1000
        Friend Const SYNCHRONIZE As Integer = &H100000

        Friend Const WAIT_OBJECT_0 As UInteger = 0UI
        Friend Const WAIT_TIMEOUT As UInteger = &H102UI
        Friend Const STILL_ACTIVE As UInteger = 259UI

        Friend Const STARTF_USESTDHANDLES As Integer = &H100
        Friend Const EXTENDED_STARTUPINFO_PRESENT As Integer = &H80000
        Friend Const CREATE_UNICODE_ENVIRONMENT As Integer = &H400
        Friend Const PROC_THREAD_ATTRIBUTE_HANDLE_LIST As Integer = &H20002
        Friend Const HANDLE_FLAG_INHERIT As Integer = 1

        Friend Const ERROR_ALREADY_EXISTS As Integer = 183

        Friend Delegate Function EnumWindowsProc(hwnd As IntPtr, lParam As IntPtr) As Boolean

        <DllImport("user32.dll")>
        Friend Shared Function EnumWindows(cb As EnumWindowsProc, lParam As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function EnumChildWindows(parent As IntPtr, cb As EnumWindowsProc, lParam As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("user32.dll", CharSet:=CharSet.Unicode, EntryPoint:="GetWindowTextW")>
        Friend Shared Function GetWindowText(hwnd As IntPtr, buf As StringBuilder, max As Integer) As Integer
        End Function

        <DllImport("user32.dll", CharSet:=CharSet.Unicode, EntryPoint:="GetClassNameW")>
        Friend Shared Function GetClassName(hwnd As IntPtr, buf As StringBuilder, max As Integer) As Integer
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function GetWindowThreadProcessId(hwnd As IntPtr, ByRef pid As Integer) As Integer
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function IsWindowVisible(hwnd As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function IsWindow(hwnd As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function GetDlgCtrlID(hwnd As IntPtr) As Integer
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function GetParent(hwnd As IntPtr) As IntPtr
        End Function

        <DllImport("user32.dll")>
        Friend Shared Function SetForegroundWindow(hwnd As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("user32.dll", EntryPoint:="PostMessageW")>
        Friend Shared Function PostMessage(hwnd As IntPtr, msg As Integer, wParam As IntPtr, lParam As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function OpenProcess(access As Integer, <MarshalAs(UnmanagedType.Bool)> inherit As Boolean, pid As Integer) As SafeProcessHandle
        End Function

        <DllImport("kernel32.dll", SetLastError:=True, CharSet:=CharSet.Unicode, EntryPoint:="QueryFullProcessImageNameW")>
        Friend Shared Function QueryFullProcessImageName(h As SafeProcessHandle, flags As Integer, buf As StringBuilder, ByRef size As Integer) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function WaitForSingleObject(h As SafeProcessHandle, ms As UInteger) As UInteger
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function GetExitCodeProcess(h As SafeProcessHandle, ByRef code As UInteger) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function TerminateProcess(h As SafeProcessHandle, code As UInteger) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function CloseHandle(h As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True, CharSet:=CharSet.Unicode, EntryPoint:="CreateDirectoryW")>
        Friend Shared Function CreateDirectory(path As String, sa As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function SetHandleInformation(h As SafeFileHandle, mask As Integer, flags As Integer) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        Friend Const GENERIC_READ As Integer = &H80000000
        Friend Const FILE_SHARE_READ As Integer = 1
        Friend Const FILE_SHARE_WRITE As Integer = 2
        Friend Const OPEN_EXISTING As Integer = 3

        <DllImport("kernel32.dll", SetLastError:=True, CharSet:=CharSet.Unicode, EntryPoint:="CreateFileW")>
        Friend Shared Function CreateFile(name As String, access As Integer, share As Integer, sa As IntPtr,
                                          disposition As Integer, flags As Integer, template As IntPtr) As SafeFileHandle
        End Function

        ' ---- 用完即棄（1.3.0）：經由 handle 確認一次性檔的最終路徑與屬性 ----
        Friend Const FILE_READ_ATTRIBUTES As Integer = &H80
        Friend Const FILE_SHARE_DELETE As Integer = 4
        Friend Const FILE_FLAG_BACKUP_SEMANTICS As Integer = &H2000000
        Friend Const FILE_ATTRIBUTE_REPARSE_POINT As UInteger = &H400UI

        <DllImport("kernel32.dll", SetLastError:=True, CharSet:=CharSet.Unicode, EntryPoint:="GetFinalPathNameByHandleW")>
        Friend Shared Function GetFinalPathNameByHandle(h As SafeFileHandle, buf As StringBuilder, size As Integer, flags As Integer) As Integer
        End Function

        <StructLayout(LayoutKind.Sequential)>
        Friend Structure BY_HANDLE_FILE_INFORMATION
            Public dwFileAttributes As UInteger
            Public ftCreationTimeLow As UInteger
            Public ftCreationTimeHigh As UInteger
            Public ftLastAccessTimeLow As UInteger
            Public ftLastAccessTimeHigh As UInteger
            Public ftLastWriteTimeLow As UInteger
            Public ftLastWriteTimeHigh As UInteger
            Public dwVolumeSerialNumber As UInteger
            Public nFileSizeHigh As UInteger
            Public nFileSizeLow As UInteger
            Public nNumberOfLinks As UInteger
            Public nFileIndexHigh As UInteger
            Public nFileIndexLow As UInteger
        End Structure

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function GetFileInformationByHandle(h As SafeFileHandle, ByRef info As BY_HANDLE_FILE_INFORMATION) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <StructLayout(LayoutKind.Sequential, CharSet:=CharSet.Unicode)>
        Friend Structure STARTUPINFO
            Public cb As Integer
            Public lpReserved As IntPtr
            Public lpDesktop As IntPtr
            Public lpTitle As IntPtr
            Public dwX As Integer
            Public dwY As Integer
            Public dwXSize As Integer
            Public dwYSize As Integer
            Public dwXCountChars As Integer
            Public dwYCountChars As Integer
            Public dwFillAttribute As Integer
            Public dwFlags As Integer
            Public wShowWindow As Short
            Public cbReserved2 As Short
            Public lpReserved2 As IntPtr
            Public hStdInput As IntPtr
            Public hStdOutput As IntPtr
            Public hStdError As IntPtr
        End Structure

        <StructLayout(LayoutKind.Sequential)>
        Friend Structure STARTUPINFOEX
            Public StartupInfo As STARTUPINFO
            Public lpAttributeList As IntPtr
        End Structure

        <StructLayout(LayoutKind.Sequential)>
        Friend Structure PROCESS_INFORMATION
            Public hProcess As IntPtr
            Public hThread As IntPtr
            Public dwProcessId As Integer
            Public dwThreadId As Integer
        End Structure

        <DllImport("kernel32.dll", SetLastError:=True, CharSet:=CharSet.Unicode, EntryPoint:="CreateProcessW")>
        Friend Shared Function CreateProcess(applicationName As String, commandLine As StringBuilder,
                                             processAttributes As IntPtr, threadAttributes As IntPtr,
                                             <MarshalAs(UnmanagedType.Bool)> inheritHandles As Boolean,
                                             creationFlags As Integer, environment As IntPtr,
                                             currentDirectory As String, ByRef startupInfo As STARTUPINFO,
                                             ByRef processInformation As PROCESS_INFORMATION) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True, CharSet:=CharSet.Unicode, EntryPoint:="CreateProcessW")>
        Friend Shared Function CreateProcessEx(applicationName As String, commandLine As StringBuilder,
                                               processAttributes As IntPtr, threadAttributes As IntPtr,
                                               <MarshalAs(UnmanagedType.Bool)> inheritHandles As Boolean,
                                               creationFlags As Integer, environment As IntPtr,
                                               currentDirectory As String, ByRef startupInfo As STARTUPINFOEX,
                                               ByRef processInformation As PROCESS_INFORMATION) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function InitializeProcThreadAttributeList(list As IntPtr, count As Integer, flags As Integer, ByRef size As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll", SetLastError:=True)>
        Friend Shared Function UpdateProcThreadAttribute(list As IntPtr, flags As Integer, attribute As IntPtr,
                                                         value As IntPtr, size As IntPtr,
                                                         previousValue As IntPtr, returnSize As IntPtr) As <MarshalAs(UnmanagedType.Bool)> Boolean
        End Function

        <DllImport("kernel32.dll")>
        Friend Shared Sub DeleteProcThreadAttributeList(list As IntPtr)
        End Sub

    End Class

End Namespace
