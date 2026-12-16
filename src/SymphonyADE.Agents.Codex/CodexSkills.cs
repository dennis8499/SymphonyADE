using System.Text.Json.Nodes;

namespace SymphonyADE;

public sealed partial class CodexSession
{
    SkillLease? lease;
    object[] skillInputs = [];
    public static void SweepSkills() => SkillLease.Sweep();

    async Task LoadSkills(string cwd, CancellationToken ct)
    {
        if (settings.Skills.Length == 0) return;
        var local = settings.Skills.Where(s => s.Source == "library").ToArray();
        if (local.Length > 0)
        {
            lease = new SkillLease();
            foreach (var skill in local) lease.Add(skill);
            await Call("skills/extraRoots/set", new { extraRoots = new[] { lease.Root } }, ct);
        }
        var reply = await Call("skills/list", new { cwds = new[] { cwd }, forceReload = true }, ct);
        skillInputs = ResolveSkills(reply, settings.Skills, cwd, lease?.Root);
    }

    internal static object[] ResolveSkills(JsonNode result, SelectedSkill[] requested, string cwd, string? root)
    {
        var list = result["data"]?.AsArray().SelectMany(x => x?["skills"]?.AsArray() ?? []).ToArray() ?? [];
        List<object> inputs = [];
        foreach (var skill in requested)
        {
            var matches = list.Where(s => Text(s, "name") == skill.Name).ToArray();
            if (matches.Length > 1) throw new InvalidDataException($"技能 {skill.Name} 有多個同名來源，請先排除衝突。");
            if (matches.Length == 0 || matches[0]?["enabled"]?.GetValue<bool>() != true)
                throw new InvalidDataException($"技能 {skill.Name} 不存在或未啟用，請檢查範本綁定與 Codex 政策。");
            string path = Text(matches[0], "path");
            bool repo = Text(matches[0], "scope").Equals("repo", StringComparison.OrdinalIgnoreCase);
            if (!Path.IsPathFullyQualified(path) || !(skill.Source switch
            {
                "library" => root != null && Paths.Same(path, Paths.Inside(root, skill.Name + "/SKILL.md")),
                "project" => repo && Paths.Same(path, Paths.Inside(cwd, ".agents/skills/" + skill.Name + "/SKILL.md")),
                "installed" => !repo,
                _ => false
            })) throw new InvalidDataException($"技能 {skill.Name} 來源不符，請檢查工作流程規則。");
            inputs.Add(new { type = "skill", name = skill.Name, path });
        }
        return inputs.ToArray();
    }
}

// An exclusive marker distinguishes a live session from an interrupted one,
// including when separate desktop instances run under the same Windows user.
internal sealed class SkillLease : IDisposable
{
    static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "SymphonyADE", "runtime-skills");
    readonly FileStream marker;
    public string Root { get; }
    public SkillLease()
    {
        Root = Paths.Inside(Home, Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Root);
        marker = new FileStream(Paths.Inside(Root, "session.lock"), FileMode.CreateNew, FileAccess.Write, FileShare.None);
    }
    public void Add(SelectedSkill skill)
    {
        if (string.IsNullOrWhiteSpace(skill.Markdown) || skill.Name.IndexOfAny(['/', '\\']) >= 0 || skill.Name.Length == 0)
            throw new InvalidDataException("本機技能內容或名稱無效。");
        string dir = Paths.Inside(Root, skill.Name);
        Directory.CreateDirectory(dir);
        using var writer = new StreamWriter(File.Open(Paths.Inside(dir, "SKILL.md"), FileMode.CreateNew, FileAccess.Write));
        writer.Write(skill.Markdown);
    }
    public static void Sweep()
    {
        try
        {
            Paths.NoLink(Home);
            if (!Directory.Exists(Home)) return;
            foreach (var dir in Directory.EnumerateDirectories(Home))
                if (Guid.TryParseExact(Path.GetFileName(dir), "N", out _)) Remove(dir);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
    }
    static void Remove(string dir)
    {
        try
        {
            var file = Paths.Inside(dir, "session.lock");
            using (File.Open(file, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            {
                foreach (var folder in Directory.EnumerateDirectories(dir))
                {
                    File.Delete(Paths.Inside(folder, "SKILL.md"));
                    Directory.Delete(folder);
                }
            }
            File.Delete(file);
            Directory.Delete(dir);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { /* retry at startup */ }
    }
    public void Dispose()
    {
        marker.Dispose();
        Remove(Root);
    }
}
