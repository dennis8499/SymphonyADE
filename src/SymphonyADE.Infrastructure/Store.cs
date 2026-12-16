using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.Data.Sqlite;

namespace SymphonyADE;

public sealed class Store : IStateStore, ICodexOwnerStore, ITemplateSource
{
    // Keep local commands, prompts and tool definitions out of plaintext profile JSON.
    sealed class PrivateSettings<T> : JsonConverter<T> where T : class
    {
        public override T Read(ref Utf8JsonReader reader, Type type, JsonSerializerOptions options) =>
            JsonSerializer.Deserialize<T>(ProtectedData.Unprotect(reader.GetBytesFromBase64(),
                null, DataProtectionScope.CurrentUser))!;
        public override void Write(Utf8JsonWriter writer, T value, JsonSerializerOptions options) =>
            writer.WriteBase64StringValue(ProtectedData.Protect(JsonSerializer.SerializeToUtf8Bytes(value),
                null, DataProtectionScope.CurrentUser));
    }
    internal static readonly JsonSerializerOptions ProfileJson = new() { Converters = { new PrivateSettings<Overrides>() } };
    static readonly JsonSerializerOptions StateJson = new() { Converters = {
        new PrivateSettings<WorkflowSelection>(), new PrivateSettings<TemplateLibrary>() } };
    public static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SymphonyADE");
    readonly SqliteConnection db;
    readonly FileStream lease;
    readonly object gate = new();
    public Store(Settings settings, string? data = null)
    {
        settings.Validate();
        Directory.CreateDirectory(settings.Root);
        var metadata = Paths.Inside(settings.Root, ".symphony");
        Directory.CreateDirectory(metadata);
        lease = new FileStream(Paths.Inside(metadata, "manager.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        try
        {
            var file = Paths.Inside(metadata, "workspace.json");
            if (!File.Exists(file))
            {
                using var output = File.Open(file, FileMode.CreateNew);
                JsonSerializer.Serialize(output, new { identity = settings.Identity, id = Guid.NewGuid() });
            }
            var info = JsonNodeInfo(file);
            if (info.Identity != settings.Identity) throw new IOException("此資料夾已綁定其他帳戶或群組，請選擇其他資料夾。");
            var folder = Directory.CreateDirectory(Path.Combine(data ?? Home, info.Id.ToString("N")));
            db = Open(Path.Combine(folder.FullName, "state.db"));
            Execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, body TEXT NOT NULL)");
            Execute("CREATE TABLE IF NOT EXISTS manual_only (id TEXT PRIMARY KEY)");
            Execute("CREATE TABLE IF NOT EXISTS templates (id INTEGER PRIMARY KEY, body TEXT NOT NULL)");
            Execute("CREATE TABLE IF NOT EXISTS codex_owner (id INTEGER PRIMARY KEY, body TEXT NOT NULL)");
            Execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, task TEXT, body TEXT)");
            Execute("CREATE INDEX IF NOT EXISTS event_task ON events(task,id)");
        }
        catch { lease.Dispose(); throw; }
    }
    static (string? Identity, Guid Id) JsonNodeInfo(string path)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(path));
        return (doc.RootElement.GetProperty("identity").GetString(), doc.RootElement.GetProperty("id").GetGuid());
    }
    static SqliteConnection Open(string file)
    {
        var conn = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = file, Pooling = false }.ToString());
        conn.Open();
        return conn;
    }
    static SqliteConnection Profiles()
    {
        Directory.CreateDirectory(Home);
        var connection = Open(Path.Combine(Home, "profiles.db"));
        using var cmd = connection.CreateCommand();
        cmd.CommandText = "CREATE TABLE IF NOT EXISTS profiles (path TEXT PRIMARY KEY COLLATE NOCASE, settings TEXT, token BLOB, used INTEGER)";
        cmd.ExecuteNonQuery();
        return connection;
    }
    public static Settings[] Recent()
    {
        using var conn = Profiles();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = "SELECT settings FROM profiles ORDER BY used DESC";
        using var rows = cmd.ExecuteReader();
        List<Settings> list = [];
        while (rows.Read()) list.Add(JsonSerializer.Deserialize<Settings>(rows.GetString(0), ProfileJson)!);
        return [.. list];
    }
    public static string Token(Settings s)
    {
        using var conn = Profiles();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = "SELECT token FROM profiles WHERE path=$root";
        cmd.Parameters.AddWithValue("$root", s.Root);
        if (cmd.ExecuteScalar() is not byte[] bytes) return "";
        try { return Encoding.UTF8.GetString(ProtectedData.Unprotect(bytes, Encoding.UTF8.GetBytes(s.Identity), DataProtectionScope.CurrentUser)); }
        catch (CryptographicException) { return ""; }
    }
    public static void Remember(Settings s, string? token)
    {
        using var conn = Profiles();
        using var cmd = conn.CreateCommand();
        cmd.CommandText = "INSERT OR REPLACE INTO profiles VALUES($root,$settings,$token,$used)";
        cmd.Parameters.AddWithValue("$root", s.Root);
        cmd.Parameters.AddWithValue("$settings", JsonSerializer.Serialize(s, ProfileJson));
        cmd.Parameters.AddWithValue("$token", string.IsNullOrEmpty(token) ? DBNull.Value :
            ProtectedData.Protect(Encoding.UTF8.GetBytes(token), Encoding.UTF8.GetBytes(s.Identity), DataProtectionScope.CurrentUser));
        cmd.Parameters.AddWithValue("$used", DateTime.UtcNow.Ticks);
        cmd.ExecuteNonQuery();
    }
    void Execute(string query, string? id = null, object? value = null, bool atomic = false)
    {
        lock (gate)
        {
            using var transaction = atomic ? db.BeginTransaction() : null;
            using var cmd = db.CreateCommand();
            cmd.Transaction = transaction;
            cmd.CommandText = query;
            if (id != null) cmd.Parameters.AddWithValue("$id", id);
            if (value != null) cmd.Parameters.AddWithValue("$body", JsonSerializer.Serialize(value, StateJson));
            cmd.ExecuteNonQuery();
            transaction?.Commit();
        }
    }
    T[] Query<T>(string sql, string? id = null)
    {
        lock (gate)
        {
            using var cmd = db.CreateCommand();
            cmd.CommandText = sql;
            if (id != null) cmd.Parameters.AddWithValue("$id", id);
            using var rows = cmd.ExecuteReader();
            List<T> result = [];
            while (rows.Read()) result.Add(JsonSerializer.Deserialize<T>(rows.GetString(0), StateJson)!);
            return [.. result];
        }
    }
    public TemplateLibrary Templates() => Query<TemplateLibrary>("SELECT body FROM templates WHERE id=1").SingleOrDefault() ?? TemplateLibrary.Empty;
    public WorkflowSelection? SelectWorkflow(Issue issue) => Templates().Select(issue.ProjectId, issue.Labels);
    public void SaveTemplates(TemplateLibrary next)
    {
        lock (gate)
        {
            if (next.Revision != Templates().Revision + 1)
                throw new InvalidOperationException("範本已更新，請重新載入。");
            Execute("INSERT OR REPLACE INTO templates VALUES(1,$body)", value: next);
        }
    }
    public CodexOwner? ReadOwner()
    {
        try
        {
            var bytes = Query<byte[]>("SELECT body FROM codex_owner WHERE id=1").SingleOrDefault();
            return bytes == null ? null : JsonSerializer.Deserialize<CodexOwner>(
                ProtectedData.Unprotect(bytes, null, DataProtectionScope.CurrentUser));
        }
        catch (Exception e) when (e is CryptographicException or JsonException or FormatException)
        {
            // Require confirmation rather than silently trusting a different Windows login.
            return new("", Guid.Empty);
        }
    }
    public void SaveOwner(CodexOwner value) => Execute("INSERT OR REPLACE INTO codex_owner VALUES(1,$body)",
        value: ProtectedData.Protect(JsonSerializer.SerializeToUtf8Bytes(value), null, DataProtectionScope.CurrentUser));
    public void Save(Job job)
    {
        const string save = "INSERT OR REPLACE INTO jobs VALUES($id,$body);";
        bool manual = !job.Automatic && job.Phase == Phase.Queued;
        Execute(manual ? save + "DELETE FROM manual_only WHERE id=$id" : save, job.Key, job, atomic: manual);
    }
    public void DeleteJob(string key) => Execute("""
        DELETE FROM events WHERE task=$id;
        DELETE FROM jobs WHERE id=$id;
        INSERT OR IGNORE INTO manual_only(id) VALUES($id);
        """, key, atomic: true);
    public string[] ManualOnly() => Query<string>("SELECT json_quote(id) FROM manual_only");
    public Job[] Jobs() => Query<Job>("SELECT body FROM jobs");
    public void Log(string key, Activity activity) => Execute("INSERT INTO events(task,body) VALUES($id,$body)", key, activity);
    public Activity[] Read(string key, int limit = 300) => Query<Activity>($"SELECT body FROM events WHERE task=$id ORDER BY id DESC LIMIT {Math.Clamp(limit, 1, 10000)}", key).Reverse().ToArray();
    public void Dispose() { lock (gate) { db.Dispose(); lease.Dispose(); } }
}
