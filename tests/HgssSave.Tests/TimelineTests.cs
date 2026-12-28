using System.Buffers.Binary;
using System.Text.Json;
using HgssSave.Core;
using HgssSave.PKHeX;

namespace HgssSave.Tests;

public sealed class TimelineTests
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    private static readonly Sinnoh SinnohData = JsonSerializer.Deserialize<Sinnoh>(
        File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "sinnoh.json")), Json)!;

    private static StoryState Load(string id)
    {
        using var point = JsonDocument.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "timeline", id + ".json")));
        return point.RootElement.GetProperty("state").Deserialize<StoryState>(Json)!;
    }

    [Fact]
    public void CatalogUsesCorrectEventDimensionsAndVersions()
    {
        foreach (var path in Directory.GetFiles(Path.Combine(AppContext.BaseDirectory, "timeline"), "*.json"))
        {
            var id = Path.GetFileNameWithoutExtension(path);
            var state = Load(id);
            Assert.Equal(id.Split('-')[0] switch { "pt" => "Pt", "white" => "W", "black" => "B", _ => "" }, state.Game);
            Assert.Equal(state.Game == "Pt" ? 288 : 318, state.Work.Length);
            Assert.Equal(state.Flags.Distinct().Order(), state.Flags);
            Assert.All(state.Flags, f => Assert.InRange(f, 0, 2911));
            Assert.InRange(state.Position().Map, 1, 65535);
        }
        Assert.Equal(63, Load("pt-01").Badges);
        Assert.Equal(0, Load("black-00").Badges);
        for (int i = 1; i <= 8; i++) Assert.Equal((1 << i) - 1, Load($"white-{i:00}").Badges);
    }

    [Fact]
    public void VictoryBranchesAreMapGatedAndAwardOnce()
    {
        Assert.Equal(8, SinnohData.Gyms.Length);
        var source = Load("pt-starter");
        foreach (var gym in SinnohData.Gyms)
        {
            Assert.Throws<HgssException>(() => gym.Win(source));
            var staged = source.WarpPlatinum(gym.Map, 1, 2, 0);
            var after = gym.Win(staged);
            Assert.Equal(1 << gym.Badge, after.Badges);
            Assert.All(gym.Set, f => Assert.Contains(f, after.Flags));
            Assert.All(gym.Clear, f => Assert.DoesNotContain(f, after.Flags));
            Assert.All(gym.Work, p => Assert.Equal(p.Value, after.Work[p.Key]));
            Assert.Contains(gym.Received, after.Flags);
            Assert.Throws<HgssException>(() => gym.Win(after));
            Assert.Contains(Enumerable.Range(0, 100), i =>
                BinaryPrimitives.ReadUInt16LittleEndian(after.Regions["bag"].AsSpan(0x35C + i * 4)) == gym.Tm);
        }
        Assert.True(source.Matches(Load("pt-starter")));
    }

    [Fact]
    public void CappedTmDoesNotSetReceivedFlag()
    {
        var gym = SinnohData.Gyms.Single(g => g.Leader == "Candice");
        var source = Load("pt-starter").WarpPlatinum(gym.Map, 11, 28, 1);
        var pocket = source.Regions["bag"].AsSpan(0x35C);
        BinaryPrimitives.WriteUInt16LittleEndian(pocket, gym.Tm);
        BinaryPrimitives.WriteUInt16LittleEndian(pocket[2..], 99);
        var after = gym.Win(source);
        Assert.DoesNotContain(gym.Received, after.Flags);
        Assert.Equal(source.Regions["bag"], after.Regions["bag"]);
        Assert.Equal(64, after.Badges);
    }

    [Fact]
    public void PositionAndVersionBoundaries()
    {
        var pt = Load("pt-01");
        var bw = Load("black-01");
        Assert.Equal((167, 11, 28), pt.WarpPlatinum(167, 11, 28, 1).Position());
        Assert.Equal((97, 4, 12), bw.PositionUnova(97, 4, 12, 7).Position());
        Assert.Equal((97, 15, 6), bw.Position());
        Assert.Throws<HgssException>(() => bw.Diff(Load("white-01")));
        Assert.Throws<HgssException>(() => pt.WarpPlatinum(593, 0, 0, 0));
        Assert.Throws<HgssException>(() => bw.WarpPlatinum(1, 0, 0, 0));
        Assert.Throws<HgssException>(() => new TimelineSave(SessionTests.BlankHgBytes()));
        Assert.Throws<HgssException>(() => new TimelineSave(new byte[0x80001]));
    }
}
