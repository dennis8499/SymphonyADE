namespace SymphonyADE.Tests;

public sealed class CodexBinaryTests : IDisposable
{
    readonly DirectoryInfo root = Directory.CreateTempSubdirectory("ade-codex-path-");
    const string Vendor = @"codex-win32-x64\vendor\x86_64-pc-windows-msvc\bin\codex.exe";

    string CreateFile(string relative)
    {
        var path = Path.Combine(root.FullName, relative);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, "");
        return path;
    }

    [Theory]
    [InlineData(@"node_modules\@openai\" + Vendor)]
    [InlineData(@"node_modules\@openai\codex\node_modules\@openai\" + Vendor)]
    public void DetectsNativeNpmBinaryWithAndWithoutNpmOnPath(string relative)
    {
        string npm = Path.Combine(root.FullName, "npm");
        string expected = CreateFile(Path.Combine("npm", relative));
        Assert.Equal(expected, CodexBinary.Detect(npm, null));
        Assert.Equal(expected, CodexBinary.Detect(null, root.FullName));
    }

    [Fact]
    public void UsesPathOrderBeforeAppDataAndDetectsChanges()
    {
        string first = CreateFile(@"Custom CLI\codex.exe");
        string second = CreateFile(@"tools\codex.exe");
        string fallback = CreateFile(@"npm\node_modules\@openai\" + Vendor);
        string path = $" \"{Path.GetDirectoryName(first)}\" ;{Path.GetDirectoryName(second)}";
        Assert.Equal(first, CodexBinary.Detect(path, root.FullName));
        File.Delete(first);
        Assert.Equal(second, CodexBinary.Detect(path, root.FullName));
        File.Delete(second);
        Assert.Equal(fallback, CodexBinary.Detect(path, root.FullName));
    }

    [Fact]
    public void IgnoresShellLaunchersAndReturnsNullWhenNoBinaryExists()
    {
        CreateFile(@"npm\codex.cmd");
        CreateFile(@"npm\codex.ps1");
        Assert.Null(CodexBinary.Detect(";.;;", root.FullName));
    }

    [Fact]
    public void ExplicitPathMustBeAnExistingAbsoluteExecutable()
    {
        string path = CreateFile(@"custom\codex.exe");
        Assert.Equal(path, CodexBinary.Find(path));
        Assert.Throws<FileNotFoundException>(() => CodexBinary.Find("codex.exe"));
        string cmd = CreateFile(@"custom\codex.cmd");
        Assert.Throws<FileNotFoundException>(() => CodexBinary.Find(cmd));
        File.Delete(path);
        Assert.Throws<FileNotFoundException>(() => CodexBinary.Find(path));
    }

    [Fact]
    public void HookEnvironmentAllowsOnlyFixedSystemVariables()
    {
        var hook = new System.Diagnostics.ProcessStartInfo();
        var agent = new System.Diagnostics.ProcessStartInfo();
        foreach (var info in new[] { hook, agent })
        {
            info.Environment.Clear();
            info.Environment["sYsTeMrOoT"] = "system";
            info.Environment["Path"] = "path";
            info.Environment["LocalAppData"] = "local";
            info.Environment["DATABASE_URL"] = "synthetic";
            info.Environment["AWS_SECRET_ACCESS_KEY"] = "synthetic";
            info.Environment["GL_FAKE_TOKEN"] = "synthetic";
            info.Environment["UNRECOGNIZED"] = "synthetic";
        }
        CodexBinary.Isolate(hook);
        CodexBinary.FilterEnvironment(agent);
        Assert.Equal(3, hook.Environment.Count);
        Assert.Equal("system", hook.Environment["SystemRoot"]);
        Assert.Equal("path", hook.Environment["PATH"]);
        Assert.Equal("local", hook.Environment["LOCALAPPDATA"]);
        Assert.False(hook.Environment.ContainsKey("DATABASE_URL"));
        Assert.False(hook.Environment.ContainsKey("AWS_SECRET_ACCESS_KEY"));
        Assert.False(hook.Environment.ContainsKey("UNRECOGNIZED"));
        Assert.True(agent.Environment.ContainsKey("DATABASE_URL"));
        Assert.False(agent.Environment.ContainsKey("GL_FAKE_TOKEN"));
    }

    [Fact]
    public void HookRejectsCustomCodexHomeToAvoidChangingPolicy()
    {
        var hook = new System.Diagnostics.ProcessStartInfo();
        hook.Environment.Clear();
        hook.Environment["codex_home"] = "synthetic-home";
        var error = Assert.Throws<InvalidOperationException>(() => CodexBinary.Isolate(hook));
        Assert.DoesNotContain("synthetic-home", error.Message);
    }

    [Fact]
    public async Task HookRequiresPermissionValidation()
    {
        var loader = new WorkflowLoader(() => "");
        var flow = new Workflow("test", new() { ["before_run"] = "exit 0" });
        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            loader.Hook("before_run", new("", root.FullName, "", "", "", ""), flow, default));
    }

    public void Dispose() => root.Delete(recursive: true);
}
