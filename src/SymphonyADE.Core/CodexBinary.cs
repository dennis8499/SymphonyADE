namespace SymphonyADE;

public static class CodexBinary
{
    const string Vendor = @"codex-win32-x64\vendor\x86_64-pc-windows-msvc\bin\codex.exe";
    static readonly string[] Candidates =
    [
        "codex.exe",
        @"node_modules\@openai\" + Vendor,
        @"node_modules\@openai\codex\node_modules\@openai\" + Vendor
    ];

    public static string Find(string path)
    {
        if (string.IsNullOrWhiteSpace(path))
            return Detect() ?? throw new FileNotFoundException("找不到 Codex，請安裝 Codex CLI 或在設定中指定路徑。");
        if (Path.IsPathFullyQualified(path) && Path.GetExtension(path).Equals(".exe", StringComparison.OrdinalIgnoreCase) && File.Exists(path))
            return Path.GetFullPath(path);
        throw new FileNotFoundException("請指定原生 codex.exe 完整路徑。");
    }

    public static string? Detect() => Detect(Environment.GetEnvironmentVariable("PATH"),
        Environment.GetEnvironmentVariable("APPDATA") ?? Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData));

    internal static string? Detect(string? searchPath, string? appData)
    {
        var dirs = (searchPath ?? "").Split(';', StringSplitOptions.TrimEntries).Select(dir => dir.Trim('"'));
        if (!string.IsNullOrWhiteSpace(appData)) dirs = dirs.Append(Path.Combine(appData, "npm"));
        foreach (var dir in dirs.Where(Path.IsPathFullyQualified).Distinct(StringComparer.OrdinalIgnoreCase))
        {
            foreach (var relative in Candidates)
            {
                string candidate = Path.Combine(dir, relative);
                if (File.Exists(candidate)) return Path.GetFullPath(candidate);
            }
        }
        return null;
    }

    public static void FilterEnvironment(System.Diagnostics.ProcessStartInfo info)
    {
        foreach (var key in info.Environment.Keys.Where(k => k.StartsWith("GIT", StringComparison.OrdinalIgnoreCase) ||
            k.Contains("TOKEN", StringComparison.OrdinalIgnoreCase) || k.StartsWith("GL_", StringComparison.OrdinalIgnoreCase)).ToArray())
            info.Environment.Remove(key);
    }
    public static void Isolate(System.Diagnostics.ProcessStartInfo info)
    {
        FilterEnvironment(info);
        foreach (string setting in new[] { "sandbox_mode=\"workspace-write\"", "sandbox_workspace_write.network_access=false",
            "sandbox_workspace_write.writable_roots=[]","sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "sandbox_workspace_write.exclude_slash_tmp=true","web_search=\"disabled\"","features.hooks=false",
            "features.apps=false","features.plugins=false","features.multi_agent=false","features.multi_agent_v2=false",
            "features.request_permissions_tool=false" })
        {
            info.ArgumentList.Add("-c");
            info.ArgumentList.Add(setting);
        }
    }
}
