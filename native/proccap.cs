// 按进程录系统声音（Windows 10 2004+ 的 Process Loopback）。用 .NET Framework 自带的 csc 编译：
//   csc /nologo /optimize /out:proccap.exe proccap.cs
// 用法：
//   proccap sessions                    列出当前有声音会话的进程（PID、名字、是否正在出声）
//   proccap exclude <PID>               录“除了 PID 及其子进程以外”的全部声音
//   proccap include <PID>               只录 PID 及其子进程的声音
//   proccap excludename <前缀>          录所有发声程序，但跳过名字以 <前缀> 开头的（如 ZDSR = 争渡全家），每 0.5 秒刷新一次
// 录音输出：stdout 上的 16kHz 单声道 16 位 PCM。没声音时按真实时间补静音，保证下游的断句能收尾。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

static class P
{
    // ---------- 进程环回激活 ----------
    [ComImport, Guid("72A22D78-CDE4-431D-B8CC-843A71199B6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IActivateAudioInterfaceAsyncOperation
    {
        void GetActivateResult(out int hr, [MarshalAs(UnmanagedType.IUnknown)] out object itf);
    }

    [ComImport, Guid("41D949AB-9862-444A-80F6-C261334DA5EB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IActivateAudioInterfaceCompletionHandler
    {
        void ActivateCompleted(IActivateAudioInterfaceAsyncOperation op);
    }

    [ComImport, Guid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAgileObject { }

    class Handler : IActivateAudioInterfaceCompletionHandler, IAgileObject
    {
        public readonly ManualResetEvent Done = new ManualResetEvent(false);
        public void ActivateCompleted(IActivateAudioInterfaceAsyncOperation op) { Done.Set(); }
    }

    [DllImport("Mmdevapi.dll", ExactSpelling = true, PreserveSig = false)]
    static extern void ActivateAudioInterfaceAsync([MarshalAs(UnmanagedType.LPWStr)] string path,
        [MarshalAs(UnmanagedType.LPStruct)] Guid riid, IntPtr activationParams,
        IActivateAudioInterfaceCompletionHandler handler, out IActivateAudioInterfaceAsyncOperation op);

    [ComImport, Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioClient
    {
        [PreserveSig] int Initialize(int shareMode, uint flags, long bufferDuration, long periodicity, IntPtr format, IntPtr sessionGuid);
        int GetBufferSize(out uint frames);
        long GetStreamLatency();
        int GetCurrentPadding(out uint frames);
        [PreserveSig] int IsFormatSupported(int shareMode, IntPtr format, out IntPtr closest);
        [PreserveSig] int GetMixFormat(out IntPtr format);
        [PreserveSig] int GetDevicePeriod(out long def, out long min);
        [PreserveSig] int Start();
        [PreserveSig] int Stop();
        [PreserveSig] int Reset();
        [PreserveSig] int SetEventHandle(IntPtr h);
        [PreserveSig] int GetService([MarshalAs(UnmanagedType.LPStruct)] Guid iid, [MarshalAs(UnmanagedType.IUnknown)] out object svc);
    }

    [ComImport, Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioCaptureClient
    {
        [PreserveSig] int GetBuffer(out IntPtr data, out uint frames, out uint flags, out ulong devPos, out ulong qpcPos);
        [PreserveSig] int ReleaseBuffer(uint frames);
        [PreserveSig] int GetNextPacketSize(out uint frames);
    }

    // ---------- 列出声音会话 ----------
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator { }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDeviceEnumerator
    {
        int EnumAudioEndpoints(int flow, int mask, out IntPtr devices);
        [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice dev);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDevice
    {
        [PreserveSig] int Activate([MarshalAs(UnmanagedType.LPStruct)] Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object itf);
    }

    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioSessionManager2
    {
        int GetAudioSessionControl(IntPtr g, int f, out IntPtr c);
        int GetSimpleAudioVolume(IntPtr g, int f, out IntPtr v);
        [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator e);
    }

    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioSessionEnumerator
    {
        [PreserveSig] int GetCount(out int n);
        [PreserveSig] int GetSession(int i, out IAudioSessionControl2 s);
    }

    [ComImport, Guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioSessionControl2
    {
        [PreserveSig] int GetState(out int state);
        int GetDisplayName(out IntPtr s);
        int SetDisplayName(IntPtr s, IntPtr g);
        int GetIconPath(out IntPtr s);
        int SetIconPath(IntPtr s, IntPtr g);
        int GetGroupingParam(out Guid g);
        int SetGroupingParam(IntPtr g, IntPtr c);
        int RegisterAudioSessionNotification(IntPtr n);
        int UnregisterAudioSessionNotification(IntPtr n);
        int GetSessionIdentifier(out IntPtr s);
        int GetSessionInstanceIdentifier(out IntPtr s);
        [PreserveSig] int GetProcessId(out uint pid);
    }

    static int Sessions()
    {
        var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDevice dev; Marshal.ThrowExceptionForHR(en.GetDefaultAudioEndpoint(0, 1, out dev));
        object o; Marshal.ThrowExceptionForHR(dev.Activate(typeof(IAudioSessionManager2).GUID, 1, IntPtr.Zero, out o));
        IAudioSessionEnumerator se; Marshal.ThrowExceptionForHR(((IAudioSessionManager2)o).GetSessionEnumerator(out se));
        int n; se.GetCount(out n);
        for (int i = 0; i < n; i++)
        {
            IAudioSessionControl2 s; se.GetSession(i, out s);
            uint pid; s.GetProcessId(out pid); int st; s.GetState(out st);
            string name = "?";
            try { name = pid == 0 ? "(系统声音)" : Process.GetProcessById((int)pid).ProcessName; } catch { }
            Console.WriteLine("{0}\t{1}\t{2}", pid, name, st == 1 ? "正在出声" : "空闲");
        }
        return 0;
    }

    // ---------- 录音 ----------
    const int SR = 16000;

    static int Capture(bool include, uint pid)
    {
        IntPtr ap = Marshal.AllocHGlobal(12);
        IntPtr pv = Marshal.AllocHGlobal(24);
        IntPtr wf = Marshal.AllocHGlobal(18);
        IAudioClient ac;
        IAudioCaptureClient cap;
        var ev = new AutoResetEvent(false);
        try
        {
            Marshal.WriteInt32(ap, 0, 1); Marshal.WriteInt32(ap, 4, (int)pid); Marshal.WriteInt32(ap, 8, include ? 0 : 1);
            for (int i = 0; i < 24; i++) Marshal.WriteByte(pv, i, 0);
            Marshal.WriteInt16(pv, 0, 65); Marshal.WriteInt32(pv, 8, 12); Marshal.WriteIntPtr(pv, 16, ap);

            var h = new Handler();
            IActivateAudioInterfaceAsyncOperation op;
            ActivateAudioInterfaceAsync("VAD\\Process_Loopback", typeof(IAudioClient).GUID, pv, h, out op);
            h.Done.WaitOne();
            int hr; object itf; op.GetActivateResult(out hr, out itf);
            Marshal.ThrowExceptionForHR(hr);
            ac = (IAudioClient)itf;

            Marshal.WriteInt16(wf, 0, 1); Marshal.WriteInt16(wf, 2, 1); Marshal.WriteInt32(wf, 4, SR);
            Marshal.WriteInt32(wf, 8, SR * 2); Marshal.WriteInt16(wf, 12, 2); Marshal.WriteInt16(wf, 14, 16); Marshal.WriteInt16(wf, 16, 0);
            const uint LOOPBACK = 0x00020000, EVENT = 0x00040000, AUTOCONV = 0x80000000, SRCQ = 0x08000000;
            Marshal.ThrowExceptionForHR(ac.Initialize(0, LOOPBACK | EVENT | AUTOCONV | SRCQ, 2000000, 0, wf, IntPtr.Zero));
            Marshal.ThrowExceptionForHR(ac.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle()));
            object cc; Marshal.ThrowExceptionForHR(ac.GetService(typeof(IAudioCaptureClient).GUID, out cc));
            cap = (IAudioCaptureClient)cc;
            Marshal.ThrowExceptionForHR(ac.Start());
        }
        finally
        {
            Marshal.FreeHGlobal(wf);
            Marshal.FreeHGlobal(pv);
            Marshal.FreeHGlobal(ap);
        }
        Console.Error.WriteLine("proccap: 开始录音（{0} PID {1}）", include ? "只录" : "排除", pid);

        var stdout = Console.OpenStandardOutput();
        var sw = Stopwatch.StartNew();
        long written = 0;               // 已输出的样本数
        byte[] buf = new byte[SR * 2];
        while (true)
        {
            ev.WaitOne(50);
            uint n;
            while (cap.GetNextPacketSize(out n) == 0 && n > 0)
            {
                IntPtr data; uint frames, flags; ulong a, b;
                if (cap.GetBuffer(out data, out frames, out flags, out a, out b) != 0) break;
                int bytes = (int)frames * 2;
                if (buf.Length < bytes) buf = new byte[bytes];
                if ((flags & 2) != 0) Array.Clear(buf, 0, bytes); else Marshal.Copy(data, buf, 0, bytes);
                cap.ReleaseBuffer(frames);
                stdout.Write(buf, 0, bytes); written += frames;
            }
            // 没有声音时系统不送数据：落后真实时间超过 100ms 就补静音
            long due = sw.ElapsedMilliseconds * SR / 1000 - SR / 10;
            if (due > written)
            {
                int pad = (int)(due - written);
                byte[] z = new byte[pad * 2];
                stdout.Write(z, 0, z.Length); written += pad;
            }
            stdout.Flush();
        }
    }

    // ---------- 排除一类程序：只录其余发声程序，混成一路 ----------
    class Src : IDisposable
    {
        public IAudioClient Ac;
        public IAudioCaptureClient Cap;
        public AutoResetEvent Ev; // 持有事件对象引用，防止 GC 回收句柄
        public string Name;
        public Queue<short> Q = new Queue<short>();

        public void Dispose()
        {
            if (Ac != null) { try { Ac.Stop(); } catch { } }
            if (Cap != null) { try { Marshal.ReleaseComObject(Cap); } catch { } Cap = null; }
            if (Ac != null) { try { Marshal.ReleaseComObject(Ac); } catch { } Ac = null; }
            if (Ev != null) { try { Ev.Dispose(); } catch { } Ev = null; }
        }
    }

    static Src Open(bool include, uint pid)
    {
        IntPtr ap = Marshal.AllocHGlobal(12);
        IntPtr pv = Marshal.AllocHGlobal(24);
        IntPtr wf = Marshal.AllocHGlobal(18);
        var ev = new AutoResetEvent(false);
        try
        {
            Marshal.WriteInt32(ap, 0, 1); Marshal.WriteInt32(ap, 4, (int)pid); Marshal.WriteInt32(ap, 8, include ? 0 : 1);
            for (int i = 0; i < 24; i++) Marshal.WriteByte(pv, i, 0);
            Marshal.WriteInt16(pv, 0, 65); Marshal.WriteInt32(pv, 8, 12); Marshal.WriteIntPtr(pv, 16, ap);
            var h = new Handler();
            IActivateAudioInterfaceAsyncOperation op;
            ActivateAudioInterfaceAsync("VAD\\Process_Loopback", typeof(IAudioClient).GUID, pv, h, out op);
            h.Done.WaitOne();
            int hr; object itf; op.GetActivateResult(out hr, out itf);
            Marshal.ThrowExceptionForHR(hr);
            var ac = (IAudioClient)itf;
            Marshal.WriteInt16(wf, 0, 1); Marshal.WriteInt16(wf, 2, 1); Marshal.WriteInt32(wf, 4, SR);
            Marshal.WriteInt32(wf, 8, SR * 2); Marshal.WriteInt16(wf, 12, 2); Marshal.WriteInt16(wf, 14, 16); Marshal.WriteInt16(wf, 16, 0);
            Marshal.ThrowExceptionForHR(ac.Initialize(0, 0x00020000 | 0x00040000 | 0x80000000 | 0x08000000, 2000000, 0, wf, IntPtr.Zero));
            Marshal.ThrowExceptionForHR(ac.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle()));
            object cc; Marshal.ThrowExceptionForHR(ac.GetService(typeof(IAudioCaptureClient).GUID, out cc));
            Marshal.ThrowExceptionForHR(ac.Start());
            return new Src { Ac = ac, Cap = (IAudioCaptureClient)cc, Ev = ev };
        }
        catch
        {
            ev.Dispose();
            throw;
        }
        finally
        {
            Marshal.FreeHGlobal(wf);
            Marshal.FreeHGlobal(pv);
            Marshal.FreeHGlobal(ap);
        }
    }

    static Dictionary<uint, string> ActiveSessions()
    {
        var r = new Dictionary<uint, string>();
        var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDevice dev; if (en.GetDefaultAudioEndpoint(0, 1, out dev) != 0) return r;
        object o; if (dev.Activate(typeof(IAudioSessionManager2).GUID, 1, IntPtr.Zero, out o) != 0) return r;
        IAudioSessionEnumerator se; ((IAudioSessionManager2)o).GetSessionEnumerator(out se);
        int n; se.GetCount(out n);
        for (int i = 0; i < n; i++)
        {
            IAudioSessionControl2 s; se.GetSession(i, out s);
            uint pid; s.GetProcessId(out pid);
            if (pid == 0) continue;
            try { r[pid] = Process.GetProcessById((int)pid).ProcessName; } catch { }
        }
        return r;
    }

    static int ExcludeNames(string prefix, HashSet<uint> skip)
    {
        uint self = (uint)Process.GetCurrentProcess().Id;
        skip.Add(self);
        var srcs = new Dictionary<uint, Src>();
        var stdout = Console.OpenStandardOutput();
        var sw = Stopwatch.StartNew();
        long written = 0, lastScan = -10000;
        while (true)
        {
            if (sw.ElapsedMilliseconds - lastScan > 500)
            {
                lastScan = sw.ElapsedMilliseconds;
                var active = ActiveSessions();
                var gone = new List<uint>();
                foreach (var pid in srcs.Keys) if (!active.ContainsKey(pid)) gone.Add(pid);
                foreach (var pid in gone) { if (srcs[pid] != null) srcs[pid].Dispose(); srcs.Remove(pid); }
                foreach (var kv in active)
                {
                    if (srcs.ContainsKey(kv.Key) || skip.Contains(kv.Key) || kv.Value == "proccap") continue;
                    if (kv.Value.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) continue;
                    try { var s = Open(true, kv.Key); s.Name = kv.Value; srcs[kv.Key] = s; Console.Error.WriteLine("proccap: 加入 {0}（PID {1}）", kv.Value, kv.Key); }
                    catch (Exception e) { Console.Error.WriteLine("proccap: 打不开 {0}：{1}", kv.Value, e.Message); srcs[kv.Key] = null; }
                }
            }
            Thread.Sleep(10);
            var dead = new List<uint>();
            foreach (var kv in srcs)
            {
                var s = kv.Value; if (s == null) continue;
                uint n;
                try
                {
                    while (s.Cap.GetNextPacketSize(out n) == 0 && n > 0)
                    {
                        IntPtr data; uint frames, flags; ulong a, b;
                        if (s.Cap.GetBuffer(out data, out frames, out flags, out a, out b) != 0) break;
                        var tmp = new short[frames];
                        if ((flags & 2) == 0) Marshal.Copy(data, tmp, 0, (int)frames);
                        s.Cap.ReleaseBuffer(frames);
                        foreach (var x in tmp) s.Q.Enqueue(x);
                    }
                    while (s.Q.Count > SR / 2) s.Q.Dequeue();      // 积压超过 0.5 秒就丢最旧的，防止越拖越晚
                }
                catch { dead.Add(kv.Key); }
            }
            foreach (var d in dead) { if (srcs[d] != null) srcs[d].Dispose(); srcs.Remove(d); }
            long due = sw.ElapsedMilliseconds * SR / 1000 - SR / 20;   // 比真实时间晚 50ms 输出，给各路攒数据
            if (due <= written) continue;
            int cnt = (int)(due - written);
            var outb = new byte[cnt * 2];
            for (int i = 0; i < cnt; i++)
            {
                int sum = 0;
                foreach (var s in srcs.Values) if (s != null && s.Q.Count > 0) sum += s.Q.Dequeue();
                if (sum > 32767) sum = 32767; else if (sum < -32768) sum = -32768;
                outb[2 * i] = (byte)(sum & 0xff); outb[2 * i + 1] = (byte)((sum >> 8) & 0xff);
            }
            stdout.Write(outb, 0, outb.Length); stdout.Flush(); written += cnt;
        }
    }

    [MTAThread]
    static int Main(string[] args)
    {
        try
        {
            if (args.Length >= 1 && args[0] == "sessions") return Sessions();
            if (args.Length >= 2 && args[0] == "excludename")
            {
                var skip = new HashSet<uint>();   // 第 3 个参数：另外要跳过的 PID，逗号分隔（同传程序自己播放的合成语音）
                if (args.Length >= 3) foreach (var x in args[2].Split(',')) { uint v; if (uint.TryParse(x, out v)) skip.Add(v); }
                return ExcludeNames(args[1], skip);
            }
            if (args.Length >= 2 && (args[0] == "exclude" || args[0] == "include"))
                return Capture(args[0] == "include", uint.Parse(args[1]));
            Console.Error.WriteLine("用法：proccap sessions | exclude <PID> | include <PID>");
            return 2;
        }
        catch (IOException) { return 0; }     // 下游关掉管道时正常退出
        catch (Exception e) { Console.Error.WriteLine("proccap 出错：" + e); return 1; }
    }
}
