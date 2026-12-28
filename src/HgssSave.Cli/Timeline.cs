using System.Text.Json;
using HgssSave.Core;
using HgssSave.PKHeX;

namespace HgssSave.Cli;

internal static partial class Commands
{
    private sealed record Checkpoint(string Id, string SourceSha256, bool HasParty, StoryState State,
        string? PreviousSha256 = null, string? DerivedFrom = null, string? Derivation = null)
    {
        public object Summary()
        {
            var (map, x, y) = State.Position();
            return new { Id, SourceSha256, PreviousSha256, HasParty, DerivedFrom, Derivation, State.Game, State.Badges, map, x, y };
        }
    }

    private static readonly JsonSerializerOptions TimelineJson = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = System.Text.Json.Serialization.JsonUnmappedMemberHandling.Disallow,
        AllowDuplicateProperties = false,
        RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true,
    };

    internal static int Timeline(string[] args)
    {
        try { return RunTimeline(args); }
        catch (JsonException e) { throw HgssException.BadArguments("timeline-json", e.Message); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { throw HgssException.OutputConflict("timeline-io", e.Message); }
    }

    private static int RunTimeline(string[] args)
    {
        static HgssException Usage() => HgssException.BadArguments("timeline-args", "Invalid timeline arguments. See hgss-save --help.");
        static int Number(string text) => int.TryParse(text, out var n) && n >= 0 ? n : throw Usage();
        static int Report(object result)
        {
            Console.WriteLine(JsonSerializer.Serialize(new { schema = "hgss-save.timeline/v1", result }, TimelineJson));
            return 0;
        }
        if (args.Length == 0) throw Usage();
        var verb = args[0];
        Sinnoh LoadSinnoh() => JsonSerializer.Deserialize<Sinnoh>(
            File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory, "sinnoh.json")), TimelineJson) ?? throw Usage();
        TimelineScene[] Scenes()
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            var scenes = Directory.EnumerateFiles(AppContext.BaseDirectory, "*-scenes.json")
                .Where(path => Path.GetFileName(path) != "hgss-us.scenes.json")
                .Order(StringComparer.Ordinal)
                .SelectMany(path => JsonSerializer.Deserialize<TimelineScene[]>(File.ReadAllBytes(path), TimelineJson) ?? throw Usage())
                .ToArray();
            foreach (var entry in scenes)
            {
                entry.Validate();
                if (!seen.Add(entry.Id))
                    throw HgssException.BadArguments("timeline-scene", $"Duplicate scene id {entry.Id}.");
            }
            return scenes;
        }
        if (verb == "scenes" && args.Length == 1) return Report(Scenes());
        if (verb == "maps" && args.Length == 1) return Report(LoadSinnoh().Warps);
        if (verb == "gyms" && args.Length == 1) return Report(LoadSinnoh().Gyms);
        var options = new Dictionary<string, string>();
        var positional = new List<string>();
        var flags = new Dictionary<int, int>();
        var work = new Dictionary<int, int>();
        for (int i = 1; i < args.Length; i++)
        {
            var key = args[i];
            if (!key.StartsWith("--", StringComparison.Ordinal)) { positional.Add(key); continue; }
            bool allowed = key switch
            {
                "--out" or "--force" => verb is "build" or "capture",
                "--id" => verb is "build" or "capture" or "check" or "list",
                "--dry-run" or "--experimental" or "--current" or "--win" or "--warp" => verb == "build",
                "--scene" => verb is "build" or "check",
                "--after" => verb == "capture",
                "--next" => verb == "build",
                "--game" => verb == "list",
                "--catalog" => verb is "list" or "build" or "check",
                "--badges" or "--flag" or "--work" => verb is "list" or "build",
                _ => false,
            };
            if (!allowed) throw Usage();
            var value = key is "--force" or "--dry-run" or "--experimental" or "--current" or "--next" ? "true" :
                ++i < args.Length && !args[i].StartsWith("--", StringComparison.Ordinal) ? args[i] : throw Usage();
            if (key is "--flag" or "--work")
            {
                var parts = value.Split('=');
                var fields = key == "--flag" ? flags : work;
                if (parts.Length != 2 || !fields.TryAdd(Number(parts[0]), Number(parts[1]))) throw Usage();
            }
            else if (!options.TryAdd(key, value)) throw Usage();
        }
        if (positional.Count != (verb switch { "list" => 0, "diff" => 2, "inspect" or "capture" or "build" or "check" => 1, _ => -1 }))
            throw Usage();
        string? Opt(string key) => options.GetValueOrDefault(key);
        var id = Opt("--id");
        TimelineScene? scene = null;
        if (Opt("--scene") is string sceneId)
        {
            if (options.Keys.Except(["--scene", "--out", "--force", "--dry-run"]).Any() || work.Count + flags.Count != 0)
                throw Usage();
            scene = Scenes().SingleOrDefault(s => s.Id == sceneId)
                ?? throw HgssException.BadArguments("timeline-scene", $"Unknown scene {sceneId}.");
            id = scene.Base;
        }
        var input = positional.FirstOrDefault();
        var session = input == null ? null : new TimelineSave(File.ReadAllBytes(input));
        var current = session?.Read();
        var game = session?.Game ?? Opt("--game");
        int? badges = Opt("--badges") is string mask ? Number(mask) : null;
        if (game is not (null or "Pt" or "B" or "W") || badges > 255 ||
            flags.Any(p => p.Key >= 2912 || p.Value > 1) ||
            work.Any(p => p.Key >= (game == "Pt" ? 288 : 318) || p.Value > 65535)) throw Usage();
        void Write(byte[] bytes)
        {
            var output = Opt("--out") ?? throw Usage();
            if (positional.Any(p => string.Equals(Path.GetFullPath(p), Path.GetFullPath(output), StringComparison.OrdinalIgnoreCase)))
                throw HgssException.OutputConflict("timeline-in-place", "Input and output must differ.");
            if (!options.ContainsKey("--dry-run")) WriteOutputAtomic(output, bytes, options.ContainsKey("--force"));
        }
        if (verb == "diff") return Report(current!.Diff(new TimelineSave(File.ReadAllBytes(positional[1])).Read()));
        if (verb is "inspect" or "capture")
        {
            var point = new Checkpoint(id ?? "input", session!.Hash, session.PartyCount != 0, current!);
            if (verb == "inspect") return Report(new { point = point.Summary(), session.PartyCount, current!.Flags, current.Work });
            if (string.IsNullOrWhiteSpace(id)) throw Usage();
            if (Opt("--after") is string previous)
            {
                var prior = new TimelineSave(File.ReadAllBytes(previous));
                session.RequireLaterThan(prior);
                positional.Add(previous);
                point = point with { PreviousSha256 = prior.Hash };
            }
            Write(JsonSerializer.SerializeToUtf8Bytes(point, TimelineJson));
            return Report(point.Summary());
        }
        var dir = Opt("--catalog") ?? Path.Combine(AppContext.BaseDirectory, "timeline");
        var fromInput = options.ContainsKey("--current");
        var next = options.ContainsKey("--next");
        if (next && (fromInput || id != null || options.ContainsKey("--experimental") || Opt("--win") != null)) throw Usage();
        if (fromInput && (id != null || Opt("--catalog") != null)) throw Usage();
        static bool IsHash(string? value) => value is { Length: 64 } && value.All(Uri.IsHexDigit);
        Checkpoint[] catalog;
        if (fromInput)
        {
            TimelineSave.Validate(current!);
            catalog = [new("input", session!.Hash, session.PartyCount != 0, current!)];
        }
        else
        {
            var loaded = Directory.EnumerateFiles(dir, "*.json").Order(StringComparer.Ordinal)
                .Select(path => JsonSerializer.Deserialize<Checkpoint>(File.ReadAllBytes(path), TimelineJson) ?? throw Usage())
                .ToArray();
            var ids = new HashSet<string>(StringComparer.Ordinal);
            foreach (var point in loaded)
            {
                if (string.IsNullOrWhiteSpace(point.Id) || point.Id.Any(char.IsWhiteSpace) ||
                    !IsHash(point.SourceSha256) || (point.PreviousSha256 is not null && !IsHash(point.PreviousSha256)))
                    throw HgssException.BadArguments("timeline-catalog", "Invalid checkpoint ID or source hash.");
                if (!ids.Add(point.Id))
                    throw HgssException.BadArguments("timeline-catalog", $"Duplicate checkpoint id {point.Id}.");
                TimelineSave.Validate(point.State);
            }
            catalog = loaded.Where(p => (game == null || p.State.Game == game) && (id == null || p.Id == id)).ToArray();
        }
        if (scene != null)
        {
            if (catalog.Length != 1) throw HgssException.Precondition("scene-game", "No matching checkpoint for this title.");
            var basis = catalog[0].State;
            var staged = scene.Stage(basis);
            scene.AuditStaged(staged);
            if (staged.Matches(basis))
                throw HgssException.BadArguments("scene-definition", $"Scene {scene.Id} does not change modeled state or placement from its base.");
            TimelineSave.Validate(staged);
            catalog = [catalog[0] with { State = staged, Id = scene.Id }];
        }
        if (next)
        {
            var prior = catalog.Where(p => p.State.Matches(current!) && p.HasParty == (session!.PartyCount != 0)).ToArray();
            if (prior.Length != 1)
                throw HgssException.Precondition("timeline-origin", "The input must match exactly one recorded state to advance.");
            catalog = catalog.Where(p => p.PreviousSha256 == prior[0].SourceSha256).ToArray();
        }
        bool Matches(StoryState s) => (badges == null || s.Badges == badges) &&
            flags.All(p => s.Flags.Contains(p.Key) == (p.Value == 1)) &&
            work.All(p => p.Key < s.Work.Length && s.Work[p.Key] == p.Value);
        var experimental = options.ContainsKey("--experimental");
        var candidates = catalog.Where(p => (experimental && (fromInput || id != null)) || Matches(p.State)).ToArray();
        if (verb == "list") return Report(candidates.Select(p => p.Summary()));
        if (verb == "check")
        {
            if (scene != null) scene.AuditStaged(current!);
            var exact = candidates.Where(p => p.State.Matches(current!) && p.HasParty == (session!.PartyCount != 0)).Select(p => p.Id).ToArray();
            if (exact.Length == 0) throw HgssException.Precondition("timeline-unmatched", "No exact checkpoint match in this catalog.");
            return Report(new { exact });
        }
        if (candidates.Length != 1)
            throw HgssException.Precondition("timeline-selection", $"Expected one matching checkpoint, found {candidates.Length}. Use timeline list or specify --id. {string.Join(", ", candidates.Select(p => p.Id))}");
        var selected = candidates.Single();
        var target = selected.State;
        if (session!.PartyCount > 6 || selected.HasParty != (session.PartyCount != 0))
            throw HgssException.Precondition("timeline-party", "A pre-starter checkpoint requires a partyless base, and later checkpoints require a party.");
        if (Opt("--win") is string leader)
        {
            if (experimental || Opt("--warp") != null || !selected.HasParty) throw Usage();
            var gym = LoadSinnoh().Gyms.SingleOrDefault(g => g.Leader.Equals(leader, StringComparison.OrdinalIgnoreCase))
                ?? throw HgssException.BadArguments("gym-leader", "Unknown Platinum leader. See timeline gyms.");
            target = gym.Win(target);
        }
        if (experimental)
        {
            var bits = target.Flags.ToHashSet();
            foreach (var (key, value) in flags) { if (value == 1) bits.Add(key); else bits.Remove(key); }
            var values = target.Work.ToArray();
            foreach (var (key, value) in work) values[key] = (ushort)value;
            target = target with { Badges = badges ?? target.Badges, Flags = bits.Order().ToArray(), Work = values };
        }
        if (Opt("--warp") is string warp)
        {
            if (!experimental) throw HgssException.Unsafe("timeline-warp", "Custom placement requires --experimental.");
            var parts = warp.Split(',');
            if (game == "Pt" && parts.Length == 2)
            {
                if (!LoadSinnoh().Warps.TryGetValue(parts[0], out var map) || Number(parts[1]) >= map.Points.Length)
                    throw HgssException.BadArguments("timeline-entrance", "Unknown map or warp index. See timeline maps.");
                var point = map.Points[Number(parts[1])];
                target = target.WarpPlatinum(map.Map, point[0], point[1], 1);
            }
            else
            {
                var v = parts.Select(Number).ToArray();
                if (v.Length != 4) throw Usage();
                target = game == "Pt" ? target.WarpPlatinum(v[0], v[1], v[2], v[3])
                    : target.PositionUnova(v[0], v[1], v[2], v[3]);
            }
        }
        if (experimental && !Matches(target))
            throw HgssException.Precondition("timeline-conflict", "Position and requested event fields conflict.");
        var result = session.Export(target);
        Write(result);
        return Report(new { checkpoint = selected.Summary(), baseSha256 = session.Hash, outputSha256 = HashUtil.Sha256(result),
            dryRun = options.ContainsKey("--dry-run"), experimental, scene, victory = Opt("--win"), destination = new Checkpoint("result", HashUtil.Sha256(result), selected.HasParty, target).Summary(), changes = current!.Diff(target) });
    }
}
