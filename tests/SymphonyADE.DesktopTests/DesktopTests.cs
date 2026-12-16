using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace SymphonyADE.Tests;

public sealed class DesktopTests
{
    [Fact]
    public async Task InteractsWithPowerShellThroughWindowsPseudoconsole()
    {
        var read = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        StringBuilder output = new();
        await using var pty = new PowerShellTerminal(Path.GetTempPath(), text =>
        {
            if (output.Append(text).ToString().Contains("413579")) read.TrySetResult();
        });
        pty.Resize(90, 18);
        await Task.Delay(1200);
        await pty.Write("Write-Output (413578+1)\r");
        try { await read.Task.WaitAsync(TimeSpan.FromSeconds(6)); }
        catch (TimeoutException) { throw new Exception(JsonSerializer.Serialize(output.ToString()) + " exited=" + pty.Exited + " code=" + pty.ExitCode); }
    }

    [Fact]
    public async Task WebviewCanConnectNavigateAndOpenEditor()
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
                    await Exercise(browser);
                    await NativeShell();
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
        await result.Task.WaitAsync(TimeSpan.FromSeconds(50));
    }

    static async Task NativeShell()
    {
        using var clock = new ClockService();
        var shell = new MainWindow(clock)
        {
            Left = -5000,
            Top = 0,
            ShowActivated = false,
            ShowInTaskbar = false,
            WindowStartupLocation = WindowStartupLocation.Manual
        };
        try
        {
            shell.Show();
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

    static async Task Exercise(WebView2 browser)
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
            jobs = new[] { new { item.key, item.iid, item.title, eligible = true, path = projects[0].path,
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
        int workingReads = 0, reviewReads = 0, statusReads = 0;
        string? saved = null, reviewedSha = null;
        var job = workspaceState["jobs"]![0]!;
        string? detectedPath = @"C:\Tools\codex.exe";
        const string pickedPath = @"D:\My Tools\codex.exe";
        var options = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        var testConfig = new Settings(@"D:\Workspace", new("https://gitlab.example.com"), new(1, "dev", "Demo", ""),
            new(1, "Engineering"), [new(3)]);
        var sample = new Job(new(3, 42, item.title, "範例", "opened", [1], [], "", DateTimeOffset.UtcNow),
            new(3, 1, "Engineering/Backend", "main", ""), "main");
        web.WebMessageReceived += (_, e) =>
        {
            var message = JsonNode.Parse(e.WebMessageAsJson)!;
            if (message["error"] != null) { errors.Add(message["error"]!.ToString()); return; }
            var op = message["action"]!.ToString();
            var parameters = message["args"]!;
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
                    new { kind = "command", text = "dotnet test --filter OrderDetails" }
                },
                "login" => new { account = user, groups },
                "group" => projects,
                "state" or "open" or "filter" => reviewing ? reviewState : workspaceState,
                "detectCodex" => detectedPath,
                "configurationDraft" => DesktopModel.Draft(testConfig, parameters, sample),
                "configurationInspect" => new
                {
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
                "workingDiff" => new { before = "class Program { }", after = workingReads == 1 ? "class Program { int Subtotal; }" : "class Program { int Updated; }" },
                "diff" => new { before = "class Program { }", after = "class Program { int Total; }" },
                "preview" => new { approval = "once", head = new string('b', 40) },
                "files" => new[] { "Program.cs", "OrderDetails.cs", "Backend.csproj", "README.md" }
                    .Select(name => new { file = name, dir = false, name }),
                "read" => job["phase"]!.GetValue<string>() == "Editing"
                    ? new { text = "class Program { int Updated; }", version = "1" }
                    : new { text = "class Program { }", version = "0" },
                "save" => "2",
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
            await Click("[data-act=choose]");
            await Wait("document.querySelector('.pickProject')");
            await web.ExecuteScriptAsync("document.getElementById('root').value='workspace';document.querySelector('.pickProject').click();document.getElementById('next').click()");
            await Wait("document.querySelector('.item[data-act=task]')");
        }
        await OpenWorkspace(true);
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
        await Shot("runtime");
        await Click("[data-pref=development]");
        await Wait("document.querySelector('[data-option=web_search]')?.value==='live'");
        await Click("[data-tab=tools]");
        await Wait("document.querySelector('[data-option=\"symphony.mcp\"]')?.value==='true'");
        await Shot("tools");
        await Click("[data-pref=inspect]");
        await Wait("document.querySelector('.sourceGrid') && document.querySelector('#preferences').innerText.includes('team-docs')");
        await Wait("document.querySelector('.sourceGrid').innerText.includes('live')");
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
        await Wait("document.querySelector('[data-option=web_search]')");
        await web.ExecuteScriptAsync("""
            const scope=document.getElementById('cfgScope')
            scope.value='3'
            scope.dispatchEvent(new Event('change',{bubbles:true}))
            """);
        await Wait("document.getElementById('cfgScope').value==='3' && document.querySelector('[data-option=web_search]').value===''");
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
        await Click("[data-val=dashboard]");
        await Wait("document.querySelector('.item[data-act=task]')");
        await Click(".item[data-act=task]");
        await Wait("document.querySelector('.file') && document.querySelector('#codexTab[aria-selected=true]') && document.querySelector('#messages .command')");
        await Wait("document.querySelector('#app.compact') && document.querySelector('#inspector').offsetWidth > 0 && document.querySelector('#chat').offsetWidth > document.querySelector('#inspector').offsetWidth");
        await Wait("document.querySelector('#sideTabs').getBoundingClientRect().bottom === document.querySelector('#inspector').getBoundingClientRect().bottom");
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
        await Click("#chatbuttons [data-act=terminal]");
        await Wait("document.querySelector('#terminal .xterm')");
        await Click("#chatbuttons [data-act=closeTerm]");
        await Wait("document.querySelector('#terminal').hidden");
        await Click("#fileTabs [data-act=tab]");
        await Wait("document.querySelector('#tools [data-act=save]') && document.querySelector('#editor').innerText.includes('Updated')");
        await web.ExecuteScriptAsync("document.querySelector('#editor .native-edit-context, #editor textarea.inputarea').focus()");
        await web.CallDevToolsProtocolMethodAsync("Input.insertText", """{"text":"/* retained */"}""");
        await Wait("document.querySelector('#fileTabs').textContent.includes('●')");
        await Click("#codexTab");
        await Click("#fileTabs [data-act=tab]");
        await Wait("document.querySelector('#editor').innerText.includes('retained')");
        await Click("#tools [data-act=save]");
        await Wait("!document.querySelector('#fileTabs').textContent.includes('●')");
        Assert.Contains("retained", saved);
        await web.ExecuteScriptAsync("document.getElementById('toast').hidden=true");
        await Click("#tools [data-act=capture]");
        await Wait("document.querySelector('#git [data-act=diff]')");
        await Click("[data-act=diff]");
        await Wait("document.querySelector('#editor .monaco-diff-editor .view-line') && document.querySelector('#tools [data-act=feedback]')");
        Assert.Equal(1, reviewReads);
        Assert.Equal(new string('a', 40), reviewedSha);
        await Wait("document.querySelectorAll('#fileTabs [role=tab]').length === 3");
        await Shot("diff");
        await Click("[data-act=feedback]");
        await Wait("document.querySelector('#instruction').value === '保留這段草稿\\nProgram.cs L1 ' && !document.querySelector('#chat').hidden");
        await Click("#chatbuttons [data-act=preview]");
        await Wait("document.querySelector('#modal[open] [data-act=publish]') && document.querySelector('#modal').innerText.includes('b'.repeat(40))");
        await Shot("review");
        await Click("[data-act=dismiss]");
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
        Assert.Empty(errors);
    }
}
