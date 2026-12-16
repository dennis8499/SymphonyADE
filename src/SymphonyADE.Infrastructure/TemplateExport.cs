using System.Security.Cryptography;
using System.Text;

namespace SymphonyADE;

public sealed record TemplateExport(string File, string Before, string After, string Version)
{
    // The client sends an item id, never a destination or arbitrary bytes.
    public static TemplateExport Preview(Checkout work, TemplateItem item)
    {
        var doc = TemplateDocument.Parse(item.Kind, item.Text);
        string relative = item.Kind == "skill" ? $".agents/skills/{doc.Name}/SKILL.md" : "WORKFLOW.md";
        var path = Paths.Inside(work.Path, relative);
        if (Directory.Exists(path)) throw new IOException("目標位置已有同名目錄。");
        string before = "", stamp = "new";
        byte[] after;
        if (System.IO.File.Exists(path))
        {
            if (new FileInfo(path).Length > TemplateDocument.Limit) throw new IOException("目標檔案超過 128 KiB。");
            var bytes = System.IO.File.ReadAllBytes(path);
            var decoded = TextFileCodec.Decode(bytes);
            if (!decoded.Format.Supported || decoded.Format.Name != TextFileCodec.Utf8)
                throw new IOException("請先確認原檔編碼並轉為 UTF-8。");
            stamp = Convert.ToHexString(SHA256.HashData(bytes));
            before = decoded.Text;
            after = TextFileCodec.Encode(decoded, item.Text);
        }
        else after = new UTF8Encoding(false, true).GetBytes(item.Text.ReplaceLineEndings("\n"));
        if (after.Length > TemplateDocument.Limit) throw new InvalidDataException("寫入後超過 128 KiB。");
        var version = string.Join("/", work.Id, item.Id, item.Version, stamp, Convert.ToHexString(SHA256.HashData(after)));
        return new(relative, RunSettings.Redact(before), TextFileCodec.Decode(after).Text, version) { Bytes = after };
    }
    byte[] Bytes { get; init; } = [];

    public static string Write(Checkout work, TemplateItem item, string version)
    {
        var next = Preview(work, item);
        if (version != next.Version) throw new IOException("檔案或範本已變更，請重新預覽。");
        var path = Paths.Inside(work.Path, next.File);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temp = Paths.Inside(work.Path, next.File + ".ade-" + Guid.NewGuid().ToString("N"));
        try
        {
            using (var output = System.IO.File.Open(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                output.Write(next.Bytes);
            if (Preview(work, item).Version != version) throw new IOException("檔案已變更，請重新預覽。");
            System.IO.File.Move(temp, path, !version.Contains("/new/", StringComparison.Ordinal));
            return next.File;
        }
        finally { if (System.IO.File.Exists(temp)) System.IO.File.Delete(temp); }
    }
}
