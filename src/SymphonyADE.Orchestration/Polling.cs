using Microsoft.Extensions.Hosting;

namespace SymphonyADE;

public sealed class ClockService : BackgroundService
{
    public event Action? Pulse;
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(1));
        while (await timer.WaitForNextTickAsync(stoppingToken)) Pulse?.Invoke();
    }
}

// All scheduler mutations and UI actions run on the desktop dispatcher.
public sealed class Polling(TimeProvider time, Func<CancellationToken, Task> sync) : IPollingScheduler
{
    int seconds = 30, failures;
    bool enabled;
    DateTimeOffset? blocked;
    public DateTimeOffset? Next { get; private set; }
    public DateTimeOffset? Last { get; private set; }
    public bool Busy { get; private set; }
    public void Configure(int seconds, bool enabled)
    {
        if (seconds is < 1 or > 86400) throw new ArgumentOutOfRangeException(nameof(seconds));
        this.seconds = seconds;
        this.enabled = enabled;
        Schedule();
    }
    void Schedule()
    {
        var next = time.GetUtcNow().AddSeconds(seconds);
        Next = !enabled ? null : blocked > next ? blocked : next;
    }
    public async Task Refresh(CancellationToken ct)
    {
        if (Busy) return;
        if (blocked > time.GetUtcNow()) throw new InvalidOperationException(FormattableString.Invariant($"同步暫停至 {blocked.Value.ToLocalTime():HH:mm:ss}。"));
        Busy = true;
        try
        {
            await sync(ct);
            Last = time.GetUtcNow();
            failures = 0;
            blocked = null;
        }
        catch (Exception e) when (!ct.IsCancellationRequested)
        {
            var delay = TimeSpan.FromSeconds(Math.Min(300, seconds * Math.Pow(2, Math.Min(8, failures++))));
            if (e is ServiceException { Status: 429 } ex)
            {
                var retry = ex.RetryAfter ?? TimeSpan.FromSeconds(30);
                if (retry > delay) delay = retry;
            }
            blocked = time.GetUtcNow() + delay;
            throw;
        }
        finally { Busy = false; Schedule(); }
    }
}
