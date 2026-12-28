using System.Buffers.Binary;

namespace HgssSave.Core;

public sealed record StoryState(string Game, int Badges, int[] Flags, ushort[] Work, Dictionary<string, byte[]> Regions)
{
    public bool Matches(StoryState other) =>
        Game == other.Game && Badges == other.Badges && Flags.SequenceEqual(other.Flags) &&
        Work.SequenceEqual(other.Work) && Regions.Count == other.Regions.Count &&
        Regions.All(p => other.Regions.TryGetValue(p.Key, out var b) && p.Value.SequenceEqual(b));

    public (int Map, int X, int Y) Position()
    {
        var field = Regions["field"].AsSpan();
        if (Game == "Pt")
        {
            if (Flags.Contains(0x966)) field = field[60..];
            return (BinaryPrimitives.ReadInt32LittleEndian(field), BinaryPrimitives.ReadInt32LittleEndian(field[8..]),
                BinaryPrimitives.ReadInt32LittleEndian(field[12..]));
        }
        if (Flags.Contains(0x966))
        {
            var special = field[0x38..];
            return (BinaryPrimitives.ReadUInt16LittleEndian(special[4..]), BinaryPrimitives.ReadUInt16LittleEndian(special[0x12..]),
                BinaryPrimitives.ReadUInt16LittleEndian(special[0x1A..]));
        }
        return (BinaryPrimitives.ReadInt32LittleEndian(field[0x80..]), BinaryPrimitives.ReadUInt16LittleEndian(field[0x86..]),
            BinaryPrimitives.ReadUInt16LittleEndian(field[0x8E..]));
    }

    public StoryState WarpPlatinum(int map, int x, int y, int direction)
    {
        if (Game != "Pt" || map is < 0 or >= 593 || x is < 0 or > 65535 || y is < 0 or > 65535 || direction is < 0 or > 3)
            throw HgssException.BadArguments("timeline-warp", "Expected a Platinum map, coordinates and direction 0..3.");
        var regions = new Dictionary<string, byte[]>(Regions) { ["field"] = Regions["field"].ToArray() };
        int[] location = [map, -1, x, y, direction];
        for (int i = 0; i < location.Length; i++)
            BinaryPrimitives.WriteInt32LittleEndian(regions["field"].AsSpan(60 + 4 * i), location[i]);
        return this with { Regions = regions, Flags = Flags.Append(0x966).Distinct().Order().ToArray() };
    }

    // Aletheia PLAYER_LOCATION_GetLocationA, ZONEDATA_SetDirectLocation and
    // EVENT_MAPCHANGE_ContinueEvent. This path discards old actors and runs zone init.
    public StoryState PositionUnova(int map, int x, int y, int z, int direction = 1, int? height16 = null)
    {
        if (Game is not ("B" or "W") || map is < 0 or >= 427 || direction is < 0 or > 4 ||
            new[] { x, y, z }.Any(v => v is < 0 or > 65535))
            throw HgssException.BadArguments("timeline-position", "Expected a BW1 zone, tile, height and direction 0..4.");
        if (Work[0x41] != 0)
            throw HgssException.Precondition("timeline-continue", "BW work 0x4041 would dispatch script 0x83B on Continue.");
        var field = Regions["field"].ToArray();
        var location = field.AsSpan(0x38, 0x1C);
        location.Clear();
        BinaryPrimitives.WriteUInt32LittleEndian(location, 1);
        BinaryPrimitives.WriteUInt16LittleEndian(location[4..], (ushort)map);
        BinaryPrimitives.WriteInt16LittleEndian(location[6..], -1);
        BinaryPrimitives.WriteInt16LittleEndian(location[8..], (short)direction);
        BinaryPrimitives.WriteInt32LittleEndian(location[0x10..], x << 16);
        BinaryPrimitives.WriteInt32LittleEndian(location[0x14..], height16 is int h ? checked(h * 4096) : z << 16);
        BinaryPrimitives.WriteInt32LittleEndian(location[0x18..], y << 16);
        return this with { Regions = new(Regions) { ["field"] = field }, Flags = Flags.Append(0x966).Distinct().Order().ToArray() };
    }

    public object Diff(StoryState target)
    {
        if (Game != target.Game)
            throw HgssException.Precondition("timeline-version", "Cannot compare different games.");
        return new
        {
            badgesBefore = Badges, badgesAfter = target.Badges,
            set = target.Flags.Except(Flags), clear = Flags.Except(target.Flags),
            work = Enumerable.Range(0, Work.Length).Where(i => Work[i] != target.Work[i])
                .Select(i => new { index = i, before = Work[i], after = target.Work[i] }),
            regions = Regions.Keys.Where(k => !Regions[k].SequenceEqual(target.Regions[k])),
        };
    }
}
