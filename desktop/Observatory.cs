using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("尖塔观星台")]
[assembly: AssemblyProduct("尖塔观星台")]
[assembly: AssemblyDescription("杀戮尖塔 2 · 本地存档路线与卡牌预测")]
[assembly: AssemblyVersion("1.2.1.0")]
[assembly: AssemblyFileVersion("1.2.1.0")]

internal static class Program
{
    public const string Title = "尖塔观星台";
    public static readonly string Runtime = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "runtime");
    public static bool Check;

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindow(string className, string title);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr window, int command);

    private static Assembly LoadWebView(object sender, ResolveEventArgs args)
    {
        string name = new AssemblyName(args.Name).Name;
        if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms")
            return null;
        return Assembly.LoadFrom(Path.Combine(Runtime, name + ".dll"));
    }

    [STAThread]
    private static int Main(string[] args)
    {
        Check = args.Length == 1 && args[0] == "--check";
        AppDomain.CurrentDomain.AssemblyResolve += LoadWebView;
        bool first;
        using (var instance = new Mutex(true, @"Local\SpireObservatory." + (Check ? "Check" : "Main"), out first))
        {
            if (!first)
            {
                var window = FindWindow(null, Title);
                if (window != IntPtr.Zero) { ShowWindow(window, 9); SetForegroundWindow(window); }
                return Check ? 2 : 0;
            }
            try
            {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                return Run();
            }
            catch (Exception ex)
            {
                Error("启动失败，请完整解压软件并确认系统已安装 Microsoft Edge WebView2 运行时。", ex);
                return 1;
            }
        }
    }

    private static int Run()
    {
        using (var window = new Observatory())
        {
            Application.Run(window);
            return window.Result;
        }
    }

    public static void Error(string message, Exception ex)
    {
        if (Check) Console.Error.WriteLine(message + Environment.NewLine + ex);
        else MessageBox.Show(message + (ex == null ? "" : "\n\n" + ex.GetBaseException().Message),
                             Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}

internal sealed class Observatory : Form
{
    private Process host;
    private readonly System.Windows.Forms.Timer monitor = new System.Windows.Forms.Timer { Interval = 1500 };
    private WebView2 view;
    private bool closing;
    private string origin;
    public int Result = 1;

    public Observatory()
    {
        Text = Program.Title;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(12, 65, 108);
        var work = Screen.FromPoint(Cursor.Position).WorkingArea;
        Size = new Size(Math.Min(1680, work.Width * 9 / 10), Math.Min(1050, work.Height * 9 / 10));
        MinimumSize = new Size(560, 420);
        if (Program.Check) { ShowInTaskbar = false; Opacity = 0; }
        Controls.Add(new Label {
            Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter,
            ForeColor = Color.White, Text = "正在启动尖塔观星台…",
            Font = new Font("Microsoft YaHei UI", 13)
        });
    }

    private async Task<string> StartServer()
    {
        var start = new ProcessStartInfo {
            FileName = Path.Combine(Program.Runtime, "python.exe"),
            WorkingDirectory = Program.Runtime,
            Arguments = "-I -B -X utf8 -m host",
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
        };
        start.EnvironmentVariables.Remove("STS2_DATA_DIR");
        start.EnvironmentVariables.Remove("STS2_SAVE_PATH");
        host = Process.Start(start);
        host.ErrorDataReceived += (s, e) => { if (Program.Check && e.Data != null) Console.Error.WriteLine(e.Data); };
        host.BeginErrorReadLine();
        var ready = host.StandardOutput.ReadLineAsync();
        if (await Task.WhenAny(ready, Task.Delay(15000)) != ready)
            throw new TimeoutException("本地预测服务启动超时。");
        int port;
        if (!int.TryParse(await ready, out port) || port <= 0 || port > 65535)
            throw new IOException("本地预测服务启动失败，请确认 runtime 文件夹完整。");
        if (!closing)
        {
            // Keep stderr draining off the UI thread while the window closes.
            monitor.Tick += (s, e) => {
                if (!closing && host.HasExited) {
                    monitor.Stop();
                    Fail("预测服务意外退出，请重新打开软件。", null);
                }
            };
            monitor.Start();
        }
        return "http://127.0.0.1:" + port + "/";
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        try
        {
            CoreWebView2Environment.SetLoaderDllFolderPath(Program.Runtime);
            origin = await StartServer();
            if (closing) return;
            string profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                          "SpireObservatory", Program.Check ? "Check" : "WebView2");
            var env = await CoreWebView2Environment.CreateAsync(null, profile, null);
            if (closing) return;
            view = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = BackColor };
            Controls.Add(view);
            view.BringToFront();
            await view.EnsureCoreWebView2Async(env);
            if (closing) return;
            var core = view.CoreWebView2;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.IsZoomControlEnabled = true;
            core.NewWindowRequested += (s, a) => { a.Handled = true; };
            core.NavigationStarting += (s, a) => {
                // The existing export link downloads a local Blob.
                if (!a.Uri.StartsWith(origin, StringComparison.Ordinal) &&
                    !a.Uri.StartsWith("blob:" + origin, StringComparison.Ordinal)) a.Cancel = true;
            };
            core.NavigationCompleted += Loaded;
            core.Navigate(origin);
            view.Focus();
        }
        catch (WebView2RuntimeNotFoundException ex)
        {
            Fail("请安装 Microsoft Edge WebView2 运行时后重试。", ex);
        }
        catch (Exception ex) { Fail("启动未完成，请检查软件是否已完整解压。", ex); }
    }

    private async void Loaded(object sender, CoreWebView2NavigationCompletedEventArgs args)
    {
        if (closing) return;
        if (!args.IsSuccess) { Fail("无法打开本机预测页面。", null); return; }
        Result = 0;
        if (!Program.Check) return;
        try
        {
            var core = view.CoreWebView2;
            string result = await core.ExecuteScriptAsync(
                "!!(document.body.classList.contains('at-home') && " +
                "document.getElementById('enterRoutes').onclick && " +
                "document.getElementById('enterSearch').onclick && " +
                "document.getElementById('title').textContent === '尖塔观星台' && " +
                "document.getElementById('water').width > 0 && document.styleSheets.length)");
            if (result != "true") throw new Exception("首页资源未正常加载。");
            result = await core.ExecuteScriptAsync(
                "(()=>{document.getElementById('preferences').click();" +
                "return !!document.querySelector('dialog[open] #saveDirectory') && " +
                "!document.querySelector('#position,#pause')})()");
            if (result != "true") throw new Exception("存档位置设置未加载。");
            Console.WriteLine("OK " + origin);
            Close();
        }
        catch (Exception ex) { Fail("桌面自检失败。", ex); }
    }

    private void Fail(string message, Exception ex)
    {
        if (closing) return;
        Result = 1;
        Program.Error(message, ex);
        Close();
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        closing = true;
        monitor.Dispose();
        if (view != null) view.Dispose();
        if (host != null)
        {
            try
            {
                host.StandardInput.Close();
                if (!host.WaitForExit(2500)) host.Kill();
                host.WaitForExit();
            }
            catch (InvalidOperationException) { }
            finally { host.Dispose(); }
        }
        base.OnFormClosing(e);
    }
}
