using System.Text.Json;

var input = JsonSerializer.Deserialize<JsonElement>(Console.In.ReadToEnd());
var rows = input.GetProperty("cases").EnumerateArray().Select(c =>
{
    var args = c.GetProperty("args");
    var opening = args[0].Deserialize<Dictionary<string, Dictionary<string, int>>>();
    return new { id = c.GetProperty("id").GetInt32(), actual = Stock.Transfer(opening, args[1].GetInt32()) };
});
Console.WriteLine(JsonSerializer.Serialize(rows));
