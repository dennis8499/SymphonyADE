using System.ComponentModel;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using Microsoft.Web.WebView2.Core;
using Forms = System.Windows.Forms;

namespace SymphonyADE;

public partial class MainWindow : Window
{
    const string Page = "https://symphonyade.local/index.html";
    readonly DesktopModel model;
    readonly ClockService clock;
    readonly Forms.NotifyIcon tray;
    bool exiting, loaded;
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    public MainWindow(ClockService clock)
    {
        InitializeComponent();
        this.clock = clock;
        Width = Math.Min(Width, SystemParameters.WorkArea.Width * 0.95);
        Height = Math.Min(Height, SystemParameters.WorkArea.Height * 0.95);
        model = new DesktopModel(this, Send, Notify);
        DataContext = model;
        tray = new Forms.NotifyIcon
        {
            Text = "SymphonyADE",
            Icon = System.Drawing.Icon.ExtractAssociatedIcon(Environment.ProcessPath!) ??
            System.Drawing.SystemIcons.Application,
            Visible = true,
            ContextMenuStrip = new()
        };
        tray.ContextMenuStrip.Items.Add("開啟 SymphonyADE", null, (_, _) => ShowApp());
        tray.ContextMenuStrip.Items.Add("結束", null, async (_, _) => await ExitApp());
        tray.DoubleClick += (_, _) => ShowApp();
        tray.BalloonTipClicked += (_, _) => ShowApp();
        Loaded += Initialize;
        Closing += ClosingApp;
        clock.Pulse += Pulse;
    }
    void ShowApp() { Show(); WindowState = WindowState.Normal; Activate(); }
    void Notify(string text) => tray.ShowBalloonTip(3000, "SymphonyADE", text, Forms.ToolTipIcon.Info);
    void ClosingApp(object? sender, CancelEventArgs e)
    {
        if (exiting) return;
        e.Cancel = true;
        Hide();
        Notify("工作將在背景繼續。從系統匣選擇「結束」可停止程式。");
    }
    async Task ExitApp()
    {
        if (exiting || !model.CanLeave()) return;
        try { await CloseShell(); }
        finally { Application.Current.Shutdown(); }
    }
    async void Initialize(object sender, RoutedEventArgs args)
    {
        try
        {
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Store.Home, "browser"));
            await Browser.EnsureCoreWebView2Async(env);
            var web = Browser.CoreWebView2;
            web.Settings.AreDevToolsEnabled = false;
            web.Settings.AreDefaultContextMenusEnabled = false;
            web.Settings.IsPasswordAutosaveEnabled = false;
            web.Settings.IsGeneralAutofillEnabled = false;
            web.Settings.AreHostObjectsAllowed = false;
            web.SetVirtualHostNameToFolderMapping("symphonyade.local", Path.Combine(AppContext.BaseDirectory, "wwwroot"), CoreWebView2HostResourceAccessKind.Deny);
            web.NavigationStarting += (_, e) => e.Cancel = e.Uri != Page;
            web.FrameNavigationStarting += (_, e) => e.Cancel = true;
            web.NewWindowRequested += (_, e) => e.Handled = true;
            web.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
            web.WebMessageReceived += OnRequest;
            web.Navigate(Page);
        }
        catch (Exception ex)
        {
            MessageBox.Show("無法載入桌面環境，請確認已安裝 WebView2 Runtime。\n" + ex.Message);
            await ExitApp();
        }
    }
    internal async Task CloseShell()
    {
        exiting = true;
        clock.Pulse -= Pulse;
        try { await model.DisposeAsync(); }
        finally { tray.Dispose(); Browser.Dispose(); Close(); }
    }
    void Send(object payload)
    {
        if (!exiting && Browser.CoreWebView2?.Source == Page)
            Browser.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(payload, Json));
    }
    async void OnRequest(object? sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (args.Source != Page || exiting) return;
        int id = 0;
        try
        {
            var data = JsonNode.Parse(args.WebMessageAsJson)!;
            id = data["id"]!.GetValue<int>();
            var action = data["action"]!.GetValue<string>();
            if (action == "quit") { await ExitApp(); return; }
            if (action == "init") loaded = true;
            var result = await model.Handle(action, data["args"]!);
            Send(new { id, result });
        }
        catch (Exception ex) { Send(new { id, error = model.Safe(ex.Message) }); }
    }
    void Pulse() => Dispatcher.InvokeAsync(async () =>
    {
        if (exiting || !loaded) return;
        try { await model.Tick(); }
        catch (Exception ex) { Send(new { type = "notice", text = model.Safe(ex.Message) }); }
    });
}
