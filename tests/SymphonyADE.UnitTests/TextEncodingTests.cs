using System.Globalization;
using System.Text;
using System.Text.Json;

namespace SymphonyADE.Tests;

public class TextEncodingTests
{
    [Theory]
    [InlineData(65001, false, "UTF-8")]
    [InlineData(65001, true, "UTF-8")]
    [InlineData(1200, true, "UTF-16 LE")]
    [InlineData(1201, true, "UTF-16 BE")]
    [InlineData(1200, false, "UTF-16 LE")]
    [InlineData(1201, false, "UTF-16 BE")]
    [InlineData(950, false, "Big5")]
    public void UnchangedBufferRestoresOriginalBytesIncludingMixedNewlines(int codePage, bool bom, string name)
    {
        var encoding = codePage == 950 ? CodePagesEncodingProvider.Instance.GetEncoding(950)! : Encoding.GetEncoding(codePage);
        string original = "A\r\n繁體中文\n第三行\r\n" + (codePage == 950 ? "" : "日本語𠮷😀");
        byte[] bytes = [.. bom ? encoding.GetPreamble() : Array.Empty<byte>(), .. encoding.GetBytes(original)];
        string? requested = !bom && codePage is 1200 or 1201 ? name : null;
        var file = TextFileCodec.Decode(bytes, requested: requested);
        Assert.Equal(original, file.Text);
        Assert.Equal(name, file.Format.Name);
        Assert.Equal(bom, file.Format.Bom);
        Assert.Equal("混合", file.Format.Eol);
        Assert.Equal(bytes, TextFileCodec.Encode(file, original.ReplaceLineEndings("\n"), confirmed: true));
        var edit = TextFileCodec.Encode(file, original.ReplaceLineEndings("\n") + "x", confirmed: true);
        Assert.Equal(original + "x", TextFileCodec.Decode(edit, requested: requested).Text);
        Assert.Throws<InvalidDataException>(() => TextFileCodec.Encode(file, original + "\nx", confirmed: true));
        var normalized = TextFileCodec.Encode(file, original + "\nx", confirmed: true, normalize: true);
        Assert.Equal(original.ReplaceLineEndings("\r\n") + "\r\nx", TextFileCodec.Decode(normalized, requested: requested).Text);
    }

    [Fact]
    public void FallbackRequiresConfirmationAndNeverSubstitutesUnrepresentableText()
    {
        byte[] big5 = [0xa4, 0xa4, 0x0a];
        var source = TextFileCodec.Decode(big5);
        Assert.Equal("中\n", source.Text);
        Assert.True(source.Format.NeedsConfirmation);
        Assert.Throws<InvalidDataException>(() => TextFileCodec.Encode(source, source.Text));
        Assert.Equal(big5, TextFileCodec.Encode(source, source.Text, confirmed: true));
        string edit = source.Text + "文😀";
        var problem = Assert.Throws<InvalidDataException>(() => TextFileCodec.Encode(source, edit, confirmed: true));
        Assert.Contains("第 2 行、第 2 欄", problem.Message);
        Assert.Equal(Encoding.UTF8.GetBytes(edit), TextFileCodec.Encode(source, edit, "UTF-8", true));
        var converted = TextFileCodec.Encode(source, edit, "UTF-8 BOM", true);
        Assert.True(converted.AsSpan().StartsWith(Encoding.UTF8.Preamble));
        Assert.Equal(edit, TextFileCodec.Decode(converted, true).Text);
        Assert.Equal("中\n文", TextFileCodec.Decode(TextFileCodec.Encode(source, "中\r\n文", confirmed: true)).Text);
    }

    [Fact]
    public void PreferenceAppliesOnlyToUnmarkedFilesAndNewFilesStartAsUtf8()
    {
        var bytes = "測試"u8.ToArray();
        Assert.Equal("測試", TextFileCodec.Decode(bytes).Text);
        Assert.Equal("皜祈岫", TextFileCodec.Decode(bytes, true).Text);
        Assert.Equal("測試", TextFileCodec.Decode(bytes, true, "UTF-8").Text);
        Assert.Equal("UTF-8", TextFileCodec.Decode([], true).Format.Name);
        Assert.Equal("UTF-8", TextFileCodec.Decode([.. Encoding.UTF8.Preamble, .. bytes], true).Format.Name);
        Assert.Throws<InvalidDataException>(() => TextFileCodec.Decode([0xef, 0xbb, 0xbf, .. bytes], true, "Big5"));
        Assert.False(TextFileCodec.Decode([0xff, 0xfe, 0x41]).Format.Supported);
        Assert.False(TextFileCodec.Decode([0x81]).Format.Supported);
        Assert.False(TextFileCodec.Decode([0x00, 0x01, 0x02]).Format.Supported);
        Assert.False(TextFileCodec.Decode(new byte[TextFileCodec.Limit + 1]).Format.Supported);
    }

