public static class Stock
{
    public static object Transfer(Dictionary<string, Dictionary<string,int>> balances, int units)
    {
        var entries = new List<object[]>();
        var current = balances["pcs"];
        if (units <= current["a"])
        {
            const string destination = "c";
            current["a"] -= units;
            current[destination] += units;
            entries.Add(["T1", "pcs", "a", -units]);
            entries.Add(["T1", "pcs", destination, units]);
        }
        return new { balances, entries };
    }
}
