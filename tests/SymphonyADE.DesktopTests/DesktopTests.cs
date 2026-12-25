using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace SymphonyADE.Tests;

public sealed class DesktopTests
{
    const uint WmGetIcon = 0x007F;
    const string ChildActivityText = "子 Agent · subAgentActivity · completed · 已完成";
    const string ChildAgentLimitKey = "agents.max_concurrent_threads_per_session";
    [DllImport("user32.dll", EntryPoint = "SendMessageW")]
    static extern nint SendMessage(nint window, uint message, nint wParam, nint lParam);

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task InteractsWithPowerShellThroughWindowsPseudoconsole(bool legacy)
    {
        var read = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        StringBuilder output = new();
        var shell = legacy ? new PowerShellHost(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
            new Version(5, 1), true) : await PowerShellHost.Current;
        await using var pty = new PowerShellTerminal(Path.GetTempPath(), shell, text =>
        {
            if (output.Append(text).ToString().Contains("中文測試413579")) read.TrySetResult();
        });
        pty.Resize(90, 18);
        await Task.Delay(1200);
        await pty.Write("Write-Output ('中文測試'+(413578+1))\r");
        try { await read.Task.WaitAsync(TimeSpan.FromSeconds(6)); }
        catch (TimeoutException) { throw new Exception(JsonSerializer.Serialize(output.ToString()) + " exited=" + pty.Exited + " code=" + pty.ExitCode); }
        if (legacy) Assert.Contains(PowerShellHost.Compatibility, output.ToString());
    }

    [Fact]
    public Task WebviewCanConnectNavigateAndOpenEditor() => InBrowser(async browser =>
    {
        await Exercise(browser);
        await NativeShell();
    });

    [Fact]
    public Task ChildAgentActivityRendersLiveAndFromHistory() => InBrowser(browser => Exercise(browser, childOnly: true));

    [Fact]
    public Task SubAgentLimitInputConvertsToInteger() => InBrowser(browser => Exercise(browser, childLimitCase: "convert"));
    [Fact]
    public Task SubAgentLimitBlankRemovesOverride() => InBrowser(browser => Exercise(browser, childLimitCase: "blank"));
    [Fact]
    public Task SubAgentLimitZeroIsRejectedWithoutSaving() => InBrowser(browser => Exercise(browser, childLimitCase: "zero"));
    [Fact]
    public Task SubAgentLimitNegativeIsRejectedWithoutSaving() => InBrowser(browser => Exercise(browser, childLimitCase: "negative"));
    [Fact]
    public Task SubAgentLimitFractionIsRejectedWithoutSaving() => InBrowser(browser => Exercise(browser, childLimitCase: "fraction"));
    [Fact]
    public Task SubAgentLimitOneIsAccepted() => InBrowser(browser => Exercise(browser, childLimitCase: "one"));
    [Fact]
    public Task SubAgentLimitMismatchedNormalizationIsRejected() => InBrowser(browser => Exercise(browser, childLimitCase: "mismatch"));
    [Fact]
    public Task SubAgentLimitMaxSafeIntegerIsAccepted() => InBrowser(browser => Exercise(browser, childLimitCase: "max-safe"));
    [Fact]
    public Task SubAgentLimitUnsafeIntegerIsRejected() => InBrowser(browser => Exercise(browser, childLimitCase: "unsafe"));
    [Fact]
    public Task SubAgentLimitIntegralDecimalIsAccepted() => InBrowser(browser => Exercise(browser, childLimitCase: "integral-decimal"));
    [Fact]
    public Task SubAgentLimitRoundedFractionIsRejectedWithoutSaving() => InBrowser(browser => Exercise(browser, childLimitCase: "rounded-fraction"));

