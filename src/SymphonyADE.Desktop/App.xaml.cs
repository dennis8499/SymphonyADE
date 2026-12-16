using System.Windows;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace SymphonyADE;

public partial class App : Application
{
    IHost? host;
    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        CodexSession.SweepSkills();
        var builder = Host.CreateApplicationBuilder(new HostApplicationBuilderSettings { ContentRootPath = AppContext.BaseDirectory });
        builder.Services.AddSingleton<ClockService>();
        builder.Services.AddHostedService(s => s.GetRequiredService<ClockService>());
        host = builder.Build();
        await host.StartAsync();
        MainWindow = new MainWindow(host.Services.GetRequiredService<ClockService>());
        MainWindow.Show();
    }
    protected override void OnExit(ExitEventArgs e)
    {
        host?.Dispose();
        base.OnExit(e);
    }
}
