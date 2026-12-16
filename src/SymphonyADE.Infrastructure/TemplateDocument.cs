using System.Text.RegularExpressions;
using YamlDotNet.RepresentationModel;
using YamlDotNet.Serialization;

namespace SymphonyADE;

public sealed record TemplateFields(string Body, string Name = "", string Description = "",
    int? Turns = null, int? TimeoutMs = null, Dictionary<string, string>? Hooks = null, bool Advanced = false, bool GitLab = false);

public static class TemplateDocument
{
    public const int Limit = 128 * 1024;
    // Keep the desktop profile explicit on export without copying workspace credentials.
    const string GitLabHeader = "tracker:\n  kind: gitlab\n  active_states: [opened]\n  terminal_states: [closed]\n" +
        "  required_labels: [\"" + Eligibility.Label + "\"]";
    public static void CheckName(string name)
    {
        if (name.Length is < 1 or > 64 || !Regex.IsMatch(name, @"\A[a-z0-9]+(?:-[a-z0-9]+)*\z") ||
            Regex.IsMatch(name, @"^(con|prn|aux|nul|com[1-9]|lpt[1-9])$"))
            throw new InvalidDataException("技能名稱須為 1 至 64 個小寫英文字母、數字或單一連字號，且可作為資料夾名稱。");
    }
    static void CheckSecrets(YamlMappingNode root)
    {
        var visited = new HashSet<YamlNode>(ReferenceEqualityComparer.Instance);
        var pending = new Stack<YamlNode>();
        pending.Push(root);
        while (pending.TryPop(out var node))
        {
            if (!visited.Add(node)) continue;
            if (node is YamlSequenceNode seq) foreach (var child in seq) pending.Push(child);
            if (node is not YamlMappingNode map) continue;
            foreach (var (key, value) in map.Children)
            {
                if (key is not YamlScalarNode { Value: { } field }) throw new InvalidDataException("YAML 欄位名稱必須是文字。");
                if (Regex.IsMatch(field, @"(?i)(?:^|[_-])(?:token|password|api[_-]?key|secret|authorization)$") &&
                    (value is not YamlScalarNode s || !Regex.IsMatch(s.Value ?? "", @"^\$[A-Za-z_][A-Za-z_0-9]*\z")))
                    throw new InvalidDataException("憑證欄位只可引用 $VAR_NAME，請移除明文憑證。");
                pending.Push(value);
            }
        }
    }
    public static TemplateFields Parse(string kind, string text)
    {
        var (map, header, body) = WorkflowSettings.Decode(text);
        if (RunSettings.Redact(text) != text) throw new InvalidDataException("請從範本移除明文憑證。");
        CheckSecrets(map);
        bool gitLab = header == GitLabHeader || header.StartsWith(GitLabHeader + "\n", StringComparison.Ordinal);
        if (gitLab) header = header[GitLabHeader.Length..];
        bool advanced = header.IndexOfAny(['#', '&', '*', '!', '{', '[']) >= 0;
        if (kind == "skill")
        {
            string Field(string key) => map.Children.TryGetValue(key, out var v) && v is YamlScalarNode s ? s.Value ?? "" : "";
            var name = Field("name");
            CheckName(name);
            var description = Field("description");
            if (string.IsNullOrWhiteSpace(description) || description.Length > 1024 || description.IndexOfAny(['<','>']) >= 0)
                throw new InvalidDataException("技能 description 須為 1 到 1024 字，不能含角括號。");
            if (string.IsNullOrWhiteSpace(body)) throw new InvalidDataException("請填寫技能操作指引。");
            if (map.Children.Keys.Any(k => k.ToString() is not ("name" or "description" or "metadata" or "license" or "allowed-tools" or "compatibility")))
                throw new InvalidDataException("技能標頭包含不支援的欄位。");
            if (map.Children.TryGetValue("metadata", out var metadata) && metadata is not YamlMappingNode)
                throw new InvalidDataException("metadata 必須是對應表。");
            return new(body, name, description, Advanced: advanced || map.Children.Count > 2);
        }
        if (kind != "workflow") throw new InvalidDataException("未知的範本類型。");
        if (map.Children.ContainsKey("prompt_mode")) throw new InvalidDataException("prompt_mode 僅供本機覆寫，請從專案範本移除。");
        foreach (var (key, section) in map.Children)
        {
            var name = key.ToString();
            if (name is not ("agent" or "hooks") && !(name == "tracker" && gitLab && map["tracker"] is YamlMappingNode { Children.Count: 4 })) advanced = true;
            if (name is not ("agent" or "hooks" or "tracker" or "polling" or "workspace" or "codex")) continue;
            if (section is not YamlMappingNode fields) throw new InvalidDataException($"{name} 必須是 YAML 對應表。");
            foreach (var (field, value) in fields.Children)
            {
                string path = name + "." + field;
                if (path is not ("agent.max_turns" or "hooks.timeout_ms") &&
                    !(name == "hooks" && WorkflowSettings.Names.Contains(field.ToString())) && name != "tracker") advanced = true;
                if (path is "tracker.provider" or "agent.max_concurrent_agents_by_state" && value is not YamlMappingNode)
                    throw new InvalidDataException($"{path} 必須是對應表。");
                if (path is "tracker.active_states" or "tracker.terminal_states" or "tracker.required_labels" &&
                    (value is not YamlSequenceNode values || values.Children.Any(v => v is not YamlScalarNode)))
                    throw new InvalidDataException($"{path} 必須是文字清單。");
                if (path is "tracker.kind" or "workspace.root" or "codex.command" &&
                    (value is not YamlScalarNode s || string.IsNullOrWhiteSpace(s.Value)))
                    throw new InvalidDataException($"{path} 必須是非空白文字。");
                if (path is "polling.interval_ms" or "agent.max_concurrent_agents" or "agent.max_retry_backoff_ms"
                    or "codex.read_timeout_ms" or "codex.turn_timeout_ms" or "codex.stall_timeout_ms" &&
                    (value is not YamlScalarNode number || !int.TryParse(number.Value, System.Globalization.CultureInfo.InvariantCulture, out int n) ||
                        n <= 0 && path != "codex.stall_timeout_ms")) throw new InvalidDataException($"{path} 數值不正確。");
            }
        }
        var parsed = WorkflowSettings.FromMap(map, body, true);
        return new(body, Turns: parsed.Turns, TimeoutMs: parsed.TimeoutMs, Hooks: parsed.Hooks, Advanced: advanced, GitLab: gitLab);
    }

