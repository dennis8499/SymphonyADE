using System.Text;
using YamlDotNet.RepresentationModel;
using YamlDotNet.Serialization;

namespace SymphonyADE;

// A missing hook inherits, an empty value disables it. Workflow body is Liquid,
// never evaluated as a script by the settings preview.
public sealed record WorkflowSettings(string Mode, string Body, int? Turns, int? TimeoutMs, Dictionary<string, string> Hooks)
{
    public static readonly string[] Names = ["after_create", "before_run", "after_run", "before_remove"];

    public static WorkflowSettings Parse(string? text, bool repository = false)
    {
        text = (text ?? "").ReplaceLineEndings("\n");
        if (Encoding.UTF8.GetByteCount(text) > 128 * 1024) throw new InvalidDataException("工作流程不可超過 128 KiB。");
        if (!repository && RunSettings.Redact(text) != text)
            throw new InvalidDataException("請從工作流程移除明文憑證。");
        var map = new YamlMappingNode();
        string body = text;
        if (text.StartsWith("---\n", StringComparison.Ordinal) || text == "---")
        {
            var lines = text.Split('\n');
            int end = Array.IndexOf(lines, "---", 1);
            if (end < 0) throw new InvalidDataException("工作流程的 YAML 標頭未結束。");
            var yaml = new YamlStream();
            yaml.Load(new StringReader(string.Join('\n', lines[1..end]) + "\n"));
            if (yaml.Documents.Count > 0)
                map = yaml.Documents.Single().RootNode as YamlMappingNode ?? throw new InvalidDataException("無效的 YAML 設定。");
            body = string.Join('\n', lines[(end + 1)..]);
        }
        static string? Value(YamlMappingNode m, string k) =>
            m.Children.TryGetValue(k, out var v) ? v is YamlScalarNode s ? s.Value : throw new InvalidDataException($"{k} 必須是文字。") : null;
        YamlMappingNode Section(string k) => map.Children.TryGetValue(k, out var n)
            ? n as YamlMappingNode ?? throw new InvalidDataException($"{k} 必須是 YAML 對應表。") : new();
        static int? Number(YamlMappingNode m, string k) => Value(m, k) is not { } v ? null :
            int.TryParse(v, System.Globalization.CultureInfo.InvariantCulture, out var n) && n > 0 ? n : throw new InvalidDataException($"{k} 必須是正整數。");
        var agent = Section("agent");
        var hooks = Section("hooks");
        if (!repository && (map.Children.Keys.Any(k => k.ToString() is not ("agent" or "hooks" or "prompt_mode")) ||
            agent.Children.Keys.Any(k => k.ToString() != "max_turns") ||
            hooks.Children.Keys.Any(k => k.ToString() != "timeout_ms" && !Names.Contains(k.ToString()))))
            throw new InvalidDataException("工作流程含不支援的設定。");
        var mode = repository ? "replace" : Value(map, "prompt_mode") ?? (string.IsNullOrWhiteSpace(body) ? "inherit" : "append");
        var result = new WorkflowSettings(mode, body, Number(agent, "max_turns"), Number(hooks, "timeout_ms"),
            Names.Where(n => hooks.Children.ContainsKey(n)).ToDictionary(n => n, n => Value(hooks, n) ?? ""));
        result.Validate();
        return result;
    }
    public void Validate()
    {
        if (Mode is not ("append" or "replace" or "inherit") || Turns <= 0 || TimeoutMs <= 0 ||
            Hooks.Keys.Any(k => !Names.Contains(k)))
            throw new InvalidDataException("請確認提示模式、回合數、逾時和腳本名稱。");
    }

    public string ToText()
    {
        Validate();
        Dictionary<string, object> yaml = new();
        if (Mode != "inherit" || Body.Length > 0) yaml["prompt_mode"] = Mode;
        if (Turns != null) yaml["agent"] = new { max_turns = Turns.Value };
        var hooks = Hooks.ToDictionary(k => k.Key, k => (object)k.Value);
        if (TimeoutMs != null) hooks["timeout_ms"] = TimeoutMs.Value;
        if (hooks.Count > 0) yaml["hooks"] = hooks;
        if (yaml.Count == 0) return "";
        var header = new SerializerBuilder().WithQuotingNecessaryStrings().Build().Serialize(yaml).ReplaceLineEndings("\n");
        return "---\n" + header + "---\n" + Body;
    }

    public WorkflowSettings Apply(WorkflowSettings overlay)
    {
        var hooks = new Dictionary<string, string>(Hooks);
        foreach (var (name, script) in overlay.Hooks) hooks[name] = script;
        return new("replace", overlay.Mode switch
        {
            "replace" => overlay.Body,
            "append" => Body + "\n" + overlay.Body,
            _ => Body
        }, overlay.Turns ?? Turns, overlay.TimeoutMs ?? TimeoutMs, hooks);
    }
}
