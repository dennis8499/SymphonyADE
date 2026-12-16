using System.Text.Json.Nodes;

namespace SymphonyADE;

public sealed partial class CodexSession
{
    static Question[] Form(JsonNode schema)
    {
        var required = schema["required"]?.AsArray().Select(k => k!.ToString()).ToHashSet() ?? [];
        return schema["properties"]!.AsObject().Select(pair =>
        {
            var item = pair.Value!;
            string kind = Text(item, "type");
            if (kind is not ("string" or "boolean" or "number" or "integer" or "array"))
                throw new InvalidDataException("不支援的 MCP 表單欄位。");
            var options = (kind == "array" ? item["items"] : item)!;
            var choices = options["enum"]?.AsArray().Select(n => n!.ToString()).ToArray()
                ?? (options["oneOf"] ?? options["anyOf"])?.AsArray().Select(n => Text(n, "const")).ToArray() ?? [];
            return new Question(pair.Key, (item["title"]?.ToString() ?? pair.Key) + " " + Text(item, "description"),
                choices, kind, required.Contains(pair.Key));
        }).ToArray();
    }

    internal static JsonObject Content(Question[] fields, Answer answer)
    {
        var obj = new JsonObject();
        foreach (var f in fields)
        {
            string value = answer.Responses.GetValueOrDefault(f.Id) ?? "";
            if (string.IsNullOrWhiteSpace(value) && !f.Required) continue;
            if (f.Options.Length != 0 && f.Type != "array" && !f.Options.Contains(value)) throw new InvalidDataException("無效選項。");
            obj[f.Id] = f.Type switch
            {
                "boolean" => bool.Parse(value),
                "integer" => long.Parse(value, System.Globalization.CultureInfo.InvariantCulture),
                "number" => decimal.Parse(value, System.Globalization.CultureInfo.InvariantCulture),
                "array" => JsonNode.Parse(value)!.AsArray(),
                _ => value
            };
        }
        return obj;
    }

    internal static async Task<object?> Decision(string method, JsonNode args, bool allowExtra, string cwd,
        Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct, string? files = null)
    {
        string key = Guid.NewGuid().ToString("N");
        if (method == "item/tool/requestUserInput")
        {
            var questions = args["questions"]!.AsArray().Select(q => new Question(Text(q, "id"), Text(q, "question"),
                q!["options"]?.AsArray().Select(o => Text(o, "label")).ToArray() ?? [],
                Secret: q["isSecret"]?.GetValue<bool>() == true)).ToArray();
            var answer = await ask(new(key, "input", "Codex 等待回答", questions), ct);
            return new { answers = questions.ToDictionary(q => q.Id, q => new { answers = new[] { answer.Responses[q.Id] } }) };
        }
        if (method == "mcpServer/elicitation/request")
        {
            string? url = null;
            Question[] fields = [];
            if (Text(args, "mode") == "url")
            {
                url = Text(args, "url");
                if (!Uri.TryCreate(url, UriKind.Absolute, out var link) || link.UserInfo != "" ||
                    !(link.Scheme == "https" || link.IsLoopback && link.Scheme == "http"))
                    return new { action = "decline" };
            }
            else if (args["requestedSchema"] is JsonObject schema)
                fields = Form(schema);
            else return new { action = "decline" };
            string message = Text(args, "serverName") + "\n" + Text(args, "message");
            var answer = await ask(new(key, "mcp", message, fields, url), ct);
            return new { action = answer.Accept ? "accept" : "decline", content = answer.Accept && url == null ? Content(fields, answer) : null };
        }
        if (method == "item/permissions/requestApproval")
        {
            var permissions = args["permissions"]!.AsObject();
            string info = "僅限本回合\n" + Text(args, "reason") + "\n" + permissions;
            bool grant = allowExtra && (await ask(new(key, "permissions", info, []), ct)).Accept;
            return new { permissions = grant ? permissions : new JsonObject(), scope = "turn" };
        }
        if (method is "item/commandExecution/requestApproval" or "item/fileChange/requestApproval")
        {
            bool extra = args["additionalPermissions"] != null || args["networkApprovalContext"] != null ||
                args["grantRoot"] != null && !Paths.Same(Text(args, "grantRoot"), cwd);
            string message = string.Join("\n", new[] { "command", "reason", "cwd", "grantRoot", "additionalPermissions", "networkApprovalContext" }
                .Select(k => Text(args, k)).Where(s => s != ""));
            if (method == "item/fileChange/requestApproval" && !string.IsNullOrWhiteSpace(files))
                message = $"變更檔案\n{files}\n{message}".TrimEnd();
            bool accepted = (!extra || allowExtra) && message != "" && (await ask(new(key, "approval", message, []), ct)).Accept;
            return new { decision = accepted ? "accept" : "decline" };
        }
        return null;
    }

    async Task Respond(JsonNode msg, Func<Request, CancellationToken, Task<Answer>> ask, CancellationToken ct, string? files)
    {
        var id = msg["id"]!;
        try
        {
            var result = await Decision(Text(msg, "method"), msg["params"]!, Enabled("request_permissions_tool"),
                child!.StartInfo.WorkingDirectory, ask, ct, files);
            if (result != null)
            {
                await VerifyIdentity(ct);
                await Send(new { id, result }, ct);
            }
            else await Send(new { id, error = new { code = -32601, message = "Unsupported operation" } }, ct);
        }
        catch (OperationCanceledException) when (ct.IsCancellationRequested) { }
        catch (Exception e) { events.Writer.TryComplete(e); }
    }
}
