/* Native Unicode launcher. The interpreter lives in this process, so that
   worker ownership, anonymous stdin and the process handle have one lifetime. */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <strsafe.h>
#include <wchar.h>

#define CAP 32768
static wchar_t exe[CAP], base[CAP], runtime[CAP], entry[CAP], library[CAP];

static int fail(void) {
    MessageBoxW(NULL,
        L"未能加载观潮运行环境。请将整个压缩包解压到本地新文件夹，再双击 StockRadar.exe。\n"
        L"安装版请重新安装。请保留原资料目录，不要从第三方网站单独下载 DLL。",
        L"观潮 StockRadar", MB_OK | MB_ICONERROR);
    return 1;
}

typedef int (__cdecl *python_main)(int, wchar_t **);

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR args, int show) {
    (void)instance; (void)previous; (void)args; (void)show;
    const DWORD length = GetModuleFileNameW(NULL, exe, CAP);
    if (!length || length >= CAP || FAILED(StringCchCopyW(base, CAP, exe))) return fail();
    wchar_t *slash = wcsrchr(base, L'\\');
    if (!slash) return fail();
    *slash = 0;
    if (FAILED(StringCchPrintfW(runtime, CAP, L"%ls\\runtime", base)) ||
        FAILED(StringCchPrintfW(library, CAP, L"%ls\\python313.dll", runtime)) ||
        FAILED(StringCchPrintfW(entry, CAP, L"%ls\\app\\launch.py", base)) ||
        GetFileAttributesW(entry) == INVALID_FILE_ATTRIBUTES) return fail();
    /* Exclude the caller's working directory and PATH from DLL resolution. */
    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32 | LOAD_LIBRARY_SEARCH_USER_DIRS) ||
        !AddDllDirectory(runtime) || !SetCurrentDirectoryW(base)) return fail();
    HANDLE active = CreateMutexW(NULL, FALSE, L"Local\\StockRadar.Windows.Desktop");
    HMODULE module = LoadLibraryExW(library, NULL,
        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!module) return fail();
    python_main main = (python_main)(void *)GetProcAddress(module, "Py_Main");
    if (!main) return fail();
    /* Use the CRT's wide arguments, without a shell or rebuilding a command string. */
    wchar_t **argv = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                               ((size_t)__argc + 10) * sizeof(wchar_t *));
    if (!argv) return fail();
    int n = 0;
    argv[n++] = exe;
    argv[n++] = L"-I";
    argv[n++] = L"-B";
    argv[n++] = L"-u";
    argv[n++] = L"-X";
    argv[n++] = L"utf8";
    argv[n++] = entry;
#ifdef SELF_CHECK
    argv[n++] = L"--self-test";
#else
    for (int i = 1; i < __argc; i++) argv[n++] = __wargv[i];
#endif
    int code = main(n, argv);
    HeapFree(GetProcessHeap(), 0, argv);
    if (active) CloseHandle(active);
    return code;
}