    [Fact]
    public void ScannerDistinguishesSkippedBlobsFromTextDamageAndIgnoresAsciiAmbiguity()
    {
        var old = TextFileCodec.Decode("中文\r\n"u8);
        var damaged = TextFileCodec.Decode("\uFEFF中�\n"u8);
        var notice = TextFileCodec.Compare("文字", new(old, damaged));
        Assert.NotNull(notice);
        Assert.False(notice.Unchecked);
        Assert.Contains("UTF-8 → UTF-8 BOM", notice.Message);
        Assert.Contains("CRLF → LF", notice.Message);
        Assert.Contains("1 個替代字元", notice.Message);
        var binary = TextFileCodec.Decode([0, 1]);
        Assert.True(TextFileCodec.Compare("b", new(null, binary))!.Unchecked);
        Assert.False(TextFileCodec.Compare("t", new(old, binary))!.Unchecked);
        Assert.Null(TextFileCodec.Compare("a", new(TextFileCodec.Decode("abc"u8, true), old)));
        Assert.Null(TextFileCodec.Compare("d", new(old, null)));
    }

    [Theory]
    [InlineData("zh-TW")]
    [InlineData("en-US")]
    [InlineData("ja-JP")]
    [InlineData("ar-EG")]
    public void SettingsAndWorkflowAreIndependentOfWindowsCulture(string culture)
    {
        var previous = CultureInfo.CurrentCulture;
        try
        {
            CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo(culture);
            var original = JsonSerializer.Deserialize<ProjectSetting>("""{"Id":11,"Target":"開發"}""", Store.ProfileJson)!;
            Assert.False(original.Big5First);
            var updated = original with { Big5First = true };
            Assert.Equal(updated, JsonSerializer.Deserialize<ProjectSetting>(JsonSerializer.Serialize(updated, Store.ProfileJson), Store.ProfileJson));
            var job = RulesTests.Job();
            Assert.Equal("11:13", job.Key);
            Assert.Equal("symphony/7/13", Eligibility.Branch(7, 13));
            var settings = new RunSettings("", Project: new(Workflow: "---\nagent:\n  max_turns: 7\n---\n{{ issue.title }}"), Big5First: true);
            var flow = WorkflowLoader.Resolve(null, job, settings).Result;
            Assert.Equal(7, flow.Turns);
            Assert.Contains("Big5（CP950）", flow.Prompt);
            Assert.Contains("設定", flow.Prompt);
        }
        finally { CultureInfo.CurrentCulture = previous; }
    }

    [Fact]
    public void WorkflowRequiresUtf8EvenForLegacyProjects()
    {
        var dir = Directory.CreateTempSubdirectory("ade-編碼-");
        var path = Path.Combine(dir.FullName, "WORKFLOW.md");
        try
        {
            File.WriteAllBytes(path, [0xa4, 0xa4]);
            var settings = new RunSettings("", Big5First: true);
            var error = Assert.Throws<InvalidDataException>(() => WorkflowLoader.Resolve(dir.FullName, RulesTests.Job(), settings));
            Assert.Contains("UTF-8", error.Message);
            File.WriteAllText(path, "繁體中文", Encoding.Unicode);
            Assert.Throws<InvalidDataException>(() => WorkflowLoader.Resolve(dir.FullName, RulesTests.Job(), settings));
            File.WriteAllText(path, "測試", Encoding.UTF8);
            Assert.Contains("測試", WorkflowLoader.Resolve(dir.FullName, RulesTests.Job(), settings).Result.Prompt);
        }
        finally { File.Delete(path); dir.Delete(); }
    }

    [Fact]
    public async Task LocalChecksDoNotDependOnCodex()
    {
        var info = JsonSerializer.SerializeToNode(await PowerShellHost.Inspect(true))!;
        Assert.True(info["git"]!.GetValue<bool>());
        Assert.True(info["big5"]!.GetValue<bool>());
        Assert.True(info["big5First"]!.GetValue<bool>());
        Assert.Contains("中文往返成功", info["terminal"]!.ToString());
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ShellInitializationReadsUnmarkedUtf8AndPreservesChinesePipes(bool legacy)
    {
        var host = legacy ? await PowerShellHost.Find([]) : await PowerShellHost.Current;
        if (legacy) Assert.True(host.Legacy);
        Assert.True(host.Utf8Verified);
        var dir = Directory.CreateTempSubdirectory("ade-腳本-");
        var file = Path.Combine(dir.FullName, "文字.txt");
        try
        {
            await File.WriteAllTextAsync(file, "繁體中文");
            var path = file.Replace("'", "''");
            var result = await PowerShellHost.Probe(host.Executable, ["-NoProfile", "-NonInteractive", "-Command",
                PowerShellHost.Initialize + $"\nGet-Content -LiteralPath '{path}'\n$OutputEncoding.CodePage\n[Console]::InputEncoding.CodePage\n[Console]::OutputEncoding.CodePage"]);
            Assert.Equal("繁體中文\n65001\n65001\n65001", result.ReplaceLineEndings("\n"));
        }
        finally { File.Delete(file); dir.Delete(); }
    }
}