    static async Task InBrowser(Func<WebView2, Task> action)
    {
        var result = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var thread = new Thread(() =>
        {
            var dispatcher = Dispatcher.CurrentDispatcher;
            dispatcher.InvokeAsync(async () =>
            {
                var browser = new WebView2();
                var window = new Window
                {
                    Content = browser,
                    Width = 1260,
                    Height = 830,
                    Left = -5000,
                    Top = 0,
                    WindowStartupLocation = WindowStartupLocation.Manual,
                    ShowInTaskbar = false,
                    ShowActivated = false
                };
                try
                {
                    window.Show();
                    await action(browser);
                    result.TrySetResult();
                }
                catch (Exception ex) { result.TrySetException(ex); }
                finally { browser.Dispose(); window.Close(); dispatcher.InvokeShutdown(); }
            });
            Dispatcher.Run();
        })
        { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        await result.Task.WaitAsync(TimeSpan.FromSeconds(85));
    }

    static async Task NativeShell()
    {
        using var clock = new ClockService();
        var shell = new MainWindow(clock);
        Assert.NotNull(shell.Icon);
        Assert.True(shell.ShowInTaskbar);
        shell.Left = -5000;
        shell.Top = 0;
        shell.ShowActivated = false;
        shell.WindowStartupLocation = WindowStartupLocation.Manual;
        try
        {
            shell.Show();
            var taskbarIcon = SendMessage(new WindowInteropHelper(shell).Handle, WmGetIcon, (nint)2, nint.Zero);
            Assert.NotEqual(nint.Zero, taskbarIcon);
            shell.ShowInTaskbar = false;
            for (int n = 0; n < 80; n++)
            {
                await Task.Delay(100);
                if (shell.Browser.CoreWebView2 is { } web &&
                    await web.ExecuteScriptAsync("Boolean(document.querySelector('#loginError') && document.querySelector('#url'))") == "true")
                    return;
            }
            Assert.Fail("The WPF shell did not receive the initial profile from the desktop bridge.");
        }
        finally { await shell.CloseShell(); }
    }

    static async Task Exercise(WebView2 browser, bool childOnly = false, string? childLimitCase = null)
    {
        var directory = Path.Combine(AppContext.BaseDirectory, "wwwroot");
        Assert.True(File.Exists(Path.Combine(directory, "main.js")), directory);
        var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Path.GetTempPath(), "ade-view-tests"));
        await browser.EnsureCoreWebView2Async(env);
        var web = browser.CoreWebView2;
        web.SetVirtualHostNameToFolderMapping("symphonyade.local", directory, CoreWebView2HostResourceAccessKind.Deny);
        var errors = new List<string>();
        await web.AddScriptToExecuteOnDocumentCreatedAsync("""
            window.addEventListener('error',e=>chrome.webview.postMessage({error:e.message}))
            window.addEventListener('unhandledrejection',e=>chrome.webview.postMessage({error:String(e.reason)}))
            """);
        var groups = new[] { new { id = 1, path = "Engineering" } };
        var projects = new[] { new { id = 3, path = "Engineering/Backend", defaultBranch = "main" } };
        var user = new { username = "development", name = "Development" };
        var item = new { key = "3:42", projectId = 3, iid = 42, title = "更新訂單明細的顯示方式" };
        var state = new
        {
            cfg = new
            {
                root = @"D:\Workspace",
                user,
                group = groups[0],
                server = new { url = "https://gitlab.example.com" },
                projects = new[] { new { id = 3, auto = false, target = "" } },
                dark = true,
                sync = true,
                pollSeconds = 30,
                autoClean = true,
                retentionDays = 7,
                maxAgents = 3,
                perProject = 1,
                codexPath = ""
            },
            fresh = true,
            busy = false,
            projects,
            issues = new[] { item },
            total = 1,
            filtered = 1,
            search = "",
            scope = "",
            page = 1,
            jobs = new[] { new { item.key, item.iid, item.title, eligible = true, canDelete = true, path = projects[0].path,
                phase = "Running", note = "Codex 執行中", work = "repo", tokens = 12580, branch = "symphony/1/42", target = "main" } },
            detail = new { description = "新增可折疊的明細區塊。" },
            selected = item
        };
        var workspaceState = JsonSerializer.SerializeToNode(state)!;
        var reviewState = workspaceState.DeepClone();
        reviewState["jobs"]![0]!["phase"] = "Review";
        reviewState["jobs"]![0]!["note"] = "已建立本機審查版本。";
        reviewState["detail"]!["testSummary"] = "訂單明細測試已通過。";
        reviewState["detail"]!["review"] = JsonSerializer.SerializeToNode(new
        {
            sha = new string('a', 40),
            files = new[] { new { type = "M", path = "Program.cs" } }
        });
        bool reviewing = false;
        int? deleteRequest = null;
        string? deleteKey = null;
        int workingReads = 0, reviewReads = 0, statusReads = 0, configurationSaves = 0;
        string? saved = null, reviewedSha = null;
        var job = workspaceState["jobs"]![0]!;
        string? detectedPath = @"C:\Tools\codex.exe";
        const string pickedPath = @"D:\My Tools\codex.exe";
        var options = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        var library = TemplateLibrary.Empty;
        bool exported = false;
        var codexReport = new CodexReadiness(CodexState.Restricted, "部分工具受企業政策限制",
            new("chatgpt", "enterprise", "d***@example.org", "Engineering", "not-for-web", true),
            "symphonyade/0.177.4", "openai",
            new([new("codex", 300, 82, DateTimeOffset.UtcNow.AddHours(1))], true, null),
            [new(":read-only", true), new("team", true), new(":danger-full-access", false)],
            Restrictions: new() { ["features.plugins"] = "管理政策 · false" });
        workspaceState["codex"] = JsonSerializer.SerializeToNode(codexReport, options);
        var testConfig = new Settings(@"D:\Workspace", new("https://gitlab.example.com"), new(1, "dev", "Demo", ""),
            new(1, "Engineering"), [new(3)]);
        var general = new CodexModel("general", "General Model", ["low", "high"], "low", true);
        var quick = new CodexModel("quick", "Quick Model", ["medium"], "medium", false);
        var workspaceModels = new CodexModelCatalog([general, quick], "quick", null);
        var projectModels = new CodexModelCatalog([general, quick, new("project-model", "Project", [], null, false)], null, null);
        bool delayModels = false;
        int? deferredModelRequest = null;
        string[] gitLabLabels = [Eligibility.Label, "bug", "ERP & <銷貨單>"];
        bool delayLabels = false, failLabels = false;
        int? deferredLabelRequest = null;
        var sample = new Job(new(3, 42, item.title, "範例", "opened", [1], [], "", DateTimeOffset.UtcNow),
            new(3, 1, "Engineering/Backend", "main", ""), "main");
        web.WebMessageReceived += (_, e) =>
        {
            var message = JsonNode.Parse(e.WebMessageAsJson)!;
            if (message["error"] != null) { errors.Add(message["error"]!.ToString()); return; }
            var op = message["action"]!.ToString();
            var parameters = message["args"]!;
            if (op.StartsWith("template", StringComparison.Ordinal))
            {
                try
                {
                    if (op == "templateLabels")
                    {
                        if (parameters["project"]!.GetValue<int>() != 3) throw new InvalidOperationException("錯誤的標籤範圍");
                        if (delayLabels)
                        {
                            delayLabels = false;
                            deferredLabelRequest = message["id"]!.GetValue<int>();
                            return;
                        }
                        if (failLabels) throw new InvalidOperationException("離線測試");
                    }
                    if (op == "templateSave") library = library.Save(parameters["id"]!.ToString(), parameters["kind"]!.ToString(),
                        parameters["title"]!.ToString(), parameters["text"]!.ToString());
                    if (op == "templateRoutes") library = library.WithRoutes(parameters["route"]!.Deserialize<TemplateRoutes>(options)!);
                    if (op == "templateWrite") exported = parameters["version"]!.ToString() == "fixture" &&
                        parameters["key"]!.ToString() == "3:42";
                    object result = op switch
                    {
                        "templateDocument" => DesktopModel.Document(parameters),
                        "templateLabels" => gitLabLabels,
                        "templatePreview" => DesktopModel.RoutePreview(library,testConfig,parameters,sample.Project,null),
                        "templateExport" => new TemplateExport("WORKFLOW.md","","# Example","fixture"),
                        "templateWrite" => "WORKFLOW.md",
                        _ => DesktopModel.LibraryView(library)
                    };
                    web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = message["id"]!.GetValue<int>(), result }, options));
                }
                catch (Exception ex)
                {
                    web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = message["id"]!.GetValue<int>(), error = ex.Message }));
                }
                return;
            }
            if (op == "deleteJob")
            {
                deleteKey = parameters["key"]!.GetValue<string>();
                deleteRequest = message["id"]!.GetValue<int>();
                reviewState["jobs"]![0]!["deleting"] = true;
                web.PostWebMessageAsJson("""{"type":"updated"}""");
                return;
            }
            if (op == "publish")
            {
                web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = message["id"]!.GetValue<int>(), result = true }, options));
                return;
            }
            if (op == "configurationModels" && delayModels)
            {
                delayModels = false;
                deferredModelRequest = message["id"]!.GetValue<int>();
                return;
            }
            if (op == "workingDiff") workingReads++;
            if (op == "gitStatus") statusReads++;
            if (op == "diff") { reviewReads++; reviewedSha = parameters["sha"]?.GetValue<string>(); }
            if (op == "save") saved = parameters["text"]!.GetValue<string>();
            if (op == "stop") { job["phase"] = "Paused"; job["note"] = "已中斷"; }
            if (op == "edit") { job["phase"] = "Editing"; job["note"] = "人工接手中"; }
            if (op == "terminal") job["terminal"] = true;
            if (op == "closeTerm")
            {
                job["terminal"] = false;
                web.PostWebMessageAsJson(JsonSerializer.Serialize(new { type = "termClosed", item.key }));
            }
            if (op == "configurationSave")
            {
                configurationSaves++;
                var value = parameters["draft"]!.Deserialize<Overrides>(options);
                testConfig = parameters["project"]!.GetValue<long>() == 0 ? testConfig with { Custom = value }
                    : testConfig with { Projects = [new(3, Custom: value)] };
            }
            if (op == "settings")
            {
                var args = message["args"]!;
                workspaceState["cfg"]!["codexPath"] = args["codexPath"]?.GetValue<string>();
                workspaceState["cfg"]!["pollSeconds"] = args["seconds"]?.GetValue<int>();
            }
            object? data = op switch
            {
                "init" => Array.Empty<object>(),
                "history" => new[]
                {
                    new { kind = "user", text = "將訂單明細改為可展開的區塊，預設只顯示訂單編號與總金額。" },
                    new { kind = "message", text = "我會先確認訂單資料的組成，再調整明細的展開方式，讓總金額在收合時也能看見。" },
                    new { kind = "command", text = "git status --short" },
                    new { kind = "output", text = " M Program.cs\n?? OrderDetails.cs" },
                    new { kind = "message", text = "明細區塊已經更新。接下來會測試空白訂單和多筆品項，確認展開後的金額正確。" },
                    new { kind = "command", text = "dotnet test --filter OrderDetails" },
                    new { kind = "tool", text = ChildActivityText }
                },
                "login" => new { account = user, groups },
                "group" => projects,
                "branches" => new[] { "main", "release" },
                "state" or "open" or "filter" => reviewing ? reviewState : workspaceState,
                "detectCodex" => detectedPath,
                "configurationDraft" => DesktopModel.Draft(testConfig, parameters, sample),
                "configurationModels" => parameters["project"]!.GetValue<long>() == 0 ? workspaceModels : projectModels,
                "encodingInspect" => new { culture = "zh-TW", uiCulture = "zh-TW", ansi = 950, shell = "7.7.1",
                    terminal = "UTF-8（中文往返成功）", git = true, big5First = false, big5 = true, warnings = Array.Empty<string>() },
                "configurationInspect" => new
                {
                    environment = codexReport,
                    network = new Dictionary<string, string> { ["HTTPS_PROXY"] = "已設定" },
                    version = "symphonyade/0.177.4",
                    sandbox = "ready",
                    layers = new[] { new { type = "user", active = true }, new { type = "project", active = true } },
                    local = new { web_search = "disabled", sandbox_mode = "workspace-write" },
                    models = new[] { "demo-model" },
                    requirements = new { },
                    mcp = new[] { "team-docs" },
                    apps = Array.Empty<string>(),
                    hooks = Array.Empty<string>(),
                    warnings = Array.Empty<string>(),
                    skills = new[] { "build", "test" },
                    plugins = new[] { "team-tools" }
                },
                "configurationSave" or "configurationCheck" => true,
                "pick" => pickedPath,
                "capture" => (reviewing = true),
                "gitStatus" => new[] { new Change("Program.cs", "M"), new Change("OrderDetails.cs", "?") },
                "workingDiff" => new FileDiff("class Program { }", workingReads == 1 ? "class Program { int Subtotal; }" : "class Program { int Updated; }",
                    new("UTF-8"), new("Big5")),
                "diff" => new FileDiff("class Program { }", "class Program { int Total; }", new("Big5"), new("UTF-8", true)),
                "preview" => new PublishPreview("once", new string('b', 40), new string('a', 40),
                    [new("Program.cs", "Big5 → UTF-8 BOM"), new("image.png", "二進位檔案", true)]),
                "files" => new[] { "Program.cs", "OrderDetails.cs", "Backend.csproj", "README.md" }
                    .Select(name => new { file = name, dir = false, name }),
                "read" => job["phase"]!.GetValue<string>() == "Editing"
                    ? new { text = "class Program { int Updated; }", version = "1", format = new TextFormat("Big5", NeedsConfirmation: true) }
                    : new { text = "class Program { }", version = "0", format = new TextFormat("UTF-8") },
                "save" => new { version = "2", format = new TextFormat("Big5") },
                "settings" or "dirty" => null,
                _ => null
            };
            web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = message["id"]!.GetValue<int>(), result = data }, options));
        };
        web.Navigate("https://symphonyade.local/index.html");
        async Task Wait(string assertion)
        {
            for (int n = 0; n < 100; n++)
            {
                await Task.Delay(70);
                if (errors.Count != 0) throw new Exception(string.Join(" | ", errors));
                if (await web.ExecuteScriptAsync("Boolean(" + assertion + ")") == "true") return;
            }
            throw new Exception(assertion + " " + await web.ExecuteScriptAsync("document.body.innerText.slice(0,650)"));
        }
        async Task Shot(string name)
        {
            var dir = Environment.GetEnvironmentVariable("ADE_PREVIEW");
            if (dir == null) return;
            Directory.CreateDirectory(dir);
            await Task.Delay(300);
            await using var file = File.Create(Path.Combine(dir, name + ".png"));
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, file);
        }
        Task<string> Click(string query) => web.ExecuteScriptAsync($"document.querySelector({JsonSerializer.Serialize(query)}).click()");
        async Task SelectOption(string key, string value)
        {
            var selection = await web.ExecuteScriptAsync($$"""
                (() => {
                    const select = document.querySelector('[data-option="{{key}}"]')
                    select.value = {{JsonSerializer.Serialize(value)}}
                    select.dispatchEvent(new Event('input', {bubbles:true}))
                    select.dispatchEvent(new Event('change', {bubbles:true}))
                    return select.value
                })()
                """);
            Assert.Equal(JsonSerializer.Serialize(value), selection);
            await Wait("!document.getElementById('preferences').inert");
        }
        async Task DelayRefresh()
        {
            delayModels = true;
            await Click("[data-pref=refreshModels]");
            await Wait("document.querySelector('[data-pref=refreshModels]').disabled && !document.getElementById('preferences').inert");
            Assert.NotNull(deferredModelRequest);
        }
        void ReplyToRefresh(CodexModelCatalog? result, string? error = null)
        {
            web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = deferredModelRequest, result, error }, options));
            deferredModelRequest = null;
        }
        const string model = "document.querySelector('select[data-option=model]')";
        const string effort = "document.querySelector('select[data-option=model_reasoning_effort]')";
        const string custom = "document.getElementById('customModel')";
        const string modelHint = "document.getElementById('modelHint')";
        const string effortHint = "document.getElementById('effortHint')";
        Task CheckCodex(string path, string status) => Wait(
            $"document.getElementById('codexPath')?.value === {JsonSerializer.Serialize(path)} && " +
            $"document.getElementById('codexStatus').textContent === {JsonSerializer.Serialize(status)}");
        async Task SaveSettings(string expectedPath)
        {
            await web.ExecuteScriptAsync("window.previousForm = document.getElementById('saveSettings')");
            await Click("#saveSettings .primary");
            await Wait("!window.previousForm.isConnected && document.getElementById('saveSettings')");
            Assert.Equal(expectedPath, workspaceState["cfg"]!["codexPath"]?.GetValue<string>());
        }
        async Task OpenWorkspace(bool initial)
        {
            await Wait("document.getElementById('url')");
            if (initial)
            {
                await web.ExecuteScriptAsync("for (const k of Object.keys(localStorage)) if (k.startsWith('studio:')) localStorage.removeItem(k)");
                await Shot("login");
            }
            await web.ExecuteScriptAsync("document.getElementById('url').value='https://gitlab.example.com';document.getElementById('token').value='fixture';document.getElementById('next').click()");
            await Wait("document.querySelector('[data-act=choose]')");
            if (initial) await Shot("group-selection");
            await Click("[data-act=choose]");
            await Wait("document.querySelector('.pickProject')");
            if (initial) await Shot("project-selection");
            await web.ExecuteScriptAsync("document.getElementById('root').value='workspace';document.querySelector('.pickProject').click();document.getElementById('next').click()");
            await Wait("document.querySelector('.item[data-act=task]')");
        }
        await OpenWorkspace(true);
        if (childOnly)
        {
            await Click(".item[data-act=task]");
            await Wait("document.querySelectorAll('#messages .msg.tool').length === 1 && document.querySelector('#messages .msg.tool')?.textContent.includes('subAgentActivity')");
            Assert.Equal(ChildActivityText, JsonSerializer.Deserialize<string>(await web.ExecuteScriptAsync("document.querySelector('#messages .msg.tool').textContent")));
            await web.ExecuteScriptAsync("document.getElementById('messages').replaceChildren()");
            web.PostWebMessageAsJson(JsonSerializer.Serialize(new { type = "event", item.key, kind = "tool", text = ChildActivityText }));
            await Wait("document.querySelectorAll('#messages .msg.tool').length === 1 && document.querySelector('#messages .msg.tool')?.textContent.includes('已完成')");
            Assert.Equal(ChildActivityText, JsonSerializer.Deserialize<string>(await web.ExecuteScriptAsync("document.querySelector('#messages .msg.tool').textContent")));
            return;
        }
        if (childLimitCase != null)
        {
            testConfig = testConfig with { Custom = new(RunSettings.Edit("", ChildAgentLimitKey, JsonValue.Create(4))) };
            await Click("[data-val=settings]");
            await Wait("document.querySelector('#seconds')");
            await Click("[data-tab=tools]");
            await Wait($"document.querySelector('input[data-option={JsonSerializer.Serialize(ChildAgentLimitKey)}]')");
            var (raw, accepted, expected) = childLimitCase switch
            {
                "convert" => ("2", true, (long?)2),
                "blank" => ("", true, (long?)null),
                "zero" => ("0", false, (long?)null),
                "negative" => ("-1", false, (long?)null),
                "fraction" => ("0.5", false, (long?)null),
                "one" => ("1", true, (long?)1),
                "mismatch" => ("2", false, (long?)null),
                "max-safe" => ("9007199254740991", true, (long?)9007199254740991),
                "unsafe" => ("9007199254740992", false, (long?)null),
                "integral-decimal" => ("2.0", true, (long?)2),
                "rounded-fraction" => ("2.0000000000000001", false, (long?)null),
                _ => throw new ArgumentOutOfRangeException(nameof(childLimitCase))
            };
            var rawJson = JsonSerializer.Serialize(raw);
            await web.ExecuteScriptAsync($$"""
                const input = document.querySelector('input[data-option="{{ChildAgentLimitKey}}"]')
                input.value = {{rawJson}}
                {{(childLimitCase == "mismatch" ? "Object.defineProperty(input, 'valueAsNumber', {configurable:true, get:()=>1})" : "")}}
                input.dispatchEvent(new Event('input', {bubbles:true}))
                """);
            await Wait("!document.getElementById('applyPrefs').disabled");
            await Click("[data-pref=save]");
            await Wait("!document.getElementById('prefError').hidden || document.getElementById('applyPrefs').disabled");
            var outcome = JsonNode.Parse(JsonSerializer.Deserialize<string>(await web.ExecuteScriptAsync("JSON.stringify({value:document.querySelector('input[data-option=\"agents.max_concurrent_threads_per_session\"]')?.value,disabled:document.getElementById('applyPrefs').disabled,errorHidden:document.getElementById('prefError').hidden,error:document.getElementById('prefError').textContent})"))!)!;
            if (accepted)
            {
                var readback = expected?.ToString(System.Globalization.CultureInfo.InvariantCulture) ?? "";
                Assert.True(outcome["disabled"]!.GetValue<bool>(), outcome.ToJsonString());
                Assert.True(outcome["errorHidden"]!.GetValue<bool>(), outcome.ToJsonString());
                Assert.Equal(readback, outcome["value"]!.GetValue<string>());
                Assert.Equal(1, configurationSaves);
                var local = RunSettings.Parse(testConfig.Custom?.Toml ?? "");
                var savedLimit = local["agents"]?["max_concurrent_threads_per_session"];
                if (expected == null) Assert.Null(savedLimit);
                else
                {
                    Assert.Equal(expected.Value.ToString(System.Globalization.CultureInfo.InvariantCulture), savedLimit?.ToString());
                    using var json = JsonDocument.Parse(savedLimit!.ToJsonString());
                    Assert.Equal(JsonValueKind.Number, json.RootElement.ValueKind);
                }
            }
            else
            {
                Assert.False(outcome["errorHidden"]!.GetValue<bool>(), outcome.ToJsonString());
                Assert.Equal(raw, outcome["value"]!.GetValue<string>());
                Assert.Equal(0, configurationSaves);
                Assert.Equal("4", RunSettings.Parse(testConfig.Custom?.Toml ?? "")["agents"]?["max_concurrent_threads_per_session"]?.ToString());
            }
            return;
        }
        await Wait("document.querySelector('#codexState')?.textContent.includes('剩餘 18%')");
        workspaceState["codex"]!["state"] = "Changed";
        workspaceState["codex"]!["canRun"] = false;
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#codexState')?.dataset.act === 'confirmCodex' && !document.querySelector('#notice').hidden");
        workspaceState["codex"] = JsonSerializer.SerializeToNode(codexReport, options);
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#codexState')?.dataset.act === 'checkCodex'");
        await Shot("overview");
        await Click("[data-val=settings]");
        await Wait("document.querySelector('#seconds').value==='30'");
        await CheckCodex(detectedPath, "已自動偵測");
        await Shot("settings");
        detectedPath = @"D:\New CLI\codex.exe";
        await SaveSettings("");
        await CheckCodex(detectedPath, "已自動偵測");
        await Click("[data-act=pick][data-val=codexPath]");
        await CheckCodex(pickedPath, "手動指定");
        await SaveSettings(pickedPath);
        await CheckCodex(pickedPath, "手動指定");
        await Click("[data-act=detectCodex]");
        await CheckCodex(detectedPath, "已自動偵測");
        await SaveSettings("");
        await CheckCodex(detectedPath, "已自動偵測");
        // A late response must not replace a path typed while detection was in progress.
        await web.ExecuteScriptAsync("""
            document.querySelector('[data-act=detectCodex]').click()
            const input = document.getElementById('codexPath')
            input.value = 'C:\\Manual\\codex.exe'
            input.dispatchEvent(new Event('input'))
            """);
        await Wait("!document.querySelector('[data-act=detectCodex]').disabled");
        await CheckCodex(@"C:\Manual\codex.exe", "手動指定");
        await SaveSettings(@"C:\Manual\codex.exe");
        detectedPath = null;
        await Click("[data-act=detectCodex]");
        await CheckCodex("", "找不到 Codex CLI，請手動指定");
        await web.ExecuteScriptAsync("document.getElementById('seconds').value='45'");
        await SaveSettings("");
        await CheckCodex("", "找不到 Codex CLI，請手動指定");
        await Wait("document.getElementById('seconds').value === '45'");
        await web.ExecuteScriptAsync("document.getElementById('toast').hidden=true");
        await Click("[data-tab=runtime]");
        await Wait("document.querySelector('#cfgScope') && document.querySelector('#preferences').innerText.includes('受限模式')");
        await Wait($"{model}?.selectedOptions[0].textContent.includes('quick') && {model}.options[1].textContent === 'General Model'");
        await Wait($"{effort}.length === 2 && {effort}.options[1].value === 'medium' && document.getElementById('applyPrefs').disabled");
        await Shot("runtime");
        await Wait("document.querySelector('[data-option=default_permissions] option:last-child').disabled");
        await SelectOption("default_permissions", "team");
        await Wait("document.querySelector('[data-option=sandbox_mode]').disabled && document.querySelector('.policyLock')");
        await SelectOption("default_permissions", "");
        await Wait("!document.querySelector('[data-option=sandbox_mode]').disabled");
        await Click("[data-pref=development]");
        await Wait("document.querySelector('[data-option=web_search]')?.value==='live'");
        await Click("[data-tab=tools]");
        await Wait("document.querySelector('[data-option=\"symphony.mcp\"]')?.value==='true'");
        await Wait("document.querySelector('[data-option=\"features.plugins\"]').disabled");
        await Shot("tools");
        await Click("[data-pref=inspect]");
        await Wait("document.querySelector('.sourceGrid') && document.querySelector('#preferences').innerText.includes('team-docs')");
        await Wait("document.querySelector('.sourceGrid').innerText.includes('live')");
        await Wait("document.querySelector('#encodingReport')?.innerText.includes('950（Big5）')");
        await Wait("document.querySelector('#codexReport')?.innerText.includes('HTTPS_PROXY') && document.querySelector('#codexReport')?.innerText.includes('d***@example.org')");
        await Wait("document.querySelector('#codexReport').innerText.includes('已用 82%')");
        await Shot("diagnosis");
        await Click("[data-tab=workflow]");
        await Wait("document.getElementById('promptMode')");
        await web.ExecuteScriptAsync("""
            const mode=document.getElementById('promptMode')
            mode.value='append'
            mode.dispatchEvent(new Event('input',{bubbles:true}))
            document.getElementById('template').value='新增需求 {{ issue.title }}'
            document.getElementById('turns').value='8'
            """);
        await Click("[data-pref=preview]");
        await Wait("document.querySelector('#preferences pre').innerText.includes('新增需求 更新訂單')");
        await Shot("workflow");
        await Click("[data-tab=advanced]");
        await Wait("document.querySelector('#prefEditor .monaco-editor .view-line')");
        await Shot("advanced");
        await Click("[data-pref=diff]");
        await Wait("document.querySelector('#prefEditor .monaco-diff-editor .view-line')");
        await Shot("settings-diff");
        await Click("#applyPrefs");
        await Wait("document.getElementById('applyPrefs').disabled");
        Assert.Equal(RunSettings.Development, testConfig.Custom!.Toml);
        Assert.Equal(8, WorkflowSettings.Parse(testConfig.Custom.Workflow).Turns);
        await Click("[data-tab=runtime]");
        await Wait($"{model}?.querySelector('option[value=general]')");
        await SelectOption("model", "general");
        await Wait($"{effort}.length === 3 && {effort}.options[1].value === 'low' && {effort}.options[2].value === 'high'");
        await SelectOption("model_reasoning_effort", "high");
        await Click("#applyPrefs");
        await Wait($"document.getElementById('applyPrefs').disabled && {model}.value === 'general' && {effort}.value === 'high'");
        Assert.Equal("general", testConfig.Resolve(0).Effective()["model"]!.ToString());
        Assert.Equal("high", testConfig.Resolve(0).Effective()["model_reasoning_effort"]!.ToString());
        await DelayRefresh();
        ReplyToRefresh(null, "找不到 Codex CLI");
        await Wait($"!{custom}.hidden && {custom}.value === 'general' && {modelHint}.classList.contains('warn')");
        await Click("[data-pref=refreshModels]");
        await Wait($"{custom}.hidden && {model}.value === 'general' && document.getElementById('applyPrefs').disabled");
        await DelayRefresh();
        await web.ExecuteScriptAsync("""
            const scope=document.getElementById('cfgScope')
            scope.value='3'
            scope.dispatchEvent(new Event('change',{bubbles:true}))
            """);
        await Wait("document.getElementById('cfgScope').value==='3' && document.querySelector('[data-option=web_search]').value===''");
        await Wait($"{model}.querySelector('option[value=project-model]') && {model}.selectedOptions[0].textContent.includes('繼承工作區 · general')");
        ReplyToRefresh(workspaceModels);
        await SelectOption("model", "quick");
        await Wait($"{model}.querySelector('option[value=project-model]') && {effort}.length === 2 && {effortHint}.textContent.includes('high')");
        await SelectOption("model_reasoning_effort", "medium");
        await SelectOption("model", "general");
        await Wait($"{effort}.value === 'medium' && {effort}.selectedOptions[0].disabled && {effortHint}.textContent.includes('不支援')");
        await Shot("model-warning");
        await Click("[data-reset=model_reasoning_effort]");
        await Wait($"{effort}.value === '' && {effort}.selectedOptions[0].textContent.includes('high') && !{effortHint}.classList.contains('warn')");
        await SelectOption("model", "project-model");
        await Wait($"{effort}.querySelector('option[value=xhigh]') && !{effortHint}.classList.contains('warn')");
        await DelayRefresh();
        await SelectOption("model", "__custom__");
        await web.ExecuteScriptAsync("""
            const customInput = document.getElementById('customModel')
            customInput.value = '  vendor/custom  '
            customInput.dispatchEvent(new Event('input', {bubbles:true}))
            """);
        ReplyToRefresh(null, "讀取模型清單逾時");
        await Wait($"{modelHint}.textContent.includes('無法讀取') && !{custom}.hidden && {custom}.value === '  vendor/custom  '");
        await DelayRefresh();
        ReplyToRefresh(new([], null, null));
        await Wait($"{modelHint}.textContent.includes('找不到') && {effort}.querySelector('option[value=xhigh]')");
        await Click("[data-pref=refreshModels]");
        await Wait($"{model}.querySelector('option[value=project-model]') && !{custom}.hidden && {custom}.value === '  vendor/custom  '");
        await Shot("model-custom");
        workspaceState["codexRevision"] = 2;
        workspaceState["codex"]!["identity"]!["workspace"] = "New workspace";
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#codexState')?.textContent.includes('New workspace')");
        await Wait("document.querySelector('#codexReport')?.textContent.includes('New workspace')");
        await Wait($"{model}.querySelector('option[value=project-model]') && !{custom}.hidden && {custom}.value === '  vendor/custom  '");
        await web.ExecuteScriptAsync("""
            const searchMode=document.querySelector('[data-option=web_search]')
            searchMode.value='disabled'
            searchMode.dispatchEvent(new Event('change',{bubbles:true}))
            """);
        await Wait("!document.getElementById('applyPrefs').disabled && document.querySelector('#preferences').innerText.includes('自訂模式')");
        await Click("#applyPrefs");
        await Wait("document.getElementById('applyPrefs').disabled");
        Assert.Equal("disabled", testConfig.Resolve(3).Effective()["web_search"]!.ToString());
        Assert.Equal("live", testConfig.Resolve(0).Effective()["web_search"]!.ToString());
        Assert.Equal("vendor/custom", testConfig.Resolve(3).Effective()["model"]!.ToString());
        Assert.Equal("general", testConfig.Resolve(0).Effective()["model"]!.ToString());
        await Click("[data-tab=tools]");
        await Wait("document.querySelector('[data-option=\"symphony.mcp\"]')");
        await Click("[data-tab=runtime]");
        await Wait($"{custom} && !{custom}.hidden && {custom}.value === 'vendor/custom'");
        await Click("[data-reset=model]");
        await Wait($"{model}.value === '' && {custom}.hidden && {model}.selectedOptions[0].textContent.includes('general')");
        await Click("#applyPrefs");
        await Wait("document.getElementById('applyPrefs').disabled");
        Assert.Null(RunSettings.Parse(testConfig.Projects.Single().Custom!.Toml)["model"]);
        Assert.Equal("general", testConfig.Resolve(3).Effective()["model"]!.ToString());
        await Click("[data-tab=templates]");
        await Wait("document.querySelectorAll('.tplItem').length===4");
        await Shot("templates");
        await Click("[data-tpl=copy][data-value=workflow-fix-bug]");
        await Wait("document.querySelector('#tplPreview')?.textContent.includes('Example/Backend#42') && !document.querySelector('#templateStudio').inert");
        await Wait("document.querySelector('#tplGitLab')?.checked && !document.querySelector('#tplTurns').disabled");
        await Click("[data-tpl=toggle]");
        await Wait("document.querySelector('#prefEditor .monaco-editor') && !document.querySelector('#templateStudio').inert");
        await Click("[data-tpl=toggle]");
        await Wait("document.querySelector('#tplBody') && !document.querySelector('#templateStudio').inert");
        await web.ExecuteScriptAsync("document.querySelector('#tplTitle').value='自訂修復';document.querySelector('#tplBody').value='解決 {{ issue.title }}'");
        await Click("[data-tpl=save]");
        await Wait("document.querySelectorAll('.tplItem').length===5");
        Assert.Equal("自訂修復", Assert.Single(library.Custom).Title);
        await Click("[data-tpl=tab][data-value=skill]");
        await Click("[data-tpl=new]");
        await Wait("document.querySelector('#tplName') && !document.querySelector('#templateStudio').inert");
        await web.ExecuteScriptAsync("""
            document.querySelector('#tplTitle').value='查核訂單'
            document.querySelector('#tplName').value='check-orders'
            document.querySelector('#tplDescription').value='確認訂單明細'
            document.querySelector('#tplBody').value='檢查數量。'
            """);
        await Click("[data-tpl=save]");
        await Wait("document.querySelectorAll('.tplItem').length===5 && document.querySelector('#templateStudio').innerText.includes('check-orders')");
        await Click("[data-tpl=tab][data-value=routes]");
        await Wait("document.querySelector('#tplScope')?.value==='3' && !document.querySelector('#templateStudio').inert");
        await Wait("document.querySelector('#tplNewLabel').options.length === 4 && document.getElementById('tplSuggestions').options.length === 3");
        await web.ExecuteScriptAsync("document.querySelector('#tplNewLabel').value='bug'");
        await Click("[data-tpl=add]");
        await Wait("document.querySelector('[data-label]')?.value==='bug' && !document.querySelector('#templateStudio').inert");
        await web.ExecuteScriptAsync("""
            document.querySelector('[data-rule="0"] [data-flow]').value='workflow-fix-bug'
            document.querySelector('[data-rule="0"] [value="skill-fix-bug"]').checked=true
            document.querySelector('#tplLabels').value='bug'
            """);
        await Click("[data-tpl=preview]");
        await Wait("document.querySelector('#tplMessages').textContent.includes('標籤 bug') && document.querySelector('#tplPreview').textContent.includes('$fix-bug')");
        await Shot("template-rules");
        await Click("[data-tpl=save]");
        await Wait("!document.querySelector('#templateStudio').inert");
        await Wait("document.querySelector('#tplLabels').value==='bug' && document.querySelector('#tplMessages').textContent.includes('標籤 bug')");
        Assert.Equal("workflow-fix-bug", library.Select(3, ["bug"])?.Id);
        // The catalog includes labels absent from every visible Issue. Refresh must leave the rule draft intact.
        await web.ExecuteScriptAsync("document.getElementById('tplNewLabel').value='ERP & <銷貨單>'");
        await Click("[data-tpl=add]");
        await Wait("document.querySelector('[data-rule=\"1\"] [data-label]')?.value==='ERP & <銷貨單>' && !document.getElementById('templateStudio').inert");
        await web.ExecuteScriptAsync("""
            const row = document.querySelector('[data-rule="1"]')
            row.querySelector('[data-flow]').value = [...row.querySelector('[data-flow]').options].find(o=>o.textContent==='自訂修復').value
            row.querySelector('[data-skill][value="skill-fix-bug"]').checked = true
            row.querySelector('[data-skill]:not([value^="skill-"])').checked = true
            """);
        await Click("[data-rule='1'] [data-tpl=simulate]");
        await Wait("document.getElementById('tplMessages').textContent.includes('自訂修復') && document.getElementById('tplPreview').textContent.includes('$check-orders')");
        failLabels = true;
        await Click("[data-tpl=reloadLabels]");
        await Wait("document.getElementById('tplLabelStatus').textContent.includes('離線測試') && document.getElementById('tplNewLabel').options.length===4");
        failLabels = false;
        gitLabLabels = ["bug", "新標籤"];
        await Click("[data-tpl=reloadLabels]");
        await Wait("document.getElementById('tplNewLabel').options.length===3 && !document.querySelector('[data-rule=\"1\"] [data-label-hint]').hidden");
        await Click("[data-tpl=save]");
        await Wait("!document.getElementById('templateStudio').inert && document.getElementById('tplStatus').textContent===''");
        var customSelection = library.Select(3, ["ERP & <銷貨單>"]);
        Assert.Equal("自訂修復", customSelection?.Title);
        Assert.Equal(new[] { "fix-bug", "check-orders" }, customSelection!.Skills.Select(s => s.Name));
        delayLabels = true;
        await Click("[data-tpl=reloadLabels]");
        await Wait("document.querySelector('[data-tpl=reloadLabels]').disabled");
        Assert.NotNull(deferredLabelRequest);
        await web.ExecuteScriptAsync("document.getElementById('tplScope').value='0';document.getElementById('tplScope').dispatchEvent(new Event('change',{bubbles:true}))");
        await Wait("!document.getElementById('tplNewLabel') && !document.getElementById('templateStudio').inert");
        web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = deferredLabelRequest, result = new[] { "過期清單" } }));
        await Click("[data-tab=general]");
        await Wait("!document.getElementById('saveSettings').hidden && !document.getElementById('prefTabs').inert");
        gitLabLabels = [];
        await Click("[data-act=labelRoutes][data-val='3']");
        await Wait("document.getElementById('tplScope')?.value==='3' && document.getElementById('tplLabelStatus').textContent.includes('沒有可用標籤')");
        await Wait("document.getElementById('tplNewLabel').disabled && document.querySelectorAll('[data-label]').length===2 && !document.getElementById('preferences').inert");
        await Click("[data-rule='1'] [data-tpl=simulate]");
        await Wait("document.getElementById('tplMessages').textContent.includes('自訂修復') && !document.getElementById('templateStudio').inert");
        Assert.Equal("symphony:ready\nERP & <銷貨單>",
            JsonSerializer.Deserialize<string>(await web.ExecuteScriptAsync("document.getElementById('tplLabels').value")));
        await Click("[data-val=dashboard]");
        await Wait("document.querySelector('.item[data-act=task]')");
        await Click(".item[data-act=task]");
        await Wait("document.querySelector('.file') && document.querySelector('#codexTab[aria-selected=true]') && document.querySelector('#messages .command')");
        await Wait("document.querySelector('#chatbuttons [data-act=deleteJob]')?.innerText.includes('刪除本機任務') && document.querySelector('#chatbuttons .deleteTask').innerText.includes('無法復原')");
        await Wait("document.querySelector('#app.compact') && document.querySelector('#inspector').offsetWidth > 0 && document.querySelector('#chat').offsetWidth > document.querySelector('#inspector').offsetWidth");
        await Wait("Math.abs(document.querySelector('#sideTabs').getBoundingClientRect().bottom - document.querySelector('#inspector').getBoundingClientRect().bottom) < 1");
        await web.ExecuteScriptAsync("document.getElementById('toast').hidden=true");
        await Shot("studio");
        await Click("#top [data-act=left]");
        await Wait("document.querySelector('#nav').offsetWidth > 150");
        await Click("#top [data-act=right]");
        await Wait("document.querySelector('#inspector').offsetWidth === 0 && document.querySelector('#center').offsetWidth === document.querySelector('#studio').offsetWidth");
        await Click("#top [data-act=left]");
        await Click("#top [data-act=right]");
        await web.ExecuteScriptAsync("document.getElementById('instruction').value='保留這段草稿'");
        await Click(".file");
        await Wait("document.querySelector('#editor .monaco-editor .view-line')");
        job["phase"] = "Waiting";
        workspaceState["request"] = JsonSerializer.SerializeToNode(new { id = "q", kind = "approval", text = "請核准測試", questions = Array.Empty<object>() });
        web.PostWebMessageAsJson(JsonSerializer.Serialize(new { type = "event", item.key, kind = "message", text = "測試需要你核准。" }));
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#waiting').innerText === '等待核准' && document.querySelector('#top .pill').innerText === '等待核准' && document.querySelector('#chat').hidden && document.querySelector('#editor').offsetWidth > 0");
        await Shot("waiting");
        await Click("#codexTab");
        await Wait("document.querySelector('#messages').innerText.includes('需要你核准') && document.querySelector('#instruction').value==='保留這段草稿' && document.querySelector('#reply [data-act=approve]')");
        workspaceState["request"] = null;
        job["phase"] = "Running";
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#waiting').hidden");
        Assert.Equal(0, statusReads);
        await Click("#gitTab");
        await Wait("document.querySelector('#gitChanges [data-act=working]')");
        await Click("#gitChanges [data-act=working]");
        await Wait("document.querySelector('#editor .monaco-diff-editor') && document.querySelector('#editor').innerText.includes('Subtotal')");
        Assert.True(workingReads > 0);
        Assert.Equal(0, reviewReads);
        await Shot("working-diff");
        await Click("#top [data-act=right]");
        var readsBeforeHiding = statusReads;
        await Wait("document.querySelector('#editor').innerText.includes('Updated')");
        Assert.Equal(readsBeforeHiding, statusReads);
        await Click("#top [data-act=right]");
        await Click("#codexTab");
        await Click("#chatbuttons [data-act=stop]");
        await Wait("document.querySelector('#chatbuttons [data-act=edit]')");
        await Click("#chatbuttons [data-act=edit]");
        await Wait("document.querySelector('#chatbuttons [data-act=terminal]')");
        await Click("[data-act=exportTemplate]");
        await Wait("document.querySelector('#tplDiff .monaco-diff-editor') && !document.querySelector('#tplWrite').disabled");
        await Click("#tplWrite");
        await Wait("!document.querySelector('#modal').open && document.querySelector('#fileTabs').textContent.includes('WORKFLOW.md')");
        Assert.True(exported);
        await Click("#fileTabs [aria-selected=true] + [data-act=closeFile]");
        await Click("#codexTab");
        await Click("#chatbuttons [data-act=terminal]");
        await Wait("document.querySelector('#terminal .xterm')");
        await Click("#chatbuttons [data-act=closeTerm]");
        await Wait("document.querySelector('#terminal').hidden");
        await Click("#fileTabs [data-act=tab]");
        await Wait("document.querySelector('#tools [data-act=confirmBig5]') && !document.querySelector('#tools [data-act=save]')");
        await Click("#tools [data-act=confirmBig5]");
        await Wait("document.querySelector('#tools [data-act=save]') && document.querySelector('#editor').innerText.includes('Updated')");
        await web.ExecuteScriptAsync("document.querySelector('#editor .native-edit-context, #editor textarea.inputarea').focus()");
        await web.CallDevToolsProtocolMethodAsync("Input.insertText", """{"text":"/* retained */"}""");
        await Wait("document.querySelector('#fileTabs').textContent.includes('●')");
        job["phase"] = "Ineligible";
        job["eligible"] = false;
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#fileTabs').textContent.includes('●') && document.querySelector('#tools [data-act=save]') && document.querySelector('#tools').innerText.includes('僅可保存')");
        Assert.Equal("null", await web.ExecuteScriptAsync("document.querySelector('#chatbuttons [data-act=edit]')"));
        Assert.Equal("null", await web.ExecuteScriptAsync("document.querySelector('#chatbuttons [data-act=resume]')"));
        await Click("#codexTab");
        await Click("#chatbuttons [data-act=deleteJob]");
        await Wait("document.querySelector('#toast').textContent.includes('請先儲存檔案')");
        Assert.Null(deleteRequest);
        await Click("#fileTabs [data-act=tab]");
        await Click("#tools [data-act=save]");
        await Wait("!document.querySelector('#fileTabs').textContent.includes('●')");
        Assert.Contains("retained", saved);
        job["phase"] = "Editing";
        job["eligible"] = true;
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#chatbuttons [data-act=capture]')");
        await web.ExecuteScriptAsync("document.getElementById('toast').hidden=true");
        await Click("#tools [data-act=capture]");
        await Wait("document.querySelector('#git [data-act=diff]')");
        await Click("[data-act=diff]");
        await Wait("document.querySelector('#editor .monaco-diff-editor .view-line') && document.querySelector('#tools [data-act=feedback]')");
        reviewState["jobs"]![0]!["eligible"] = false;
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("!document.querySelector('#chatbuttons [data-act=preview]') && !document.querySelector('#chatbuttons [data-act=changes]') && !document.querySelector('#tools [data-act=preview]')");
        reviewState["jobs"]![0]!["eligible"] = true;
        web.PostWebMessageAsJson("""{"type":"updated"}""");
        await Wait("document.querySelector('#chatbuttons [data-act=preview]') && document.querySelector('#tools [data-act=preview]')");
        Assert.Equal(1, reviewReads);
        await Wait("document.querySelector('#tools').textContent.includes('UTF-8 BOM')");
        Assert.Equal(new string('a', 40), reviewedSha);
        await Wait("document.querySelectorAll('#fileTabs [role=tab]').length === 3");
        await Shot("diff");
        await Click("[data-act=feedback]");
        await Wait("document.querySelector('#instruction').value === '保留這段草稿\\nProgram.cs L1 ' && !document.querySelector('#chat').hidden");
        await Click("#chatbuttons [data-act=preview]");
        await Wait("document.querySelector('#modal[open] [data-act=publish]') && document.querySelector('#modal').innerText.includes('b'.repeat(40))");
        await Wait("document.querySelector('[data-act=publish]').disabled && document.querySelector('#modal').innerText.includes('Big5 → UTF-8 BOM')");
        await Click("#encodingConfirmed");
        await Wait("!document.querySelector('[data-act=publish]').disabled");
        await Shot("review");
        await Click("[data-act=publish]");
        await Wait("!document.querySelector('#modal').open && !document.querySelector('#toast').hidden && document.querySelector('#toast').textContent === '已建立草稿 MR'");
        await Click("#top [data-act=theme]");
        var window = Window.GetWindow(browser)!;
        window.Width = 980;
        window.Height = 660;
        await Wait("document.querySelector('html.light') && window.innerWidth <= 980 && document.querySelector('#studio').scrollWidth === document.querySelector('#studio').clientWidth");
        await Shot("studio-small-light");
        await Click("#fileTabs [data-act=tab]");
        for (int i = 0; i < 3; ++i)
            await Click("#fileTabs [aria-selected=true] + [data-act=closeFile]");
        await Wait("document.querySelector('#codexTab[aria-selected=true]') && !document.querySelector('#chat').hidden");
        await Click("#top [data-act=left]");
        await Click("#top [data-act=right]");
        web.Reload();
        await OpenWorkspace(false);
        await Click(".item[data-act=task]");
        await Wait("!document.querySelector('#studio').hidden && !document.querySelector('#app.compact') && document.querySelector('#inspector').hidden");
        await Click("#top [data-act=right]");
        await Wait("document.querySelector('#gitTab[aria-selected=true]') && document.querySelector('#git [data-act=working]')");
        await Click("[data-val=worktrees]");
        await Wait("document.querySelector('#view .worktree [data-act=deleteJob]')?.dataset.val === '3:42'");
        await Shot("worktrees");
        await Click("[data-val=issues]");
        await Wait("document.querySelector('.item[data-act=task]')");
        await Click(".item[data-act=task]");
        await Wait("!document.querySelector('#studio').hidden && document.querySelector('#git [data-act=diff]')");
        await Click("#git [data-act=diff]");
        await Wait("document.querySelector('#fileTabs [role=tab]')");
        await Click("#codexTab");
        await Click("#chatbuttons [data-act=deleteJob]");
        await Wait("document.querySelector('#chatbuttons').innerText.includes('正在刪除') && !document.querySelector('#chatbuttons button') && !document.querySelector('dialog[open]')");
        Assert.Equal(item.key, deleteKey);
        Assert.NotNull(deleteRequest);
        reviewState["jobs"]![0]!["deleting"] = false;
        web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = deleteRequest, error = "任務分支有額外提交" }));
        deleteRequest = null;
        await Wait("document.getElementById('toast').innerText.includes('額外提交') && !document.getElementById('studio').inert && document.querySelector('#fileTabs [role=tab]') && document.querySelector('#chatbuttons [data-act=deleteJob]')");
        await Click("#chatbuttons [data-act=deleteJob]");
        await Wait("document.getElementById('studio').inert && document.querySelector('#chatbuttons').innerText.includes('正在刪除')");
        Assert.NotNull(deleteRequest);
        reviewState["jobs"] = new JsonArray();
        reviewState["detail"] = null;
        reviewState["issues"]![0]!["manualOnly"] = true;
        web.PostWebMessageAsJson(JsonSerializer.Serialize(new { id = deleteRequest, result = true }));
        await Wait("document.querySelector('#studio').hidden && document.querySelector('#view').innerText.includes('等待手動派工') && document.querySelector('#toast').textContent === '已刪除本機任務'");
        await Wait("!document.querySelector('#messages .msg, #fileTabs [role=tab], #git [data-act=diff]') && !document.getElementById('instruction').value");
        await Shot("deleted-issue");
        await Click(".item[data-act=task]");
        await Wait("document.querySelector('#modal[open] [data-act=start]')?.dataset.val === '3:42' && document.querySelector('#target').options.length === 2");
        await Shot("dispatch");
        Assert.Empty(errors);
    }
}
