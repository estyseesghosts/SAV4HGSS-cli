using System.Buffers.Binary;

namespace HgssSave.Core;

/// <summary>Map-entry script gates over a named, same-version story checkpoint.</summary>
public sealed record TimelineScene(string Id, string Title, string Kind, string Base, int Map, int X, int Y,
    int Direction, int[] Set, int[] Clear, Dictionary<int, ushort> Work, string[] Sources, string Notes,
    int Height = 0, int? RequireBadges = null, int[]? RequireSet = null, int[]? RequireClear = null,
    bool RequireNationalDex = false, int[]? RequireItems = null, int[]? GrantItems = null, int[]? RemoveItems = null,
    Dictionary<int, ushort>? RequireWork = null, int? Height16 = null)
{
    private const int MaxFlag = 2911;
    private const int LocationFlag = 0x966;
    private const int PtKeyItemsOffset = 0x294;
    private const int PtKeyItemsLength = 50 * 4;
    private const int BwKeyItemsOffset = 0x4D8;
    private const int BwKeyItemsLength = 0x624 - 0x4D8;

    /// <summary>Checkpoint ID prefixes identify the title of the base state.</summary>
    public static string? GameForBase(string? baseId) => baseId switch
    {
        null => null,
        _ when baseId.StartsWith("pt-", StringComparison.Ordinal) => "Pt",
        _ when baseId.StartsWith("black-", StringComparison.Ordinal) => "B",
        _ when baseId.StartsWith("white-", StringComparison.Ordinal) => "W",
        _ => null,
    };

    /// <summary>Validate the declarative scene before applying any part of it.</summary>
    public void Validate(string? game = null)
    {
        var expected = game ?? GameForBase(Base);
        if (string.IsNullOrWhiteSpace(Id) || Id.Any(char.IsWhiteSpace))
            throw Bad($"Scene definition has an invalid id '{Id}'.");
        if (string.IsNullOrWhiteSpace(Title) || string.IsNullOrWhiteSpace(Kind) || string.IsNullOrWhiteSpace(Notes))
            throw Bad($"Scene {Id} needs a non-empty title, kind and notes.");
        if (string.IsNullOrWhiteSpace(Base) || Base.Any(char.IsWhiteSpace))
            throw Bad($"Scene {Id} has an invalid base checkpoint id.");
        if (expected is not ("Pt" or "B" or "W"))
            throw Bad($"Scene {Id} does not name a Platinum, Black or White base checkpoint.");
        var baseGame = GameForBase(Base);
        if (baseGame is null || baseGame != expected)
            throw Bad($"Scene {Id} base '{Base}' does not belong to {expected}.");
        if (Sources.Length == 0 || Sources.Any(string.IsNullOrWhiteSpace))
            throw Bad($"Scene {Id} needs non-empty source citations.");
        ValidateFlags(Set, "set");
        ValidateFlags(Clear, "clear");
        if (Set.Intersect(Clear).Any())
            throw Bad($"Scene {Id} both sets and clears the same flag.");
        ValidateFlags(RequireSet ?? [], "requireSet");
        ValidateFlags(RequireClear ?? [], "requireClear");
        if ((RequireSet ?? []).Intersect(RequireClear ?? []).Any())
            throw Bad($"Scene {Id} both requires a flag set and clear.");
        if (RequireBadges is < 0 or > 255)
            throw Bad($"Scene {Id} has an invalid required badge mask.");
        int workCount = expected == "Pt" ? 288 : 318;
        if (Work.Keys.Any(i => i < 0 || i >= workCount))
            throw Bad($"Scene {Id} writes a work index outside 0..{workCount - 1}.");
        if ((RequireWork?.Keys.Any(i => i < 0 || i >= workCount) ?? false))
            throw Bad($"Scene {Id} requires a work index outside 0..{workCount - 1}.");
        ValidateItems(RequireItems, "requireItems");
        ValidateItems(GrantItems, "grantItems");
        ValidateItems(RemoveItems, "removeItems");
        if ((GrantItems ?? []).Intersect(RemoveItems ?? []).Any())
            throw Bad($"Scene {Id} both grants and removes the same item.");
        if ((RequireItems ?? []).Intersect(GrantItems ?? []).Any())
            throw Bad($"Scene {Id} both requires and grants the same item.");
        if (RequireNationalDex && expected != "Pt")
            throw Bad($"Scene {Id} requires the National Dex on a title that does not model it.");
        if (expected == "Pt")
        {
            if (Map is < 0 or >= 593 || X is < 0 or > 65535 || Y is < 0 or > 65535 || Direction is < 0 or > 3)
                throw Bad($"Scene {Id} has an invalid Platinum placement.");
            if (Height != 0 || Height16 is not null)
                throw Bad($"Scene {Id} defines a height for Platinum, which uses no vertical coordinate.");
        }
        else
        {
            if (Map is < 0 or >= 427 || X is < 0 or > 65535 || Y is < 0 or > 65535 || Direction is < 1 or > 4)
                throw Bad($"Scene {Id} has an invalid BW placement or direction 1..4.");
            if (Height is < 0 or > 65535 || Height16 is < 0 or > 524287)
                throw Bad($"Scene {Id} has an invalid BW height.");
            if (Height != 0 && Height16 is not null)
                throw Bad($"Scene {Id} specifies both height and height16.");
        }
        int gates = Set.Length + Clear.Length + Work.Count + (RequireSet?.Length ?? 0) +
            (RequireClear?.Length ?? 0) + (RequireWork?.Count ?? 0) + (RequireItems?.Length ?? 0) +
            (GrantItems?.Length ?? 0) + (RemoveItems?.Length ?? 0);
        if (gates == 0)
            throw Bad($"Scene {Id} has no script gate or state transition; a placement alone is not a scene.");
    }

    private HgssException Bad(string message) => HgssException.BadArguments("scene-definition", message);

    private void ValidateFlags(int[] flags, string name)
    {
        if (flags.Any(f => f is < 0 or > MaxFlag))
            throw Bad($"Scene {Id} has a {name} flag outside 0..{MaxFlag}.");
        if (flags.Distinct().Count() != flags.Length)
            throw Bad($"Scene {Id} repeats a {name} flag.");
        if (flags.Contains(LocationFlag))
            throw Bad($"Scene {Id} cannot manipulate flag 0x{LocationFlag:X}, which owns the saved location.");
    }

    private void ValidateItems(int[]? items, string name)
    {
        if (items is null) return;
        if (items.Any(i => i is <= 0 or > 0xFFFF) || items.Distinct().Count() != items.Length)
            throw Bad($"Scene {Id} has an invalid or duplicate id in {name}.");
    }

    /// <summary>True when the source checkpoint satisfies every declared prerequisite.</summary>
    public bool RequirementsHold(StoryState source)
    {
        var flags = source.Flags.ToHashSet();
        if (RequireBadges is int badgeMask && source.Badges != badgeMask) return false;
        if (RequireSet is { Length: > 0 } requireSet && !requireSet.All(flags.Contains)) return false;
        if (RequireClear is { Length: > 0 } requireClear && requireClear.Any(flags.Contains)) return false;
        if (RequireWork is { Count: > 0 } requireWork &&
            requireWork.Any(p => (uint)p.Key >= source.Work.Length || source.Work[p.Key] != p.Value)) return false;
        if (RequireNationalDex &&
            (source.Game != "Pt" || !source.Regions.TryGetValue("dexUnlocks", out var dex) ||
             dex.Length < 4 || dex[3] != 1)) return false;
        if (RequireItems is { Length: > 0 } requireItems)
        {
            var owned = ReadKeyItems(source);
            if (!requireItems.All(owned.Contains)) return false;
        }
        return true;
    }

    public StoryState Stage(StoryState source)
    {
        Validate(source.Game);
        if (!RequirementsHold(source))
            throw HgssException.Precondition("scene-gate", $"The checkpoint does not satisfy the prerequisites of {Id}.");

        var flags = source.Flags.ToHashSet();
        flags.UnionWith(Set);
        flags.ExceptWith(Clear);
        var work = source.Work.ToArray();
        foreach (var (index, value) in Work) work[index] = value;
        var target = source with { Flags = flags.Order().ToArray(), Work = work };
        if (RequireItems is not null || GrantItems is not null || RemoveItems is not null)
            target = ApplyKeyItems(target);
        // Platinum and BW both stage a map entry. BW uses the special location
        // (flag 0x966) so Continue discards old actors and runs zone init.
        target = target.Game == "Pt"
            ? target.WarpPlatinum(Map, X, Y, Direction)
            : target.PositionUnova(Map, X, Y, Height, Direction, Height16);
        VerifyResult(source, target);
        return target;
    }

    /// <summary>
    /// Independent check that a staged state carries every declared flag, work,
    /// placement and key-item effect. Used by the CLI before accepting a scene estate.
    /// </summary>
    public void AuditStaged(StoryState staged)
    {
        Validate(staged.Game);
        if (staged.Flags.Any(f => f is < 0 or > MaxFlag) ||
            !staged.Flags.SequenceEqual(staged.Flags.Distinct().Order()))
            throw HgssException.Precondition("scene-audit", $"Scene {Id} staged an invalid flag set.");
        if (staged.Work.Length != (staged.Game == "Pt" ? 288 : 318))
            throw HgssException.Precondition("scene-audit", $"Scene {Id} staged an invalid work length.");
        if (RequireBadges is int badgeMask && staged.Badges != badgeMask)
            throw HgssException.Precondition("scene-audit", $"Scene {Id} badge mask differs from its requirement.");
        var flags = staged.Flags.ToHashSet();
        if (Set.Any(f => !flags.Contains(f)))
            throw HgssException.Precondition("scene-audit", $"Scene {Id} did not set every declared flag.");
        if (Clear.Any(flags.Contains))
            throw HgssException.Precondition("scene-audit", $"Scene {Id} left a cleared flag set.");
        if (Work.Any(p => staged.Work[p.Key] != p.Value))
            throw HgssException.Precondition("scene-audit", $"Scene {Id} did not write every declared work value.");
        if (PlacementError(staged) is string placement)
            throw HgssException.Precondition("scene-audit", $"Scene {Id}: {placement}");
        if (RequireItems is not null || GrantItems is not null || RemoveItems is not null)
        {
            var owned = ReadKeyItems(staged);
            foreach (int item in GrantItems ?? [])
                if (!owned.Contains(item))
                    throw HgssException.Precondition("scene-audit", $"Scene {Id} is missing granted key item {item}.");
            foreach (int item in RemoveItems ?? [])
                if (owned.Contains(item))
                    throw HgssException.Precondition("scene-audit", $"Scene {Id} still owns removed key item {item}.");
            foreach (int item in RequireItems ?? [])
                if (!(RemoveItems ?? []).Contains(item) && !owned.Contains(item))
                    throw HgssException.Precondition("scene-audit", $"Scene {Id} lost required key item {item}.");
        }
    }

    private void VerifyResult(StoryState source, StoryState target)
    {
        static HgssException Fail(string message) => HgssException.Structural("scene-audit", message);

        if (target.Game != source.Game || target.Badges != source.Badges)
            throw Fail($"Scene {Id} changed the title or badge mask.");
        var expectedFlags = source.Flags.Where(f => !Clear.Contains(f)).ToHashSet();
        expectedFlags.UnionWith(Set);
        expectedFlags.Add(LocationFlag);
        if (!target.Flags.SequenceEqual(expectedFlags.Order()))
            throw Fail($"Scene {Id} produced an unexpected flag set.");
        var expectedWork = source.Work.ToArray();
        foreach (var (index, value) in Work) expectedWork[index] = value;
        if (!target.Work.SequenceEqual(expectedWork))
            throw Fail($"Scene {Id} produced unexpected work values.");
        if (target.Regions.Count != source.Regions.Count)
            throw Fail($"Scene {Id} changed the region count.");
        foreach (var (name, before) in source.Regions)
        {
            if (!target.Regions.TryGetValue(name, out var after))
                throw Fail($"Scene {Id} dropped region {name}.");
            if (name == "field") continue;
            if (name == "bag" && (RequireItems is not null || GrantItems is not null || RemoveItems is not null))
            {
                VerifyBag(before, after, source.Game);
                continue;
            }
            if (!before.SequenceEqual(after))
                throw Fail($"Scene {Id} modified unmodeled region {name}.");
        }
        VerifyField(source, target, expectedFlags.Contains(LocationFlag));
    }

    private void VerifyField(StoryState source, StoryState target, bool locationFlag)
    {
        static HgssException Fail(string message) => HgssException.Structural("scene-audit", message);
        var before = source.Regions["field"];
        var after = target.Regions["field"];
        if (!locationFlag)
            throw Fail($"Scene {Id} did not set the location flag.");
        if (PlacementError(target) is string placement)
            throw Fail($"Scene {Id}: {placement}");
        if (source.Game == "Pt")
        {
            if (before.Length != after.Length ||
                !before.AsSpan(0, 60).SequenceEqual(after.AsSpan(0, 60)) ||
                !before.AsSpan(80).SequenceEqual(after.AsSpan(80)))
                throw Fail($"Scene {Id} changed Platinum field bytes outside the saved location.");
        }
        else
        {
            if (before.Length != after.Length ||
                !before.AsSpan(0, 0x38).SequenceEqual(after.AsSpan(0, 0x38)) ||
                !before.AsSpan(0x54).SequenceEqual(after.AsSpan(0x54)))
                throw Fail($"Scene {Id} changed BW field bytes outside the special location.");
        }
    }

    private string? PlacementError(StoryState staged)
    {
        if ((staged.Game == "Pt") != (GameForBase(Base) == "Pt"))
            return "title and base mismatch";
        var field = staged.Regions["field"];
        if (staged.Game == "Pt")
        {
            if (!staged.Flags.Contains(LocationFlag))
                return "missing Platinum location flag 0x966";
            if (field.Length < 80)
                return "short Platinum field region";
            var loc = field.AsSpan(60, 20);
            if (BinaryPrimitives.ReadInt32LittleEndian(loc) != Map ||
                BinaryPrimitives.ReadInt32LittleEndian(loc[4..]) != -1 ||
                BinaryPrimitives.ReadInt32LittleEndian(loc[8..]) != X ||
                BinaryPrimitives.ReadInt32LittleEndian(loc[12..]) != Y ||
                BinaryPrimitives.ReadInt32LittleEndian(loc[16..]) != Direction)
                return "Platinum saved location does not match the scene";
            return null;
        }
        if (!staged.Flags.Contains(LocationFlag))
            return "missing BW location flag 0x966";
        if (field.Length < 0x54)
            return "short BW field region";
        var special = field.AsSpan(0x38, 0x1C);
        int? height = Height16 is int h16 ? checked(h16 * 4096) : Height << 16;
        if (BinaryPrimitives.ReadUInt32LittleEndian(special) != 1 ||
            BinaryPrimitives.ReadUInt16LittleEndian(special[4..]) != Map ||
            BinaryPrimitives.ReadInt16LittleEndian(special[6..]) != -1 ||
            BinaryPrimitives.ReadInt16LittleEndian(special[8..]) != Direction ||
            BinaryPrimitives.ReadUInt16LittleEndian(special[10..]) != 0 ||
            BinaryPrimitives.ReadUInt32LittleEndian(special[12..]) != 0 ||
            BinaryPrimitives.ReadInt32LittleEndian(special[0x10..]) != X << 16 ||
            BinaryPrimitives.ReadInt32LittleEndian(special[0x14..]) != height ||
            BinaryPrimitives.ReadInt32LittleEndian(special[0x18..]) != Y << 16)
            return "BW special location does not match the scene";
        return null;
    }

    private StoryState ApplyKeyItems(StoryState target)
    {
        var bag = target.Regions["bag"].ToArray();
        var (offset, length) = target.Game == "Pt"
            ? (PtKeyItemsOffset, PtKeyItemsLength) : (BwKeyItemsOffset, BwKeyItemsLength);
        var pocket = bag.AsSpan(offset, length);
        var items = ReadKeyItems(target);
        foreach (int item in RequireItems ?? [])
            if (!items.Contains(item)) throw HgssException.Precondition("scene-key", $"Missing required key item {item}.");
        if (GrantItems is null && RemoveItems is null) return target;
        foreach (int item in RemoveItems ?? [])
        {
            if (!items.Remove(item))
                throw HgssException.Precondition("scene-key", $"Missing key item {item} to remove.");
            if (target.Game == "Pt" && BinaryPrimitives.ReadUInt32LittleEndian(bag.AsSpan(0x770)) == item)
                bag.AsSpan(0x770, 4).Clear();
        }
        foreach (int item in GrantItems ?? [])
        {
            if (items.Contains(item))
                throw HgssException.Precondition("scene-key", $"Key item {item} is already present.");
            items.Add(item);
        }
        if (items.Count > pocket.Length / 4)
            throw HgssException.Precondition("scene-bag-full", "Key item pocket is full.");
        pocket.Clear();
        for (int i = 0; i < items.Count; i++)
        {
            BinaryPrimitives.WriteUInt16LittleEndian(pocket[(4 * i)..], checked((ushort)items[i]));
            BinaryPrimitives.WriteUInt16LittleEndian(pocket[(4 * i + 2)..], 1);
        }
        return target with { Regions = new(target.Regions) { ["bag"] = bag } };
    }

    private static List<int> ReadKeyItems(StoryState state)
    {
        var bag = state.Regions["bag"];
        var (offset, length) = state.Game == "Pt"
            ? (PtKeyItemsOffset, PtKeyItemsLength) : (BwKeyItemsOffset, BwKeyItemsLength);
        var pocket = bag.AsSpan(offset, length);
        var items = new List<int>();
        for (int i = 0; i < pocket.Length; i += 4)
        {
            var item = BinaryPrimitives.ReadUInt16LittleEndian(pocket[i..]);
            if (item != 0) items.Add(item);
        }
        return items;
    }

    private void VerifyBag(byte[] before, byte[] after, string game)
    {
        static HgssException Fail(string message) => HgssException.Structural("scene-audit", message);
        if (before.Length != after.Length || before.Length != (game == "Pt" ? 0x774 : 0x9C0))
            throw Fail($"Scene {Id} has an invalid bag length.");
        var (offset, length) = game == "Pt"
            ? (PtKeyItemsOffset, PtKeyItemsLength) : (BwKeyItemsOffset, BwKeyItemsLength);
        var items = ReadKeyItemsFrom(before, offset, length);
        foreach (int item in RemoveItems ?? [])
            if (!items.Remove(item))
                throw Fail($"Scene {Id}: source bag lacks key item {item} to remove.");
        foreach (int item in GrantItems ?? [])
        {
            if (items.Contains(item))
                throw Fail($"Scene {Id}: source bag already owns key item {item}.");
            items.Add(item);
        }
        if (items.Count > length / 4)
            throw Fail($"Scene {Id}: key item pocket overflow.");
        var expected = new byte[length];
        for (int i = 0; i < items.Count; i++)
        {
            BinaryPrimitives.WriteUInt16LittleEndian(expected.AsSpan(4 * i), checked((ushort)items[i]));
            BinaryPrimitives.WriteUInt16LittleEndian(expected.AsSpan(4 * i + 2), 1);
        }
        if (!after.AsSpan(offset, length).SequenceEqual(expected))
            throw Fail($"Scene {Id} produced unexpected key items.");
        if (game == "Pt")
        {
            uint registered = BinaryPrimitives.ReadUInt32LittleEndian(before.AsSpan(0x770));
            uint expectedRegistered = (RemoveItems ?? []).Contains(checked((int)registered)) ? 0u : registered;
            if (BinaryPrimitives.ReadUInt32LittleEndian(after.AsSpan(0x770)) != expectedRegistered)
                throw Fail($"Scene {Id} produced an unexpected registered key item.");
            if (!before.AsSpan(0, offset).SequenceEqual(after.AsSpan(0, offset)) ||
                !before.AsSpan(offset + length, 0x770 - offset - length).SequenceEqual(after.AsSpan(offset + length, 0x770 - offset - length)) ||
                !before.AsSpan(0x774).SequenceEqual(after.AsSpan(0x774)))
                throw Fail($"Scene {Id} changed Platinum bag bytes outside the key item pocket.");
        }
        else if (!before.AsSpan(0, offset).SequenceEqual(after.AsSpan(0, offset)) ||
                 !before.AsSpan(offset + length).SequenceEqual(after.AsSpan(offset + length)))
        {
            throw Fail($"Scene {Id} changed BW bag bytes outside the key item pocket.");
        }
    }

    private static List<int> ReadKeyItemsFrom(byte[] bag, int offset, int length)
    {
        var pocket = bag.AsSpan(offset, length);
        var items = new List<int>();
        for (int i = 0; i < pocket.Length; i += 4)
        {
            var item = BinaryPrimitives.ReadUInt16LittleEndian(pocket[i..]);
            if (item != 0) items.Add(item);
        }
        return items;
    }
}
