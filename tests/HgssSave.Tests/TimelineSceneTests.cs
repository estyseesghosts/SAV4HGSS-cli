using System.Buffers.Binary;
using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;
using HgssSave.Core;
using HgssSave.PKHeX;
using PKHeX.Core;
using Xunit;

namespace HgssSave.Tests;

public sealed class TimelineSceneTests
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    private static readonly string CliDll = Path.Combine(AppContext.BaseDirectory, "hgss-save.dll");

    private static StoryState LoadCheckpoint(string id)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "timeline", id + ".json")));
        return doc.RootElement.GetProperty("state").Deserialize<StoryState>(Json)!;
    }

    private static byte[] SyntheticSave(string game, bool party = true, bool box = false)
    {
        SaveFile sav = game switch
        {
            "Pt" => new SAV4Pt(CreatePtImage()),
            "B" => new SAV5BW(new byte[0x80000]) { Version = GameVersion.B },
            "W" => new SAV5BW(new byte[0x80000]) { Version = GameVersion.W },
            _ => throw new ArgumentOutOfRangeException(nameof(game)),
        };
        sav.OT = "TEST";
        sav.Language = 2;
        sav.ID32 = 123456;
        if (party)
            sav.SetPartySlotAtIndex(MakePk(sav, game, 5), 0, EntityImportSettings.None);
        if (box)
            sav.SetBoxSlotAtIndex(MakePk(sav, game, 10), 0, 0, EntityImportSettings.None);
        return sav.Write().ToArray();
    }

    private static byte[] CreatePtImage()
    {
        // PKHeX's SAV4Pt raw constructor needs stamped block footers to select the
        // active partition and to pass SaveUtil's Platinum footer check.
        var raw = new byte[0x80000];
        const int generalSize = 0xCF2C;
        const int storageSize = 0x121E4;
        const uint magic = 0x20060623;
        for (int partition = 0; partition < 2; partition++)
        {
            int b = partition * 0x40000;
            raw.AsSpan(b + 0x20000, 0x20000).Fill(0xFF);
            uint major = partition == 0 ? 1u : 0u;
            uint minor = partition == 0 ? 1u : 0u;
            int gf = b + generalSize - 0x14;
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(gf), major);
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(gf + 4), minor);
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(gf + 8), generalSize);
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(gf + 12), magic);
            BinaryPrimitives.WriteUInt16LittleEndian(raw.AsSpan(gf + 16), 0);
            int sf = b + generalSize + storageSize - 0x14;
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(sf), major);
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(sf + 4), minor);
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(sf + 8), storageSize);
            BinaryPrimitives.WriteUInt32LittleEndian(raw.AsSpan(sf + 12), magic);
            BinaryPrimitives.WriteUInt16LittleEndian(raw.AsSpan(sf + 16), 1);
        }
        return raw;
    }

    private static PKM MakePk(SaveFile sav, string game, byte level)
    {
        var pk = sav.BlankPKM;
        pk.Species = (ushort)(game == "Pt" ? 387 : 495);
        pk.CurrentLevel = level;
        pk.OriginalTrainerName = "TEST";
        pk.TID16 = 1234;
        pk.SID16 = 5678;
        pk.Ball = 4;
        pk.MetLevel = level;
        pk.RefreshChecksum();
        pk.ResetPartyStats();
        pk.Heal();
        pk.RefreshChecksum();
        return pk;
    }

    private static (int Code, string Out, string Err) RunCli(string workingDirectory, params string[] args)
    {
        var dotnet = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH");
        if (string.IsNullOrEmpty(dotnet) || !File.Exists(dotnet))
        {
            var root = Environment.GetEnvironmentVariable("DOTNET_ROOT");
            var candidate = string.IsNullOrEmpty(root) ? null : Path.Combine(root, "dotnet");
            dotnet = candidate is not null && File.Exists(candidate) ? candidate : "dotnet";
        }
        var psi = new ProcessStartInfo(dotnet)
        {
            WorkingDirectory = workingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        psi.ArgumentList.Add(CliDll);
        foreach (var arg in args) psi.ArgumentList.Add(arg);
        using var process = Process.Start(psi)!;
        var stdout = process.StandardOutput.ReadToEnd();
        var stderr = process.StandardError.ReadToEnd();
        process.WaitForExit();
        return (process.ExitCode, stdout, stderr);
    }

    private sealed class TempDir : IDisposable
    {
        public string Path { get; } = Directory.CreateTempSubdirectory("hgss-scene-test-").FullName;
        public void Dispose()
        {
            try { Directory.Delete(Path, recursive: true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
    }

    private static List<int> ReadPtKeyItems(StoryState state)
    {
        var pocket = state.Regions["bag"].AsSpan(0x294, 50 * 4);
        var result = new List<int>();
        for (int i = 0; i < pocket.Length; i += 4)
        {
            int item = BinaryPrimitives.ReadUInt16LittleEndian(pocket[i..]);
            if (item != 0) result.Add(item);
        }
        return result;
    }

    private static List<int> ReadBwKeyItems(StoryState state)
    {
        var pocket = state.Regions["bag"].AsSpan(0x4D8, 0x624 - 0x4D8);
        var result = new List<int>();
        for (int i = 0; i < pocket.Length; i += 4)
        {
            int item = BinaryPrimitives.ReadUInt16LittleEndian(pocket[i..]);
            if (item != 0) result.Add(item);
        }
        return result;
    }

    [Fact]
    public void StageAppliesGatesItemsAndPlacementThenAudits()
    {
        var source = LoadCheckpoint("pt-01");
        var scene = new TimelineScene("test-pt", "Test scene", "encounter", "pt-01", 300, 11, 4, 0,
            Set: [10], Clear: [11], Work: new() { [0] = 0x1234 }, Sources: ["test:1"],
            Notes: "test", RequireBadges: 63, RequireSet: [10], RequireClear: [11],
            RequireWork: new() { [0] = 0 }, RequireItems: [450], GrantItems: [616], RemoveItems: [450]);
        source = source with
        {
            Flags = source.Flags.Append(10).Distinct().Order().ToArray(),
            Work = source.Work.Select((v, i) => i == 0 ? (ushort)0 : v).ToArray(),
        };
        var staged = scene.Stage(source);
        scene.AuditStaged(staged);
        Assert.True(staged.Flags.Contains(10));
        Assert.False(staged.Flags.Contains(11));
        Assert.Equal(0x1234, staged.Work[0]);
        Assert.Equal((300, 11, 4), staged.Position());
        Assert.Equal(63, staged.Badges);
        var items = ReadPtKeyItems(staged);
        Assert.Contains(616, items);
        Assert.DoesNotContain(450, items);
        Assert.Equal(source.Regions["objects"], staged.Regions["objects"]);
    }

    [Fact]
    public void InvalidSceneDefinitionsAreRejected()
    {
        var baseScene = new TimelineScene("test-bw", "Test", "story", "black-05", 140, 15, 9, 1,
            Set: [10], Clear: [], Work: new() { [0] = 1 }, Sources: ["test:1"], Notes: "test");
        baseScene.Validate();
        Assert.Throws<HgssException>(() => (baseScene with { Id = "" }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Sources = [] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Set = [10, 10] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Set = [10], Clear = [10] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Set = [2912] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Set = [0x966] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Work = new() { [318] = 1 } }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Direction = 0 }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Direction = 5 }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { Height = 1, Height16 = 0 }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { GrantItems = [0] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { GrantItems = [10], RemoveItems = [10] }).Validate());
        Assert.Throws<HgssException>(() => (baseScene with { GrantItems = null, RemoveItems = null, Set = [], Work = new(), RequireSet = null }).Validate());
        var pt = new TimelineScene("test-pt", "Test", "story", "pt-01", 167, 11, 28, 1,
            Set: [10], Clear: [], Work: new(), Sources: ["test:1"], Notes: "test", Height16: 0);
        Assert.Throws<HgssException>(() => pt.Validate());
        // A scene with only location and no script gate is map-only and invalid.
        Assert.Throws<HgssException>(() => new TimelineScene("map-only", "Test", "story", "pt-01", 167, 11, 28, 1,
            Set: [], Clear: [], Work: new(), Sources: ["test:1"], Notes: "test").Validate());
    }

    [Fact]
    public void GateAndItemPreconditionsAreEnforced()
    {
        var source = LoadCheckpoint("black-05");
        var scene = new TimelineScene("test-bw", "Test", "story", "black-05", 140, 15, 9, 1,
            Set: [10], Clear: [], Work: new(), Sources: ["test:1"], Notes: "test",
            RequireBadges: 255, RequireSet: [357], RequireClear: [2400], RequireWork: new() { [0x41] = 0 },
            RequireItems: [616], GrantItems: [617]);
        var staged = scene.Stage(source);
        Assert.True(staged.Flags.Contains(10));
        Assert.Contains(617, ReadBwKeyItems(staged));
        var failed = scene with { RequireSet = [2400] };
        Assert.Throws<HgssException>(() => failed.Stage(source));
        var missing = scene with { RequireItems = [999] };
        Assert.Throws<HgssException>(() => missing.Stage(source));
        var missingRemove = scene with { RequireItems = null, GrantItems = null, RemoveItems = [999] };
        Assert.Throws<HgssException>(() => missingRemove.Stage(source));
        var already = scene with { GrantItems = [616] };
        Assert.Throws<HgssException>(() => already.Stage(source));
    }

    [Fact]
    public void AuditRejectsTamperingWithDeclaredGates()
    {
        var source = LoadCheckpoint("black-05");
        var scene = new TimelineScene("test-bw", "Test", "story", "black-05", 140, 15, 9, 1,
            Set: [10], Clear: [357], Work: new() { [0] = 7 }, Sources: ["test:1"], Notes: "test");
        var staged = scene.Stage(source);
        scene.AuditStaged(staged);
        Assert.Throws<HgssException>(() => scene.AuditStaged(staged with { Flags = staged.Flags.Where(f => f != 10).ToArray() }));
        Assert.Throws<HgssException>(() => scene.AuditStaged(staged with { Work = staged.Work.Select((v, i) => i == 0 ? (ushort)0 : v).ToArray() }));
        Assert.Throws<HgssException>(() => scene.AuditStaged(staged with { Regions = new(staged.Regions) { ["field"] = source.Regions["field"] } }));
        Assert.Throws<HgssException>(() => (scene with { Set = [11] }).AuditStaged(staged));
    }

    [Fact]
    public void SceneCliBuildsChecksAndRejectsConflictsAndUnchangedBase()
    {
        using var tmp = new TempDir();
        var basePath = Path.Combine(tmp.Path, "pt-base.sav");
        var output = Path.Combine(tmp.Path, "pt-scene.sav");
        var baseBytes = SyntheticSave("Pt", party: true, box: true);
        File.WriteAllBytes(basePath, baseBytes);
        var build = RunCli(tmp.Path, "timeline", "build", basePath, "--scene", "pt-rotom-tv", "--out", output);
        Assert.True(build.Code == 0, $"code={build.Code} err={build.Err} out={build.Out} bytes={baseBytes.Length} game={new TimelineSave(baseBytes).Game} party={new TimelineSave(baseBytes).PartyCount}");
        using (var report = JsonDocument.Parse(build.Out))
        {
            var result = report.RootElement.GetProperty("result");
            Assert.Equal("pt-rotom-tv", result.GetProperty("scene").GetProperty("id").GetString());
        }
        var check = RunCli(tmp.Path, "timeline", "check", output, "--scene", "pt-rotom-tv");
        Assert.Equal(0, check.Code);
        using (var report = JsonDocument.Parse(check.Out))
            Assert.Equal("pt-rotom-tv", Assert.Single(report.RootElement.GetProperty("result").GetProperty("exact").EnumerateArray()).GetString());

        // The base save is not the staged scene state; check must not pass on a copied base.
        var baseCheck = RunCli(tmp.Path, "timeline", "check", basePath, "--scene", "pt-rotom-tv");
        Assert.Equal(6, baseCheck.Code);

        // Rebuilding is deterministic.
        var output2 = Path.Combine(tmp.Path, "pt-scene-2.sav");
        var build2 = RunCli(tmp.Path, "timeline", "build", basePath, "--scene", "pt-rotom-tv", "--out", output2);
        Assert.Equal(0, build2.Code);
        Assert.Equal(File.ReadAllBytes(output), File.ReadAllBytes(output2));

        // Party and box bytes survive the transaction.
        var before = SaveUtil.GetSaveFile(File.ReadAllBytes(basePath))!;
        var after = SaveUtil.GetSaveFile(File.ReadAllBytes(output))!;
        Assert.Equal(before.PartyData[0].Data.ToArray(), after.PartyData[0].Data.ToArray());
        Assert.Equal(before.BoxData[0].Data.ToArray(), after.BoxData[0].Data.ToArray());

        // A corrupted staged save is rejected, and failed builds never create or clobber output.
        var corrupt = Path.Combine(tmp.Path, "corrupt.sav");
        var damaged = File.ReadAllBytes(output);
        damaged[0x100] ^= 0xFF;
        File.WriteAllBytes(corrupt, damaged);
        var corruptCheck = RunCli(tmp.Path, "timeline", "check", corrupt, "--scene", "pt-rotom-tv");
        Assert.NotEqual(0, corruptCheck.Code);
        var sentinel = Path.Combine(tmp.Path, "sentinel.sav");
        File.WriteAllText(sentinel, "keep");
        var failed = RunCli(tmp.Path, "timeline", "build", basePath, "--scene", "pt-rotom-tv", "--id", "pt-01", "--out", sentinel, "--force");
        Assert.Equal(2, failed.Code);
        Assert.Equal("keep", File.ReadAllText(sentinel));
        var failedNew = RunCli(tmp.Path, "timeline", "build", basePath, "--scene", "pt-rotom-tv", "--id", "pt-01", "--out", Path.Combine(tmp.Path, "never.sav"));
        Assert.Equal(2, failedNew.Code);
        Assert.False(File.Exists(Path.Combine(tmp.Path, "never.sav")));

        // Every scene-conflicting option is rejected.
        foreach (var extra in new[]
        {
            new[] { "--id", "pt-01" }, new[] { "--current" }, new[] { "--win", "Candice" },
            new[] { "--catalog", tmp.Path }, new[] { "--experimental" }, new[] { "--next" },
            new[] { "--badges", "255" }, new[] { "--flag", "1=1" }, new[] { "--work", "1=1" },
            new[] { "--warp", "167,11,28,1" },
        })
        {
            var args = new List<string> { "timeline", "build", basePath, "--scene", "pt-rotom-tv", "--out", Path.Combine(tmp.Path, "conflict.sav") };
            args.AddRange(extra);
            var conflict = RunCli(tmp.Path, args.ToArray());
            Assert.Equal(2, conflict.Code);
            Assert.False(File.Exists(Path.Combine(tmp.Path, "conflict.sav")));
        }

        // Wrong title is a scene-game precondition, not a staged save.
        var bwBase = Path.Combine(tmp.Path, "bw-base.sav");
        File.WriteAllBytes(bwBase, SyntheticSave("B", party: true));
        var wrongGame = RunCli(tmp.Path, "timeline", "build", bwBase, "--scene", "pt-rotom-tv", "--out", Path.Combine(tmp.Path, "wrong.sav"));
        Assert.Equal(6, wrongGame.Code);
        Assert.False(File.Exists(Path.Combine(tmp.Path, "wrong.sav")));
    }

    [Fact]
    public void SceneCliSupportsBwTitlesAndUsesBlackAndWhiteBases()
    {
        using var tmp = new TempDir();
        foreach (var (game, scene) in new[] { ("B", "black-shauntal"), ("W", "white-shauntal") })
        {
            var basePath = Path.Combine(tmp.Path, game + "-base.sav");
            var output = Path.Combine(tmp.Path, game + "-scene.sav");
            File.WriteAllBytes(basePath, SyntheticSave(game, party: true));
            var build = RunCli(tmp.Path, "timeline", "build", basePath, "--scene", scene, "--out", output);
            Assert.Equal(0, build.Code);
            var check = RunCli(tmp.Path, "timeline", "check", output, "--scene", scene);
            Assert.Equal(0, check.Code);
            var wrong = RunCli(tmp.Path, "timeline", "check", output, "--scene", scene == "black-shauntal" ? "white-shauntal" : "black-shauntal");
            Assert.NotEqual(0, wrong.Code);
            // The base save itself does not carry the staged scene gates.
            var baseCheck = RunCli(tmp.Path, "timeline", "check", basePath, "--scene", scene);
            Assert.NotEqual(0, baseCheck.Code);
            // A staged output is still a valid same-title party base for another rebuild.
            var rebound = RunCli(tmp.Path, "timeline", "build", output, "--scene", scene, "--out", Path.Combine(tmp.Path, game + "-again.sav"));
            Assert.Equal(0, rebound.Code);
        }
    }

    [Fact]
    public void AllShippedTimelineScenesValidateAndStageFromTheirBase()
    {
        var files = Directory.GetFiles(AppContext.BaseDirectory, "*-scenes.json")
            .Where(p => Path.GetFileName(p) != "hgss-us.scenes.json")
            .Order(StringComparer.Ordinal)
            .ToArray();
        Assert.Equal(
            ["bw-league-scenes.json", "league-scenes.json", "platinum-scenes.json", "unova-scenes.json"],
            files.Select(p => Path.GetFileName(p)!).ToArray());

        var seen = new HashSet<string>(StringComparer.Ordinal);
        var counts = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var file in files)
        {
            var scenes = JsonSerializer.Deserialize<TimelineScene[]>(File.ReadAllText(file), Json)!;
            Assert.NotEmpty(scenes);
            counts[Path.GetFileName(file)!] = scenes.Length;
            foreach (var scene in scenes)
            {
                Assert.True(seen.Add(scene.Id), $"duplicate scene id {scene.Id}");
                scene.Validate();
                var basis = LoadCheckpoint(scene.Base);
                Assert.True(scene.RequirementsHold(basis), $"{scene.Id} requirements");
                var staged = scene.Stage(basis);
                scene.AuditStaged(staged);
                Assert.False(staged.Matches(basis), $"{scene.Id} is a no-op");
                TimelineSave.Validate(staged);
                Assert.True(staged.Flags.Contains(0x966), $"{scene.Id} location flag");
                Assert.Equal((scene.Map, scene.X, scene.Y), staged.Position());
            }
        }
        Assert.True(counts["league-scenes.json"] + counts["platinum-scenes.json"] >= 65, "Platinum coverage");
        Assert.True(counts["bw-league-scenes.json"] + counts["unova-scenes.json"] >= 100, "Black/White coverage");
        var byTitle = files.SelectMany(f => JsonSerializer.Deserialize<TimelineScene[]>(File.ReadAllText(f), Json)!)
            .GroupBy(s => TimelineScene.GameForBase(s.Base)).ToDictionary(g => g.Key!, g => g.Count());
        Assert.True(byTitle.GetValueOrDefault("Pt") >= 65, "Pt scene count");
        Assert.True(byTitle.GetValueOrDefault("B") >= 45, "Black scene count");
        Assert.True(byTitle.GetValueOrDefault("W") >= 45, "White scene count");
        Assert.True(seen.Count >= 175, "total timeline scene count");
    }

    [Fact]
    public void DerivedCheckpointsDeclareProvenanceAndChainForward()
    {
        var dir = Path.Combine(AppContext.BaseDirectory, "timeline");
        var records = Directory.GetFiles(dir, "*.json")
            .ToDictionary(p => Path.GetFileNameWithoutExtension(p),
                p => JsonDocument.Parse(File.ReadAllText(p)).RootElement);
        Assert.Equal(records.Count, records.Values.Select(r => r.GetProperty("sourceSha256").GetString()).Distinct().Count());
        foreach (var (id, record) in records)
        {
            Assert.Equal(id, record.GetProperty("id").GetString());
            if (!record.TryGetProperty("derivedFrom", out var parentElement) ||
                parentElement.ValueKind == JsonValueKind.Null)
                continue;
            var parentId = parentElement.GetString()!;
            Assert.True(records.ContainsKey(parentId), $"{id}: unknown derivedFrom {parentId}");
            var parent = records[parentId];
            Assert.Equal(parent.GetProperty("sourceSha256").GetString(),
                record.GetProperty("previousSha256").GetString());
            Assert.Equal(parent.GetProperty("state").GetProperty("game").GetString(),
                record.GetProperty("state").GetProperty("game").GetString());
            Assert.False(string.IsNullOrWhiteSpace(record.GetProperty("derivation").GetString()));
        }
    }

    [Fact]
    public void CatalogValidationRejectsMalformedAndDuplicateCheckpoints()
    {
        using var tmp = new TempDir();
        var sourceDir = Path.Combine(AppContext.BaseDirectory, "timeline");
        var catalog = Path.Combine(tmp.Path, "catalog");
        Directory.CreateDirectory(catalog);
        foreach (var file in Directory.EnumerateFiles(sourceDir, "*.json"))
            File.Copy(file, Path.Combine(catalog, Path.GetFileName(file)));

        // Duplicate id across files.
        File.Copy(Path.Combine(catalog, "black-00.json"), Path.Combine(catalog, "black-00-dup.json"));
        var dup = RunCli(tmp.Path, "timeline", "list", "--catalog", catalog);
        Assert.Equal(2, dup.Code);
        File.Delete(Path.Combine(catalog, "black-00-dup.json"));

        // Bad PreviousSha256 shape.
        var v = Path.Combine(catalog, "black-01.json");
        var original = File.ReadAllText(v);
        var changed = Regex.Replace(original, "\"previousSha256\"\\s*:\\s*(null|\"[0-9a-fA-F]+\")", "\"previousSha256\": \"bad\"");
        Assert.NotEqual(original, changed);
        File.WriteAllText(v, changed);
        var badHash = RunCli(tmp.Path, "timeline", "list", "--catalog", catalog);
        Assert.Equal(2, badHash.Code);
        File.WriteAllText(v, original);

        // Malformed state shape: wrong work length.
        var broken = Regex.Replace(original, "\"work\"\\s*:\\s*\\[[^\\]]*\\]", "\"work\": [1,2,3]");
        Assert.NotEqual(original, broken);
        File.WriteAllText(v, broken);
        var badState = RunCli(tmp.Path, "timeline", "list", "--catalog", catalog);
        Assert.Equal(2, badState.Code);
        File.WriteAllText(v, original);

        // Corrupt checkpoint JSON.
        File.WriteAllText(v, "{ not json");
        var badJson = RunCli(tmp.Path, "timeline", "list", "--catalog", catalog);
        Assert.Equal(2, badJson.Code);
    }
}
