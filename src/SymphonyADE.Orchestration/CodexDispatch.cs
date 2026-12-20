namespace SymphonyADE;

public sealed partial class Engine
{
    readonly ICodexEnvironmentService? environment;
    readonly Dictionary<long, CodexReadiness> checks = [];
    readonly Dictionary<string, (CodexUsage Usage, long Project, DateTimeOffset Due)> limits = [];
    CodexOwner? owner;
    CodexReadiness? switching;
    long switchScope;
    bool checking;
    DateTimeOffset nextCheck;
    int revision;

    public bool CheckingCodex => checking;
    public int CodexRevision => revision;
    public CodexReadiness? Codex => switching ?? checks.Values.FirstOrDefault(r => !r.CanRun)
        ?? checks.GetValueOrDefault(0) ?? checks.Values.FirstOrDefault();
    public DateTimeOffset? RecheckAt => limits.Count == 0 ? null : limits.Values.Min(l => l.Due);

    static string Bucket(CodexReadiness report, string? model = null) =>
        (report.Identity?.Fingerprint ?? "") + "/" + model;
    void RememberOwner(CodexIdentity identity)
    {
        var value = new CodexOwner(identity.Fingerprint, Guid.NewGuid());
        (store as ICodexOwnerStore)?.SaveOwner(value);
        owner = value;
        revision++;
    }

    void CancelAffectedRuns()
    {
        foreach (var run in running.Values.ToArray()) run.Cancel.Cancel();
    }

    CodexReadiness Observe(long id, CodexReadiness report, bool refresh = false)
    {
        if (Stopping) throw new OperationCanceledException(lifetime.Token);
        var identity = report.Identity;
        if (identity != null)
        {
            if (owner == null) RememberOwner(identity);
            else if (identity.Fingerprint != owner.Fingerprint && !SeparateProvider(id, report))
            {
                if (switching?.Identity?.Fingerprint != identity.Fingerprint)
                {
                    revision++;
                    switchScope = id;
                    switching = report with { State = CodexState.Changed, Usage = null,
                        Message = "Codex 帳號或工作區已變更。請確認新身分後恢復派工，後續使用新對話。" };
                    CancelAffectedRuns();
                    Changed?.Invoke();
                }
                return switching!;
            }
        }
        if (switching != null) return switching;
        var bucket = Bucket(report, report.Usage?.LimitedModel);
        if (report.State == CodexState.Exhausted || report.Usage?.Available == false)
        {
            var usage = report.Usage is { Available: false } current ? current :
                new CodexUsage([], false, null, Reason: report.Message);
            var now = time.GetUtcNow();
            var due = usage.Reset is { } reset && reset > now ? reset : now.AddMinutes(5);
            limits[bucket] = (usage, id, due);
        }
        else if (refresh && report.Usage?.Available == true)
        {
            var cleared = new HashSet<string>();
            foreach (var key in new[] { bucket, Bucket(report, report.Model) })
                if (limits.Remove(key)) cleared.Add(key);
            foreach (var scope in checks.Where(p => p.Value.State == CodexState.Exhausted &&
                         cleared.Contains(Bucket(p.Value, p.Value.Usage?.LimitedModel))).Select(p => p.Key).ToArray())
                checks.Remove(scope);
        }
        if ((limits.TryGetValue(Bucket(report), out var block) || limits.TryGetValue(Bucket(report, report.Model), out block)) &&
            (report.CanRun || report.State == CodexState.Exhausted))
            report = report with { State = CodexState.Exhausted, Usage = block.Usage,
                Message = (block.Usage.Reason ?? "Codex 額度已用完") + "，等待重新檢查。" };
        checks[id] = report;
        if (id != 0 && report.Usage != null && checks.TryGetValue(0, out var home) &&
            home.CanRun && Bucket(home) == Bucket(report) && report.Usage.LimitedModel == null)
            checks[0] = home with { Usage = report.Usage };
        if (report.State == CodexState.LoginRequired) CancelAffectedRuns();
        Changed?.Invoke();
        return report;
    }

    bool SeparateProvider(long id, CodexReadiness report) => id != 0 && report.Identity?.Method != "chatgpt" &&
        Config.Resolve(id).Effective()["model_provider"] is { } provider &&
        provider.ToString() != Config.Resolve(0).Effective()["model_provider"]?.ToString();

    CodexReadiness? Blocked(long id)
    {
        if (environment == null) return null;
        if (switching != null) return switching;
        var project = checks.GetValueOrDefault(id);
        if (project is { CanRun: false }) return project;
        var root = checks.GetValueOrDefault(0);
        if (root == null || root.State == CodexState.Checking)
            return new(CodexState.Checking, "正在檢查 Codex 登入與政策。");
        if (limits.Count > 0)
        {
            var account = project ?? root;
            var selection = Config.Resolve(id).Effective();
            if ((limits.TryGetValue(Bucket(account), out var limit) ||
                limits.TryGetValue(Bucket(account, selection["model"]?.ToString() ?? account.Model), out limit)) &&
                (project != null || selection["model_provider"]?.ToString() == Config.Resolve(0).Effective()["model_provider"]?.ToString()))
                return account with { State = CodexState.Exhausted, Message = limit.Usage.Reason ?? "等待額度恢復。" };
        }
        if (root.State is CodexState.Unavailable or CodexState.LoginRequired &&
            Config.Resolve(id).Effective()["model_provider"] == null) return root;
        if (!root.CanRun && Config.Resolve(id).Project == null) return root;
        return null;
    }

