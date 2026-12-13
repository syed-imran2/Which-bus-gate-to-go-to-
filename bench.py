"""Benchmark one approach in a fresh process. Prints: total seconds (load+answer+write), peak MiB.
Usage: python bench.py {solve|live|baseline} DATA_FOLDER OUT.jsonl
Peak memory = Windows PeakWorkingSetSize (or ru_maxrss on POSIX) of the child process."""
import subprocess, sys, time, os, json


def peak_mib(proc_handle=None):
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    except ImportError:
        return None


def run_win(cmd, out):
    import ctypes
    from ctypes import wintypes
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ps = ctypes.WinDLL("psapi", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    ps.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    t0 = time.perf_counter()
    with open(out, "w", encoding="utf-8") as f:
        p = subprocess.Popen(cmd, stdout=f)
        h = k32.OpenProcess(0x1000 | 0x0400, False, p.pid)   # QUERY_LIMITED | QUERY
        peak = 0
        while p.poll() is None:
            m = PMC(); m.cb = ctypes.sizeof(m)
            if ps.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
                peak = max(peak, m.PeakWorkingSetSize)
            time.sleep(0.01)
        m = PMC(); m.cb = ctypes.sizeof(m)
        if ps.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
            peak = max(peak, m.PeakWorkingSetSize)
    return time.perf_counter() - t0, peak / 2**20


def main():
    mode, folder, out = sys.argv[1:4]
    script = {"solve": "solve.py", "live": "live.py", "baseline": "baseline.py"}[mode]
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), script), folder]
    if os.name == "nt":
        secs, mib = run_win(cmd, out)
    else:
        t0 = time.perf_counter()
        with open(out, "w", encoding="utf-8") as f:
            subprocess.run(cmd, stdout=f, check=True)
        secs, mib = time.perf_counter() - t0, peak_mib()
    print(json.dumps({"mode": mode, "folder": folder, "seconds": round(secs, 2), "peak_mib": round(mib, 1)}))


if __name__ == "__main__":
    main()