    public static string Generate(string kind, TemplateFields fields, string? original = null)
    {
        if (original != null && Parse(kind, original) is { Advanced: true } parsed)
        {
            var normalized = original.ReplaceLineEndings("\n");
            var prefix = normalized[..^parsed.Body.Length];
            return prefix + (prefix.EndsWith('\n') ? "" : "\n") + fields.Body;
        }
        Dictionary<string, object> header = [];
        if (kind == "skill")
        {
            header["name"] = fields.Name;
            header["description"] = fields.Description.Trim();
        }
        else
        {
            if (fields.Turns != null) header["agent"] = new { max_turns = fields.Turns.Value };
            var hooks = (fields.Hooks ?? []).ToDictionary(k => k.Key, k => (object)k.Value);
            if (hooks.Keys.Any(k => !WorkflowSettings.Names.Contains(k))) throw new InvalidDataException("無效的 Hook。");
            if (fields.TimeoutMs != null) hooks["timeout_ms"] = fields.TimeoutMs.Value;
            if (hooks.Count > 0) header["hooks"] = hooks;
        }
        var yaml = kind == "workflow" && fields.GitLab ? GitLabHeader + "\n" : "";
        if (header.Count != 0) yaml += new SerializerBuilder().WithQuotingNecessaryStrings().Build().Serialize(header).ReplaceLineEndings("\n");
        return yaml.Length == 0 ? fields.Body : "---\n" + yaml + "---\n" + fields.Body;
    }
}