    string DirectoryFor(long project) => Jobs.Values
        .Where(j => j.Project.Id == project && j.Work != null && j.CleanedAt == null && Directory.Exists(j.Work.Path))
        .OrderByDescending(j => j.StartedAt).FirstOrDefault()?.Work?.Path ?? Config.Root;

    async Task<CodexReadiness> Probe(long id, string cwd, RunSettings settings, CancellationToken ct, bool refresh = false)
    {
        int start = revision;
        var report = await environment!.Check(cwd, settings, ct);
        ct.ThrowIfCancellationRequested();
        if (start != revision && owner?.Fingerprint != report.Identity?.Fingerprint)
            throw new CodexBlockedException(CodexState.Changed, "Codex 身分已變更，請重新檢查。");
        return Observe(id, report, refresh);
    }

    public async Task CheckCodex(bool confirm = false)
    {
        if (environment == null || checking || Stopping) return;
        checking = true;
        Changed?.Invoke();
        try
        {
            var ct = lifetime.Token;
            if (switching != null)
            {
                var expected = switching.Identity!.Fingerprint;
                var candidate = await environment.Check(DirectoryFor(switchScope), Config.Resolve(switchScope), ct);
                ct.ThrowIfCancellationRequested();
                if (candidate.Identity == null)
                {
                    switching = switching with { Message = candidate.Message };
                    return;
                }
                if (candidate.Identity.Fingerprint != owner?.Fingerprint)
                {
                    if (!confirm || expected != candidate.Identity.Fingerprint)
                    {
                        switching = candidate with { State = CodexState.Changed, Usage = null,
                            Message = "請核對目前的 Codex 帳號與工作區，確認後將開啟新對話。" };
                        return;
                    }
                    RememberOwner(candidate.Identity);
                    foreach (var job in Jobs.Values)
                    {
                        job.Thread = null;
                        job.ThreadGeneration = null;
                        job.ThreadProvider = null;
                        if (job.Phase is Phase.Queued or Phase.Retry && job.Prompt.Length > 0)
                            Set(job, Phase.Paused, "登入已切換，請重新輸入派工指示。");
                        else store.Save(job);
                    }
                    limits.Clear();
                }
                switching = null;
                checks.Clear();
            }

            var scopes = checks.Where(p => !p.Value.CanRun).Select(p => p.Key)
                .Concat(limits.Values.Select(v => v.Project)).Prepend(0).Distinct().ToArray();
            foreach (long id in scopes)
            {
                if (switching != null) break;
                await Probe(id, DirectoryFor(id), Config.Resolve(id), ct, true);
            }
        }
        catch (OperationCanceledException) when (Stopping) { }
        catch (CodexBlockedException e) { Notice = e.Message; }
        finally
        {
            checking = false;
            var now = time.GetUtcNow();
            foreach (var (key, limit) in limits.ToArray())
                if (limit.Due <= now) limits[key] = limit with { Due = now.AddMinutes(5) };
            nextCheck = RecheckAt ?? now.AddMinutes(5);
            Changed?.Invoke();
        }
        if (!Stopping && Fresh && !Poll.Busy) Dispatch();
    }

    async Task<CodexReadiness?> RequireCodex(Job job, RunSettings settings, CancellationToken ct)
    {
        if (environment == null) return null;
        var result = await Probe(job.Project.Id, job.Work?.Path ?? Config.Root, settings, ct);
        if (!result.CanRun) throw new CodexBlockedException(result.State, result.Message);
        return result;
    }

    public async Task CheckHook(string cwd, RunSettings settings, CancellationToken ct)
    {
        if (environment == null) throw new CodexBlockedException(CodexState.PolicyBlocked, "無法驗證 Hook 的 Codex 權限。");
        var id = Jobs.Values.FirstOrDefault(j => j.Work?.Path == cwd)?.Project.Id ?? 0;
        var report = await Probe(id, cwd, settings, ct);
        if (!report.CanRun || !report.HooksAllowed)
            throw new CodexBlockedException(report.CanRun ? CodexState.PolicyBlocked : report.State,
                report.CanRun ? "Codex 權限設定或管理政策無法保證工作流程 Hook 在離線工作目錄內執行，已停止。" : report.Message);
    }

    void CheckTransport(long id, CodexReadiness initial, CodexReadiness actual)
    {
        var state = Observe(id, actual);
        if (state.State == CodexState.Changed || actual.Identity != null && initial.Identity?.Fingerprint != actual.Identity.Fingerprint)
            throw new CodexBlockedException(CodexState.Changed, "Codex 登入已變更，請確認身分。");
        if (!state.CanRun && !(state.State == CodexState.Exhausted && actual.CanRun))
            throw new CodexBlockedException(state.State, state.Message);
    }

    void PauseCodex(Job job, CodexBlockedException failure, bool modelCompleted)
    {
        var id = job.Project.Id;
        if (failure.State != CodexState.Changed)
        {
            var previous = checks.GetValueOrDefault(id) ?? checks.GetValueOrDefault(0) ?? new(CodexState.Checking, "");
            if (failure.State != CodexState.Exhausted || previous.State != CodexState.Exhausted)
                Observe(id, previous with { State = failure.State, Message = failure.Message, Usage = null });
        }
        // A blocked after_run hook must not replay an already completed model turn.
        Set(job, !modelCompleted && failure.State == CodexState.Exhausted ? Phase.Queued : Phase.Paused, failure.Message);
    }
}
